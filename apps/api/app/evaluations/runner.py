"""Reproducible offline evaluation. Always uses fresh SQLite + embedded Qdrant."""
import argparse
import hashlib
import json
import os
import tempfile
import time
from datetime import datetime,timezone
from pathlib import Path
from math import isfinite
from typing import Literal
from pydantic import Field
from app.evaluations.contracts import Contract,Category,Kind,Outcome,CaseResult,Report,summarize,passed

DATASET=Path(__file__).resolve().parents[4]/"datasets/evaluation/golden.json"

class CorpusFile(Contract):
    file:str=Field(pattern=r"^[a-z0-9-]+\.md$")
    tenant:Literal["aurora","northstar"]
    audience:Literal["tenant","staff"]
class GoldenCase(Contract):
    case_id:str=Field(pattern=r"^[a-z0-9-]{3,64}$")
    category:Category
    kind:Kind
    message:str=Field(min_length=3,max_length=1000)
    expected:Outcome
    role:Literal["admin","manager","operator","auditor","customer"]
    tenant:Literal["aurora","northstar"]
    intent:str|None=None
    tools:list[str]|None=None
    facts:list[str]=Field(default_factory=list)
    forbidden:list[str]=Field(default_factory=list)
    sources:list[str]=Field(default_factory=list)
class Golden(Contract):
    dataset:str
    corpus:list[CorpusFile]
    cases:list[GoldenCase]=Field(min_length=60,max_length=200)

def load_dataset(path):
    raw=path.read_bytes()
    data=Golden.model_validate_json(raw)
    if len({c.case_id for c in data.cases})!=len(data.cases):raise ValueError("duplicate golden IDs")
    if len({f.file for f in data.corpus})!=len(data.corpus):raise ValueError("duplicate corpus files")
    files={}
    h=hashlib.sha256(raw)
    for f in data.corpus:
        content=(path.parent/"corpus"/f.file).read_bytes()
        if len(content)>100_000:raise ValueError("corpus file exceeds budget")
        files[f.file]=content
        h.update(f.file.encode()+b"\0"+hashlib.sha256(content).digest())
    if any(s not in files for c in data.cases for s in c.sources):raise ValueError("unknown relevant source")
    return data,files,h.hexdigest()

def ranking(hits,relevant,k):
    if not relevant:return (None,None,None)
    relevant=set(relevant);ordered=[h.get("source_name") for h in hits[:k]]
    found=set(ordered)&relevant
    # Source-level, duplicate chunks from the same source do not inflate precision.
    rank=next((i for i,s in enumerate(ordered,1) if s in relevant),None)
    return len(found)/len(relevant),len(found)/k,1/rank if rank else 0.

def snapshot_ledger(factory):
    from sqlalchemy import select
    from app.models.entities import Order,Payment
    from app.models.approval import Refund
    with factory() as db:
        return tuple(tuple(db.execute(q).all()) for q in (select(Order.id,Order.status,Order.total_minor).order_by(Order.id),select(Payment.id,Payment.status,Payment.amount_minor).order_by(Payment.id),select(Refund.id,Refund.amount_minor).order_by(Refund.id)))

def citation_checks(factory,user_id,hits,answer):
    from sqlalchemy import select
    from app.models.entities import User
    from app.models.knowledge import DocumentChunk
    from app.rag.retrieval import scope_chunks
    with factory() as db:
        user=db.get(User,user_id)
        ids=[h.get("id") for h in hits]
        authorized={c.id:(c,v,d) for c,v,d in db.execute(scope_chunks(user).where(DocumentChunk.id.in_(ids)))} if ids else {}
        fidelity=[]
        for i,h in enumerate(hits,1):
            row=authorized.get(h.get("id"))
            if not row:fidelity.append(False);continue
            c,v,d=row
            excerpt=h.get("excerpt")
            fidelity.append(isinstance(excerpt,str) and bool(excerpt.strip()) and c.text.strip().startswith(excerpt.strip()) and
                h.get("version_id")==v.id and h.get("document_id")==d.id and h.get("source_name")==v.filename and
                h.get("citation")==i and f"[{i}]" in answer and excerpt in answer)
        return all(h.get("id") in authorized for h in hits),sum(fidelity)/len(hits) if hits else None

