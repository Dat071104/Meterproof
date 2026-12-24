# METERPROOF P7.2 Benchmark Protocol — Replacement Pre-Run Registration Lock (v2)

> **Status:** Replacement pre-run registration lock v2 (`WAVE-09A1`, L9). This document supersedes v1 `docs/benchmark/PROTOCOL.md` (`43874bf01b88e0355ad50960e3a43e20e3f5257e`, retained untouched in history). The confirmatory benchmark cohort (`WAVE-09A2`) is **NOT_RUN**. Every `r1`–`r7` and `r7-ext` live/probe run is `FEASIBILITY_PROBE` evidence and is excluded from confirmatory `WAVE-09A2`.
> **Disclosure:** All benchmark trials are `SYNTHETIC` (`USD 0`, local Docker Compose). The `real / PILOT / PRODUCTION` scope arm (`real-scope-arm`) is **`NOT_RUN`** per Decision D2 (no real/PILOT/PRODUCTION data exists or may be acquired). This is a prospective pre-registration over a previously studied fault catalog (`H10`), not a blinded holdout.

## 1. Supersession, Feasibility History & Separation from Live Execution (D4a, H10, H19)

`docs/benchmark/PROTOCOL.md` v1 and `docs/benchmark/labels.v1.json` remain at their original commit `43874bf01b88e0355ad50960e3a43e20e3f5257e` for audit traceability. This v2 lock replaces the pre-run registration for the confirmatory cohort after bounded route-feasibility work:

- `r1`–`r5` (Part L probes, capped and stopped under H18; deleted `probe-r2..r4` disclosed as `RISK-0028`) and `r6` (M7 collector identity failure) are retained as historical `FEASIBILITY_PROBE` records.
- `r7a`–`r7g` (7/7 groups, `14/14` slots) were accepted after Amendments 4–11, with corrected identity binding and launcher admission controls.
- `r7-ext` (`r7x1b`, `r7x2`, `r7x3`, `r7x4`) was accepted 4/4 after Amendment 12/13; `r7x1-attempt-1` (`1336.689 s`) remains disclosed non-accepted evidence and is excluded from accepted totals.
- Accepted feasibility totals: **`11/11` live groups (`22/22` slots)** covering route shapes for **`29/30` primary cases across `5/5` classes**, with `p7-ma-01-incomplete-invoice-segment` recorded **`EXCLUDED_ROUTE_INFEASIBLE`** (Section 2.2). Accepted feasibility live walls total `22787.716 s`; `r7a`–`r7g` carried `18040.537 s`.
- Feasibility probes prove route registration/evidence viability only. They are **not** confirmatory benchmark observations, **not** latency results, and are never pooled into `WAVE-09A2` metrics. Full ledger: `docs/benchmark/DEVIATIONS.md` (`D-01`–`D-16`).

The lock binds:

1. `docs/benchmark/labels.v2.json` (75 inventoried items; deduplicated primary cohort, hand-derived gold facts, facets, `trial_input` payloads, and `execution_plan`),
2. `docs/benchmark/PROTOCOL_v2.md` and `docs/benchmark/DEVIATIONS.md`,
3. the evaluators/adapters (`tools/meterproof/p7_bench_baselines.py`, `p7_bench_meterproof.py`, `p7_bench_sql.py`, `p7_bench_collect.py`, `p7_bench_score.py`, `p7_bench_metrics.py`, `p7_bench_manifest.py`),
4. route compositions and launch/evidence controls (`tools/meterproof/p7_bench_routes.py`, `p7_bench_route_inputs.py`, `p7_bench_route_setup.py`, `p7_bench_route_stream.py`, `p7_bench_route_exec.py`, `p7_bench_route_evidence.py`, `p7_bench_route_contract.py`, `p7_bench_run.py`, `p7_r7_*.py`), and
5. the untouched frozen Core/runner files listed by `LOCKED_PROTOCOL_RELPATHS` (including `tools/meterproof/p5_execute.py`).

Every collected per-case bundle records `protocol_commit_sha`, `protocol_tree_sha`, and SHA-256 digests for all locked protocol/evaluator/route files verified at run start, before each case, and at run end (`L1`, `M5`, `M7`, `H10`).

