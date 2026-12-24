ADVISOR GATE REVIEW: G6 (P6 local demo, observability and security). READY_FOR_OWNER_SIGNOFF, with three explicit owner decisions

**Reviewed:** branch `p6/wave-08-p6` @ `a96de3d`, against main @ `a7ff5d5` (G5 signed). Advisor review, 2026-12-08.

The advisor never signs. In `docs/gates/G6/G6_GATE_RECEIPT.md`:
- the status stays `PENDING_OWNER_SIGNOFF`;
- the owner block, the five release boxes and the eight C1 decision cells stay blank.

## Subphase reviews

| Subphase | Review | Tested source | Receipt |
|---|---|---|---|
| P6.1 read-only API/UI | ACCEPT (`WAVE-08A_REVIEW.md`; co-advisor APPROVE) | `647bf93` | `docs/gates/G6/P6.1_receipt.md` |
| P6.2 operational instrumentation | ACCEPT with residual N1 (`WAVE-08B_REVIEW.md`) | `0a9c38f` (FIX1 parts at `0f6c094`) | `P6.2_receipt.md`, `WAVE-08B_FIX3_receipt.md`, `WAVE-08B_FIX4_receipt.md` |
| P6.3 security (non-obs + SEC-13) | ACCEPT (non-obs: `WAVE-08A_REVIEW.md`); SEC-13 with residual N1 (`WAVE-08B_REVIEW.md`) | `647bf93`, then `0a9c38f` | `P6.3_receipt.md`, threat model, `SECURITY_MATRIX.md` |
| P6.4 budget-safe release | ACCEPT (co-advisor APPROVE) | `0f6c094` (demo/C3), `9e5a445`/`75ba611` (claims) | `P6.4_receipt.md`, `BASE_IMAGE_CVE_DISPOSITION.md`, `OPERATIONS_MANUAL.md` |

**Co-advisor reviews.** Sol xhigh, a fresh read-only session each time.
- WAVE-08A: 5 rounds, ending APPROVE / APPROVE_WITH_MINORS.
- WAVE-08B: 5 rounds, ending with 0 new BLOCKER and 0 new MAJOR. The only open technical item is N1's empirical reservation.

## Release-gate checklist (P6 card), with evidence

**All subphases have real, executed evidence bound to source and artifact.**
- 283 receipt bindings are git-object or exact-byte bound, with 0 errors.
- Tested source SHAs are kept separate from docs commits.
- Full writer regression C3: **202 / 0 / 0**, fresh full profile, healthy JAR `cbafb8fa…`.
- P2 E2E: passed. MP-004: COMPLETE.
- At the final head, offline checks give 414 passed, and CI-path ruff, format and mypy are clean. The advisor reran them.
- Live Phase 3: 10/10 alerts with causal controls, and the healthy WAL drill passed twice.
- Runbooks: 34/0/0. SEC-13 live tests: 9 passed.

**Negative and failure paths are reported.**
- Wrong-rule alert controls.
- Exporter outage omits a series instead of emitting a zero.
- Slot-loss refusal.
- Small-budget WAL refusal before execution.
- Slow-setup deadline abort.
- Breached-series validator rejection.
- Role-collision refusal with rollback.
- Old credential rejected after rotation.
- Path canaries blocked from metrics and logs.
- Claims-audit mutants rejected.
- Gitleaks planted token detected.
- Failed or interrupted runs are kept as evidence and never promoted.
- No claim is made about provider-source completeness, global accuracy, production readiness, exactly-once delivery, uptime or money saved. The claims audit passes over the public text.

**Security, cost and scope.**
- USD 0.
- Local Docker only, with no public deployment and runtime egress blocked.
- No host JDK; no provider, key or cloud call; no push or merge.
- Pinned images. The only new pulls were Prometheus and Grafana by digest, both recorded.
- RLS, T12, bounded bodies and rate limits, the backup/restore verifier, and the role-reuse inventory.
- Teardown was project-only. `dataforge-postgres` was untouched.
- C4 integrity of wave06/07/07b and the ledger: 0 diffs across every Compose interval.
- Human review: the owner's signoff, below.

## Known limits the owner signs with

- **Scope.** The evidence is a local SYNTHETIC demo and lab. VERIFIED applies only to declared sealed scopes. Restore is logical DB/report recovery only. Transport is at-least-once with idempotent effects.
- **WAL bounds.** These cover the controlled append-only drill fixture: admission-enforced ≤1 MiB DML batches, one segment per switch, 128 MiB / 120 s total, and disk reserves. They do not cover arbitrary writers or hard real-time scheduling.
- **Coverage reservation (P6.3).** A process crash can leave a reservation behind, and the operator must then recover it. The coverage-claim/F05 controls also ran on Linux (C2): the pinned `python:3.13.9-slim` container against the project Postgres, 21 passed. The broader filesystem-locking family remains Windows-executed only.
- **Lag** is offset-derived execution lag at phase boundaries. It is not continuous sampling and not a throughput SLO. Percentiles have the `n>=20` guard, and anything below that is NOT_MEASURED.
- **Remote GitHub CI** has not run on this branch. Only the local CI-equivalent checks have run. Remote CI runs on push.
- **Process deviations** are disclosed:
  - Phase 3 used 10 rounds against a 3-round plan (advisor-ratified, process only).
  - FIX3 committed one failing test (`9e5a445`). It was recovered in `75ba611` and recorded.
  - Three machine restarts. Each interrupted run was rerun fresh.

## Owner decisions required at signoff

1. **N1: empirical checkpoint/query WAL reservation (MAJOR, PENDING).**
   - **Option A (advisor recommendation).** Accept the narrowed SEC-13 claim for this local SYNTHETIC scope: enforced per-batch, switch, total, time and disk bounds, with the 256 KiB checkpoint/query cost explicitly an empirical reservation. The guarantee is recorded as narrowed, not proven. This is consistent with the order's rule that an honest PENDING beats an overclaim.
   - **Option B.** Order one more technical cycle to derive and enforce the reservation, with refusal controls. This costs USD 0 but means another bounded Sol cycle and live validation.
2. **C1: base-image CVEs.** Decide remediate / accept / defer for each of the 8 equivalence groups in the G6 table:
   - `EQ-PG-GOSU-STDLIB`
   - `EQ-PG-SSL` / `EQ-PY-SSL`
   - `EQ-PG-KRB5`
   - `EQ-PG-LIBXML2`
   - `EQ-PY-PIP-VENDORED`
   - `EQ-OS-PERL-SQLITE`
   - `EQ-OS-COMPRESS`
   - `EQ-OS-UNUSED-UTILS`

   The executor's proposed actions are in the table. The advisor considers them reasonable for a local-only demo with no TLS exposure and no SQL XML use. The decision is the owner's alone.
3. **Process ratifications** (or override): the Phase 3 round-budget deviation, and the `.gitleaks.toml` single-path allowlist (FIX2 R7).

## Only the owner can

1. Sign G6 (PASS / CONDITIONAL / NO-GO) in the owner block of `docs/gates/G6/G6_GATE_RECEIPT.md`, and fill the C1 decision cells.
2. Authorize merging `p6/wave-08-p6` into main and pushing. Pushing also triggers remote CI.
3. Authorize the next milestone, which needs G6 signed.

Verdict: **READY_FOR_OWNER_SIGNOFF**, conditional on the owner's explicit N1 and C1 decisions above.
