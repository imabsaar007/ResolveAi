# 8–10 minute interview demonstration

**Pitch:** ResolveAI is a local-first, multi-tenant customer operations agent that turns order questions into scoped, auditable tool calls, answers policy questions from document evidence, and pauses before sensitive simulated actions. I built the operational platform around the model—not a chatbot wrapper.

## Before the interview
Use fresh synthetic demo data (Aurora/Northstar), local Ollama, and the quick start in README. Check `/ready`, model health, and worker status. For a laptop without enough model memory, use the deterministic fixture and clearly label it software integration, not model quality. Run the smoke once beforehand in a separate disposable instance. Open two separate browser contexts for requester and manager.

Demo accounts: organization `aurora`, email `admin@aurora.test`, `customer@aurora.test`, `manager@aurora.test`, password `ResolveDemo!2026`. The other organization is `northstar` (e.g. admin@northstar.test). These are synthetic public demo credentials.

| Minutes | Show | Explain |
|---|---|---|
| 0–1 | Sign in; operations dashboard | PostgreSQL is authoritative; scoped RBAC and session-family JWT. |
| 1–3 | Agent playground: "Investigate order AUR-1001" | FastAPI → durable job → LangGraph intent → MCP tool with independent DB access check → streamed persisted response. Inspect tool trace and SSE. |
| 3–4 | Knowledge base: upload datasets/policies/aurora_returns.md, title Returns Policy, audience tenant. Search "Customers may request a refund for eligible merchandise within 30 days of delivery". Ask agent "What is the refund eligibility policy?" | Ollama embeddings, Qdrant dense + BM25, reciprocal rank fusion, source citations, abstention when no evidence; optional BGE. |
| 4–6 | Customer: "Request refund AUR-1001"; separate manager reviews and approves in Approval inbox. Customer sees result and notification. | Model cannot execute the refund. SQL approval digest, independent review, transaction, idempotent replay and receipt. No money moves. |
| 6–7 | Reliability and AI Operations | SQL outbox, RabbitMQ/Celery, retry/lease fences, dead-letter job ledger, Valkey cache, local traces and evidence. |
| 7–8 | AI Evaluations: import datasets/evaluation/fixture-report.json; inspect a case and checks | 75/75 fixture regression cases passed, not real-model accuracy. Explain eval metrics and real-mode comparison. |
| 8–10 | Security, tests, trade-offs | 77 backend regression checks and 4 actual PostgreSQL integration checks; browser+HTTP fixture smoke and bounded read-only load. Distinguish actual test scope from remaining Docker/live model gates. |

## Interview-ready design decisions

- **Why a graph?** Explicit state transitions and allowed tools; persistence permits inspection, cancellation and resuming approval. Not an unconstrained autonomous executor.
- **Why PostgreSQL and Qdrant?** SQL for authority, relationships, transactional ledger and audit, vector search for approximate semantic candidates; reauthorize evidence against SQL.
- **Why RabbitMQ/Celery?** Separate potentially slow inference and ingestion; DB job ledger survives publish failure. Delivery is at-least-once, domain effects are idempotent and fenced.
- **How do you prevent hallucination?** Tools return authoritative facts, RAG sources are scoped and cited, uncertain retrieval abstains. The model can still misclassify; evaluate real models independently.
- **How do you handle latency?** Check request duration, queue wait, node/MCP/LLM times, token usage, retrieval ranking, timeout and p95. Scale workers only after measuring model and DB bottlenecks.
- **What would you change for real production?** Trusted HTTPS ingress, managed identity, RLS, restore drills, capacity planning/load tests, streaming/resource limits, parser sandbox, real payment provider reconciliation, independent security and privacy review.

Do not claim cloud deployment, production traffic, real LLM quality from deterministic fixtures, or real payment effects. No paid resources are required for the demo.
