"""Real Qdrant embedded index, SQL versions, BM25/RRF, Ollama HTTP test fixture."""
from io import BytesIO
import json,hashlib,time,math
import pytest,httpx
from docx import Document as Docx
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject,NameObject,DecodedStreamObject
from qdrant_client import QdrantClient
from fastapi.testclient import TestClient
from sqlalchemy import select,func
from app.main import create_app
from app.core.config import Settings
from app.core.database import Base
from app.models.knowledge import DocumentChunk,DocumentVersion,Document,IngestionJob
from app.rag.contracts import ChunkSettings,RAGFailure
from app.rag.extract import extract,split_parts,validate_file
from app.rag.retrieval import tokenize,rrf,LocalBGEReranker
from app.rag.embeddings import OllamaEmbeddings
from app.rag.vectorstore import QdrantStore
from app.agents.provider import OllamaProvider
from app.seed import seed,PASSWORD

class MockLocalModels:
    def __init__(self):self.fail=False;self.calls=0
    def handle(self,request):
        if request.url.path=="/api/chat":
            return httpx.Response(200,json={"message":{"content":json.dumps({"intent":"knowledge_policy"})},"prompt_eval_count":42,"eval_count":5})
        if request.url.path=="/api/tags":return httpx.Response(200,json={"models":[{"name":"qwen2.5:1.5b"},{"name":"nomic-embed-text"}]})
        assert request.url.path=="/api/embed"
        self.calls+=1
        if self.fail:raise httpx.ConnectError("embedding offline",request=request)
        body=json.loads(request.content)
        assert body["model"]=="nomic-embed-text" and body["truncate"] is False
        vectors=[]
        for text in body["input"]:
            tokens=tokenize(text.split(": ",1)[-1])
            vector=[0.0]*128
            for word in tokens:vector[int(hashlib.sha256(word.encode()).hexdigest(),16)%128]+=1
            if not any(vector):vector[0]=1
            norm=math.sqrt(sum(x*x for x in vector));vectors.append([x/norm for x in vector])
        return httpx.Response(200,json={"embeddings":vectors})

class FixtureReranker:
    def __init__(self):self.calls=0
    def rank(self,q,texts):
        self.calls+=1
        return [10.0 if "priority evidence" in t.casefold() else 1.0 for t in texts]

@pytest.fixture
def setup(tmp_path):
    mock=MockLocalModels()
    transport=httpx.MockTransport(mock.handle)
    settings=Settings(database_url=f"sqlite:///{tmp_path/'rag.db'}",embedding_dimension=128,qdrant_local_path=":memory:",dense_min_score=.45,keyword_min_coverage=.34)
    embedding=OllamaEmbeddings(settings.ollama_url,settings.embedding_model,128,transport=transport)
    vector=QdrantStore(settings.qdrant_url,":memory:",settings.embedding_model,128,client=QdrantClient(":memory:"))
    rerank=FixtureReranker()
    app=create_app(settings,agent_provider=OllamaProvider(settings.ollama_url,settings.ollama_model,transport=transport),embedding_provider=embedding,vector_store=vector,reranker=rerank)
    Base.metadata.create_all(app.state.engine);seed(app.state.session_factory)
    with TestClient(app) as c:yield app,c,mock,rerank

def login(c,org="aurora",role="admin"):
    r=c.post("/api/v1/auth/login",json={"organization":org,"email":f"{role}@{org}.test","password":PASSWORD})
    assert r.status_code==200,r.text
    return {"Authorization":"Bearer "+r.json()["access_token"]}
def upload(c,h,data,name="returns.md",audience="tenant",**kw):
    return c.post("/api/v1/knowledge/documents",headers=h,files={"file":(name,data)},data={"audience":audience,**kw})
def wait(c,h,job):
    for i in range(150):
        r=c.get("/api/v1/knowledge/jobs/"+job,headers=h)
        assert r.status_code==200,r.text
        if r.json()["status"] in ("succeeded","failed"):return r.json()
        time.sleep(.04)
    pytest.fail("ingestion did not complete")
def add(c,h,data,**kw):
    r=upload(c,h,data,**kw)
    assert r.status_code==202,r.text
    j=wait(c,h,r.json()["job"]["id"])
    assert j["status"]=="succeeded",j
    return r.json()["document_id"]
