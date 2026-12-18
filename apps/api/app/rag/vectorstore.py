"""Qdrant-backed vector index; SQL remains the authorization source of truth."""
import hashlib
from threading import RLock
from app.observability import telemetry as obs
from qdrant_client import QdrantClient,models
from app.rag.contracts import RAGFailure

class QdrantStore:
    def __init__(self,url,local_path,model,dimension,client=None):
        self.url=url;self.local_path=local_path;self.dimension=dimension;self._client=client;self.lock=RLock()
        self.collection=self.collection_for(model,dimension)
    @staticmethod
    def collection_for(model,dimension):
        return "resolveai_"+hashlib.sha256(f"{model}:{dimension}".encode()).hexdigest()[:16]
    def client(self):
        if self._client is None:
            self._client=QdrantClient(path=self.local_path,force_disable_check_same_thread=True) if self.local_path else QdrantClient(url=self.url,timeout=10,check_compatibility=False,prefer_grpc=False)
        return self._client
    def ensure(self):
        client=self.client()
        if not client.collection_exists(self.collection):
            try:client.create_collection(self.collection,vectors_config=models.VectorParams(size=self.dimension,distance=models.Distance.COSINE))
            except Exception:
                if not client.collection_exists(self.collection):raise
            if not self.local_path:
                for name in ("tenant_id","version_id","document_id"):
                    client.create_payload_index(self.collection,name,models.PayloadSchemaType.KEYWORD,wait=True)
        return client
    @obs.instrument("qdrant.upsert")
    def upsert(self,rows,vectors):
        try:
            with self.lock:
                client=self.ensure()
                client.upsert(self.collection,points=[models.PointStruct(id=r["id"],vector=v,payload={"tenant_id":r["tenant_id"],"document_id":r["document_id"],"version_id":r["version_id"]}) for r,v in zip(rows,vectors)],wait=True)
        except Exception:raise RAGFailure("vector_unavailable","Qdrant could not index the document. Check Qdrant storage and service.") from None
    @obs.instrument("qdrant.search")
    def search(self,tenant,version_ids,vector,limit,allowed_ids=None):
        if not version_ids:return []
        try:
            with self.lock:
                client=self.ensure()
                query_filter=models.Filter(must=[models.FieldCondition(key="tenant_id",match=models.MatchValue(value=tenant)),models.FieldCondition(key="version_id",match=models.MatchAny(any=version_ids))])
                if allowed_ids is not None:query_filter.must.append(models.HasIdCondition(has_id=allowed_ids))
                result=client.query_points(self.collection,query=vector,query_filter=query_filter,limit=limit,with_payload=False)
                return [(str(p.id),float(p.score)) for p in result.points]
        except Exception:raise RAGFailure("vector_unavailable","Qdrant vector search failed. Check Qdrant.") from None
    def delete_points(self,ids):
        if not ids:return True
        try:
            with self.lock:self.client().delete(self.collection,points_selector=models.PointIdsList(points=ids),wait=True)
            return True
        except Exception:return False
    def delete_version(self,tenant,version,model=None,dimension=None):
        collection=self.collection_for(model,dimension) if model and dimension else self.collection
        try:
            with self.lock:
                client=self.client()
                if client.collection_exists(collection):
                    filt=models.Filter(must=[models.FieldCondition(key="tenant_id",match=models.MatchValue(value=tenant)),models.FieldCondition(key="version_id",match=models.MatchValue(value=version))])
                    client.delete(collection,points_selector=models.FilterSelector(filter=filt),wait=True)
            return True
        except Exception:return False
    def health(self):
        try:
            with self.lock:self.client().get_collections()
            return True
        except Exception:return False
    def close(self):
        with self.lock:
            if self._client is not None:
                self._client.close();self._client=None
