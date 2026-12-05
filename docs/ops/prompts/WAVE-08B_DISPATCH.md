# WAVE-08B dispatch: P6.2 observability, obs-dependent P6.3, P6.4 local-demo release, unsigned G6 packet

**Status:** ADVISOR DISPATCH, 2026-12-06. G18 authorizes this dispatch: WAVE-08B is dispatched separately after the advisor review. That review is `docs/ops/reviews/WAVE-08A_REVIEW.md`, which ACCEPTED WAVE-08A. The owner authorized P6 as a whole.

**Executor:** Gemini 4 Hydrogen, effort high. If AGY credits run out, the owner's standing fallback is Codex `gpt-6-luna` max. You are the only writer.

**Governing order:** `docs/ops/prompts/WAVE-08_P6.md` Rev 2, specifically PHASE 3 and PHASE 4, with F7–F12, F14 and G9–G19. Also apply `WAVE-08_AMENDMENT-1.md`. The following parts of WAVE-08 apply unchanged: FROZEN, ALLOWED WRITES, LIMITS, STOP IF, GIT AND COST, the FIXTURE-ALIGNMENT RULE and the F14/G13 checkpoint rules. Do not repeat Phases 0–2.

## START STATE (verify before any write; STOP if different)

- Branch `p6/wave-08-p6` @ `ad86b67` (WAVE-08A accepted). Tested P6.1 and P6.3 source: `647bf93`.
- Clean working tree. No `meterproof` containers are running. `dataforge-postgres` is healthy and stays untouched.
- Commit this file together with your first Phase 3 commit.

## Scope

1. **PHASE 3, P6.2 observability** (rounds 0/3): F7, F8, F9 and F10, plus the alert-firing drills:
   - the `p6_trace` join graph;
   - a minimal Prometheus text exporter, with no edit to `prometheus_client`;
   - the optional `obs` compose profile, with Prometheus and Grafana pinned by digest;
   - live alert firing and resolution drills;
   - fixed-seed `p6_load` with the `n>=20` percentile guard;
   - 3 or more recovery trials;
   - 8 executed runbooks.
   Write the P6.2 receipt. CHECKPOINT.
2. **The PENDING P6.3 items:** SEC-13 obs and WAL drills, with WAL bounded to 128 MiB / 120 s as in the order. Update the P6.3 receipt and `docs/security/*` only for these items. Do not reopen accepted P6.3 controls.
3. **PHASE 4, P6.4 release and close:** run F11, then the full checks list, then F12 (the unsigned G6 packet) exactly as WAVE-08 PHASE 4 specifies.

## Carry-forward items from the WAVE-08A review (required)

- **C1, base-image CVEs.** Pinned `postgres:18.7` and `python:3.13.9-slim` carry HIGH and CRITICAL OS CVEs. Disposition them in P6.4 per G15: move to a patched digest-pinned image when one is available locally or obtainable without cost, or record per-CVE reachability and residual risk in the release notes and SECURITY_MATRIX. Do not apply a silent waiver.
- **C2, Linux semantics for the coverage reservation (R02).** Run `tests/security/test_p6_coverage_claims.py` and the F05 controls on Linux. Use the already-pinned local `python:3.13.9-slim` image with no new pulls, against the project Postgres. If that is not feasible without a new dependency or pull, record the reason, and keep the Windows-only limitation in the receipts.
- **C3, full writer regression.** The PHASE 4 "full integration (P2–P6)" step must be a fresh FULL run. Use the `full` profile (cdc and stream), `METERPROOF_SQL_DSN`, the P5 proof smoke flags and the healthy JAR `cbafb8fa…`, with every output root redirected under `wave08/` (G12). Reuse the FIX1 runner pattern at `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave08\fix1\run_f07_f09_regression.py`. Zero failures are required, and every skip must be justified. Record the tested SHA.
- **C4, historical integrity.** Take a per-file SHA-256 manifest of wave06, wave07, wave07b and the ledger before and after every Compose run. It must show 0 diffs.

## Evidence hygiene (lessons from WAVE-08A)

- Bind receipt hashes to git-object bytes. Verify them with `validate_receipt_hashes.py --ref <tested SHA>`. Keep the tested source SHA separate from docs commits.
- Every new control is failing-first or causal, with before and after logs under `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave08\wave08b\`.
- Run Python with `-B` or `PYTHONDONTWRITEBYTECODE=1`. If caches still appear and your sandbox blocks deleting them, record their paths and continue; do not STOP for that.
- Attribute decisions accurately. "Owner" means an explicit owner instruction; work-order directions are "advisor-directed".
- Claims stay local-demo only: no public deploy, and SYNTHETIC data only. INV-01..INV-12 go through the claims crosswalk with a negative control.

## Limits

- USD 0.
- No push, merge, signoff or PASS. The G6 receipt stays `PENDING_OWNER_SIGNOFF`.
- No provider, key or cloud calls. Never read `openrouter.env`.
- No host JDK.
- No new image pulls, except digest-pinned Prometheus and Grafana for the `obs` profile and a patched base image under C1, each recorded with its acquisition.
- wave06, wave07 and wave07b are read-only.
- Project-only teardown.

## Finish

**Report:** `D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-08B_EXECUTION_REPORT.md`, in the format of `docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md`. Refresh it at each CHECKPOINT with an exact RESUME_POINT. The last line must be `Result: READY_FOR_REVIEW` or `Result: STOPPED`.

**Final commit:** `docs(p6): WAVE-08 evidence and unsigned G6 packet`.
