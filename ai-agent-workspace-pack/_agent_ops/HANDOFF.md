# Current handoff: WAVE-09A1 PROTOCOL_REVIEW_REQUESTED (P7.1 recovery + P7.2 pre-registration lock)

## Status
active - 2026-12-08 (`WAVE-09A1` Phase 3a + Phase 4A ready for advisor/reviewer inspection on branch `p7/wave-09-p7`).

## Where things stand
- **A1-A4 (P7.1 evidence-gap recovery, completed at `2232ef5`, receipt updated at `062ce0d`, index rebuilt at `27fdee5`):**
  - Captured late C4 after-manifest `wave09/09a/p7.1/c4-after-late.json` + comparison `c4-compare-late.json` against `c4-before.json` (`integrity_match: true, diff_count: 0`, ledger SHA-256 unchanged, `0` Meterproof containers/volumes).
  - Added failing-first test + fixed `tools/meterproof/p7_reproduce.py` and `docs/REPRODUCE.md` (`2232ef5`) so all 4 tiers write under per-SHA subdirectories (`<tier>/<short-sha>/`) and refuse silent overwrite (`4 passed` unit tests).
  - Re-anchored clean-clone `OFFLINE_TIER_A` at `2232ef5` (`73.058s`, `440 passed`, offline reusing `wave09` uv cache) and offline `verify-docs` against retained Tier B inventory (`matched: true, diff_count: 0`).
  - Updated `docs/gates/G7/P7.1_receipt.md` (marking pre-`37e4ce9` / `37e4ce9` as `NOT_RETAINED`, `4684141` = `439 passed`, `2232ef5` = `440 passed`, independent verification `PENDING` per H19), closed `RISK-0027`, and validated `docs/evidence/evidence_index.v1.json`.
- **Phase 3a (P7.2 pre-registration lock committed at `43874bf01b88e0355ad50960e3a43e20e3f5257e`, tree `20158bbea6a23298be1d006f4ff738d6a85afa9a`):**
  - Created `docs/benchmark/PROTOCOL.md`, `docs/benchmark/labels.v1.json` (`75` inventoried, `30` primary independent = `10 SHOULD_VERIFY + 4 MUST_NOT_VERIFY + 3 SHADOW_DIVERGENT_REPORT_CORRECT + 12 MUST_ABSTAIN + 1 NOT_COMPARABLE`, `45` deduplicated/auxiliary/not-run per H8), `tools/meterproof/p7_bench_{baselines,meterproof,sql,collect,score,metrics,manifest}.py`, and unit tests (`tests/unit/test_p7_bench_{evaluators,protocol}.py`: `11 passed in 0.73s`).
  - Protocol-only receipt written to `docs/gates/G7/P7.2_receipt.md` (live benchmark cohort `NOT_RUN (pending WAVE-09A2)`).
  - **Flagged for advisor pre-09A2 review (`PROTOCOL.md` §6 & `P7.2_receipt.md`):** frozen `tests/mutation/{mutants,p5_mutants}.json` pin CRLF SHA-256s for 7 SQL/Flink mutants while `.gitattributes` checks out LF; `labels.v1.json` records both `expected_patch_sha256` and `expected_patch_lf_sha256`, and `p7_bench_sql.py:materialize_p7_mutant` handles both deterministically without altering frozen catalogs.

## Next step (for advisor / owner before WAVE-09A2)
1. Advisor independent verification of `P7.1` clean-clone reproduction (`docs/gates/G7/P7.1_receipt.md` remains `PENDING` until checked).
2. Advisor protocol review of `P7.2` pre-registration lock (`43874bf01b88e0355ad50960e3a43e20e3f5257e`) and LF/CRLF mutation catalog compatibility note.
3. Authorize `WAVE-09A2` to execute Phase 3b live benchmark cohort (`B0`/`B1`/`B2`/`MP`). Do not push, merge, tag, or mark G7/P7 PASS in `WAVE-09A1`.

## Prior consumed handoff: WAVE-09A1 Amendment 1 absorbed; resuming Phase 3a / 4A

## Status
consumed - 2026-12-08 (absorbed by AGY Gemini 4 Hydrogen under `docs/ops/prompts/WAVE-09A1_AMENDMENT_1.md` at `356caee`; A1–A4 P7.1 evidence-gap recovery completed and re-anchored at `2232ef5`).

## Prior stopped handoff (consumed): WAVE-09A1 STOPPED on missing P7.1 integrity evidence
STOPPED after quota fallback on 2026-12-08. Hydrogen stopped at 14:43 ICT because its AI credits were exhausted; Dat's authorized fallback executor Codex gpt-6-luna max continued. No surviving P7 runner was found. Branch `p7/wave-09-p7` remains at `7b3fdd7f7dcda586230642a238979c696ca00fc3`; no source files or gate receipts changed in the continuation.

## Finding
P7.1 evidence contains `c4-before.json` but no after-manifest or before/after C4 comparison. Tier B/C summaries record zero Meterproof containers/volumes after teardown, which does not establish protected wave/ledger integrity. The retained final Tier A log reports 439 passed at `4684141`, while the P7.1 receipt says 438; the separate Tier A run at `37e4ce9` (60.906s) has no retained summary. Current offline P7 tests (10 passed) and evidence-index validation pass, but do not repair those historical evidence gaps.

## Resume point
Advisor reviews whether the missing P7.1 C4 after-state and Tier A evidence can be established from existing artifacts without rerunning P7.1. Until then, do not start P7.2 Phase 3a or Phase 4A. If evidence cannot be recovered, issue a scoped recovery order. Before resuming, reverify branch/HEAD, runner identity, and project-only Docker ownership. No P7.2 files, teardown, final commit, push, merge, or signoff occurred in this continuation.

## Prior consumed handoff: G6 signed PASS; merge waits for green remote CI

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
