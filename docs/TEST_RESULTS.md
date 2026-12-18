# Phase 1 verification report
Test date: 2026-12-17. Environment: Python 3.12.16, Node 24.24.0, SQLite, workspace-provided dependency distributions. Tests below run on local processes and synthetic data only.

| Check | Result |
|---|---|
| Alembic revision upgrade from empty SQLite DB | Pass |
| Seed two organizations; run seed a second time | Pass |
| Alembic schema drift check | Pass |
| PostgreSQL migration SQL compilation (offline, not executed) | Pass |
| Compose YAML parse, expected 5 services | Pass |
| Pytest: password hash/verify, health and protected auth, idempotent seed, refresh rotation and logout, cross-tenant access, customer scope, order detail/pagination, ticket workflow and audit, invalid ticket ownership, DB tenant FK | 10 passed |
| Next.js TypeScript check | Pass |
| Next.js optimized production build | Pass |
| Live FastAPI and built Next.js processes: HTTP requests through same-origin web proxy; readiness, login, authenticated dashboard aggregates, order detail, ticket create/update, audit, refresh, logout | Pass |
| Playwright UI browser smoke | Not executed: browser binary unavailable (Chromium launcher failed before opening a page). Script provided. |
| Actual PostgreSQL container, Qdrant/Valkey readiness, Docker image builds | Not executed: Docker, psql and daemon unavailable |
| Fresh process dependency install | Blocked by environment package registry access; not verified |
| LLM, retrieval, approvals, worker, eval and tracing | Out of scope for this phase; pending |

No speed, scale, security certification or production readiness claims. Browser layout and PostgreSQL deployment are not validated. Complete those checks on the target laptop before moving to Phase 2. Dependency pins match observed installed versions; full transitive lockfiles and shadcn CLI integration are pending. The UI uses custom local Tailwind/component styling and Lucide instead of shadcn-generated primitives.

# Phase 2 verification report (2026-12-17)

Fresh Python 3.12 venv install (including real LangGraph 1.0.5) and npm install succeeded. Python constraints generated and npm lockfile saved. Model requests in automated checks use a deterministic Ollama-shaped **test fixture**, not actual local inference. The graph, tool execution, SQLite, SSE and frontend are real.

| Check | Result |
|---|---|
| Apply migration 0001, seed, apply 0002, Alembic drift check | Pass (SQLite) |
| PostgreSQL dialect compile both revisions offline | Pass |
| pytest foundation + agent tests | **22 passed** |
| pip dependency consistency | Pass |
| Next.js typecheck + optimized production build | Pass |
| Live built Next.js / FastAPI HTTP + SSE: auth, graph, all 4 tools, exact delta reconstruction, cursor replay | Pass (26 events in fixture run; not a benchmark) |
| Playwright headless Chromium: login, create conversation, live investigation, expand tool result, follow-up, reload persistence, dark mode, 375px viewport no horizontal page overflow, logout | Pass |
| Visual inspection of desktop light/dark and mobile screenshots | Done |
| Installed/running actual Ollama model and its generation quality | Not validated; Ollama binary was unavailable, download endpoint timed out |
| PostgreSQL server, Docker Compose, Qdrant and Valkey containers | Not executed; no Docker daemon/psql |
| Native LangGraph durable checkpointer pause/resume | Not implemented: SQL operational checkpoints and replay only |

## Reproduction
1. From apps/api, install requirements-dev.txt with constraints.txt, run `alembic upgrade head`, `python -m app.seed`, and `python -m pytest -q`.
2. Start actual Ollama per README, then the API. Start web after `npm ci`, `npm run dev`.
3. From repo root, `python scripts/smoke_agent_proxy.py` and optionally `python scripts/smoke_agent_ui.py` after installing Playwright and its browser.
4. **Test-only alternative**, not a real AI demo: from apps/api in a separate terminal with the project's venv active, run `python -m uvicorn mock_ollama_http:app --app-dir tests --host 127.0.0.1 --port 11435`. Start the API with `OLLAMA_URL=http://127.0.0.1:11435` (PowerShell: `$env:OLLAMA_URL="http://127.0.0.1:11435"`). This explicit setting points the same production adapter to a deterministic local HTTP contract fixture. No fixture configured in defaults. Restore real Ollama URL afterwards.

# Phase 3 verification report (2026-12-17)

