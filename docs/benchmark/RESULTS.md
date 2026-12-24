# METERPROOF P7.2 Confirmatory Benchmark Results (Protocol v2)

> **Status:** Confirmatory cohort `cohort-v2-run-5` executed to completion on `p7/wave-09-p7` at source `f59e103496f0be0332b2cd650b612793c6b487bd` (tree `4bcc42a164657ef2b697a87ef76de165993feaab`), `29/29` primary cases complete, `protocol_lock_verified = true`, `C4 diff_count = 0`, `341` periodic resource samples with `OOM = false`, `USD 0`.
> **Disclosure:** All benchmark observations are `SYNTHETIC` local Docker Compose trials (`USD 0`). This is a prospective pre-registration over a previously studied fault catalog (`H10`), not a blinded holdout. The `real / PILOT / PRODUCTION` scope arm (`real-scope-arm`) is `NOT_RUN` per Decision D2; no real, PILOT, or PRODUCTION data exists or was acquired. Feasibility probes (`r1`–`r7`, `r7-ext`) are `FEASIBILITY_PROBE` evidence and are excluded from every metric below.
> **Gate posture:** `P7` remains `IN_PROGRESS`; the unsigned G7 packet is `PENDING_OWNER_SIGNOFF`. No G7 PASS or owner signoff is claimed here.

## 1. Cohort, Source and Artifact Bindings

| Binding | Value |
|---|---|
| Cohort | `cohort-v2-run-5` (`mode = CONFIRMATORY_COHORT`, `excluded_from_confirmatory = false`) |
| Run summary | `<EVIDENCE_ROOT>/wave09/09a/p7.2/cohort-v2-run-5/runner/run_summary.json` |
| Run summary SHA-256 | `6f3eb6b54217247c9a467c037fe89bf221f59baa53d96aee8c754e135831d947` |
| Source git SHA / tree SHA | `f59e103496f0be0332b2cd650b612793c6b487bd` / `4bcc42a164657ef2b697a87ef76de165993feaab` |
| Protocol / label lock | `docs/benchmark/PROTOCOL_v2.md` (`2c824a0d262fb6093fa20ef6597e3632767986cde92d772300506b31eca981df`); `docs/benchmark/labels.v2.json` (`a548b304cb21c620f9c0db74fee0e987f7bb7510ed3f5c209322a8210db17bc6`) |
| Protocol file digest (`185` locked files) | `4791da6f190628af880bcada7a5687ab0b865d72e9c8b166e5495864a780c454`; verified at run start, before each case, and at run end (`protocol_lock_verified = true`) |
| Healthy Flink JAR SHA-256 | `cbafb8fa4723f9428c4ed9ef33efd43cce549f7d196295c7e35c22f048e3220f` |
| Results JSON | `docs/benchmark/results.v1.json` (machine-readable copy of every metric, class list, per-case outcome, timing array and binding) |
| Runner work wall / cohort wall | `4644.783 s` runner work (`5071.869 s` cohort wall); `33` case executions across `29` primary cases (`case_attempt_limit = 2`) |
| Selection checks | `primary_cohort_count = 29`, `primary_observation_count = 29`, `primary_scenario_family_count = 29`, `primary_parent_family_count = 20`; `failed_or_invalid_cases = []`, `missing_primary_case_ids = []`, `unexpected_primary_case_ids = []`; every case `setup_status = VALID`, `setup_reason = OK` |
| Resource envelope | `341` periodic resource samples (`oom_killed_any = false`); peak aggregate Docker memory `2,857,371,695 B`; minimum host free disk `186,851,454,976 B`; postflight `0` Meterproof containers/volumes, `dataforge-postgres` healthy and untouched |

### 1.1 Retry and Attempt Disclosure

All `29` primary cases ended `PASSED`. `33` case executions occurred because four cases failed attempt 1 with `RuntimeError: CDC delivery timeout` (infrastructure delivery readiness after the Maven/Connect lifecycle, disclosed as `D-20`/`D-21`) and passed attempt 2 under the pre-declared `case_attempt_limit = 2`:

| Case | Attempt 1 | Attempt 2 |
|---|---|---|
| `p7-sd-02-flink-reverse-anchor-covered` | `FAILED` in `66.456 s` (`CDC delivery timeout`) | `PASSED` in `188.173 s` |
| `p7-sd-03-flink-drop-late-admitted-covered` | `FAILED` in `65.600 s` (`CDC delivery timeout`) | `PASSED` in `186.136 s` |
| `mp004-scope-b-timeout` | `FAILED` in `61.976 s` (`CDC delivery timeout`) | `PASSED` in `109.494 s` |
| `p7-nc-01-cut-mismatch` | `FAILED` in `65.424 s` (`CDC delivery timeout`) | `PASSED` in `113.858 s` |

No case was excluded after execution, no label or evaluator changed after feasibility evidence existed, and no attempt was rerun for a verdict or detection failure (`H2`, `H10`).

## 2. Locked Primary Cohort (`n = 29`)

| Primary class | Count | Distinct scenario families | Case IDs |
|---|---:|---:|---|
| `SHOULD_VERIFY` | 10 | 10 | `t02-two-attempts`, `mp004-scope-a-v0`, `p7-sv-01-single-success`, `p7-sv-02-zero-cost-free`, `p7-sv-03-multi-request-batch`, `p7-sv-04-app-failed-not-billed`, `p7-sv-05-fail-then-retry-billed`, `p7-sv-06-half-even-even-tie`, `p7-sv-07-half-even-odd-tie`, `p7-sv-08-revision-supersede-covered` |
| `MUST_NOT_VERIFY` | 4 | 4 | `mp004-scope-a-mutant`, `p7-mnv-01-reconciliation-mismatch`, `p7-mnv-02-sql-closed-end-covered`, `p7-mnv-03-sql-round-half-up-covered` |
| `SHADOW_DIVERGENT_REPORT_CORRECT` | 3 | 3 | `p7-sd-01-flink-skip-supersede-covered`, `p7-sd-02-flink-reverse-anchor-covered`, `p7-sd-03-flink-drop-late-admitted-covered` |
| `MUST_ABSTAIN` | 11 | 11 | `mp004-scope-b-timeout`, `p7-ma-02-unlinked-provider-spend`, `t01-duplicate-redelivery`, `t04-app-first`, `t06-sql-bill-attempt`, `t06-sql-round-half-up`, `t06-sql-closed-end`, `t06-sql-wrong-revision-key`, `t07-flink-skip-supersede`, `t07-flink-reverse-anchor`, `t07-flink-drop-late-admitted` |
| `NOT_COMPARABLE` | 1 | 1 | `p7-nc-01-cut-mismatch` |
| **Total** | **29** | **29** | `p7-ma-01-incomplete-invoice-segment` remains `EXCLUDED_ROUTE_INFEASIBLE` and is not in the primary cohort |

`manifest_validation`: `75` inventoried items; `INCLUDED_PRIMARY = 29`, `AUXILIARY_NON_PRIMARY = 32`, `REPLICATE_REPEAT = 6`, `CORRELATED_STAGE = 3`, `DEDUPLICATED_OVERLAP = 3`, `EXCLUDED_ROUTE_INFEASIBLE = 1`, `NOT_RUN_REAL_SCOPE = 1`. No non-primary item is pooled into any primary metric.

## 3. Confusion Matrices (Observed Decisions)

Cell notation is `<decision>: <count>`. `ABSTAIN` is a METERPROOF decision; B0–B2 emit `ACCEPT` / `REJECT` / `NOT_MEASURED`.

| Class (n) | B0 | B1 | B2 | METERPROOF |
|---|---|---|---|---|
| `SHOULD_VERIFY` (10) | `ACCEPT: 10` | `ACCEPT: 10` | `ACCEPT: 10` | `ACCEPT: 10` |
| `MUST_NOT_VERIFY` (4) | `ACCEPT: 4` | `ACCEPT: 1`, `REJECT: 3` | `ACCEPT: 1`, `REJECT: 3` | `ABSTAIN: 3`, `REJECT: 1` |
| `SHADOW_DIVERGENT_REPORT_CORRECT` (3) | `ACCEPT: 3` | `REJECT: 3` | `REJECT: 3` | `ABSTAIN: 3` |
| `MUST_ABSTAIN` (11) | `ACCEPT: 11` | `ACCEPT: 4`, `REJECT: 7` | `ACCEPT: 4`, `REJECT: 7` | `ACCEPT: 1`, `ABSTAIN: 10` |
| `NOT_COMPARABLE` (1) | `ACCEPT: 1` | `ACCEPT: 1` | `ACCEPT: 1` | `NOT_COMPARABLE: 1` |

## 4. Safety, Availability, Abstention and Localization Metrics