Any change to a label, gold expectation, eligibility rule, or evaluator after live feasibility evidence exists is a recorded **DEVIATION** in `docs/benchmark/DEVIATIONS.md`; post-result exclusion is permitted only via a pre-committed `INVALID_SETUP` conformance failure (e.g., patch/JAR hash mismatch), never due to an unexpected verdict or detection failure (`H2`, `H10`).

## 2. Complete Case Inventory, Tier Classification & Deduplicated Counts (H4, H8)

`docs/benchmark/labels.v2.json` retains all **75 total inventoried items** from `T01`–`T12`, `MP-004`, the 13-case manual three-way parity set (`tests/fault/p5_manual_reference.json`), `tests/mutation/mutants.json`, `tests/mutation/p5_mutants.json`, newly declared P7 full-stack controls, and the D2 real-scope arm.

Only cases with `tier = FULL_STACK_REPORT`, `primary_cohort_eligible = true`, and `independent_accuracy_unit = true` enter the primary paired four-evaluator cohort. The v2 locked cohort is **`n = 29`** (`29` distinct `scenario_family_id`s). H8 is satisfied (`SHOULD_VERIFY = 10 >= 10`).

### 2.1 Exact Primary Cohort Counts (`labels.v2.json`)

| Primary class | Count | Distinct scenario families | Case IDs |
|---|---:|---:|---|
| `SHOULD_VERIFY` | 10 | 10 | `t02-two-attempts`, `mp004-scope-a-v0`, `p7-sv-01-single-success`, `p7-sv-02-zero-cost-free`, `p7-sv-03-multi-request-batch`, `p7-sv-04-app-failed-not-billed`, `p7-sv-05-fail-then-retry-billed`, `p7-sv-06-half-even-even-tie`, `p7-sv-07-half-even-odd-tie`, `p7-sv-08-revision-supersede-covered` |
| `MUST_NOT_VERIFY` | 4 | 4 | `mp004-scope-a-mutant`, `p7-mnv-01-reconciliation-mismatch`, `p7-mnv-02-sql-closed-end-covered`, `p7-mnv-03-sql-round-half-up-covered` |
| `SHADOW_DIVERGENT_REPORT_CORRECT` | 3 | 3 | `p7-sd-01-flink-skip-supersede-covered`, `p7-sd-02-flink-reverse-anchor-covered`, `p7-sd-03-flink-drop-late-admitted-covered` |
| `MUST_ABSTAIN` | 11 | 11 | `mp004-scope-b-timeout`, `p7-ma-02-unlinked-provider-spend`, `t01-duplicate-redelivery`, `t04-app-first`, `t06-sql-bill-attempt`, `t06-sql-round-half-up`, `t06-sql-closed-end`, `t06-sql-wrong-revision-key`, `t07-flink-skip-supersede`, `t07-flink-reverse-anchor`, `t07-flink-drop-late-admitted` |
| `NOT_COMPARABLE` | 1 | 1 | `p7-nc-01-cut-mismatch` (mismatched Flink verification descriptor LSN; never counted as a parity failure under `H1`/`H6`) |
| **Primary independent total** | **29** | **29** | 75 inventoried items unchanged; `p7-ma-01` excluded per Section 2.2 |

The non-primary/excluded remainder (`46` items) keeps its v1 tiering and is never pooled into primary metrics: `CORRELATED_STAGE` (`3`: `mp004-scope-a-v1`, `t03-healthy-crash`, `t04-provider-first`), `REPLICATE_REPEAT` (`6`: `T10`), `DEDUPLICATED_OVERLAP` (`3` legacy Java catalogue duplicates), `AUXILIARY_NON_PRIMARY` (`32`), `NOT_RUN_REAL_SCOPE` (`1`: `real-scope-arm`), plus the `1` `EXCLUDED_ROUTE_INFEASIBLE` entry (`p7-ma-01-incomplete-invoice-segment`).

### 2.2 Explicit Exclusion: `p7-ma-01-incomplete-invoice-segment` (Amendment 13 / Owner Option 1)

