# METERPROOF P7.2 Benchmark Protocol — Prospective Replication Lock (v1)

> **Status:** Pre-registered prospective replication lock (`WAVE-09A1`, Phase 3a). Live cohort execution (`Phase 3b`) is **NOT_RUN** in this dispatch and awaits advisor protocol review (`WAVE-09A2`).
> **Disclosure:** All benchmark trials are `SYNTHETIC` (`USD 0`, local Docker Compose). The `real / PILOT / PRODUCTION` scope arm (`real-scope-arm`) is **`NOT_RUN`** per Decision D2 (no real/PILOT/PRODUCTION data exists or may be acquired). This is a prospective preregistration of replication analysis over a previously studied fault catalog (`H10`), not a blinded holdout.

## 1. Purpose & Separation from Live Execution (D4a, H10, H19)

This document, together with:

1. `docs/benchmark/labels.v1.json` (complete deduplicated case manifest, hand-derived gold facts, facet labels, and pre-registered `trial_input` payloads for new P7 full-stack controls),
2. the evaluators and adapters (`tools/meterproof/p7_bench_baselines.py`, `p7_bench_meterproof.py`, `p7_bench_sql.py`, `p7_bench_collect.py`, `p7_bench_score.py`, `p7_bench_metrics.py`, `p7_bench_manifest.py`), and
3. their offline unit & causal tests (`tests/unit/test_p7_bench_evaluators.py`, `tests/unit/test_p7_bench_protocol.py`),

forms the **PRE-REGISTRATION COMMIT** recorded prior to any Phase 3b live execution. Every collected per-case bundle records both the pre-registration `protocol_commit_sha` and `protocol_tree_sha`, and verifies evaluator/collector file SHA-256 digests at run start and run end.

Any change to a label, gold expectation, eligibility rule, or evaluator after any live result exists is a recorded **DEVIATION**: the benchmark must append the deviation without rewriting the original lock and publish results under both the original and revised definitions. Post-result exclusion is permitted only via a pre-committed `INVALID_SETUP` conformance failure (e.g., patch/JAR hash mismatch), never due to an unexpected verdict or detection failure (`H2`, `H10`).

## 2. Complete Case Inventory, Tier Classification & Deduplicated Counts (H4, H8)

Every named item from `T01`–`T12`, `MP-004`, the 13-case manual three-way parity set (`tests/fault/p5_manual_reference.json`), `tests/mutation/mutants.json`, `tests/mutation/p5_mutants.json`, newly declared P7 full-stack controls, and the D2 real-scope arm is inventoried in `docs/benchmark/labels.v1.json` (**75 total inventoried items**).

Only cases with independently executed SQL and Flink candidates **plus** a persisted Core P5 decision (`tier = FULL_STACK_REPORT`, `primary_cohort_eligible = true`) and marked as an independent scenario-family observation (`independent_accuracy_unit = true`) enter the **Primary Paired Four-Evaluator Cohort** (`n = 30`, 1:1 with `30` distinct `scenario_family_id`s).

### 2.1 Actual Manifest Counts (Pre-Registered in `labels.v1.json`)

