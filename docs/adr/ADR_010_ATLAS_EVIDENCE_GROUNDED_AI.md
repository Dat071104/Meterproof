# ADR-010 — Atlas evidence-grounded AI over typed read-only tools, deterministic claim validation, version-keyed cache, and OpenRouter `:free` model interface

## Status

Accepted (AG0 signed PASS 2026-12-25, `DEC-0038`; implementation proceeds in A1–A5)

## Context

Track Atlas needs a grounded analytics assistant over METERPROOF's immutable published reports, scope/coverage summaries, non-billing incident summaries, and future typed evidence capsules. Core v3.1/v3.2/v3.3 invariants are non-negotiable: `VERIFIED` applies only to a declared scope, timeout with no attributable provider generation is `UNDETERMINED`, a missing known segment is `INCOMPLETE`, `NOT_COMPARABLE` is not a mismatch, unknown is never `0`, and Core ingest/replay/publication/report serving cannot depend on Atlas.

The design must answer a narrow question honestly: what does the immutable published evidence say for this exact report version, scope, and billing period — with citations — and abstain or refuse when evidence is absent, incomparable, unauthorized, or the request demands a forbidden financial/legal conclusion. It must not let an LLM compute numbers, invent citations, launder a non-verified state into `VERIFIED`, or hold any Core write authority.

## Decision

Choose **Option A**: a bounded LangGraph read graph over four typed `GET`-only tools (`get_published_report`, `get_metric`, `get_evidence`, `get_incident`), deterministic JSON-schema and post-schema claim validation, a version-keyed immutable cache, an OpenRouter `:free` allowlist (USD 0), and a separate Atlas service holding no database DSN. Atlas remains AI-off by default, non-interfering with Core, and fail-closed to a deterministic template or abstention.

## Alternatives — weighted options debate

Weights sum to `100`. Scores are 1–5 (5 is strongest); weighted score is `sum(weight × score) / 100`.

| Criterion | Weight | Why it matters | Option 0 | Option A | Option B |
|---|---:|---|---:|---:|---:|
| Numeric grounding & citation integrity | 30 | Every number and verdict must trace to immutable tool output; abstention and unknown != 0 must hold under adversarial prompts. | 1 | 5 | 2 |
| Least-privilege & read-only isolation | 25 | Atlas and the LLM must hold zero Core write authority, no base-table access, tenant enforcement server-side, fixed tool allowlist. | 1 | 5 | 1 |
| Core non-interference & fail-closed availability | 20 | Atlas or model failure must never block Core ingest, replay, publication, or report serving. | 2 | 5 | 2 |
| Cost control & deterministic caching | 10 | Free-tier only (USD 0), bounded input/output/turns, cache keyed by immutable report version. | 1 | 4 | 2 |
| Evaluation, reproducibility & auditability | 15 | Fixture-backed evals (exact match, citation precision, unsupported certainty, abstention) and pinned prompt/model/policy versions. | 1 | 5 | 2 |
| **Weighted total / 5** | **100** |  | **1.20** | **4.90** | **1.75** |

Weighted totals verified with Decimal: Option 0 = `(30×1 + 25×1 + 20×2 + 10×1 + 15×1) / 100 = 1.20`; Option A = `(30×5 + 25×5 + 20×5 + 10×4 + 15×5) / 100 = 4.90`; Option B = `(30×2 + 25×1 + 20×2 + 10×2 + 15×2) / 100 = 1.75`.

