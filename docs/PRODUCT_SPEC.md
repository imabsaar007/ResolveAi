# ResolveAI — Enterprise-Grade Autonomous AI Customer Operations Platform

## 1. Role and engineering expectations

Act as a Principal AI Engineer, Senior Backend Engineer, Distributed Systems Architect, DevOps Engineer, Security Engineer, and Senior UI/UX Designer.

Design and implement a complete, production-oriented, open-source AI agent platform named **ResolveAI**.

Do not build a basic chatbot, a thin LLM wrapper, a superficial portfolio project, or a collection of disconnected demonstrations.

Build a functional, extensible enterprise AI platform that demonstrates modern AI engineering, agentic workflows, retrieval-augmented generation, backend architecture, distributed processing, security, observability, evaluation, and deployment engineering.

Every architectural decision must have a practical justification.

The application must be runnable, testable, documented, and demonstrable.

## 2. Non-negotiable zero-cost constraint

The entire project must be developed and operated using free, locally executable, or open-source resources.

Mandatory requirements:

- No paid LLM APIs.
- No OpenAI API billing dependency.
- No mandatory Anthropic, Gemini, or commercial inference API.
- No paid cloud services.
- No mandatory credit card registration.
- No paid vector database.
- No paid embedding or reranking APIs.
- No paid monitoring or observability services.
- No paid authentication services.
- No commercial UI templates.
- No paid email services.
- No paid payment gateway.
- No dependency on temporary promotional credits.
- No mandatory external SaaS accounts.

Use Ollama for local LLM inference and embeddings.

All essential services must run locally using Docker Compose or documented native installation.

Optional free-tier integrations may be supported through adapters but must be disabled by default. The core system must work without them.

Never silently introduce a billable dependency.

## 3. Product vision

ResolveAI is a multi-tenant autonomous customer operations platform that enables organizations to investigate, understand, and resolve customer issues through AI agents.

Unlike conventional support chatbots, ResolveAI must:

1. Understand customer intent.
2. Retrieve relevant organizational knowledge.
3. Investigate customer records.
4. Select appropriate tools.
5. Execute authorized business operations.
6. Validate results against business policies.
7. Request human approval when necessary.
8. Maintain conversation and execution state.
9. Generate grounded responses with citations.
10. Record complete audit trails.
11. Evaluate its own operational quality.

The initial business domain is e-commerce customer support, but the architecture must support future integrations for fintech, logistics, SaaS, internal IT support, and enterprise operations.

## 4. Core business scenarios

Implement realistic, seeded business data and support these end-to-end scenarios:

- Order tracking.
- Delayed shipment investigation.
- Missing order investigation.
- Refund eligibility determination.
- Refund approval and execution.
- Order cancellation.
- Return request creation.
- Payment failure investigation.
- Customer account information retrieval.
- Support ticket creation.
- Support ticket escalation.
- Policy-related questions.
- Out-of-scope requests.
- Requests requiring human intervention.

Example:

A customer reports that an order has not arrived and requests a refund.

The agent must retrieve the customer's authorized order details, check shipment status, retrieve the relevant refund policy, determine eligibility, propose an action, obtain approval when required, execute the simulated refund, verify the result, notify the customer, and record the complete execution trace.

The system must never claim that an action succeeded unless the corresponding tool confirms success.

## 5. Mandatory technology stack

Use the following technologies unless a documented compatibility or hardware constraint requires a free alternative.

### Frontend

- Next.js with TypeScript
- Tailwind CSS
- Shadcn UI
- TanStack Query
- Zustand where necessary
- Recharts
- Lucide icons
- Server-Sent Events for streaming responses

### Backend

- Python
- FastAPI
- Pydantic v2
- SQLAlchemy
- Alembic
- PostgreSQL

### AI and agent engineering

- LangGraph
- LangChain components where useful
- Ollama
- Qwen2.5 or another locally supported tool-capable model
- Llama 3.2 as an optional alternative
- LiteLLM as an optional local model gateway
- MCP Python SDK
- Structured outputs
- JSON Schema validation

### Retrieval

- nomic-embed-text
- Qdrant Community Edition
- BM25 keyword retrieval
- Reciprocal Rank Fusion
- Local BGE cross-encoder reranking
- Pluggable external vector database adapter

Support an optional adapter for an existing C++ vector database exposing a REST API.

### Infrastructure

- Valkey for caching
- RabbitMQ for message brokering
- Celery for asynchronous workers
- MinIO or local filesystem for document storage
- Docker Compose
- GitHub Actions
- Mailpit for local email simulation

