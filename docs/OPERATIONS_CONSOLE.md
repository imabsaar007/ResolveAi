# AI Operations console (Phase 6)

## What to explore

1. Overview: fixed UTC windows (today through 90 days), state counts, daily stacked activity, completion rate, recorded tokens, terminal run latency, retrieval outcomes, current approvals/docs/backlog/dead-letter counts.
2. Executions: date, model, status and ID/correlation prefix filters; pagination; event metadata, tool invocations, approval and job state. Owned executions can open their original agent trace.
3. Retrieval history: recorded agent knowledge-tool calls, including unsuccessful calls; inspect currently authorized citations, source version and chunk, excerpt and scores. Standalone knowledge search is not included.
4. Models & services: recorded tokens grouped by run's model label, counts of runs with nonzero counters, local Ollama primary/fallback reachability and process-local breaker, Qdrant, embedding/reranker configuration and cache status.

## Metrics and their limits

- Submission cohorts use execution created_at UTC, today and the preceding selected number of calendar days minus one, through the current instant. Chart displays current status for each submitted run, not the number of events occurring that day. Pending approvals are shown distinctly from running.
- Completion rate = completed / (completed + failed + cancelled). It is not answer accuracy or task success. No terminal runs means null, rendered as unavailable.
- Nearest-rank p50/p95 over nonnegative recorded terminal durations. Runs with approval records are excluded because their durations include human waiting. Empty sample means null. Includes failures/cancellations in terminal sample if they have duration.
- Token counts are persisted input/output counters on execution rows, not billing or full metering. Retries and fallback may overwrite summary counters; grouping uses the recorded model label. At most 25 model groups, ordered by run count.
- Retrieval totals are actual agent knowledge tool invocations within their own tool-created UTC window; ok/not_found/error are tool outcomes, not precision/recall. Scores from distinct retrieval/ranking stages have different scales.
- Current approvals (unexpired pending), scoped background job counts, accessible active documents/chunks are independent of the date selector. Service checks are configuration/reachability, not distributed worker health.

## Authorization boundary

Admin, manager and auditor can inspect workspace metadata inside their own tenant. Other roles see only own executions and jobs. No prompt, answer, tool arguments/result payload, order reference, user/customer identity or cross-user conversation ID in the console APIs. Opening original trace is available only to the original owner. The evidence endpoint rechecks current document/chunk/version authorization, including active version and current audience, before returning owner's citations; it returns no evidence or evidence counts for another user's retrieval. Deleted/superseded/restricted excerpts are withheld. The inspector refreshes periodically and on focus; data already received by a user cannot be retroactively erased. Historical source excerpts may remain in earlier owner-only agent trace snapshots, which follow the earlier trace retention policy. API responses use no-store. Existing approval, knowledge and admin APIs retain their own permissions; navigation does not grant new permissions.

## Local smoke workflow

Use a fresh synthetic database, working local model/embedding service, and seeded credentials. Upload a tenant-visible policy, wait for indexing, ask a grounded policy question, request a delayed-order refund and leave it pending. Try date/status filters; open your trace and verify citation/chunk metadata. Log in as a different workspace admin and verify foreign runs expose metadata but no content. Repeat in a different tenant. Check dark and mobile views. Automated browser smoke: see scripts/smoke_console_ui.py and TEST_RESULTS.md. A fixture launcher is provided for deterministic UI regression without downloading model weights; its results are not inference benchmarks.

## Operational notes

The new APIs are read-only and backed by existing SQL tables; 0006 adds tenant/created-at and tenant/tool-name/created-at indexes. The API performs exact bounded-window aggregate queries and paginated details, with no new external dependencies. Metrics are read-time snapshots, not a transactional time-series store. Concurrent writes can cause small differences between counts and list pages. The console refreshes data periodically; production-scale query performance has not been measured. Phase 7 will add evaluations, explicit inference metering and distributed observability.
