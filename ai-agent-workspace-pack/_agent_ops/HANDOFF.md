# Advisor handoff: G6 signed PASS; merge waits for green remote CI

## Status
consumed - 2026-12-08 (absorbed at WAVE-09A1 Phase 0 on branch `p7/wave-09-p7`). Dat signed G6 PASS, and the advisor recorded it. the previous handoff ("G6 awaiting owner decisions") is consumed.

## Where things stand

- Owner decisions (Dat, 2026-12-08), recorded verbatim in `docs/gates/G6/G6_GATE_RECEIPT.md`:
  - N1: Option A (narrowed SEC-13 claim; the 256 KiB checkpoint/query WAL cost stays an empirical reservation);
  - C1: every group as proposed (accept 4, defer 4 with remediation triggers);
  - ratified: the Phase 3 round-budget deviation and the `.gitleaks.toml` allowlist;
  - G6 = PASS.
- Merge authorization (Dat):
  - push `p6/wave-08-p6`;
  - run remote CI on it;
  - fast-forward `main` and push only after CI is green.
- Signoff commit: `docs(g6): owner signoff (Dat, PASS)` on `p6/wave-08-p6`, parent `4b46b60`.
- Push to a non-main branch does not trigger the workflows. After pushing the branch, dispatch `meterproof-ci.yml` and `meterproof-overlay-contracts.yml` on that ref (`workflow_dispatch`).
- If remote CI fails: leave `main` untouched, report to Dat, and fix through a normal executor order.

## Next milestone

P7 and the Lite/Atlas/Adoption tracks (L0/A0/U0) need a new owner-authorized order. Run `/meterproof-advisor next` and present the options to Dat before writing any order.

## Follow-ups noted at signoff (MINOR, not blocking)

- `tests/unit/test_p6_claims_audit.py` checks only that the substring `IN_PROGRESS` appears in `P6.md`. It still passes after signoff because the historical sections contain it. Make it signoff-aware (read the G6 receipt status) in a future order.
- `docs/ops/PROJECT_STATUS.md` is not valid UTF-8. Earlier commits left two cp1252 `0x97` bytes (lines ~340/352) and one NUL byte (line ~595). Clean them up in a docs chore.

## Last Verified Commit
`4b46b60` (parent of the signoff commit)

RESUME_POINT: push branch -> dispatch remote CI -> on green ff-merge `main` and push `main` -> watch main CI; then wait for Dat on the next milestone.
