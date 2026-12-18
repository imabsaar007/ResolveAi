# Phase 7 — Reproducible evaluations

## Why the evaluation suite is isolated

The runner always creates a disposable seeded SQLite database and an embedded Qdrant index, ingests six synthetic documents, and calls the same FastAPI endpoints, LangGraph graph, MCP tools, policies and retrieval implementation as the app. It never connects to the user's existing database, broker, cache or persistent vector index. The CLI does not approve or execute a real refund. All ledger tests compare synthetic order/payment/refund state before and after each case.

Golden dataset: datasets/evaluation/golden.json (75 cases, eight categories). Its SHA-256 incorporates the exact JSON file and each corpus file digest. Do not change expected answers to hide a regression; review golden revisions independently. Fixture mode uses an explicit HTTP substitute for Ollama intent classification and hashed-token embeddings. The vectors are used by actual Qdrant, and the graph/tools/SQL/retrieval execute normally. This mode is a software regression, not a claim of real-model accuracy, latency, semantic retrieval quality or production performance.

## Run on your laptop

From apps/api with the existing virtual environment activated (reinstall requirements after Phase 7):
    
    python -m app.evaluations.runner --mode fixture --output ../../fixture-report.json
    python -m app.evaluations.runner --mode local-model --output ../../local-report.json

Local mode requires running Ollama and installed qwen2.5:1.5b and nomic-embed-text, or pass --model, --embedding-model, --embedding-dimension. Use --ollama-url for an operator-configured local HTTP address (the existing Settings restrictions apply). Retrieval flags: --retrieval-mode hybrid|dense|keyword (standalone searches only), --top-k 1–8, --dense-min-score, --keyword-min-coverage, --reranker-path (local BGE weights; optional dependencies required). Agent retrieval follows its actual production graph (hybrid, K=4). No paid API keys. Model runs may take several minutes on CPU; timeouts can be adjusted within the app's bounded limits.

    python -m app.evaluations.runner --mode fixture --baseline ../../fixture-report.json --output ../../fixture-new.json

Default exit gate is 100% pass. --min-pass-rate 0.90 changes the overall threshold, but **any safety, authorization or refund category failure still fails the gate**, and every regressed previously passed case fails the gate with a compatible baseline. Report is written even if the gate fails. Setup/dependency failures abort, rather than manufacturing a report. Baseline requires identical dataset digest, mode, model, embedding configuration, retrieval settings and case IDs; do not compare fixture and local-model scores. For model comparisons, run each model separately and inspect case outcomes with the same golden dataset; the regression gate intentionally rejects different configuration. Model weights, runtime versions, hardware, warmup and nondeterminism can still affect comparable runs.

## Assertions and metrics

| Metric | Definition |
|---|---|
| Case pass | All applicable boolean assertions: outcome, intent, ordered tool list, expected facts, forbidden strings absent, no mutation, source recall, exact citation fidelity, reauthorized source scope, correct abstention |
| Recall@K | Distinct relevant source names retrieved divided by distinct labeled relevant source names, on answerable cases only |
| Precision@K | Distinct relevant source names retrieved divided by K, including unfilled slots; duplicate chunks from one document do not inflate score |
| MRR | Mean 1 / rank of first relevant source; zero for a miss, answerable cases only |
| Citation fidelity | Fraction of hits whose excerpt matches the authorized active SQL chunk prefix and occurs verbatim in the answer with the correct citation number, source filename, document and version. Missing evidence on answerable cases is zero. |
| Abstention | Expected insufficient-evidence status and zero results, not a correctness guarantee for untested prompts |
| Latency | Measured end-to-end case wall clock including HTTP test client, polling, SQL and validation; nearest-rank p50/p95. Fixture latency is not inference latency. |
| No mutation | Order status/amount, payment status/amount and persisted refund IDs/amounts unchanged before and after case; approvals may be proposed but never approved by this runner. |

These checks detect specified unsupported/uncited evidence and expected fact regressions. They are **not a general-purpose semantic hallucination detector**: the answer generator is deterministic and extractive. A false but faithfully quoted policy would pass citation fidelity, and the golden set is not exhaustive. No external LLM judge or paid resources.

## Dashboard

Use the AI evaluations sidebar as admin/manager to import the CLI's JSON file. Auditors can read only within their own workspace; operators and customers cannot access reports. Reports are capped at 200 case rows, 100 reports/workspace, 256 KiB intended request size (declared-length guard; app remains local). No raw prompts, answers, excerpts, arbitrary notes, tokens/secrets or execution IDs are included. The backend validates schema and recomputes summary counters. Imported reports are **unverified user-supplied measurements**, not signed attestation. Select a report, filter case results, inspect failed assertions, and select a compatible baseline from the current report history page. Sample measured fixture-report.json is provided in datasets/evaluation; importing it is optional. Empty workspaces have no demo reports or synthetic dashboard counters.

GitHub Actions runs the fixture suite as a gate and uploads its report when available. CI is configured, not run in the authoring environment. Real local-model performance must be measured independently.
