# Advisor handoff: G6 awaiting owner decisions

## Status
open - advisor session handed off 2026-12-08. WAVE-08B ACCEPTED; G6 READY_FOR_OWNER_SIGNOFF; waiting for Dat's decisions. No agent, container or live run is active.

## Where things stand

- Branch `p6/wave-08-p6` (local only, never pushed; remote CI has not run). `main` = `origin/main` = `a7ff5d5` (G5 signed) and is an ancestor of the branch, so a fast-forward merge is possible.
- Advisor reviews (committed `f5bd58f`): `docs/ops/reviews/WAVE-08B_REVIEW.md` (ACCEPTED at `a96de3d`, one disclosed residual N1) and `docs/ops/reviews/G6_GATE_REVIEW.md` (READY_FOR_OWNER_SIGNOFF).
- Unsigned packet `docs/gates/G6/G6_GATE_RECEIPT.md`: status `PENDING_OWNER_SIGNOFF`; release boxes, owner block and the 8 C1 decision cells are blank.
- Tested sources: P6.1/non-obs P6.3 `647bf93`; full C3 202/0/0 at `0f6c094`; FIX4 (final source) `0a9c38f`. Advisor offline check at `16421fd`: ruff/format 260 files, mypy 240 files, 414 passed, overlay/ADR/strict hygiene exit 0.

## Owner decisions pending (only Dat can make them)

1. N1 empirical 256 KiB checkpoint/query WAL reservation: A = accept the narrowed SEC-13 claim (advisor recommendation), or B = one more bounded technical cycle (USD 0).
2. C1: remediate / accept / defer for each of the 8 base-image CVE equivalence groups (executor proposal in the G6 table).
3. Ratify or override the Phase 3 round-budget deviation and the `.gitleaks.toml` single-path allowlist.
4. Sign G6 (PASS / CONDITIONAL / NO-GO).
5. Authorize fast-forward merge to `main` and push (push triggers remote CI).

## How to continue

- The next advisor reads the local operating handoff `D:\DATA_ENGINEER\METERPROOF\.meterproof\advisor_tools\ADVISOR_HANDOFF.md` (tools, routing, procedures; outside the public repo), then `docs/ops/reviews/G6_GATE_REVIEW.md`.
- Record owner decisions only on Dat's explicit instruction, verbatim, following the G5 precedent (`a7ff5d5`). Never sign, never mark PASS, never push or merge without Dat's word.
- If N1 = B: new order `WAVE-08B_FIX5.md` on the N1 line, then co-advisor review, advisor offline check, and re-present G6.

## Last Verified Commit
`f5bd58f`

RESUME_POINT: Wait for Dat's N1/C1/ratification/G6/merge decisions; record them only as stated, then follow ADVISOR_HANDOFF.md section 6.