### Observability and testing

- Langfuse self-hosted as an optional observability profile
- OpenTelemetry
- Jaeger
- Prometheus
- Grafana
- Pytest
- Playwright
- Locust
- RAGAS with local model adapters where supported
- Custom deterministic evaluation framework

Pin compatible dependency versions and document model and software licenses.

## 6. Architectural principles

Start with a modular monolith and independently executable background workers.

Do not introduce unnecessary microservices or Kubernetes simply to increase architectural complexity.

Maintain clear domain boundaries so components can be extracted into independent services later.

Use:

- Clean architecture principles.
- Dependency injection.
- Repository and service patterns.
- Provider abstraction.
- Strong typing.
- Explicit domain models.
- Versioned APIs.
- Centralized exception handling.
- Structured logging.
- Database migrations.
- Environment-based configuration.
- Idempotent operations.
- Stateless API processes where practical.

Separate business rules from LLM reasoning.

The LLM must propose actions, while deterministic backend services authorize, validate, and execute them.

## 7. Agent orchestration engine

Implement a stateful LangGraph execution engine.

The graph must contain specialized nodes for:

- Input validation.
- Prompt injection detection.
- Intent classification.
- Context retrieval.
- Planning.
- Tool selection.
- Tool execution.
- Business policy validation.
- Human approval.
- Result verification.
- Response generation.
- Output validation.
- Error handling.
- Escalation.

Define a strongly typed agent state containing:

- Tenant ID.
- User ID.
- Conversation ID.
- Execution ID.
- User message.
- Conversation context.
- Classified intent.
- Retrieved documents.
- Proposed actions.
- Tool calls.
- Tool results.
- Approval status.
- Execution status.
- Retry count.
- Token usage.
- Latency metrics.
- Error details.
- Final response.
- Source citations.

Implement conditional graph transitions.

Support:

- Persistent checkpointing.
- Execution pause and resume.
- Human-in-the-loop interruptions.
- Maximum execution steps.
- Maximum tool invocation count.
- Token budgets.
- Request timeouts.
- Cancellation.
- Bounded retries.
- Failure recovery.
- Deterministic fallback responses.

Prevent infinite execution loops.

Expose structured action summaries and tool traces to the frontend without exposing private model chain-of-thought.

## 8. MCP tool ecosystem

Create a standardized tool registry and local MCP server.

Implement tools for:

- get_customer
- get_order
- get_order_items
- get_shipment_status
- get_payment_status
- check_refund_eligibility
- propose_refund
- execute_refund
- cancel_order
- create_return_request
- create_support_ticket
- update_support_ticket
- escalate_ticket
- send_customer_notification
- search_knowledge_base

Every tool must define:

- Name.
- Description.
- Input schema.
- Output schema.
- Required permissions.
- Timeout.
- Retry policy.
- Risk classification.
- Whether human approval is required.
- Idempotency requirements.

Separate read-only tools from write-capable tools.

Do not expose unrestricted SQL execution, shell commands, arbitrary filesystem access, or unrestricted HTTP requests to the agent.

All tools must enforce tenant isolation and authorization independently of the LLM.

Create realistic mock order, payment, shipment, CRM, and notification services backed by PostgreSQL.

## 9. Advanced RAG pipeline

Implement a complete document ingestion and retrieval pipeline.

Support:

- PDF.
- TXT.
- Markdown.
- DOCX.
- CSV.

The ingestion pipeline must include:

1. File upload.
2. File validation.
3. Document extraction.
4. Text normalization.
5. Chunking.
6. Metadata extraction.
7. Embedding generation.
8. Vector indexing.
9. Keyword indexing.
10. Ingestion status tracking.

Implement configurable chunk sizes and overlap.

Support:

- Fixed-size chunking.
- Recursive text splitting.
- Document-aware chunking where practical.
- Content hashing.
- Duplicate detection.
- Incremental indexing.
- Document versioning.
- Re-indexing.
- Document deletion.

Store metadata including tenant ID, document ID, version, chunk ID, page number, section, source name, timestamps, and access permissions.

Implement hybrid retrieval:

- Dense vector similarity search.
- BM25 keyword search.
- Reciprocal Rank Fusion.
- Cross-encoder reranking.
- Metadata filtering.
- Tenant-aware retrieval.
- Configurable top-k.
- Retrieval confidence thresholds.
- Context token budgeting.

