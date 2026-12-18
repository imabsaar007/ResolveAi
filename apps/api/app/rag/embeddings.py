"""Local Ollama embedding provider; no simulated runtime fallback."""
import math
from app.observability import telemetry as obs
import httpx
from app.rag.contracts import RAGFailure

class OllamaEmbeddings:
    def __init__(self,url,model,dimension,timeout=45,transport=None):
        self.url,self.model,self.dimension,self.timeout,self.transport=url.rstrip("/"),model,dimension,timeout,transport
    @obs.instrument("ollama.embed")
    def embed(self,texts:list[str],query=False):
        if not texts or len(texts)>16:raise RAGFailure("embedding_batch","Embedding batch must contain 1–16 texts.")
        prefix="search_query: " if query else "search_document: "
        # Nomic retrieval task prefixes; other models can ignore the prefix.
        inputs=[prefix+t for t in texts]
        try:
            with httpx.Client(base_url=self.url,timeout=httpx.Timeout(self.timeout,connect=3),trust_env=False,follow_redirects=False,transport=self.transport) as c:
                r=c.post("/api/embed",json={"model":self.model,"input":inputs,"truncate":False,"keep_alive":"2m"})
                if r.status_code==404:raise RAGFailure("embedding_model_missing","Embedding model is not installed. Pull the configured Ollama embedding model.")
                r.raise_for_status();vectors=r.json()["embeddings"]
        except RAGFailure:raise
        except httpx.HTTPError:raise RAGFailure("embedding_unavailable","Cannot execute local embeddings. Check Ollama and the configured model.") from None
        except (ValueError,KeyError,TypeError):raise RAGFailure("invalid_embedding","Embedding service returned an invalid response.") from None
        return validate_vectors(vectors,len(texts),self.dimension)

def validate_vectors(vectors,count,dimension):
    if not isinstance(vectors,list) or len(vectors)!=count:raise RAGFailure("invalid_embedding","Embedding batch count mismatch.")
    for v in vectors:
        if not isinstance(v,list) or len(v)!=dimension or any(type(x) not in (int,float) or not math.isfinite(x) for x in v) or not any(v):
            raise RAGFailure("invalid_embedding","Embedding dimensions or values are invalid. Check EMBEDDING_DIMENSION.")
    return vectors
