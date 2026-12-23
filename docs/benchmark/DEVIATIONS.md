# METERPROOF P7.2 Pre-Registration Deviation Ledger (v1 → v2 Replacement Lock)

Status: **APPEND-ONLY RECORD for L9 replacement pre-run lock v2** (`WAVE-09A1`). The v1 lock (`docs/benchmark/PROTOCOL.md`, `docs/benchmark/labels.v1.json`) remains untouched in Git history at `43874bf01b88e0355ad50960e3a43e20e3f5257e`. Every entry below is disclosed before confirmatory `WAVE-09A2` execution; no confirmatory P7.2 benchmark result exists yet.

## Ledger Summary

| ID | Topic | Phase / Authority | Effect on v2 lock |
|---|---|---|---|
| `D-01` | `E2-POP-1` derived `batch_population_keys` mismatch | Amendment 3, commit `103c9a6` | Seven T06/T07 derived fields corrected to exact frozen populations; gold/classes unchanged; `RISK-0030` closed |
| `D-02` | v1 → v2 replacement preregistration lock | L9 / Owner Option 1 follow-through | v2 protocol + labels replace v1 pre-run lock; v1 retained untouched; all feasibility runs excluded from confirmatory cohort |
| `D-03` | LF/CRLF dual-hash mutation catalog bytes | v1 protocol §6, carried into v2 | Both catalog and LF patch hashes frozen; frozen catalogs unchanged |
| `D-04` | `r1`–`r5` probe history, `RISK-0028` retention breach | WAVE-09A1 FIX1 Part L / Amendment 1 | Historical only; deleted `probe-r2..r4` disclosed; not used as benchmark results |
| `D-05` | `r6` failure and M7 identity correction | Amendment 2 E1, commit `8c152740` | Distinct manifest label / publication run / SQL `b0_*` / Flink `p44-run-*` identities; offline controls; live recheck deferred to r7a |
| `D-06` | M1 route compositions for primary cohort | Amendment 2 E2 / Amendment 3 G2, commits `acc7a0c`, `53a8136` | All route families implemented through frozen APIs; offline registration only; frozen Core untouched |
| `D-07` | `r7a` launcher/environment/patch-identity sequence | Amendments 4–8 | Retained non-accepted attempts disclosed; r7a accepted at attempt-8 (`1399.447 s`); identity-binding fix offline-verified |
| `D-08` | `r7d` duplicate-delivery audit and rehearsal controls | Amendment 9 | `r7d-attempt-1` retained non-accepted; `r7d-attempt-2` accepted (`1141.930 s`); checker/rehearsal controls added |
| `D-09` | `r7e` Java mutant build/provenance and sampler transient | Amendments 10–11 | Java provenance bound (`maven-image`); bounded transient vanished-container retry; `r7e` accepted at attempt-4 (`1912.615 s`) |
| `D-10` | `r7` 7/7 accepted but planned `COVERAGE_SHORTFALL` STOP | Amendment 11 closeout | Nine remaining shapes recorded; supplemental owner authorization requested; no cohort started |
| `D-11` | `r7x1-attempt-1` failed closed on frozen `p5_execute.py:169-173` | Amendment 12 A12-P4 | Disclosed non-accepted (`1336.689 s`, C4 `0`, retained); `p7-ma-01` incomplete invoice coverage |
| `D-12` | Owner Option 1: `p7-ma-01` `EXCLUDED_ROUTE_INFEASIBLE` | Amendment 13 | Frozen Core/`p5_execute.py` untouched; `p7-ma-01` excluded with P5 `T08` auxiliary per H4; `primary_count = 29` |
| `D-13` | `r7x1b` re-pairing plus `r7x2`–`r7x4` live acceptance | Amendment 13 A13-P4 | 4/4 accepted (`8/8` cases); cumulative `11/11` groups, `22/22` slots, `29/30` cases, `5/5` classes |
| `D-14` | `rehearsal-52` safe-pause interruption | Amendment 13 A13-P3 | Retained untouched; fresh roots `rehearsal-51`, `53`, `54`, `55` used; `4/4 PASS` |
| `D-15` | `r7x2` blocked duplicate launch (`FileExistsError`) | Amendment 13 A13-P4 | `live_started_count = 1`, C4 `0/0/0`; `live_check.py` exit `0`; no second live execution |
| `D-16` | Final 29-case class counts | L9 lock v2 | `10 SHOULD_VERIFY / 4 MUST_NOT_VERIFY / 3 SHADOW_DIVERGENT_REPORT_CORRECT / 11 MUST_ABSTAIN / 1 NOT_COMPARABLE`; 75 inventoried unchanged |
| `D-17` | Pre-cohort `WAVE-09A2` runner admission unlock | Post-L9 review `APPROVED_FOR_WAVE09A2` / clean-clone P7.1 PASS at `8e8b979` | `p7_bench_run.py` gates `validate_r7_invocation` to `feasibility_probe` and sets `COHORT_LIVE_TIMEOUT_S = 14400` (H18 4-hour checkpoint); protocol, labels, evaluators, scorer, metrics and frozen Core unchanged |

