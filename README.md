# ResolveAI
**v1.1 · Nine-phase local-first AI operations project**

ResolveAI is a local-first, multi-tenant AI customer operations project. Phase 3 extends the authenticated foundation and LangGraph order investigator with tenant-scoped document ingestion, local Ollama embeddings, real Qdrant vector search, BM25, reciprocal rank fusion, optional BGE reranking, and cited knowledge evidence. Phase 4 adds a real MCP SDK tool server/client, persistent refund approvals, independent reviewer authorization, a transactional simulated ledger, customer notifications and an approval inbox. Phase 5 adds a SQL outbox, RabbitMQ/Celery workers, lease fencing, bounded retries, dead-letter handling, optional Valkey caching and local model fallback. Phase 6 adds a tenant-scoped operations dashboard with execution analytics, event inspection, retrieval citation inspection and local service health. Phase 7 adds a reproducible evaluation suite and opt-in local monitoring. Phase 8 hardens sessions, browser request handling and file ingestion; adds actual PostgreSQL concurrency tests, end-to-end and bounded load-test harnesses, release automation and deployment/runbook documentation. No real money is transferred and this is not a production deployment.

## Demo capabilities
- Log in to either of two independent synthetic organizations with five roles each.
- Dashboard from actual database aggregates, customer directory, searchable order records, shipment/payment inspection.
- Create support tickets, update status, inspect cases, see tenant-scoped audit activity.
- JWT access and rotating refresh sessions, Argon2id, database-backed role enforcement and cross-tenant constraints.
- Versioned FastAPI endpoints, Alembic migration, PostgreSQL Compose configuration, Next.js desktop/mobile UI, light/dark mode.
- No paid APIs or cloud service, no external deployment.
- Agent playground: conversational order investigation, model status, grounded responses, live SSE, tool evidence, node timeline, token/duration metrics and conversation history.
- Seven read-only tools and two context-bound refund tools, scoped independently of model outputs. Persistent checkpoints, cancellation, explicit provider errors and restart handling.

## Quick start (Docker, Windows PowerShell)
Install Docker Engine/Compose V2 or use Docker Desktop if its individual licensing applies. In this repo:
```powershell
Copy-Item .env.example .env
ollama pull qwen2.5:1.5b
ollama pull nomic-embed-text
docker compose up -d --build
docker compose ps
docker compose logs -f api
```
Linux/macOS:
```bash
cp .env.example .env
ollama pull qwen2.5:1.5b
ollama pull nomic-embed-text
docker compose up -d --build
docker compose ps
```
Open http://localhost:3000. Swagger: http://localhost:8000/docs. The API migrates and seeds automatically. Qdrant stores vectors; Valkey caches retrieval work; RabbitMQ, Celery worker and Beat handle queued jobs. See the Reliability tab and docs/RELIABILITY.md. To stop without deleting data: `docker compose down`. To deliberately erase local development data: `docker compose down -v`. 
**Note:** Actual PostgreSQL 16.2 integration tests passed. Full Docker Compose services and real Ollama models were not available in the authoring environment; run the laptop checks in [docs/RELEASE_CHECKLIST.md](docs/RELEASE_CHECKLIST.md). Existing Phase 7 users must sign in again after migration 0008; the old sessions are intentionally invalidated. Phase 1 pages still work with Ollama offline. Agent inference and dense retrieval require a running local Ollama server and installed models.

## Native no-Docker setup (SQLite development profile)
Python 3.12+, Node 22+ (Node 24 tested). Two terminals.
Windows PowerShell:
```powershell
cd apps/api
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt -c constraints.txt
alembic upgrade head
python -m app.seed
$env:QDRANT_LOCAL_PATH="./qdrant_local"
uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers --no-access-log --limit-concurrency 100
```
Linux/macOS:
```bash
cd apps/api
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt -c constraints.txt
alembic upgrade head
python -m app.seed
export QDRANT_LOCAL_PATH=./qdrant_local
uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers --no-access-log --limit-concurrency 100
```
Second terminal from repository root:
```bash
cd apps/web
npm ci
npm run dev
```
Open http://localhost:3000. Native mode deliberately uses local threads, not durable Celery jobs. Native mode defaults to `apps/api/resolveai.db`; don't export Compose DATABASE_URL when using native mode. Next.js uses a same-origin API proxy. No third-party CDN or fonts.

## Local models (Phases 2 and 3)
Install Ollama on the host (not a paid inference API). Choose qwen2.5:1.5b for a lightweight CPU-compatible starting point.

PowerShell or Linux/macOS:
```bash
ollama pull qwen2.5:1.5b
ollama pull nomic-embed-text
ollama list
```
If the Ollama app/service isn't running, start it with `ollama serve` in another terminal. Default local native API uses http://127.0.0.1:11434. Compose .env uses http://host.docker.internal:11434. If the container cannot reach the host-local Ollama service, use native mode or configure Ollama's listen address for the container network only with appropriate firewall controls; do not expose it to the public internet. 

