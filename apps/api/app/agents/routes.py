"""Authenticated Phase 2 API and replayable SSE event feed."""
import json
from time import monotonic,sleep
from fastapi import APIRouter, Depends, Request, Query, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select,func,update
from app.models.agent import Conversation,AgentExecution,Message,AgentCheckpoint,ToolInvocation
from app.models.entities import now,AuthSession,User
from app.agents.contracts import ConversationCreate,ExecutionCreate,OrderArgs
from app.agents.runtime import owner_run,owner_conversation,run_dict,event_dict,TERMINAL
from app.agents.tools import TOOL_REGISTRY
from app.mcp_tools.registry import REGISTRY
from app.rag.contracts import SearchRequest
from app.services.operations import audit

def conversation_dict(c):
    return {"id":c.id,"title":c.title,"last_reference":c.last_reference,"updated_at":c.updated_at.isoformat()+"Z","created_at":c.created_at.isoformat()+"Z"}

def router_for(runner,db_session,current_user):
    router=APIRouter(prefix="/api/v1",tags=["agent"])
    @router.get("/agent/health")
    def agent_health(user=Depends(current_user)):
        return {**runner.provider.health(),"engine":"langgraph","read_only":False,"refund_approval_required":True,"mcp":True}
    @router.get("/agent/tools")
    def registry(user=Depends(current_user)):
        return {"items":[spec.public(name) for name,spec in REGISTRY.items()]}

    @router.post("/conversations",status_code=201)
    def create_conversation(data:ConversationCreate,db=Depends(db_session),user=Depends(current_user)):
        c=Conversation(tenant_id=user.tenant_id,user_id=user.id,title=data.title)
        db.add(c);db.commit()
        return conversation_dict(c)
    @router.get("/conversations")
    def list_conversations(db=Depends(db_session),user=Depends(current_user),limit:int=Query(30,ge=1,le=100),offset:int=Query(0,ge=0)):
        stmt=select(Conversation).where(Conversation.tenant_id==user.tenant_id,Conversation.user_id==user.id)
        rows=db.scalars(stmt.order_by(Conversation.updated_at.desc(),Conversation.id).limit(limit).offset(offset)).all()
        return {"items":[conversation_dict(c) for c in rows],"total":db.scalar(select(func.count()).select_from(stmt.subquery())),"limit":limit,"offset":offset}
    @router.get("/conversations/{id}")
    def get_conversation(id:str,db=Depends(db_session),user=Depends(current_user)):
        runner.approvals.expire_due()
        c=owner_conversation(db,user.id,user.tenant_id,id)
        runs=db.scalars(select(AgentExecution).where(AgentExecution.tenant_id==user.tenant_id,AgentExecution.user_id==user.id,AgentExecution.conversation_id==c.id).order_by(AgentExecution.created_at.desc(),AgentExecution.id).limit(50)).all()
        ids=[r.id for r in runs]
        rows=db.scalars(select(Message).where(Message.tenant_id==user.tenant_id,Message.execution_id.in_(ids)).order_by(Message.created_at,Message.id)).all() if ids else []
        return {**conversation_dict(c),"executions":[run_dict(r) for r in reversed(runs)],"messages":[{"id":m.id,"execution_id":m.execution_id,"role":m.role,"content":m.content,"created_at":m.created_at.isoformat()+"Z"} for m in rows]}

    @router.post("/conversations/{id}/executions",status_code=202)
    def start_execution(id:str,data:ExecutionCreate,request:Request,db=Depends(db_session),user=Depends(current_user)):
        runner.approvals.expire_due()
        c=owner_conversation(db,user.id,user.tenant_id,id)
        return runner.submit(db,user,c,data.message,request.state.correlation_id)

    @router.get("/executions")
    def executions(db=Depends(db_session),user=Depends(current_user),limit:int=Query(30,ge=1,le=100),offset:int=Query(0,ge=0)):
        stmt=select(AgentExecution).where(AgentExecution.tenant_id==user.tenant_id,AgentExecution.user_id==user.id)
        rows=db.scalars(stmt.order_by(AgentExecution.created_at.desc(),AgentExecution.id).limit(limit).offset(offset)).all()
        return {"items":[run_dict(r) for r in rows],"total":db.scalar(select(func.count()).select_from(stmt.subquery())),"limit":limit,"offset":offset}

    @router.get("/executions/{id}")
    def execution(id:str,db=Depends(db_session),user=Depends(current_user)):
        runner.approvals.expire_due()
        run=owner_run(db,user.id,user.tenant_id,id)
        events=db.scalars(select(AgentCheckpoint).where(AgentCheckpoint.tenant_id==user.tenant_id,AgentCheckpoint.execution_id==run.id).order_by(AgentCheckpoint.sequence)).all()
        tools=db.scalars(select(ToolInvocation).where(ToolInvocation.tenant_id==user.tenant_id,ToolInvocation.execution_id==run.id).order_by(ToolInvocation.sequence)).all()
        return {**run_dict(run),"events":[event_dict(e) for e in events],
                "tools":[{"id":t.id,"name":t.name,"arguments":t.arguments,"result":t.result,"status":t.status,"duration_ms":t.duration_ms} for t in tools]}

    @router.post("/executions/{id}/cancel",status_code=202)
    def cancel(id:str,request:Request,db=Depends(db_session),user=Depends(current_user)):
        run=owner_run(db,user.id,user.tenant_id,id)
        if run.status not in TERMINAL:
            if run.outcome=="awaiting_approval":
                runner.approvals.cancel(user.tenant_id,user.id,id)
                db.expire_all();db.refresh(run)
            else:
                changed=db.execute(update(AgentExecution).where(AgentExecution.id==run.id,AgentExecution.status.in_(["queued","running"]),AgentExecution.outcome.is_distinct_from("awaiting_approval")).values(cancel_requested=True))
                if changed.rowcount:audit(db,user,"agent.cancel_requested",run.id,request.state.correlation_id)
                db.commit();db.refresh(run)
                if run.outcome=="awaiting_approval":
                    runner.approvals.cancel(user.tenant_id,user.id,id);db.expire_all();db.refresh(run)
        return run_dict(run)

    @router.get("/executions/{id}/stream")
    def stream(id:str,request:Request,after:int=Query(0,ge=0),db=Depends(db_session),user=Depends(current_user)):
        runner.approvals.expire_due()
        run=owner_run(db,user.id,user.tenant_id,id)
        last=request.headers.get("last-event-id")
        if last is not None:
            if not last.isdecimal() or len(last)>10:
                raise HTTPException(422,"Invalid Last-Event-ID")
            after=max(after,int(last))
        run_id,tenant_id,user_id=run.id,user.tenant_id,user.id
        auth_session_id=request.state.auth_session_id
        def events():
            cursor=after
            began=monotonic();heartbeat=began
            while monotonic()-began<runner.settings.agent_timeout_seconds+30:
                with runner.factory() as session:
                    active=session.scalar(select(AuthSession.id).join(User,User.id==AuthSession.user_id).where(AuthSession.id==auth_session_id,AuthSession.user_id==user_id,AuthSession.revoked_at.is_(None),AuthSession.expires_at>now(),User.tenant_id==tenant_id))
                    if not active:return
                    row=owner_run(session,user_id,tenant_id,run_id)
                    records=session.scalars(select(AgentCheckpoint).where(AgentCheckpoint.tenant_id==tenant_id,AgentCheckpoint.execution_id==run_id,AgentCheckpoint.sequence>cursor).order_by(AgentCheckpoint.sequence)).all()
                    batch=[event_dict(record) for record in records]
                    terminal=row.status in TERMINAL or row.outcome=="awaiting_approval"
                for e in batch:
                    cursor=e["sequence"]
                    data=json.dumps(e,separators=(",",":"),ensure_ascii=False)
                    yield f"id: {cursor}\nevent: {e['event_type']}\ndata: {data}\n\n"
                if terminal: return
                if monotonic()-heartbeat>10:
                    heartbeat=monotonic()
                    yield ": keep-alive\n\n"
                sleep(.15)
        # DB connection used by request auth need not stay open for the event feed.
        db.close()
        return StreamingResponse(events(),media_type="text/event-stream",headers={"Cache-Control":"no-cache, no-transform","X-Accel-Buffering":"no"})
    return router
