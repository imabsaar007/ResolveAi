"""Bounded ingestion worker; version activation is transactional in SQL."""
import hashlib,logging
from contextvars import copy_context
from app.observability import telemetry as obs
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore
from uuid import uuid4
from sqlalchemy import select,func,update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import defer
from fastapi import HTTPException
from app.models.entities import User,Organization,now
from app.models.knowledge import Document,DocumentVersion,DocumentChunk,IngestionJob
from app.rag.contracts import RAGFailure,ChunkSettings
from app.rag.extract import validate_file,extract,split_parts
from app.rag.embeddings import OllamaEmbeddings,validate_vectors
from app.rag.vectorstore import QdrantStore
from app.rag.retrieval import Retriever,tokenize,visible
from app.services.operations import audit
from app.workers.lease import fence,current_claim,LeaseLost,TaskCancelled,Retryable
from app.workers.cache import embeddings_cached
log=logging.getLogger("resolveai.rag")
WRITERS={"admin","manager"}

def sha(b):return hashlib.sha256(b).hexdigest()
def iso(d):return d.isoformat()+"Z" if d else None
def version_dict(v):
    return {"id":v.id,"number":v.number,"filename":v.filename,"content_hash":v.content_hash,"status":v.status,"chunk_count":v.chunk_count,"chunk_size":v.chunk_size,"overlap":v.overlap,"strategy":v.strategy,"embedding_model":v.embedding_model,"embedding_dimension":v.embedding_dim,"created_at":iso(v.created_at),"finished_at":iso(v.finished_at)}
def job_dict(j):
    return {"id":j.id,"version_id":j.version_id,"status":j.status,"stage":j.stage,"progress":j.progress,"error_code":j.error_code,"error_message":j.error_message,"created_at":iso(j.created_at),"finished_at":iso(j.finished_at)}
def document_dict(doc,versions):
    return {"id":doc.id,"title":doc.title,"audience":doc.audience,"created_at":iso(doc.created_at),"updated_at":iso(doc.updated_at),"active_version":next((version_dict(v) for v in versions if v.status=="active"),None),"latest_version":version_dict(versions[0]) if versions else None}
def owner_doc(db,user,id):
    doc=db.get(Document,id)
    if not doc or not visible(doc,user):raise HTTPException(404,"Document not found")
    return doc