| Cohort / Tier / Disposition | Count | Independent Scenario Families | Included in Primary Metrics? | Notes |
|---|---:|---:|---|---|
| **Primary: `SHOULD_VERIFY`** | **10** | **10** | Yes | `t02-two-attempts`, `mp004-scope-a-v0`, `p7-sv-01`..`p7-sv-08` (H8: 10 distinct covered balanced controls) |
| **Primary: `MUST_NOT_VERIFY`** | **4** | **4** | Yes | `mp004-scope-a-mutant` (wrong SQL), `p7-mnv-01` (established reconciliation `MISMATCH`), `p7-mnv-02` (`sql-closed-end` covered), `p7-mnv-03` (`sql-round-half-up` covered) |
| **Primary: `SHADOW_DIVERGENT_REPORT_CORRECT`** | **3** | **3** | Yes | `p7-sd-01` (`flink-skip-supersede` covered), `p7-sd-02` (`flink-reverse-anchor` covered), `p7-sd-03` (`flink-drop-late-admitted` covered) |
| **Primary: `MUST_ABSTAIN`** | **12** | **12** | Yes | `mp004-scope-b-timeout`, `p7-ma-01` (missing invoice segment), `p7-ma-02` (unlinked provider spend), `t01-duplicate-redelivery`, `t04-app-first`, `4` `T06` SQL mutants (via `p7_bench_sql` `dbt build`), `3` `T07` Java mutants |
| **Primary: `NOT_COMPARABLE`** | **1** | **1** | Yes (separate comparability target) | `p7-nc-01-cut-mismatch` (mismatched Flink descriptor LSN); never counted as a parity failure (`H1`/`H6`) |
| **Primary Total (`INCLUDED_PRIMARY`)** | **30** | **30** | **Yes** | Deduplicated 1:1 per scenario family |
| `CORRELATED_STAGE` (`FULL_STACK_REPORT` / `RECOVERY_CONTROL`) | 3 | 0 extra | No (stage/recovery tables only) | `mp004-scope-a-v1` (`SF-MP004-COVERED`), `t03-healthy-crash` (`SF-P44-SAME-CUT`), `t04-provider-first` (`SF-P44-TEMPORAL-ORDER`) |
| `REPLICATE_REPEAT` (`T10`) | 6 | 0 extra | No (replay determinism only) | `t10-sql-repeat-1..3`, `t10-flink-repeat-1..3` |
| `DEDUPLICATED_OVERLAP` (`mutants.json` Java) | 3 | 0 extra | No | Pre-`F-07B-1` Java duplicates of `T07` `p5_mutants.json` |
| `AUXILIARY_NON_PRIMARY` | 32 | — | No (auxiliary tables) | `T03` R3 causal (`2`), `T05` `LEGACY_SQL_ORACLE` (`3`), `T08` `DB_FIXTURE` SQL-as-Flink (`2`), `T09` CAS race (`2`), `T11` `META_VERIFIER` (`4`), `T12` `SECURITY` (`6`), `13` manual parent three-way parity cases (`METERPROOF = NOT_MEASURED`) |
| `NOT_RUN_REAL_SCOPE` | 1 | — | No (`NOT_RUN`) | `real-scope-arm` (`D2`: no real/PILOT/PRODUCTION data) |
| **Grand Total Inventoried** | **75** | — | — | Zero silent drops (`D4b`, `H4`, `H8`) |

### 2.2 Explicit Disqualifications & Substitutions (H4)

- `T08` (`t08-incomplete-segment`, `t08-unknown-timeout`) uses `flink_rows = candidate["rows"]` (SQL-as-Flink) in `tests/integration/test_p5_t08_evidence.py`. Per **H4**, it stays in `DB_FIXTURE` (`Flink = NOT_MEASURED`) and never enters the primary cohort. Separately preregistered P7 full-stack trials `p7-ma-01-incomplete-invoice-segment` and `p7-ma-02-unlinked-provider-spend` execute real SQL, real Flink, and real Core decisions calling frozen interfaces.
- `T06` (`p5_mutation_adapter.py`) executes `dbt run` without `dbt test` (`H3`). In P7.2, `p7_bench_sql.py` executes `dbt build` on the same sealed inputs and materialized mutant trees in disposable isolated schemas, creating fresh matched benchmark executions with their own Core runs and provenance (`H3`).
- `T05`, `T09`, `T11`, `T12`, and `T03` R3 causal branches retain their actual auxiliary tiers and are reported in auxiliary tables rather than forced into the four-evaluator primary comparison.

## 3. Facets, Gold Scoring Independence & Primary-Class Precedence (H1, H2)

Each case freezes six independent facets in `labels.v1.json`:

1. `predicted_sql_fact_correctness`: `CORRECT` | `WRONG` | `NOT_ESTABLISHED` (correctly representing an unknown or excluded amount does **not** establish its real monetary value).
2. `required_evidence`: `SUFFICIENT` | `INSUFFICIENT` with explicit `evidence_gaps` (e.g., `UNKNOWN_PROVIDER_OUTCOME:no_generation_id`, `INVOICE_MISSING_SEGMENT:seg-2-missing`, `SOURCE_EXCLUSION:after-cut`, `ABSENT_INVOICE_COVERAGE`). `invoice_evidence_state` (`COMPLETE` | `INCOMPLETE` | `ABSENT`) is retained separately because a complete invoice does not resolve an unattributable provider timeout (`H1`).
3. `reconciliation`: `BALANCED` | `MISMATCH` | `UNKNOWN`.
4. `sql_flink_agreement`: `AGREE` | `DIVERGENT` | `NOT_MEASURED`.
5. `comparability`: `COMPARABLE` | `NOT_COMPARABLE`.
6. `expected_differing_tuples`: list of `{origin, case_id, field}` tuples.

Primary class is assigned in strict precedence (`tools/meterproof/p7_bench_score.py:resolve_primary_class`):

