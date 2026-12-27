# METERPROOF Mentor Package — Two-Page Technical Brief

**Status:** `A5` `IN_PROGRESS`; `AG5` unsigned `PENDING_OWNER_SIGNOFF`; proposed tag `atlas-v1.0.0` was **not created**. Offline `SYNTHETIC` verification only, `USD 0`, zero Docker containers, zero network/API/LLM/cloud calls, no new dependencies.

---

## Page 1 — Problem, Personas, Architecture & Stack Tradeoffs

### Problem statement

AI-billing verification fails when an application relies on one shared reducer, estimates instead of confirmed provider receipts, collapses retries, treats unattributable timeouts as zero, or presents a headline verdict without a sealed source cut and explicit coverage. METERPROOF separates the authoritative write plane from a read-only evidence plane: independent SQL/dbt, real Debezium/Kafka/Flink event-time processing, and a pure-Python oracle are compared against the same immutable source manifest; publication is CAS-gated on `VERIFIED` + `EQUAL` + clean coverage; `UNKNOWN`/`UNDETERMINED`/`INCOMPLETE` stay explicit and can never become a global verified claim. On top of that read-only plane, Atlas answers scoped questions through a closed four-tool allowlist and deterministic claim validation without ever writing money state.

### User personas (grounded in `docs/adoption/U0_1_PERSONA_JTBD_AND_SCREENER.md`)

- Target operational persona (hypothesis, unvalidated): the **AI application engineer** who owns or reviews production LLM usage and shares cost/billing review duties.
- JTBD (hypothesis, unvalidated): reconcile confirmed provider spend, billable units, customer charge, invoice amount, and unresolved/unknown attempts for one declared scope and billing period without guessing or zeroing unknowns.
- **Honesty disclosure:** `U0.2` interviews are `NOT_STARTED`; zero interviews have been conducted, zero fabricated participants/customers/testimonials exist, and **zero business adoption is claimed**. Every persona and demand statement remains an unvalidated hypothesis awaiting real consent-based interviews under `docs/adoption/U0_3_ADOPTION_MEASUREMENT_AND_PRIVACY.md`.

### Architecture reference

Editable 3-page diagram: `docs/architecture/METERPROOF_CORE_ATLAS_LITE.drawio`

1. `1 - Core to Lite and Atlas` — Core write plane, independent batch/stream + oracle, CAS publication, read-only `verification_api`, Lite and Atlas status (`Core G0, G2–G7 PASS; G1 HUMAN_CONDITIONAL_GO (condition closed 2026-12-02)`, `Lite L0-L2 signed PASS/HUMAN_CONDITIONAL_GO; L3 planned`, `Atlas A0-A4 PASS; A5 capstone integration`).
2. `2 - Source-cut and failure guarantees` — sealed manifest, coverage/exclusion, failure matrix.
3. `3 - Atlas Read-Only Analytics, AI Analyst & Non-Interference` — Core `verification_api` (`/v1`, GET-only, RLS) → `VerificationApiClient` + closed 4-tool allowlist → Governed KPI Mart (`atlas_report_metrics.v1`) + Evidence Capsule (`atlas_evidence_capsule.v1`) + SQLite FTS5 `VersionedEvidenceIndex` (`UNTRUSTED_DATA`) → zero-dependency LangGraph-compatible 7-node `CompiledStateGraph` + `OpenRouterFreeClient` (`AI_ENABLED=false` default, pinned `:free` allowlist, `USD 0`) + 15-field SHA-256 `VersionedAnswerCache` → grounded `atlas_answer.v1` + read-only `atlas_incident_draft.v1` (`UNPUBLISHED_NON_BILLING_EVIDENCE`) + Unified Read-Only HTML UX (`/atlas/ui/*`, strict CSP, zero `<script>`) and `NI-1..NI-12` in-process non-interference boundary.

### Stack tradeoffs (ADR references)

| Decision area | Chosen stack | Tradeoff / rejected alternative | ADR |
|---|---|---|---|
| Independent processing | Separate SQL/dbt batch plus real Flink stream plus pure-Python oracle | More code to maintain, but independent failure detection; single reducer forbidden | `ADR-001` |
| Source cut | Immutable source-consistent manifest across async sources | Strong replay/diff semantics; snapshot/offset complexity | `ADR-002` |
| Publication & isolation | Immutable report versions, CAS pointer, read-model views with RLS | Fail-closed on mismatch/incomplete/undetermined; no in-place edits | `ADR-003` |
| Deployment profiles | Budget-safe local demo profile vs on-demand full failure lab | No always-on cluster claim; Flink lab starts only on demand | `ADR-004` |
| Outbox/CDC identity | Transactional outbox, Debezium SMT, Kafka transport identity | More moving parts; deterministic idempotency and replay | `ADR-005` |
| Toolchain pins | Locked Python, pinned images/JDK-free Flink build | Reproducibility over convenience; no host JDK | `ADR-006` |
| Read API & observability | GET-only versioned `verification_api`, view-backed RLS, bounded observability | No write surface; limited metrics labels | `ADR-007` |
| Schema governance | Declared schema versions + frozen contracts | Immutable v1 contracts; additive-only evolution | `ADR-008` |
| Lite local architecture | Local DuckDB with SQLite fallback, CLI/SDK/CI | Limited local-scope guarantees; no Kafka/Flink/CAS shadow | `ADR-009` |
| Atlas evidence-grounded AI | Read-only 4-tool allowlist, deterministic claim policy, zero-dep state graph, `:free` allowlist, version-keyed cache | Does not execute external `langgraph`; no paid providers; `AI_ENABLED=false` default | `ADR-010` |

