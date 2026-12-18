# Troubleshooting
- **API error on login:** check `http://localhost:8000/ready`, API logs, database URL, migration, seed. Ensure server runs on 8000.
- **Frontend cannot reach API:** Next rewrites target API_INTERNAL_URL; set before building or start dev server with defaults.
- **Container not ready:** `docker compose ps` and `docker compose logs api postgres`; credentials must match database created on first boot.
- **Password fails:** use matching organization slug/email and seeded password; do not try a real credential. If 429, wait one minute.
- **Schema missing:** run `alembic upgrade head` in apps/api before seed. Do not destroy an existing DB to fix a migration.
- **Dependency downloads blocked:** use an internet-connected developer machine to install free dependencies. The archive does not vendor packages or models.

- **Model unavailable:** run `ollama list`, then `ollama pull qwen2.5:1.5b` if needed. If native, start `ollama serve` when no Ollama service is already running. Verify the model tag and OLLAMA_URL.
- **429 agent busy:** one model execution at a time by default. Wait or request cancellation (in-flight inference may have to finish).
- **SSE disconnected:** reconnect in the playground. Events persisted before disconnect are replayed. An interrupted process is marked failed; start a new investigation.

## Phase 3
- Vector index unavailable: start the Compose qdrant service or set QDRANT_LOCAL_PATH=./qdrant_local for native single-process mode. Do not run two local Qdrant clients on the same directory.
- Embedding error: run ollama pull nomic-embed-text, check configured local Ollama URL, and confirm EMBEDDING_DIMENSION=768 for the default model. Reindex documents if changing embedding models.
- Failed ingestion: inspect safe job error, correct source/config, reindex or upload a new version. Old successful version stays active. Scanned PDFs need OCR separately.
- Reranker unavailable: install optional dependency and download BGE weights to a local directory, or unset RERANKER_MODEL_PATH. No automatic fake ranking.
- Insufficient evidence: try keywords, a smaller query, correct workspace/access and relevant documents. Do not treat similarity as calibrated confidence.

## Phase 4
- Approval unavailable: check the current workspace and role; the requester cannot review their own proposal. Expired/rejected/blocked requests require a new explicit request.
- If a network response is interrupted during review, fetch the approval again; do not create a new payment action. The receipt is persisted atomically.
- Refund blocked: only delayed orders with a matching captured payment and shipment overdue at least 24h qualify. Changed facts require a fresh proposal.
- Request refund AUR-1001 works without Ollama; normal natural-language questions still require local model availability. AUR-1001 can be refunded once per seeded database.

## Background execution
- Queued jobs with publish failures: check RabbitMQ status, BROKER_URL credentials and worker logs. SQL retains work and dispatcher republishes.
- Running without progress: inspect worker logs and lease expiration; after expiration a replacement worker may claim the job.
- Dead job: inspect safe error code; correct local model/Qdrant/broker settings and submit a fresh authorized run/reindex. Do not replay a business mutation.
- Cache unavailable: retrieval still works; check Valkey service and URL. Cache metrics are best-effort.
- Native mode with no jobs: expected; enable the full Compose stack for durable jobs.
