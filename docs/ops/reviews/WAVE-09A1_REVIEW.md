# ADVISOR REVIEW — WAVE-09A1 — CHANGES_REQUESTED

Reviewed: branch `p7/wave-09-p7` @ `0e05a1a` vs main @ `2d89bc0` (v1 preregistration lock `43874bf`).
Executors: Hydrogen (Phase 0, Step 0, P7.1), Luna max quota fallback (correct STOP on missing C4 after-state),
Hydrogen (Amendment 1 recovery, P7.2 v1 lock, Phase 4A). Report:
`<EVIDENCE_ROOT>/reports/WAVE-09A1_EXECUTION_REPORT.md`.
Co-advisor review (Sol xhigh, read-only): `<EVIDENCE_ROOT>/reports/WAVE-09A1_COADVISOR_REVIEW.md` —
CHANGES_REQUESTED, 11 MUST-FIX / 7 SHOULD. All findings accepted.

## Per-subphase verdicts

| Item | Verdict | Basis |
|---|---|---|
| Phase 0 records | APPROVE | order committed unchanged (`d123c84`), P7 IN_PROGRESS, DEC-0034 |
| Step 0 (`594e667`) | APPROVE | H15 contract met; byte-only repair (0x97 -> em dash, NUL -> 0); co-advisor: no finding |
| Amendment 1 (A1–A3) | APPROVE | late C4 bracket 0 diffs (one bracket, disclosed); per-SHA output + no-overwrite control; verify-docs log |
| P7.1 package | CHANGES_REQUESTED | co-advisor M8–M11, S3–S5, S7; advisor A1–A3 below |
| P7.2 v1 lock (`43874bf`) | CHANGES_REQUESTED, not executable | co-advisor M1–M7, S1, S2, S5, S6 |

## Checks I re-ran (advisor independent reproduction of `0e05a1a`, following docs/REPRODUCE.md)

Work root `<EVIDENCE_ROOT>/wave09/advisor-repro/` (fresh `git clone --no-hardlinks`, detached `0e05a1a`, fresh uv
env/cache and Maven `.m2`; no file from the working repo or earlier wave09 caches used as input).

| Step | Result |
|---|---|
| C4 before (p7_integrity capture) | exit 0; wave06 12,824 / wave07 76,157 / wave07b 80,623 / wave08 113,867; ledger `d272cf65…`; 1 secret excluded unread |
| ONLINE_BOOTSTRAP | exit 0, 4m19s; Flink JAR `cbafb8fa…` (= frozen G5 JAR); SMT JAR `0b337415…` (= executor's build) |
| OFFLINE_TIER_A | exit 0, 75.8s, 8/8 steps exit 0, `451 passed` |
| TIER_B | exit 0, 94.2s; probe 0.1.1 and rollback 0.1.0: /healthz, /readyz, list = 200 with matching release_version, SYNTHETIC report VERIFIED; no OOM; 0 leftover resources |
| verify-docs (Tier B inventory) | exit 0, diff_count 0 (subject to S3's narrower scope) |
| TIER_C (with frozen reference JAR) | exit 0, 489.1s; JAR BIT_REPRODUCIBLE (7,647 entries); MP-004 capsule 27/27 equal; no OOM; 0 leftover resources |
| C4 after + compare | exit 0, `integrity_match: true`, diff_count 0 (compare sha256 `d664b27d…`) |

Scope of this result: it reproduces the P7.1 execution claims at `0e05a1a` on the same workstation. It is NOT yet the
accepted independent verification, because the procedure needed reader-side knowledge (A1–A3 / M11). P7.1 independent
verification stays PENDING until FIX1 lands and the advisor reruns from the corrected REPRODUCE.md.

## Advisor findings (in addition to M1–M11, S1–S7)

- **A1 [MUST] docs/REPRODUCE.md:43,61** — no step enters the clone; `python -m tools.meterproof.p7_reproduce` only works
  when the reader guesses to `cd` into it. Same as M11.
- **A2 [SHOULD] tools/meterproof/p7_reproduce.py (Tier B summary)** — `tier-b-summary.json` records no per-step exit
  codes and no probe assertion results; a reader must open 10 logs and two probe JSONs to learn what passed.
- **A3 [MUST] docs/REPRODUCE.md:129 / Tier C** — the frozen reference JAR path is not given and is owner-local; JAR
  identity must be checkable against committed digest/inventory metadata (M11). Stale §5 "Observed Self-Reproduction
  Run" still cites the NOT_RETAINED 60.91s Tier A at `37e4ce9` (S5).

## Acceptance checks

| Check | Evidence | Status |
|---|---|---|
| Claims audit signoff-aware (D10/H15) | step0 logs; co-advisor | ok |
| REPRODUCE tiers executable by outside reader (D3/H11/H12) | advisor repro + A1/A3/M11 | missing |
| Evidence index binds receipt bytes completely (D3d/H14) | M8/M9 | missing |
| C4 per compose interval (D9/H17) | M10 | missing (late single bracket only) |
| P7.2 preregistration executable and correct (D4/H1–H10) | M1–M7 | missing |

## Owner decisions needed

None. Fix scope is within the approved order (USD 0, no new pulls, no push/merge/tag).

## Next

`docs/ops/prompts/WAVE-09A1_FIX1.md` (Hydrogen high): Part P = P7.1 hardening; Part L = replacement preregistration
lock v2 with orchestrator and at most two disclosed feasibility probes; v1 retained with DEVIATIONS.md. Then one
co-advisor review round of FIX1, advisor rerun of all P7.1 tiers from the corrected REPRODUCE.md, and only then
WAVE-09A2 (live cohort).
