# Local deployment
See README for setup. Compose starts PostgreSQL, Qdrant, Valkey, RabbitMQ, Celery worker, Beat, API and web; no heavy optional profiles or model downloads are triggered. It needs Docker Engine + Compose V2. Docker Desktop licensing depends on its terms; an individual developer can instead use open-source Docker Engine on Linux or WSL2. All app ports bind localhost. Database/vector/cache are internal. Do not use development defaults on a public interface.
 
The SQLite mode needs Python 3.12 and Node 22+, no Docker. SQLite is not a distributed database and not a production replacement for PostgreSQL.

Future Ollama recommendations: 8 GB: qwen2.5:1.5b quantized; 16 GB: qwen2.5:3b; 32 GB: qwen2.5:7b; actual memory depends on model quantization and context. Install models only after checking available disk/RAM, then use `ollama pull qwen2.5:1.5b`. Phase 1 doesn't call Ollama.

Phase 2 requires the host-local Ollama service only for model inference; `ollama pull qwen2.5:1.5b`. API is a single process (do not use multiple Uvicorn workers). Use private host access only. Default AGENT_CONCURRENCY=1, OLLAMA_TIMEOUT_SECONDS=45 and AGENT_TIMEOUT_SECONDS=90.

## Phase 3 upgrade
Preserve existing database and Compose volumes; back up storage, merge .env.example additions and pull nomic-embed-text. Migration 0003 creates knowledge tables. Updated Qdrant image v1.16.2 is the server target; actual Docker/PostgreSQL/Qdrant-server startup still requires laptop validation. Native QDRANT_LOCAL_PATH=./qdrant_local persists the real embedded vector index; keep that directory with the SQLite database. See README for optional BGE installation.

## Phase 4 upgrade
Preserve and back up existing SQLite/Compose database and vector storage. Apply new dependencies and migration 0004 with alembic upgrade head, or rebuild Compose. Merge APPROVAL_MINUTES=30 from .env.example. Use separate requester and reviewer accounts. Existing orders previously refunded in the demo cannot be refunded again; use a fresh synthetic development DB for repeated demos.

## Phase 5 upgrade
Drain active Phase 4 jobs, back up DB/Qdrant, merge the new .env.example parameters, and rebuild Compose. Migration 0005 adds durable background_tasks. Keep DB/vector/broker volumes. Worker and Beat wait for API readiness and the RabbitMQ healthcheck. Do not run local/queued modes against the same active DB. See RELIABILITY.md for commands and limitations.

## Phase 6 upgrade
Back up data and preserve existing volumes. Rebuild Compose (migration 0006 adds two indexes) or run alembic upgrade head in native mode. No new settings. Open AI Operations; verify service health, run list and role-specific retrieval inspection. See OPERATIONS_CONSOLE.md.

## Phase 7 upgrade
Back up state and merge .env.example changes, reinstall dependencies for native mode. Migration 0007 preserves data. Base Compose remains lightweight; use docker-compose.observability.yml overlay only if local hardware can support the optional monitoring stack. See EVALUATIONS.md and OBSERVABILITY.md. Docker monitoring startup, actual model inference and PostgreSQL deployment require laptop validation.

## v1.0 upgrade (Phase 8)

1. Stop new submissions, wait for queued or running jobs to finish, and take a backup with services in a consistent state. Keep existing `.env` values and Docker volumes. Do not use `down -v` on your working data.
2. Add the Phase 8 settings from `.env.example`: exact `BROWSER_ORIGINS`, `ACCESS_MINUTES`, `REFRESH_DAYS`. Rebuild Compose; API entrypoint applies 0008. Native profile: update dependencies, run `alembic upgrade head`.
3. Sign in again. All legacy sessions are deliberately invalidated. Verify `/ready`, worker/Beat status, Qdrant health, model availability and an authorized read. Verify independent refund approval only on synthetic data.
4. Keep network exposure private and loopback; the settings for strong secrets and HTTPS are guardrails, not an Internet-ready deployment certification.

### Backup and recovery (local demo)

When writers are stopped, keep a PostgreSQL logical backup, vector data and configuration together. From the **existing** project's root, with its PostgreSQL service running, an example Linux/WSL shell command is:

```bash
docker compose exec -T postgres pg_dump -U resolveai -d resolveai -Fc > resolveai-backup.dump
```

Use the actual configured user/database if different. Store backup files encrypted and outside Git. For SQLite, stop API/worker and copy the database file and Qdrant local directory together. For external Qdrant, stop writes, take a consistent volume backup or a Qdrant snapshot, and record collection model and dimension; SQL contains document text and metadata needed to re-ingest if the index is lost. Do not copy a live database file from an actively writing process.

Restore drills must use an isolated new database and vector storage, never overwrite the only copy. Validate schema revision, tenant counts, document versions, refund ledger and pending task state before starting workers; recovering from a prior backup can lose later commits. Broker messages can be re-published from SQL's durable task ledger, but effects in a real external integration would require reconciliation. A full database+vector restore drill was not executed in the authoring environment.

### Incident runbook

- DB unavailable: stop new work, restore connectivity; do not fake a healthy readiness result.
- Queue unavailable: keep durable SQL jobs; check RabbitMQ logs and worker/Beat, then allow dispatcher/retry. Do not delete task rows to clear a backlog.
- Model unavailable: inspect agent health, model tags and configured timeout. Enable optional local fallback only after installing it. No paid fallback.
- Qdrant unavailable: ingest/retrieve may fail or use supported keyword fallback; check document version state, recover vector storage or re-ingest authorized files.
- Compromised session: sign out family, rotate operator secrets if needed, investigate audit metadata. A JWT-secret rotation requires re-login; revoke affected DB sessions and refresh credentials separately. No secrets in logs.
- Unexpected refund: all refunds in this project are simulated; inspect approval, payment and receipt transactions, and retain audit evidence.