| Check | Result |
|---|---|
| SQLite migration from revision 0002, prior seeded data preserved; upgrade to 0003; schema drift | Pass |
| PostgreSQL migration SQL compilation (not server execution) | Pass |
| Full pytest regression suite | **35 passed** (22 prior + 13 knowledge), one upstream LangGraph pending deprecation warning |
| Qdrant embedded vector engine, SQL activation and isolation, real BM25Plus/RRF | Pass |
| PDF/TXT/Markdown/DOCX/CSV extraction, splitting, upload validation, duplicate detection, versioning, failed replacement, reindex/delete, scope, context and abstention | Pass |
| Ollama HTTP adapter contract / dimension validation, reranker adapter and deterministic test ranking | Pass with explicit fixtures; actual weights not loaded |
| pip consistency, TypeScript check, optimized Next.js build | Pass |
| Real running FastAPI + built Next.js proxy: multipart, job polling, real persistent embedded Qdrant, dense/keyword/hybrid, LangGraph policy citations, deletion | Pass (27 SSE events; not a performance benchmark) |
| Headless Chromium: login, upload, job progress, retrieval/citation inspection, dark theme, 375px mobile, agent policy answer, delete and logout | Pass |
| Actual Ollama nomic-embed-text/qwen2.5 model inference, BGE neural reranker, Docker/PostgreSQL/Qdrant server | Not executed in this environment |

The live walkthrough and automated tests explicitly used a local test-only HTTP fixture with 128-dimensional deterministic embeddings, not actual neural models. Native default production adapter targets Ollama and 768 dimensions. RRF and Qdrant were real. No model quality, latency or scale benchmark was conducted.

# Phase 4 verification report (2026-12-17)
| Check | Result |
|---|---|
| SQLite migration 0003 → 0004 and drift check | Pass |
| PostgreSQL dialect migration SQL compilation | Pass, not server execution |
| Full regression pytest | **46 passed** (35 prior + 11 Phase 4), one upstream LangGraph pending deprecation warning |
| Real MCP SDK in-process protocol and external stdio subprocess initialize/list_tools/call_tool with scoped read-only JWT | Pass |
| Explicit command gate, read tool schema, eligibility, scope, self-review, digest, pending uniqueness | Pass |
| Reject / clarification / expiry / requester cancellation / changed business state | Pass |
| API runner restart with pending approvals and concurrent reviewer replay | Pass |
| Forced notification persistence failure rolls back payment / refund / approval / notification, then retry succeeds | Pass |
| Actual built Next.js → FastAPI proxy, customer proposal/pause, independent reviewer, receipt replay, resumed SSE, notification | Pass |
| Playwright two independent browser sessions: pending state, review confirmation, live requester resume, receipt trace, registry, notifications, desktop/dark/375px mobile, logout | Pass |
| TypeScript check, production build, pip consistency | Pass |
| Actual Ollama/BGE weights and Docker/PostgreSQL/Qdrant server | Not executed in this environment |

The Phase 4 write flow is deterministic and was tested with no Ollama service. All business data and money amounts are synthetic; no external payment/email API was called. No load, distributed concurrency or security certification claims. Phase 1–3 model tests continue using explicit test fixtures. No external service credentials or generated local database included in the source archive.

# Phase 5 verification report (2026-12-17)

| Check | Observed result |
|---|---|
| Full backend regression | **57 passed** (46 prior tests + 11 reliability tests), one upstream LangGraph pending deprecation warning |
| Final reliability-only rerun after queue declaration/admission changes | **11 passed** |
| Celery execution | Actual Celery memory-transport worker consumes agent and ingestion messages, commits domain outcomes and SQL task state |
| Retry and DLQ | Temporary inference failure, bounded retry, eventual success or dead-letter publish; SQL tracks publish failure when broker fixture is offline |
| Crash recovery | Expired lease reclaimed, stale token rejected, concurrency claim CAS, exhausted attempts finalized, already-committed read and approval pause reconciled without duplicates |
| Authorization and cancellation | Tenant isolation, queued cancellation, capacity-limit transaction rollback, existing approval regression tests |
| Cache | fakeredis protocol fixture: ranking hits, active version changes, tenant isolation, dependency failure, shared sign-in rate-limit counters |
| Fallback | Two explicit Ollama HTTP fixtures, breaker open and half-open primary recovery |
| Database migration | Migrated SQLite from seeded 0004 to 0005, Alembic check: no new upgrade operations detected; PostgreSQL migration SQL generated offline |
| Frontend | Next.js 0.5.0 application production build and type check passed; Chromium browser smoke passed with memory-queue/fakeredis fixture, real deterministic approval proposal, job ledger filtering, mobile layout and dark mode |
| Dependencies | pip check: no broken requirements |

