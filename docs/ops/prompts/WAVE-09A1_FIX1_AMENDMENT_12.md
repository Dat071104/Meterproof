# WAVE-09A1 FIX1 Amendment 12 — owner-authorized supplemental feasibility wave (`r7-ext`: `r7x1`–`r7x5`, 9 remaining shapes)

Advisor/Coordinator (Antigravity), 2026-12-22. Owner-authorized (`2A`: "1) có, 2A", 2026-12-22). Binding addition to
`WAVE-09A1_FIX1_AMENDMENT_11.md`, `WAVE-09A1_FIX1_AMENDMENT_2.md`, and `WAVE-09_P7.md` (Rev 2, H1–H19).

## Context & Authorization

Amendment 11 A11-P4 completed **7/7 live groups (`r7a`–`r7g`, `14/14` cases) ACCEPTED** on clean source `9c0a441`
(ops HEAD `377723d`, closeout `87298fd`; storefront/CI HEAD `f319efb`), stopping as planned at the
`COVERAGE_SHORTFALL STOP` for the nine distinct execution shapes outside the 14-slot r7 cap:

1. `p7-ma-01-incomplete-invoice-segment` (`P7 MA` missing expected segment -> `INCOMPLETE`)
2. `p7-ma-02-unlinked-provider-spend` (`P7 MA` unlinked provider generation -> `UNDETERMINED`)
3. `p7-mnv-01-reconciliation-mismatch` (`P7 MNV` invoice overcharge -> `MISMATCH`)
4. `p7-mnv-03-sql-round-half-up-covered` (`P7 MNV` `.025` SQL mutant `sql-round-half-up`)
5. `p7-nc-01-cut-mismatch` (`P7 NC` verification descriptor LSN mismatch -> `NOT_COMPARABLE`)
6. `t02-two-attempts` (`T02` one logical request, two provider attempts/generations)
7. `t06-sql-bill-attempt` (`T06` `.05` 12-row manual SQL mutant)
8. `t06-sql-closed-end` (`T06` `.05` 12-row manual SQL mutant)
9. `t06-sql-wrong-revision-key` (`T06` `.05` 12-row manual SQL mutant)

On 2026-12-22, Owner Dat selected **Option 2A**: run one scoped supplemental feasibility wave (`r7-ext`) covering
all nine shapes so the full 30-case primary cohort can be locked (`L9/F9`) without narrowing the cohort or dropping
`MUST_ABSTAIN` / `MISMATCH` / `NOT_COMPARABLE` classes.

## Immutable Boundaries & Accounting

- **Prior evidence stands:** `r7a`–`r7g` accepted live groups (`7/7`, `14/14` cases) and `R7_CASE_PAIRS` remain
  untouched and are NOT rerun. Prior probe/rehearsal roots remain immutable.
- **Core frozen:** `core/**`, `services/**`, `pipelines/**`, `independent_oracle/**`, `infra/**`, `contracts/**`,
  frozen runners, and `p7_bench_score.py` remain untouched.
- **Excluded from confirmatory cohort:** All `r7x1`–`r7x5` invocations run in `FEASIBILITY_PROBE` mode and are
  excluded from confirmatory `WAVE-09A2` observations, disclosed in `DEVIATIONS.md` at `L9`.
- **M2 plumbing counter:** Scope expansion authorized by owner (`2A`), not a plumbing defect fix; M2 stays `4/5`
  (manifest-path `1/2`).
- **Supplemental clocks & caps:**
  - Fresh supplemental **E4-ext** window: `06:00:00` (`21600 s`) anchored from `r7x1` `live_started` (dev and offline
    rehearsals outside E4-ext).
  - Fresh supplemental **H18-ext** monitored-live cap: `04:00:00` (`14400 s`), tracked alongside carried `r7`
    cumulative `18040.537 s` (never hidden or reset).
  - Group deadline: `<= 60 minutes` per invocation; serial parallelism `1`; `>= 2 GiB` host & Docker free disk
    reserve; `OOMKilled=false`; C4 `diff_count = 0` before/after every group; `dataforge-postgres` untouched.
  - Cost cap: **USD 0**; pinned local images + frozen healthy Flink JAR `cbafb8fa...` (zero Java/Maven builds in
    `r7-ext`).
- **Routing:** Antigravity coordinates and reviews; OpenCode chat workers (`--surface chat`) execute, prioritizing
  Free models (`opencode2` without `--model` / `muse-ember-1.1-free`), falling back to OpenCode Go only if Free hits
  the Go gate, never `-fast`.

