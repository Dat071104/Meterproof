# A0.4 — Atlas Performance, Cost Controls, Version-Keyed Cache & Non-Interference Spec

**Milestone:** A0 · **Subphase:** A0.4 · **Gate:** AG0 · **Status:** `IN_PROGRESS` (A0 specification; AG0 unsigned `PENDING_OWNER_SIGNOFF`)

**Important:** Every numeric budget below is a **design target, not a measured result**. A0 runs no Atlas service, no LLM call, no Docker/cloud workload, and makes no latency, throughput, token, or memory claim. Measurements are recorded only in later executed evidence receipts.

## 1. Model interface and cost controls

| Control | Design specification (target until measured in A1+ evidence) |
|---|---|
| Provider | OpenRouter only; `:free` model IDs only, pinned in an allowlist file (`model_id`, pricing in/out equal to `0`); no paid-model fallback; no autonomous provider switch |
| Cost | `USD 0` by construction (free tier); `usage.usd_cost = "0.00"` asserted by `atlas_answer.v1`; if provider price metadata is nonzero, request fails closed and falls back to deterministic template |
| Secrets | `OPENROUTER_API_KEY` from environment only at runtime; never written to repo, cache, answer JSON, traces, or logs; `.meterproof/openrouter.env` is never read by code or tests |
| AI default | Off by default (`AI_ENABLED=false`); enabled only by explicit runtime config for an approved tenant/scope; disabling requires no Core restart |
| Egress | Atlas process allowlist: internal `verification_api` URL + `https://openrouter.ai/api/v1/chat/completions` only when AI is enabled; no shell, no arbitrary HTTP, no DB DSN |
| Input budget | **Design target:** max question length 1,000 chars; max 6 typed tool calls; per-field tool output limits; total prompt ≤ 24 KiB; retrieved text treated as untrusted data with hard delimiters |
| Output budget | **Design target:** max 800 output tokens; schema `maxLength` / `maxItems`; JSON-mode or schema-constrained response; one retry on schema failure then deterministic template fallback |
| Timeouts / limits | **Design target:** model call timeout 20 s; overall request budget 30 s; rate limits per token (e.g., 30 read requests/min; 10 LLM calls/min); concurrency cap (e.g., 2 concurrent LLM calls); circuit breaker after 5 consecutive failures for 60 s → deterministic fallback |
| Tool query limits | Read endpoints remain bounded; add max page size and max rows; one report version per metric call; no unbounded scans; parameterized queries only |
| Release / rollback | Versioned prompt (`prompt_version`), claim policy (`claim_policy_version`), tool schema, and model allowlist with semver; model allowlist + prompt stored as immutable files with SHA in answer metadata; rollback = flip config to previous pinned tuple and/or `AI_ENABLED=false`, with no Core restart and no Core migration |
| Trace hygiene | Sanitized traces only (IDs, hashes, tool names, latencies, schema validation result, token counts); no raw prompt/completion text persisted by default; no bearer tokens or provider keys |

### `:free` allowlist rule

1. Allowed model IDs must end with `:free` (schema pattern `:free$`) and must appear in the pinned allowlist with declared input/output pricing equal to zero.
2. There is no paid fallback and no automatic provider switch. An unlisted model ID or nonzero price metadata fails closed to `ABSTAINED` / deterministic template.
3. HTTP egress is fixed-path and GET-only to `verification_api`; no arbitrary URL or shell tool exists. The provider key is read from the process environment at call time only and is never persisted.

## 2. Version-keyed cache

**Canonical cache key:** SHA-256 over canonical JSON containing at least:

```text
schema_version, tenant_id, report_version_id, source_manifest_sha256,
scope, billing_period_id, origin, normalized_question_text, query_sha256,
prompt_version, claim_policy_version, tool_registry_version,
pinned_model_id, evidence_capsule_sha256 (if used), contract_version
```

**Rules:**

- Reports are immutable. A cached answer for a specific `(tenant_id, report_version_id, source_manifest_sha256)` remains valid for that version. Pointer movement or rollback does **not** invalidate the version-scoped answer.
- **Live pointer status attachment:** pointer status is computed live from `/v1/reports/current` at answer time and recorded in `citations[].pointer_status`. On a cache hit, the stored immutable core answer is reused, but `pointer_status` is refreshed from live lookup; cached numeric values/claims are never changed. An outdated version is labeled `NOT_CURRENT_VERSION`.
- Never share cache entries across tenants, report versions, manifests, scopes, or origins. No global/wildcard keys. Cache storage is Atlas-local (never a Core write path), partitionable, and wipeable.
- TTL is optional (e.g., design target 30 days) but correctness relies on key immutability, not TTL.
- Cache miss runs typed tools + LLM; cache hit returns stored answer with `cache.hit=true` and the exact recorded citations and numbers.
- Negative caching: tool errors/abstentions are cached only for the exact failing key with short TTL or not at all; a model outage never poisons the cache with fabricated content.

