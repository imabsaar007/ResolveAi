"""Real MCP sessions, graph pause/resume, synthetic refund transaction and recovery."""
import asyncio,concurrent.futures
from datetime import timedelta
import pytest
from sqlalchemy import select,func
from fastapi.testclient import TestClient
from fastapi import HTTPException
from mcp.shared.memory import create_connected_server_and_client_session
from app.main import create_app
from app.core.config import Settings
from app.core.database import Base
from app.models.entities import User,Order,Payment,AuditLog,now
from app.models.agent import AgentExecution
from app.models.approval import Approval,Refund,CustomerNotification
from app.mcp_tools.server import make_server,Actor
from app.seed import seed
from test_agent import login,new,start,wait,event_data

@pytest.fixture
def setup(tmp_path):
    settings=Settings(database_url=f"sqlite:///{tmp_path/'approval.db'}",approval_minutes=5)
    app=create_app(settings)
    Base.metadata.create_all(app.state.engine);seed(app.state.session_factory)
    with TestClient(app) as client:yield app,client

def request(c,h,reference="AUR-1001"):
    cid=new(c,h);run=start(c,h,cid,"Request refund "+reference)
    events=event_data(c.get(f"/api/v1/executions/{run}/stream",headers=h))
    assert events[-1]["event_type"]=="paused",events
    id=events[-1]["payload"]["approval_id"]
    a=c.get("/api/v1/approvals/"+id,headers=h).json();assert a["status"]=="pending"
    return cid,run,a,events
def decision(c,h,a,what="approve",note="",digest=None):
    return c.post("/api/v1/approvals/"+a["id"]+"/decision",headers=h,json={"decision":what,"digest":digest or a["digest"],"note":note})
def counts(app):
    with app.state.session_factory() as db:
        return tuple(db.scalar(select(func.count()).select_from(m)) for m in (Refund,CustomerNotification))
def payment(app,ref="AUR-1001"):
    with app.state.session_factory() as db:
        return db.scalar(select(Payment.status).join(Order,Payment.order_id==Order.id).where(Order.reference==ref))

def test_pause_mcp_approval_atomic_receipt_and_sse_replay(setup):
    app,c=setup;customer=login(c,role="customer");manager=login(c,role="manager")
    cid,run,a,events=request(c,customer)
    assert a["amount_minor"]==399900 and a["evidence"]["policy_version"]=="demo-delayed-refund-v1"
    assert payment(app)=="captured" and counts(app)==(0,0)
    assert c.get(f"/api/v1/executions/{run}",headers=customer).json()["status"]=="awaiting_approval"
    assert c.post(f"/api/v1/conversations/{cid}/executions",headers=customer,json={"message":"Track shipment AUR-1001"}).status_code==409
    r=decision(c,manager,a);assert r.status_code==200,r.text
    obj=r.json();assert obj["status"]=="executed" and obj["receipt"]["simulated"] is True
    assert payment(app)=="refunded" and counts(app)==(1,1)
    retry=decision(c,manager,a);assert retry.json()["receipt"]["id"]==obj["receipt"]["id"] and counts(app)==(1,1)
    final=wait(c,customer,run);assert final["outcome"]=="refund_executed" and "no real money" in final["result"]
    assert [t["name"] for t in final["tools"]]==["check_refund_eligibility","propose_refund","execute_refund"]
    replay=event_data(c.get(f"/api/v1/executions/{run}/stream?after={events[-1]['sequence']}",headers=customer))
    assert replay[-1]["event_type"]=="done"
    assert "".join(x["payload"]["text"] for x in replay if x["event_type"]=="delta")==final["result"]
    assert c.get("/api/v1/notifications",headers=customer).json()["total"]==1
    other=login(c,"northstar",role="customer")
    assert c.get("/api/v1/notifications",headers=other).json()["total"]==0
    with app.state.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action=="refund.executed"))==1

def test_authorization_digest_self_review_and_duplicate_proposals(setup):
    app,c=setup;admin=login(c);operator=login(c,role="operator");customer=login(c,role="customer");manager=login(c,role="manager");north=login(c,"northstar")
    _,run,a,_=request(c,admin)
    assert decision(c,admin,a).status_code==403
    for h in (operator,customer):assert decision(c,h,a).status_code==403
    assert decision(c,north,a).status_code==404
    assert c.get("/api/v1/approvals/"+a["id"],headers=north).status_code==404
    assert c.get("/api/v1/approvals/"+a["id"],headers=customer).status_code==404
    assert decision(c,manager,a,digest="0"*64).status_code==409
    duplicate=wait(c,operator,start(c,operator,new(c,operator),"Request refund AUR-1001"))
    assert duplicate["outcome"]=="refund_not_proposed"
    assert counts(app)==(0,0)

@pytest.mark.parametrize("action",["reject","clarification"])
def test_rejection_and_clarification(setup,action):
    app,c=setup;customer=login(c,role="customer");manager=login(c,role="manager")
    _,run,a,_=request(c,customer)
    assert decision(c,manager,a,action).status_code==422
    r=decision(c,manager,a,action,"Verify carrier evidence.");assert r.status_code==200,r.text
    assert r.json()["status"]==("rejected" if action=="reject" else "clarification")
    assert wait(c,customer,run)["status"]=="completed"
    assert decision(c,manager,a).status_code==409
    assert payment(app)=="captured" and counts(app)==(0,0)

