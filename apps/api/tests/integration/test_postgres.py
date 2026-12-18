"""Opt-in real PostgreSQL checks, always a new random schema in a test-only DB."""
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4
from datetime import timedelta
import pytest
from sqlalchemy import create_engine,text,select,func
from sqlalchemy.engine import make_url
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from app.main import create_app
from app.core.config import Settings
from app.core.database import create_database
from app.models.entities import now,Order,Payment,AuthSession,RefreshToken,Organization,User
from app.models.approval import Approval,Refund,CustomerNotification
from app.models.task import BackgroundTask
from app.seed import seed,PASSWORD
from app.auth.security import refresh_digest

@pytest.fixture
def database(monkeypatch):
    value=os.getenv("RESOLVEAI_TEST_POSTGRES_URL")
    if not value:pytest.skip("Set RESOLVEAI_TEST_POSTGRES_URL for actual PostgreSQL integration")
    url=make_url(value)
    if url.drivername!="postgresql+psycopg" or url.host not in {"127.0.0.1","localhost","postgres"} or not url.database or not url.database.startswith("resolveai_test") or url.query:
        pytest.fail("Use a local disposable PostgreSQL database named resolveai_test* with no URL query parameters")
    schema="resolveai_it_"+uuid4().hex
    base=create_engine(url)
    with base.begin() as conn:conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    isolated=url.update_query_dict({"options":"-csearch_path="+schema}).render_as_string(hide_password=False)
    monkeypatch.setenv("DATABASE_URL",isolated)
    cfg=Config(str(Path(__file__).parents[2]/"alembic.ini"))
    cfg.set_main_option("script_location",str(Path(__file__).parents[2]/"migrations"))
    try:yield isolated,cfg
    finally:
        with base.begin() as conn:conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        base.dispose()

def sign(c,role="admin",org="aurora"):
    r=c.post("/api/v1/auth/login",json={"organization":org,"email":f"{role}@{org}.test","password":PASSWORD})
    assert r.status_code==200,r.text
    return {"Authorization":"Bearer "+r.json()["access_token"]}

def proposal(c,headers,reference):
    con=c.post("/api/v1/conversations",headers=headers,json={});assert con.status_code==201,con.text
    r=c.post("/api/v1/conversations/"+con.json()["id"]+"/executions",headers=headers,json={"message":"Request refund "+reference});assert r.status_code==202,r.text
    return r.json()["id"]

def poll(c,headers,run,status,timeout=15):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        r=c.get("/api/v1/executions/"+run,headers=headers);assert r.status_code==200,r.text
        d=r.json()
        if d["status"]==status:return d
        if d["status"] in {"failed","cancelled","completed"}:pytest.fail(str(d))
        time.sleep(.05)
    pytest.fail("execution polling timeout")

def test_upgrade_from_seeded_0007_and_alembic_check(database):
    url,cfg=database;command.upgrade(cfg,"0007")
    engine,factory=create_database(url)
    org,actor,customer,order=(str(uuid4()) for _ in range(4))
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO organizations (id,slug,name) VALUES (:id,'legacy','Legacy')"),{"id":org})
        conn.execute(text("INSERT INTO users (id,tenant_id,email,name,role,password_hash) VALUES (:id,:org,'admin@legacy.test','Legacy admin','admin','fixture')"),{"id":actor,"org":org})
        conn.execute(text("INSERT INTO customers (id,tenant_id,name,email,joined_at) VALUES (:id,:org,'Legacy customer','customer@legacy.test',:ts)"),{"id":customer,"org":org,"ts":now()})
        conn.execute(text("INSERT INTO orders (id,tenant_id,customer_id,reference,status,total_minor,currency,created_at) VALUES (:id,:org,:c,'LEG-1001','delayed',100,'INR',:ts)"),{"id":order,"org":org,"c":customer,"ts":now()})
        conn.execute(text("INSERT INTO refresh_tokens (id,user_id,digest,expires_at) VALUES (:id,:actor,:digest,:expires)"),{"id":str(uuid4()),"actor":actor,"digest":"a"*64,"expires":now()+timedelta(days=1)})
    command.upgrade(cfg,"head")
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM orders")).scalar_one()==1
        assert conn.execute(text("SELECT data_mode FROM organizations WHERE id=:id"),{"id":org}).scalar_one()=="demo"
        assert conn.execute(text("SELECT revoked_at FROM refresh_tokens WHERE digest=:d"),{"d":"a"*64}).scalar_one() is not None
    command.check(cfg);engine.dispose()

@pytest.fixture
def pg_app(database):
    url,cfg=database;command.upgrade(cfg,"head")
    app=create_app(Settings(database_url=url,agent_timeout_seconds=12,ollama_timeout_seconds=2))
    seed(app.state.session_factory)
    with TestClient(app) as c:yield app,c

