# WAVE-09A1 FIX1 Amendment 6 — prelaunch becomes a free, fully rehearsed stage

Advisor, 2026-12-10. Binding addition to WAVE-09A1_FIX1_AMENDMENT_5.md; everything there, in Amendments 1–4, FIX1
and WAVE-09_P7.md (Rev 2, H1–H19) still applies unless replaced here. Requires owner ratification before dispatch.

## Adjudication (advisor)

Amendment 5 stopped correctly (execution report, Checkpoint 2.53). The committed launcher's offline
`uv sync --locked --offline --all-groups` exited native 2 in 0.947 s. The launcher had exported TMP/TEMP/TMPDIR to
fresh `h16/runner-*` paths but did not create them, and uv could not create its temporary install path or its project
lock file there (`r7a-attempt-5/r7a/uv-sync-01.log`). No download was attempted and nothing outside the invocation
root was written. Amendment 4 K2, inherited by Amendment 5 L1, made any non-zero sync a STOP, and Amendment 5 L2's
free retry covered only the admission-only rehearsal. That free zone was drawn too narrowly; this is the advisor's
drafting gap, not an executor error.

Four consecutive r7a STOPs (attempts 2–5) were all prelaunch plumbing with four different root causes. None reached
business logic. The unit suite mocks every subprocess (tests/unit/test_p7_r7_launch.py), so the first real
uv/filesystem interaction happened inside the counted step. The fix is to exercise the real prelaunch path
end-to-end before any counted step, and to reserve one-shot STOPs for live work and integrity failures.

Advisor check of the obvious correction: creating `runner-tmp` before sync is not enough. uv leaves a
`uv-<hash>.lock` file in TMP after a successful sync (reproduced offline on this host with uv and Python 3.13.9), and
the runner refuses a non-empty TMP/TEMP/TMPDIR (tools/meterproof/p7_bench_run.py:506-511). Admission-only would then
refuse.

```text
M1 Sync temp separation (failing-first, p7 code only; frozen runners untouched).
   - The launcher creates a fresh `h16/uv-sync-tmp` directory and overrides TMP/TEMP/TMPDIR with it only in the uv
     sync and uv-python-probe child environments. The runner's TMP/TEMP/TMPDIR stay absent until the runner creates
     them itself (p7_bench_run.py:1060 onward).
   - Unit controls must FAIL before and pass after. A fake uv that requires an existing $TMP and writes a lock file
     there must pass prepare. The sync child TMP must exist and differ from the runner TMP. After prepare, every
     runner temp path is absent and the runner's validate_h16_env accepts the environment. Keep the 127 P7 tests
     green; Ruff/format/Mypy/diff.
   - Commit: "fix(p7.2): separate uv sync temp from runner temp" (explicit paths, repo-map refresh).

M2 Prelaunch failure classes (replaces the one-shot STOP of Amendment 4 K2 and Amendment 5 L1 for prelaunch).
   Prelaunch is everything before the `live_started` journal event: K2 cache copy and sync, the uv-python probe,
   port/process guards and admission-only.
   - Integrity failure means immediate STOP, unchanged. That covers any network acquisition or download indication,
     any installed distribution not at its uv.lock version, any write or write attempt outside the invocation root
     or into a protected path, any C4 difference, a frozen-change requirement, or a resource/OOM breach.
   - Plumbing failure is any other prelaunch refusal. It is not a launch and consumes no launch, retry or matrix
     slot. Preserve the failed root unchanged (never repair or reuse it), correct offline failing-first, commit, and
     repeat in a NEW root. Limits: two correction attempts per root cause (H18; survives resumes) and five prelaunch
     corrections in total for this dispatch. Reaching either limit is STOP.

M3 Full dress rehearsal before the first live launch.
   - Add `--rehearse` to the launcher (failing-first). It runs the real prelaunch path (cache copy, offline locked
     sync, uv-python probe, port/process guards, identical-argv admission-only), records `rehearsal_passed`, and can
     never start the live runner (unit control: Popen of the live argv is impossible in rehearse mode).
   - Rehearse all seven invocations r7a–r7g, each in `probe-r7/rehearsal-<n>/<invocation>/`, on one commit. All
     seven must pass native 0 before the r7a live launch. Record the K2 wall time per invocation and check both 2 GiB
     reserves before and after. Rehearsal roots are retained evidence, excluded from acceptance.
   - Any launcher or runner source change after a passing rehearsal requires a new full rehearsal of every invocation
     not yet launched live.

M4 Live (Amendment 5 L3/L4 unchanged except as stated).
   - r7a-attempt-5 is retained as non-acceptance (K2 plumbing class; live 0, cases 0). Use a fresh r7a-attempt-6.
     Before each live launch the launcher repeats the real prelaunch in that fresh root; a plumbing failure there
     follows M2 (new root, no counter).
   - Exactly one live r7a launch. A launcher- or environment-class failure after `live_started` is STOP with
     escalation to Sol xhigh. r7b–r7g keep Amendment 2's single corrected retry for a new orchestration root cause.
   - The E4 8-hour clock starts at the first `live_started`. Development and rehearsal time is outside it and is
     recorded. H18 continuation and the 07:00:00 monitored-live ceiling stay as in Amendment 5.
   - After r7g, the planned `ROUTE_INFEASIBLE / COVERAGE_SHORTFALL` STOP (nine shapes) ends the dispatch. Work
     continuously from M1 through r7g; do not end the turn per checkpoint.
```

Report: continue the same section (Checkpoints 2.54+); keep earlier checkpoints. List each prelaunch failure with its
class (integrity or plumbing), root cause, correction commit and the M2 counters. End with "Stage: WAVE-09A1 FIX1
LOCK_REVIEW_REQUESTED" then "Result: READY_FOR_REVIEW"; any STOP -> "Result: STOPPED".