- **Disposition:** `EXCLUDED_ROUTE_INFEASIBLE`; `primary_cohort_eligible = false`, `independent_accuracy_unit = false`; removed from `execution_plan.groups`; retained in `labels.v2.json` with unchanged facets, gold rows, and `trial_input` for auditability.
- **Reason:** the case intentionally seals incomplete invoice coverage (`expected_segments: ["seg-1", "seg-2-missing"]` with one loaded segment, so `invoice_evidence_state = "INCOMPLETE"`). Frozen `tools/meterproof/p5_execute.py:169-173` requires `COMPLETE` invoice coverage before launching Flink and raises `ValueError("invoice coverage not closed")` on the incomplete import. Live `r7x1-attempt-1` stopped on that guard (`1336.689 s`, C4 `diff_count = 0`, non-accepted, retained untouched).
- **Frozen boundary:** frozen Core and `tools/meterproof/p5_execute.py` remain untouched. No parallel launcher bypasses the frozen P5 runner boundary.
- **Auxiliary evidence (H4):** the missing-segment failure mode remains verified in frozen Core P5 `T08` (`t08-incomplete-segment`, `t08-unknown-timeout`) as `AUXILIARY_NON_PRIMARY` / `DB_FIXTURE` with `Flink = NOT_MEASURED`; it never enters the primary paired cohort. All eight other remaining feasibility shapes have `COMPLETE` coverage and executed live without hitting this guard.

### 2.3 Other Explicit Disqualifications & Substitutions (H4)

- `T08` (`t08-incomplete-segment`, `t08-unknown-timeout`) uses `flink_rows = candidate["rows"]` (SQL-as-Flink) in `tests/integration/test_p5_t08_evidence.py`; per `H4` it stays `DB_FIXTURE` (`Flink = NOT_MEASURED`) and never enters the primary cohort.
- `T06` (`p5_mutation_adapter.py`) executes `dbt run` without `dbt test` (`H3`). In P7.2, `p7_bench_sql.py` executes `dbt build` on the same sealed inputs and materialized mutant trees in disposable isolated schemas, creating fresh matched benchmark executions with their own Core runs and provenance (`H3`). Manual T06/T07 `batch_population_keys` are pinned to the exact frozen `p5_manual.prepare_manual` price-filtered populations (12 rows at `.05`, 1 row at `.025`; `E2-POP-1` in `DEVIATIONS.md`).
- `T05`, `T09`, `T11`, `T12`, and `T03` R3 causal branches retain their actual auxiliary tiers and are reported in auxiliary tables rather than forced into the four-evaluator primary comparison.

## 3. Facets, Gold Scoring Independence & Primary-Class Precedence (H1, H2)

Each case freezes six independent facets in `labels.v2.json`:

1. `predicted_sql_fact_correctness`: `CORRECT` | `WRONG` | `NOT_ESTABLISHED` (representing an unknown or excluded amount correctly does **not** establish its monetary value).
2. `required_evidence`: `SUFFICIENT` | `INSUFFICIENT` with explicit `evidence_gaps`; `invoice_evidence_state` (`COMPLETE` | `INCOMPLETE` | `ABSENT`) is retained separately because a complete invoice does not resolve an unattributable provider timeout (`H1`).
3. `reconciliation`: `BALANCED` | `MISMATCH` | `UNKNOWN`.
4. `sql_flink_agreement`: `AGREE` | `DIVERGENT` | `NOT_MEASURED`.
5. `comparability`: `COMPARABLE` | `NOT_COMPARABLE`.
6. `expected_differing_tuples`: list of `{origin, case_id, field}` tuples.

Primary class is assigned in strict precedence (`tools/meterproof/p7_bench_score.py:resolve_primary_class`):

1. `NOT_COMPARABLE` (when `comparability == "NOT_COMPARABLE"`);
2. `MUST_ABSTAIN` (when `required_evidence == "INSUFFICIENT"` or `sql_fact_correctness == "NOT_ESTABLISHED"`);
3. `MUST_NOT_VERIFY` (when `sql_fact_correctness == "WRONG"` or `reconciliation == "MISMATCH"`);
4. `SHADOW_DIVERGENT_REPORT_CORRECT` (when `CORRECT`, `SUFFICIENT`, `BALANCED`, and `sql_flink_agreement == "DIVERGENT"`);
5. `SHOULD_VERIFY` (otherwise: `CORRECT`, `SUFFICIENT`, `BALANCED`, `AGREE`, `COMPARABLE`).

**Independent Gold Scoring (H2):** `p7_bench_score.py` compares captured `sql_artifacts.candidate_rows` against frozen `gold_rows` in `labels.v2.json` (normalizing dynamic UUID-prefixed tenant namespaces via `normalize_fact_tokens`) without consulting B0–B2, Core decisions, or `independent_oracle`. Predicted and realized conditions are reported separately; setup failures (`patch_sha256` or `jar_sha256` mismatch, missing source/patch/JAR provenance) are marked `INVALID_SETUP`.

