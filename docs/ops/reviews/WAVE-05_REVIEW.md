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

---

# FIX1 RE-REVIEW — CHANGES_REQUESTED (FIX2 ordered)

Reviewed: FIX1 `68f4777..d661e5d` (production code) plus records `be6c905`, `6f7c1ad`. Advisor, 2026-12-03.
Primary review: read-only co-advisor GPT-6.1 Sol xhigh,
`D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-05_FIX1_COADVISOR_REVIEW.md` (git objects only).
Advisor overall check:
- Re-traced the residual F1 gap in code at `d661e5d`: `tools/meterproof/freeze_manifest.py:165-191` fetches only
  caller-selected receipt IDs, `:332-357` copies the whole-import coverage document from any selected row, and
  `core/publication/coverage.py:37-71` validates the coverage document against itself (expected vs received
  segments) but never against the candidate's sealed invoice events. Confirmed.
- Re-ran at `6f7c1ad` from a clean `git archive` export in a scratch venv (`uv sync --locked --all-groups`):
  `ruff check` (All checks passed), `ruff format --check` (136 files), `mypy` (117 files, no issues),
  `pytest tests/contracts tests/unit` (164 passed, 1 warning), `validate_overlay.py` (PASS structural),
  `check_adr_scores.py` (PASS). All exit 0. Integration/E2E not re-run by the advisor (executor: 102 integration on
  a fresh DB, 1 P2 E2E, logs under `.meterproof/wave05/fix-*`).

## Verdicts
| Finding | Verdict | Note |
|---|---|---|
| F1 BLOCKER | PARTIAL | missing-segment case now denied end to end (real test, no mocks); **residual BLOCKER R1** below |
| F2 MAJOR | RESOLVED | current obligations from admitted revisions; unresolved timeouts still deny |
| F3 MAJOR | PARTIAL | APP/provider exclusion aligned; **residual R2** (invoice period + cross-period timeouts) |
| F4 MAJOR | PARTIAL | attempt-only backfill + contradiction refusal correct; **new R3** downgrade race |
| F5 MINOR | RESOLVED | each negative control reaches its own guard |

## Residual / new findings
- **R1 [BLOCKER]** coverage is not bound to the candidate population: one import declares COMPLETE [A,B], the
  candidate selects only A's invoice receipt, SQL and oracle agree on A alone -> VERIFIED/publication on a population
  the coverage evidence does not describe (like-for-like source cut violated). No tampering required.
- **R2 [MAJOR]** SQL invoice aggregation has no effective-period predicate while the oracle filters by event time;
  SQL counts out-of-period unresolved timeouts, oracle does not. Both fail closed (false DIFFERENT, not false
  VERIFIED) but F3 asked for one policy.
- **R3 [MAJOR, cheap]** `0008` downgrade checks for populated coverage before taking a lock that excludes invoice
  writers -> a concurrent import can commit coverage that the DROP then discards.
- **R4 [MINOR]** test quality: the F1 missing-evidence case starts from an already INCOMPLETE import (would still
  pass if the persisted-evidence check were removed); F2 lacks a no-generation timeout control asserting the
  explicit UNDETERMINED verdict.

## Accepted as-is
`be6c905` E2E reset now drops only the disposable schema, guarded to opt-in localhost ports; production `0008`
downgrade refusal stays intact. Acceptable for an opt-in local harness.

## Process note
Two writers touched the D: checkout on 2026-12-02/03: the original FIX1 executor (reported `done` by Orca while
still running) finished and committed `be6c905`/`6f7c1ad`; the separately launched finisher detected it, stopped
and committed nothing. No data lost; the committed records are the accepted ones. Advisor rule kept: confirm idle by
rollout/file activity before launching a second session in the same checkout.

## Gate
`gate G3`: NOT_READY until R1-R3 close (R1 is an INV coverage blocker). No owner decision needed: local, USD 0,
same branch. Next: `docs/ops/prompts/WAVE-05_FIX2_CODEX.md`, then a short re-review and `gate G3`.

---

# FIX2 RE-REVIEW — CHANGES_REQUESTED (FIX3 ordered, small)

Reviewed: FIX2 `3d6444f..12cffd8` (code `6b963dc`). Advisor, 2026-12-03.
Primary review: read-only co-advisor Gemini 4 Hydrogen xhigh (the Codex reviewer hit its usage limit before
starting), `D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-05_FIX2_COADVISOR_REVIEW.md`.
Advisor overall check:
- Re-ran at `12cffd8` from a clean `git archive` export in a scratch venv: ruff check (pass), ruff format
  (140 files), mypy (121 files, no issues), contracts+unit (164 passed), validate_overlay (PASS structural),
  check_adr_scores (PASS). All exit 0. Integration/E2E not re-run (executor: 110 integration + 1 SQL rounding,
  1 P2 E2E).
- Confirmed R2-N1/R2-N2 in code: `fct_customer_charge.sql:19,60` derives `invoice_in_scope` from period-effective
  rows; `fct_provider_spend.sql:78` vs `independent_oracle/oracle.py:226` wording differs ("linked").