class KnowledgeService:
    def __init__(self,factory,settings,embedding_provider=None,vector_store=None,reranker=None,task_store=None,cache=None):
        self.factory,self.settings=factory,settings
        self.task_store,self.cache=task_store,cache
        self.embeddings=embedding_provider or OllamaEmbeddings(settings.ollama_url,settings.embedding_model,settings.embedding_dimension,settings.ollama_timeout_seconds)
        self.vector=vector_store or QdrantStore(settings.qdrant_url,settings.qdrant_local_path,settings.embedding_model,settings.embedding_dimension)
        self.retriever=Retriever(factory,settings,self.embeddings,self.vector,reranker,cache=cache)
        self.pool=None;self.slots=None
    def start(self):
        if self.task_store:return
        with self.factory() as db:
            stale=db.scalars(select(IngestionJob.id).where(IngestionJob.status.in_(["queued","running"]))).all()
        for id in stale:self.fail(id,"interrupted","Ingestion interrupted by API restart. Reindex the document.")
        self.pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix="resolveai-ingestion")
        self.slots=BoundedSemaphore(1)
    def stop(self):
        if self.pool:self.pool.shutdown(wait=True,cancel_futures=False);self.pool=None
        self.vector.close()
    def submit(self,db,user,filename,raw,settings,audience="staff",title="",document=None,reindex=False,correlation_id=None):
        if user.role not in WRITERS:raise HTTPException(403,"Knowledge write permission required")
        try:filename,ext=validate_file(filename,raw)
        except RAGFailure as exc:raise HTTPException(422,exc.safe_message) from None
        if not self.task_store and (not self.pool or not self.slots):raise HTTPException(503,"Ingestion worker unavailable")
        if not self.task_store and not self.slots.acquire(blocking=False):raise HTTPException(429,"Document ingestion is busy. Retry when current job finishes.")
        jid=None
        try:
            if self.task_store:db.execute(update(Organization).where(Organization.id==user.tenant_id).values(name=Organization.name))
            hash_=sha(raw)
            if not reindex:
                same=db.scalar(select(DocumentVersion.id).where(DocumentVersion.tenant_id==user.tenant_id,DocumentVersion.content_hash==hash_,DocumentVersion.status.in_(["active","queued","running"])).limit(1))
                if same:raise HTTPException(409,"Identical file already exists in this workspace. Use reindex explicitly.")
            if not document:
                count=db.scalar(select(func.count()).select_from(Document).where(Document.tenant_id==user.tenant_id))
                if count>=100:raise HTTPException(409,"Local workspace document limit reached.")
                document=Document(tenant_id=user.tenant_id,created_by=user.id,title=title or filename,audience=audience)
                db.add(document);db.flush()
            else:
                document=db.scalar(select(Document).where(Document.id==document.id).with_for_update())
                if not document or document.tenant_id!=user.tenant_id:raise HTTPException(404,"Document not found")
                existing=db.scalar(select(DocumentVersion.id).where(DocumentVersion.document_id==document.id,DocumentVersion.pending_marker==1))
                if existing:raise HTTPException(409,"This document already has a pending version.")
            number=(db.scalar(select(func.max(DocumentVersion.number)).where(DocumentVersion.document_id==document.id)) or 0)+1
            if number>20:raise HTTPException(409,"Document version limit reached.")
            version=DocumentVersion(tenant_id=user.tenant_id,document_id=document.id,number=number,filename=filename,extension=ext,content_hash=hash_,raw=raw,chunk_size=settings.chunk_size,overlap=settings.overlap,strategy=settings.strategy,embedding_model=self.settings.embedding_model,embedding_dim=self.settings.embedding_dimension)
            db.add(version);db.flush()
            job=IngestionJob(tenant_id=user.tenant_id,version_id=version.id,actor_id=user.id)
            db.add(job);db.flush();jid=job.id;document.updated_at=now()
            audit(db,user,"knowledge.ingestion_queued",document.id,correlation_id)
            if self.task_store:self.task_store.enqueue(db,"ingestion",user.tenant_id,user.id,jid)
            db.commit()
            result={"document_id":document.id,"version":version_dict(version),"job":job_dict(job)}
            if not self.task_store:self.pool.submit(copy_context().run,self.run,jid)
            return result
        except IntegrityError:
            db.rollback()
            if self.slots:self.slots.release()
            raise HTTPException(409,"Conflicting document version. Retry.") from None
        except Exception:
            db.rollback()
            if self.slots:self.slots.release()
            if jid and not self.task_store:self.fail(jid,"worker_unavailable","Could not start ingestion.")
            raise
    def stage(self,jid,stage,progress):
        with self.factory() as db:
            fence(db,jid)
            job=db.get(IngestionJob,jid)
            if not job:raise RAGFailure("missing_job","Ingestion job unavailable.")
            job.status="running";job.stage=stage;job.progress=progress;db.commit()
    def fail(self,jid,code,message):
        with self.factory() as db:
            fence(db,jid,allow_cancel=True)
            job=db.get(IngestionJob,jid)
            if not job or job.status in {"succeeded","failed"}:return
            v=db.get(DocumentVersion,job.version_id)
            job.status="failed";job.stage="failed";job.error_code=code;job.error_message=message[:240];job.finished_at=now()
            if v and v.status!="active":v.status="failed";v.pending_marker=None;v.finished_at=now()
            db.commit()
    @obs.instrument("knowledge.ingest")
    def run(self,jid):
        tenant=vid=None;rows=[];activated=False
        try:
            with self.factory() as db:
                fence(db,jid)
                job=db.get(IngestionJob,jid)
                if not job or job.status in {"failed","succeeded"}:return
                v=db.get(DocumentVersion,job.version_id);actor=db.get(User,job.actor_id)
                if v.embedding_model!=self.settings.embedding_model or v.embedding_dim!=self.settings.embedding_dimension:raise RAGFailure("embedding_config_changed","Embedding configuration changed; create a new version.")
                if not actor or actor.tenant_id!=v.tenant_id or actor.role not in WRITERS:raise RAGFailure("permission_denied","Ingestion authorization revoked.")
                tenant,vid,doc_id=v.tenant_id,v.id,v.document_id
                raw,filename=v.raw,v.filename
                opts=ChunkSettings(chunk_size=v.chunk_size,overlap=v.overlap,strategy=v.strategy)
                v.status="running";job.status="running";db.commit()
            self.stage(jid,"extracting",10)
            parts=extract(filename,raw)
            self.stage(jid,"chunking",25)
            segments=split_parts(parts,opts)
            if not segments:raise RAGFailure("no_chunks","Document produced no indexable text.")
            rows=[{"id":str(uuid4()),"tenant_id":tenant,"document_id":doc_id,"version_id":vid,"ordinal":i,**seg,"tokens":tokenize(seg["text"]),"content_hash":sha(seg["text"].encode())} for i,seg in enumerate(segments,1)]
            # Embed and upsert batches; only active SQL versions are searchable.
            for offset in range(0,len(rows),16):
                batch=rows[offset:offset+16]
                self.stage(jid,"embedding",30+int(offset/len(rows)*50))
                vectors=validate_vectors(embeddings_cached(self.cache,self.embeddings,[r["text"] for r in batch],tenant,self.settings.embedding_model,self.settings.embedding_dimension),len(batch),self.settings.embedding_dimension)
                self.vector.upsert(batch,vectors)
            self.stage(jid,"activating",90)
            with self.factory() as db:
                fence(db,jid)
                job=db.get(IngestionJob,jid);v=db.get(DocumentVersion,vid);doc=db.get(Document,doc_id);actor=db.get(User,job.actor_id)
                if not actor or actor.role not in WRITERS or actor.tenant_id!=tenant or not doc or not v:raise RAGFailure("permission_denied","Ingestion authorization revoked.")
                # Serialize tenant-wide corpus admission in PostgreSQL.
                db.execute(update(Organization).where(Organization.id==tenant).values(name=Organization.name))
                # Limit active corpus per tenant; prior version is excluded.
                count=db.scalar(select(func.count()).select_from(DocumentChunk).join(DocumentVersion,DocumentChunk.version_id==DocumentVersion.id).where(DocumentChunk.tenant_id==tenant,DocumentVersion.status=="active",DocumentVersion.document_id!=doc_id))
                if count+len(rows)>10000:raise RAGFailure("corpus_limit","Workspace active chunk limit exceeded.")
                old=db.scalars(select(DocumentVersion).options(defer(DocumentVersion.raw)).where(DocumentVersion.tenant_id==tenant,DocumentVersion.document_id==doc_id,DocumentVersion.status=="active")).all()
                old_ids=[(x.id,x.embedding_model,x.embedding_dim) for x in old]
                for x in old:x.status="superseded";x.current_marker=None
                db.flush()
                db.add_all([DocumentChunk(**r) for r in rows]);v.status="active";v.current_marker=1;v.pending_marker=None;v.chunk_count=len(rows);v.finished_at=now()
                job.status="succeeded";job.stage="complete";job.progress=100;job.error_code=None;job.error_message=None;job.finished_at=now();doc.updated_at=now()
                audit(db,actor,"knowledge.ingestion_succeeded",doc_id)
                activated=True;db.commit()
            # Old points are no longer accessible even if cleanup fails.
            for old_id,model,dimension in old_ids:self.vector.delete_version(tenant,old_id,model,dimension)
        except (LeaseLost,TaskCancelled,Retryable):
            if rows and not activated:self.vector.delete_points([r["id"] for r in rows])
            raise
        except RAGFailure as exc:
            if rows and not activated:self.vector.delete_points([r["id"] for r in rows])
            if current_claim.get() and exc.code in {"embedding_unavailable","vector_unavailable","embedding_timeout","vector_timeout"}:raise Retryable(exc.code,exc.safe_message) from exc
            self.fail(jid,exc.code,exc.safe_message)
        except Exception as exc:
            log.error("ingestion failed job=%s type=%s",jid,type(exc).__name__)
            if rows and not activated:self.vector.delete_points([r["id"] for r in rows])
            if current_claim.get():raise
            self.fail(jid,"ingestion_failed","Document ingestion failed. Inspect configuration and reindex.")
        finally:
            if self.slots:self.slots.release()
    def delete(self,db,user,doc,correlation_id=None):
        if user.role not in WRITERS:raise HTTPException(403,"Knowledge write permission required")
        if not self.task_store and (not self.slots or not self.slots.acquire(blocking=False)):raise HTTPException(409,"Wait for document ingestion before deleting.")
        try:
            doc=db.scalar(select(Document).where(Document.id==doc.id,Document.tenant_id==user.tenant_id).with_for_update())
            if not doc:raise HTTPException(404,"Document not found")
            versions=db.scalars(select(DocumentVersion).options(defer(DocumentVersion.raw)).where(DocumentVersion.tenant_id==user.tenant_id,DocumentVersion.document_id==doc.id)).all()
            if any(v.status in {"queued","running"} for v in versions):raise HTTPException(409,"Document ingestion in progress.")
            ids=[(v.id,v.embedding_model,v.embedding_dim) for v in versions];tenant=user.tenant_id;docid=doc.id
            db.delete(doc);audit(db,user,"knowledge.document_deleted",docid,correlation_id);db.commit()
            cleanup=[self.vector.delete_version(tenant,id,model,dimension) for id,model,dimension in ids]
            return {"deleted":True,"vector_cleanup_complete":all(cleanup)}
        finally:
            if self.slots:self.slots.release()