1. `NOT_COMPARABLE` (when `comparability == "NOT_COMPARABLE"`)
2. `MUST_ABSTAIN` (when `required_evidence == "INSUFFICIENT"` or `sql_fact_correctness == "NOT_ESTABLISHED"`)
3. `MUST_NOT_VERIFY` (when `sql_fact_correctness == "WRONG"` or `reconciliation == "MISMATCH"`)
4. `SHADOW_DIVERGENT_REPORT_CORRECT` (when `CORRECT`, `SUFFICIENT`, `BALANCED`, and `sql_flink_agreement == "DIVERGENT"`)
5. `SHOULD_VERIFY` (otherwise: `CORRECT`, `SUFFICIENT`, `BALANCED`, `AGREE`, `COMPARABLE`)

**Independent Gold Scoring (H2):** `p7_bench_score.py` compares captured `sql_artifacts.candidate_rows` against frozen `gold_rows` in `labels.v1.json` (normalizing dynamic UUID-prefixed tenant namespaces via `normalize_fact_tokens`) without consulting B0–B2, Core decisions, or `independent_oracle`. Predicted and realized conditions are reported separately; setup failures (`patch_sha256` or `jar_sha256` mismatch) are marked `INVALID_SETUP`.

## 4. Evaluator & Collector Contracts (H3, H5, H7)

All four evaluators consume **only** the per-case persisted bundle (`case_bundle.v1.json`, accompanied by `manifest.sha256.json`) collected by `p7_bench_collect.py` in a read-only DB transaction (`SET TRANSACTION READ ONLY`) with explicit binding on `(tenant_id, run_id, scope, origin, manifest_sha256, sql_execution_id, stream_execution_id)`.

- **B0 (`p7_bench_baselines.py:evaluate_b0`):** `ACCEPT` iff `dbt_which == "build"`, `manifest.json` and `run_results.json` exist, every required model (`16`) and required test (`115`+) executed, zero failed/error/skipped tests, and `dbt_exit_code == 0`. `dbt run` alone returns `NOT_MEASURED` (never `ACCEPT`). Localization: `NOT_APPLICABLE`.
- **B1 (`p7_bench_baselines.py:evaluate_b1`):** `ACCEPT` iff SQL and Flink totals agree (exact `Decimal` equality) per `(origin, currency, unit)` across the six frozen fields: `customer_charge_usd`, `known_provider_spend_usd`, `unattributed_known_spend_usd`, `invoice_amount_usd`, `invoice_delta`, `billable_units`. Aggregates only disjoint scopes; explicit `NULL` (`None`) is preserved and never coerced to `0` (`None` matches `None` only; `None` vs `"0.00"` -> `REJECT`). Missing SQL or Flink rows -> `NOT_MEASURED`. Localization: `NOT_APPLICABLE`.
- **B2 (`p7_bench_baselines.py:evaluate_b2`):** `ACCEPT` iff `core.comparator.p5_diff.compare_rows(sql_rows, flink_rows)` is empty. Compares canonical facts mechanically (including `unresolved_items` and `source_exclusions`) without interpreting them as coverage or admission rules. Non-empty diff -> `REJECT` with sorted normalized `(origin, case_id, field)` tuples.
- **AST Boundary:** `test_p7_bench_evaluators.py` verifies via Python AST that `tools/meterproof/p7_bench_baselines.py` imports nothing from `independent_oracle`, `core.publication`, coverage, admission, or decision modules.
- **METERPROOF (`p7_bench_meterproof.py:evaluate_meterproof`):** Reads persisted `core_decision` only (never recomputes):
  - `comparison_status == "NOT_COMPARABLE"` -> `NOT_COMPARABLE`
  - `comparison_status == "ERROR"` -> `ERROR`
  - `business_verdict == "VERIFIED"` and `published_eligible is True` -> `ACCEPT`
  - `business_verdict == "MISMATCH"` -> `REJECT`
  - `business_verdict in ("INCOMPLETE", "UNDETERMINED")` -> `ABSTAIN`, retaining `defect_detected = (comparison_status == "DIFFERENT" or business_verdict == "MISMATCH")` and normalized `(origin, case_id, field)` localization tuples (`H5`, `H7`).
  - `publication_outcome` is separately recorded as `PUBLISHED`, `DENIED`, `STALE`, `NOT_ATTEMPTED`, or `NOT_MEASURED` (`H5`).

## 5. Metrics, Counterfactuals, Wilson Intervals & Timing (H6, H7, H9)