## Authorized `r7-ext` Matrix (5 Invocations, 9 Cases, `1 <= len <= FEASIBILITY_MAX_CASES`)

| Invocation | Case 1 | Case 2 | Execution Shape |
|---|---|---|---|
| `r7x1` | `p7-ma-01-incomplete-invoice-segment` | `p7-ma-02-unlinked-provider-spend` | P7 `MUST_ABSTAIN` (`INCOMPLETE` + `UNDETERMINED`) |
| `r7x2` | `p7-mnv-01-reconciliation-mismatch` | `p7-mnv-03-sql-round-half-up-covered` | P7 `MISMATCH` + `.025` SQL mutant |
| `r7x3` | `p7-nc-01-cut-mismatch` | `t02-two-attempts` | P7 `NOT_COMPARABLE` + T02 two-attempts |
| `r7x4` | `t06-sql-bill-attempt` | `t06-sql-closed-end` | T06 `.05` 12-row manual SQL mutants (part 1) |
| `r7x5` | `t06-sql-wrong-revision-key` | *(single-case group)* | T06 `.05` 12-row manual SQL mutant (part 2) |

## Work Phases

- **A12-P1 (Code + Failing-First Unit Controls):**
  - Keep `R7_CASE_PAIRS` (`r7a`–`r7g`) unchanged; add `R7_EXT_CASE_GROUPS` (`r7x1`–`r7x5`) and `ALL_R7_CASE_GROUPS`
    in `tools/meterproof/p7_bench_routes.py`.
  - Update `validate_r7_invocation` (`tools/meterproof/p7_bench_routes.py`) and `build_invocation_plan` /
    `InvocationPlan` (`tools/meterproof/p7_r7_launch.py`) to accept `ALL_R7_CASE_GROUPS` with exact tuple match and
    `1 <= len(case_ids) <= FEASIBILITY_MAX_CASES` (preserving fail-closed refusal on unknown IDs such as `r7h`, wrong
    order, empty tuple, or `> FEASIBILITY_MAX_CASES`).
  - Extend `tests/unit/test_p7_r7_setup.py`, `tests/unit/test_p7_r7_evidence.py`, and `tests/unit/test_p7_r7_launch.py`
    (preserving Linux CI portability via `resolve_test_healthy_jar`) to cover all 12 groups (`r7a`–`r7g` +
    `r7x1`–`r7x5`) with failing-first evidence before implementation.
  - Pass full offline CI suite (`pytest tests/contracts tests/unit`, `ruff check`, `ruff format --check`, `mypy`,
    `validate_overlay.py`, `check_repo_hygiene.py`, `check_adr_scores.py`, `git diff --check`).
- **A12-P2 (Docs / Ops Pin):** Commit A12-P1 code (with `refresh_repo_map.py --stage`) and Amendment 12 docs cleanly.
- **A12-P3 (5/5 Fresh Offline `--rehearse` on `r7x1`–`r7x5`):**
  - Run all five fresh offline rehearsals `rehearsal-46/r7x1` .. `rehearsal-50/r7x5` via `p7_r7_launch.py --rehearse`,
    validating native exit `0`, `setup-contract.json`, `evidence-contract.json`, journal hash bindings, and C4
    postflight (`diff_count = 0`). No Docker/live runner in A12-P3.
- **A12-P4 (Serial Live `r7x1` -> `r7x2` -> `r7x3` -> `r7x4` -> `r7x5`):**
  - Only after A12-P3 is `5/5 PASS`, execute serial live invocations `r7x1-attempt-1` .. `r7x5-attempt-1` in fresh
    roots under `probe-r7/`, using detached PowerShell `Start-Process` + pure-PowerShell `<=90 s` polling, validating
    per-case bundles, Core `BOUND/OK`, setup `VALID/OK`, realized scores, B0/B1/B2/METERPROOF outputs, and internal +
    external C4 `diff_count = 0`.
  - Any unexpected nonzero exit, C4 diff, resource breach, or `INVALID_SETUP` is an immediate STOP (do not retry
    silently).
  - End at **PLANNED `R7_EXT_COMPLETE_STOP`** (`12/12` groups = `23/23` feasibility slots, `0` uncovered shapes) ->
    ready for `L9`/`F9` pre-registration lock v2 and independent review. No `L9`, `F9`, cohort run, or gate PASS/sign
    in this amendment.