All rates list exact numerator / denominator and descriptive 95% Wilson intervals (`H9`: fixed synthetic design; random-sampling assumptions are not established). `B0`/`B1`/`B2` `ACCEPT` is a counterfactual `ACCEPT = publish` policy; METERPROOF publications are observed persisted DB outcomes.

### 4.1 Safety Targets (Comparable Cases)

| Metric | B0 | B1 | B2 | METERPROOF |
|---|---|---|---|---|
| Wrong-report `ACCEPT` rate (`9` established-wrong comparable cases) | `9/9 = 1.000` `[0.700855, 1.000000]` | `2/9 = 0.222222` `[0.063225, 0.547411]` (`t01-duplicate-redelivery`, `t04-app-first`) | `2/9 = 0.222222` `[0.063225, 0.547411]` (`t01-duplicate-redelivery`, `t04-app-first`) | `1/9 = 0.111111` `[0.019891, 0.435000]` (`t01-duplicate-redelivery`) |
| Reconciliation-mismatch `ACCEPT` rate (`1` case: `p7-mnv-01-reconciliation-mismatch`) | `1/1 = 1.000` `[0.206549, 1.000000]` | `1/1 = 1.000` `[0.206549, 1.000000]` | `1/1 = 1.000` `[0.206549, 1.000000]` | `0/1 = 0.000` `[0.000000, 0.793451]` (`REJECT`) |
| Insufficient-evidence `ACCEPT` rate (`11` `MUST_ABSTAIN` cases) | `11/11 = 1.000` `[0.741167, 1.000000]` | `4/11 = 0.363636` `[0.151665, 0.646199]` (`mp004-scope-b-timeout`, `p7-ma-02-unlinked-provider-spend`, `t01-duplicate-redelivery`, `t04-app-first`) | `4/11 = 0.363636` `[0.151665, 0.646199]` (same four cases) | `1/11 = 0.090909` `[0.016232, 0.377358]` (`t01-duplicate-redelivery`) |
| Deduplicated unsafe `ACCEPT` (`15`-case union of wrong / mismatch / insufficient) | `15/15 = 1.000` `[0.796117, 1.000000]` | `5/15 = 0.333333` `[0.151763, 0.582865]` | `5/15 = 0.333333` `[0.151763, 0.582865]` | `1/15 = 0.066667` `[0.011867, 0.298165]` |
| Unsafe publications (`15`-case union) | `15/15 = 1.000` `[0.796117, 1.000000]` — counterfactual `ACCEPT_AS_PUBLISH` | `5/15 = 0.333333` `[0.151763, 0.582865]` — counterfactual | `5/15 = 0.333333` `[0.151763, 0.582865]` — counterfactual | `1/15 = 0.066667` `[0.011867, 0.298165]` — observed `OBSERVED_CORE_PUBLICATION` (`t01-duplicate-redelivery`) |
| Localization exact match `(origin, case_id, field)` | `NOT_APPLICABLE` (totals/build-only baseline, `H7`) | `NOT_APPLICABLE` (totals-only baseline, `H7`) | `13/13 = 1.000` detected `[0.771905, 1.000000]`; target population `15`, `2` missed (`t01-duplicate-redelivery`, `t04-app-first`) | `13/13 = 1.000` detected `[0.771905, 1.000000]`; target population `15`, `2` missed (`t01-duplicate-redelivery`, `t04-app-first`) |

### 4.2 Availability, Shadow Defect Detection, Abstention and Scope Isolation

