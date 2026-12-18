"""Tenant-scoped import/list/detail for offline evaluation measurements."""
from fastapi import APIRouter,Depends,HTTPException,Query
from sqlalchemy import select,func,update
from app.models.evaluation import EvaluationReport
from app.models.entities import Organization
from app.evaluations.contracts import Report,summarize
from app.services.operations import audit

READERS={"admin","manager","auditor"}
WRITERS={"admin","manager"}
def meta(row,report):
    d=report.model_dump(exclude={"cases"})
    return {"id":row.id,"created_at":row.created_at.isoformat()+"Z",**d,"summary":summarize(report)}
def router_for(db_session,current_user):
    router=APIRouter(prefix="/api/v1/evaluations",tags=["evaluations"])
    def require(user,roles):
        if user.role not in roles:raise HTTPException(403,"Evaluation report permission required")
    @router.get("")
    def list_reports(limit:int=Query(20,ge=1,le=50),offset:int=Query(0,ge=0,le=1000),db=Depends(db_session),user=Depends(current_user)):
        require(user,READERS)
        stmt=select(EvaluationReport).where(EvaluationReport.tenant_id==user.tenant_id)
        count=db.scalar(select(func.count()).select_from(stmt.subquery()))
        rows=db.scalars(stmt.order_by(EvaluationReport.created_at.desc(),EvaluationReport.id).limit(limit).offset(offset)).all()
        return {"items":[meta(r,Report.model_validate(r.report)) for r in rows],"total":count,"limit":limit,"offset":offset}
    @router.post("",status_code=201)
    def import_report(report:Report,db=Depends(db_session),user=Depends(current_user)):
        require(user,WRITERS)
        db.execute(update(Organization).where(Organization.id==user.tenant_id).values(name=Organization.name))
        count=db.scalar(select(func.count()).select_from(EvaluationReport).where(EvaluationReport.tenant_id==user.tenant_id))
        if count>=100:raise HTTPException(409,"Workspace evaluation report limit reached (100)")
        row=EvaluationReport(tenant_id=user.tenant_id,actor_id=user.id,report=report.model_dump(mode="json"))
        db.add(row);db.flush()
        audit(db,user,"evaluation.report_imported",row.id)
        db.commit()
        return meta(row,report)
    @router.get("/{id}")
    def detail(id:str,db=Depends(db_session),user=Depends(current_user)):
        require(user,READERS)
        row=db.scalar(select(EvaluationReport).where(EvaluationReport.tenant_id==user.tenant_id,EvaluationReport.id==id))
        if not row:raise HTTPException(404,"Evaluation report not found")
        report=Report.model_validate(row.report)
        return {**meta(row,report),"cases":row.report["cases"]}
    return router