To upgrade Phase 1, 2 or 3, extract this source into a new directory, preserve your existing .env and database/Compose volumes, add the new variables from .env.example, back up your data, and run `docker compose up -d --build` (migration 0004 applies automatically). The Compose project name remains resolveai; Qdrant is updated to v1.16.2, so back up the old vector volume before upgrading. Do not use down -v. For native mode run `alembic upgrade head` against your existing SQLite database path after installing the new dependencies. Seed is idempotent.

Log in, click **Agent playground**, then try:
- Investigate order AUR-1001
- Track shipment AUR-1001
- What about payment? (in the same successful conversation)
- Show order items for AUR-1001
- Investigate NOR-1001 (Aurora tenant: generic not-found)
- Refund AUR-1001 (refused; write tools not in this phase)

Inspect the execution timeline and expand tool evidence. If model health is unavailable, the real runtime reports an explicit failure. It must not pretend to have used a model. Ollama inference classifies intent and the backend builds the final response from authorized data.

## Phase 3: knowledge base walkthrough
1. Sign in as Aurora admin, open **Knowledge base**, upload `datasets/policies/aurora_returns.md` (a synthetic policy). Choose All workspace users for customer-facing policy. Staff-only is the default and is inaccessible to customers.
2. Observe extraction, chunking, embedding, activation and final ingestion progress. Click the document and inspect chunks and version history. Upload a changed file as a new version, or reindex the retained source. The old active version remains searchable until replacement succeeds.
3. In Retrieval lab, query **refund eligibility policy 30 days**. Compare Hybrid (Qdrant cosine + BM25Plus + RRF), Dense and Keyword, choose Top K, filter by document, inspect citations and component scores. Hybrid/dense require local embeddings; Keyword can operate without Ollama after indexing.
4. Open Agent playground and ask **What is the refund eligibility policy?**. Inspect the Knowledge evidence tool trace, cited excerpts, and no-evidence refusal for unrelated policy questions. This is intentionally extractive grounding, not LLM-generated paraphrasing.
5. Upload the staff-only synthetic example, then sign in as an Aurora customer or Northstar admin and verify access boundaries.

### Optional local cross-encoder (no paid API)
The default is transparent RRF without neural reranking. To enable the real BGE CPU cross-encoder in native mode, activate the API venv:
```bash
pip install -r requirements-rerank.txt
hf download BAAI/bge-reranker-base --local-dir ./models/bge-reranker-base
```
The download requires internet once and may require substantial disk/RAM. Review the model license. Set `RERANKER_MODEL_PATH` to the downloaded directory before starting the API (PowerShell: `$env:RERANKER_MODEL_PATH="./models/bge-reranker-base"`; Linux/macOS: `export RERANKER_MODEL_PATH=./models/bge-reranker-base`). Runtime only loads local weights, disables remote model code, and reports failures rather than pretending to rerank. For Compose, build a custom API image with optional dependencies and mount the model directory read-only; native is the simpler free option. Real Ollama and BGE model weights were not available in the authoring environment; tests verify the contracts with fixtures.

See [RAG pipeline](docs/RAG_PIPELINE.md) and [ADR-003](docs/ADR-003.md). Run `python scripts/smoke_rag_proxy.py` and `python scripts/smoke_rag_ui.py` against a clean synthetic demo (scripts create and delete sample documents). The test-only server can provide deterministic 128-dimensional embeddings when `EMBEDDING_DIMENSION=128`; never use fixture settings on real document indexes.

## Phase 4: end-to-end simulated refund
Use a fresh seeded demo (AUR-1001 can be refunded once). No paid payment service, external account or real money.
1. Sign in to Aurora as `customer@aurora.test`. Open **Agent playground** and enter **Check refund eligibility AUR-1001** to see the versioned business rule, or **Request refund AUR-1001** to propose the full captured amount. Explicit commands do not require Ollama; the graph uses a deterministic command gate instead of granting the model write intent.
2. The agent verifies scoped order, shipment, and payment facts through MCP. It saves a pending approval and releases the runner slot. No payment is modified. The conversation is paused, including after restart.
3. In a separate browser/incognito session sign in as `manager@aurora.test` (same password). Open **Approval inbox**, inspect customer, amount, versioned policy evidence, action arguments, digest and execution ID. A requester cannot self-approve; operators/customers/auditors cannot review.
4. Approve refund → Confirm approval. The service claims the exact pending action, revalidates eligibility and reviewer, updates the simulated payment status to refunded, writes the unique receipt, notification, audit and resumed execution in one SQL transaction. Reject or request clarification requires a note; those close the request without a refund. Expiry defaults to 30 minutes (APPROVAL_MINUTES).
5. Switch back to requester. The same execution completes with receipt and MCP tool evidence. Approval inbox → Notifications shows persisted local messages. The registry tab displays schemas, permissions, risks and invocation contexts. Replaying the same approval returns the existing receipt, never another refund.

