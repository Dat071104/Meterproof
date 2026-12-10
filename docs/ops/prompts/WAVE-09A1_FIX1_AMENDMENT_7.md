# WAVE-09A1 FIX1 Amendment 7 — proof-comparison defect after the first live r7a run

Advisor, 2026-12-10. Binding addition to WAVE-09A1_FIX1_AMENDMENT_6.md; everything there, in Amendments 1–5, FIX1
and WAVE-09_P7.md (Rev 2, H1–H19) still applies unless replaced here. Requires owner ratification before dispatch.

## Adjudication (advisor)

The first live r7a launch (r7a-attempt-6, live_started 12:45:08 +07, PID 25396) is the first r7 run to get past
environment and launcher plumbing. The runner ended native 1 after 869.9 s; its own C4 diff is 0.

| Evidence (`probe-r7/r7a-attempt-6/r7a/runner/...`) | Value |
|---|---|
| SV01 attempt 1 | FAILED after 138.5 s: `RuntimeError: Persisted P5 proof differs from verify_execution result` |
| Raise site | `tools/meterproof/p7_bench_route_evidence.py:131` (`p5_verification_doc.get("proof") != decision.get("proof")`) |
| `case-work/decision.json` proof vs `case-work/p44-run-1ce618470888/p5-verification.json` proof | identical on disk (advisor field-by-field diff: no difference) |
| `proof.rows_sha256` | flink = oracle = sql = `16d63e38…850a` |
| `proof.run_id` | `execution_d2455b377b194536a2eb7bd35fe088d0` (publication run id) |
| MNV02 | not started |
| M7 collector (`fetch_core_decision_readonly`, after line 131) | not reached |

What this shows:
- The live SV01 path produced dbt/SQL rows, real Flink rows and oracle rows with equal digests, plus a P5 proof
  bound to the publication run id.
- The check that failed compares a freshly loaded JSON artifact with the in-memory `verify_execution` result.
  `p5_verify.py:135` writes that result with `json.dumps(sort_keys=True)`, so a JSON-equivalent but type-different
  value (for example a tuple versus a list, or a non-JSON scalar) makes the in-memory object unequal to its own
  persisted copy.
- This is a defect in the new p7 route-evidence code, not in a frozen API. The SV01 business outcome is unknown
  until scoring; nothing here is a pass.

M7 stays CORRECTED OFFLINE / LIVE NOT MEASURED. Under Amendment 6 M4, the single live r7a launch is consumed and
Luna stops.

```text
N1 Evidence-comparison correctness (failing-first, p7 code only; frozen code untouched).
   - Identify the exact field and type that made line 131 unequal. Use code reading of verify_execution /
     validate_p5_proof / finalize_p5_execution and the retained attempt-6 artifacts; record the finding with
     file:line. If it cannot be identified offline, say so. Do not guess.
   - Audit EVERY equality or inequality check in tools/meterproof/p7_bench_route_*.py and p7_bench_run.py that
     compares an in-memory object with a persisted or re-read artifact (lines 120-131 at least). List each with
     file:line and verdict. For that class only, compare canonical JSON forms: one shared helper that serializes
     both sides with the writer's own json.dumps settings and compares the results. No blanket try/except and no
     weakening to key subsets.
   - Unit controls must FAIL before the change and pass after:
     (a) a proof containing the identified type (or a tuple and a Decimal if unidentified) equals its persisted
         copy;
     (b) negative control: a proof that differs in one value (rows_sha256 or run_id) still raises;
     (c) the same two controls for each other site you changed.
     Keep all P7 tests green; Ruff/format/Mypy/diff check.
   - Commit: "fix(p7.2): compare route evidence in canonical JSON form" (explicit paths, repo-map refresh).

N2 Re-rehearsal. N1 changes source after the passing rehearsals, so Amendment 6 M3 applies: a new full rehearsal of
   r7a–r7g on the N1 commit, all native 0, before any live launch. Plumbing failures follow Amendment 6 M2; its
   counters continue (no reset).

N3 Live r7a (advisor continuation).
   - r7a-attempt-6 is retained as non-acceptance (evidence-comparison class; live 1, SV01 attempt 1, MNV02 0).
   - Use a fresh r7a-attempt-7 with exactly one live launch. STOP with escalation to Sol xhigh if it fails, after
     live_started, for any of:
     - a launcher- or environment-class cause;
     - any route-evidence or comparison defect in p7 code (the executor's second attempt on that code);
     - M7's live failure.
   - Any other new root cause is STOP; r7a has no corrected retry. r7b–r7g keep Amendment 2's single corrected retry
     for a new orchestration root cause.

N4 Clocks.
   - The E4 eight-hour clock started at 12:45:08 +07. Checkpoint 2.71 records 00:14:29.893 used. The clock is paused
     and resumes at the next live_started. N1/N2 development and rehearsal time is recorded outside it.
   - H18 monitored-live stays cumulative (about 00:28:18.893 used), with its four-hour checkpoint and 07:00:00
     ceiling unchanged.
   - Owner-wait and Orca downtime are excluded and recorded.

N5 Then r7b–r7g serially as in Amendment 6 M4. Immediate STOP conditions are unchanged. After r7g, the planned
   ROUTE_INFEASIBLE / COVERAGE_SHORTFALL STOP (nine shapes) ends the dispatch. Work continuously from N1 through r7g;
   do not end the turn per checkpoint.
```

Report: continue the same section with new checkpoints; keep earlier ones. List N1 audit sites and counters. End with
"Stage: WAVE-09A1 FIX1 LOCK_REVIEW_REQUESTED" then "Result: READY_FOR_REVIEW"; any STOP -> "Result: STOPPED".
