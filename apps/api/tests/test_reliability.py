"""Real Celery memory transport + SQL/Qdrant; explicit local-model and Redis protocol fixtures."""
from datetime import timedelta
from time import sleep,monotonic
from concurrent.futures import ThreadPoolExecutor
import httpx,pytest
from celery.contrib.testing.worker import start_worker
from qdrant_client import QdrantClient
from sqlalchemy import select,update,func
from fastapi.testclient import TestClient
from app.main import create_app
from app.core.config import Settings
from app.core.database import Base
from app.models.entities import now
from app.models.task import BackgroundTask
from app.models.agent import AgentExecution,Message
from app.models.approval import Approval,Refund
from app.workers.lease import current_claim,LeaseLost,fence
from app.rag.vectorstore import QdrantStore
from app.rag.embeddings import OllamaEmbeddings
from app.agents.provider import OllamaProvider
from app.agents.resilient_provider import ResilientProvider
from app.seed import seed
from test_agent import MockOllama,login,new,start
from test_rag import MockLocalModels,upload,search

@pytest.fixture
def setup(tmp_path):
    mock=MockOllama();embed=MockLocalModels()
    settings=Settings(database_url=f"sqlite:///{tmp_path/'jobs.db'}",task_mode="celery",task_max_attempts=2,task_retry_base=.1,task_retry_max=.15,task_lease_seconds=15,task_dispatch_seconds=2,embedding_dimension=128,ollama_timeout_seconds=2,agent_timeout_seconds=12,dense_min_score=.4)
    vector=QdrantStore(settings.qdrant_url,":memory:",settings.embedding_model,128,client=QdrantClient(":memory:"))
    app=create_app(settings,agent_provider=OllamaProvider(settings.ollama_url,settings.ollama_model,transport=httpx.MockTransport(mock.handle)),embedding_provider=OllamaEmbeddings(settings.ollama_url,settings.embedding_model,128,transport=httpx.MockTransport(embed.handle)),vector_store=vector,celery_broker_override="memory://",start_dispatcher=False)
    Base.metadata.create_all(app.state.engine);seed(app.state.session_factory)
    with TestClient(app) as c:yield app,c,mock,embed

def get_job(app,resource):
    with app.state.session_factory() as db:
        return db.scalar(select(BackgroundTask).where(BackgroundTask.resource_id==resource))
def process(app,resource):
    t=get_job(app,resource)
    return app.state.task_executor.process(t.id,t.kind)
def expire(app,resource):
    with app.state.session_factory() as db:
        db.execute(update(BackgroundTask).where(BackgroundTask.resource_id==resource).values(lease_until=now()-timedelta(seconds=1),publish_after=now()-timedelta(seconds=1)));db.commit()
def until(fn,seconds=12):
    deadline=monotonic()+seconds
    while monotonic()<deadline:
        if fn():return
        sleep(.1)
    pytest.fail("condition not reached")
def test_celery_memory_worker_real_dispatch(setup):
    app,c,m,e=setup;h=login(c)
    rid=start(c,h,new(c,h),"Investigate order AUR-1001")
    u=upload(c,h,b"Refund requests are processed within thirty days.",name="policies.txt")
    assert u.status_code==202,u.text
    jid=u.json()["job"]["id"]
    assert get_job(app,rid).status==get_job(app,jid).status=="queued"
    with start_worker(app.state.celery,perform_ping_check=False,pool="solo",queues=["resolveai.agent","resolveai.ingestion","resolveai.maintenance"],loglevel="WARNING"):
        assert app.state.task_store.dispatch(app.state.task_publisher)==2
        until(lambda:get_job(app,rid).status=="succeeded" and get_job(app,jid).status=="succeeded")
    assert c.get("/api/v1/executions/"+rid,headers=h).json()["status"]=="completed"
    assert c.get("/api/v1/knowledge/jobs/"+jid,headers=h).json()["status"]=="succeeded"
    assert c.get("/api/v1/reliability/status",headers=h).json()["counts"]["succeeded"]==2
    assert process(app,rid)=="ignored"

