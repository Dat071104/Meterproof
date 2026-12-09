# WAVE-09A1 FIX1 Amendment 5 — committed, tested launcher after three launcher-class STOPs

Advisor, 2026-12-09. Binding addition to WAVE-09A1_FIX1_AMENDMENT_4.md; everything there, in Amendments 1–3,
FIX1 and WAVE-09_P7.md (Rev 2, H1–H19) still applies unless replaced here. Requires owner ratification before
dispatch.

## Adjudication (advisor)

Amendment 4 K3 stopped correctly (execution report, Checkpoint 2.32): the sole r7a-attempt-4 launch exited native 2 in
1.447 s with `argument --protected-root: expected one argument`. The hand-written helper
`prelaunch/k3-attempt4-launch-v3.ps1` defined `$protectedRoot` but passed an unset variable. The runner never
initialized: no K1 guard, C4 supervisor, Compose, case or M7 collector ran. Post-failure C4 diff 0, resources clean,
dataforge untouched.

The r7a series now has three consecutive launcher-class failures with three different root causes, all in
ad-hoc shell glue, and none in the runner or route code:

| Attempt | Root cause | Native |
|---|---|---|
| r7a-attempt-2 | script started by file path; repository package root missing from sys.path | 1 |
| r7a-attempt-3 | base interpreter instead of the locked uv environment (dbt-core metadata absent) | 1 |
| r7a-attempt-4 | PowerShell variable-name mismatch; `--protected-root` received no value | 2 |

The parse-only check at Checkpoint 2.31 checked syntax, not argument values. The defect class is therefore
"untested launch glue", and the fix is to remove the hand-written glue, not to retry it.

```text
L1 Committed launcher (failing-first, p7 code only; frozen runners untouched).
   - Add a small p7 launcher module (Python, e.g. tools/meterproof/p7_r7_launch.py, own module boundary:
     "r7 invocation assembly") that takes only an invocation id and an attempt root. It reads the case pair from
     `p7_bench_routes.R7_CASE_PAIRS` (single source; no copied list). In code it derives every H16 export, the port,
     connector/slot, explicit frozen healthy JAR, protected root, output paths (`<attempt root>/<invocation>/runner`)
     and the runner argv. It also prepares the invocation's K2 environment in code (copy, never use in place, the
     retained P7.1 uv-cache; `uv sync --locked --offline --all-groups --python <explicit 3.13.9>`; refuse on any
     network acquisition, unresolved package or non-zero sync), so no hand-written step remains between r7a and
     r7g. It refuses (non-zero, no subprocess) when any required value is empty, unresolved, outside the attempt
     root/authorized roots, or when the invocation is not in the matrix. It launches the runner with the admitted
     uv env's python.exe in package-module form and records argv, env names (not secret values) and paths to a
     launch journal.
   - Unit controls must FAIL before and pass after: missing protected root, empty/unset path variable, unknown
     invocation, path outside the attempt root, base interpreter, failed or online uv sync. Keep all 100 existing
     P7 tests green; Ruff/format/Mypy.
   - Commit: "feat(p7.2): committed r7 invocation launcher" (explicit paths, repo-map refresh). Hand-written
     PowerShell launch helpers are no longer permitted for r7 runner starts.

L2 Exact-argv admission rehearsal. A plain `--dry-run` is NOT sufficient: it skips the protected-root requirement
   (p7_bench_run.py:822), the K1 runtime admission (:837), the r7 matrix check (:965) and the explicit-JAR identity
   check (:980), so it would not have caught the r7a-attempt-3 class.
   - Add `--admission-only` to p7_bench_run (failing-first, p7 code). It runs every live gate that precedes C4
     (protected root required, K1 admit_locked_runtime, H16, manifest/route preflight, validate_r7_invocation,
     explicit JAR identity, locked-hash capture) and returns before TMP/out-dir creation, C4, Docker or any case.
     It creates no file or directory (a K1 refusal prints its evidence to stdout instead of writing into the out
     dir) and exits 0 only when every gate passes. Unit controls: each of the four gates above refuses in
     admission-only mode, and the out dir is still absent after a passing and after a refusing admission-only run.
   - Immediately before each live launch the launcher runs the IDENTICAL argv plus `--admission-only` (native 0
     required), then the live argv from the same code path. Record both argv lists and prove they differ only by that
     flag.
   - A rehearsal failure is a pre-launch refusal, not a launch: it consumes no launch, retry or matrix slot. Correct
     it offline (failing-first), record it, and rehearse again. Only live launches count under L3.

L3 Counters and budget (advisor continuation; recorded, not silent).
   - r7a-attempt-2/3/4 stay retained as non-acceptance. Fresh r7a-attempt-5 with its own K2 environment (copy of the
     P7.1 uv-cache + offline locked sync, as in Amendment 4 K2).
   - Exactly one r7a-attempt-5 live launch after L1 and L2. A launcher- or environment-class failure there is STOP
     and the launcher is then handed to Sol xhigh (escalation after repeated executor attempts). r7b–r7g keep
     Amendment 2's single corrected retry for a new orchestration root cause, always through L1/L2.
   - Matrix cap unchanged (7 groups x 2 cases). The Amendment 4 outer clock (started 22:25:56) closes at the K3 STOP
     with 01:12:28 used; it is recorded, not erased. L1/L2 implementation is development work outside the E4 clock
     (record its time). Sizing: r7a-attempt-3 spent 828.8 s on C4, bootstrap and teardown before its first case
     result, so seven groups do not fit in the 03:47:32 left on the old clock.
   - Fresh E4 outer budget of 8 active hours, starting at the r7a-attempt-5 live launch and covering L4 including
     per-invocation K2, C4 and teardown. Orca downtime and owner-wait time are excluded and recorded. 60-minute group
     deadlines unchanged. If the remaining time cannot admit a group plus safe teardown, STOP rather than start it.
   - H18 monitored-live stays cumulative (00:13:49 used). Recorded advisor continuation past the four-hour
     checkpoint (Amendment 2 E4 "Time"; H18 forbids only a silent extension): at 04:00:00 finish the current group,
     write a checkpoint (C4 diff, resources/OOM, both 2 GiB reserves, counters, wall times) and continue without
     waiting only if no STOP condition holds. Hard ceiling 07:00:00 monitored live, then STOP.

L4 Resume Amendment 2 E4 at r7a-attempt-5, then r7b–r7g serially, exactly as in Amendment 4 K4. Immediate STOP on
   M7's live failure, any C4 difference, protected-path write, resource breach, frozen-change requirement or
   exhausted allowance. If shapes remain uncovered after r7g (expected: nine, per
   docs/benchmark/P7.2_R7_COVERAGE_MATRIX.md), STOP with `ROUTE_INFEASIBLE / COVERAGE_SHORTFALL`, the coverage table
   and per-invocation wall times; do not start L9. This planned STOP is the expected end of this dispatch. Work
   continuously through r7a–r7g; do not end the turn per checkpoint.
```

Report: continue the same section (Checkpoints 2.33+); keep earlier checkpoints. End with "Stage: WAVE-09A1 FIX1
LOCK_REVIEW_REQUESTED" then "Result: READY_FOR_REVIEW"; any STOP -> "Result: STOPPED".
