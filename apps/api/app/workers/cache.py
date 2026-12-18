"""Optional Valkey-compatible caches. No raw prompts or response bodies stored."""
import hashlib,json,logging
from time import monotonic,time
from redis.retry import Retry
from redis.backoff import NoBackoff
from redis import Redis
from redis.exceptions import RedisError
from app.rag.embeddings import validate_vectors
from app.rag.contracts import RAGFailure
log=logging.getLogger("resolveai.cache")

class Cache:
    def __init__(self,settings,client=None):
        self.namespace=settings.cache_namespace;self.ttl=settings.cache_ttl_seconds;self.offline_until=0.0
        self.client=client if client is not None else Redis.from_url(settings.valkey_url,decode_responses=True,socket_connect_timeout=.4,socket_timeout=.4,retry=Retry(NoBackoff(),0)) if settings.valkey_url else None
    def key(self,kind,*parts):
        digest=hashlib.sha256(json.dumps(parts,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
        return self.namespace+":"+kind+":"+digest
    def usable(self):return self.client is not None and monotonic()>=self.offline_until
    def offline(self):self.offline_until=monotonic()+3
    def login_allowed(self,identity,limit=20):
        if not self.usable():return None
        try:
            key=self.key("login-limit",identity,int(time()//60))
            with self.client.pipeline(transaction=True) as pipe:count,_=pipe.incr(key).expire(key,120).execute()
            return count<=limit
        except Exception:self.offline();return None
    def metric(self,tenant,kind,event):
        if not self.usable():return
        try:
            key=self.key("metrics",tenant,kind,event)
            with self.client.pipeline(transaction=False) as pipe:pipe.incr(key);pipe.expire(key,86400);pipe.execute()
        except Exception:self.offline()
    def get(self,tenant,kind,key):
        if not self.usable():return None
        try:
            raw=self.client.get(key)
            if raw is None:self.metric(tenant,kind,"miss");return None
            if len(raw)>1_000_000:raise ValueError()
            value=json.loads(raw);self.metric(tenant,kind,"hit");return value
        except Exception:self.metric(tenant,kind,"error");self.offline();return None
    def set(self,tenant,kind,key,value,ttl=None):
        if not self.usable():return
        try:
            data=json.dumps(value,separators=(",",":"),allow_nan=False)
            if len(data)<=1_000_000:self.client.set(key,data,ex=ttl or self.ttl)
        except Exception:self.metric(tenant,kind,"error");self.offline()
    def stats(self,tenant):
        empty={kind:{event:0 for event in ("hit","miss","error")} for kind in ("embedding","ranking")}
        if not self.client:return {"enabled":False,"available":False,"ttl_seconds":self.ttl,"metrics":empty}
        try:
            self.client.ping()
            for kind,events in empty.items():
                for event in events:events[event]=int(self.client.get(self.key("metrics",tenant,kind,event)) or 0)
            return {"enabled":True,"available":True,"ttl_seconds":self.ttl,"metrics":empty}
        except Exception:return {"enabled":True,"available":False,"ttl_seconds":self.ttl,"metrics":empty}
    def close(self):
        if self.client:
            try:self.client.close()
            except Exception:pass

def embeddings_cached(cache,provider,texts,tenant,model,dimension,query=False,user_id=None):
    if not cache or not cache.client:return provider.embed(texts,query=query)
    # Actor scope for queries; tenant scope for document vectors, model/version/prefix included.
    keys=[cache.key("embedding",tenant,user_id if query else "document",model,dimension,"nomic-prefix-v1","query" if query else "document",t) for t in texts]
    output=[None]*len(texts);missing=[]
    for i,key in enumerate(keys):
        v=cache.get(tenant,"embedding",key)
        if v is not None:
            try:output[i]=validate_vectors([v],1,dimension)[0]
            except RAGFailure:pass
        if output[i] is None:missing.append(i)
    if missing:
        vectors=validate_vectors(provider.embed([texts[i] for i in missing],query=query),len(missing),dimension)
        for i,v in zip(missing,vectors):
            output[i]=v;cache.set(tenant,"embedding",keys[i],v,ttl=min(cache.ttl,300) if query else cache.ttl)
    return output
