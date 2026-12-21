# WAVE-09A1 FIX1 Amendment 9 — duplicate-delivery family drift after r7d STOP; offline evidence-contract rehearsal

Advisor, 2026-12-21. Binding addition to WAVE-09A1_FIX1_AMENDMENT_8.md; everything there, in Amendments 1–7, FIX1
and WAVE-09_P7.md (Rev 2, H1–H19) still applies unless replaced here. Requires owner ratification before dispatch.

## Adjudication (advisor)

Live progress at Checkpoint 3.09: r7a, r7b and r7c live groups were accepted (3/7 groups, 6/14 cases). The live
`r7d-attempt-1` launch stopped with `MISSING_DUPLICATE_DELIVERY_AUDIT` and is retained as non-acceptance.

| Location | Fact |
|---|---|
| `tools/meterproof/p7_bench_route_contract.py` | Contract duplicate-delivery family list included `mp004_v0_mutant`. |
| `tools/meterproof/p7_bench_route_evidence.py:181` | Collector duplicate-delivery family list was `{p44_t01, mp004_v0}` and omitted `mp004_v0_mutant`, so its duplicate audit was not collected. |
| `tools/meterproof/p7_bench_routes.py:275` | Route declaration set `duplicate_delivery` only for `p44_t01` or `mp004_v0`, also omitting `mp004_v0_mutant`. |
| `tools/meterproof/p7_r7_setup.py` / `p7_r7_launch.py` | `--rehearse` exercised admission and setup identity only, never evidence collection or contract validation. |

Three files maintained separate duplicate-delivery family lists. The route evidence contract was right; the
collector and route flag drifted. Because `--rehearse` did not exercise the evidence-collection path, the
contract-vs-collector drift was discoverable only on a live run. This is the fourth consecutive live-only
discovery in p7 route code (Amendments 7 and 8 recorded the earlier three). It is not a label, gold, scorer or
frozen-code problem. Do not relax the contract, collector requirements or scorer. r7a–r7c accepted results stand;
r7d-attempt-1 remains retained non-acceptance.

```text
A9-P1 (OpenCode opencode-go/deepseek-v4.1-flash, sole writer under Antigravity coordination; failing-first)
   - Write failing unit controls that reproduce the mp004_v0_mutant duplicate-delivery audit gap and prove
     contract/declaration/collector parity.
   - Consolidate the duplicate-delivery family list into ONE single source of truth in p7_bench_routes.py,
     imported by p7_bench_route_contract.py, p7_bench_route_evidence.py and p7_bench_routes.py. Audit other
     family/evidence lists duplicated across these route modules and fix only this class of drift.
   - Add a static test proving that for EVERY declared route family, EVERY evidence artifact required by
     p7_bench_route_contract.py is produced by p7_bench_route_evidence.py and declared in p7_bench_routes.py.
     Include a negative control proving the test fails when a required artifact is omitted.
   - Full P7 unit suite, Ruff check, Ruff format --check, Mypy and git diff --check all native 0.
   - Commit (explicit paths, repo-map refresh): "fix(p7.2): unify duplicate-delivery family list and add
     contract-collector parity test". Completed at d78b1dd.

A9-P2 (OpenCode, same lane; failing-first)
   - Write a failing unit control first proving --rehearse catches a contract-vs-collector mismatch.
   - Extend --rehearse (strictly offline: NO Docker, NO live runner, NO network, NO database) so that for every
     case in the invocation it exercises evidence collection through the same builder as the live collector and
     runs the route contract validation on fixture data. Any contract/collector disagreement fails the rehearsal
     immediately before any live launch. Bind the operating flags and receipt hash in the rehearsal journal.
   - Full P7 unit suite, Ruff check, Ruff format --check, Mypy and git diff --check all native 0.
   - Commit (explicit paths, repo-map refresh): "feat(p7.2): exercise evidence collection in offline rehearsal".
     Completed at 4bc9e9e.

A9-P3 (executor) Re-rehearse ALL SEVEN r7a-r7g offline on the A9-P2 commit 4bc9e9e. Both A9-P1 and A9-P2 changed
   locked route/launcher source, so Amendment 6 M3 applies to the full seven-group matrix, not only r7d-r7g.
   Use fresh rehearsal roots under probe-r7 (do not reuse or edit earlier rehearsal roots); each --rehearse must
   remain strictly offline (no Docker or Docker Desktop required), exit native 0, and produce and validate both
   setup-contract.json and evidence-contract.json with their journal hashes. Any failure is STOP for advisor
   replan. M2 counters continue at 2/5 total (explicitly counting Amendment 9).

A9-P4 (executor) Start Docker Desktop before live runs. After A9-P3 is 7/7, resume live execution serially:
   - r7a, r7b and r7c are already accepted (3/7 groups, 6/14 cases); do not rerun them.
   - r7d-attempt-1 is retained non-acceptance. Use exactly one fresh live r7d-attempt-2 launch on 4bc9e9e.
   - Only after r7d is accepted, run fresh r7e, r7f and r7g serially (next unused attempt numbers). Same STOP
     rules as Amendment 7 N3 and Amendment 8 P4/P5: any route-evidence or comparison defect in p7 code, or any
     other new root cause, is STOP for advisor replan; Amendment 2's single corrected retry remains only for a
     new orchestration root cause.
   - After r7g, preserve the planned COVERAGE_SHORTFALL STOP (the nine incompatible shapes if still uncovered).
     Do not proceed to L9, F9 or the P7.2 cohort. No PASS or gate signature.

Clocks and counters (owner-ratified):
   - E4: fresh 8-hour window counted from the next live_started (first live_started of A9-P4). A9-P1/A9-P2/A9-P3
     development and rehearsal time is outside E4.
   - H18: 7-hour cap remains (07:00:00); approximately 02:05 used is carried. Its four-hour checkpoint and
     seven-hour ceiling are unchanged; H18 measures monitored-live time only.
   - M2 plumbing corrections updated to 2/5 total, explicitly counting Amendment 9.
   - USD 0; no paid/cloud/provider/image/network calls; no push/merge/amend/rebase.
   - Platform: OpenCode (opencode-go/deepseek-v4.1-flash, no fast variant) under Antigravity coordination in the
     sole writer lane. Docker Desktop must be started before A9-P4 live runs; A9-P3 stays offline.
```

Report: same execution report, new checkpoints after 3.09; record A9-P1/A9-P2 fail-before and pass-after evidence,
changed files, full P7/Ruff/format/Mypy/diff exits, and the exact A9-P3 rehearsal receipts on 4bc9e9e. End with
"Stage: WAVE-09A1 FIX1 LOCK_REVIEW_REQUESTED" then "Result: READY_FOR_REVIEW"; any STOP -> "Result: STOPPED".
