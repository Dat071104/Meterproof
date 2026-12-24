ADVISOR GATE REVIEW — G5 (P5 differential verifier, mutations and MP-004) — READY_FOR_OWNER_SIGNOFF

Reviewed: branch `p5/wave-07-p5` @ `97a2cc5`, vs main @ `1f0286b`. Advisor review, 2026-12-05.

| Binding | Value |
|---|---|
| Executable freeze v3 | `2a4a2c7` |
| Freeze v5 (FIX1) | `64e9cdd` |
| Healthy JAR | `cbafb8fa4723f9428c4ed9ef33efd43cce549f7d196295c7e35c22f048e3220f` |

The advisor never signs. In `docs/gates/G5/G5_GATE_RECEIPT.md`, the status stays PENDING_OWNER_SIGNOFF, the owner block stays blank and the four release boxes stay unchecked.

## Subphase reviews

| Subphase | Review | Receipt |
|---|---|---|
| P5.1 | ACCEPT (`WAVE-07A_REVIEW.md`, including FIX1; FIX1 of WAVE-07B restored the legacy finalizer) | `docs/gates/G5/P5.1_receipt.md` |
| P5.2 | ACCEPT (`WAVE-07A_REVIEW.md`) | `docs/gates/G5/P5.2_receipt.md` |
| P5.3 | ACCEPT (`WAVE-07B_REVIEW.md`) | `docs/gates/G5/P5.3_receipt.md`, `T01..T12_receipt.md`, `RUN_MATRIX.md` |
| P5.4 | ACCEPT, plus the reviewer clean-env replay | `docs/gates/G5/P5.4_receipt.md`, `MP-004/`, `MP-004/REVIEWER_REPLAY.md` |

Co-advisor reviews (Sol xhigh, fresh session each time, read-only), all in `.meterproof/reports/`:

- WAVE-07A: 1 MAJOR, then 0.
- WAVE-07B: 1 MAJOR and 3 MINOR, then 0 MAJOR. N1 was fixed during the advisor review.
- The final state of both reviews has no open BLOCKER or MAJOR.

## Release-gate checklist (P5 card), with evidence

**All subphases have real evidence bound to source and artifact.**

- Every T01–T12 receipt binds the freeze SHA plus file and JAR hashes, and gives the original tested SHA for reused rows (R6 proof: 299 dependency hashes verified by the co-advisor).
- Full integration at v5: 165 passed / 0 failed / 0 skipped. Offline: 302 passed.
- P2 E2E, Docker Maven 27/0/0, the 13-case manual three-way parity, and the latest-JAR suite all ran on JAR `cbafb8fa…`.
- The reviewer clean-env MP-004 replay exited 0, and its business results are identical to the executor runs.

**Negative and failure paths are reported.**

- NOT_COMPARABLE: wrong LSN, offset, policy or correction window, and retired or missing ledgers.
- ERROR persistence: wrapper failures (WAVE-07A FIX1).
- INCOMPLETE vs UNDETERMINED: T08 and R1.
- Mutation: 8/8 engine mutants and 4/4 meta-mutants killed.
  - false-VERIFIED: 0.
  - Every mutant publication was blocked, with exact-key localization.
  - The causal crash control for T03 is included.
  - Stale CAS writes are refused: T09 and MP-004.
- No claim is made about provider-source completeness, global accuracy, production use or money saved. The claims audit is clean and its negative control was detected.

**Security, cost and scope.**

- USD 0.
- Local Docker only; no host JDK.
- No provider, key or cloud call; no push or merge.
- Pinned Gitleaks scans of history and tree are clean; the synthetic negative control returned exit 1, as intended.
- T12: application tenant isolation through the real API, using the authentication path.
- Teardown was project-only; `dataforge-postgres` was left untouched.
- Human review: the owner's signoff, below.

## Known limits the owner signs with

- **Scope.** The evidence is a finite, local SYNTHETIC/SANDBOX lab. VERIFIED applies only to declared sealed scopes. Transport is at-least-once with idempotent effects; there is no end-to-end exactly-once claim.
- **Changes to the frozen P5 behaviour made during G5 work:**
  - R1: INCOMPLETE on the P5 path only.
  - F-07B-1: late exclusions for all source kinds, in dbt and Java, with a new healthy JAR.
  - Amendment 3 / D-A3.8 (WAVE-07A): the provider-scope fact shape.

  All were decided by the advisor; the owner may override any of them.
- **Not measured or unproven:**
  - CDC ingestion lag and diff micro-timing are NOT_MEASURED.
  - Unbounded state TTL and cross-version checkpoint recovery are unproven.
  - The SQLite ledger is a local single-writer control, not a distributed fence.
  - T12 is not database row-level security.
- **Remote GitHub CI has not run on this branch.** Only the local CI-equivalent checks have run. Remote CI runs on push.
- **MINOR carry-overs.** The oracle keeps its legacy unpinned profile. `p4_cdc.py` has not been split. Five long Java lines remain.
- **Executors:**
  - WAVE-07A Phases 0–3: GPT-6.1 Sol medium.
  - WAVE-07A Phase 4 onward and all of WAVE-07B: Gemini 4 Hydrogen high.
  - Every round was reviewed by a fresh Sol xhigh session and by the advisor.

## Only the owner can

1. Sign G5 (PASS / CONDITIONAL / NO-GO) in the "Owner Block" of `docs/gates/G5/G5_GATE_RECEIPT.md`.
2. Authorize merging `p5/wave-07-p5` into main and pushing. Pushing also triggers remote CI.
3. Authorize the next milestone, which needs G5 signed.

Verdict: READY_FOR_OWNER_SIGNOFF.
