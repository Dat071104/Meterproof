# ADVISOR REVIEW — WAVE-05 (P3.1–P3.4) — CHANGES_REQUESTED

Reviewed: `p3/wave-05-p3.1-p3.4` source @ `5c5cd2b` (packet/merge commits up to `7922600`) vs `686fd44`.
Advisor, 2026-12-02. Primary review: read-only co-advisor GPT-6.1 Sol xhigh,
`D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-05_COADVISOR_REVIEW.md` (git objects only, no execution).
Advisor overall check: re-traced finding 1 in code (`core/publication/coverage.py:37-42`,
`services/ingestion_api/invoice_imports.py:58-66`: the importer's coverage status / missing segments are never
persisted or sealed; the gate compares export hashes only). Findings 2–4 accepted on the reviewer's line evidence.
Executor evidence (not re-run by the advisor): 153 offline, 94 integration (exit 0), 1 P2 E2E (exit 0), T10 six equal
digests, T05/T06/T09 real-DB runs; logs under `.meterproof/wave05/`.

## Per-subphase verdicts
| Subphase | Verdict | Reason |
|---|---|---|
| P3.1 temporal + revisions | CHANGES_REQUESTED | F3 (SQL vs oracle exclusion policy across periods), F4 (0005 ownership backfill misses attempt-only bindings) |
| P3.2 sealed bundle | APPROVE with MINOR F5 | canonical descriptor, atomic no-overwrite, lifecycle triggers hold; F5 tightens negative controls |
| P3.3 isolated replay | APPROVE | namespace isolation, denied live read, N=5+concurrent+post-mutation digests equal, policy-v2 NOT_COMPARABLE |
| P3.4 CAS publication | CHANGES_REQUESTED | machinery sound (fence before compute, single-row CAS, rollback, T05/T06/T09 real); F1 BLOCKER and F2 sit in the coverage gate that guards it |

## Findings (detail and fixes in the co-advisor report)
- **F1 [BLOCKER]** known missing invoice segments are lost before the gate -> VERIFIED/publication possible on an
  INCOMPLETE declared scope (INV coverage / "VERIFIED only within a declared scope").
- **F2 [MAJOR]** historical timeout/unlinked lists permanently deny coverage after a valid resolution/correction.
- **F3 [MAJOR]** dbt and oracle disagree on out-of-period exclusions -> full candidate DIFFERENT on the midnight case.
- **F4 [MAJOR]** 0005 ownership backfill ignores attempt-only generation bindings from 0004.
- **F5 [MINOR]** three sealed-bundle negative controls fail at the canonical-bytes check before the guard they name.

## What holds
CAS/fence/rollback, guarded provenance and candidate-derived money (0007), real T05/T06/T09/T10, independent oracle
(stdlib, no production imports), frozen 0001–0004 + v1 schemas + SQL spike unchanged, bounded claims (Flink NOT_RUN,
no completeness/exactly-once). G1 condition CLOSED by the owner (merged from main at `1817047`).

## Owner decisions needed
None for the fix; it is local, USD 0, same branch.

## Next
Execute `docs/ops/prompts/WAVE-05_FIX1_CODEX.md`; then a light re-review and `gate G3`.