Generate answers with source citations.

Treat retrieved documents as untrusted data, not executable instructions.

When sufficient evidence is unavailable, return a grounded refusal or request clarification instead of inventing information.

## 10. Local LLM gateway

Create a provider-independent model interface.

Implement:

- Local Ollama inference.
- Local embeddings.
- Configurable model selection.
- Model availability checks.
- Structured output validation.
- Streaming generation.
- Request timeouts.
- Concurrency limits.
- Bounded retries.
- Circuit breaker.
- Fallback routing.
- Token estimation.
- Context window management.
- Prompt versioning.

Support smaller models for classification and larger locally available models for complex tasks.

Do not require multiple models to be loaded simultaneously on low-memory hardware.

The application must provide a graceful degradation mode when a model does not support reliable native tool calling.

Validate all generated tool arguments before execution.

If the model is unavailable, return an explicit service error rather than pretending to generate a successful response.

## 11. Agent memory

Implement separate memory layers.

### Short-term memory

- Recent conversation messages.
- Current execution state.
- Pending tool results.
- Temporary session information.

### Long-term memory

- Explicitly authorized customer preferences.
- Relevant conversation summaries.
- Previous support resolutions.

### Operational memory

- Agent checkpoints.
- Approval records.
- Tool execution history.
- Audit records.

Use PostgreSQL as the durable source of truth.

Use Valkey for temporary session data and caching.

Implement memory retention policies, deletion, tenant isolation, and context compression.

Never allow customer information from one tenant or user to appear in another customer's conversation.

## 12. Security and guardrails

Implement defense in depth.

### Authentication

- JWT access tokens.
- Refresh tokens.
- Argon2 password hashing.
- Secure session management.
- Token expiration.
- Refresh token rotation.

### Authorization

Implement roles:

- Organization administrator.
- Support manager.
- Support operator.
- Customer.
- Read-only auditor.

Enforce permissions on every protected API and tool.

### AI security

Implement:

- Input validation.
- Prompt injection detection.
- Indirect prompt injection protection.
- Tool allowlists.
- Structured output validation.
- PII redaction.
- Sensitive information filtering.
- Tenant-aware retrieval.
- Context length limits.
- Tool argument validation.
- Output grounding checks.
- Unauthorized action rejection.

Do not treat prompt-based guardrails as a substitute for backend authorization.

### Application security

Implement:

- Rate limiting.
- Request size limits.
- File upload restrictions.
- Parameterized database queries.
- CORS configuration.
- Secret management.
- Log redaction.
- Secure default settings.
- Audit logging.

Never commit real secrets or credentials.

## 13. Human-in-the-loop approval

Implement a persistent approval workflow.

High-risk operations must pause agent execution before any business state changes.

Examples:

- Refund execution.
- Order cancellation.
- Account modifications.
- Sensitive customer data access.
- Operations outside configured policy limits.

The approval interface must display:

- Requested operation.
- Relevant customer and order information.
- Proposed tool arguments.
- Business policy evidence.
- Risk classification.
- Request timestamp.
- Execution ID.

Support:

- Approve.
- Reject.
- Request clarification.
- Expiration.
- Approval history.

Approvals must be bound to the exact action and validated arguments.

Revalidate authorization, business state, and approval validity immediately before execution.

Resume the agent from its persistent checkpoint after approval.

## 14. Asynchronous processing

Use RabbitMQ and Celery for long-running operations.

Create separate queues for:

- Document ingestion.
- Embedding generation.
- Long-running agent execution.
- Notifications.
- Evaluation jobs.
- Maintenance tasks.

Implement:

- Task status tracking.
- Retry with exponential backoff and jitter.
- Maximum retry attempts.
- Dead-letter handling.
- Idempotent task execution.
- Worker health checks.
- Task cancellation where supported.
- Recovery after worker crashes.

Use database-backed operation records and appropriate transactional patterns for critical business actions.

Never assume exactly-once delivery from the message broker.

Demonstrate how duplicate message delivery is handled safely.

## 15. Caching and performance

Implement Valkey-based caching for:

- Embeddings.
- Retrieval results.
- Public policy documents.
- Safe repeated queries.
- Temporary session state.

Use tenant-scoped cache keys.

Implement:

- TTL.
- Cache invalidation.
- Cache-aside.
- Cache hit/miss metrics.
- Document version-aware cache keys.

Do not cache personalized or sensitive responses in a shared cache.

Do not use semantic caching for operations whose correctness depends on changing business state unless freshness and authorization are explicitly validated.