## Detailed Entries

### D-01 — `E2-POP-1` T06/T07 `batch_population_keys` inconsistency
- **Finding:** At E2 (`eb995f2`), seven T06/T07 labels declared a 13-key `batch_population_keys` union while frozen `p5_manual.prepare_manual` selects either `12` rows at `.05` or `1` row at `.025`. `sealed_population`, `scored_population_keys`, `gold_rows`, class, intervention, and mutant identity all agreed with the single population; only the derived batch projection disagreed.
- **Disposition:** Amendment 3 adjudicated this as a pre-lock derived-field correction, not a case redefinition. G1 (`103c9a6`) corrected only `batch_population_keys` for the seven cases and added a full-manifest validator plus a stale-union negative control locating exactly those seven entries.
- **Evidence:** Validator logs under `<EVIDENCE_ROOT>/wave09/09a/fix1-continuation-2/g1/` (`population-validator-before`, `population-validator-after`, `unit-negative-control`). `labels.v2.json` SHA-256 moved from `C6DB56092BA7E08334099B5B7C799C44F0514A10F8000BACC1C9DE3D7C638BF8` to `7EA7FCA72FAE7BFE87C910E98E05325280CE7461A4BA1D471C95BA6F74C21358`; later amendments disclosed below change labels again. Gold, facets, classes, and total counts (`75` inventoried / `30` at that time) were unchanged. `RISK-0030` closed.

### D-02 — v1 → v2 replacement pre-registration lock
- **Disposition:** `docs/benchmark/PROTOCOL.md` and `docs/benchmark/labels.v1.json` stay immutable in history at `43874bf01b88e0355ad50960e3a43e20e3f5257e` (v1 validated at `75` inventoried / `30` primary independent cases). L9 authors `PROTOCOL_v2.md`, `DEVIATIONS.md`, updates `labels.v2.json`, and binds both v1 and v2 in the locked protocol inventory. The v2 pre-run lock records `75` inventoried / `29` primary independent cases (`10/4/3/11/1`).
- **Feasibility scope:** All `r1`–`r7` and `r7-ext` runs are `FEASIBILITY_PROBE` evidence excluded from confirmatory `WAVE-09A2`. No confirmatory metric exists at lock time.

### D-03 — LF/CRLF mutation catalog dual-hash disclosure
- **Facts:** Frozen `tests/mutation/mutants.json` and `tests/mutation/p5_mutants.json` pin CRLF SHA-256 digests for the SQL/Java mutant patches and CRLF `parent_file_sha256` for `stg_source_receipts.sql`; `.gitattributes` enforces LF checkout (`mp004-sql-pricing` already pins LF).
- **Disposition:** Frozen catalogs/parents were not modified. `labels.v2.json` freezes both the catalog `expected_patch_sha256` and exact LF `expected_patch_lf_sha256`; `p7_bench_sql.py:materialize_p7_mutant` handles LF/CRLF equivalence cleanly and the manifest validator verifies both hashes against Git bytes.