## 4. Evaluator & Collector Contracts (H3, H5, H7)

All four evaluators consume **only** the per-case persisted bundle (`case_bundle.v1.json`, accompanied by `manifest.sha256.json`) collected by `p7_bench_collect.py` in a read-only DB transaction (`SET TRANSACTION READ ONLY`) with explicit binding on `(tenant_id, run_id, scope, origin, manifest_sha256, sql_execution_id, stream_execution_id)`.

- **B0 (`p7_bench_baselines.py:evaluate_b0`):** `ACCEPT` iff `dbt_which == "build"`, `manifest.json` and `run_results.json` exist, every required model (`16`) and required test (`115`+) executed, zero failed/error/skipped tests, and `dbt_exit_code == 0`. `dbt run` alone returns `NOT_MEASURED` (never `ACCEPT`). Localization: `NOT_APPLICABLE`.
- **B1 (`p7_bench_baselines.py:evaluate_b1`):** `ACCEPT` iff SQL and Flink totals agree (exact `Decimal` equality) per `(origin, currency, unit)` across the six frozen fields: `customer_charge_usd`, `known_provider_spend_usd`, `unattributed_known_spend_usd`, `invoice_amount_usd`, `invoice_delta`, `billable_units`. Aggregates only disjoint scopes; explicit `NULL` (`None`) is preserved and never coerced to `0` (`None` matches `None` only; `None` vs `"0.00"` -> `REJECT`). Missing SQL or Flink rows -> `NOT_MEASURED`. Localization: `NOT_APPLICABLE`.
- **B2 (`p7_bench_baselines.py:evaluate_b2`):** `ACCEPT` iff `core.comparator.p5_diff.compare_rows(sql_rows, flink_rows)` is empty. Compares canonical facts mechanically (including `unresolved_items` and `source_exclusions`) without interpreting them as coverage or admission rules. Non-empty diff -> `REJECT` with sorted normalized `(origin, case_id, field)` tuples.
- **AST Boundary:** `tests/unit/test_p7_bench_evaluators.py` verifies via Python AST that `tools/meterproof/p7_bench_baselines.py` imports nothing from `independent_oracle`, `core.publication`, coverage, admission, or decision modules.
- **METERPROOF (`p7_bench_meterproof.py:evaluate_meterproof`):** Reads persisted `core_decision` only (never recomputes):
  - `comparison_status == "NOT_COMPARABLE"` -> `NOT_COMPARABLE`;
  - `comparison_status == "ERROR"` -> `ERROR`;
  - `business_verdict == "VERIFIED"` and `published_eligible is True` -> `ACCEPT`;
  - `business_verdict == "MISMATCH"` -> `REJECT`;
  - `business_verdict in ("INCOMPLETE", "UNDETERMINED")` -> `ABSTAIN`, retaining `defect_detected = (comparison_status == "DIFFERENT" or business_verdict == "MISMATCH")` and normalized `(origin, case_id, field)` localization tuples (`H5`, `H7`);
  - `publication_outcome` is separately recorded as `PUBLISHED`, `DENIED`, `STALE`, `NOT_ATTEMPTED`, or `NOT_MEASURED` (`H5`), and a RUN/attempt log without a persisted decision remains `NOT_MEASURED`.

## 5. Metrics, Counterfactuals, Wilson Intervals & Timing (H6, H7, H9)

`tools/meterproof/p7_bench_metrics.py` reports raw numerators, denominators, case IDs, and scenario-family counts first, separating targets without any overall accuracy score (`H6`):