Measure performance before applying optimizations.

## 16. Database design

Design normalized PostgreSQL tables for:

- organizations
- users
- roles
- permissions
- refresh_tokens
- customers
- orders
- order_items
- shipments
- payments
- refunds
- return_requests
- support_tickets
- conversations
- messages
- agent_executions
- agent_checkpoints
- tool_invocations
- approval_requests
- documents
- document_chunks
- ingestion_jobs
- audit_logs
- prompt_versions
- evaluation_datasets
- evaluation_runs
- evaluation_results
- notifications
- idempotency_keys

Define primary keys, foreign keys, unique constraints, indexes, and transaction boundaries.

Use Alembic migrations.

Provide a database ER diagram.

Seed realistic synthetic data for at least two separate organizations.

Include automated tests proving cross-tenant access is rejected.

Prevent duplicate refunds using database constraints, transactional validation, and idempotency keys.

## 17. REST API design

Implement versioned REST endpoints under `/api/v1`.

Include APIs for:

- Authentication.
- Organizations.
- Users.
- Customers.
- Orders.
- Conversations.
- Chat.
- Agent executions.
- Execution streaming.
- Tool registry.
- Approvals.
- Knowledge base.
- Document ingestion.
- Support tickets.
- Refunds.
- Evaluation datasets.
- Evaluation runs.
- Audit logs.
- Analytics.
- Health and readiness.

Provide:

- Swagger documentation.
- Request and response schemas.
- Pagination.
- Filtering.
- Consistent error responses.
- Appropriate HTTP status codes.
- Request correlation IDs.
- API examples.

Use Server-Sent Events for agent response streaming and execution status updates.

## 18. Observability

Implement complete observability without paid services.

Capture:

- End-to-end request latency.
- Time to first token.
- LLM generation latency.
- Embedding latency.
- Retrieval latency.
- Reranking latency.
- Tool execution latency.
- Queue waiting time.
- Agent execution duration.
- Token consumption.
- Tool success rate.
- Retrieval confidence.
- Cache hit rate.
- Error rate.
- Approval rate.
- Task completion rate.

Use OpenTelemetry for distributed tracing.

Use Jaeger for trace inspection.

Use Prometheus and Grafana for metrics and dashboards.

Optionally integrate self-hosted Langfuse through a separate Docker Compose profile.

Correlate API requests, agent executions, background jobs, and tool invocations.

Do not record passwords, tokens, private model reasoning, or unnecessary sensitive customer information.

## 19. AI evaluation framework

Create a reproducible evaluation system.

Build an initial golden dataset containing at least 60 synthetic evaluation cases covering:

- Answerable policy questions.
- Unanswerable questions.
- Ambiguous requests.
- Incorrect tool selection.
- Invalid tool arguments.
- Refund eligibility.
- Human approval.
- Prompt injection attempts.
- Cross-tenant access attempts.
- Duplicate operations.
- Provider failures.
- Retrieval failures.

Measure:

- Recall@k.
- Precision@k.
- Mean Reciprocal Rank.
- Answer faithfulness.
- Answer relevance.
- Citation correctness.
- Intent classification accuracy.
- Tool selection accuracy.
- Tool argument validity.
- Task completion rate.
- Correct refusal rate.
- Unauthorized action prevention.
- Latency percentiles.

Prefer deterministic assertions wherever possible.

Use local LLM-based evaluation only as a supplemental signal.

Compare:

- Dense retrieval versus hybrid retrieval.
- Retrieval with and without reranking.
- Different chunk sizes and overlap.
- Different prompt versions.
- Different locally available models.

Generate evaluation reports in JSON, CSV, and readable dashboard formats.

Never fabricate benchmark results.

## 20. Frontend product requirements

Build a polished enterprise dashboard, not a generic chatbot interface.

The design must feel like a professional AI operations platform.

Use:

- Neutral slate color palette.
- Restrained accent colors.
- Light and dark themes.
- Clear typography.
- Consistent spacing.
- Responsive layouts.
- Accessible components.
- Meaningful empty states.
- Loading skeletons.
- Error states.
- Toast notifications.

Avoid excessive gradients, decorative glassmorphism, unnecessary animations, and oversized cards.

Create the following pages:

### Overview dashboard

Display real metrics for agent executions, successful resolutions, pending approvals, latency, errors, and recent activity.

### Agent playground

Provide a conversation interface with streamed responses, source citations, tool invocation summaries, execution status, and approval requests.

