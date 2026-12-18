# Phase 3: local retrieval architecture

```mermaid
flowchart TD
  U[Admin or manager uploads file] --> A[Validate extension, signature, size, hash]
  A --> J[SQL immutable version and job]
  J --> P[Bounded worker: extract, normalize, chunk]
  P --> E[Ollama nomic embeddings in batches]
  E --> Q[(Qdrant cosine index)]
  P --> S[(SQL chunks and metadata)]
  Q --> ACT[Transactional SQL activation]
  S --> ACT
  X[Authorized query] --> F[Resolve tenant, role, active version and document filter]
  F --> B[BM25Plus]
  F --> D[Qdrant dense search]
  B --> R[Reciprocal rank fusion]
  D --> R
  R --> C[Confidence filters]
  C --> G[Optional BGE cross-encoder]
  G --> K[Reauthorize, top-K, context budget]
  K --> H[Citations or insufficient evidence]
```

## Ingestion
- Supported formats: text PDFs (page-aware), UTF-8 TXT, Markdown headings, DOCX headings/table rows, header-based CSV rows. No OCR or macro execution. Source file retained in SQL as a bounded binary; no filesystem path supplied by the client.
- Raw file SHA-256 duplicate check within a tenant; duplicate active or pending versions rejected (409), explicit reindex permitted. Separate chunk hashes for diagnostics. Version numbers are immutable, active/pending uniqueness enforced in SQL.
- Chunks respect document parts (pages, headings, rows). Fixed length, recursive boundary-aware or document-aware mode (prefers earlier paragraph boundaries), character size 200–1800, overlap 0–400 and less than half length. Stored offsets are normalized part-relative, not byte offsets.
- Limits: 5 MiB per file, 600,000 extracted characters, 150 PDF pages, 3,000 CSV rows, 100 columns, 1,600 chunks per version, 100 documents and 10,000 active chunks per tenant, 20 versions per document. DOCX archive budget. No streaming parser sandbox.
- Job stages: queued, extracting, chunking, embedding, activating, complete or failed. One bounded worker; concurrent upload returns 429. Upsert vectors before activating SQL. Failed new version does not supersede the prior active one. Restart marks interrupted jobs failed; reindex to recover. Physical cleanup best effort, SQL authorization authoritative. Delete removes all retained versions, chunks/jobs, and tries to remove vectors, reporting a cleanup flag.

## Retrieval
1. Resolve current user from SQL; filter tenant, role, active versions and optional document. Customers can only read tenant-visible active versions; staff can inspect history; admin/manager alone can mutate.
2. Query embeddings use Nomic task prefix search_query; document embeddings use search_document. Validate count, dimensions and finite nonzero vectors. Qdrant collection name is hashed from model and dimension; changing model requires reindex for dense search.
3. BM25Plus token matching over authorized active chunks, with stopword filtering. Qdrant cosine search uses tenant and authorized version IDs. Candidates must map to SQL-authorized chunks.
4. Merge ranked lists using RRF = sum(1/(60 + rank)); only candidates with keyword coverage >= configured threshold or cosine >= configured threshold survive. Top 12 candidates may be scored by explicitly configured local BGE. Disabled by default; missing configured weights reports an error.
5. Reauthorize candidates after external retrieval. Select top 1–8 within a four-characters-per-token approximation of context budget. Excerpts may be truncated and marked. Citations include filename/version, page or section, chunk ID and retrieval scores. No accepted candidates means explicit abstention. Thresholds are heuristic, not calibrated probabilities.

## Agent integration
The existing LangGraph classifier routes policy questions to search_knowledge_base, which uses the same role-scoped retriever. It emits deterministic cited excerpts rather than trusting an LLM to invent a policy or treating uploaded content as executable instructions. Business write requests remain unsupported. Tool evidence is persisted in SQL and replayed via SSE. Existing historical conversation traces can retain previously authorized evidence; document deletion is not a data-erasure guarantee for historical traces or backups.

## Local deployment / trade-offs
PostgreSQL + Qdrant server is the Compose target; SQLite + persistent embedded Qdrant is the single-process development alternative. BM25 is rebuilt on each query and the authorized corpus is loaded into RAM, acceptable for the bounded local corpus but not large-scale production. API restart recovery is explicit, not durable distributed queue/retry (Phase 5). No full malware analysis, OCR, model quality evaluation, multi-replica ingestion, or protection against all parser resource-exhaustion attacks. Do not expose this development app publicly.
