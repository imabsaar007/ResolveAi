# Phase 4 — Approval-gated simulated refunds

```mermaid
flowchart TD
 A[Explicit refund request with one order reference] --> B[LangGraph validation and MCP eligibility]
 B -->|Ineligible or unavailable| C[Grounded refusal]
 B -->|Eligible| D[Persist proposal, exact digest, expiry, paused checkpoint]
 D --> E{Independent manager/admin review}
 E -->|Reject, clarification, expiry, cancellation| F[Close without refund]
 E -->|Approve exact digest| G[SQL claim pending action]
 G --> H{Revalidate requester, order, shipment, payment and policy}
 H -->|Changed| I[Blocked; no refund]
 H -->|Valid| J[Single SQL transaction: payment status, unique refund, notification, audit, execution receipt]
 J --> K[Replayable final SSE and requester history]
 K --> L[Same approval replay returns existing receipt]
```

## Capability model
- Real MCP SDK server with initialize/list_tools/call_tool, JSON Schema input/output validation and tool annotations. The agent uses SDK's connected in-memory client/server session (no fake JSON RPC), scoped actor context constructed by authenticated backend, never supplied by model/client. Optional local stdio server only exposes read tools; JWT validated per call.
- Nine tools: get_order, get_order_items, get_shipment_status, get_payment_status, get_customer (via scoped order), search_knowledge_base, check_refund_eligibility, propose_refund, execute_refund. Registry metadata includes roles, risk, input/output, timeout, retry and idempotency. No generic arbitrary commands/SQL/HTTP.
- Model classifier only recognizes existing read intents; exact user commands Request refund REF and Check refund eligibility REF take deterministic routes. No LLM output can choose write tools.
- Customers can request only their own orders, staff can request tenant orders, auditors only read. Requesters cannot approve their own requests. Admin and manager independently review same-tenant proposals. An operator sees only their requests, auditor sees tenant requests read-only.
- Policy v1: full refund for delayed shipment at least 24h overdue with matching captured payment and no existing refund. No partial refunds, cancellation, returns or other new write tools. Document RAG is evidence, not an authority for business rules.

## Persistence / state
`AgentExecution.status=running` plus `outcome=awaiting_approval` preserves old migration constraints, exposes derived status awaiting_approval through REST. Paused executions retain the unique active-conversation marker but release the execution slot. SQL proposal, exact canonical SHA-256 digest, evidence, expiry, trace and paused event commit together. The SSE feed ends at pause; cursor replay after review delivers final result. UI polls paused executions. Startup leaves paused executions intact; expiry sweeps lazily on approval/execution reads and startup, not on a dedicated timer.

The reviewer decision is bound to digest of proposal ID, tenant, request actor/order/amount/currency, execution, exact arguments, evidence, expiration and action. The decision body cannot override amount, order or payment. SQL claim checks pending state, digest and expiry; role, tenant/customer scope, current policy, shipment, payment facts are revalidated. Failed state validation is blocked. Reject, clarification, expiry and cancellation close the execution without payment mutation. Clarification requires a new request after obtaining the information.

The approval transaction atomically commits the payment transition captured → refunded, unique refund receipt, persisted local customer notification, audit events, tool invocation and final execution state/message/SSE. Unique order and approval refund constraints plus conditional writes prevent duplicate commits. Concurrent replay returns the existing receipt for a valid independent reviewer with matching digest. No queue, payment gateway or email delivery. A committed ledger result is authoritative if response delivery fails; fetch approval or replay it. No claims about exactly-once external side effects. A pending request has no real payment mutation.

SQL operational continuation is deterministic rather than using LangGraph's native interrupt/checkpointer. The application does not hold graph threads during human review. This version is single-process and does not have distributed worker ownership, automatic retry or proactive expiry scheduling. SQLite regression/concurrency tests do not prove PostgreSQL production behavior.