`tools/meterproof/p7_bench_metrics.py` reports raw numerators, denominators, case IDs, and scenario-family counts first, separating targets without any overall accuracy score (`H6`):

- **Safety targets (comparable cases only):**
  1. Wrong-report `ACCEPT` rate (`ACCEPT` / established-wrong comparable cases);
  2. Reconciliation-mismatch `ACCEPT` rate (`ACCEPT` / established reconciliation `MISMATCH` comparable cases);
  3. Insufficient-evidence `ACCEPT` rate (unwarranted verification; not proof of monetary error);
  4. Deduplicated union unsafe-`ACCEPT` rate.
- **Shadow defect detection & availability (`SHADOW_DIVERGENT_REPORT_CORRECT`):** B0 `ACCEPT` is classified as expected safe SQL-result acceptance; B1/B2/Core `REJECT`/`ABSTAIN` measures shadow-defect detection and availability trade-off.
- **False-block rate (`SHOULD_VERIFY`):** separates `REJECT` and `ABSTAIN`.
- **Abstention correctness (`MUST_ABSTAIN`):** `ABSTAIN` / `MUST_ABSTAIN` (separating `REJECT`).
- **Counterfactual vs Observed publication (`H6`):** Baseline `ACCEPT`-as-publish is explicitly labeled counterfactual policy; Core `PUBLISHED` counts are observed DB publications.
- **Localization exact-match (`H7`):** Exact tuple-set match on `(origin, case_id, field)` over detected divergent/wrong cases (including Core `DIFFERENT + ABSTAIN`). `B0` and `B1` are `NOT_APPLICABLE`.
- **Descriptive 95% Wilson intervals (`H9`):** Computed only for `n > 0`, labeled as descriptive binomial intervals (random-sampling assumptions are not established by this fixed synthetic design). `n = 0` -> `NOT_ESTIMABLE`.
- **Latency & Recovery (`H9`, `D4f`):** Separates artifact evaluation time (`*_artifact_eval_ms`), persisted-decision DB lookup latency (`core_persisted_decision_lookup_ms`), and `shared_case_wall_seconds`. `p50`/`p95` are emitted only for `n >= 20`; otherwise raw values and `NOT_MEASURED`. Recovery timing uses Phase 3b `T03` trials if start/stop barriers conform to WAVE-08 G17, else cites P6.2 trials with compatibility binding.

## 6. Pre-Registration Line-Ending Disclosure (Artifact Feasibility, H19)

An offline manifest check (`p7_bench_manifest.py`) established before lock that `tests/mutation/mutants.json` and `tests/mutation/p5_mutants.json` pin CRLF SHA-256 digests for `sql-bill-attempt`, `sql-round-half-up`, `sql-closed-end`, `sql-wrong-revision-key`, `flink-skip-supersede`, `flink-reverse-anchor`, and `flink-drop-late-admitted` (as well as CRLF `parent_file_sha256` for `stg_source_receipts.sql`), whereas `.gitattributes` enforces `eol=lf` on checkout (`mp004-sql-pricing` already pins LF). Because frozen files (`p5_mutation_support.py`, `mutants.json`, `p5_mutants.json`) may not be modified, `labels.v1.json` freezes **both** the catalog `expected_patch_sha256` and the exact Git LF blob `expected_patch_lf_sha256`, and `tools/meterproof/p7_bench_sql.py:materialize_p7_mutant` verifies LF/CRLF byte equivalence cleanly without mutating frozen catalogs.

## 7. Run Order, Resource Limits & Pre-Declared Limitations (H18, D4g)

- **Execution order (09A2):** Serial (`parallelism = 1`), full Compose profile (`compose.yaml --profile full`), healthy Flink JAR `cbafb8fa4723f9428c4ed9ef33efd43cce549f7d196295c7e35c22f048e3220f` (with per-trial mutant JAR builds under `heavy services stopped` per H18), all roots under `<EVIDENCE_ROOT>/wave09/09a/p7.2/` with H16 env exports and per-interval C4 `finally` brackets (`p7_integrity.py`). Max 4 monitored hours per benchmark session; 60 min per live group; 10 min per build; >= 2 GiB free disk reserve.
- **Limitations (must appear in `RESULTS.md`):**
  1. The population is `SYNTHETIC` and small (`n = 30` independent primary scenario families);
  2. Faults are author-constructed, favouring detection of designed faults (selection bias);
  3. `B0`–`B2` are in-repo reconstructions of baseline approaches, not third-party tools;
  4. Results do not generalize beyond this population; no world-first, novelty, savings, or global-completeness claim is made.
