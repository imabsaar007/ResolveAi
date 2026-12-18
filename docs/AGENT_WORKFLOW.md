# Phase 2 — Local order investigator

## Design
This is a real LangGraph StateGraph (langgraph 1.0.5) executing an acyclic, conditional, bounded workflow. Ollama's /api/chat endpoint returns a Pydantic-generated JSON schema containing exactly one allowed intent. It never supplies arbitrary tool arguments or gets direct database/network/shell access. The backend extracts the order reference from the user's text (or from a previously verified reference in this same conversation), maps the classification to a fixed allowlist, scopes each lookup to the current user and tenant, and constructs the final response deterministically from the returned fields. This deliberate grounding trade-off limits open-ended prose but avoids unaudited factual claims about orders. In Phase 2 no policy answers or refunds were simulated; see subsequent phase sections.

```mermaid
flowchart TD
 Start([Start]) --> Validate[Validate input and detect direct injection]
 Validate -->|refuse or clarify| Render[Render grounded response]
 Validate -->|continue| Classify[Ollama structured classification]
 Classify --> Plan[Deterministic tool selection]
 Plan -->|unsupported or missing reference| Render
 Plan -->|authorized read| Tools[Execute allowlisted scoped tools]
 Tools --> Verify[Verify reference and tool results]
 Verify --> Render
 Render --> Check[Validate output]
 Check --> End([Persist terminal result])
 Classify -. provider failure .-> Error([Persist explicit failure])
 Tools -. failure .-> Error
```

## Intent routing

| Intent | Tools |
|---|---|
| order_summary | get_order, get_shipment_status, get_payment_status, get_order_items |
| shipment_status | get_shipment_status |
| payment_status | get_payment_status |
| order_items | get_order_items |
| unsupported | none |

A missing or ambiguous reference yields a clarification. A wrong-tenant, wrong-customer, or nonexistent reference returns the same not-found response. Direct refund/cancellation/write requests and common direct prompt injection patterns are refused; the real security boundary is the allowlist plus backend authorization. The order reference and tenant/user IDs never come from the model. All mutations were disallowed in Phase 2; Phase 4 adds only the explicit approval-gated refund flow described below. Tool outputs omit names, email, addresses and payment credentials. Item lists capped to 20 records.

## Execution persistence and streaming

Each execution has an owner, model tag, state, intent, reference, status, timing, input/output token counts and correlation ID. Each graph node emits start/completion events and commits operational snapshots after completion. Tool invocations record name, schema-validated arguments, result, duration, status. Terminal status, assistant message and audit row commit together. The DB contains no private model reasoning.

A persistent event sequence from agent_checkpoints powers the SSE stream. A reconnecting client sends Last-Event-ID or after parameter to replay missing events. Event types: queued, running, node_started, node_completed, tool, delta, done; heartbeat comments while waiting. Delta chunks are slices of **validated deterministic response**, not fabricated LLM token-by-token output. Measured token counts are from Ollama's classification request. In tests they are fixture values, not benchmark evidence.

```mermaid
sequenceDiagram
 participant UI as Web playground
 participant API as FastAPI
 participant DB as Database
 participant W as Bounded agent runner
 participant L as Ollama
 UI->>API: POST conversation/executions
 API->>DB: Insert run, user message, queued event
 API-->>UI: 202 execution ID
 UI->>API: GET execution/stream (Bearer JWT)
 API->>DB: Read checkpoint events
 W->>DB: running + validate checkpoint
 W->>L: /api/chat with JSON schema
 L-->>W: typed intent
 W->>DB: classify / plan checkpoints
 W->>DB: authorized order lookups + tool trace
 W->>DB: verified response checkpoints / delta events
 W->>DB: assistant message + terminal event
 API-->>UI: SSE events in sequence
```

## Limits and failure modes

- Default 1 simultaneous local model execution, configurable up to 4 for hardware capacity. No unbounded queue: 429 when busy. One active run per conversation enforced by database constraint.
- Acyclic graph (recursion_limit=12), 4 tools maximum, 2,000-character input, Ollama num_ctx 2048 and num_predict 64, 45s model timeout and 90s execution budget. No automatic model retry or cloud fallback yet.
- Cancellation is cooperative between nodes and tool invocations. An in-flight blocking Ollama request may run until it returns or times out; no subsequent tool is executed if the user has cancelled. An API restart marks interrupted runs failed and unlocks the conversation.
- Conversation memory is deliberately minimal: last verified reference and stored history. No raw previous customer conversation or tool data sent to the model. Regular user can read only their own conversation/execution data, including other staff in the same tenant.
- Phase 2 checkpoints are durable SQL records of operational state, **not** LangGraph native resumable checkpointer state. Live graph native pause/resume, approval interrupts, distributed queue, bidirectional real generated text, MCP and write tools are future phases.
- Keep API single process for now. Startup recovery assumes exclusive worker ownership; multi-process/replica safety requires Phase 5 worker leases and durable queue.
- Tool and model failure return explicit failed state. If Ollama isn't installed/running or the model is missing, there is no synthetic success path.

## Phase 3 policy path
Classification adds knowledge_policy; the allowlisted read-only search_knowledge_base tool retrieves SQL-authorized evidence instead of making business writes. Evidence is persisted in tool trace and rendered with citations or an explicit insufficiency response. No document text enters the intent-classification prompt.

## Phase 4 refund path
Exact Request refund REF command bypasses model classification; actual LangGraph validates and calls MCP check_refund_eligibility, then runner calls internal propose_refund to atomically pause. SQL continuation after human review creates verified simulated receipt and terminal response. The pause releases the runner slot and survives restart; no native LangGraph interrupt/checkpointer yet. Existing reads and RAG also use actual MCP sessions. See APPROVAL_WORKFLOW.md.
