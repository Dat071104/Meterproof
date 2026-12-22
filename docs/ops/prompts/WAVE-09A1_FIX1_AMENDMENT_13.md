# WAVE-09A1 FIX1 Amendment 13 — Owner Option 1 Disposition (`p7-ma-01` `ROUTE_INFEASIBLE`) & `r7x1b` Pairing (`r7x1b`, `r7x2`–`r7x4`)

Advisor/Coordinator (Antigravity), 2026-12-22. Owner-authorized (**Option 1**: `"cho tôi phương án 1 nhé"`, 2026-12-22).
Binding addition to `WAVE-09A1_FIX1_AMENDMENT_12.md`, `WAVE-09A1_FIX1_AMENDMENT_11.md`, and `WAVE-09_P7.md` (Rev 2, H1–H19).

## Context & Observed Stop

During Amendment 12 A12-P4 (`r7x1-attempt-1` on clean source `cc69519`, live wall `1336.689 s`, C4 `diff_count = 0`),
case 1 (`p7-ma-01-incomplete-invoice-segment`) failed closed inside frozen `tools/meterproof/p5_execute.py:169-173`
with `ValueError: invoice coverage not closed` because the case intentionally seals an incomplete invoice import
(`expected_segments: ["seg-1", "seg-2-missing"]`, 1 segment loaded -> `evidence_state = "INCOMPLETE"`), while frozen
`p5_execute.run_one()` requires `COMPLETE` invoice coverage before launching Flink.

All eight other remaining `COVERAGE_SHORTFALL` shapes have `COMPLETE` invoice coverage and do not hit this guard.

## Owner Decision (Option 1 — Preserve Frozen Core 100%)

1. **Frozen Core & frozen `p5_execute.py` remain 100% untouched.** Do NOT modify `tools/meterproof/p5_execute.py` and do
   NOT build an unverified parallel Flink launcher that bypasses the frozen P5 runner boundary.
2. **Disposition of `p7-ma-01-incomplete-invoice-segment`:** Recorded as **`EXCLUDED / ROUTE_INFEASIBLE`** for the
   full-stack Flink benchmark cohort (`primary_count = 29`), citing frozen `tools/meterproof/p5_execute.py:169-173`.
   The incomplete-segment failure mode remains verified in frozen **Core P5 `T08`** (auxiliary evidence per H4, disclosed
   explicitly in `DEVIATIONS.md` and `PROTOCOL_v2.md` at `L9`).
3. **Active `r7-ext` Live Matrix (4 Invocations, 8 Remaining Shapes):**
   Keep `R7_CASE_PAIRS` (`r7a`–`r7g`, already `7/7` ACCEPTED) and historical `r7x1`–`r7x5` entries untouched in
   `tools/meterproof/p7_bench_routes.py` for full audit traceability, and register **`r7x1b`** pairing the two
   unexecuted cases from `r7x1` and `r7x5`:

| Invocation | Case 1 | Case 2 | Execution Shape |
|---|---|---|---|
| `r7x1b` | `p7-ma-02-unlinked-provider-spend` | `t06-sql-wrong-revision-key` | P7 `MUST_ABSTAIN` (`UNDETERMINED`) + T06 `.05` SQL mutant |
| `r7x2` | `p7-mnv-01-reconciliation-mismatch` | `p7-mnv-03-sql-round-half-up-covered` | P7 `MISMATCH` + `.025` SQL mutant |
| `r7x3` | `p7-nc-01-cut-mismatch` | `t02-two-attempts` | P7 `NOT_COMPARABLE` + T02 two-attempts |
| `r7x4` | `t06-sql-bill-attempt` | `t06-sql-closed-end` | T06 `.05` 12-row manual SQL mutants |

Completing `r7x1b`, `r7x2`, `r7x3`, `r7x4` proves **all 5/5 benchmark classes** (`SHOULD_VERIFY`, `MUST_NOT_VERIFY`,
`MUST_ABSTAIN`, `SHADOW_DIVERGENT_REPORT_CORRECT`, `NOT_COMPARABLE`) across **29/30** primary cohort cases (`22/22`
feasibility slots: `14` from `r7a`–`r7g` + `8` from `r7x1b`, `r7x2`–`r7x4`).

