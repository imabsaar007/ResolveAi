"""Role-scoped knowledge-base API."""
from typing import Literal
from fastapi import APIRouter,Depends,File,Form,UploadFile,Request,Query,HTTPException
from pydantic import ValidationError
from sqlalchemy import select,func,exists
from sqlalchemy.orm import defer
from app.models.knowledge import Document,DocumentVersion,DocumentChunk,IngestionJob
from app.rag.contracts import ChunkSettings,SearchRequest,RAGFailure
from app.rag.extract import MAX_BYTES
from app.rag.service import document_dict,version_dict,job_dict,owner_doc,WRITERS

def router_for(knowledge,db_session,current_user):
    router=APIRouter(prefix="/api/v1/knowledge",tags=["knowledge"])
    def writer(user=Depends(current_user)):
        if user.role not in WRITERS:raise HTTPException(403,"Knowledge write permission required")
        return user
    def settings(chunk_size,overlap,strategy):
        try:return ChunkSettings(chunk_size=chunk_size,overlap=overlap,strategy=strategy)
        except ValidationError:raise HTTPException(422,"Invalid chunk size, overlap or splitting strategy.") from None
    def file_data(file):
        try: return file.filename or "document",file.file.read(MAX_BYTES+1)
        finally:file.file.close()
    def versions(db,user,doc):
        stmt=select(DocumentVersion).options(defer(DocumentVersion.raw)).where(DocumentVersion.tenant_id==user.tenant_id,DocumentVersion.document_id==doc.id)
        if user.role=="customer":stmt=stmt.where(DocumentVersion.status=="active")
        return db.scalars(stmt.order_by(DocumentVersion.number.desc())).all()
    def readable(db,user,id):
        doc=owner_doc(db,user,id)
        if user.role=="customer" and not db.scalar(select(DocumentVersion.id).where(DocumentVersion.document_id==id,DocumentVersion.tenant_id==user.tenant_id,DocumentVersion.status=="active")):
            raise HTTPException(404,"Document not found")
        return doc
    @router.get("/health")
    def health(user=Depends(current_user)):
        return {"qdrant_available":knowledge.vector.health(),"embedding_model":knowledge.settings.embedding_model,"embedding_dimension":knowledge.settings.embedding_dimension,"reranker":"configured" if knowledge.retriever.reranker else "disabled","vector_mode":"local" if knowledge.settings.qdrant_local_path else "server"}
    @router.get("/documents")
    def list_docs(db=Depends(db_session),user=Depends(current_user),limit:int=Query(30,ge=1,le=100),offset:int=Query(0,ge=0)):
        stmt=select(Document).where(Document.tenant_id==user.tenant_id)
        if user.role=="customer":
            stmt=stmt.where(Document.audience=="tenant",exists(select(DocumentVersion.id).where(DocumentVersion.document_id==Document.id,DocumentVersion.tenant_id==user.tenant_id,DocumentVersion.status=="active")))
        docs=db.scalars(stmt.order_by(Document.updated_at.desc(),Document.id).limit(limit).offset(offset)).all()
        return {"items":[document_dict(d,versions(db,user,d)) for d in docs],"total":db.scalar(select(func.count()).select_from(stmt.subquery())),"limit":limit,"offset":offset}
    @router.post("/documents",status_code=202)
    def upload(request:Request,file:UploadFile=File(...),title:str=Form("",max_length=200),audience:Literal["staff","tenant"]=Form("staff"),chunk_size:int=Form(900),overlap:int=Form(120),strategy:Literal["recursive","fixed","document"]=Form("recursive"),db=Depends(db_session),user=Depends(writer)):
        name,raw=file_data(file)
        return knowledge.submit(db,user,name,raw,settings(chunk_size,overlap,strategy),audience,title.strip(),correlation_id=request.state.correlation_id)
    @router.get("/documents/{id}")
    def detail(id:str,db=Depends(db_session),user=Depends(current_user)):
        doc=readable(db,user,id);rows=versions(db,user,doc)
        jobs=[]
        if user.role!="customer" and rows:
            jobs=db.scalars(select(IngestionJob).where(IngestionJob.tenant_id==user.tenant_id,IngestionJob.version_id.in_([v.id for v in rows])).order_by(IngestionJob.created_at.desc())).all()
        return {**document_dict(doc,rows),"versions":[version_dict(v) for v in rows],"jobs":[job_dict(j) for j in jobs]}
    @router.post("/documents/{id}/versions",status_code=202)
    def new_version(id:str,request:Request,file:UploadFile=File(...),chunk_size:int=Form(900),overlap:int=Form(120),strategy:Literal["recursive","fixed","document"]=Form("recursive"),db=Depends(db_session),user=Depends(writer)):
        doc=owner_doc(db,user,id);name,raw=file_data(file)
        return knowledge.submit(db,user,name,raw,settings(chunk_size,overlap,strategy),document=doc,correlation_id=request.state.correlation_id)
    @router.post("/documents/{id}/reindex",status_code=202)
    def reindex(id:str,data:ChunkSettings,request:Request,db=Depends(db_session),user=Depends(writer)):
        doc=owner_doc(db,user,id)
        latest=db.scalar(select(DocumentVersion).where(DocumentVersion.document_id==doc.id,DocumentVersion.tenant_id==user.tenant_id).order_by(DocumentVersion.number.desc()).limit(1))
        if not latest:raise HTTPException(409,"Document has no source version.")
        return knowledge.submit(db,user,latest.filename,latest.raw,data,document=doc,reindex=True,correlation_id=request.state.correlation_id)
    @router.get("/documents/{id}/chunks")
    def chunks(id:str,version_id:str|None=None,limit:int=Query(20,ge=1,le=50),offset:int=Query(0,ge=0),db=Depends(db_session),user=Depends(current_user)):
        doc=readable(db,user,id)
        stmt=select(DocumentVersion).options(defer(DocumentVersion.raw)).where(DocumentVersion.document_id==doc.id,DocumentVersion.tenant_id==user.tenant_id)
        if version_id and user.role!="customer":stmt=stmt.where(DocumentVersion.id==version_id)
        else:stmt=stmt.where(DocumentVersion.status=="active")
        v=db.scalar(stmt)
        if not v:raise HTTPException(404,"Document version not found")
        if user.role=="customer" and version_id and version_id!=v.id:raise HTTPException(404,"Document version not found")
        stmt=select(DocumentChunk).where(DocumentChunk.tenant_id==user.tenant_id,DocumentChunk.version_id==v.id)
        rows=db.scalars(stmt.order_by(DocumentChunk.ordinal).limit(limit).offset(offset)).all()
        return {"items":[{"id":c.id,"ordinal":c.ordinal,"text":c.text,"page":c.page,"section":c.section,"start_char":c.start_char,"end_char":c.end_char,"content_hash":c.content_hash} for c in rows],"total":db.scalar(select(func.count()).select_from(stmt.subquery())),"limit":limit,"offset":offset,"version":version_dict(v)}
    @router.get("/jobs/{id}")
    def job(id:str,db=Depends(db_session),user=Depends(current_user)):
        if user.role=="customer":raise HTTPException(404,"Ingestion job not found")
        j=db.scalar(select(IngestionJob).where(IngestionJob.id==id,IngestionJob.tenant_id==user.tenant_id))
        if not j:raise HTTPException(404,"Ingestion job not found")
        return job_dict(j)
    @router.delete("/documents/{id}")
    def delete(id:str,request:Request,db=Depends(db_session),user=Depends(writer)):
        return knowledge.delete(db,user,owner_doc(db,user,id),request.state.correlation_id)
    @router.post("/search")
    def search(data:SearchRequest,user=Depends(current_user)):
        try:return knowledge.retriever.search(user.tenant_id,user.id,data)
        except RAGFailure as exc:raise HTTPException(503,exc.safe_message) from None
    return router
