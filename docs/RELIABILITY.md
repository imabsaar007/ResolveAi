# Phase 5: local-first reliability

## Architecture
```mermaid
flowchart LR
 UI[Next.js] --> API[FastAPI]
 API -->|domain + outbox: one transaction| SQL[(PostgreSQL)]
 API --> DISP[SQL dispatcher]
 BEAT[Celery Beat] --> MAINT[Maintenance worker]
 MAINT --> DISP
 DISP -->|opaque task ID; durable publish| MQ[(RabbitMQ)]
 MQ --> AG[Agent worker]
 MQ --> ING[Ingestion worker]
 AG --> SQL
 ING --> SQL
 AG --> OLL[Local Ollama primary / optional fallback]
 AG --> MCP[Authorized MCP tools]
 MCP --> SQL
 ING --> Q[(Qdrant)]
 AG --> V[(Valkey)]
 ING --> V
 DISP -->|terminal dead task ID| DLQ[Dead-letter queue]
```

The Compose stack starts one Celery worker consuming three separate task queues (`resolveai.agent`, `resolveai.ingestion`, `resolveai.maintenance`) with prefetch 1 and concurrency 1 to fit a developer laptop. `resolveai.dead` is deliberately not consumed automatically. RabbitMQ is internal to the Compose network. The API process also polls the SQL outbox. Celery Beat dispatches maintenance every 15 seconds so a healthy worker can recover work even if the API process is down. Run more workers selectively by queue only after measuring local Ollama/Qdrant and PostgreSQL capacity.

## Delivery and crash recovery

1. A POST commits the existing agent/ingestion resource and its unique `background_tasks` row atomically. HTTP 202 does not promise that a broker is reachable.
2. Dispatch reserves a publish cooldown window in SQL before sending. A missing confirm or crash after reservation leads to a later re-publish. No user message, document bytes, JWT, or executable tool arguments enter broker messages.
3. A worker compare-and-set claims a queued/due or expired-running row. The claim contains an attempt counter and random fencing token, plus a lease expiration. A heartbeat renews the lease. Domain writes verify the token and lease in the same SQL transaction. Duplicate and stale deliveries cannot write under a superseded token.
4. Transient dependency failures use bounded, exponential backoff with jitter. A task is retried by the SQL dispatcher once due, not by also enabling Celery automatic retries. A reclaimed attempt restarts the read-only graph or ingestion work, preserving checkpoints, rather than resuming arbitrary internal model state.
5. At the final attempt, a nonrecoverable job becomes SQL `dead` with a safe error code. It is sent to the RabbitMQ dead queue via the same recoverable outbox mechanism. Invalid/permanent domain failures also go dead. A lost publish confirmation can duplicate dead records in RabbitMQ; SQL's unique row is authoritative. Dead letters contain only kind and ID. Retry by submitting a fresh authorized investigation or reindexing; never blindly replay a refund.
6. If a worker dies after it commits a successful operation (or durable approval pause), the next owner reconciles the already-terminal domain state without executing it again. Approved simulated refunds still execute exclusively via the independent, synchronous Phase 4 SQL transaction. A cancellation is cooperative; a completed domain transaction takes precedence.
7. Ingestion uses new UUID point IDs per attempt. Only SQL-authorized active chunk IDs participate in dense search. Old or orphaned Qdrant points cannot influence ranking or expose content. Best-effort cleanup handles failed attempts; a hard process kill or ambiguous activation commit can leave orphans. The Phase 5 system does not yet include a periodic orphan garbage collector.

States: queued → running → succeeded; running → retry_wait → running; running → dead / cancelled. Domain resources remain compatible with existing Phase 4 enums. An agent awaiting human approval has finished its background job, but the agent execution is still paused.

### Cache and fallback
Valkey uses Redis wire protocol, with bounded connection/read timeouts and brief offline suppression. It is expendable: API/worker operations continue without cache. Embedding keys hash tenant, model, dimension, prefix-mode, text, and query actor. Dense ranking cache keys hash the exact active, authorized chunk/version fingerprint, scope and query settings. Cached values are numeric vectors or candidate IDs/scores, never response text or user credentials. SQL reruns scope checks before returning excerpts. A tenant-scoped cache metrics view reports hits/misses/errors, with a rolling expiry. These counters are best-effort, not billing or monitoring guarantees. Sign-in limits use shared minute-window counters when cache is available, plus the earlier per-process sliding limit. On outage only the local limit remains; do not treat it as production DDoS protection.

`OLLAMA_FALLBACK_MODEL` optionally points to an alternate installed local model. The classifier retries locally through a per-worker circuit breaker; deterministic graph and schema validation remain unchanged. No fake model response or cloud fallback. Both models can fail, resulting in an explicit failure/retry. Breaker cooldown is per process, not shared telemetry; health in API describes that process's model check, not the worker's breaker.

## Operational commands

```bash
docker compose ps
docker compose logs -f worker beat api
docker compose exec rabbitmq rabbitmqctl list_queues name messages_ready messages_unacknowledged
docker compose exec valkey valkey-cli ping
docker compose restart worker
```

Reliability tab exposes SQL counts, attempts, last update, retry due time, dispatch failures, dead-letter publish flag, cancellation, and cache stats. It is not a live broker inventory. Admin/manager/auditor can inspect their tenant's jobs; other roles only their own. Auditors cannot cancel. Model fallback selection is persisted in the agent trace. A retry event clears partial text from an interrupted attempt.

### Deployment caveats
Drain Phase 4 native tasks before upgrading to Phase 5 queued mode; the outbox is created for **new** submissions, not retroactively. Keep a single operating mode per database. Native `TASK_MODE=local` uses the existing single-process threads and does not provide durable jobs. Embedded Qdrant is forbidden in queued deployments; use the shared Qdrant server. PostgreSQL is required for real multiprocess deployment; SQLite is used here for tests. Deploy on localhost only: the default broker/DB credentials and simulated data are not production secrets.

Verification in this environment: actual Celery worker with memory transport, SQL/embedded Qdrant, deterministic Ollama HTTP-level fixtures, and fakeredis. RabbitMQ server, Valkey server, PostgreSQL runtime, real model inference and Compose were not executable here. The task transport and cache clients are real implementations; these fixture results are not evidence of live RabbitMQ/Valkey/PostgreSQL/Compose behavior.
