"""Test-only local API with deterministic model HTTP fixtures and disposable synthetic data."""
import sys
import os
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps/api"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps/api/tests"))

import fakeredis
import httpx
import uvicorn
from qdrant_client import QdrantClient
from app.main import create_app
from app.core.config import Settings
from app.core.database import Base
from app.seed import seed
from app.agents.provider import OllamaProvider
from app.rag.vectorstore import QdrantStore
from app.rag.embeddings import OllamaEmbeddings
from app.evaluations.fixture import FixtureModels

if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="resolveai-release-fixture-") as d:
        s = Settings(database_url="sqlite:///" + d + "/fixture.db", embedding_dimension=256,
                     qdrant_local_path=":memory:", dense_min_score=.4, ollama_timeout_seconds=2,
                     agent_timeout_seconds=12)
        transport = httpx.MockTransport(FixtureModels(s.ollama_model,s.embedding_model,256).handle)
        vector = QdrantStore(s.qdrant_url, ":memory:", s.embedding_model, 256,
                             client=QdrantClient(":memory:"))
        app = create_app(s, agent_provider=OllamaProvider(s.ollama_url, s.ollama_model, transport=transport),
                         embedding_provider=OllamaEmbeddings(s.ollama_url, s.embedding_model, 256, transport=transport),
                         vector_store=vector,
                         cache_client=fakeredis.FakeRedis(decode_responses=True))
        Base.metadata.create_all(app.state.engine)
        seed(app.state.session_factory)
        if os.getenv("RESOLVEAI_TEST_HISTORY")=="1":
            from app.imports.provision import provision
            provision(app.state.session_factory,"history","Historical fixture","admin@history.test","HistoricalDemo!2026","BRL")
        print("TEST FIXTURE ONLY — no real model inference or production data.", flush=True)
        uvicorn.run(app, host="127.0.0.1", port=8000)