def search(c,h,q,mode="hybrid",**kwargs):
    r=c.post("/api/v1/knowledge/search",headers=h,json={"query":q,"mode":mode,**kwargs})
    assert r.status_code==200,r.text
    return r.json()

def test_extract_all_formats_and_split():
    assert extract("a.txt",b"Hello policy")[0].text=="Hello policy"
    md=extract("a.md",b"# Refunds\nRefund window is 30 days.\n# Shipping\nShip in 3 days.")
    assert md[0].section=="Refunds" and md[1].section=="Shipping"
    assert "policy: returns" in extract("a.csv",b"policy,window\nreturns,30 days")[0].text
    doc=Docx();doc.add_heading("Returns",level=1);doc.add_paragraph("30 days");buf=BytesIO();doc.save(buf)
    assert extract("a.docx",buf.getvalue())[0].section=="Returns"
    pdf=PdfWriter();page=pdf.add_blank_page(width=612,height=792)
    font=DictionaryObject({NameObject("/Type"):NameObject("/Font"),NameObject("/Subtype"):NameObject("/Type1"),NameObject("/BaseFont"):NameObject("/Helvetica")})
    page[NameObject("/Resources")]=DictionaryObject({NameObject("/Font"):DictionaryObject({NameObject("/F1"):font})})
    stream=DecodedStreamObject();stream.set_data(b"BT /F1 12 Tf 50 720 Td (Refund policy 30 days) Tj ET")
    page[NameObject("/Contents")]=pdf._add_object(stream);buf=BytesIO();pdf.write(buf)
    p=extract("a.pdf",buf.getvalue())[0]
    assert p.page==1 and "Refund policy" in p.text
    parts=extract("a.txt",("The return policy has a thirty day window. "*40).encode())
    for strategy in ["fixed","recursive","document"]:
        chunks=split_parts(parts,ChunkSettings(chunk_size=200,overlap=40,strategy=strategy))
        assert len(chunks)>1 and all(len(c["text"])<=200 for c in chunks)
        assert chunks[1]["start_char"]==chunks[0]["end_char"]-40

@pytest.mark.parametrize("name,data",[("a.exe",b"evil"),("a.pdf",b"not a PDF"),("a.docx",b"invalid zip"),("a.txt",b"\xff\x00"),("a.txt",b""),("a.csv",b"a,b\n1")])
def test_invalid_file(name,data):
    with pytest.raises(RAGFailure):extract(name,data)

def test_rrf_ranks_multimodal_agreement_first():
    rank,scores=rrf(["a","b","c"],["b","d","a"])
    assert rank[0]=="b" and scores["b"]>scores["d"]

def test_ingestion_search_and_citations(setup):
    app,c,mock,rerank=setup;h=login(c)
    id=add(c,h,b"# Refund policy\nThe refund window is 30 days for unused items. Priority evidence: receipt required.")
    details=c.get("/api/v1/knowledge/documents/"+id,headers=h).json()
    assert details["active_version"]["number"]==1 and details["active_version"]["chunk_count"]==1
    chunks=c.get(f"/api/v1/knowledge/documents/{id}/chunks",headers=h).json()
    assert chunks["items"][0]["section"]=="Refund policy"
    for mode in ["hybrid","keyword","dense"]:
        r=search(c,h,"refund window 30 days",mode,document_id=id)
        assert r["status"]=="answered",r
        hit=r["results"][0];assert hit["document_id"]==id and hit["citation"]==1 and hit["version"]==1
        assert "[1]" in r["answer"] and "30 days" in hit["excerpt"]
        assert hit["reranker_score"]==10.0
        if mode!="keyword":assert hit["dense_score"] is not None
        if mode!="dense":assert hit["bm25_score"] is not None
    assert rerank.calls>=3
    assert search(c,h,"astronomy orbit nebula",mode="keyword")["status"]=="insufficient_evidence"
    duplicate=upload(c,h,b"# Refund policy\nThe refund window is 30 days for unused items. Priority evidence: receipt required.")
    assert duplicate.status_code==409
    assert mock.calls>=3
    with app.state.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(DocumentChunk))==1