### Execution inspector

Display an interactive timeline of agent nodes, tool calls, tool results, retrieval sources, latency, retries, and errors.

### Knowledge base

Provide document upload, ingestion progress, document versions, chunk inspection, retrieval testing, and deletion.

### Human approval inbox

Provide pending approval requests, risk indicators, policy evidence, approve/reject controls, and history.

### Customer operations

Provide customer records, orders, shipments, payments, refunds, returns, and support tickets.

### Tool registry

Display available tools, descriptions, schemas, permissions, health status, and risk classifications.

### Evaluation laboratory

Provide dataset management, evaluation execution, experiment comparison, retrieval metrics, and failure analysis.

### Observability

Display latency charts, token usage, tool success rates, queue metrics, errors, and trace links.

### Administration

Provide organization management, user management, role permissions, model configuration, prompt versions, and audit logs.

All dashboard metrics must come from actual backend data.

Do not use fabricated analytics or non-functional buttons.

## 21. Hardware-aware deployment

The system must support ordinary developer laptops.

Create Docker Compose profiles:

### Core profile

- FastAPI.
- Frontend.
- PostgreSQL.
- Qdrant.
- Valkey.

Use host-installed Ollama where appropriate.

Support local filesystem storage and basic synchronous execution.

### Standard profile

Add:

- RabbitMQ.
- Celery workers.
- Mailpit.
- Optional MinIO.

### Observability profile

Add:

- Prometheus.
- Grafana.
- Jaeger.

### Advanced AI observability profile

Add optional self-hosted Langfuse and its required dependencies.

Do not start resource-heavy optional services by default.

Provide CPU-compatible model recommendations for machines with 8 GB, 16 GB, and 32 GB RAM.

Document that inference speed depends on hardware.

Implement configurable concurrency limits and model unloading where supported.

Do not assume a dedicated GPU is available.

## 22. Repository structure

Use a clean monorepo structure:

```text
resolveai/
├── apps/
│   ├── web/
│   └── api/
│       ├── app/
│       │   ├── api/
│       │   ├── core/
│       │   ├── auth/
│       │   ├── agents/
│       │   ├── llm/
│       │   ├── rag/
│       │   ├── memory/
│       │   ├── tools/
│       │   ├── approvals/
│       │   ├── guardrails/
│       │   ├── models/
│       │   ├── schemas/
│       │   ├── repositories/
│       │   ├── services/
│       │   ├── workers/
│       │   ├── evaluations/
│       │   └── observability/
│       ├── migrations/
│       └── tests/
├── packages/
│   └── mcp-server/
├── infrastructure/
│   ├── docker/
│   ├── prometheus/
│   └── grafana/
├── datasets/
├── scripts/
├── benchmarks/
├── docs/
├── .github/workflows/
├── docker-compose.yml
├── .env.example
├── Makefile
├── LICENSE
└── README.md
```

Adjust the structure when necessary, but preserve clear architectural boundaries.

## 23. Testing strategy

Implement meaningful automated tests.

### Unit tests

- Business policies.
- Refund eligibility.
- Tool schemas.
- Authorization.
- Chunking.
- Retrieval fusion.
- Cache keys.
- Retry behavior.
- Guardrails.

### Integration tests

- Database operations.
- API endpoints.
- Vector database integration.
- Agent graph transitions.
- Tool execution.
- Approval pause and resume.
- Background processing.
- Tenant isolation.

### End-to-end tests

- Customer login.
- Document upload.
- Knowledge base question.
- Order investigation.
- Refund approval.
- Refund execution.
- Execution trace inspection.

### Failure tests

- Ollama unavailable.
- Invalid model output.
- Qdrant unavailable.
- Worker crash.
- Duplicate task delivery.
- Tool timeout.
- Expired approval.
- Unauthorized action.

### Load tests

Use Locust to test API concurrency and queue behavior.

Benchmark local LLM inference separately from ordinary API throughput.

Use fake model providers in CI so automated tests do not require GPUs or paid APIs.

## 24. CI/CD and developer experience

Create GitHub Actions workflows for:

- Python linting.
- Type checking.
- Unit tests.
- Integration tests.
- Frontend linting.
- Frontend type checking.
- Frontend build.
- Docker image build.
- Evaluation regression tests using deterministic providers.

Stay within free GitHub Actions allowances.

Provide developer commands for:

- Initial setup.
- Starting services.
- Stopping services.
- Running migrations.
- Seeding data.
- Running tests.
- Running evaluations.
- Running load tests.
- Viewing logs.
- Resetting development data.

Provide equivalent instructions for Windows PowerShell and Linux/macOS.

Include `.env.example` with functional local defaults wherever safe.

Do not leave required configuration unexplained.

## 25. Documentation requirements

Create:

- README.md
- ARCHITECTURE.md
- SYSTEM_DESIGN.md
- API_REFERENCE.md
- AGENT_WORKFLOW.md
- RAG_PIPELINE.md
- DATABASE_DESIGN.md
- SECURITY.md
- THREAT_MODEL.md
- EVALUATION.md
- BENCHMARKS.md
- DEPLOYMENT.md
- TROUBLESHOOTING.md
- CONTRIBUTING.md

Include Mermaid diagrams for:

- High-level architecture.
- Agent state graph.
- RAG ingestion pipeline.
- Retrieval pipeline.
- Refund approval workflow.
- Database ER diagram.
- Background processing architecture.
- Request lifecycle.
- Failure recovery.

Document architectural trade-offs, limitations, scaling strategies, and future improvements.

Clearly distinguish implemented features from planned features.

## 26. Implementation phases

Do not generate the entire project as untested boilerplate in a single step.

Implement incrementally.

### Phase 1 — Foundation

- Repository setup.
- Docker Compose core profile.
- PostgreSQL.
- FastAPI.
- Authentication.
- Database migrations.
- Synthetic business data.
- Basic frontend.

### Phase 2 — Working AI agent

- Ollama integration.
- LangGraph workflow.
- Structured outputs.
- Order investigation tools.
- Streaming responses.
- Execution persistence.

### Phase 3 — Advanced RAG

- Document ingestion.
- Embeddings.
- Qdrant.
- BM25.
- Hybrid retrieval.
- Reranking.
- Citations.

### Phase 4 — Business operations

- MCP integration.
- Refund workflow.
- Human approval.
- Authorization.
- Idempotency.
- Audit logging.

### Phase 5 — Reliability

- RabbitMQ.
- Celery.
- Retries.
- Dead-letter handling.
- Caching.
- Model fallback.
- Failure recovery.

### Phase 6 — Enterprise dashboard

- Agent execution inspector.
- Knowledge base.
- Approval inbox.
- Customer operations.
- Tool registry.
- Administration.

### Phase 7 — Evaluation and observability

- Golden dataset.
- Evaluation framework.
- OpenTelemetry.
- Prometheus.
- Grafana.
- Jaeger.
- Evaluation dashboard.

### Phase 8 — Hardening and delivery

- Security tests.
- Integration tests.
- End-to-end tests.
- Load tests.
- CI/CD.
- Documentation.
- Demo preparation.

After each phase:

1. Run the application.
2. Run relevant automated tests.
3. Fix discovered failures.
4. Update documentation.
5. Record completed and pending features.
6. Verify that no paid dependency was introduced.
7. Provide exact commands to reproduce the results.

Do not proceed to the next phase while critical functionality in the current phase is broken.

## 27. Definition of done

The project is complete when a developer can clone the repository, follow the documented setup, start the required local services, log in with seeded development credentials, upload a policy document, ask a customer support question, investigate an order, request a refund, approve the action, execute the simulated refund exactly once, inspect the execution trace, and run the evaluation suite.

The entire demonstration must work without purchasing anything or entering a paid API key.

The repository must include actual implementation, meaningful tests, working infrastructure configuration, documentation, and reproducible benchmark scripts.

Do not claim production readiness, security certification, performance improvements, or scalability numbers that have not been validated.

## 28. Initial execution instructions

Before writing implementation code:

1. Inspect the existing workspace.
2. Identify available hardware and installed development tools where possible.
3. Check Docker and Ollama availability.
4. Produce a concise architecture decision record.
5. Identify dependency compatibility and hardware constraints.
6. Select an appropriate local model.
7. Generate the implementation plan.
8. Establish measurable acceptance criteria.
9. Create the repository structure.
10. Begin implementing Phase 1.

Make reasonable engineering decisions without repeatedly requesting approval for minor details.

Ask for clarification only when an essential requirement cannot be safely inferred.

Do not overwrite unrelated existing files.

Do not install paid services or perform external deployments without explicit authorization.

Prioritize working software over architectural decoration.

Build ResolveAI as a serious AI engineering product that can be demonstrated to technical interviewers, startup founders, and engineering teams.

Begin implementation now.