The authoritative demo rule is in `app/approvals/policy.py`: order and shipment delayed, expected delivery at least 24h overdue, matching captured full amount, no prior refund. Uploaded policy text is untrusted evidence, not executable authority. The approval is an operational SQL checkpoint rather than a native LangGraph interrupt/checkpointer; resumption is deterministic and transactional. This is a **single-process** local design. PostgreSQL concurrency, full MCP external hosting/auth, distributed recovery, additional writes, and real inference remain future work.

### Optional standard local MCP client
The agent uses actual MCP SDK in-process client/server sessions. For a trusted local developer, a stdio server is available from apps/api:
```bash
python -m app.mcp_tools.stdio
```
Set MCP_ACCESS_TOKEN environment variable to a current short-lived ResolveAI access JWT, and use the same native DATABASE_URL and JWT_SECRET as the API. Never commit the token or pass it as a tool argument. Only read-only tools and eligibility are exposed externally, with authorization checked per call. Do not open the same persistent embedded Qdrant directory from two processes; configure Qdrant server for shared retrieval or use ordinary order tools. The agent proposal and reviewer execution contexts are internal application capabilities, not exposed through the external stdio server.

See [approval workflow](docs/APPROVAL_WORKFLOW.md) and [ADR-004](docs/ADR-004.md). The scripts `scripts/smoke_approval_proxy.py` and `scripts/smoke_approval_ui.py` require **separate fresh synthetic DBs**, since each refunds AUR-1001 once.

## Synthetic demo credentials
Password for every demo account: **ResolveDemo!2026**. Organization slugs: `aurora` and `northstar`. Email pattern: `admin@aurora.test`, `manager@aurora.test`, `operator@aurora.test`, `auditor@aurora.test`, `customer@aurora.test` (replace `aurora` with `northstar` for second tenant). These credentials are development fixtures, not secure deployment credentials.

Demo:
1. Sign into Aurora as admin. Inspect delayed order AUR-1001 and see real simulated shipment and payment state.
2. Navigate to Support tickets, create a case for Maya Sharma and select her order. Update to escalated or resolved.
3. Administration → recent audit events; verify the request IDs.
4. Sign out, sign into `customer@aurora.test` and verify only their records appear.
5. Sign into Northstar and confirm Aurora orders are inaccessible.

## Test
```bash
cd apps/api
python -m pytest -q
alembic check
cd ../web
npm run typecheck
npm run build
```
CI runs 46 foundation, agent, knowledge and approval tests using deterministic Ollama HTTP fixtures and an actual embedded Qdrant engine. Browser smoke script: install Playwright with `pip install playwright==1.62.0`, then `python -m playwright install chromium`, and run `python scripts/smoke_ui.py` from the root with both servers running and seeded development data. It creates a synthetic ticket. Run `python scripts/smoke_agent_ui.py` for the Phase 2 browser flow and `python scripts/smoke_agent_proxy.py` for the SSE flow; these require a configured model or explicit TEST ONLY fixture. See [test results](docs/TEST_RESULTS.md). For agent-specific design, see [AGENT_WORKFLOW.md](docs/AGENT_WORKFLOW.md). See [implementation plan](docs/IMPLEMENTATION_PLAN.md), [ADR](docs/ADR-001.md), [architecture](docs/ARCHITECTURE.md), [API](docs/API_REFERENCE.md), [database](docs/DATABASE_DESIGN.md), [security](docs/SECURITY.md), [deployment](docs/DEPLOYMENT.md), [troubleshooting](docs/TROUBLESHOOTING.md), [dependency notes](docs/DEPENDENCIES.md).

## Roadmap
Implemented Phase 2: local Ollama structured adapter, LangGraph, typed state, SSE, persisted trace. **Real inference not verified here; use the laptop setup above.** Phase 3 implemented: local RAG/Qdrant/BM25/RRF and optional local BGE reranker. Phase 4 implemented: MCP, independent approval, simulated refund ledger, notifications and execution replay. Phase 5 implemented: Celery/RabbitMQ, SQL outbox, Valkey and recovery (fixture-verified; live Compose services pending). Phase 6 implemented: AI Operations overview, execution and retrieval inspectors, model usage and service health (fixture-verified). Phase 7 implemented: 75 golden cases, isolated evaluation CLI and report viewer, explicit local OpenTelemetry/Prometheus instrumentation and optional Grafana/Jaeger stack. Phase 8: hardening. No fabricated metrics or simulated AI responses are presented. Only the simulated delayed-order refund is implemented as a new business mutation; cancellations, returns, account changes and external notifications remain out of scope.