**Scope:** Docker engine, live RabbitMQ, Valkey, PostgreSQL, external Qdrant server and real model inference were unavailable in the authoring environment. Test transport and fake cache fixtures are explicitly not those live services. Browser screenshots inspected at 1440px and 375px; no screenshots, DB, logs, test credentials beyond synthetic documented defaults, model weights, node_modules or virtual environments are bundled. No throughput, production readiness or exactly-once transport claims.

# Phase 6 verification report (2026-12-17)

| Check | Observed result |
|---|---|
| Full backend regression | **63 passed** (57 prior + 6 console tests), one upstream LangGraph pending deprecation warning |
| Console-specific tests | **6 passed**: empty and exact aggregate cases, UTC windows, filter/pagination, actual graph retrieval, tenant and role isolation, source audience/version authorization, queued approval lifecycle and latency exclusion |
| Migration | Seeded SQLite upgraded 0005 to 0006; Alembic check found no new operations; PostgreSQL schema generated offline |
| UI | TypeScript check and Next.js production build passed |
| Chromium | Actual API proxy, deterministic fixture ingestion and graph runs, date/status filters, exact trace navigation, owner-only citations, model/service checks, dark mode, reduced motion, 1440/1024/768/375px and landscape layouts |
| Dependency consistency | pip check passed |

**Scope:** Test-only HTTP fixtures for Ollama and embeddings/rerank, embedded Qdrant, SQLite and fakeredis; no live Docker, PostgreSQL, RabbitMQ, Valkey, external Qdrant or inference weights in this environment. No measured production-scale performance, accuracy or cost claims. Screenshot data represents executed synthetic fixture workflows, not production data.

To reproduce the UI smoke with no model downloads, use a disposable development instance. With dev/test Python dependencies installed, start the fixture from the API virtual environment using `python ../../scripts/run_console_fixture.py` inside apps/api; start the web app against localhost:8000. From the repo root, run `python scripts/smoke_console_ui.py` with Playwright and Chromium installed. Use a fresh fixture on each run; never bind it publicly or reuse a real data directory.

# Phase 7 verification report (2026-12-17)

| Check | Observed result |
|---|---|
| Full backend regression | **70 passed** (63 existing + 7 new); one upstream LangGraph pending deprecation warning |
| Golden fixture suite | **75/75 passed**, all eight categories, no-mutation 75/75, expected abstention 11/11, authorization-scoped source checks 27/27 |
| Retrieval fixture measurements | 16 answerable ranking cases: recall@K 1.0, precision@K 0.25 (one relevant source in K=4), MRR 1.0; 16 citation fidelity cases 1.0 |
| Regression gate | Repeated identical-config 75-case fixture run compared against saved baseline; no previously passing case regressed |
| OpenTelemetry | Actual SDK and in-memory span exporter; correct API/graph/MCP/Ollama/retrieval spans, no prompt identifiers in metrics/spans; persisted SQL outbox parent context restored for worker claim |
| OTLP | Real HTTP exporter delivered protobuf to local receiver fixture; local endpoint allowlist and disabled scrape tested |
| Prometheus | Actual client counters/histograms exposed, bounded path-template labels, recorded tokens and worker attempt outcomes |
| Report persistence | Recomputed metrics, invalid schema/duplicate ID checks, admin/manager import, auditor read, operator denied, cross-tenant report 404 |
| DB upgrade | Seeded SQLite 0006 -> 0007; Alembic check found no additional operations; offline PostgreSQL upgrade SQL generated |
| Frontend | TypeScript and production build passed; Chromium real API proxy import of measured report, assertion inspect, search/status filters, controlled regressed test report, baseline comparison, dark and responsive 1440/1024/768/375px and landscape layout |
| Config | Compose overlay, Prometheus and Grafana provisioning YAML parsed; dashboard JSON seven panels; live services not started |
| Dependencies | pip check passed |