---

## Page 2 — KPIs, Separate Test Evidence Matrices, Risks & References

### KPIs and observed results

- **Core DE KPIs:** reconciliation through independent SQL/dbt vs Flink vs pure-Python oracle; source-cut coverage/exclusions; CAS publication integrity; stale republish refusal; `UNKNOWN`/`UNDETERMINED`/`INCOMPLETE` preservation. Confirmatory cohort `cohort-v2-run-5`: `29/29` primary cases complete on source `f59e103496f0be0332b2cd650b612793c6b487bd` (run summary SHA-256 `6f3eb6b54217247c9a467c037fe89bf221f59baa53d96aee8c754e135831d947`, `C4 diff_count=0`, `341` resource samples `OOM=false`, `USD 0`; disclosed limits: `1/11` `MUST_ABSTAIN` observed acceptance on `t01-duplicate-redelivery`, `0/10` false blocks on `SHOULD_VERIFY`, `13/13` detected-case localization).
- **Atlas A0.2 catalogue:** `18` canonical report metrics projected in v1 with explicit `UNKNOWN` semantics; `8` metrics marked `NOT_PROJECTED_IN_V1` (never zero or guessed).
- **Atlas A4 golden evaluation:** `30/30` synthetic cases, `numeric_exact_match_rate=1.0`, `citation_precision=1.0`, `unsupported_certainty_rate=0.0`, `correct_abstention_rate=1.0`, `policy_violation_escape_rate=0.0`, `usd_cost_total="0.00"`, `gate_passed=true`; hallucination mutator negative control gives `29/30` and `gate_passed=false`.

### DE Test Evidence matrix (Core `P0–P7` + Lite `L0–L2`)

| Area | Exact evidence files | Tier / runtime | Counts & observed | Negative controls |
|---|---|---|---|---|
| Core `P0–P7` | `tests/contracts/`, `tests/unit/`, `tests/e2e/test_p5_mp004.py`; receipts `docs/gates/G0`–`G7`; `docs/gates/G5/MP-004/*`; `docs/benchmark/RESULTS.md`; `docs/case_study/INCIDENT_WALKTHROUGH.md` | Offline Tier A unit/contracts; local Docker Tier B; MP-004 Tier C; `cohort-v2-run-5` | L9 clean-clone Tier A `673 passed`; MP-004 capsule `27/27` equal; `cohort-v2-run-5` `29/29` primary; `USD 0` | Killed SQL pricing mutant `DIFFERENT`/`UNDETERMINED` publication blocked; stale republish refused; `t01`/`t04` limits disclosed |
| Lite `L0–L2` | `products/lite/`, `tests/lite/`, `docs/lite/`; receipts `docs/gates/LG0`, `LG1`, `LG2` | Offline local CLI/SDK/CI, DuckDB + SQLite fallback | `tests/lite` `342 passed` (AG4 receipt baseline); `LG1` `HUMAN_CONDITIONAL_GO` with `L1.4` external user `NOT_RUN` | Byte-parity checks, overwrite refusal, DuckDB-blocked fallback, honest `UNDETERMINED` labels |

### AI Test Evidence matrix (Atlas `A0–A5`)

