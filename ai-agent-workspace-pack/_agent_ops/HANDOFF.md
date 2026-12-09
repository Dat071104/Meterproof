# Current handoff: WAVE-09A1 FIX1 STOPPED at L8 probe-r6

## Status
consumed - 2026-12-09 (Amendment 1 authorized exactly one probe-r6; the run completed with native exit 1 and triggered the order's STOP condition)

## Where things stand
- F0 and Part P remain COMPLETE and COMMITTED through the existing Part P commits; Amendment 1 and initial STOP records are committed at 22374d4.
- Part L/H18 WIP remains uncommitted. Offline verification recorded 32 passing unit controls and clean Ruff/format/Mypy.
- The single authorized probe-r6 selected SV01 and MNV02. SV01 exhausted two attempts (132.790s and 117.082s) with collected-bundle validation errors; the MNV02 case was never started. Actual publication-attempt artifacts say PUBLISHED, but the collector represented publication as NOT_MEASURED and omitted the candidate payload and attempt-log binding because the source-manifest run ID differs from the publisher execution ID.
- M7 is live FAILED/STOPPED. M1 remains OPEN/BLOCKER because 16 primary routes are unsupported. C4 diff_count is 0; no Meterproof containers/volumes remain; dataforge-postgres is healthy and untouched; USD 0.
- No r7, P7.2 cohort, L9, receipt reconciliation, F9, READY_FOR_REVIEW, or PASS was performed. RISK-0028 remains OPEN for the historical failed-run retention breach; RISK-0029 records the r6 collector failure and route gap.

## Resume point
The current authorization is consumed and probe-r6 failed. Do not launch r7 or the cohort. A new scoped work order must address the M7 collector run-identity/no-row behavior with failing-first controls and implement or explicitly adjudicate all 16 unsupported primary routes before any L9 lock or review-ready claim. Preserve probe-r6 unchanged. On future authorization, reverify branch/HEAD, surviving runner, evidence roots, C4, resource ownership, port, and offline cache.

## Prior consumed handoff: WAVE-09A1 PROTOCOL_REVIEW_REQUESTED (P7.1 recovery + P7.2 pre-registration lock) (P7.1 recovery + P7.2 pre-registration lock)

## Status
consumed - 2026-12-08 (reviewed in `docs/ops/reviews/WAVE-09A1_REVIEW.md` with `CHANGES_REQUESTED`, followed by `docs/ops/prompts/WAVE-09A1_FIX1.md`).