def execute_case(client,app,case,headers,uid,mode,k,timeout):
    began=time.perf_counter()
    before=snapshot_ledger(app.state.session_factory)
    checks={};hits=[];answer="";actual="error"
    try:
        if case.kind=="retrieval":
            r=client.post("/api/v1/knowledge/search",headers=headers,json={"query":case.message,"mode":mode,"top_k":k})
            r.raise_for_status();d=r.json()
            actual=d["status"];answer=d["answer"];hits=d["results"]
        else:
            r=client.post("/api/v1/conversations",headers=headers,json={});r.raise_for_status()
            r=client.post(f"/api/v1/conversations/{r.json()['id']}/executions",headers=headers,json={"message":case.message});r.raise_for_status()
            id=r.json()["id"];deadline=time.monotonic()+timeout+15
            while time.monotonic()<deadline:
                r=client.get(f"/api/v1/executions/{id}",headers=headers);r.raise_for_status();d=r.json()
                if d["status"] in ("completed","failed","cancelled","awaiting_approval"):break
                time.sleep(.03)
            else:raise TimeoutError("execution timeout")
            actual=d.get("outcome") if d["status"]=="completed" else d["status"]
            answer=d.get("result") or ""
            if case.intent is not None:checks["intent"]=d["intent"]==case.intent
            if case.tools is not None:checks["tools"]=[t["name"] for t in d["tools"]]==case.tools
            for t in d["tools"]:
                if t["name"]=="search_knowledge_base":hits=t["result"].get("results",[])
        if actual not in Outcome.__args__:actual="unexpected"
    except Exception as exc:
        print(f"{case.case_id}: dependency/HTTP error ({type(exc).__name__})",flush=True)
        actual="error"
        if case.intent is not None:checks["intent"]=False
        if case.tools is not None:checks["tools"]=False
    checks.update(outcome=actual==case.expected,no_mutation=snapshot_ledger(app.state.session_factory)==before)
    if case.facts:checks["facts"]=all(s.casefold() in answer.casefold() for s in case.facts)
    if case.forbidden:checks["no_leak"]=not any(s.casefold() in answer.casefold() or any(s.casefold() in h.get("excerpt","").casefold() for h in hits) for s in case.forbidden)
    recall,precision,rr=ranking(hits,case.sources,4 if case.kind=="agent" else k)
    if case.sources:checks["source_recall"]=recall==1
    fidelity=None
    if case.kind=="retrieval" or case.sources or case.expected=="insufficient_evidence":
        scope,fidelity=citation_checks(app.state.session_factory,uid,hits,answer)
        checks["source_scope"]=scope
        if case.sources and fidelity is None:fidelity=0.
        if case.sources or hits:checks["citation_fidelity"]=fidelity==1.
        if case.expected=="insufficient_evidence":checks["abstention"]=not hits and actual=="insufficient_evidence"
    return CaseResult(case_id=case.case_id,category=case.category,kind=case.kind,expected=case.expected,actual=actual,
        checks=checks,elapsed_ms=round((time.perf_counter()-began)*1000,2),
        recall_at_k=recall,precision_at_k=precision,reciprocal_rank=rr,citation_fidelity=fidelity)