License: MIT. See LICENSE. 

## Phase 5 upgrade and demo

Back up your Phase 4 data and let active native jobs finish. Merge Phase 5 source and new .env.example settings into your existing checkout; do not delete volumes. Set TASK_MODE=celery, BROKER_URL and VALKEY_URL for Compose, then run:

```bash
docker compose up -d --build
docker compose ps
docker compose logs -f worker beat api
```

Open the dashboard, send an investigation or upload a document, then inspect **Reliability**. Stop Ollama and submit a normal investigation to observe bounded retry/dead behavior; restart it before attempts exhaust to observe recovery. Do not perform failure injection on real data. To test the optional fallback, install an alternate tag with `ollama pull` and set OLLAMA_FALLBACK_MODEL to that exact tag. Both use host-local inference; no paid API keys. Native mode still works without Docker using TASK_MODE=local. See [Reliability design and constraints](docs/RELIABILITY.md).


## Phase 6 upgrade and demo

Back up the database and vector storage and merge this cumulative source into your checkout. No new environment variables or model downloads are required. Migration 0006 only adds analytics indexes. For Compose:

```bash
docker compose up -d --build
docker compose ps
```

For native mode, stop the running API, activate the existing API virtual environment, run `alembic upgrade head` from `apps/api`, and restart the API and web app. Keep your existing SQLite database and vector directory.

Open **AI Operations** in the sidebar. Log in as admin/manager/auditor for workspace-wide metadata, or operator/customer for personal records. Run agent investigations, review any pending approval, and ask a question grounded in uploaded knowledge. Explore **Overview**, **Executions**, **Retrieval history** and **Models & services**. Data is calculated from recorded executions and persisted tool calls, not mock chart data. Empty history reports zero counts and unavailable ratios/percentiles.

See [Operations console](docs/OPERATIONS_CONSOLE.md) for metric definitions, authorization, demo and limitations. The next phase adds an evaluation harness and observability.


## Phase 7 upgrade and demo

Preserve your data and merge this cumulative source. Migration 0007 adds evaluation reports and nullable W3C trace context to agent runs and queued tasks. Rebuild the default Compose stack (or update Python packages and run `alembic upgrade head` for native mode).

```bash
docker compose up -d --build
```

From apps/api in the Python virtual environment, install the updated dependencies, then evaluate:

```bash
python -m pip install -r requirements-dev.txt -c constraints.txt
python -m app.evaluations.runner --mode fixture --output ../../fixture-report.json
python -m app.evaluations.runner --mode local-model --output ../../local-report.json
```

Fixture mode exercises real application logic with a deterministic HTTP model substitute. Local-model mode requires configured Ollama chat and embedding models. Open **AI evaluations** as admin/manager to import the generated JSON, inspect per-case results and compare compatible reports. See [Evaluation guide](docs/EVALUATIONS.md).

Optional local observability (set a unique GRAFANA_ADMIN_PASSWORD first):

```bash
docker compose -f docker-compose.yml -f docker-compose.observability.yml up -d --build
```

Use [Grafana](http://localhost:3001), [Prometheus](http://localhost:9090) and [Jaeger](http://localhost:16686) on your own laptop. See [Observability guide](docs/OBSERVABILITY.md). This environment verified actual OTLP export and instrumentation, but did not run the Docker monitoring services or real Ollama weights. Next: Phase 8 verification and production hardening.

## v1.0 release and verification

- [Demo walkthrough and interview pitch](docs/DEMO_GUIDE.md)
- [Release checklist and isolated full-service smoke](docs/RELEASE_CHECKLIST.md)
- [Deployment and recovery runbook](docs/DEPLOYMENT.md)
- [Threat model and remaining risks](docs/THREAT_MODEL.md)
- [Actual verification results](docs/TEST_RESULTS.md) and [measured read-only fixture benchmark](docs/benchmarks/readonly-fixture.json)

The deterministic model fixture is for reproducible software tests only; it is never part of the default Docker stack, and its evaluation scores do not measure actual LLM quality. No subscriptions, model APIs, external telemetry or cloud hosting are required. Optional GitHub Actions jobs use the repository's available runner allowance; the same gates can run locally.

## Phase 9 — historical e-commerce import

Real historical data can now be imported from an authorized normalized CSV or user-downloaded Olist dataset. See [HISTORICAL_DATA.md](docs/HISTORICAL_DATA.md) for Windows commands, source links, converter, import dashboard, agent testing, currency/date mapping and limits. Historical workspaces stay separate from Aurora/Northstar, run with an independent administrator password and refuse demo refunds. No actual raw public data was bundled; use the documented original source or your own authorized CSV.
