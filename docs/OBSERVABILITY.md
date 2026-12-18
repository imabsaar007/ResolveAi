# Phase 7 — Local observability

## Start the optional monitoring stack

Merge Phase 7 source and .env.example additions, keep existing volumes, migrate via normal API entrypoint. Base Compose keeps observability disabled unless explicitly enabled. To launch monitoring, set a unique local Grafana password in .env, then:

    docker compose -f docker-compose.yml -f docker-compose.observability.yml up -d --build
    docker compose -f docker-compose.yml -f docker-compose.observability.yml ps

Web: http://localhost:3000. Grafana: http://localhost:3001 (admin and your GRAFANA_ADMIN_PASSWORD). Prometheus: http://localhost:9090. Jaeger: http://localhost:16686.
All published ports bind 127.0.0.1. Jaeger's OTLP HTTP port is internal; worker's exporter port 9101 is internal. Prometheus scrapes API :8000/metrics and worker :9101/metrics. Grafana provisions its datasource and ResolveAI local telemetry dashboard automatically. The optional stack uses free open-source services; no hosted monitoring accounts. Prometheus retention 7 days or 1 GB; Jaeger in-memory traces capped at 10,000, lost on restart. Grafana state in its local volume. No external deployment.

For API-only native local metrics, set OBSERVABILITY_ENABLED=true and leave OTLP_TRACES_ENDPOINT empty before starting uvicorn. To export, configure a reachable local collector /v1/traces endpoint. Remote, authenticated or HTTPS endpoints are deliberately rejected. The app ignores external incoming traceparent; it makes a fresh trace on each API request. It explicitly sets the SDK sampler and endpoint rather than inheriting external exporter configuration. No auto-instrumentation of raw requests, database statements, model prompts or tool content.

## Trace flow

API middleware starts an OpenTelemetry root span and returns X-Trace-ID alongside the existing X-Request-ID. Submission persists internal W3C traceparent in agent_executions and background_tasks. ThreadPool execution propagates the context with copy_context. Celery claims restore trace context from the durable SQL outbox; retries use sibling worker spans with task attempt/outcome and the same originating trace ID. The broker still carries only an opaque task ID. Graph nodes, MCP calls, Ollama classify/embedding, ingestion, RAG retrieval/rerank and Qdrant operations produce bounded-name spans. The console inspector exposes an authorized run's trace ID; paste it into Jaeger. Approval decisions are separate HTTP traces linked to the earlier execution via existing SQL records; long human wait is never held as a live span.

Metrics are process-local cumulative counters and histograms; Prometheus scrapes API and worker separately. The supplied worker metrics listener assumes Compose's one prefork worker process (concurrency=1). Restart resets counters. Full SSE stream completion time isn't measured by HTTP middleware: the histogram stops at response headers. Agent/node durations and SQL execution timeline provide separate views. Successful parsed chat responses increment input/output token counters even when a later run fails or is retried; transport errors/unparseable responses cannot be metered, and embedding tokens aren't reported. No cost or production SLA claims.

## Verify

1. Open Prometheus Targets: API and worker should be UP. Query resolveai_http_requests_total and resolveai_stage_seconds_count after a few investigations.
2. Upload a policy, wait for indexing, then run an agent query. Check Metrics and Grafana; PromQL uses rate over a five-minute window, which requires multiple scrapes. No activity legitimately yields empty charts.
3. From AI Operations > Executions > Inspect, copy the trace ID into Jaeger. Find the original API span, worker attempt, graph, MCP and inference/retrieval spans.
4. Run an unavailable model test only on synthetic data. Watch retry outcomes in Reliability and the worker metrics; metrics count attempts, not exactly-once business state.

## Privacy and boundaries

Only fixed operation names, FastAPI route templates, HTTP response status, durations, attempt kind/outcome and aggregated token counts are exported. No tenant names/IDs, user IDs, request bodies, raw paths, prompts, answers, tools' inputs/outputs, raw exception messages, or secrets in telemetry. Trace IDs are random internal identifiers, not Prometheus labels. The local Grafana/Jaeger/Prometheus endpoints are **operator-level and not tenant-aware**; never expose them to internet or untrusted tenants. HTTP /metrics is unauthenticated only while opt-in observability is enabled; restrict at network boundary. Report API remains role- and tenant-protected. Observability is best effort, bounded batch queue, may drop spans when collector unavailable. Actual multi-process Docker service integration and load remain Phase 8 validations; tests exercise the SDK exporter against a real local HTTP receiver, SQL trace propagation and scrape format.
