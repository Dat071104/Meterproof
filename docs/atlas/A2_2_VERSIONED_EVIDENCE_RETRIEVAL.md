# A2.2 — Versioned Evidence Retrieval: SQLite FTS5 vs pgvector

**Milestone:** A2 · **Subphase:** A2.2 · **Gate:** AG2 · **Status:** `IN_PROGRESS` (A2 evidence complete; AG2 unsigned `PENDING_OWNER_SIGNOFF`)

## Scope

`products/atlas/retrieval.py` implements `VersionedEvidenceIndex`, a deterministic, offline, tenant-isolated lexical evidence index over sanitized chunks:

- `RUNBOOK` (static runbook docs)
- `APPROVED_INCIDENT` (operator-approved non-billing incidents)
- `KPI_DOC` (KPI catalogue documentation)
- `EVIDENCE_CAPSULE` (`atlas_evidence_capsule.v1` slices)

Every chunk requires all of `(tenant_id, source_type, version_id, source_manifest_sha256, chunk_id, stable_source_ref, content_sha256, origin, text)`. Ingest computes/validates the SHA-256 content digest, rejects control characters, unknown source types/origins, conflicting duplicate chunk IDs, and secret-like patterns (`sk-or-v1-*`, `Bearer ...`, SQL/DSN URIs, private key headers, `OPENROUTER_API_KEY=...`). It never imports Core, services, or database drivers; it uses only stdlib `sqlite3` with the built-in FTS5 extension.

## Decision assessment: SQLite FTS5 vs PostgreSQL pgvector

| Criterion | SQLite FTS5 (chosen for A2) | pgvector (rejected for A2) | Evidence / reasoning |
|---|---|---|---|
| Offline USD 0 operation | Built into Python stdlib SQLite 3.51.0 (`fts5` verified available); zero external services or model calls | Requires PostgreSQL + pgvector extension + embedding model/API and network/GPU cost; breaks offline USD 0 posture | Local synthetic tests run with `:memory:` without Docker or network |
| Core DB non-coupling | Independent Atlas-local connection (`:memory:` or local path); **no Core DSN** and no shared pool with `verification_api` | Tempting to reuse Core `meterproof` PostgreSQL, violating the Atlas no-DSN trust boundary and coupling Atlas availability to Core | `products/atlas/**` import boundary forbids `psycopg`, `sqlalchemy`, `core`, `services`, `infra` |
| Determinism | Deterministic tokenizer (`unicode61`), bound query parameters, stable ordering `(bm25, version_id, chunk_id)`, exact byte budget; repeat search returns identical bytes | Approximate nearest-neighbor indexes (HNSW/IVF) and embedding providers are non-deterministic across versions/hardware; ties and updates change result order | Tests assert repeated search equality and tenant isolation under hostile SQL metacharacters |
| Provenance binding | Rows carry `tenant_id`, `source_type`, `version_id`, `source_manifest_sha256`, `stable_source_ref`, `content_sha256`; results attach `trust_level: "UNTRUSTED_DATA"` and live `pointer_status` (`CURRENT` / `NOT_CURRENT_VERSION` / `STATIC_DOC`) | Vectors need separate metadata/RLS projection and embedding-version lineage; stale/changed embeddings can silently drift from immutable report versions | SQL `WHERE` clauses bind server-side `tenant_id` (and `SYNTHETIC` for anonymous demo) with `?` parameters only |
| Security / least privilege | No network, no extensions, no external model; tenant isolation enforced in SQL; secret pattern rejection at ingest; framing neutralizes injection and bidi/control chars | Adds network egress and provider data exposure risk; vectors are opaque and require separate secret/sanitization pipeline | A2.3 tests framing, redaction, citation verification |
| Semantic vs lexical recall limitation | **Lexical only**: synonym/paraphrase queries miss; ranking is BM25 lexical relevance; no embeddings or multilingual semantic matching; query length bounded to 1,000 chars, `top_k` bounded 1..10, total context bounded to 16 KiB configurable (default) | Better semantic recall for paraphrases, at cost of paid/external embedding infrastructure, non-determinism, and sensitive-data egress | Explicit known limitation; no semantic/accuracy claim is made; A4 evaluation can revisit with governed, offline embeddings only under a new decision |

**Decision:** Keep SQLite FTS5 for A2.2/A2 retrieval because it satisfies determinism, offline USD 0, Core non-coupling, strict provenance binding, and bounded fail-closed isolation. Document lexical recall as a limitation rather than claiming semantic search. Any future pgvector/semantic path requires a separate architecture decision, explicit budget, governed embeddings, and full A4 non-interference/security evidence.

## API behavior and bounds

- `VersionedEvidenceIndex(database_path=":memory:", *, max_context_bytes=16384, max_query_chars=1000, max_top_k=10)`.
- `search(query, *, auth_scope, version_id=None, source_types=None, top_k=5, current_pointer_resolver=None)`:
  - Bounds query length (<= 1,000), `top_k` (1..10), source-type enum, version-id syntax, and byte budget (default <= 16 KiB, configurable).
  - Enforces server-side `tenant_id` in SQL `WHERE` with bound parameters; anonymous/public-demo scope additionally forces `origin = 'SYNTHETIC'`.
  - Returns `status: "OK"` only with authorized chunks; zero matches, unknown/foreign `version_id`, empty/only-punctuation query, or no tokens return explicit `status: "NO_EVIDENCE"`, `chunks: []` (never falls back to another tenant).
  - Every chunk carries `trust_level: "UNTRUSTED_DATA"`, `stable_source_ref`, `content_sha256`, and live `pointer_status` from `current_pointer_resolver(tenant_id, version_id)` when supplied (`CURRENT`, `NOT_CURRENT_VERSION`, `UNKNOWN_POINTER_STATUS`), or `STATIC_DOC` for runbooks/KPI docs.
- Output ordering is deterministic; returned bytes are bounded; query extraction quotes sanitized ASCII tokens and never interpolates raw query syntax into SQL or FTS expressions.

## Known limitations

- Lexical retrieval only; no synonym, paraphrase, or cross-lingual semantic retrieval is claimed.
- SQLite FTS5 operates on Atlas-local sanitized chunks; it is not a replacement for Core evidence storage or `verification_api` authorization.
- Live pointer checks depend on the supplied resolver; without a resolver, version-bound chunks are labeled `UNKNOWN_POINTER_STATUS` rather than assumed current.
- A2 evidence is local in-process SYNTHETIC tests; local multi-container NI-1..NI-12 drills and LLM-grounded evaluation belong to A3/A4. AG2 remains unsigned `PENDING_OWNER_SIGNOFF`.
