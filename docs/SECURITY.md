# Phase 1 security
- Opaque refresh tokens (SHA-256 digest only), 7-day expiry, single-use rotation; 15-minute signed access JWT in browser memory. Since v1.0, logout revokes the complete refresh session family and existing access JWTs for it immediately fail authorization; replay of a rotated refresh token revokes the family. Non-development requires a unique 32+ character secret and HTTPS cookies.
- Argon2id password storage: 64 MiB, 3 iterations, 4 lanes, per-password random salt. Development fixture passwords are public synthetic credentials, never for real data.
- Login throttle 20 attempts/minute/IP, locally in one API process. Not a distributed or abuse-proof rate limiter.
- Authorization is resolved from current DB user, not client-supplied tenant ID or JWT role. Customers see only own customer/order/ticket records; read-only auditor cannot write, operators cannot enumerate users or audit logs.
- SQLAlchemy bound parameters; composite foreign keys; no raw user SQL.
- Strict HttpOnly same-site refresh cookie; no access tokens in localStorage. UI proxy same-origin, no permissive CORS middleware. Localhost ports only by default.
- API records request IDs, route templates, duration, status; avoids request bodies/passwords/tokens. Audit event rows include actor/action/resource/correlation IDs.
- Remaining: external security review, distributed ingress rate limiting, DB RLS, user provisioning and permission editing, retention and isolated untrusted-file scanning. Do not expose this milestone publicly.

## Phase 2 security boundary
- No externally supplied model URL, tenant ID, user ID, tool name or tool arguments accepted from clients. Operator-configured Ollama URL restricted to localhost, private IPv4 or named container/host. No redirects or external tracing.
- Fixed allowlist, no SQL/shell/HTTP tools, no writes. User input and structured intent are untrusted. Every tool independently reloads current user and applies tenant/customer scope.
- Each conversation/run is owner-bound; SSE and replay cannot be read by another user even in same tenant. Model gets only user's current text; order data stays in backend.
- No private model reasoning stored; conversational messages and scoped order records are persisted. Retention/deletion/security review still pending. Prompt injection heuristic is not a complete defense.
- Cancellation cooperative; model may finish in-flight call but no later tools execute. API process is single-worker only.

## Phase 3 knowledge boundaries
Documents default staff-only; customers can see tenant-visible active versions only. Staff can see authorized history. Admin/manager writes audited. Qdrant contains IDs/vectors, not source text; SQL scope enforced before dense/BM25 and rechecked before returning evidence. Uploads use file signature/encoding, count and size checks but are not a complete antivirus/parser sandbox; run only trusted local documents in this development build. Historical agent traces and backups may retain previously authorized extracts after a document is deleted. Policy excerpts are evidence, never executable instructions. No external model API is configured.

## Phase 4 business mutations
Explicit command gate prevents LLM-selected arbitrarily write-capable tools. MCP identity and context are backend-derived, per-call authorization with strict input/output schemas. External stdio is limited to read-only calls. Independent reviewer, exact digest, expiration and current scoped business facts required. Approved amount cannot be supplied by the reviewing client; simulated refund uniqueness and conditional payment change are checked transactionally. No live money or external messages. Audit and trace persist actor, outcome and receipt. Reviewer notes are visible to authorized requesters, so do not enter sensitive staff-only details.

## Phase 5
Opaque task IDs only travel via RabbitMQ. Workers revalidate tenant/actor and fence domain writes with SQL lease tokens. No cache of final model answers or authorization decisions; embeddings and scores/IDs are still potentially sensitive derived data and must remain within the trusted local network. Cache/model failures do not bypass authorization. Shared sign-in limiter is optional and degrades to local throttling. No public broker or Valkey ports. Default Compose credentials are local-development only.

## Phase 6
AI Operations separates tenant-wide metadata from owner content. Admin/manager/auditor can see tenant-level operational metadata; other roles see personal records. Raw prompts, tool input/output and checkpoint payloads are excluded, and only owners can inspect reauthorized active citations. Cross-tenant access returns 404. Existing trace retention remains unchanged. See OPERATIONS_CONSOLE.md for scope and caveats.

## Phase 7
Evaluation imports require admin/manager; reads permit admin/manager/auditor within tenant. Reports contain no raw model/knowledge data and are untrusted imported measurements. Telemetry opt-in, no external endpoint or incoming traceparent propagation, fixed attributes and low-cardinality process counters. Monitoring endpoints are local operator-level, not tenant-aware. Do not expose them to untrusted networks. See OBSERVABILITY.md.

## Phase 8 — v1.0 hardening

- Session-bound JWTs: the server validates issuer/audience/expiry and active `sid` in SQL on every authorized HTTP or MCP stdio call. Refresh serializes on the session row; rotation never extends its absolute lifetime. Revoked/expired family IDs are denied. Active SSE streams recheck authorization on each poll. Already authorized in-flight domain work is not retroactively undone.
- Browser unsafe methods require an exact configured Origin if supplied and reject cross-site Fetch Metadata. Native clients without Origin remain bearer/cookie-authenticated. SameSite=Strict, HttpOnly, same-origin proxy; HTTPS/Secure cookies and unique non-default secret required for production settings. No permissive CORS.
- Actual body bytes are bounded (64 KiB normal, 256 KiB evaluation reports, 6 MiB multipart uploads; individual file checks still apply). Compressed bodies, malformed lengths and oversized/unsafe DOCX archives are rejected. This is not malware detection.
- API responses are no-store, frame-denied and nosniff. Web responses have a restrictive same-origin CSP (inline scripts/styles remain for framework hydration), frame denial and restrictive permissions. App containers run without elevated privileges or Linux capabilities. Direct service endpoints are local-only by default.
- Login limiter remains shared across users behind a single proxy address unless trusted ingress rate-limiting is designed separately. Application does not trust arbitrary forwarded client addresses.
- Migration 0008 revokes all legacy refresh rows (old JWTs without sid are invalid). Preserve the SQL database and rotate credentials carefully. Audit events do not contain raw refresh tokens.

See THREAT_MODEL.md for boundaries and gaps.

## Phase 9: historical imports
Only trusted local provisioning creates a historical tenant with its own administrator and currency. Admin/manager imports only; auditor can inspect. Stable tenant/source-scoped hashes pseudonymize external IDs; not anonymous for all threat models. CSV schema forbids extra PII fields and does not persist raw CSV content. Product labels still require operator review. Imported orders are immutable; one atomic bounded transaction and a workspace row lock serialize concurrent commits. Exact file replays and identical source orders dedup; conflict rejects the entire batch. Historical orders cannot execute demo refunds. No live payment, real-time synchronization, or full DLP is implemented.
