"""Read-only operational analytics. Metadata scope does not grant content access."""
from datetime import timedelta
from math import ceil
from typing import Literal
from fastapi import APIRouter,Depends,HTTPException,Query
from sqlalchemy import select,func,case,and_,or_,exists
from app.models.agent import AgentExecution,AgentCheckpoint,ToolInvocation
from app.models.approval import Approval
from app.models.knowledge import Document,DocumentVersion,DocumentChunk
from app.models.task import BackgroundTask
from app.models.entities import now
from app.rag.retrieval import scope_chunks
from app.observability.telemetry import trace_id

R=AgentExecution
T=ToolInvocation
ADMIN={"admin","manager","auditor"}
STATUSES=("queued","running","awaiting_approval","completed","failed","cancelled")
FINAL=("completed","failed","cancelled")
STATUS=case((and_(R.status=="running",R.outcome=="awaiting_approval"),"awaiting_approval"),else_=R.status)
# No raw result, prompt, customer/order references, or user identities in monitoring metadata.
RUN_COLUMNS=(R.id,R.user_id,R.conversation_id,R.correlation_id,R.traceparent,R.status,R.outcome,R.intent,R.model,R.error_code,R.input_tokens,R.output_tokens,R.duration_ms,R.created_at,R.started_at,R.finished_at)
TOOL_COLUMNS=(T.id,T.execution_id,T.sequence,T.name,T.status,T.duration_ms,T.created_at)

def iso(d):return d.isoformat()+"Z" if d else None
def run_scope(user):
    conditions=[R.tenant_id==user.tenant_id]
    if user.role not in ADMIN:conditions.append(R.user_id==user.id)
    return conditions
def own_scope(model,actor,user):
    conditions=[model.tenant_id==user.tenant_id]
    if user.role not in ADMIN:conditions.append(actor==user.id)
    return conditions
def window(days):
    end=now()
    start=end.replace(hour=0,minute=0,second=0,microsecond=0)-timedelta(days=days-1)
    return start,end
def cohort(user,start,end):return [*run_scope(user),R.created_at>=start,R.created_at<=end]
def run_meta(r,user):
    return {"id":r.id,"correlation_id":r.correlation_id,"trace_id":trace_id(r.traceparent),"status":"awaiting_approval" if r.status=="running" and r.outcome=="awaiting_approval" else r.status,
            "outcome":r.outcome,"intent":r.intent,"model":r.model,"error_code":r.error_code,"input_tokens":r.input_tokens,"output_tokens":r.output_tokens,"duration_ms":r.duration_ms,
            "created_at":iso(r.created_at),"started_at":iso(r.started_at),"finished_at":iso(r.finished_at),"owned":r.user_id==user.id,"conversation_id":r.conversation_id if r.user_id==user.id else None}
def tool_meta(t):
    return {"id":t.id,"execution_id":t.execution_id,"sequence":t.sequence,"name":t.name,"status":t.status,"duration_ms":t.duration_ms,"created_at":iso(t.created_at)}
def count(db,stmt):return int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
def totals(db,model,field,conditions,values):
    found=dict(db.execute(select(field,func.count()).select_from(model).where(*conditions).group_by(field)).all())
    return {v:int(found.get(v,0)) for v in values}
def percentile(db,conditions):
    # Exact nearest-rank percentile, no full materialization. Exclude approval flows:
    # their recorded durations include human waiting time.
    q=select(R.duration_ms).where(*conditions,R.status.in_(FINAL),R.duration_ms.is_not(None),R.duration_ms>=0,
        ~exists(select(Approval.id).where(Approval.tenant_id==R.tenant_id,Approval.execution_id==R.id)))
    n=count(db,q)
    def rank(p):return db.scalar(q.order_by(R.duration_ms,R.id).offset(ceil(n*p)-1).limit(1)) if n else None
    return {"samples":n,"p50_ms":rank(.5),"p95_ms":rank(.95)}
def tool_join(stmt):return stmt.join(R,and_(T.execution_id==R.id,T.tenant_id==R.tenant_id))