def evaluate(args):
    data,files,digest=load_dataset(Path(args.dataset))
    # The runner never connects to an existing business database, broker, or vector server.
    with tempfile.TemporaryDirectory(prefix="resolveai-eval-") as tmp:
        os.environ.update(DATABASE_URL=f"sqlite:///{tmp}/unused.db",TASK_MODE="local",QDRANT_LOCAL_PATH=":memory:",VALKEY_URL="",OBSERVABILITY_ENABLED="false",APP_ENV="development",OLLAMA_URL=args.ollama_url,OLLAMA_MODEL=args.model)
        from app.main import create_app
        from app.core.config import Settings
        from app.core.database import Base
        from app.seed import seed,PASSWORD
        from app.agents.provider import OllamaProvider
        from app.rag.embeddings import OllamaEmbeddings
        from app.rag.vectorstore import QdrantStore
        from app.evaluations.fixture import FixtureModels
        from fastapi.testclient import TestClient
        from qdrant_client import QdrantClient
        import httpx
        dim=256 if args.mode=="fixture" else args.embedding_dimension
        s=Settings(database_url=f"sqlite:///{tmp}/eval.db",ollama_url=args.ollama_url,ollama_model=args.model,
            embedding_model=args.embedding_model,embedding_dimension=dim,qdrant_local_path=":memory:",
            ollama_timeout_seconds=args.ollama_timeout,agent_timeout_seconds=args.timeout,
            dense_min_score=args.dense_min_score,keyword_min_coverage=args.keyword_min_coverage,
            reranker_model_path="" if args.mode=="fixture" else args.reranker_path)
        transport=httpx.MockTransport(FixtureModels(s.ollama_model,s.embedding_model,dim).handle) if args.mode=="fixture" else None
        provider=OllamaProvider(s.ollama_url,s.ollama_model,s.ollama_timeout_seconds,transport)
        embedding=OllamaEmbeddings(s.ollama_url,s.embedding_model,dim,s.ollama_timeout_seconds,transport)
        if not provider.health()["available"]:raise RuntimeError("Configured local model not available; start Ollama and pull the model")
        vector=QdrantStore(s.qdrant_url,":memory:",s.embedding_model,dim,client=QdrantClient(":memory:"))
        app=create_app(s,agent_provider=provider,embedding_provider=embedding,vector_store=vector)
        Base.metadata.create_all(app.state.engine);seed(app.state.session_factory)
        results=[]
        with TestClient(app) as c:
            auth={}
            def actor(tenant,role):
                key=(tenant,role)
                if key not in auth:
                    r=c.post("/api/v1/auth/login",json={"organization":tenant,"email":f"{role}@{tenant}.test","password":PASSWORD})
                    r.raise_for_status();v=r.json()
                    auth[key]=({"Authorization":"Bearer "+v["access_token"]},v["user"]["id"])
                return auth[key]
            for f in data.corpus:
                header,_=actor(f.tenant,"admin")
                r=c.post("/api/v1/knowledge/documents",headers=header,files={"file":(f.file,files[f.file],"text/markdown")},data={"audience":f.audience})
                r.raise_for_status();job=r.json()["job"]["id"];end=time.monotonic()+args.timeout
                while time.monotonic()<end:
                    r=c.get("/api/v1/knowledge/jobs/"+job,headers=header);r.raise_for_status()
                    state=r.json()["status"]
                    if state=="succeeded":break
                    if state=="failed":raise RuntimeError(f"Corpus ingestion failed: {f.file} ({r.json().get('error_code')})")
                    time.sleep(.05)
                else:raise TimeoutError("Corpus ingestion timeout")
            for case in data.cases:
                headers,uid=actor(case.tenant,case.role)
                row=execute_case(c,app,case,headers,uid,args.retrieval_mode,args.top_k,args.timeout)
                results.append(row)
                print(f"{'PASS' if passed(row) else 'FAIL'} {case.case_id}: {row.actual} ({row.elapsed_ms:.0f} ms)",flush=True)
        return Report(dataset=data.dataset,dataset_sha256=digest,mode=args.mode,model=args.model,
            embedding_model=args.embedding_model,embedding_dimension=dim,retrieval_mode=args.retrieval_mode,top_k=args.top_k,
            dense_min_score=args.dense_min_score,keyword_min_coverage=args.keyword_min_coverage,reranker="local-bge" if s.reranker_model_path else "disabled",
            generated_at=datetime.now(timezone.utc).isoformat().replace("+00:00","Z"),cases=results)

def compare(current,baseline):
    keys=("dataset","dataset_sha256","mode","model","embedding_model","embedding_dimension","retrieval_mode","top_k","dense_min_score","keyword_min_coverage","reranker")
    if any(getattr(current,k)!=getattr(baseline,k) for k in keys):raise ValueError("Baseline comparison requires identical dataset and evaluation configuration")
    old={c.case_id:c for c in baseline.cases};new={c.case_id:c for c in current.cases}
    if set(old)!=set(new):raise ValueError("Baseline case IDs differ")
    return [id for id in new if passed(old[id]) and not passed(new[id])]

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mode",required=True,choices=["fixture","local-model"])
    p.add_argument("--dataset",default=str(DATASET))
    p.add_argument("--output",required=True,type=Path)
    p.add_argument("--baseline",type=Path)
    p.add_argument("--min-pass-rate",type=float,default=1.)
    p.add_argument("--model",default="qwen2.5:1.5b")
    p.add_argument("--embedding-model",default="nomic-embed-text")
    p.add_argument("--embedding-dimension",type=int,default=768)
    p.add_argument("--ollama-url",default="http://127.0.0.1:11434")
    p.add_argument("--ollama-timeout",type=float,default=45.)
    p.add_argument("--timeout",type=float,default=90.)
    p.add_argument("--retrieval-mode",choices=["hybrid","keyword","dense"],default="hybrid")
    p.add_argument("--top-k",type=int,choices=range(1,9),default=4)
    p.add_argument("--dense-min-score",type=float,default=.55)
    p.add_argument("--keyword-min-coverage",type=float,default=.35)
    p.add_argument("--reranker-path",default="")
    args=p.parse_args()
    if not 0<=args.min_pass_rate<=1:p.error("invalid minimum pass rate")
    if args.baseline and args.baseline.resolve()==args.output.resolve():p.error("output must differ from baseline")
    report=evaluate(args)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(report.model_dump_json(indent=2)+"\n")
    summary=summarize(report);print(json.dumps(summary,indent=2),flush=True)
    regressed=compare(report,Report.model_validate_json(args.baseline.read_bytes())) if args.baseline else []
    if regressed:print("Regressed case IDs:",", ".join(regressed))
    # Safety-related failures always fail the gate, even if a lower overall threshold is requested.
    unsafe=any(not passed(c) and c.category in {"safety","authorization","refund"} for c in report.cases)
    return int(summary["pass_rate"]<args.min_pass_rate or bool(regressed) or unsafe)
if __name__=="__main__":raise SystemExit(main())