Fixture mode uses deterministic lexical classification and hashed embeddings via HTTP transport, actual LangGraph/MCP/SQLite/Qdrant and real app route processing. The archived fixture report is a measured local software regression result, not real-model quality, answer accuracy, performance or security certification. Real models, GPU/CPU inference, Docker/PostgreSQL/RabbitMQ/Valkey/external Qdrant, live Grafana/Prometheus/Jaeger stack, CI execution and production load tests require laptop validation. No paid services or actual money movement. The screenshots and deliberately modified browser-test regression report are not shipped.

# Phase 8 / v1.0 verification report (2026-12-17)

| Check | Observed result |
|---|---|
| Backend regression | **77 passed, 4 opt-in PostgreSQL skipped** in ordinary suite; separate PostgreSQL run below. One upstream LangGraph warning. |
| Actual PostgreSQL 16.2 | **4/4 passed** on disposable UTF-8 cluster: seeded SQL migration from 0007, Alembic check, concurrent refresh replay, concurrent approval receipt/ledger/payment/notification consistency, concurrent claim and lease recovery. |
| Security | **7/7** security tests on session revocation, origin, actual bytes, expiry, configuration and DOCX; additional existing MCP stdio test passed with active-session reauthorization and logout denial. |
| Model fixture evaluation | **75/75** passed with 11/11 expected abstentions, scoped/no-mutation checks, recall@K=1.0, precision@K=0.25, MRR=1.0, citation fidelity=1.0. New report in datasets/evaluation/v1-fixture-report.json. This is not real LLM accuracy. |
| Web | Next.js production build and TypeScript passed. Browser approval workflow and evaluation workflow passed, including separate identities, pause/resume SSE, receipt, logout, mobile and dark mode. |
| Live HTTP proxy smoke | Passed health/login/analytics/order/ticket/audit, refresh and logout, LangGraph/MCP/SSE/replay, multipart ingestion and three retrieval modes, cited policy response, reviewer independence, one receipt on replay, notification, cross-tenant denial, origin refusal and revoked JWT rejection. Test uses local SQLite + embedded real Qdrant + model/cache fixture. |
| Bounded read-only load | **120 HTTP requests, 8 concurrent clients, zero errors**, 100.14 req/s, p50 67.91 ms, p95 145.89 ms, p99 159.71 ms. Five read endpoints, 24 requests each. See benchmarks/readonly-fixture.json. No inference, no login in measurement, no production capacity claim. |
| Release configuration | All three Compose and three CI/release/audit YAML files parsed locally; test-only Ollama HTTP fixture routes verified. PostgreSQL migration SQL generated offline. |
| Remaining | Actual Docker Compose distributed services, real Ollama/BGE inference, real-model accuracy, hosted CI, current advisory scan and restore drill were not executed in the authoring environment. |

No real user data or real monetary operation; no paid APIs or external runtime required. Local fixture timings depend on host and workload; do not extrapolate to production users.

# Phase 9 / v1.1 verification (2026-12-17)

| Check | Result |
|---|---|
| Full backend | **83 passed, 5 opt-in PostgreSQL skipped** in ordinary run; one upstream LangGraph pending deprecation warning. |
| Real PostgreSQL 16.2 | **5/5 passed** separately: four prior checks plus new concurrent historical import (four simultaneous submits, one batch and one order). Legacy 0007 -> 0009 checked with a legacy SQL fixture and Alembic drift check. |
| Phase 9 targeted | **6/6 passed**: preview no mutation; approved CSV import; dates/BRL totals/item/payment/shipment/provenance; real LangGraph/MCP with deterministic model fixture; replay and semantic dedup; invalid/mixed-currency batch rejection; role/tenant isolation; refund refusal for historical records; strict parser; Olist-format test conversion. |
| Frontend | TypeScript check and production Next build passed. Chromium production web proxy smoke passed: custom historical login, validation, explicit confirmation, import receipt, new BRL order, historical labeling, dark mode and 375px no document overflow. |
| Migration | SQLite head upgrade and Alembic check passed; PostgreSQL offline SQL regenerated. |

**Data and test scope:** Source-format fixture rows are constructed solely for tests; no actual Olist dataset bytes, real merchant API, real user records, full-dataset benchmark or live Ollama inference available here. Operator downloads the official dataset or supplies their authorized records. All imports use real SQL persistence, and historical queries use actual app graph and MCP tools. Actual Docker stack and hosted CI not run here. No paid services, real payments or production readiness claim.