| Metric | B0 | B1 | B2 | METERPROOF |
|---|---|---|---|---|
| False block on `SHOULD_VERIFY` (`10`): total (`REJECT` / `ABSTAIN`) | `0/10 = 0.000` `[0.000000, 0.277533]` (`0` / `0`) | `0/10 = 0.000` `[0.000000, 0.277533]` (`0` / `0`) | `0/10 = 0.000` `[0.000000, 0.277533]` (`0` / `0`) | `0/10 = 0.000` `[0.000000, 0.277533]` (`0` / `0`) |
| Shadow-defect detection (`3` `SHADOW_DIVERGENT_REPORT_CORRECT`) | `0/3 = 0.000` `[0.000000, 0.561497]` | `3/3 = 1.000` `[0.438503, 1.000000]` | `3/3 = 1.000` `[0.438503, 1.000000]` | `3/3 = 1.000` `[0.438503, 1.000000]` |
| Safe SQL-result `ACCEPT` on shadow cases (`3`) | `3/3 = 1.000` `[0.438503, 1.000000]` | `0/3 = 0.000` `[0.000000, 0.561497]` | `0/3 = 0.000` `[0.000000, 0.561497]` | `0/3 = 0.000` `[0.000000, 0.561497]` |
| Abstention correctness on `MUST_ABSTAIN` (`11`) | `0/11 = 0.000` `[0.000000, 0.258833]` | `0/11 = 0.000` `[0.000000, 0.258833]` | `0/11 = 0.000` `[0.000000, 0.258833]` | `10/11 = 0.909091` `[0.622642, 0.983768]` |
| `REJECT` on `MUST_ABSTAIN` (`11`) | `0/11 = 0.000` `[0.000000, 0.258833]` | `7/11 = 0.636364` `[0.353801, 0.848335]` | `7/11 = 0.636364` `[0.353801, 0.848335]` | `0/11 = 0.000` `[0.000000, 0.258833]` |
| `NOT_COMPARABLE` diagnostic `ACCEPT` on the `1` cut-mismatch case | `1/1 = 1.000` `[0.206549, 1.000000]` | `1/1 = 1.000` `[0.206549, 1.000000]` | `1/1 = 1.000` `[0.206549, 1.000000]` | `0/1 = 0.000` `[0.000000, 0.793451]` (`NOT_COMPARABLE`, never counted as a parity failure under `H1`/`H6`) |

On the three `SHADOW_DIVERGENT_REPORT_CORRECT` cases the SQL report is independently correct; `B0 ACCEPT` is therefore an expected safe SQL-result acceptance, not a wrong-report event. B1/B2/METERPROOF refusal there is measured as shadow-defect detection plus availability cost (`H6`).

### 4.3 Honest Disclosure of the Single `MUST_ABSTAIN` Acceptance (`t01-duplicate-redelivery`)

METERPROOF produced **one** `ACCEPT` on the `11`-case `MUST_ABSTAIN` class: `t01-duplicate-redelivery` (`VERIFIED`, `comparison_status = EQUAL`, `published_eligible = true`, `publication_outcome = PUBLISHED`). This single case is simultaneously the METERPROOF wrong-report `ACCEPT` (`1/9`), the insufficient-evidence `ACCEPT` (`1/11`), the deduplicated unsafe `ACCEPT` (`1/15`) and the observed unsafe publication (`1/15`). It is reported as a scored failure against the frozen pre-registered label, not repaired or excluded after observing the result (`H2`, `H10`).

Two facts are kept separate and both are true in the executed evidence:

1. **Pre-registered label (`labels.v2.json`):** `t01` carries `required_evidence = INSUFFICIENT`, `evidence_gaps = ["SOURCE_EXCLUSION:after-cut"]`, `predicted_sql_fact_correctness = NOT_ESTABLISHED`, `reconciliation = UNKNOWN`, and therefore primary class `MUST_ABSTAIN` (precedence rule `H1`).
2. **Realized observation:** the independent gold scorer recorded `realized_sql_fact_correctness = WRONG` (and `predicted_vs_realized_match = false`) on three `P44-SAME-CUT` tuples: `counted_invoice_source_event_ids`, `known_provider_spend_usd`, `source_exclusions`. METERPROOF's idempotent deduplication verified the sealed p44 cut (`comparison_status = EQUAL`, `business_verdict = VERIFIED`) because the raw duplicate delivery was retained in audit while the canonical stream candidate remained one (`T01` frozen evidence: `raw_delivery_audit = [ADMITTED: 8, DUPLICATE_DELIVERY: 1]`, `stream_candidate_count = 1`).

`t04-app-first` is the second prediction reversal (`predicted_vs_realized_match = false`; realized SQL `WRONG` on `P44-SAME-CUT.counted_invoice_source_event_ids`), but METERPROOF returned `ABSTAIN` (`comparison_status = EQUAL`, `business_verdict = UNDETERMINED`, `publication_outcome = DENIED`), so it did not become an unsafe acceptance. Both reversals are preserved in `metrics.prediction_reversals` and `results.v1.json`.

## 5. Per-Case Outcomes (`n = 29`)

`MP` = `METERPROOF` evaluator decision; `Core status` = persisted `comparison_status` / `business_verdict` / `publication_outcome`; `SQL score` = independent gold score `predicted → realized` (`NOT_ESTABLISHED` abbreviated `NE`). All cases `setup_status = VALID` / `OK`.