### D-04 — `r1`–`r5` probe history and `RISK-0028` retention breach
- **Facts:** WAVE-09A1 FIX1 Part L bounded L8 feasibility probes consumed `r1`–`r5` under the H18 round ceiling. During executor relaunches, failed `probe-r2`, `probe-r3`, and `probe-r4` directories were deleted (`DELETED_BY_EXECUTOR`, disclosed as `RISK-0028` retention breach); `probe-r5` was interrupted at startup. `probe-r1` and retained later roots are preserved.
- **Disposition:** Historical only; no deleted artifacts are recreated or treated as evidence. Amendment 1 authorized exactly one `probe-r6`; `RISK-0028` remains recorded for the retention breach. Neither `r1`–`r5` nor `r6` enters confirmatory metrics.

### D-05 — `r6` collector failure and M7 execution-identity fix
- **Facts:** Authorized `probe-r6` selected `p7-sv-01-single-success` and `p7-mnv-02-sql-closed-end-covered`; SV01 exhausted two attempts (`132.790 s`, `117.082 s`) with collected-bundle validation errors and MNV02 never started. Publication-attempt artifacts said `PUBLISHED`, but the collector represented publication as `NOT_MEASURED` with no candidate payload because the manifest freeze run label differed from the publisher `execution_<hex>` run id and the publication run id had been echoed as `sql_execution_id`.
- **Disposition:** Amendment 2 E1 (`8c152740`) separated manifest run label, publication run id, SQL `b0_*` execution id, and Flink `p44-run-*` id; added exact selection/binding controls for zero/multiple matches, wrong policy, swapped artifacts, and missing decision with attempt log; retained no-row as `NOT_MEASURED`. Offline verification passed (`38` Part L/H18 tests, Ruff/format/Mypy/diff exit `0`); live recheck deferred to r7a. `probe-r6` remains untouched.

### D-06 — M1 route compositions implemented through frozen APIs
- **Facts:** `r6` showed `16/30` primary observations without a registered route. Amendment 2 E2 required route compositions A–H through existing frozen APIs without modifying frozen Core/P4/P5 code or catalogs.
- **Disposition:** New `tools/meterproof/p7_bench_route_*` modules and `p7_bench_routes.py` implement all route families (`p7`, `p7_sql_mutant`, `p7_java_mutant`, `p7_not_comparable`, `p44_t01`, `p44_t04`, `t02`, `t06_manual_sql`, `t07_manual_java`, `mp004_v0`, `mp004_timeout`, `mp004_v0_mutant`). The capability table was committed and later updated; registration-only full-cohort preflight reported 0 unsupported routes. Offline route/evidence/contract controls pass, but registration is not live qualification. `p5_execute.py` and frozen Core remain untouched.

### D-07 — `r7a` launcher, runtime, and patch-identity sequence (Amendments 4–8)
- **Retained non-accepted attempts:** `r7a-attempt-1` interrupted during C4 preflight (no case); `r7a-attempt-2` file-path import failure (`ModuleNotFoundError: tools`); `r7a-attempt-3` base interpreter `dbt-core` metadata failure; `r7a-attempt-4` launcher argparse missing `--protected-root` value; `r7a-attempt-5`/`6`/`7` retained failures including environment/route identity and the Amendment 7 N3 `PATCH_SHA_MISMATCH` / identity overwrite on `p7-mnv-02-sql-closed-end-covered`.
- **Corrections:** Amendment 4 added `admit_locked_runtime` guard; Amendment 5 added committed `p7_r7_launch.py` and `--admission-only`; Amendments 6–7 added fresh offline rehearsals and evidence contracts; Amendment 8 (`c002450` identity fix) kept catalogue and LF patch identities distinct and fixed memory-copy identity selection. `r7a-attempt-8` accepted at `1399.447 s` (`p7-sv-01` `201.976 s`; `p7-mnv-02` `178.969 s`), C4 `0`; `r7b` (`1236.584 s`) and `r7c` (`1079.415 s`) subsequently accepted. All earlier attempts remain untouched and non-accepted.

### D-08 — `r7d` duplicate-delivery audit failure and rehearsal updates (Amendment 9)
- **Facts:** `r7d-attempt-1` was retained non-acceptance (`MISSING_DUPLICATE_DELIVERY_AUDIT` on `mp004-scope-a-mutant`). Amendment 9 unified duplicate-delivery family declarations across route contract/evidence/executor and added offline rehearsal validation (`setup-contract.json`, `evidence-contract.json`, journal hash binding).
- **Disposition:** Fresh offline rehearsal suite passed; `r7d-attempt-2` accepted (`1141.930 s`; `mp004-scope-b-timeout` `158.553 s`, `mp004-scope-a-mutant` `135.125 s`), C4 `0/0/0`. `r7d-attempt-1` remains untouched non-acceptance; source commit `4bc9e9e`, later locked in v2 inventory.

