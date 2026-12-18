# ResolveAI v1.0 threat model

Scope: local, synthetic multi-tenant customer support, no real payments, no public traffic. Assets: credentials, session tokens, tenant data, source documents, vector/keyword index, audit/receipt ledger, durable tasks and model prompts. Actors: customers, operator, manager, admin, auditor, trusted local operator, untrusted documents/prompts and potentially unauthorized browser origin.

| Risk | Control | Residual risk / validation |
|---|---|---|
| Cross-tenant ID guessing | Scoped server-side SQL, composite FKs, reauthorization on tool calls, retrieval and event stream | No database RLS; review each new endpoint. Regression and HTTP test verified. |
| Stolen access/refresh token | Argon2id, short JWT, SQL sid, absolute refresh lifetime, family replay revocation, same-origin HttpOnly cookie | Stolen currently valid token works until revoked/expired; local operator and host are trusted. PostgreSQL race tested. |
| CSRF, embedding, XSS | Exact origin check, Fetch Metadata, strict cookies, CSP, frame denial, React text rendering | Inline script/style CSP exception; independent penetration test not performed, host/browser trust remains. |
| Prompt injection and tool misuse | Fixed intent/tool allowlist, no shell/SQL/external network tools, trusted actor/context, structured input validation, evidence not instructions, independent reviewer | Model can still misclassify; prompt defense is not absolute. Never grant tools direct real payment access. |
| Duplicate refund or stale approval | Exact digest, expiry, eligibility check and single SQL ledger commit; receipt replay, reviewer independence | Only simulated refund; real provider would need idempotency/transaction reconciliation. PostgreSQL concurrency tested. |
| Queue duplicates/restart | Durable SQL outbox, claim leases and fencing, bounded retry/DLQ | Not exactly-once delivery. Full independent RabbitMQ/Valkey stack awaits CI/laptop. |
| Resource exhaustion/file parser | Bounded actual incoming bytes, DOCX checks, chunk/token/time limits, local ingress cap and login throttling | No full malware scanner/parser sandbox, distributed DDoS or slowloris defense. Upload trusted local files only. |
| Secrets/data leakage | Local models/services, no raw refresh token persistence, opt-in local telemetry with bounded labels, sanitized app logs | DB/volumes/derived vectors still sensitive; disk encryption, lifecycle/retention and backup policy needed. |
| Supply-chain vulnerabilities | Version constraints, lockfile, dependency consistency, manual advisory scan workflow | No comprehensive current CVE scan performed here. Run advisory scan and review updates before exposure. |

No real business data, payments, customer communications, public deployment or compliance certification. Operator-managed TLS ingress, RLS defense-in-depth, monitoring access control, provisioning, privacy lifecycle, dedicated resource quotas, malware scanning, security review and restore drills are required before handling real personal data.