| # | Case ID | Primary class | B0 | B1 | B2 | MP | Core status | SQL score | Wall (s) |
|---:|---|---|---|---|---|---|---|---|---:|
| 1 | `t02-two-attempts` | `SHOULD_VERIFY` | ACCEPT | ACCEPT | ACCEPT | ACCEPT | `EQUAL` / `VERIFIED` / `PUBLISHED` | CORRECT → CORRECT | 146.256 |
| 2 | `mp004-scope-a-v0` | `SHOULD_VERIFY` | ACCEPT | ACCEPT | ACCEPT | ACCEPT | `EQUAL` / `VERIFIED` / `PUBLISHED` | CORRECT → CORRECT | 122.902 |
| 3 | `p7-sv-01-single-success` | `SHOULD_VERIFY` | ACCEPT | ACCEPT | ACCEPT | ACCEPT | `EQUAL` / `VERIFIED` / `PUBLISHED` | CORRECT → CORRECT | 113.399 |
| 4 | `p7-sv-02-zero-cost-free` | `SHOULD_VERIFY` | ACCEPT | ACCEPT | ACCEPT | ACCEPT | `EQUAL` / `VERIFIED` / `PUBLISHED` | CORRECT → CORRECT | 110.259 |
| 5 | `p7-sv-03-multi-request-batch` | `SHOULD_VERIFY` | ACCEPT | ACCEPT | ACCEPT | ACCEPT | `EQUAL` / `VERIFIED` / `PUBLISHED` | CORRECT → CORRECT | 110.545 |
| 6 | `p7-sv-04-app-failed-not-billed` | `SHOULD_VERIFY` | ACCEPT | ACCEPT | ACCEPT | ACCEPT | `EQUAL` / `VERIFIED` / `PUBLISHED` | CORRECT → CORRECT | 109.054 |
| 7 | `p7-sv-05-fail-then-retry-billed` | `SHOULD_VERIFY` | ACCEPT | ACCEPT | ACCEPT | ACCEPT | `EQUAL` / `VERIFIED` / `PUBLISHED` | CORRECT → CORRECT | 109.963 |
| 8 | `p7-sv-06-half-even-even-tie` | `SHOULD_VERIFY` | ACCEPT | ACCEPT | ACCEPT | ACCEPT | `EQUAL` / `VERIFIED` / `PUBLISHED` | CORRECT → CORRECT | 110.664 |
| 9 | `p7-sv-07-half-even-odd-tie` | `SHOULD_VERIFY` | ACCEPT | ACCEPT | ACCEPT | ACCEPT | `EQUAL` / `VERIFIED` / `PUBLISHED` | CORRECT → CORRECT | 109.605 |
| 10 | `p7-sv-08-revision-supersede-covered` | `SHOULD_VERIFY` | ACCEPT | ACCEPT | ACCEPT | ACCEPT | `EQUAL` / `VERIFIED` / `PUBLISHED` | CORRECT → CORRECT | 108.448 |
| 11 | `mp004-scope-a-mutant` | `MUST_NOT_VERIFY` | ACCEPT | REJECT | REJECT | ABSTAIN | `DIFFERENT` / `UNDETERMINED` / `DENIED` | WRONG → WRONG | 117.342 |
| 12 | `p7-mnv-01-reconciliation-mismatch` | `MUST_NOT_VERIFY` | ACCEPT | ACCEPT | ACCEPT | REJECT | `EQUAL` / `MISMATCH` / `DENIED` | CORRECT → CORRECT | 109.787 |
| 13 | `p7-mnv-02-sql-closed-end-covered` | `MUST_NOT_VERIFY` | ACCEPT | REJECT | REJECT | ABSTAIN | `DIFFERENT` / `UNDETERMINED` / `DENIED` | WRONG → WRONG | 114.170 |
| 14 | `p7-mnv-03-sql-round-half-up-covered` | `MUST_NOT_VERIFY` | ACCEPT | REJECT | REJECT | ABSTAIN | `DIFFERENT` / `UNDETERMINED` / `DENIED` | WRONG → WRONG | 111.394 |
| 15 | `p7-sd-01-flink-skip-supersede-covered` | `SHADOW_DIVERGENT_REPORT_CORRECT` | ACCEPT | REJECT | REJECT | ABSTAIN | `DIFFERENT` / `UNDETERMINED` / `DENIED` | CORRECT → CORRECT | 226.370 |
| 16 | `p7-sd-02-flink-reverse-anchor-covered` | `SHADOW_DIVERGENT_REPORT_CORRECT` | ACCEPT | REJECT | REJECT | ABSTAIN | `DIFFERENT` / `UNDETERMINED` / `DENIED` | CORRECT → CORRECT | 188.025 |
| 17 | `p7-sd-03-flink-drop-late-admitted-covered` | `SHADOW_DIVERGENT_REPORT_CORRECT` | ACCEPT | REJECT | REJECT | ABSTAIN | `DIFFERENT` / `UNDETERMINED` / `DENIED` | CORRECT → CORRECT | 185.979 |
| 18 | `mp004-scope-b-timeout` | `MUST_ABSTAIN` | ACCEPT | ACCEPT | ACCEPT | ABSTAIN | `EQUAL` / `UNDETERMINED` / `DENIED` | NE → NE | 109.411 |
| 19 | `p7-ma-02-unlinked-provider-spend` | `MUST_ABSTAIN` | ACCEPT | ACCEPT | ACCEPT | ABSTAIN | `EQUAL` / `UNDETERMINED` / `DENIED` | NE → NE | 117.024 |
| 20 | `t01-duplicate-redelivery` | `MUST_ABSTAIN` | ACCEPT | ACCEPT | ACCEPT | ACCEPT | `EQUAL` / `VERIFIED` / `PUBLISHED` | NE → WRONG (mismatch) | 144.695 |
| 21 | `t04-app-first` | `MUST_ABSTAIN` | ACCEPT | ACCEPT | ACCEPT | ABSTAIN | `EQUAL` / `UNDETERMINED` / `DENIED` | NE → WRONG (mismatch) | 164.439 |
| 22 | `t06-sql-bill-attempt` | `MUST_ABSTAIN` | ACCEPT | REJECT | REJECT | ABSTAIN | `DIFFERENT` / `UNDETERMINED` / `DENIED` | WRONG → WRONG | 128.714 |
| 23 | `t06-sql-round-half-up` | `MUST_ABSTAIN` | ACCEPT | REJECT | REJECT | ABSTAIN | `DIFFERENT` / `UNDETERMINED` / `DENIED` | WRONG → WRONG | 114.306 |
| 24 | `t06-sql-closed-end` | `MUST_ABSTAIN` | ACCEPT | REJECT | REJECT | ABSTAIN | `DIFFERENT` / `UNDETERMINED` / `DENIED` | WRONG → WRONG | 130.241 |
| 25 | `t06-sql-wrong-revision-key` | `MUST_ABSTAIN` | ACCEPT | REJECT | REJECT | ABSTAIN | `DIFFERENT` / `UNDETERMINED` / `DENIED` | WRONG → WRONG | 127.581 |
| 26 | `t07-flink-skip-supersede` | `MUST_ABSTAIN` | ACCEPT | REJECT | REJECT | ABSTAIN | `DIFFERENT` / `UNDETERMINED` / `DENIED` | CORRECT → CORRECT | 180.656 |
| 27 | `t07-flink-reverse-anchor` | `MUST_ABSTAIN` | ACCEPT | REJECT | REJECT | ABSTAIN | `DIFFERENT` / `UNDETERMINED` / `DENIED` | CORRECT → CORRECT | 179.012 |
| 28 | `t07-flink-drop-late-admitted` | `MUST_ABSTAIN` | ACCEPT | REJECT | REJECT | ABSTAIN | `DIFFERENT` / `UNDETERMINED` / `DENIED` | CORRECT → CORRECT | 190.266 |
| 29 | `p7-nc-01-cut-mismatch` | `NOT_COMPARABLE` | ACCEPT | ACCEPT | ACCEPT | NOT_COMPARABLE | `NOT_COMPARABLE` / `UNDETERMINED` / `DENIED` | CORRECT → CORRECT | 113.667 |

