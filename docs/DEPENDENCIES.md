# Dependency and license notes
ResolveAI source: MIT (project decision, review before public publishing).
Foundation dependencies: FastAPI (MIT), SQLAlchemy (MIT), Alembic (MIT), PostgreSQL (PostgreSQL License), Python (PSF), Pydantic (MIT), PyJWT (MIT), cryptography (Apache-2.0/BSD), Next.js/React/Tailwind/TanStack Query/Recharts (MIT), Lucide (ISC), Qdrant (Apache-2.0), Valkey (BSD-3-Clause). Docker Engine (Apache-2.0); Docker Desktop terms differ. Future models have separate licenses; check the actual model tag before redistribution. No third-party assets or model weights bundled. Direct dependencies pinned to installed versions observed in the workspace; Phase 2 regenerated a fresh dependency installation and records Python constraints.txt and npm package-lock.json. No license audit performed.

Phase 2: LangGraph and LangChain Core (MIT); Ollama (MIT engine; actual model tags have separate licenses). LangSmith client is a transitive dependency; external tracing is explicitly disabled. No weights or browser binaries are included.

Phase 3 adds pinned qdrant-client, rank-bm25, pypdf, python-docx and python-multipart. constraints.txt regenerated from the tested venv. Optional requirements-rerank.txt adds sentence-transformers; model weights must be downloaded separately and their licenses reviewed. BGE executes CPU-only by default. Optional environment and weights not tested in this workspace.

Phase 4 adds mcp==1.26.0 and transitive pins in constraints.txt. The official Python SDK is used for in-process client/server sessions and optional local read-only stdio; no paid service or external MCP endpoint.

Phase 5 adds Celery 5.6.2 (queue runtime), redis-py 7.1.0 (Valkey client), RabbitMQ 4.1-management-alpine container, and fakeredis 2.32.1 (test-only fixture); transitive pins updated. No paid APIs, model weights or server binaries are bundled.

Phase 8 adds no paid service or required runtime library. Actual PostgreSQL 16.2 was provisioned temporarily in the authoring environment for integration; no server binary or authoring-only pgserver dependency is shipped. Playwright/Chromium are optional test-only tooling. GitHub Actions package source after successful main CI; manual advisory workflow is supplied but not executed here. It accesses advisory registries on demand.