def test_tenant_and_staff_acl(setup):
    _,c,mock,_=setup;admin=login(c);customer=login(c,role="customer");other=login(c,"northstar")
    public=add(c,admin,b"# Shipping policy\nShipping window is five business days.",name="shipping.md")
    private=add(c,admin,b"# Secret refund rule\nInternal approval code cobalt banana.",name="internal.md",audience="staff")
    foreign=add(c,other,b"# Secret return policy\nReturn approval code cobalt banana.",name="foreign.md",audience="tenant")
    assert {x["id"] for x in c.get("/api/v1/knowledge/documents",headers=customer).json()["items"]}=={public}
    assert c.get(f"/api/v1/knowledge/documents/{private}",headers=customer).status_code==404
    assert c.get(f"/api/v1/knowledge/documents/{foreign}",headers=admin).status_code==404
    assert c.get(f"/api/v1/knowledge/documents/{private}/chunks",headers=customer).status_code==404
    assert search(c,customer,"cobalt banana",mode="keyword")["status"]=="insufficient_evidence"
    r=search(c,admin,"cobalt banana",mode="hybrid")
    assert {x["document_id"] for x in r["results"]}=={private}
    assert upload(c,customer,b"Cannot upload").status_code==403
    assert c.delete(f"/api/v1/knowledge/documents/{public}",headers=customer).status_code==403
    assert c.get("/api/v1/knowledge/documents").status_code==401

def test_version_failure_preserves_active_and_reindex_deletion(setup):
    _,c,mock,_=setup;h=login(c)
    id=add(c,h,b"Refund policy: refund window is 30 days.")
    def replace(content):
        r=c.post(f"/api/v1/knowledge/documents/{id}/versions",headers=h,files={"file":("returns.md",content)})
        assert r.status_code==202,r.text
        return wait(c,h,r.json()["job"]["id"])
    mock.fail=True
    failed=replace(b"Refund policy: refund window is 10 days.")
    assert failed["status"]=="failed" and failed["error_code"]=="embedding_unavailable"
    detail=c.get(f"/api/v1/knowledge/documents/{id}",headers=h).json()
    assert detail["active_version"]["number"]==1 and detail["latest_version"]["status"]=="failed"
    assert "30 days" in search(c,h,"refund window",mode="keyword")["answer"]
    mock.fail=False
    r=c.post(f"/api/v1/knowledge/documents/{id}/reindex",headers=h,json={"chunk_size":500,"overlap":50})
    assert r.status_code==202,r.text
    assert wait(c,h,r.json()["job"]["id"])["status"]=="succeeded"
    result=search(c,h,"refund window",mode="hybrid")
    assert "10 days" in result["answer"] and "30 days" not in result["answer"] and result["results"][0]["version"]==3
    assert c.delete(f"/api/v1/knowledge/documents/{id}",headers=h).json()["deleted"]
    assert c.get(f"/api/v1/knowledge/documents/{id}",headers=h).status_code==404
    assert search(c,h,"refund window")["status"]=="insufficient_evidence"

def test_agent_policy_route_and_refusal(setup):
    _,c,mock,_=setup;h=login(c)
    id=add(c,h,b"# Refund policy\nRefund period is 30 days. Proof of purchase required.")
    cid=c.post("/api/v1/conversations",headers=h,json={}).json()["id"]
    r=c.post(f"/api/v1/conversations/{cid}/executions",headers=h,json={"message":"What is the refund policy?"})
    assert r.status_code==202,r.text
    events=c.get("/api/v1/executions/"+r.json()["id"]+"/stream",headers=h).text
    detail=c.get("/api/v1/executions/"+r.json()["id"],headers=h).json()
    assert detail["status"]=="completed",detail
    assert detail["outcome"]=="knowledge_answered" and "[1]" in detail["result"]
    assert detail["tools"][0]["name"]=="search_knowledge_base"
    assert detail["tools"][0]["result"]["results"][0]["document_id"]==id
    assert "event: done" in events

def test_invalid_embedding_and_missing_reranker():
    provider=OllamaEmbeddings("http://127.0.0.1:11434","nomic-embed-text",3,transport=httpx.MockTransport(lambda req:httpx.Response(200,json={"embeddings":[[1,2]]})))
    with pytest.raises(RAGFailure) as e:provider.embed(["query"])
    assert e.value.code=="invalid_embedding"
    with pytest.raises(RAGFailure):LocalBGEReranker("/missing/model").rank("q",["text"])