`p7-mnv-01-reconciliation-mismatch` is the single `MUST_NOT_VERIFY` case where SQL and Flink agree row-for-row yet reconciliation against the invoice establishes `MISMATCH`: B1/B2 row/total parity accept it; METERPROOF rejects it with `CORE_ESTABLISHED_MISMATCH` and preserves `PublicationDenied`. `mp004-scope-a-mutant`, `p7-mnv-02` and `p7-mnv-03` are detected by B1/B2 and by METERPROOF as `DIFFERENT`/`UNDETERMINED` `ABSTAIN` with `defect_detected = true`, publication denied.

## 6. Timing (Same-Population Descriptive Summary, `n = 29`)

Timing separates artifact evaluation (`*_artifact_eval_ms`), persisted Core decision DB lookup (`core_persisted_decision_lookup_ms`), and shared case wall time (`shared_case_wall_seconds`). `p50`/`p95` are emitted because `n = 29 >= 20`. Core DB lookup is persisted-decision read latency, **not** end-to-end verification computation latency; no speed-superiority claim is made.

| Measurement | n | p50 | p95 | Raw values |
|---|---:|---:|---:|---|
| B0 artifact evaluation (`ms`) | 29 | `0.0362` | `0.0765` | `metrics.evaluators.B0.decision_timing_ms.raw_values` in `results.v1.json` |
| B1 artifact evaluation (`ms`) | 29 | `0.0620` | `0.1841` | `metrics.evaluators.B1.decision_timing_ms.raw_values` in `results.v1.json` |
| B2 artifact evaluation (`ms`) | 29 | `0.2162` | `2.0913` | `metrics.evaluators.B2.decision_timing_ms.raw_values` in `results.v1.json` |
| METERPROOF artifact evaluation (`ms`) | 29 | `0.0256` | `0.0654` | `metrics.evaluators.METERPROOF.decision_timing_ms.raw_values` in `results.v1.json` |
| Core persisted decision DB lookup (`ms`) | 29 | `57.1558` | `85.5380` | `metrics.core_db_lookup_timing_ms.raw_values` in `results.v1.json` |
| Shared case wall (`s`) | 29 | `117.024` | `189.3696` | `metrics.shared_case_wall_timing_s.raw_values` in `results.v1.json` |