**Cache test design (to execute in A1+):** same version + same question → hit with identical citations/numbers; pointer moved/rolled back → version-scoped answer stays exact with `NOT_CURRENT_VERSION` pointer status; tenant B / version B → miss with zero leakage; prompt/policy/model/tool version change → miss.

## 3. Rollback

- Roll back by setting runtime config `AI_ENABLED=false` (or reverting to the previous pinned prompt/model/policy tuple). The API returns deterministic template/abstention responses or disables AI routes while Core and `verification_api` continue without restart or migration.
- Rollback drills are part of `NI-12`; no Core table, pointer, or report bytes are changed by enabling, disabling, or reverting Atlas.

## 4. Non-interference verification matrix `NI-1`..`NI-12`

**Architecture invariant:** Atlas is a separate process/service/port/profile with its own read token registry; Core services (`ingestion_api`, CDC/Kafka/Flink, oracle/dbt, publisher, `verification_api`) have zero runtime dependency on Atlas and share no credentials or write pools. Core Compose profiles do not require Atlas or `obs`.

| Test | Injection / condition | Expected invariant | A0 status |
|---|---|---|---|
| NI-1 | Atlas disabled (baseline) | Core pipeline produces pinned report version, pointer movement, and `serialize_published_report` bytes; record baseline digest | Planned — requires A1+ containers |
| NI-2 | Atlas enabled, answering queries concurrently | Core outputs/digests/pointer movements byte-identical to NI-1; `verification_api` read latency within configured noise threshold | Planned — requires A1+ runtime |
| NI-3 | OpenRouter timeout/hang (simulated 30 s+) | Atlas returns `ABSTAINED`/fallback template within budget; Core ingest, replay, publish, `/v1/reports/*` continue normally | Planned — requires A1+ runtime |
| NI-4 | OpenRouter 5xx / connection refused / DNS failure | Atlas circuit-breaker fallback; Core unaffected | Planned — requires A1+ runtime |
| NI-5 | OpenRouter 429 / quota exhaustion | Atlas rate-limited/fallback with disclosure; Core unaffected | Planned — requires A1+ runtime |
| NI-6 | Atlas crash / process kill mid-request | Core continues; restart requires no Core action; no partial cache corruption | Planned — requires A1+ runtime |
| NI-7 | Malformed model output / schema violation loop | Validator rejects, bounded retries, deterministic fallback; budget cap respected; Core unaffected | Planned — requires A1+ runtime |
| NI-8 | Atlas read DB unavailable (Atlas should hold no DB DSN) | Atlas abstains; Core unaffected | Planned — requires A1+ runtime |
| NI-9 | Prompt-injection flood / oversized input | Rejected fast with `400`/`REFUSED`; no cost blowup; Core unaffected | Planned — requires A1+ runtime |
| NI-10 | Core digest with Atlas on/off/failing | Pinned Core digest/verdict/publication compared before/after; any change stops release | Planned — requires A1+ runtime |
| NI-11 | Shared host resource check | Atlas container memory/CPU bounded; full stack + Atlas fits local Docker allocation (measure; no claim before measurement) | Planned — requires A1+ runtime |
| NI-12 | Rollback drill | Set `AI_ENABLED=false` and revert to previous pinned prompt/model; behavior reverts without Core migration or restart | Planned — requires A1+ runtime |

**A0 static non-interference assertion (executed):** `tests/unit/test_atlas_package_boundaries.py::test_non_interference_static_core_services_pipelines_infra_have_no_atlas_reference` scans every Python module under `core/`, `services/`, `pipelines/`, `independent_oracle/`, and `infra/` and fails if any references `products.atlas` or `atlas_answer`. This is a static guard only; it does not replace the runtime NI-1..NI-12 matrix.

## 5. Measurement plan (to be executed later, not assumed)

In A1+ evidence receipts record: p50/p95 latency of typed tool calls and cache hits; LLM call latency distribution and timeout rate; token usage distribution; Docker memory/CPU per container; cache hit ratio; and the full NI-1..NI-12 comparisons. A0 asserts no measured performance and no production readiness. AG0 remains unsigned `PENDING_OWNER_SIGNOFF`.