def router_for(db_session,current_user):
    router=APIRouter(prefix="/api/v1/console",tags=["operations-console"])
    @router.get("/summary")
    def summary(days:int=Query(7,ge=1,le=90),db=Depends(db_session),user=Depends(current_user)):
        start,end=window(days);conds=cohort(user,start,end)
        statuses=totals(db,R,STATUS,conds,STATUSES)
        total=sum(statuses.values());terminal=sum(statuses[s] for s in FINAL)
        date_key=func.date(R.created_at)
        daily={ (str(day),state):n for day,state,n in db.execute(select(date_key,STATUS,func.count()).where(*conds).group_by(date_key,STATUS)) }
        activity=[]
        for i in range(days):
            day=(start+timedelta(days=i)).date().isoformat()
            activity.append({"date":day,**{s:int(daily.get((day,s),0)) for s in STATUSES}})
        inp,out=db.execute(select(func.coalesce(func.sum(R.input_tokens),0),func.coalesce(func.sum(R.output_tokens),0)).where(*conds)).one()
        # Run-summary counters only: retries may overwrite counters. Zero-token deterministic
        # paths are visible in execution counts, but not counted as model-use evidence.
        used=case((R.input_tokens+R.output_tokens>0,1),else_=0)
        rows=db.execute(select(R.model,func.count(),func.sum(used),func.sum(R.input_tokens),func.sum(R.output_tokens)).where(*conds).group_by(R.model).order_by(func.count().desc(),R.model).limit(25)).all()
        models=[{"model":m,"runs":n,"runs_with_tokens":u,"input_tokens":i,"output_tokens":o} for m,n,u,i,o in rows]
        tool_conditions=[*run_scope(user),T.created_at>=start,T.created_at<=end,T.name=="search_knowledge_base"]
        retrieval_counts=dict(db.execute(tool_join(select(T.status,func.count())).where(*tool_conditions).group_by(T.status)).all())
        retrieval={s:int(retrieval_counts.get(s,0)) for s in ("ok","not_found","error")}
        # Current state, deliberately not constrained to the runs date filter.
        approval_conditions=own_scope(Approval,Approval.requester_id,user)
        pending=count(db,select(Approval.id).where(*approval_conditions,Approval.status=="pending",Approval.expires_at>end))
        jobs=totals(db,BackgroundTask,BackgroundTask.status,own_scope(BackgroundTask,BackgroundTask.actor_id,user),("queued","running","retry_wait","succeeded","dead","cancelled"))
        active_docs=select(Document.id).join(DocumentVersion,and_(DocumentVersion.document_id==Document.id,DocumentVersion.tenant_id==Document.tenant_id)).where(Document.tenant_id==user.tenant_id,DocumentVersion.status=="active")
        chunks=select(DocumentChunk.id).join(DocumentVersion,and_(DocumentChunk.version_id==DocumentVersion.id,DocumentChunk.tenant_id==DocumentVersion.tenant_id)).join(Document,and_(DocumentVersion.document_id==Document.id,DocumentVersion.tenant_id==Document.tenant_id)).where(Document.tenant_id==user.tenant_id,DocumentVersion.status=="active")
        if user.role=="customer":active_docs=active_docs.where(Document.audience=="tenant");chunks=chunks.where(Document.audience=="tenant")
        return {"scope":"workspace" if user.role in ADMIN else "personal","days":days,"from":iso(start),"as_of":iso(end),"timezone":"UTC",
                "runs":{"total":total,"statuses":statuses,"terminal":terminal,"completion_rate":round(100*statuses["completed"]/terminal,1) if terminal else None,"latency":percentile(db,conds),"input_tokens":int(inp),"output_tokens":int(out)},
                "activity":activity,"models":models,"retrieval":{"total":sum(retrieval.values()),"statuses":retrieval},
                "current":{"pending_approvals":pending,"task_counts":jobs,"active_documents":count(db,active_docs),"active_chunks":count(db,chunks)}}

    @router.get("/executions")
    def executions(days:int=Query(7,ge=1,le=90),status:Literal["all","queued","running","awaiting_approval","completed","failed","cancelled"]="all",
                   model:str=Query("",max_length=100),q:str=Query("",max_length=64),limit:int=Query(20,ge=1,le=100),offset:int=Query(0,ge=0,le=10000),db=Depends(db_session),user=Depends(current_user)):
        start,end=window(days);stmt=select(*RUN_COLUMNS).where(*cohort(user,start,end))
        if status!="all":stmt=stmt.where(STATUS==status)
        if model:stmt=stmt.where(R.model==model)
        if q.strip():stmt=stmt.where(or_(R.id.startswith(q.strip(),autoescape=True),R.correlation_id.startswith(q.strip(),autoescape=True)))
        rows=db.execute(stmt.order_by(R.created_at.desc(),R.id.desc()).limit(limit).offset(offset)).all()
        return {"items":[run_meta(r,user) for r in rows],"total":count(db,stmt),"limit":limit,"offset":offset}

    @router.get("/executions/{id}")
    def execution(id:str,db=Depends(db_session),user=Depends(current_user),limit:int=Query(100,ge=1,le=200),event_offset:int=Query(0,ge=0,le=10000),tool_offset:int=Query(0,ge=0,le=10000)):
        r=db.execute(select(*RUN_COLUMNS).where(*run_scope(user),R.id==id)).one_or_none()
        if not r:raise HTTPException(404,"Execution not found")
        ev=select(AgentCheckpoint.sequence,AgentCheckpoint.node,AgentCheckpoint.event_type,AgentCheckpoint.created_at).where(AgentCheckpoint.tenant_id==user.tenant_id,AgentCheckpoint.execution_id==id)
        events=[{"sequence":e.sequence,"node":e.node,"event_type":e.event_type,"created_at":iso(e.created_at)} for e in db.execute(ev.order_by(AgentCheckpoint.sequence).offset(event_offset).limit(limit))]
        ts=select(*TOOL_COLUMNS).where(T.tenant_id==user.tenant_id,T.execution_id==id)
        tools=[tool_meta(t) for t in db.execute(ts.order_by(T.sequence).offset(tool_offset).limit(limit))]
        a=db.execute(select(Approval.id,Approval.status,Approval.expires_at).where(Approval.tenant_id==user.tenant_id,Approval.execution_id==id)).one_or_none()
        task=db.execute(select(BackgroundTask.id,BackgroundTask.status,BackgroundTask.attempts,BackgroundTask.max_attempts,BackgroundTask.error_code).where(BackgroundTask.tenant_id==user.tenant_id,BackgroundTask.resource_id==id,BackgroundTask.kind=="agent")).one_or_none()
        return {**run_meta(r,user),"events":events,"event_total":count(db,ev),"tools":tools,"tool_total":count(db,ts),"limit":limit,"event_offset":event_offset,"tool_offset":tool_offset,
                "approval":{"id":a.id,"status":"expired" if a.status=="pending" and a.expires_at<=now() else a.status} if a else None,
                "task":{"id":task.id,"status":task.status,"attempts":task.attempts,"max_attempts":task.max_attempts,"error_code":task.error_code} if task else None}

    @router.get("/retrievals")
    def retrievals(days:int=Query(7,ge=1,le=90),status:Literal["all","ok","not_found","error"]="all",limit:int=Query(20,ge=1,le=100),offset:int=Query(0,ge=0,le=10000),db=Depends(db_session),user=Depends(current_user)):
        start,end=window(days)
        stmt=tool_join(select(*TOOL_COLUMNS,R.user_id)).where(*run_scope(user),T.name=="search_knowledge_base",T.created_at>=start,T.created_at<=end)
        if status!="all":stmt=stmt.where(T.status==status)
        rows=db.execute(stmt.order_by(T.created_at.desc(),T.id.desc()).limit(limit).offset(offset)).all()
        return {"items":[{**tool_meta(t),"owned":t.user_id==user.id} for t in rows],"total":count(db,stmt),"limit":limit,"offset":offset}

    @router.get("/retrievals/{id}")
    def retrieval(id:str,db=Depends(db_session),user=Depends(current_user)):
        t=db.execute(tool_join(select(*TOOL_COLUMNS,R.user_id)).where(*run_scope(user),T.id==id,T.name=="search_knowledge_base")).one_or_none()
        if not t:raise HTTPException(404,"Retrieval not found")
        if t.user_id!=user.id:return {**tool_meta(t),"owned":False,"evidence":None,"withheld":None}
        result=db.scalar(select(T.result).where(T.id==id,T.tenant_id==user.tenant_id))
        hits=(result or {}).get("results",[])
        hits=hits if isinstance(hits,list) else []
        ids=[h["id"] for h in hits if isinstance(h,dict) and isinstance(h.get("id"),str)]
        authorized={ch.id:(v.id,d.id) for ch,v,d in db.execute(scope_chunks(user).where(DocumentChunk.id.in_(ids)))} if ids else {}
        keys=("id","document_id","version_id","citation","title","source_name","version","page","section","ordinal","excerpt","truncated","dense_score","bm25_score","rrf_score","reranker_score","keyword_coverage")
        evidence=[{k:h.get(k) for k in keys} for h in hits if isinstance(h,dict) and isinstance(h.get("id"),str) and h.get("id") in authorized and authorized[h["id"]]==(h.get("version_id"),h.get("document_id"))]
        return {**tool_meta(t),"owned":True,"evidence":evidence,"withheld":len(hits)-len(evidence)}
    return router