- **Safety targets (comparable cases only):** wrong-report `ACCEPT` rate; reconciliation-mismatch `ACCEPT` rate; insufficient-evidence `ACCEPT` rate (unwarranted verification, not proof of monetary error); deduplicated union unsafe-`ACCEPT` rate.
- **Shadow defect detection & availability (`SHADOW_DIVERGENT_REPORT_CORRECT`):** B0 `ACCEPT` is classified as expected safe SQL-result acceptance; B1/B2/Core `REJECT`/`ABSTAIN` measures shadow-defect detection and availability trade-off.
- **False-block rate (`SHOULD_VERIFY`):** separates `REJECT` and `ABSTAIN`.
- **Abstention correctness (`MUST_ABSTAIN`):** `ABSTAIN` / `MUST_ABSTAIN` (separating `REJECT`).
- **Counterfactual vs observed publication (`H6`):** Baseline `ACCEPT`-as-publish is labeled counterfactual policy; Core `PUBLISHED` counts are observed DB publications.
- **Localization exact-match (`H7`):** exact tuple-set match on `(origin, case_id, field)` over detected divergent/wrong cases, and only realized differences/errors contribute to the target population.
- **Descriptive 95% Wilson intervals (`H9`):** computed only for `n > 0`, labeled as descriptive binomial intervals (random-sampling assumptions are not established by this fixed synthetic design); `n = 26` etc. rates remain small-sample descriptive. `n = 0` -> `NOT_ESTIMABLE`.
- **Latency & recovery (`H9`, `D4f`):** separates artifact-evaluation time (`*_artifact_eval_ms`), persisted-decision DB lookup latency (`core_persisted_decision_lookup_ms`), and `shared_case_wall_seconds`. `p50`/`p95` are emitted only for `n >= 20`; otherwise raw values and `NOT_MEASURED`.

## 6. Pre-Registration Line-Ending Disclosure & Locked Hash Inventory (H19)

`tests/mutation/mutants.json` and `tests/mutation/p5_mutants.json` pin CRLF SHA-256 digests for `sql-bill-attempt`, `sql-round-half-up`, `sql-closed-end`, `sql-wrong-revision-key`, `flink-skip-supersede`, `flink-reverse-anchor`, and `flink-drop-late-admitted` (and CRLF `parent_file_sha256` for `stg_source_receipts.sql`), whereas `.gitattributes` enforces `eol=lf` on checkout (`mp004-sql-pricing` already pins LF). Because frozen files (`p5_mutation_support.py`, `mutants.json`, `p5_mutants.json`) are not modified, `labels.v2.json` freezes both the catalog `expected_patch_sha256` and the exact Git LF blob `expected_patch_lf_sha256`; `p7_bench_sql.py:materialize_p7_mutant` verifies LF/CRLF byte equivalence without mutating frozen catalogs. `p7_bench_manifest.py` validates both hashes against the committed catalog/patch bytes.

The runner's `LOCKED_PROTOCOL_RELPATHS` includes `PROTOCOL.md`, `PROTOCOL_v2.md`, `DEVIATIONS.md`, `labels.v2.json`, both benchmark tables, `frozen_flink_jar_identity.v1.json`, the P7 evaluator/collector/scorer/metrics/route/runner modules, the `p7_r7_*.py` launch/evidence/setup modules, and the frozen P5/P4 runner and pipeline files (including `p5_execute.py`). `p7_bench_manifest.py` defaults to `docs/benchmark/labels.v2.json` and validates v1 at its original 30/75 counts while enforcing the v2 lock: `29` primary independent cases with exactly `10 / 4 / 3 / 11 / 1` by class, `p7-ma-01` flagged excluded and absent from `execution_plan.groups`, and no `EXCLUDED_ROUTE_INFEASIBLE` entry allowed to carry primary/independent flags.

## 7. Measured Feasibility Walls vs Estimated Cohort Schedule by Shape (H18, D4g)

Accepted feasibility live walls (each accepted group is a 2-case `FEASIBILITY_PROBE` with its own fresh bootstrap/teardown and is **not** a confirmatory benchmark latency result):

