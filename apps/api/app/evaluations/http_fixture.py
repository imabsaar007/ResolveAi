"""Explicit test-only HTTP Ollama substitute. Never enable in a real deployment."""
import os
import httpx
from fastapi import FastAPI, Request
from fastapi.responses import Response
from app.evaluations.fixture import FixtureModels

if os.getenv("RESOLVEAI_TEST_MODEL_FIXTURE") != "1":
    raise RuntimeError("The deterministic model fixture requires explicit test opt-in")
models = FixtureModels("qwen2.5:1.5b", "nomic-embed-text", 256)
app = FastAPI(title="TEST ONLY — deterministic model fixture", docs_url=None, redoc_url=None)

@app.get("/api/tags")
@app.post("/api/chat")
@app.post("/api/embed")
async def respond(request: Request):
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > 2 * 1024 * 1024:
            return Response(status_code=413)
    r = models.handle(httpx.Request(request.method, "http://fixture" + request.url.path, content=bytes(raw)))
    return Response(content=r.content, status_code=r.status_code, media_type="application/json")
