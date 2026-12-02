# ADVISOR GATE REVIEW — G2 — NOT_READY

Reviewed: `p2/wave-04-p2.1-g2` @ `6b30fe0`; packet `docs/gates/G2/G2_GATE_RECEIPT.md` (Status `IN_PROGRESS`, owner block blank); self-check `docs/gates/G2/G2_READINESS_SELF_CHECK.md`. Advisor, 2026-12-02. The advisor never edits the gate receipt status.

## Subphase approvals

| Subphase | Receipt with executed evidence | Advisor review | State |
|---|---|---|---|
| P2.1 | `docs/gates/G2/P2.1_receipt.md` | `docs/ops/reviews/P2.1_REVIEW.md` APPROVE | ok |
| P2.2 | `docs/gates/G2/P2.2_receipt.md` | `WAVE-04_REVIEW.md` CHANGES_REQUESTED (A1, A2) | **blocking** |
| P2.3 | `docs/gates/G2/P2.3_receipt.md` | `WAVE-04_REVIEW.md` CHANGES_REQUESTED (C1) | **blocking** |
| P2.4 | `docs/gates/G2/P2.4_receipt.md` | `WAVE-04_REVIEW.md` CHANGES_REQUESTED (B1, B2, B3) | **blocking** |
| R-D4 | commit `adf651a`, implementation log | `WAVE-04_REVIEW.md` APPROVE | ok |

## Release-gate checklist (P2 card)

| Item | Evidence path | State |
|---|---|---|
| All subphases have real executed evidence linked to source version | P2.1–P2.4 receipts; advisor rerun of offline 96 / ruff / mypy 70 / validator / hygiene at `6b30fe0` | evidence real; three subphases not approved |
| Negative/failure paths reported; no unsupported completeness/accuracy claims | P2.2 crash tests, P2.3 UNDETERMINED/INCOMPLETE, P2.4 MP-004 | claims qualified; missing negative controls for A1, A2, C1, B1, B3 |
| Security, cost and scope check; agent and human review recorded | G2 packet hygiene/Gitleaks/claims rows; USD 0 | agent review recorded; human (owner) review pending |
| G2 receipt PASS with authorized signoff | blank owner block | owner only |

## Blocking items
FIX2 items F1, F2, F5, F7, F8, F9 (plus F3, F4, F6, F10, F11 bundled) in `docs/ops/prompts/WAVE-04_FIX2_CODEX.md`.

## Only the owner can
Sign G2 (`PASS` or not), accept the open limitations (T01/T12 preliminary; RISK-0018/0020/0021 and the new RISK entries from FIX2), and authorize the merge of `p1` + `p2` into `main` and the push.

## Verdict
`NOT_READY`. Re-run `/meterproof-advisor gate G2` after the FIX2 review.

## Re-run after FIX2 — `bc31858`, 2026-12-02 — still `NOT_READY`
- FIX2 review (`WAVE-04-FIX2_REVIEW.md`): F1–F11 **APPROVE**; P2.2, P2.3 and P2.4 blocking findings (A1, A2, C1, B1,
  B2, B3) are closed. Advisor rerun at `bc31858`: offline 122 passed, ruff/format/mypy (80 files)/validator/hygiene
  exit 0, tree clean.
- Remaining before the owner signs: five MINORs N1–N5 (one pre-existing zero-row gap in the policy guard, one E2E
  provenance label) → `docs/ops/prompts/WAVE-04_FIX3_CODEX.md`, so the evidence the owner signs is the evidence of the
  code that gets merged. No owner decision, cost or push involved.
- Next: FIX3, light advisor review, then this gate is re-run for `READY_FOR_OWNER_SIGNOFF`.
