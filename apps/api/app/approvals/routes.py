from typing import Literal
from fastapi import APIRouter,Depends,HTTPException,Query
from sqlalchemy import select,func
from app.models.approval import Approval,CustomerNotification
from app.models.entities import Customer,User
from app.approvals.service import view,get_visible
from app.approvals.policy import REVIEWERS
from app.approvals.contracts import Decision
from app.mcp_tools.server import Actor

def router_for(service,gateway,db_session,current_user):
    r=APIRouter(prefix="/api/v1",tags=["approvals"])
    @r.get("/approvals")
    def list_approvals(status:Literal["all","pending","executed","rejected","clarification","expired","cancelled","blocked"]="all",limit:int=Query(30,ge=1,le=100),offset:int=Query(0,ge=0),db=Depends(db_session),user=Depends(current_user)):
        service.expire_due()
        stmt=select(Approval).where(Approval.tenant_id==user.tenant_id)
        if user.role not in REVIEWERS|{"auditor"}:stmt=stmt.where(Approval.requester_id==user.id)
        if status!="all":stmt=stmt.where(Approval.status==status)
        rows=db.scalars(stmt.order_by(Approval.created_at.desc(),Approval.id).limit(limit).offset(offset)).all()
        return {"items":[view(db,a) for a in rows],"total":db.scalar(select(func.count()).select_from(stmt.subquery())),"limit":limit,"offset":offset}
    @r.get("/approvals/{id}")
    def detail(id:str,db=Depends(db_session),user=Depends(current_user)):
        service.expire_due();return view(db,get_visible(db,user,id))
    @r.post("/approvals/{id}/decision")
    def decide(id:str,data:Decision,user=Depends(current_user)):
        if user.role not in REVIEWERS:raise HTTPException(403,"Independent admin or manager approval required")
        if data.decision=="approve":
            return gateway.call(Actor(user.tenant_id,user.id,"human"),"execute_refund",{"approval_id":id,"digest":data.digest,"note":data.note})["approval"]
        return service.decide(user.tenant_id,user.id,id,data.digest,data.decision,data.note)
    @r.get("/notifications")
    def notifications(limit:int=Query(30,ge=1,le=100),offset:int=Query(0,ge=0),db=Depends(db_session),user=Depends(current_user)):
        stmt=select(CustomerNotification).where(CustomerNotification.tenant_id==user.tenant_id)
        if user.role=="customer":stmt=stmt.where(CustomerNotification.customer_id==user.customer_id)
        rows=db.scalars(stmt.order_by(CustomerNotification.created_at.desc()).limit(limit).offset(offset)).all()
        return {"items":[{"id":n.id,"customer_id":n.customer_id,"refund_id":n.refund_id,"content":n.content,"created_at":n.created_at.isoformat()+"Z"} for n in rows],"total":db.scalar(select(func.count()).select_from(stmt.subquery())),"limit":limit,"offset":offset}
    return r