def test_expiry_and_cancel(setup):
    app,c=setup;customer=login(c,role="customer");manager=login(c,role="manager")
    _,run,a,_=request(c,customer)
    with app.state.session_factory() as db:
        row=db.get(Approval,a["id"]);row.expires_at=now()-timedelta(seconds=1);db.commit()
    # Expiry is checked before digest or execution.
    assert c.get("/api/v1/approvals/"+a["id"],headers=customer).json()["status"]=="expired"
    assert wait(c,customer,run)["outcome"]=="refund_expired"
    _,run,b,_=request(c,customer)
    assert c.post(f"/api/v1/executions/{run}/cancel",headers=customer).json()["status"]=="cancelled"
    assert decision(c,manager,b).status_code==409 and counts(app)==(0,0)

def test_business_state_change_blocks_approval(setup):
    app,c=setup;customer=login(c,role="customer");manager=login(c,role="manager")
    _,run,a,_=request(c,customer)
    with app.state.session_factory() as db:
        row=db.scalar(select(Order).where(Order.reference=="AUR-1001"));row.status="delivered";db.commit()
    r=decision(c,manager,a);assert r.status_code==200,r.text
    assert r.json()["status"]=="blocked" and wait(c,customer,run)["outcome"]=="refund_blocked"
    assert payment(app)=="captured" and counts(app)==(0,0)

def test_ineligible_and_foreign_requests_are_read_only(setup):
    app,c=setup;h=login(c,role="customer")
    for ref,outcome in [("AUR-1007","refund_ineligible"),("AUR-1002","not_found"),("NOR-1001","not_found")]:
        r=wait(c,h,start(c,h,new(c,h),"Request refund "+ref));assert r["outcome"]==outcome,r
    assert c.get("/api/v1/approvals",headers=h).json()["total"]==0
    assert counts(app)==(0,0)

def test_restart_preserves_pause_and_concurrent_approval_replays(setup):
    app,c=setup;customer=login(c,role="customer");manager=login(c,role="manager");admin=login(c)
    _,run,a,_=request(c,customer)
    runner=app.state.agent_runner;runner.stop();runner.start()
    assert c.get(f"/api/v1/executions/{run}",headers=customer).json()["status"]=="awaiting_approval"
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda h:decision(c,h,a),[manager,admin]))
    assert all(r.status_code==200 for r in results),[r.text for r in results]
    assert results[0].json()["receipt"]["id"]==results[1].json()["receipt"]["id"]
    assert counts(app)==(1,1)

def test_real_mcp_protocol_discovery_schema_and_context_boundary(setup):
    app,c=setup;h=login(c,role="customer");u=c.get("/api/v1/auth/me",headers=h).json()
    async def test():
        server=make_server(app.state.session_factory,app.state.knowledge,app.state.approvals,lambda:Actor(u["tenant_id"],u["id"]))
        async with create_connected_server_and_client_session(server) as client:
            tools=(await client.list_tools()).tools
            assert "get_customer" in {t.name for t in tools} and "execute_refund" not in {t.name for t in tools}
            assert "propose_refund" not in {t.name for t in tools}
            assert all(t.inputSchema and t.outputSchema for t in tools)
            result=await client.call_tool("get_order",{"reference":"AUR-1001"})
            assert not result.isError and result.structuredContent["found"]
            foreign=await client.call_tool("get_order",{"reference":"NOR-1001"})
            assert foreign.structuredContent=={"found":False}
            invalid=await client.call_tool("get_order",{"reference":"AUR-1001","tenant_id":"anything"})
            assert invalid.isError
            bad=await client.call_tool("execute_refund",{"approval_id":"x","digest":"0"*64})
            assert bad.isError or bad.structuredContent.get("http_status")==403
    asyncio.run(test())

def test_notification_failure_rolls_back_entire_refund_transaction(setup):
    from sqlalchemy import event
    app,c=setup;customer=login(c,role="customer");manager=login(c,role="manager")
    _,run,a,_=request(c,customer)
    def fail(*args):raise RuntimeError("synthetic notification persistence failure")
    event.listen(CustomerNotification,"before_insert",fail)
    try:
        r=decision(c,manager,a);assert r.status_code==503,r.text
        assert payment(app)=="captured" and counts(app)==(0,0)
        assert c.get("/api/v1/approvals/"+a["id"],headers=manager).json()["status"]=="pending"
        assert c.get(f"/api/v1/executions/{run}",headers=customer).json()["status"]=="awaiting_approval"
    finally:event.remove(CustomerNotification,"before_insert",fail)
    r=decision(c,manager,a);assert r.status_code==200 and counts(app)==(1,1)

def test_optional_stdio_mcp_real_transport(setup):
    import os,sys
    from mcp import ClientSession,StdioServerParameters
    from mcp.client.stdio import stdio_client
    app,c=setup;h=login(c,role="customer")
    settings=app.state.agent_runner.settings
    env={**os.environ,"DATABASE_URL":settings.database_url,"JWT_SECRET":settings.jwt_secret,"MCP_ACCESS_TOKEN":h["Authorization"].split(" ",1)[1],"QDRANT_LOCAL_PATH":":memory:"}
    async def run():
        params=StdioServerParameters(command=sys.executable,args=["-m","app.mcp_tools.stdio"],env=env)
        async with stdio_client(params) as (read,write):
            async with ClientSession(read,write) as session:
                await session.initialize()
                names={x.name for x in (await session.list_tools()).tools}
                assert len(names)==7 and "execute_refund" not in names
                r=await session.call_tool("get_order",{"reference":"AUR-1001"})
                assert r.structuredContent["found"] and r.structuredContent["reference"]=="AUR-1001"
                assert c.post("/api/v1/auth/logout").status_code==204
                denied=await session.call_tool("get_order",{"reference":"AUR-1001"})
                assert denied.isError or (denied.structuredContent and denied.structuredContent.get("http_status")==401)
    asyncio.run(run())
