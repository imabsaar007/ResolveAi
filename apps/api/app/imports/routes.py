from typing import Literal
from fastapi import APIRouter,Depends,UploadFile,File,Form,HTTPException,Query,Request
from sqlalchemy import select,func
from app.models.entities import Organization
from app.models.imports import ImportBatch
from app.imports.parser import MAX_FILE
from app.imports.service import preview,commit,stats
from app.services.operations import page,serialize

def router_for(db_session,current_user):
    router=APIRouter(prefix="/api/v1/imports",tags=["Historical data"])
    def org_for(db,user,write=False):
        if user.role not in ({"admin","manager"} if write else {"admin","manager","auditor"}):raise HTTPException(403,"Import permission required")
        org=db.get(Organization,user.tenant_id)
        if org.data_mode!="historical":raise HTTPException(409,"Imports require a separate historical workspace")
        return org
    def read_file(file):
        raw=file.file.read(MAX_FILE+1)
        if len(raw)>MAX_FILE:raise HTTPException(413,"CSV exceeds 5 MiB")
        return raw
    @router.get("/summary")
    def summary(db=Depends(db_session),user=Depends(current_user)):
        return stats(db,org_for(db,user))
    @router.get("")
    def batches(limit:int=Query(20,ge=1,le=100),offset:int=Query(0,ge=0),db=Depends(db_session),user=Depends(current_user)):
        org_for(db,user)
        return page(db,select(ImportBatch).where(ImportBatch.tenant_id==user.tenant_id),ImportBatch,limit,offset,ImportBatch.created_at.desc())
    @router.post("/preview")
    def validate(file:UploadFile=File(...),source:Literal["csv","olist"]=Form(...),db=Depends(db_session),user=Depends(current_user)):
        org=org_for(db,user,True)
        if source=="olist" and org.currency!="BRL":raise HTTPException(422,"Olist requires a BRL workspace")
        return preview(db,org,source,read_file(file))
    @router.post("",status_code=201)
    def submit(request:Request,file:UploadFile=File(...),source:Literal["csv","olist"]=Form(...),confirmed:bool=Form(False),db=Depends(db_session),user=Depends(current_user)):
        org=org_for(db,user,True)
        if not confirmed:raise HTTPException(422,"Confirm the historical import")
        if source=="olist" and org.currency!="BRL":raise HTTPException(422,"Olist requires a BRL workspace")
        return commit(db,org,user,source,read_file(file),request.state.correlation_id)
    @router.get("/{id}")
    def detail(id:str,db=Depends(db_session),user=Depends(current_user)):
        org_for(db,user)
        b=db.scalar(select(ImportBatch).where(ImportBatch.tenant_id==user.tenant_id,ImportBatch.id==id))
        if not b:raise HTTPException(404,"Import not found")
        return serialize(b)
    return router
