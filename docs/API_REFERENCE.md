# API v1
Swagger: http://localhost:8000/docs. OpenAPI: http://localhost:8000/openapi.json.

| Method | Route (prefix /api/v1) | Access |
|---|---|---|
| POST | /auth/login | organization, email, password |
| POST | /auth/refresh | HttpOnly refresh cookie |
| POST | /auth/logout | refresh cookie |
| GET | /auth/me | authenticated |
| GET | /organizations/current | authenticated |
| GET | /users | admin, manager, auditor |
| GET | /customers[/{id}] | tenant or customer scope |
| GET | /orders[/{id}] | tenant or customer scope |
| GET | /tickets[/{id}] | tenant or customer scope |
| POST | /tickets | admin, manager, operator, owning customer |
| PATCH | /tickets/{id} | admin, manager, operator |
| GET | /audit | admin, manager, auditor |
| GET | /analytics | tenant or customer scope |

List endpoints use limit (1–100) and offset (0+); orders/customer/ticket lists accept q; orders/tickets accept status. All IDs are UUID strings. Error response contains detail and request_id; validation errors also return field and message. Missing/out-of-scope record returns 404. Unauthorized returns 401, wrong role 403.

Example login:
```bash
curl -X POST http://localhost:8000/api/v1/auth/login -H 'Content-Type: application/json' -d '{"organization":"aurora","email":"admin@aurora.test","password":"ResolveDemo!2026"}'
```
Copy access_token to a local shell environment variable, then:
```bash
curl http://localhost:8000/api/v1/orders?q=AUR-1001 -H "Authorization: Bearer $TOKEN"
```
Swagger UI supports Bearer auth; the token is not logged by the app.

## Phase 2: Agent API
All endpoints authenticated; conversation and execution ownership is tenant + user.

| Method | Path under /api/v1 | Purpose |
|---|---|---|
| GET | /agent/health | Local model availability and engine |
| GET | /agent/tools | Read-only tool registry + schemas |
| POST | /conversations | Create conversation (optional title) |
| GET | /conversations | List own conversations |
| GET | /conversations/{id} | Stored messages and latest 50 executions |
| POST | /conversations/{id}/executions | Submit message (202, run ID) |
| GET | /executions | List own runs |
| GET | /executions/{id} | Run + events + tool results |
| GET | /executions/{id}/stream?after=0 | Replay/live SSE (Bearer token) |
| POST | /executions/{id}/cancel | Request cooperative cancellation |

Examples: POST conversation with {}, then POST execution with {"message":"Investigate order AUR-1001"}. Stream with curl -N and an Authorization: Bearer header. Reconnect with Last-Event-ID. See AGENT_WORKFLOW.md. 429 indicates local concurrency limit, 404 means nonexistent or unauthorized, 422 invalid input. Provider failures are terminal execution events, not successful responses.

## Phase 3 — Knowledge API (all under /api/v1/knowledge)
All endpoints require authentication; document mutations permit only admin/manager.
| Method and path | Body / query | Result |
|---|---|---|
| GET /health | — | Qdrant health, configured embedding model/dimension, reranker configuration |
| GET /documents | limit, offset | Authorized document pages |
| POST /documents | multipart: file, title, audience=staff/tenant, chunk_size, overlap, strategy=fixed/recursive/document | 202 with document_id, version, job |
| GET /documents/{id} | — | Metadata, authorized versions and jobs |
| POST /documents/{id}/versions | multipart: file, chunk_size, overlap, strategy | 202 new version |
| POST /documents/{id}/reindex | JSON chunk_size, overlap, strategy | 202 reindex retained latest source |
| GET /documents/{id}/chunks | version_id, limit, offset | Text and page/section metadata |
| GET /jobs/{id} | — | Progress, stage and safe failure reason (staff only) |
| DELETE /documents/{id} | — | deleted, vector_cleanup_complete |
| POST /search | JSON query, mode=hybrid/dense/keyword, top_k, document_id (optional) | status, answer, results and per-source scores |

404 for unauthorized object IDs; 403 for forbidden writes; 409 for duplicates or conflicting versions; 422 for validation; 429 ingestion busy; 503 for unavailable retrieval dependency.

## Phase 4 operations
| Method | Path | Contract |
|---|---|---|
| GET | /api/v1/agent/tools | Nine tools, schema, roles, risk, invocation context and idempotency |
| GET | /api/v1/approvals | status, limit, offset; role/tenant-scoped |
| GET | /api/v1/approvals/{id} | Exact arguments, database policy evidence, action digest, receipt |
| POST | /api/v1/approvals/{id}/decision | decision=approve/reject/clarification, digest, note (required on rejection/clarification); independent manager/admin |
| GET | /api/v1/notifications | Local persisted customer messages, tenant/customer-scoped |