## Accounting & Clocks

- **Prior evidence stands:** `r7a`–`r7g` (`7/7`, `14/14` cases ACCEPTED) remain immutable and are NOT rerun.
  Non-accepted `r7x1-attempt-1` (`1336.689 s` live wall) remains preserved and disclosed separately.
- **M2 plumbing counter:** Owner scope disposition + pairing adjustment, NOT a plumbing defect fix; M2 stays **`4/5`**
  (manifest-path `1/2`).
- **Supplemental clocks & caps:**
  - `E4-ext` (`06:00:00` / `21600 s`) anchors fresh at `r7x1b-attempt-1` `live_started`.
  - `H18-ext` cap `04:00:00` (`14400 s`), tracked alongside carried `r7` (`18040.537 s`) and disclosed non-accepted
    `r7x1-attempt-1` (`1336.689 s`).
  - Group deadline `<= 60 min`, serial `1`, `>= 2 GiB` host & Docker free disk reserve, `OOMKilled=false`, C4
    `diff_count = 0`, `dataforge-postgres` untouched, **USD 0**.

## Work Phases

- **A13-P1 (Code + Failing-First Unit Controls):**
  - Add `"r7x1b": ("p7-ma-02-unlinked-provider-spend", "t06-sql-wrong-revision-key")` to `R7_EXT_CASE_GROUPS` in
    `tools/meterproof/p7_bench_routes.py` (keep `R7_CASE_PAIRS` and `r7x1`–`r7x5` untouched).
  - Add failing-first unit tests covering `r7x1b` in `tests/unit/test_p7_r7_launch.py`, `test_p7_r7_setup.py`, and
    `test_p7_r7_evidence.py` (maintaining Linux CI portability via `resolve_test_healthy_jar`).
  - Pass full offline CI suite (`pytest tests/contracts tests/unit`, `ruff check`, `ruff format --check`, `mypy`,
    `validate_overlay.py`, `check_repo_hygiene.py`, `check_adr_scores.py`, `git diff --check`) and
    `refresh_repo_map.py --stage`. Commit A13-P1 code cleanly.
- **A13-P2 (Docs Pin):** Commit `docs/ops/prompts/WAVE-09A1_FIX1_AMENDMENT_13.md` cleanly.
- **A13-P3 (4/4 Fresh Offline M3 Rehearsals):**
  - Because `tools/meterproof/p7_bench_routes.py` changed, run fresh offline `--rehearse` for all four active groups:
    `rehearsal-51/r7x1b`, `rehearsal-52/r7x2`, `rehearsal-53/r7x3`, `rehearsal-54/r7x4`.
  - Validate native exit `0`, `setup-contract.json`, `evidence-contract.json`, journal hash bindings, and C4
    `diff_count = 0`. Produce consolidated `a13-p3-complete.json`.
- **A13-P4 (Serial Live `r7x1b` -> `r7x2` -> `r7x3` -> `r7x4`):**
  - Execute serially in fresh roots `r7x1b-attempt-1`, `r7x2-attempt-1`, `r7x3-attempt-1`, `r7x4-attempt-1` under
    `probe-r7/`, using detached PowerShell `Start-Process` + pure-PowerShell `<=80 s` polling.
  - Validate per-case bundles, Core `BOUND/OK`, setup `VALID/OK`, realized scores, B0/B1/B2/METERPROOF outputs, and
    internal + external C4 `diff_count = 0`. Any unexpected error is an immediate STOP.
  - End at **PLANNED `R7_EXT_COMPLETE_STOP`** (`11/11` accepted groups = `22/22` feasibility slots covering `29/30`
    primary cohort cases, `5/5` classes, `1` explicitly excluded `ROUTE_INFEASIBLE` shape `p7-ma-01`) -> ready for
    `L9/F9` pre-registration lock v2 and independent review.
