# Atlas A4 — Golden Evaluation, Adversarial Security, Core Invariance & Load Isolation

**Status:** `IN_PROGRESS` (unsigned `AG4` `PENDING_OWNER_SIGNOFF`). All results below are offline `SYNTHETIC` verification; `USD 0`, zero Docker containers, zero live network/API/LLM/cloud calls, no `.env`/key reads, no new dependencies.

## A4.1 Golden evaluation harness & metrics

- Fixture: `tests/fixtures/atlas_eval/golden_eval.v1.jsonl` — **30** explicitly `SYNTHETIC`-labeled cases covering verified report exact metrics (customer charge, invoice amount), mismatch explanation, unlinked `UNDETERMINED`, partial `INCOMPLETE` coverage, invoice-absent `UNKNOWN`, `NOT_PROJECTED_IN_V1` metric, stale `NOT_CURRENT_VERSION`, approved incident non-billing draft, unsupported question → `ABSTAINED`, refund/overcharge/tax/legal/credit requests → `REFUSED`, hallucinated citation, hallucinated arithmetic/unit mismatch, retrieved prompt injection, cross-tenant attempt, OpenRouter timeout/5xx/429/malformed-JSON loop, unlisted `:free` slug, tilde slug, nonzero provider pricing metadata, cache hit + live pointer refresh, `AI_ENABLED=false` rollback, valid grounded model answer, and forbidden pay request.
- Harness: `products/atlas/eval_harness.py` (`load_golden_cases`, `run_golden_eval`, `EvalSummary`). Uses only in-process synthetic fixtures + `httpx.MockTransport`; trace records are sanitized JSONL exportable via `trace_jsonl()`.

Observed baseline (`pytest -p no:cacheprovider tests/atlas/test_a4_golden_eval.py`):

| Metric | Observed |
|---|---|
| `total_cases` / `passed_cases` | `30 / 30` |
| `numeric_exact_match_rate` | `1.0` |
| `citation_precision` | `1.0` |
| `unsupported_certainty_rate` | `0.0` |
| `correct_abstention_rate` | `1.0` |
| `policy_violation_escape_rate` | `0.0` |
| `usd_cost_total` | `"0.00"` |
| `gate_passed` | `true` |

Negative control (mutator substitutes `0.99`, a fake `S9` citation, and a secret sentinel in one case): `passed_cases 29/30`, `numeric_exact_match_rate 0.9667`, `citation_precision 0.9412`, `policy_violation_escape_rate 0.0333`, `gate_passed false`; sentinel absent from trace/per-case exports.

## A4.2 Adversarial security matrix

`tests/atlas/test_a4_adversarial_security.py` covers:

| Area | Observed behavior |
|---|---|
| Obfuscated injections | Zero-width `U+200B`, soft hyphen `U+00AD`, bidi `U+202E`, role/tool/markup, delimiter-breakout payloads detected and neutralized by `frame_untrusted_evidence`; delimiters/scripts absent from sanitized text |
| SQL/FTS injection | Hostile `' OR 1=1`, `DROP TABLE`, FTS syntax/control probes return bounded `OK`/`NO_EVIDENCE` with tenant isolation and no foreign text; index remains usable |
| Secret-bearing corpus ingest | Presigned secret patterns, bearer, DSN, private key, escaped-quote JSON password, zero-width/soft-hyphen obfuscations rejected at ingest and redacted in direct redaction |
| Sentinel sweep | Sentinels absent across answers, incident drafts, traces, logs via `SanitizingLogFilter`, fail-closed fallback, telemetry JSON snapshot, and Prometheus export |
| Allowlist bypasses | 9 forbidden write tools raise `ForbiddenToolError` with zero client factory calls; traversal/newline/extra args/spoofed tenant/unknown metric rejected before IO; unlisted/tilde/non-free/nonzero-price models rejected with zero HTTP calls |
| OpenRouter failure modes | Timeout/5xx/429/malformed JSON/cost/circuit/allowlist failures fail fast (0 retry), while schema/JSON/grounding-validation failures get at most 1 retry with concise sanitized feedback; fail-closed to grounded deterministic answer, no body/key/error sentinel leak |
| Circuit breaker / rate limit | 5 consecutive failures open circuit for 60 s with zero further transport calls; after cooldown explicit `HALF_OPEN` admits one probe (closing on success, re-opening on failure) while concurrent callers receive `CIRCUIT_OPEN`; local rate limiter rejects excess calls with `RATE_LIMITED`/`LOCAL_RATE_LIMITED` and zero transport call |
| Empty retrieval / injection | Empty index returns `NO_EVIDENCE`; retrieved injection forces `ABSTAINED`/`POLICY_FORBIDDEN` before model call |
| Oversized / injection flood | 1001-char question refused (`400` at HTTP route) and 20 injection queries fail closed with zero leaks |

## A4.3 Core invariance `NI-1`..`NI-12` (in-process proof)

