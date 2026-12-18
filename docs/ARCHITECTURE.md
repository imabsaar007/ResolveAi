# Architecture — Phase 1

```mermaid
flowchart LR
 Browser[Next.js React UI] -->|same origin REST| Web[Next.js proxy]
 Web --> API[FastAPI v1]
 API --> Auth[Auth / role and tenant checks]
 Auth --> Ops[Customer operations services]
 Ops --> DB[(PostgreSQL)]
 Auth --> DB
 API --> Audit[Audit / correlation]
 Audit --> DB
 Q[(Qdrant: provisioned)] -. Phase 3 .-> API
 V[(Valkey: provisioned)] -. Phase 5 .-> API
 O[Host Ollama] -. Phase 2 .-> API
```

SQLite is a development/test alternate; Docker Compose is the PostgreSQL target. UI queries use TanStack Query, clear cached tenant data on logout, and call only authenticated versioned endpoints. Analytics aggregate real authorized records, not made-up AI executions. No WebSocket/SSE or AI graph yet. API schema lives in Swagger at localhost:8000/docs.

## Lifecycle
1. POST login with organization slug, email and password.
2. Server verifies Argon2id and writes hashed refresh credential + audit event.
3. Browser stores JWT in memory, cookie held by browser; next request sends bearer JWT.
4. Backend resolves current user, enforces tenant/customer scope before record access; writes preserve referential integrity and audit in same transaction.
5. Frontend re-fetches actual data on mutation, request IDs appear in audit history.

## Phase 2 addition

Next.js agent playground → authenticated conversation API → bounded in-process runner → LangGraph → local Ollama classifier → deterministic allowlisted tools → DB verification → response renderer → persisted SQL events/SSE. Read AGENT_WORKFLOW.md for diagrams and actual behavior. The business services and Phase 1 API remain unchanged.

## Phase 3 addition
Knowledge Base → multipart FastAPI routes → bounded SQL-backed ingestion worker → parsers/chunks → local Ollama embeddings → Qdrant → SQL active version. Authorized retrieval combines BM25Plus and Qdrant, RRF, optional local BGE, confidence gates and context budgeting. The same retriever backs the LangGraph policy tool and Retrieval Lab. See RAG_PIPELINE.md.

## Phase 4 addition
LangGraph → official MCP client/server capability layer → SQL-authoritative eligibility → durable pause/approval inbox → independent reviewer → exact-action compare-and-set → local transactional payment ledger + notification + audit + resumed execution/SSE. See APPROVAL_WORKFLOW.md.

## Phase 5 reliability extension
API submission -> SQL transaction + outbox -> RabbitMQ -> Celery workers -> fenced domain transactions. Beat and API dispatcher recover unpublished and expired work; Valkey is disposable; the SQL ledger handles retries and dead letters. See RELIABILITY.md and ADR-005.md.
