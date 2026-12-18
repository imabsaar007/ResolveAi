# Incremental plan and acceptance gates

| Phase | Acceptance criterion | Status |
|---|---|---|
| 1 Foundation | Migrate empty DB; idempotently seed 2 tenants; verify login, refresh rotation, customer scope, role authorization, real dashboard, order and ticket workflows, API and UI tests/build | SQLite/API/production build verified; Compose and browser checks pending |
| 2 Agent | Ollama adapter, actual LangGraph, scoped tools, durable operational checkpoints, SSE, execution inspection | Implemented; automated graph tests use Ollama HTTP fixture; real local model and PostgreSQL deployment still pending |
| 3 RAG | Validated uploads, versioned tenant chunks, dense + BM25, RRF, local reranker and evidence | Implemented; SQLite + embedded Qdrant + explicit model fixtures verified; actual Ollama/BGE and Compose pending |
| 4 Operations | MCP registry, exact-action approval, transactional refunds, replay tests | Implemented; SQLite/MCP and concurrency replay tests verified; PostgreSQL/Compose pending |
| 5 Reliability | Celery/RabbitMQ, task retry/DLQ, Valkey and recovery | Implemented and fixture-verified with actual Celery memory transport; live RabbitMQ/Valkey/PostgreSQL/Compose pending |
| 6 Dashboard | Executions, citations, approval inbox, knowledge, model/admin views | Implemented; SQLite/fixture data, access-scope tests and Chromium production UI verified; live Compose pending |
| 7 Eval/observability | 60+ cases, measured reports, tracing and metrics | Implemented; 75-case fixture evaluation, SDK export and worker trace test, UI and config verified; actual Ollama and live Docker monitoring pending |
| 8 Hardening | Postgres/integration, E2E/load, CI, deployment and demo | Implemented; real PostgreSQL 16.2 checks, local HTTP/browser E2E and bounded fixture load verified; actual Compose service job, real-model quality and remote CI pending |
| 9 Historical ingestion | Separate historical workspace, normalized CSV/Olist adapter, validation/dedup, provenance, analytics, agent integration and import UI | Implemented; actual source dataset must be supplied by operator |

Do not mark a later phase complete until its acceptance tests have run. Phase 1 SQLite tests do not prove PostgreSQL concurrency or network-service health.