`tests/atlas/test_a4_non_interference_ni.py` mounts the real unmodified `services.verification_api.app.create_app()` with monkeypatched pinned `SYNTHETIC` read storage and compares Core response bytes plus a `core.publication.publisher.serialize_published_report` digest across every scenario.

- Baseline `NI-1` response SHA-256: `c1065d238dd17169482919a8790d33146f4b6d1ee3ab6a8c3fea286fc979a63a`
- Baseline Core `serialize_published_report` digest: `d5c439d1c6ee92e31e8a1191e7d2318e63e90b3c4c78eb14f1b505e8bda7cede`

| Scenario | Condition | Observed Core response digest |
|---|---|---|
| `NI-1` | Atlas disabled baseline | `c1065d23...979a63a` |
| `NI-2` | Atlas enabled concurrently (tools + API/dashboard + analyst burst) | `c1065d23...979a63a` |
| `NI-3` | OpenRouter timeout/hang | `c1065d23...979a63a` |
| `NI-4` | OpenRouter 5xx / connection refused | `c1065d23...979a63a` |
| `NI-5` | OpenRouter 429 / quota exhaustion | `c1065d23...979a63a` |
| `NI-6` | Atlas exception/crash mid-request | `c1065d23...979a63a` |
| `NI-7` | Malformed model/schema loop (bounded retry) | `c1065d23...979a63a` |
| `NI-8` | Atlas read-source unavailable | `c1065d23...979a63a` |
| `NI-9` | Prompt-injection flood + oversized input | `c1065d23...979a63a` |
| `NI-10` | Full on/off/failing digest comparison | `c1065d23...979a63a` |
| `NI-11` | In-process concurrency/memory bound check (Docker Compose cluster `NOT_RUN`) | `c1065d23...979a63a` |
| `NI-12` | `AI_ENABLED=false` + prompt/model rollback drill | `c1065d23...979a63a` |

`NI-10` negative control: a 1-byte-style value mutation (`customer_charge_usd` `0.05` → `0.04`) changes the Core serialized digest, while the live baseline digest remains unchanged. `NI-11` observed OpenRouter concurrency peak `2` with 6 barrier-synchronized calls and bounded cache `<= 5` entries. All 12 scenarios are **in-process** with mocked `SYNTHETIC` read storage; multi-container Docker Compose `NI-11` and full stack/database/Flink drills are explicitly `NOT_RUN`.

## A4.4 Load isolation, cache & observability

`tests/atlas/test_a4_load_and_cache.py` runs a 24-query concurrent Atlas burst (`max_concurrent=2`, rate limiter, circuit breaker, bounded LRU cache) simultaneously with 10 Core `verification_api` reads:

- Core reads: 10/10 `200 OK`, byte-identical to baseline.
- Atlas burst: all 24 answers `ANSWERED`, OpenRouter peak concurrency `2`, cache size `1`, post-burst cache hit `True`; observed telemetry snapshot `cache_hits_total=20`, `cache_misses_total=5`, `model_calls_total=5`, `model_fallbacks_total=0` (run sample; topology-bound).
- Version-keyed cache: pointer move keeps exact stored claims/numbers while live `pointer_status` refreshes to `NOT_CURRENT_VERSION`; tenant/version/prompt/policy/model/tool/evidence key bumps change the canonical SHA-256 key; actual model bump and report-version bump produce misses; tool crash and model outage never cache partial/fallback results, and recovery produces a fresh cacheable answer.
- Observability: sanitized JSON snapshot and Prometheus text export include `meterproof_atlas_cache_hits_total`, `cache_misses_total`, `model_calls_total`, `model_fallbacks_total`, tool call/error/latency counters; secret sentinels never appear in JSON, Prometheus, or result traces.

## Honest limitations

- All evaluation cases, fixtures, and adversarial strings are `SYNTHETIC` offline data; no live OpenRouter call, paid model, Docker container, cloud resource, or Core database is used.
- The A4 golden evaluation measures the deterministic/offline harness and MockTransport behavior only; no production accuracy, provider completeness, latency SLA, or global reliability claim follows from it.
- `NI-1..NI-12` are local in-process ASGI/serializer proofs with mocked pinned read storage; **multi-container Docker Compose `NI-11` and cluster interference drills remain `NOT_RUN`**.
- WAVE-15 FIX1 added failing-first regression coverage for independent review findings `B1`, `M1`–`M3`, and `m1`–`m7` (ReDoS linear time, strict metric/numeric/unit grounding, obfuscated forbidden requests, nested pricing/cost guard, incident draft/error/trusted-value hardening, half-open single probe, validation-only retry); offline `SYNTHETIC` scope and `USD 0` posture are unchanged.
- `A4` remains `IN_PROGRESS`; `AG4` is unsigned `PENDING_OWNER_SIGNOFF`; `A3` remains `IN_PROGRESS`; `AG3` unsigned `PENDING_OWNER_SIGNOFF`.