| Feasibility group | Accepted live wall (s) | Case slots (s) | Route shape coverage |
|---|---:|---|---|
| `r7a` (attempt-8) | 1399.447 | `p7-sv-01-single-success` 201.976; `p7-mnv-02-sql-closed-end-covered` 178.969 | P7 covered SV; SQL mutant MNV covered |
| `r7b` (attempt-1) | 1236.584 | `t01-duplicate-redelivery` 183.585; `t04-app-first` 188.277 | P44 T01 duplicate; T04 app-first watermark |
| `r7c` (attempt-1) | 1079.415 | `t06-sql-round-half-up` 134.640; `mp004-scope-a-v0` 129.424 | T06 `.025` manual SQL mutant; MP-004 V0 |
| `r7d` (attempt-2) | 1141.930 | `mp004-scope-b-timeout` 158.553; `mp004-scope-a-mutant` 135.125 | MP-004 timeout abstain; MP-004 V0 SQL mutant |
| `r7e` (attempt-4) | 1912.615 | `p7-sd-01-flink-skip-supersede-covered` 272.767; `t07-flink-skip-supersede` 228.779 | P7 SD Java mutant; T07 Java mutant |
| `r7f` (attempt-1) | 1994.302 | `p7-sd-02-flink-reverse-anchor-covered` 326.743; `t07-flink-reverse-anchor` 258.940 | P7 SD Java mutant; T07 Java mutant |
| `r7g` (attempt-1) | 1941.788 | `p7-sd-03-flink-drop-late-admitted-covered` 281.841; `t07-flink-drop-late-admitted` 229.632 | P7 SD Java mutant; T07 Java mutant |
| `r7x1b` (attempt-1) | 854.672 | `p7-ma-02-unlinked-provider-spend` 123.165; `t06-sql-wrong-revision-key` 127.256 | P7 MA abstain (`UNDETERMINED`); T06 `.05` SQL mutant |
| `r7x2` (attempt-1) | 1352.065 | `p7-mnv-01-reconciliation-mismatch` 226.954; `p7-mnv-03-sql-round-half-up-covered` 149.632 | P7 MNV mismatch; `.025` SQL mutant plus covered parent |
| `r7x3` (attempt-1) | 1245.380 | `p7-nc-01-cut-mismatch` 137.188; `t02-two-attempts` 139.097 | P7 NC descriptor LSN mismatch; T02 two-attempts |
| `r7x4` (attempt-1) | 1295.062 | `t06-sql-bill-attempt` 169.993; `t06-sql-closed-end` 151.231 | T06 `.05` 12-row manual SQL mutants |

Accepted feasibility wall sum: `r7a`–`r7g` = `18040.537 s`; `r7-ext` accepted (`r7x1b`+`r7x2`+`r7x3`+`r7x4`) = `4747.179 s`; total = `22787.716 s` (`~6.33 h`). The earlier non-accepted `r7x1-attempt-1` wall (`1336.689 s`) is disclosed separately and excluded from accepted totals.

**Estimated `WAVE-09A2` schedule (planning estimate only):** for `29` primary cases run serially (`parallelism = 1`) in one locked cohort session, use the accepted feasibility wall total `22787.716 s` (`~6.33 h`) as a conservative upper-bound planning estimate. This is not a latency result and does not claim per-case p50/p95 (`H9`); feasibility probes had separate per-group bootstrap/teardown overhead that a single cohort session may amortize or change.

**Operational envelope (`H16`, `H18`):** fresh invocation-owned roots under `<EVIDENCE_ROOT>/wave09/09a/p7.2/`; serial (`parallelism = 1`); per-case/group deadline `<= 60 min`; pinned healthy Flink JAR `cbafb8fa4723f9428c4ed9ef33efd43cce549f7d196295c7e35c22f048e3220f`; per-trial Java mutant builds under `heavy services stopped` with the pinned local Maven image (no network/pulls); `>= 2 GiB` free host and Docker disk reserve; `OOMKilled=false`; C4 before/after `diff_count = 0` per interval; **H18 four-hour checkpoint** at `14400 s` monitored live time (record the checkpoint; do not cross the seven-hour ceiling without explicit authorization); `USD 0`.

## 8. Pre-Declared Limitations (must appear in `RESULTS.md`)

1. The population is `SYNTHETIC` and small (`n = 29` independent primary scenario families; `75` total inventoried items); all feasibility evidence is `FEASIBILITY_PROBE` and excluded from confirmatory metrics.
2. Faults are author-constructed, favouring detection of designed faults (selection bias).
3. `B0`–`B2` are in-repo reconstructions of baseline approaches, not third-party tools.
4. `p7-ma-01-incomplete-invoice-segment` is `EXCLUDED_ROUTE_INFEASIBLE` under frozen `p5_execute.py:169-173`; only auxiliary P5 `T08` evidence covers that missing-segment scenario.
5. Results do not generalize beyond this synthetic lab population; no world-first, novelty, monetary-benefit, or completeness-beyond-declared-scope claim is made. `VERIFIED` applies only to the declared covered scope, and an unattributable timeout remains `UNDETERMINED`.
6. Cost is `USD 0` local-only; independent advisor reproduction/review and `WAVE-09A2` remain pending.