### D-09 — `r7e` Java mutant provenance, long paths, and transient Docker stats race (Amendments 10–11)
- **Facts:** `r7e-attempt-1` failed before case execution on Windows long-path `git apply` (`Filename too long`); `r7e-attempt-2` produced real Java/Flink/Core evidence but scored `INVALID_SETUP / MISSING_JAR_BUILD_PROVENANCE` because `maven_provenance` lacked the `kind`/`image_digest_sha256`/`build_command_sha256` fields checked by the scorer; `r7e-attempt-3` passed both Java/Flink cases at runner level but finalization raised `IntegrityError: Resource supervisor failure` from a `docker stats` EOF race when the ephemeral `--rm` Maven container vanished between sampler calls.
- **Corrections:** Amendment 10 A10-P1/P2 (`ed6f337`, `1ce9a20`) added shared `maven-image` provenance helpers, `git -c core.longpaths=true` for materializer applies, and rehearsal invocation of `check_setup_conformance` for every case. Amendment 11 A11-P1 (`9c0a441`) added bounded retry for transient vanished-container `docker stats`/`inspect` errors and placeholder memory while preserving fail-closed daemon/permission/OOM/disk behavior.
- **Disposition:** `r7e-attempt-4` accepted (`1912.615 s`; cases `272.767 s` + `228.779 s`, `transient_retry_samples = 1`, C4 `0`), then `r7f-attempt-1` accepted (`1994.302 s`) and `r7g-attempt-1` accepted (`1941.788 s`). `r7e-attempt-1..3` remain non-accepted. H18 four-hour checkpoint (`14400 s`) was crossed during `r7f-attempt-1` and recorded.

### D-10 — Planned `r7` `COVERAGE_SHORTFALL` STOP after 7/7 accepted
- **Facts:** `r7a`–`r7g` accepted `7/7` groups (`14/14` slots) with cumulative accepted live wall `18040.537 s`, C4 `0`, `issues = 0`. The bounded 14-slot matrix could not cover nine distinct remaining shapes: `t02-two-attempts`, `t06-sql-bill-attempt`, `t06-sql-closed-end`, `t06-sql-wrong-revision-key`, `p7-ma-01-incomplete-invoice-segment`, `p7-ma-02-unlinked-provider-spend`, `p7-mnv-01-reconciliation-mismatch`, `p7-mnv-03-sql-round-half-up-covered`, and `p7-nc-01-cut-mismatch`.
- **Disposition:** Stopped as planned before L9/F9; no cohort run, no PASS/gate signature. Amendment 12 (`e746ca8`, `cc69519`) requested and obtained owner authorization for scoped supplemental `r7-ext` (`r7x1`–`r7x5`, 9 shapes).

### D-11 — `r7x1-attempt-1` stopped at frozen `p5_execute.py:169-173`
- **Facts:** During Amendment 12 A12-P4, live `r7x1-attempt-1` (`1336.689 s` live wall, C4 `diff_count = 0`, retained non-accepted) stopped at case 1 `p7-ma-01-incomplete-invoice-segment` inside frozen `tools/meterproof/p5_execute.py:169-173` with `ValueError: invoice coverage not closed`. The case intentionally seals incomplete invoice coverage (`expected_segments: ["seg-1", "seg-2-missing"]`, one loaded row -> `INCOMPLETE`), while frozen `run_one()` requires `COMPLETE` coverage before launching Flink. The other eight remaining shapes have `COMPLETE` coverage and do not hit the guard.
- **Disposition:** Retained unchanged; no retry; disclosed separately from accepted totals. Amendment 13 followed.

