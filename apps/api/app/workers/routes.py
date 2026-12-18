from fastapi import APIRouter,Depends,HTTPException,Query
from sqlalchemy import select,func
from app.models.task import BackgroundTask
from app.models.agent import AgentExecution
from app.workers.store import TERMINAL,task_dict
from app.services.operations import audit

def router_for(store,cache,db_session,current_user):
    router=APIRouter(prefix="/api/v1/reliability",tags=["reliability"])
    def scope(user):
        stmt=select(BackgroundTask).where(BackgroundTask.tenant_id==user.tenant_id)
        if user.role not in {"admin","manager","auditor"}:stmt=stmt.where(BackgroundTask.actor_id==user.id)
        return stmt
    @router.get("/status")
    def status(db=Depends(db_session),user=Depends(current_user)):
        stmt=scope(user).subquery()
        counts=dict(db.execute(select(stmt.c.status,func.count()).group_by(stmt.c.status)).all())
        metrics=cache.stats(user.tenant_id) if user.role in {"admin","manager","auditor"} else {"enabled":bool(cache.client),"available":None,"ttl_seconds":cache.ttl,"metrics":None}
        return {"mode":"celery" if store else "local","counts":{k:counts.get(k,0) for k in ("queued","running","retry_wait","succeeded","dead","cancelled")},"cache":metrics}
    @router.get("/jobs")
    def jobs(status:str|None=None,kind:str|None=None,limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0),db=Depends(db_session),user=Depends(current_user)):
        stmt=scope(user)
        if status:
            if status not in {"queued","running","retry_wait",*TERMINAL}:raise HTTPException(422,"Invalid status")
            stmt=stmt.where(BackgroundTask.status==status)
        if kind:
            if kind not in {"agent","ingestion"}:raise HTTPException(422,"Invalid kind")
            stmt=stmt.where(BackgroundTask.kind==kind)
        return {"items":[task_dict(t) for t in db.scalars(stmt.order_by(BackgroundTask.created_at.desc(),BackgroundTask.id).offset(offset).limit(limit))],"total":db.scalar(select(func.count()).select_from(stmt.subquery()))}
    @router.post("/jobs/{id}/cancel",status_code=202)
    def cancel(id:str,db=Depends(db_session),user=Depends(current_user)):
        if not store:raise HTTPException(409,"Durable queue not enabled")
        t=db.scalar(scope(user).where(BackgroundTask.id==id))
        if not t:raise HTTPException(404,"Background job not found")
        if user.role=="auditor":raise HTTPException(403,"Read-only role")
        if t.status in TERMINAL:raise HTTPException(409,"Background job already finished")
        # Flag is fenced at the next worker write. Never cancel a committed approval this way.
        if t.kind=="agent":
            r=db.get(AgentExecution,t.resource_id)
            if r and r.outcome=="awaiting_approval":raise HTTPException(409,"Use the approval cancellation flow")
        if not store.request_cancel(db,t):raise HTTPException(409,"Background job already finished")
        db.refresh(t)
        return task_dict(t)
    return router