def test_postgres_concurrent_refresh_replay_revokes_family(pg_app):
    app,c=pg_app;h=sign(c);raw=c.cookies.get("resolveai_refresh")
    # Do not enter duplicate lifespans on a running app; create individual HTTP clients without context.
    def rotate(_):
        client=TestClient(app)
        try:return client.post("/api/v1/auth/refresh",headers={"Cookie":"resolveai_refresh="+raw})
        finally:client.close()
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(rotate,range(2)))
    assert sorted(r.status_code for r in results)==[200,401],[r.text for r in results]
    winner=next(r for r in results if r.status_code==200)
    assert c.get("/api/v1/auth/me",headers=h).status_code==401
    assert c.get("/api/v1/auth/me",headers={"Authorization":"Bearer "+winner.json()["access_token"]}).status_code==401
    with app.state.session_factory() as db:
        t=db.scalar(select(RefreshToken).where(RefreshToken.digest==refresh_digest(raw)))
        assert db.get(AuthSession,t.session_id).revoked_at is not None

def test_postgres_refund_replay_is_exactly_one_ledger_commit(pg_app):
    app,c=pg_app;requester=sign(c,"customer");reviewer=sign(c,"manager");other=sign(c,"manager","northstar")
    run=proposal(c,requester,"AUR-1001");poll(c,requester,run,"awaiting_approval")
    approval=c.get("/api/v1/approvals",headers=reviewer).json()["items"][0]
    body={"decision":"approve","digest":approval["digest"],"note":""};path=f"/api/v1/approvals/{approval['id']}/decision"
    assert c.post(path,headers=other,json=body).status_code==404
    def decide(_):
        client=TestClient(app)
        try:return client.post(path,headers=reviewer,json=body)
        finally:client.close()
    with ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(decide,range(4)))
    assert all(r.status_code==200 for r in results),[r.text for r in results]
    receipts={r.json()["receipt"]["id"] for r in results};assert len(receipts)==1
    with app.state.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Refund))==1
        assert db.scalar(select(func.count()).select_from(CustomerNotification))==1
        assert db.scalar(select(Payment.status).join(Order,Order.id==Payment.order_id).where(Order.reference=="AUR-1001"))=="refunded"
    assert poll(c,requester,run,"completed")["outcome"]=="refund_executed"

def test_postgres_concurrent_task_claim_and_worker_commit(database):
    url,cfg=database;command.upgrade(cfg,"head")
    app=create_app(Settings(database_url=url,task_mode="celery",agent_timeout_seconds=12,ollama_timeout_seconds=2),
        celery_broker_override="memory://",start_dispatcher=False)
    seed(app.state.session_factory)
    with TestClient(app) as c:
        h=sign(c,"customer");run=proposal(c,h,"AUR-1001")
        with app.state.session_factory() as db:
            job=db.scalar(select(BackgroundTask).where(BackgroundTask.resource_id==run))
            id=job.id
        with ThreadPoolExecutor(max_workers=4) as pool:claims=list(pool.map(lambda _:app.state.task_store.claim(id,"agent"),range(4)))
        assert sum(x is not None for x in claims)==1
        # Simulate claimed worker crash: force its lease expired in this test schema only.
        with app.state.session_factory() as db:
            t=db.get(BackgroundTask,id);t.lease_until=now()-timedelta(seconds=1);db.commit()
        assert app.state.task_executor.process(id,"agent")=="succeeded"
        assert app.state.task_executor.process(id,"agent")=="ignored"
        poll(c,h,run,"awaiting_approval")
        with app.state.session_factory() as db:
            t=db.get(BackgroundTask,id)
            assert t.attempts==2 and t.status=="succeeded"
            assert db.scalar(select(func.count()).select_from(Approval))==1
            assert db.scalar(select(func.count()).select_from(Refund))==0


def test_postgres_concurrent_historical_import(pg_app):
    from app.imports.provision import provision
    from app.models.imports import ImportBatch,ImportedOrder
    pw="HistoricalDemo!2026"
    raw=b"order_id,customer_id,created_at,order_status,total_minor,currency\no1,c1,2018-01-01T00:00:00Z,delivered,12345,BRL\n"
    app,c=pg_app
    provision(app.state.session_factory,"history","History","admin@history.test",pw,"BRL")
    auth=c.post("/api/v1/auth/login",json={"organization":"history","email":"admin@history.test","password":pw});assert auth.status_code==200,auth.text
    h={"Authorization":"Bearer "+auth.json()["access_token"]}
    def submit(_):
        client=TestClient(app)
        try:return client.post("/api/v1/imports",headers=h,files={"file":("batch.csv",raw,"text/csv")},data={"source":"csv","confirmed":"true"})
        finally:client.close()
    with ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(submit,range(4)))
    assert all(r.status_code==201 for r in results),[r.text for r in results]
    assert len({r.json()["id"] for r in results})==1
    assert sum(not r.json()["replayed"] for r in results)==1
    with app.state.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(ImportedOrder))==1
        assert db.scalar(select(func.count()).select_from(ImportBatch))==1