| Area | Exact evidence files | Tier / runtime | Counts & observed | Negative controls |
|---|---|---|---|---|
| A0 boundary/schema | `tests/unit/test_atlas_package_boundaries.py`, `contracts/jsonschema/atlas_*.v1.schema.json` | Offline static/AST | `check_atlas_import_boundaries(ROOT)==[]`; schema Draft 2020-12 valid | Forbidden imports/dynamic imports/relative escapes and Core→Atlas imports rejected |
| A1 mart/dashboard/graph | `tests/atlas/test_a1_mart_dashboard_graph_access.py` | Offline synthetic in-process | Mart/dashboard/capsule schema + integrity checks | Unknown not zero, cross-tenant, XSS/CSP, GET-only, rate limit |
| A2 tools/retrieval/security | `tests/atlas/test_a2_non_interference.py`, `tests/atlas/test_a2_tools_retrieval_security_telemetry.py` | Offline synthetic + spy transport | Closed 4-tool allowlist, tenant-scoped retrieval, sanitized telemetry | Forbidden tool bypass, SQL/FTS probes, sentinel redaction |
| A3 analyst/draft/cache | `tests/atlas/test_a3_analyst_graph.py`, `test_a3_incident_draft.py`, `test_a3_openrouter_cache.py`, `test_a3_phase0_hardening.py` | Offline synthetic + `httpx.MockTransport` | WAVE-15 FIX1 targeted A3 `72 passed`; 7-node graph, grounded answer, draft, cache | Obfuscated forbidden requests, outage retry/fallback, tampered draft, cache poisoning |
| A4 eval/security/NI/load | `tests/atlas/test_a4_golden_eval.py`, `test_a4_adversarial_security.py`, `test_a4_non_interference_ni.py`, `test_a4_load_and_cache.py` | Offline synthetic in-process + real Core in-process | Golden `30/30`; adversarial `22` cases; `NI-1..NI-12` byte-identical digests; 24-query burst Core 10/10 identical | Hallucination mutator fails gate; 1-byte mutation; concurrency peak 2; sentinel sweep |
| A5 capstone/UX/audit | `tests/atlas/test_a5_unified_ux.py`, `test_a5_mp004_capstone_demo.py`, `test_a5_release_audit.py` | Offline synthetic in-process; real Core in-process for A5.2 | A5.1 + A5.2 `32` collected tests (incl. parametrized); A5.4 `9` audit tests; MP-004 E2E 13 steps; Core baseline digests byte-identical after agent/write/injection/outage | All write methods `405`+`Allow: GET`, XSS/tenant override/rate-limit/sentinel, timeout `ABSTAINED` (`NO_EVIDENCE`), 1-cent + 1-byte mutation fails equality; WAVE-16 FIX1 M1-M3 + m1-m9 controls |

### Explicit `NOT_RUN` list

- `U0.2` real external interviews: `NOT_STARTED` (zero business adoption claimed).
- `L1.4` external human user test: `NOT_RUN`.
- Remote GitHub Actions CI before push: `NOT_RUN`.
- Multi-container Docker Compose `NI-11` and cluster interference drills: `NOT_RUN` (A4/A5 non-interference is in-process only).
- External `langgraph` package execution: `NOT_RUN` (in-repo zero-dependency LangGraph-compatible state graph used).
- Live OpenRouter/LLM/provider, network, Docker, or cloud calls for Atlas A1–A5: not run; all offline `SYNTHETIC`, `USD 0`.

### Honest risk & claim limitations

- All Atlas/A5 evidence is offline `SYNTHETIC` in-process verification; no production completeness, uptime, availability, global accuracy, or financial-conclusion claim is made.
- Historical Core G5/G7 Docker runs and Cloud Session 1 VM runs are prior executed evidence cited by file path/hash; they are not re-executed by Atlas A5.
- `VERIFIED` is scoped only to its declared sealed report scope; `UNDETERMINED`/`INCOMPLETE`/`NOT_COMPARABLE` are never promoted to verified or zero.
- Unknown metrics stay explicit `UNKNOWN`; `NOT_PROJECTED_IN_V1` is never filled with guessed values.
- A3/A5 use an in-repo zero-dependency state graph, not the external `langgraph` package; dependencies are frozen.
- `A5` remains `IN_PROGRESS`; `AG5` remains unsigned `PENDING_OWNER_SIGNOFF`; proposed tag `atlas-v1.0.0` was not created.

### Technical report reference index

- `docs/atlas/A0_1_READ_API_TRUST_MODEL.md`, `A0_2_KPI_AND_ANALYTICS_CATALOGUE.md`, `A0_3_AI_CLAIM_POLICY.md`, `A0_4_PERFORMANCE_AND_COST_BOUNDARY.md`
- `docs/atlas/A1_GOVERNED_ANALYTICS_AND_DASHBOARD.md`, `A2_2_VERSIONED_EVIDENCE_RETRIEVAL.md`, `A3_INCIDENT_ANALYST_AND_FAILURE_CASES.md`, `A4_EVALUATION_AND_NON_INTERFERENCE.md`
- `docs/atlas/A5_1_UNIFIED_READ_ONLY_UX.md`, `A5_2_MP004_CAPSTONE_DEMO_AND_EVIDENCE_INDEX.md`, `A5_3_MENTOR_PACKAGE.md`
- `docs/release/ATLAS_V1_RELEASE_NOTES.md`, `docs/release/CORE_V1_RELEASE_MANIFEST.md`
- `docs/gates/G5/MP-004/README.md`, `hashes.json`, `facts_and_digests.json`, `diff_and_slice.json`, `trace.md`, `REVIEWER_REPLAY.md`
- `docs/case_study/INCIDENT_WALKTHROUGH.md`, `docs/walkthrough/CLOUD_SESSION_1_WALKTHROUGH.md`, `docs/benchmark/RESULTS.md`, `docs/REPRODUCE.md`