def test_retry_then_success_and_dead_letter(setup):
    app,c,m,e=setup;h=login(c);m.mode="unavailable"
    rid=start(c,h,new(c,h),"Investigate order AUR-1001")
    assert process(app,rid)=="retry_wait"
    assert get_job(app,rid).attempts==1
    assert process(app,rid)=="ignored"
    sleep(.2);m.mode="normal"
    assert process(app,rid)=="succeeded"
    detail=c.get("/api/v1/executions/"+rid,headers=h).json()
    assert detail["error_code"] is None and sum(x["event_type"]=="retry" for x in detail["events"])==1
    m.mode="unavailable";rid2=start(c,h,new(c,h),"Investigate order AUR-1001")
    assert process(app,rid2)=="retry_wait";sleep(.2)
    assert process(app,rid2)=="dead"
    t=get_job(app,rid2);assert t.attempts==2 and t.error_code=="model_unavailable"
    assert app.state.task_store.dispatch(app.state.task_publisher)==1
    assert get_job(app,rid2).dead_letter_published
    assert app.state.task_store.dispatch(app.state.task_publisher)==0

def test_publish_failure_and_lease_fencing(setup):
    app,c,m,e=setup;h=login(c);rid=start(c,h,new(c,h),"Investigate order AUR-1001");t=get_job(app,rid)
    class Down:
        def send(self,*args):raise OSError("broker down")
    assert app.state.task_store.dispatch(Down())==0
    assert get_job(app,rid).publish_failures==1
    store=app.state.task_store
    with ThreadPoolExecutor(max_workers=4) as pool:
        claims=list(pool.map(lambda _:store.claim(t.id,"agent"),range(4)))
    assert sum(x is not None for x in claims)==1
    old=next(x for x in claims if x)
    expire(app,rid)
    fresh=store.claim(t.id,"agent")
    assert fresh and fresh.attempt==2 and fresh.token!=old.token
    token=current_claim.set(old)
    try:
        with app.state.session_factory() as db:
            with pytest.raises(LeaseLost):fence(db,rid)
        assert not store.renew(old)
    finally:current_claim.reset(token)
    expire(app,rid)
    assert process(app,rid)=="dead"
    assert get_job(app,rid).error_code=="attempts_exhausted"

def test_reconcile_precommitted_approval_no_duplicate(setup):
    app,c,m,e=setup;h=login(c);rid=start(c,h,new(c,h),"Request refund AUR-1001");t=get_job(app,rid)
    claim=app.state.task_store.claim(t.id,"agent")
    # Simulate SIGKILL after the domain transaction but before SQL task settlement.
    tok=current_claim.set(claim)
    try:app.state.agent_runner.run(rid)
    finally:current_claim.reset(tok)
    details=c.get("/api/v1/executions/"+rid,headers=h).json()
    assert details["status"]=="awaiting_approval",details
    expire(app,rid)
    assert process(app,rid)=="succeeded"
    with app.state.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Approval).where(Approval.execution_id==rid))==1
        assert db.scalar(select(func.count()).select_from(Refund))==0
    assert process(app,rid)=="ignored"

def test_queued_cancel_and_workspace_isolation(setup):
    app,c,m,e=setup;h=login(c);other=login(c,"northstar");rid=start(c,h,new(c,h),"Investigate order AUR-1001");t=get_job(app,rid)
    assert c.get("/api/v1/reliability/jobs",headers=other).json()["total"]==0
    assert c.post("/api/v1/reliability/jobs/"+t.id+"/cancel",headers=other).status_code==404
    assert c.post("/api/v1/reliability/jobs/"+t.id+"/cancel",headers=h).status_code==202
    assert process(app,rid)=="cancelled"
    assert c.get("/api/v1/executions/"+rid,headers=h).json()["status"]=="cancelled"
    assert not m.calls

def test_ingestion_retry_and_previous_active_version(setup):
    app,c,m,e=setup;h=login(c)
    u=upload(c,h,b"Refund policy allows returns within thirty days.",name="policy.txt");assert u.status_code==202,u.text
    j=u.json();assert process(app,j["job"]["id"])=="succeeded"
    v=c.post("/api/v1/knowledge/documents/"+j["document_id"]+"/versions",headers=h,files={"file":("policy.txt",b"Refund policy allows returns within sixty days.")})
    assert v.status_code==202,v.text
    jid=v.json()["job"]["id"];e.fail=True
    assert process(app,jid)=="retry_wait"
    detail=c.get("/api/v1/knowledge/documents/"+j["document_id"],headers=h).json()
    assert detail["active_version"]["number"]==1
    sleep(.2);e.fail=False
    assert process(app,jid)=="succeeded"
    assert c.get("/api/v1/knowledge/documents/"+j["document_id"],headers=h).json()["active_version"]["number"]==2