### D-12 — Amendment 13 Owner Option 1: `p7-ma-01-incomplete-invoice-segment` `EXCLUDED_ROUTE_INFEASIBLE`
- **Owner decision:** Keep frozen Core and `tools/meterproof/p5_execute.py` byte-for-byte untouched; do not build a bypass launcher. Record `p7-ma-01-incomplete-invoice-segment` as **`EXCLUDED_ROUTE_INFEASIBLE`** for the full-stack Flink benchmark cohort (`primary_count = 29`), citing frozen `p5_execute.py:169-173`.
- **Manifest effect:** `labels.v2.json` sets `primary_cohort_eligible: false`, `independent_accuracy_unit: false`, `dedup_disposition: "EXCLUDED_ROUTE_INFEASIBLE"`, appends the Amendment 13 rationale, retains facets/gold/trial_input for auditability, and removes the case from `execution_plan.groups`. The missing-segment scenario remains covered only by frozen Core P5 `T08` auxiliary evidence (`DB_FIXTURE`, `Flink = NOT_MEASURED`) per H4.
- **Achieved class total:** `29` primary cases = `10 SHOULD_VERIFY / 4 MUST_NOT_VERIFY / 3 SHADOW_DIVERGENT_REPORT_CORRECT / 11 MUST_ABSTAIN / 1 NOT_COMPARABLE`, with `75` inventoried items unchanged.

### D-13 — `r7x1b` re-pairing and `r7x2`–`r7x4` 4/4 live acceptance
- **Pairing:** Amendment 13 A13-P1 (`4091827`) registered `r7x1b: (p7-ma-02-unlinked-provider-spend, t06-sql-wrong-revision-key)` while leaving historical `r7x1`–`r7x5` and `r7a`–`r7g` untouched.
- **Live acceptance (A13-P4, clean source `4091827`, ops HEAD `4fd9292`):**
  - `r7x1b-attempt-1`: `854.672 s`, C4 `0`; `p7-ma-02` (`UNDETERMINED`/`ABSTAIN`) + `t06-sql-wrong-revision-key` (B0 ACCEPT, B1/B2 REJECT, METERPROOF ABSTAIN); acceptance SHA-256 `a9f939f8f31cda210ffe75f518d4bbebc3f416563bdeabf3c0d3339d133a40cc`.
  - `r7x2-attempt-1`: `1352.065 s`, C4 `0`; `p7-mnv-01` (`MISMATCH`/`REJECT`) + `p7-mnv-03` SQL mutant (`ABSTAIN`); acceptance SHA-256 `421703b7363146ea36330f90fdc7edea0f74838844d5333d144673852e9584e8`.
  - `r7x3-attempt-1`: `1245.380 s`, C4 `0`, `transient_retry_samples = 1`; `p7-nc-01-cut-mismatch` (`NOT_COMPARABLE`) + `t02-two-attempts` (`VERIFIED`/`PUBLISHED`, all ACCEPT); acceptance SHA-256 `baaf38f395ea35dfa26a1f6e749134b00cae2af0b68b3ff2a5b42a3560657fed`.
  - `r7x4-attempt-1`: `1295.062 s`, C4 `0`; `t06-sql-bill-attempt` + `t06-sql-closed-end` (B0 ACCEPT, B1/B2 REJECT, METERPROOF ABSTAIN); acceptance SHA-256 `f25a086e746a6b9ac196cd84ac73c26dc9c6c3edb8071078104da3f721cd6e14`.
- **Totals:** cumulative accepted feasibility `11/11` groups (`22/22` slots) covering route shapes for `29/30` primary cohort cases across `5/5` classes; accepted live wall `22787.716 s` (including carried `18040.537 s` + `4747.179 s` ext); `issues = 0`; C4 `0`; USD `0`. `a13-p3-complete.json` SHA-256 `3f6001be92b978c4a109664cfc2fd2be67dff583aa6fc9f9aa4ad2727c1a4f8f`; `progress.json` SHA-256 `429dd03b303d6d3004f8b5443cf5dd856afd2e382b0ee546287fc970a3d66b84`.