| Option | Summary | Pros | Cons / risks | Effort | Reversibility | Pre-mortem | Size | Cost to verify |
|---|---|---|---|---|---|---|---|---|
| 0 | Feed raw report JSON directly to an LLM with free-form prompts and let it compute/explain numbers | Fastest prototype; minimal code | Model fabricates arithmetic/citations; treats `null` invoice as 0; could narrate `INCOMPLETE` as VERIFIED; no cache/evidence discipline; prompt injection opens policy bypass | Low | Two-way before users | A finance-facing summary states the provider overcharged with an invented number and no valid report reference | S | Adversarial eval failure and citation audit fail immediately |
| A | Bounded LangGraph read graph over typed GET-only tools (`get_published_report`, `get_metric`, `get_evidence`, `get_incident`), deterministic citation/claim validator, version-keyed cache, OpenRouter `:free` pinned allowlist, separate Atlas service with no DB credentials | Exact numeric grounding; machine-checkable citations; abstention on missing evidence; zero write path; version-immutable cache; fail-closed fallback; zero USD model cost | Adds an Atlas service + cache/evals; free-tier rate limits/outages require deterministic fallback; depends on proposed evidence-capsule/metric endpoints; LangGraph dependency must be pinned and isolated from Core | Medium | Two-way while AI is disabled by default and Core is independent | A new metric endpoint widens the read model and needs its own RLS/view negative tests before AG0 signoff | M | Trust-model negative tests (N1–N15), claim-validator evals, cache tests, non-interference suite NI-1..NI-12, real container budget measurement |
| B | Autonomous SQL-capable agent over a read replica with general query tools and LLM-computed analysis | Flexible ad-hoc analytics; handles unanticipated questions | Broad read surface risks base-table/sensitive data exposure and cross-tenant mistakes; LLM arithmetic unverifiable; open-ended tool loop raises cost/DoS and injection risk; harder to prove non-interference and `VERIFIED` integrity | High | Hard once prompts/caches proliferate | Prompt injection or SQL predicate bug leaks another tenant's reports and an unverified sum is presented as ground truth | L | Requires grant/RLS audit, query sandbox, cost/latency instrumentation, and extensive adversarial evaluation |

## Consequences

- Atlas uses only HTTP `GET` against allowlisted `verification_api` endpoints with a read-only token; it holds no database DSN and zero Core write authority.
- `atlas_answer.v1` enforces the four-tool source enum, citation requirement, free-tier/zero-cost consts, five disclosure consts, incident non-billing labeling, published-report version/manifest requirements, and non-blank strings.
- Deterministic post-schema validators resolve citations, enforce numeric traceability, block verdict laundering and forbidden financial conclusions, and reject cross-tenant citations.
- Cache keys bind `tenant_id`, `report_version_id`, `source_manifest_sha256`, scope, billing period, origin, normalized question, prompt/policy/model/tool versions; pointer status is attached live so cached immutable answers never claim stale state is current.
- Rollback is `AI_ENABLED=false` plus reverting the pinned prompt/model tuple without a Core restart or migration.
- A0 delivers specifications, schema/fixtures/tests, ADR-010, and import-boundary guards only; runtime Atlas, LangGraph, cache, endpoints, and measured budgets begin in A1–A5 under separate work orders and receipts.

## Failure modes → evidence that will test them

- Prompt injection or unknown/write tool request → fixed tool allowlist, structured output schema, adversarial eval fixtures, N13.
- Fabricated number or invented citation → exact Decimal/numeric-token traceability and citation-resolution policy tests (`test_atlas_answer_rules.py`).
- Verdict laundering of `INCOMPLETE`/`UNDETERMINED`/`NOT_COMPARABLE`/incident as `VERIFIED` → deterministic policy tests plus fixture negative controls.
- Forbidden financial conclusion → forbidden-phrase detector tests and policy refusal fixture.
- Cross-tenant citation/read → RLS negative controls N6/N7/N10 and cross-tenant policy rejection.
- Stale version presented as current → `pointer_status` live refresh and cache key tests.
- Atlas/model outage blocks Core → NI-1..NI-12 non-interference matrix and static Core non-interference assertion.
- Non-free model or nonzero cost → schema const/pattern guards and runtime allowlist fail-closed.

## Invariants

Preserves `INV-01`–`INV-12`, scoped `VERIFIED` semantics, explicit coverage/unknown states, Core-only authoritative writers (ADR-003/ADR-007), and AI non-interference (`products/atlas/ARCHITECTURE_BOUNDARY.md`).

## Reopen conditions

Reopen if the owner rejects free-tier-only operation, if a governed evidence-capsule/metric read model cannot preserve read-only least privilege and tenant isolation, if free-tier availability makes deterministic fallback insufficient for an approved use case, or before any runtime Atlas implementation (A1–A5) changes the trust boundary.
