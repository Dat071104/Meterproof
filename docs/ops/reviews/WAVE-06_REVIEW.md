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

## Re-review of FIX1 (2026-12-04) — CHANGES_REQUESTED (1 MAJOR)

Reviewed `6827949..609991a`. Co-advisor (Sol xhigh, fresh, read-only):
`D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-06_FIX1_COADVISOR_REVIEW.md` — R2, R3, R4 RESOLVED; R1 downgraded
from BLOCKER to a residual MAJOR (NOT_RESOLVED).

Advisor overall check at `609991a` (git archive, CI commands): ruff check 0, ruff format --check 0, mypy 0 (148 files),
pytest contracts+unit 218 passed, validate_overlay 0, check_adr_scores 0, hygiene 0. Frozen-path diff
`6827949..609991a` is empty; only the new migration 0010 was added. 5 Java lines over 200 characters remain (MINOR).

Spot-check confirms the residual R1: `tools/meterproof/p4_cdc.py:169-203` `initialize_fresh_cdc_cut` takes only a
non-blank `new_cut_id`, records no retired cut/descriptor and returns the literal `old_cut_invalidated=True`; nothing
on the resume or comparison path consumes it (only callers: the scratch drill `p4_cdc.py:799-815` and
`tests/unit/test_p4_resume_guard.py:104`). An old descriptor still preflights EQUAL after a "fresh" recovery.

| Item | Verdict |
|---|---|
| F1 / R1 | CHANGES_REQUESTED — public slot/deploy guard accepted; old-cut invalidation missing (MAJOR) |
| F2 / R2 | APPROVE |
| F3 / R3 | APPROVE |
| F4 / R4 | APPROVE |

Fix order: `docs/ops/prompts/WAVE-06_FIX2_CODEX.md`. Not ready for `gate G4`.

## Re-review of FIX2 (2026-12-04) — CHANGES_REQUESTED (1 MAJOR, escalated)

Reviewed `609991a..43dff3e`. Co-advisor (Sol xhigh, fresh, read-only):
`D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-06_FIX2_COADVISOR_REVIEW.md` — R1 NOT_RESOLVED, 1 MAJOR.
Retirement with an intact ledger is accepted (recorded before destructive effects, resume/deploy/preflight refuse
the retired descriptor, the new generation is accepted, mutants fail, nine saved final-JAR scenarios stay EQUAL).

Advisor overall check at `43dff3e` (git archive, CI commands): ruff 0, format 0, mypy 0 (151 files), pytest 223
passed, overlay 0, ADR 0, hygiene 0; `git diff 609991a 43dff3e -- pipelines/ infra/db/versions/ core/
independent_oracle/ docs/contracts/*.v1*` empty. MINOR (P5): `tools/meterproof/p4_cdc.py` is 923 lines.

Spot-check confirms the residual: `tools/meterproof/p4_cut_registry.py:27-33` `ledger()` creates the directory,
database and schema on every check, and `assert_current` (`:155-156`) accepts a namespace with no history as legacy.
A lost ledger or a different `METERPROOF_P4_CUT_REGISTRY` path therefore re-admits a retired descriptor (fail-open).
R1 has had two executor attempts (FIX1 F1, FIX2); per the workflow the fix goes to the co-advisor:
`docs/ops/prompts/WAVE-06_FIX3_CODEX.md`. Not ready for `gate G4`.

## Re-review of FIX3 (2026-12-04) — APPROVE

Reviewed `43dff3e..46c93ff` (order `28d497e`, code `7dba908`; fixer: Sol xhigh as hard-bug fixer, session 2c37d025).
Co-advisor (Sol xhigh, a different fresh read-only session 1624315a):
`D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-06_FIX3_COADVISOR_REVIEW.md` — R1 RESOLVED across the full
FIX1 F1 / FIX2 G1 / FIX3 H1 chain, G4 review readiness YES, 0 BLOCKER / 0 MAJOR / 0 MINOR. It reproduced 35
loss/empty/override/uninitialized/unreadable/copied/unrelated-ledger combinations through the public entry points
(all refused, none EQUAL/DIFFERENT, no storage created), restored the inherited fail-open registry (12 failures
re-appear), and re-evaluated the nine saved final-JAR scenarios and three fresh stream executions (all EQUAL).

Advisor overall check at `46c93ff` (git archive, CI commands): ruff 0, format 0, mypy 0 (151 files), pytest 237
passed, overlay 0, ADR 0, hygiene 0. Frozen paths vs main `4f5b8a8` (0001-0008, core/, independent_oracle/, v1
contracts) unchanged; FIX3 changed nothing under `pipelines/` or `infra/db/versions/`. Code read:
`tools/meterproof/p4_cut_registry.py` validation opens storage read-write-existing only, explicit bootstrap records
identity, path and legacy eligibility under immutable triggers.

| Subphase | Final verdict | Basis |
|---|---|---|
| P4.1 | APPROVE | R1 resolved (FIX1 F1 + FIX2 + FIX3) |
| P4.2 | APPROVE | original review |
| P4.3 | APPROVE | R2 resolved (FIX1 F2) |
| P4.4 | APPROVE | R3, R4 resolved (FIX1 F3, F4) |
| Phase 5 | APPROVE | FIX1/FIX2/FIX3 clean-stack regressions (127 integration, P2 E2E, offline, Maven 11, security, claims, teardown) |

Carried MINOR (no G4 impact, to P5): `tools/meterproof/p4_cdc.py` is 923 lines (split along the setup/resume vs
scratch-drill boundary); 5 Java lines over 200 characters; space-stripped prose in parts of the G4 packet, receipts
and execution report (content verified, readability only); the packet crosswalk still shows historical T04 counts
7/3/1 and 7/4/1 next to the final FIX1 counts 7/2/1 (APP-first) and 7/3/1 (provider-first) — the final counts govern.
Next: `docs/ops/reviews/G4_GATE_REVIEW.md`.