### D-14 — `rehearsal-52` safe-pause interruption (A13-P3)
- **Facts:** During Amendment 13 A13-P3, `rehearsal-51/r7x1b` passed (`k2 = 262.978 s`, `C4 = 0`). `rehearsal-52/r7x2` was interrupted by an owner shutdown mid-postflight after `launch` exited `0`; the retained root was not reused or edited.
- **Disposition:** Paused root retained untouched; fresh roots `rehearsal-53/r7x2`, `rehearsal-54/r7x3`, `rehearsal-55/r7x4` executed offline, yielding `4/4 PASS` in `a13-p3-complete.json` (`4` groups, `8` cases, `4` SQL mutants, `live_launches = 0`, C4 `0`, USD `0`). Offline rehearsal walls (`k2`/`wrapper`): `51` `262.978/274.130 s`, `53` `248.290/256.060 s`, `54` `278.730/288.075 s`, `55` `274.992/286.079 s`.

### D-15 — `r7x2` blocked duplicate launch (`FileExistsError`)
- **Facts:** During A13-P4, an accidental duplicate launch for `r7x2` was blocked immediately by `mp_exec.py:511` raising `FileExistsError` before any second runner start. `live_started_count = 1`; internal/external C4 remained `0/0/0`; `live_check.py` exited `0` and accepted the one genuine `r7x2-attempt-1` result.
- **Disposition:** Disclosed; no second live execution, no retry consumed, no source change; acceptance SHA-256 unchanged (`421703b7...`).

### D-16 — Final 29-case cohort counts at L9
- **Locked counts:** `75` inventoried items unchanged; `29` primary independent cases = `10 SHOULD_VERIFY`, `4 MUST_NOT_VERIFY`, `3 SHADOW_DIVERGENT_REPORT_CORRECT`, `11 MUST_ABSTAIN`, `1 NOT_COMPARABLE`. H8 satisfied (`SHOULD_VERIFY = 10 >= 10`).
- **Manifest/validator coupling:** `p7_bench_manifest.py` defaults to `labels.v2.json`; v1 still validates at `30/75`; v2 enforces exact class counts, rejects any `EXCLUDED_ROUTE_INFEASIBLE` entry with primary/independent flags, and rejects excluded cases in `execution_plan.groups`. `p7_bench_run.py` locks `PROTOCOL_v2.md` and `DEVIATIONS.md` and derives the expected cohort count from the validated manifest instead of a hardcoded `30`.
- **Limit:** All runtime evidence above remains `FEASIBILITY_PROBE`; `WAVE-09A2` is `NOT_RUN`, independent review/reproduction remains pending, and no G7 gate PASS/signature is implied.

### D-17 — Pre-cohort `WAVE-09A2` runner admission unlock
- **Trigger:** Independent L9 review (`88750b62`, Muse Ember 1.1 Free) returned `APPROVED_FOR_WAVE09A2` with zero blockers, and independent clean-clone P7.1 reproduction at `8e8b9796adc3cbdc5ea09ea06706861e6babdbd0` (`3bd4f5d5`) passed `OFFLINE_TIER_A` (`8/8`, `673 passed`), `TIER_B` (`10/10`, `969.373 s`, `verify-docs` matched `diff_count: 0`), and `TIER_C` (`1336.761 s`, `BIT_REPRODUCIBLE` across `7,647` entries, MP-004 capsule `27/27` equal) with C4 `diff_count = 0`, `oom_killed_any = false`, zero leftover Meterproof containers/volumes, and `USD 0`.
- **Admission change:** `tools/meterproof/p7_bench_run.py` keeps `validate_r7_invocation` gated to `mode == "feasibility_probe"`. On the real protected root, `mode == "cohort"` now requires `bootstrap=True` and `teardown=True` plus the complete exact 29-case primary manifest order from `labels.v2.json`, and records `r7_admission = {"mode": "CONFIRMATORY_COHORT", "admitted": true, "selected_case_count": 29, "timeout_seconds": 14400}`. `COHORT_LIVE_TIMEOUT_S = 14400` matches the H18 4-hour checkpoint and is passed as `group_timeout_s` for cohort runs; `LIVE_TIMEOUT_S = 3600` remains unchanged for `feasibility_probe`.
- **Boundary:** Zero changes to `docs/benchmark/PROTOCOL_v2.md`, `docs/benchmark/labels.v2.json`, evaluators, independent scorer, metrics, or frozen Core (`core/**`, `services/**`, `pipelines/**`, `independent_oracle/**`, `p4_*`, `p5_*`, frozen `p7_bench_*` modules). `WAVE-09A2` remains `NOT_RUN` until launched separately; no G7 gate PASS/signature is implied.
