"""Phase 6: measured SQL aggregates, metadata isolation and current citation authorization."""
from datetime import timedelta
from sqlalchemy import select,insert,update
from app.models.entities import User,uid,now
from app.models.knowledge import Document
from app.models.agent import AgentExecution as Run
from test_rag import setup,login,add,search
from test_agent import new,start,wait
from test_reliability import setup as queue_setup,process

def get(c,h,path):
    r=c.get("/api/v1/console/"+path,headers=h)
    assert r.status_code==200,r.text
    return r.json()

def test_empty_metrics_and_validated_filters(setup):
    app,c,m,e=setup;h=login(c)
    assert c.get("/api/v1/console/summary").status_code==401
    s=get(c,h,"summary?days=7")
    assert s["scope"]=="workspace" and s["timezone"]=="UTC"
    assert s["runs"]["total"]==s["runs"]["terminal"]==0
    assert s["runs"]["completion_rate"] is None
    assert s["runs"]["latency"]=={"samples":0,"p50_ms":None,"p95_ms":None}
    assert len(s["activity"])==7 and all(x["completed"]==0 for x in s["activity"])
    assert s["models"]==[] and s["retrieval"]["total"]==0
    assert c.get("/api/v1/console/summary?days=0",headers=h).status_code==422
    assert c.get("/api/v1/console/summary?days=91",headers=h).status_code==422
    assert c.get("/api/v1/console/executions?status=unknown",headers=h).status_code==422
    assert c.get("/api/v1/console/retrievals?limit=101",headers=h).status_code==422

def test_sql_counts_percentiles_days_and_pagination(setup):
    app,c,m,e=setup;h=login(c);customer=login(c,role="customer")
    # Controlled historical fixtures, not demo dashboard data. Exact timing values test
    # aggregation independently of wall-clock model performance.
    cases=[(h,"completed",100,0,3,2,"model-a"),(h,"failed",200,0,4,1,"model-a"),(customer,"cancelled",400,1,0,0,"model-b"),(h,"completed",1000,9,10,1,"model-a")]
    with app.state.session_factory() as db:
        admin=db.scalar(select(User).where(User.email=="admin@aurora.test"));cust=db.scalar(select(User).where(User.email=="customer@aurora.test"))
        ids=[]
    for auth,state,ms,age,i,o,model in cases:
        cid=new(c,auth);r_id=uid();ids.append(r_id)
        with app.state.session_factory() as db:
            u=db.scalar(select(User).where(User.id== (admin.id if auth==h else cust.id)))
            ts=now()-timedelta(days=age)
            db.execute(insert(Run).values(id=r_id,tenant_id=u.tenant_id,user_id=u.id,conversation_id=cid,correlation_id="metric-"+str(age),status=state,active_marker=None,model=model,duration_ms=ms,input_tokens=i,output_tokens=o,created_at=ts,finished_at=ts))
            db.commit()
    s=get(c,h,"summary?days=7")
    assert s["runs"]["total"]==3 and s["runs"]["completion_rate"]==33.3
    assert s["runs"]["latency"]=={"samples":3,"p50_ms":200,"p95_ms":400}
    assert s["runs"]["input_tokens"]==7 and s["runs"]["output_tokens"]==3
    assert sum(x["completed"] for x in s["activity"])==1
    assert s["models"][0]=={"model":"model-a","runs":2,"runs_with_tokens":2,"input_tokens":7,"output_tokens":3}
    assert get(c,h,"summary?days=30")["runs"]["total"]==4
    assert get(c,customer,"summary")["runs"]["total"]==1
    assert get(c,h,"executions?status=failed")["items"][0]["id"]==ids[1]
    assert get(c,h,"executions?model=model-b")["total"]==1
    assert get(c,h,"executions?q="+ids[0][:8])["total"]==1
    assert get(c,h,"executions?q=%25")["total"]==0
    x=get(c,h,"executions?limit=1");y=get(c,h,"executions?limit=1&offset=1")
    assert x["total"]==y["total"]==3 and x["items"][0]["id"]!=y["items"][0]["id"]

