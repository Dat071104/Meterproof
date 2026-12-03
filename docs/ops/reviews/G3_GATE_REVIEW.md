ADVISOR GATE REVIEW — G3 (P3 Temporal correctness, immutable replay and safe publication) — READY_FOR_OWNER_SIGNOFF

Reviewed: branch `p3/wave-05-p3.1-p3.4` @ `c0ac4dd` (code `4a12ac2`) vs main @ `21f2ed1`. Advisor, 2026-12-03.
Never signed by the advisor; `docs/gates/G3/G3_GATE_RECEIPT.md` status untouched.

## Subphase reviews
| Subphase | Review | Receipt |
|---|---|---|
| P3.1 | APPROVE (`WAVE-05_REVIEW.md`, FIX3 section) | `docs/gates/G3/P3.1_receipt.md` |
| P3.2 | APPROVE | `docs/gates/G3/P3.2_receipt.md` |
| P3.3 | APPROVE | `docs/gates/G3/P3.3_receipt.md` |
| P3.4 | APPROVE | `docs/gates/G3/P3.4_receipt.md` |
Fix rounds: `WAVE-05_FIX1_receipt.md`, `WAVE-05_FIX2_receipt.md`, `WAVE-05_FIX3_receipt.md` (all executed, failing-first).

## Release-gate checklist (P3 card) with evidence
- All subphases have real, executed evidence linked to this commit/source: FIX3 receipt pins code `4a12ac2`;
  117 integration on a fresh DB incl. T05/T06/T09/T10, 1 P2 E2E, offline 166; logs `.meterproof/wave05/fix3-*`.
  Advisor re-ran the offline + CI-equivalent static set at `c0ac4dd` (all exit 0).
- Negative/failure paths reported: every F/R/S item has a before-failure or mutation control; MP-004 stays
  DIFFERENT on the two seeded fields; coverage gaps deny publication with report/pointer unchanged.
  No completeness, exactly-once, Flink or savings claim (Flink NOT_RUN; that is P4).
- Security, cost, scope: USD 0 for WAVE-05 and all fixes; gitleaks dir+git and strict hygiene exit 0; frozen
  0001–0007, v1 schemas and SQL spike unchanged; agent reviews recorded (Sol xhigh FIX1, Hydrogen xhigh FIX2,
  advisor FIX3). Human review: the owner's signoff below.
- G1 dependency: non-zero provider cost condition CLOSED by the owner (G1 stays CONDITIONAL_GO).

## Known limits the owner signs with
- Full GitHub CI has not run on this branch (local CI-equivalent only); it runs on push to main.
- Legacy invoice imports without coverage evidence, and pre-FIX3 sealed manifests, fail closed (by design).
- Open risks RISK-0021/RISK-0024 remain recorded in the risk register.
- FIX3 was executed by Gemini 4 Hydrogen; reviewed by the advisor and independently confirmed by a read-only
  co-advisor (GPT-6.1 Sol xhigh, 2026-12-03): APPROVE, G3 code readiness YES, no BLOCKER
  (`D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-05_FIX3_COADVISOR_REVIEW.md`). Two MINOR follow-ups carried
  to P5 (no G3 impact): a forced-EQUAL NULL control without the counted-IDs marker (plus amount-only/delta-only), and
  the fail-closed cross-period unlinked-provider parity edge (SQL `fct_provider_spend.sql:90-118` vs oracle period
  filter) which can only yield DIFFERENT, never VERIFIED.

## Only the owner can
1. Sign G3 (PASS / CONDITIONAL / NO-GO) in `docs/gates/G3/G3_GATE_RECEIPT.md` "Owner decision".
2. Authorize merging `p3/wave-05-p3.1-p3.4` into main and pushing.
3. Authorize the next wave (P4 needs G3 signed; L0 is open since G2).

Verdict: READY_FOR_OWNER_SIGNOFF.