Existing POST /conversations/{id}/executions uses explicit Request refund REF or Check refund eligibility REF. GET /executions/{id} returns awaiting_approval status while paused. SSE sends paused then closes; after decision replay with after=last sequence to receive resumed tool result and done. Cancellation endpoint closes pending approval. 403 for role/self-approval, 404 foreign object, 409 stale/changed action, 422 invalid arguments. Successful replay returns the same receipt.

## Phase 5 — reliability
All routes use the existing bearer token. GET /api/v1/reliability/status returns queue configuration, scoped SQL state counts and cache metrics (admin/manager/auditor tenant-wide; other roles only own jobs and no tenant metric details). GET /api/v1/reliability/jobs accepts kind=agent|ingestion, status=queued|running|retry_wait|succeeded|dead|cancelled, limit and offset. POST /api/v1/reliability/jobs/{id}/cancel requests cooperative cancellation (202); terminal tasks return 409, foreign scope returns 404, auditors cannot cancel. Already paused approvals must use the existing approval cancellation path. Job success for a paused agent means the background operation finished, not that a refund was approved.
Agent SSE may emit retry and retry_started events; discard partial text on either. HTTP /health includes task_mode. /ready tests DB only; broker and worker liveness must be checked separately.

## Phase 6 — AI Operations (read-only)

All paths require authentication and use /api/v1/console. Workspace metadata for admin/manager/auditor; otherwise personal scope. Foreign tenant/object IDs return 404.

| Method/path | Query | Result |
|---|---|---|
| GET /summary | days (1–90, default 7) | Scoped submission cohorts, status/daily aggregates, terminal duration percentiles, recorded tokens/model groups, retrieval outcomes, current approvals/knowledge/jobs |
| GET /executions | days, status, model, q (literal execution/correlation ID prefix), limit, offset | Safe paged run metadata |
| GET /executions/{id} | limit, event_offset, tool_offset | Bounded event and tool metadata, task and approval status, owner-only conversation ID |
| GET /retrievals | days, status (all/ok/not_found/error), limit, offset | Actual agent knowledge tool invocation history |
| GET /retrievals/{id} | — | Metadata, owner-only reauthorized evidence, withheld count for owner only |

See OPERATIONS_CONSOLE.md for exact metric and authorization semantics. Query validation returns 422. No console mutations.

## Phase 7 — evaluation and telemetry
- GET /api/v1/evaluations?limit=20&offset=0 — tenant-scoped report summaries; admin/manager/auditor.
- POST /api/v1/evaluations — admin/manager import a schema-v1 report (200 case maximum, 100 reports per tenant); backend recomputes summary.
- GET /api/v1/evaluations/{id} — summary and case assertions; admin/manager/auditor. 404 for foreign workspace IDs, 403 forbidden role, 422 invalid schema.
- GET /metrics — process-local Prometheus exposition only while OBSERVABILITY_ENABLED=true; operator-network access, not tenant-scoped.
- /console/executions and /console/executions/{id} add nullable trace_id. API responses add X-Trace-ID only while instrumentation is enabled. See EVALUATIONS.md and OBSERVABILITY.md.

## Phase 8 request and session semantics

- `401`: missing/expired/revoked session, including any access token from a logged-out family or legacy token without sid. Refresh replay invalidates its family, not unrelated sessions. Log in again.
- `403`: forbidden role or unsafe request from an unapproved browser origin. Browser clients should use the same-origin web proxy.
- `413`: request body exceeds actual byte cap; `415`: unsupported compressed body; `400`: malformed body/length. Upload routes preserve normal multipart file limits.
- Read responses use no-store; no bearer token in URL/query. Previously authenticated live SSE will close on session revocation at the next authorization poll.

## Phase 9 historical imports
All under /api/v1/imports, separate historical workspace only: GET summary, GET list (limit/offset), GET /{id}, POST /preview (multipart file, source csv/olist), POST root (multipart file, source and confirmed=true). Admin/manager write, auditor read, other roles 403, demo workspace 409, cross-tenant detail 404. Preview does not write; commit inserts a completed/rejected ledger and atomically inserts domain rows only on success. HTTP 201 with state rejected indicates a recorded validation rejection, not data insertion.
