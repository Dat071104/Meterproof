ADVISOR REVIEW — WAVE-06 (P4.1-P4.4) — CHANGES_REQUESTED

Reviewed: branch `p4/wave-06-p4.1-p4.4` @ `6827949` vs main @ `4f5b8a8`. Advisor, 2026-12-03.
Co-advisor review (Sol xhigh, read-only, fresh session):
`D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-06_COADVISOR_REVIEW.md` — G4 readiness NO, 1 BLOCKER, 3 MAJOR.

## Advisor overall check (executed)
- `git archive 6827949` into a scratch dir, `uv sync --locked --all-groups`, CI-scoped commands:
  ruff check 0, ruff format --check 0, mypy 0 (143 files), pytest contracts+unit 0 (205 passed),
  validate_overlay 0, check_adr_scores 0, check_repo_hygiene 0.
- Frozen paths: `git diff 4f5b8a8 6827949 -- infra/db/versions/000[1-8]* core/ independent_oracle/ docs/contracts/*.v1*`
  is empty.
- Java readability: one-line style was reformatted (largest file `JdbcCandidateSink.java` 298 lines); 5 lines remain
  over 200 characters (MINOR, fix opportunistically).
- Spot-checked co-advisor findings at `6827949`: R1 (`check_cdc_resume` has no caller outside the scratch drill;
  `p4_setup.py:177-185` recreates a missing slot), R3 (`p4_sink_mutant_lab.py:32-40` injects an unrelated UPDATE when
  `inserted == 0`), R4 (`p4_handshake.py:257-266` binding omits tenant and committed offset vector). Confirmed.

## Per subphase
| Subphase | Verdict | Finding |
|---|---|---|
| P4.1 | CHANGES_REQUESTED | R1 BLOCKER: slot-loss refusal not enforced on the real setup/deploy resume path |
| P4.2 | APPROVE | — |
| P4.3 | CHANGES_REQUESTED | R2 MAJOR: terminal receipt/completion commit not recoverably idempotent |
| P4.4 | CHANGES_REQUESTED | R3 MAJOR: idempotency-disabled control is a corruption mutant; R4 MAJOR: sink binding omits tenant/offset vector |
| Phase 5 | CHANGES_REQUESTED | Readiness claims follow R1-R4 |

Accepted as evidence (unchanged by the fix unless touched): Java independence and frozen scope; D11 normal terminal
lifecycle; T03 pre-terminal recovery window; T04 finite/within/beyond (7/3/1, 7/4/1) with EQUAL; D12 same-cut
descriptor; Phase 5 fixture corrections; claims and teardown scope.

Fix order: `docs/ops/prompts/WAVE-06_FIX1_CODEX.md` (F1-F4).
Verdict: CHANGES_REQUESTED. Not ready for `gate G4`.