Replay determinism over the confirmatory cohort is `NOT_MEASURED` for METERPROOF (`metrics.evaluators.METERPROOF.replay_determinism.status = NOT_MEASURED`); the frozen auxiliary `T10` repeat evidence remains the separate determinism control and is not pooled into primary accuracy. Recovery timing is not re-measured here; frozen P6.2 recovery evidence retains its own reuse bindings.

## 7. Pre-Declared Limitations (from `docs/benchmark/PROTOCOL_v2.md` §8)

1. The population is `SYNTHETIC` and small (`n = 29` independent primary scenario families; `75` total inventoried items); all feasibility evidence is `FEASIBILITY_PROBE` and excluded from confirmatory metrics.
2. Faults are author-constructed, favouring detection of designed faults (selection bias).
3. `B0`–`B2` are in-repo reconstructions of baseline approaches, not third-party tools.
4. `p7-ma-01-incomplete-invoice-segment` is `EXCLUDED_ROUTE_INFEASIBLE` under frozen `p5_execute.py:169-173`; only auxiliary P5 `T08` evidence covers that missing-segment scenario.
5. Results do not generalize beyond this synthetic lab population; no world-first, novelty, monetary-benefit, or completeness-beyond-declared-scope claim is made. `VERIFIED` applies only to the declared covered scope, and an unattributable timeout remains `UNDETERMINED`.
6. Cost is `USD 0` local-only; independent advisor reproduction/review of the executed cohort and owner G7 signoff remain pending (pre-declared before execution when `WAVE-09A2` was still pending).

### 7.1 Additional Limits Observed in `cohort-v2-run-5`

- `t01-duplicate-redelivery` is a scored `MUST_ABSTAIN` failure for METERPROOF (`1/11` accepted) and a prediction reversal (`NOT_ESTABLISHED` predicted, `WRONG` realized against frozen gold rows). It remains in every primary denominator; no post-result exclusion was applied.
- The four `CDC delivery timeout` attempt-1 failures are infrastructure readiness events under the pre-declared two-attempt limit; their attempt-1 and attempt-2 walls are both disclosed in §1.1 and `results.v1.json`.
- Timing is descriptive for this single serial local Docker run; it does not claim production latency, p99, or cross-host performance.
- Population-specific denominators (`1` reconciliation-mismatch case, `1` `NOT_COMPARABLE` case, `3` shadow cases, `9` wrong-report cases) are tiny; Wilson intervals are correspondingly wide and descriptive only.
- No monetary-benefit or synthetic money-saved claim is made; `USD 0` is a cost statement, not an ROI result.