def test_real_rag_execution_metadata_and_owner_evidence(setup):
    app,c,m,e=setup;h=login(c);operator=login(c,role="operator");manager=login(c,role="manager");auditor=login(c,role="auditor");other=login(c,"northstar")
    add(c,h,b"# Policy\nRefund policy allows returns within thirty days. Refund requests use a receipt.",name="policy.md")
    rid=start(c,operator,new(c,operator),"What is the refund policy?")
    real=wait(c,operator,rid)
    assert real["status"]=="completed" and real["outcome"]=="knowledge_answered",real
    s=get(c,manager,"summary")
    assert s["retrieval"]["statuses"]["ok"]==1 and s["runs"]["input_tokens"]==42 and s["runs"]["output_tokens"]==5
    assert s["current"]["active_documents"]==1
    t=get(c,operator,"retrievals")["items"][0]
    detail=get(c,operator,"retrievals/"+t["id"])
    assert detail["owned"] and detail["evidence"] and "thirty days" in detail["evidence"][0]["excerpt"]
    assert detail["evidence"][0]["dense_score"] is not None
    for reviewer in (h,manager,auditor):
        r=get(c,reviewer,"executions/"+rid)
        assert not r["owned"] and r["conversation_id"] is None
        assert r["tools"] and r["events"] and not any("payload" in x or "snapshot" in x for x in r["events"])
        assert not any("result" in x or "arguments" in x for x in r["tools"])
        assert "result" not in r and "order_reference" not in r and "user_id" not in r
        restricted=get(c,reviewer,"retrievals/"+t["id"])
        assert restricted["evidence"] is None and restricted["withheld"] is None
        assert "thirty days" not in str(restricted)
    assert get(c,other,"summary")["runs"]["total"]==0
    assert c.get("/api/v1/console/executions/"+rid,headers=other).status_code==404
    assert c.get("/api/v1/console/retrievals/"+t["id"],headers=other).status_code==404
    customer=login(c,role="customer")
    assert get(c,customer,"executions")["total"]==0
    assert c.get("/api/v1/console/executions/"+rid,headers=customer).status_code==404
    assert c.get("/api/v1/console/retrievals/"+t["id"],headers=customer).status_code==404
    a=get(c,operator,"executions/"+rid+"?limit=2")
    b=get(c,operator,"executions/"+rid+"?limit=2&event_offset=2")
    assert a["conversation_id"] and a["event_total"]>2 and len(a["events"])==2
    assert a["events"][-1]["sequence"]<b["events"][0]["sequence"]
    assert get(c,h,"retrievals?status=not_found")["total"]==0

def test_citation_permissions_and_document_scope_change(setup):
    app,c,m,e=setup;h=login(c);customer=login(c,role="customer")
    public=add(c,h,b"# Refund policy\nRefunds can be requested within thirty days with receipt.",name="public.md",audience="tenant")
    staff=add(c,h,b"# Internal manual\nConfidential manager checklist.",name="staff.md",audience="staff")
    rid=start(c,customer,new(c,customer),"What is the refund policy?")
    wait(c,customer,rid)
    t=get(c,customer,"retrievals")["items"][0]
    before=get(c,customer,"retrievals/"+t["id"])
    assert before["evidence"] and all(x["document_id"]==public for x in before["evidence"])
    assert get(c,customer,"summary")["current"]["active_documents"]==1
    assert get(c,h,"summary")["current"]["active_documents"]==2
    with app.state.session_factory() as db:
        db.execute(update(Document).where(Document.id==public).values(audience="staff"));db.commit()
    after=get(c,customer,"retrievals/"+t["id"])
    assert after["evidence"]==[] and after["withheld"]==len(before["evidence"])
    assert get(c,customer,"summary")["current"]["active_documents"]==0
    assert get(c,customer,"summary")["current"]["active_chunks"]==0

def test_retrieval_empty_tool_vs_standalone_lab(setup):
    app,c,m,e=setup;h=login(c)
    assert search(c,h,"refund policy")["status"]=="insufficient_evidence"
    assert get(c,h,"summary")["retrieval"]["total"]==0
    rid=start(c,h,new(c,h),"What is the refund policy?")
    real=wait(c,h,rid)
    assert real["status"]=="completed" and real["outcome"]=="insufficient_evidence"
    s=get(c,h,"summary");assert s["retrieval"]["statuses"]["not_found"]==1
    t=get(c,h,"retrievals?status=not_found")["items"][0]
    assert get(c,h,"retrievals/"+t["id"])["evidence"]==[]

def test_queued_approval_join_and_latency_exclusion(queue_setup):
    app,c,m,e=queue_setup;h=login(c);manager=login(c,role="manager")
    rid=start(c,h,new(c,h),"Request refund AUR-1001")
    assert process(app,rid)=="succeeded"
    s=get(c,manager,"summary")
    assert s["runs"]["statuses"]["awaiting_approval"]==1 and s["current"]["pending_approvals"]==1
    assert s["runs"]["terminal"]==0 and s["current"]["task_counts"]["succeeded"]==1
    r=get(c,manager,"executions/"+rid)
    assert r["task"]["attempts"]==1 and r["task"]["status"]=="succeeded"
    assert r["approval"]["status"]=="pending"
    assert get(c,manager,"executions?status=awaiting_approval")["total"]==1
    assert get(c,manager,"executions?status=running")["total"]==0
    approval=c.get("/api/v1/approvals/"+r["approval"]["id"],headers=manager).json()
    decision=c.post("/api/v1/approvals/"+approval["id"]+"/decision",headers=manager,json={"decision":"approve","digest":approval["digest"]})
    assert decision.status_code==200,decision.text
    s=get(c,manager,"summary")
    assert s["runs"]["statuses"]["completed"]==1 and s["current"]["pending_approvals"]==0
    assert s["runs"]["latency"]["samples"]==0
    assert s["runs"]["input_tokens"]==s["runs"]["output_tokens"]==0
