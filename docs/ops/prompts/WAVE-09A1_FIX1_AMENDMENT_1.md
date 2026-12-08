# WAVE-09A1 FIX1 Amendment 1 — finish Part L and F9 (executor handover to Luna max)

Advisor, 2026-12-08. Binding addition to docs/ops/prompts/WAVE-09A1_FIX1.md; everything there and in WAVE-09_P7.md
(Rev 2, H1–H19) still applies unless replaced here.

Context: Hydrogen stopped FIX1 at Part L / L8 (report `.meterproof\reports\WAVE-09A1_EXECUTION_REPORT.md`, section
"Part L Status", RISK-0028). Part P is committed (`af30b34`, `7da5654`, `0b5ae27`). Part L code, tests and
`docs/benchmark/labels.v2.json` are uncommitted work-tree WIP. Probe r4 ran both cases end to end (SQL + real Flink +
Core + C4 0 diffs) but scored nothing because of the `candidate_rows` vs `rows` extraction defect; r5 (with that fix)
was interrupted by an advisor steering message before any case ran. Probe r2–r4 directories were deleted by the
executor (retention breach, disclosed).

Owner routing (2026-12-08): the executor for this and later dispatches is Codex gpt-6-luna max.

```text
B0 Handover check.
   - Verify branch p7/wave-09-p7 @ 0b5ae27, the expected uncommitted Part L WIP (8 modified tools/tests,
     labels.v2.json, p7_bench_run.py, test_p7_bench_runner.py), the modified _agent_ops records from the STOP, and
     the untracked advisor file docs/ops/prompts/WAVE-09A1_FIX1_AMENDMENT_1.md. No meterproof containers/volumes.
   - Read the Part L WIP diff completely before running anything. You own it now: review it against M1–M7, S1, S2,
     S6; fix what is wrong with failing-first controls. Run ruff check / ruff format --check / mypy on all Part L files
     and the three Part L unit modules.

B1 Round authorization (advisor lifts the H18 Part L STOP once).
   - Exactly ONE more L8 FEASIBILITY_PROBE round is authorized: the same two cases (p7-sv-01-single-success,
     p7-mnv-02-sql-closed-end-covered), new directory wave09\09a\p7.2\feasibility\probe-r6, fresh H16 exports,
     METERPROOF_POSTGRES_PORT outside the Windows excluded port ranges (check `netsh interface ipv4 show
     excludedportrange protocol=tcp` first and record it).
   - NEVER delete or overwrite any probe directory or log. Retries go into new attempt directories.
   - Success = both cases produce SQL rows, real Flink rows, a genuine Core decision and publication-attempt evidence,
     the scorer and B0/B1/B2/METERPROOF evaluators produce non-defective outputs, and C4 shows 0 diffs. Record wall
     times for the schedule.
   - If r6 is not a success: STOP with the report and an exact RESUME_POINT. No r7.

B2 Portability note: add the excluded-port-range check and the METERPROOF_POSTGRES_PORT override to docs/REPRODUCE.md
   (troubleshooting) — the host-specific port exclusion is an environment fact, not a product change.

B3 Then L9 exactly as in FIX1 (PROTOCOL_v2.md with the measured schedule, DEVIATIONS.md v1->v2 with finding ids and
   the probe history r1–r6 incl. DELETED_BY_EXECUTOR entries, P7.2_receipt.md reconciled to the actual code (S5),
   repo-map refresh, commit "feat(p7.2): replacement preregistration lock v2"), then F9 closeout.

B4 Report: append a "FIX1 continuation (Luna max)" section to the same execution report (keep earlier sections).
   End with "Stage: WAVE-09A1 FIX1 LOCK_REVIEW_REQUESTED" then "Result: READY_FOR_REVIEW"; any STOP ->
   "Result: STOPPED".
```
