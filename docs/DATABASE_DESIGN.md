# Foundation database design

All times are UTC; money uses integer minor units. Tenant-owned tables use an organization ID. Composite foreign keys reject cross-tenant links even if service-level code fails. Unique tenant/reference prevents order-number collision per tenant. UUIDs are not a substitute for access control. Refresh credentials are hash-only. Role/permission matrix and agent-related tables will be introduced by later migration phases, rather than empty placeholders.

```mermaid
erDiagram
 ORGANIZATIONS ||--o{ USERS : contains
 ORGANIZATIONS ||--o{ CUSTOMERS : owns
 USERS ||--o{ REFRESH_TOKENS : issues
 CUSTOMERS ||--o{ ORDERS : owns
 ORDERS ||--o{ ORDER_ITEMS : contains
 ORDERS ||--o| SHIPMENTS : tracks
 ORDERS ||--o| PAYMENTS : charges
 CUSTOMERS ||--o{ SUPPORT_TICKETS : opens
 ORDERS ||--o{ SUPPORT_TICKETS : references
 USERS ||--o{ AUDIT_LOGS : performs
```

Migration: `0001_initial_tenant_and_operations_schema`, generated and verified against SQLite. PostgreSQL must be verified in Compose. Ticket writes and audit events commit in one transaction; rotation uses a conditional update plus refresh insert in one transaction. PostgreSQL uniqueness and composite constraints provide integrity, while row-level-security and cross-worker locking for future refund operations are not yet implemented.

## Revision 0002

```mermaid
erDiagram
 USERS ||--o{ CONVERSATIONS : owns
 CONVERSATIONS ||--o{ AGENT_EXECUTIONS : contains
 AGENT_EXECUTIONS ||--o{ MESSAGES : records
 AGENT_EXECUTIONS ||--o{ AGENT_CHECKPOINTS : persists
 AGENT_EXECUTIONS ||--o{ TOOL_INVOCATIONS : traces
```

Composite owner FK from execution to conversation and tenant+execution FKs on child tables. Unique conversation_id/active_marker prevents concurrent active runs in one conversation while terminal active_marker is NULL. Unique execution/sequence preserves replay order; message execution/role uniqueness allows one request/result per run. Phase 2 tests exercise migrations against SQLite and compile PostgreSQL SQL offline; no PostgreSQL runtime claim.

## Migration 0003: Phase 3
Four tables: documents (tenant, creator, title, audience), document_versions (source bytes, SHA-256, version, chunk and embedding configuration, status, active/pending markers), document_chunks (tenant, document/version, ordinal, text, tokens, hash, page/section/offsets), ingestion_jobs (actor/version, progress, safe errors). Composite tenant foreign keys prevent cross-tenant relationships; deletion cascades. SQL active-version markers prevent duplicate current versions. See migration 0003 for authoritative schema and RAG_PIPELINE.md for the consistency model.

## Migration 0004
approvals (execution, order, requester/reviewer, exact arguments/evidence/digest, amount, expiry, status, pending marker); refunds (unique approval and tenant/order, exact amount, reviewer, simulated receipt); customer_notifications (unique refund, tenant/customer, local content). Composite tenant FKs on linked entities. Transaction commits payment status, refund, notification, audit, and completed execution together. Paused execution uses persisted running + awaiting_approval outcome, API maps to derived status. Migration adds tables without rewriting existing agent execution rows.

## Phase 5
`background_tasks` is the SQL outbox and authoritative lifecycle table. Unique (kind, resource_id) links a polymorphic agent execution or ingestion job; worker code validates resource tenant and actor, with a composite FK to users. Dispatch index covers status/due/publish_after; scoped queries use tenant/created_at. Claim tokens and lease expiry exist only in running state, with bounded attempt count. Domain creation and task insert commit atomically. SQL task rows are retained even if an ingestion resource is later deleted to preserve operational history. See RELIABILITY.md.

## Phase 6
Migration 0006 creates ix_agent_executions_tenant_created (tenant_id, created_at) and ix_tool_invocations_tenant_name_created (tenant_id, name, created_at). No new entity or destructive schema change; console aggregates existing execution/tool/task/approval and versioned knowledge records.

## Phase 7
Migration 0007 adds nullable traceparent (55-character W3C header) to agent_executions and background_tasks, allowing API-created traces to survive queue delivery. evaluation_reports has tenant/actor composite FK, timestamp, bounded validated content-free JSON report and tenant/date index. No prior data deleted; imported summaries are calculated from the case results.

## Phase 8: session family and PostgreSQL integration

`auth_sessions(id, user_id, expires_at, revoked_at, created_at)` owns a refresh-token family. Nullable legacy `refresh_tokens.session_id` plus a composite foreign key `(session_id,user_id)` keeps historic rows and prevents cross-user attachment. An active session is checked for access authorization; no-op UPDATE locks the family on refresh/logout. Legacy rows are revoked by 0008, without deleting any business data. Actual PostgreSQL 16.2 tests validated seeded 0007-to-head migration, schema drift, concurrent rotation/replay, duplicate refund decisions and concurrent worker claims. Application-level tenant scope remains essential; PostgreSQL row-level security is not implemented.

## Phase 9 historical imports
organizations now stores data_mode (demo or historical) and currency. import_batches holds per-tenant file SHA-256/source, outcome and bounded counts/errors; imported_orders binds one source-order digest and content digest to a tenant-scoped order and batch using composite FKs. Customer aliases and HIST references are tenant/source scoped. SQL constraints plus workspace row lock protect concurrent duplicate submission. Existing operational tables remain the agent's authority.
