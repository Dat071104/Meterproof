# FIX4 evidence handoff

## Status
complete - READY_FOR_REVIEW; N1 empirical reservation PENDING.

## WAVE-08B FIX4 current disposition (2026-12-08)

**M1 CLOSED within the measured caller interval; M2 CLOSED; N1 PENDING for the empirical checkpoint/query reservation.** Tested source `0a9c38f766246b079b416269b1db6a196e4296b5`. Two fresh healthy Phase 3 WAL runs completed with fresh-cut recovery and recorded headroom. Full Phase 3 process completed native0. The 256 KiB checkpoint/query allowance remains empirical and PENDING; no universal WAL/disk worst-case bound is claimed. Earlier FIX3 timing failures remain historical evidence, superseded only by executed FIX4 observations.

The verifier traversed all 8 runbooks: 34 steps PASSED, 0 PENDING, 0 FAILED. Dependent observations: WAL-3 PASSED, CONN-5 PASSED, FLINK-2 PASSED, FLINK-7 PASSED, DLQ-3 PASSED, RVC-4 PASSED. Current-job evidence, if passed, is an actual healthy CandidateJob and its checkpoint REST response. SEC-13 live tests include the positive N1 case and small-budget refusal; native0. N2-N5 and R2/R5/R6/R7 retain their reviewed scope.

M1 propagates the one absolute deadline through optional metrics-role setup, container checks and HTTP alert waits. Compose startup/teardown are excluded; setup, pressure/alerts, invalidation and fresh-cut recovery share 120 s. Async exporter observation owns no caller wait; late read-only HTTP responses are discarded. N1 uses validated 225-row/973,898-byte reservations and fresh post-batch resource samples (k=1), subtracting every intervening reservation before admission. All numerical caps and recovery/alert assertions are unchanged. These controls cover the isolated fixture, not arbitrary writers or hard real-time OS scheduling.

Evidence: `wave08/wave08b/fix4/`. Offline414 and CI-path Ruff/format/Mypy native0. Complete Compose lifecycle C4 brackets rehash every historical file and ledger, 0 diffs. Project-only teardown leaves no project containers/volumes; dataforge is healthy/untouched. Full C3 is not required by the scoped tools/tests/docs exception; FIX1 202/0/0 at `0f6c0942507a070c6a5c98b67bdcffa84c903965` remains historical only.

P6 IN_PROGRESS; G6 PENDING_OWNER_SIGNOFF. Release boxes, owner block and all C1 decisions remain blank; C1 stays OPEN. USD0; no provider/key/cloud calls, openrouter.env read, host JDK, new image pulls, push, merge or signoff. See `docs/gates/G6/WAVE-08B_FIX4_receipt.md` for exact commands, bindings and limits.


## Last Verified Commit
`0a9c38f766246b079b416269b1db6a196e4296b5`

RESUME_POINT: advisor reviews WAVE-08B_FIX4_receipt.md, measured healthy headroom and residual checkpoint/query reservation. Owner alone decides C1 and G6; no further source attempt, push/merge/signoff authorized.