- Advisor finding R1b, traced at `tools/meterproof/freeze_manifest.py:332-345`: in-scope invoice imports are still
  derived from caller-selected rows, so an admitted second import for the same tenant/origin/billing period with
  zero selected rows is invisible to coverage and computation. The co-advisor read this as within the declared
  scope; the advisor does not: a period candidate that silently omits an admitted invoice import is not a
  like-for-like source cut.

| Item | Verdict |
|---|---|
| R1 BLOCKER | RESOLVED within an import (exact 3-way equality, real subset/positive controls); R1b remains at import level |
| R2 MAJOR | PARTIAL: R2-N1, R2-N2 |
| R3 MAJOR | RESOLVED (SHARE ROW EXCLUSIVE before check, held through DROP; real two-connection test) |
| R4 MINOR | RESOLVED; `6b963dc` canonical-payload fix justified, no frozen schema or migration creep |

## Remaining findings
- **R1b [MAJOR]** admitted invoice imports of the candidate's billing period that the candidate does not select are
  not sealed or checked.
- **R2-N1 [MAJOR]** an import whose lines are all out of period gives SQL `invoice_in_scope=false` vs oracle
  `counted_invoice_source_event_ids=[]` -> DIFFERENT; a naive fix risks NULL `invoice_delta` read as balanced
  (`verification.py`, `0007` `coalesce(..., 0) <> 0`) -> false VERIFIED. Must fix both sides together.
- **R2-N2 [MINOR]** unresolved-timeout wording differs between dbt and oracle -> false DIFFERENT on in-period
  generation-bearing timeouts; tests never asserted EQUAL there.

All fail closed today; none is an owner decision. Next: `docs/ops/prompts/WAVE-05_FIX3_CODEX.md`, then `gate G3`.

---

# FIX3 REVIEW — APPROVE (WAVE-05 closed for gate G3)

Reviewed: FIX3 `9397b0e..c0ac4dd` (S1 `36710a9`, S2 `56b6c14`, S3 `4a12ac2`, records `c0ac4dd`). Advisor, 2026-12-03.
Executor: Gemini 4 Hydrogen xhigh (Codex usage limit until 05:49). Review: advisor directly (diff is small; the
executor's model was not reused as reviewer).
Checks I re-ran at `c0ac4dd` from a clean `git archive` export in a scratch venv: ruff check (pass), ruff format
(142 files), mypy (123 files, no issues), contracts+unit (166 passed, 1 warning), validate_overlay (PASS
structural), check_adr_scores (PASS). All exit 0.
Executor evidence inspected (not re-run): `.meterproof/wave05/fix3-s{1,2,3}-before.exit` = 1 and `-after.exit` = 0
(failing-first chronology), `fix3-fresh-integration.log` 117 passed in 725.76s on a fresh DB, `fix3-final-e2e.log`
1 passed, migrate/ruff/format/mypy/overlay/ADR/hygiene/gitleaks dir+git/teardown all exit 0.

Findings:
- S1 RESOLVED: `fct_customer_charge.sql` derives in-scope invoices from cut membership with period-filtered
  `coalesce(sum, 0)` and `[]`; the oracle mirrors it independently (`has_in_cut_invoice`, stdlib only);
  `core/publication/verification.py` adds `INVOICE_NULL_AMOUNT_OR_DELTA` and an in-scope `invoice_matches` that
  requires non-NULL amount and delta == 0 (closes the NULL-delta false-VERIFIED path).
- S2 RESOLVED: one canonical wording ("no linked provider receipt") written separately in dbt and oracle; EQUAL
  asserted on in-period generation-bearing timeouts.
- S3 RESOLVED: `period_invoice_imports` (same REPEATABLE READ snapshot) seals all admitted imports of the billing
  period; the gate denies `UNDECLARED_INVOICE_IMPORT` unless all are declared and covered; real two-import controls.
- [MINOR, no action for G3] the oracle's `has_in_cut_invoice` also checks the billing-period label while dbt relies
  on the freezer's label validation (`manifest_support.py`); equivalent for frozen manifests, noted for P5 mutation
  tests. Pre-FIX3 sealed manifests lack `period_import_ids` and now fail closed (intended).

## Final per-subphase verdicts (supersedes the table at the top)
| Subphase | Verdict | Closing evidence |
|---|---|---|
| P3.1 temporal + revisions | APPROVE | F3/R2/S1/S2 parity fixes, F4/R3 ownership + 0008; `P3.1_receipt.md`, FIX1–3 receipts |
| P3.2 sealed bundle | APPROVE | F5 resolved; `P3.2_receipt.md` |
| P3.3 isolated replay | APPROVE | `P3.3_receipt.md` |
| P3.4 CAS publication | APPROVE | F1/R1/R1b/S3 coverage binding, F2 obligations, S1 NULL guard; `P3.4_receipt.md`, FIX1–3 receipts |

Owner decisions needed: G3 signoff only (see `docs/ops/reviews/G3_GATE_REVIEW.md`).