def test_local_model_fallback_and_circuit():
    from dataclasses import replace
    s=replace(Settings(),fallback_model="fallback:local",breaker_failures=1,breaker_cooldown_seconds=10)
    p=MockOllama();f=MockOllama();p.mode="unavailable";clock=[0.]
    r=ResilientProvider(s,primary=OllamaProvider(s.ollama_url,s.ollama_model,transport=httpx.MockTransport(p.handle)),fallback=OllamaProvider(s.ollama_url,s.fallback_model,transport=httpx.MockTransport(f.handle)),clock=lambda:clock[0])
    assert r.classify("Investigate order AUR-1001").fallback_used
    assert r.classify("Investigate order AUR-1001").model=="fallback:local" and len(p.calls)==1
    clock[0]=11.;p.mode="normal"
    assert not r.classify("Investigate order AUR-1001").fallback_used
    assert len(p.calls)==2

def test_cache_hits_version_scope_and_failure(setup):
    import fakeredis
    app,c,m,e=setup;app.state.cache.client=fakeredis.FakeRedis(decode_responses=True)
    h=login(c);other=login(c,"northstar")
    u=upload(c,h,b"Refund policy allows returns within thirty days.",name="policy.txt");assert u.status_code==202,u.text
    j=u.json();assert process(app,j["job"]["id"])=="succeeded"
    a=search(c,h,"refund policy returns",mode="dense");calls=e.calls
    b=search(c,h,"refund policy returns",mode="dense")
    assert a==b and e.calls==calls and a["results"]
    assert not search(c,other,"refund policy returns",mode="dense")["results"]
    metrics=c.get("/api/v1/reliability/status",headers=h).json()["cache"]["metrics"]
    assert metrics["ranking"]["hit"]>=1 and metrics["ranking"]["miss"]>=1
    # Cache is expendable; next version cannot reuse old ranking or expose superseded chunks.
    v=c.post("/api/v1/knowledge/documents/"+j["document_id"]+"/versions",headers=h,files={"file":("policy.txt",b"Refund policy allows returns within sixty days.")})
    assert v.status_code==202,v.text
    assert process(app,v.json()["job"]["id"])=="succeeded"
    new=search(c,h,"refund policy returns",mode="dense")
    assert new["results"] and all(x["version"]==2 for x in new["results"])
    class Broken:
        def __getattr__(self,name):raise ConnectionError("cache is offline")
    app.state.cache.client=Broken()
    assert search(c,h,"refund policy returns",mode="dense")["results"]

def test_rollback_when_queue_capacity_exceeded(setup):
    from dataclasses import replace
    app,c,m,e=setup;h=login(c)
    app.state.task_store.settings=replace(app.state.task_store.settings,task_pending_limit=1)
    a=start(c,h,new(c,h),"Investigate order AUR-1001")
    cid=new(c,h)
    r=c.post("/api/v1/conversations/"+cid+"/executions",headers=h,json={"message":"Investigate order AUR-1001"})
    assert r.status_code==429,r.text
    assert not c.get("/api/v1/conversations/"+cid,headers=h).json()["executions"]
    assert c.get("/api/v1/reliability/jobs",headers=h).json()["total"]==1
    assert process(app,a)=="succeeded"
    assert c.post("/api/v1/conversations/"+cid+"/executions",headers=h,json={"message":"Investigate order AUR-1001"}).status_code==202

def test_recovery_after_completed_domain_commit(setup):
    app,c,m,e=setup;h=login(c);rid=start(c,h,new(c,h),"Investigate order AUR-1001");t=get_job(app,rid)
    claim=app.state.task_store.claim(t.id,"agent")
    tok=current_claim.set(claim)
    try:app.state.agent_runner.run(rid)
    finally:current_claim.reset(tok)
    assert c.get("/api/v1/executions/"+rid,headers=h).json()["status"]=="completed"
    calls=len(m.calls);expire(app,rid)
    assert process(app,rid)=="succeeded" and len(m.calls)==calls
    with app.state.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Message).where(Message.execution_id==rid,Message.role=="assistant"))==1

def test_shared_login_limit_cache_fixture(setup):
    import fakeredis
    app,c,m,e=setup
    server=fakeredis.FakeServer()
    from app.workers.cache import Cache
    s=app.state.task_store.settings
    a=Cache(s,fakeredis.FakeRedis(server=server,decode_responses=True));b=Cache(s,fakeredis.FakeRedis(server=server,decode_responses=True))
    assert a.login_allowed("test-client",2)
    assert b.login_allowed("test-client",2)
    assert a.login_allowed("test-client",2) is False
    assert b.login_allowed("other-client",2)
