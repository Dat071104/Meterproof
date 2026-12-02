# WAVE-05 FIX3 — last P3 parity/coverage items before gate G3

Advisor, 2026-12-03. Small, pragmatic pass on the same branch; no over-engineering.

```text
@start-here Execute METERPROOF WAVE-05 FIX3 exactly as written below.
Branch p3/wave-05-p3.1-p3.4 @ 12cffd8 (+ docs/ops/reviews/WAVE-05_REVIEW.md modified and this file untracked;
commit both first: "docs(advisor): WAVE-05 FIX2 re-review + FIX3 order"). USD 0. No push/merge.
Model/effort are set by the advisor at launch; never block on your self-reported model name.
You are the ONLY writer in this checkout; if you see another session's edits, stop and report.
Read: the "FIX2 RE-REVIEW" section of docs/ops/reviews/WAVE-05_REVIEW.md and
D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-05_FIX2_COADVISOR_REVIEW.md (line evidence, fix directions).
Keep DEC-0021. dbt and the stdlib oracle stay independent implementations (oracle imports no production code).

Rules: additive only (no edits to 0001-0007, the 0008 upgrade path, frozen v1 schemas, or pipelines/sql_spike).
For each item: a failing real test first (or a mutation control), then the fix, then passing. One commit per item.

S1 R2-N1 MAJOR  invoice_in_scope comes from candidate membership in the source cut, not from period-effective
                rows, in both dbt (fct_customer_charge.sql) and oracle. An in-scope import with zero period-effective
                lines yields invoice_amount_usd = 0.00 and invoice_delta = 0 - customer_charge_usd on BOTH sides
                (same canonical scale). Defence in depth in core/publication/verification.py: an in-scope invoice
                with NULL invoice_amount_usd or invoice_delta can never be VERIFIED (fail closed, explicit reason).
                Real sealed tests: all-out-of-period import -> comparison EQUAL; non-zero charge -> not VERIFIED,
                publication denied, report/pointer unchanged; zero charge -> VERIFIED allowed.
S2 R2-N2 MINOR  Align the unresolved-timeout wording (fct_provider_spend.sql:78 vs oracle.py:226) by choosing one
                canonical text and writing it independently in each; assert comparison EQUAL on in-period
                generation-bearing timeouts in test_fix2_period.py and test_fix1_resolution.py.
S3 R1b MAJOR    The freezer seals, inside the same REPEATABLE READ snapshot, the set of ALL admitted INVOICE imports
                for the tenant/origin/billing period at the cut (invoice_scope.period_import_ids). The coverage gate
                denies UNDECLARED_INVOICE_IMPORT unless every one is in the candidate (with R1's exact per-import
                population). Real controls: two imports for the same period, candidate selects only import X in
                full -> denied, report/pointer unchanged; both selected -> publishes; an import for another period
                is ignored.

Finish: full fresh-DB integration, offline contracts+unit, P2 E2E, the T05/T06/T09/T10 set, ruff/format/mypy exactly
as .github/workflows/meterproof-ci.yml runs them, validate_overlay, check_adr_scores, strict hygiene, gitleaks.
Logs under D:\DATA_ENGINEER\METERPROOF\.meterproof\wave05\fix3-*. Update P3.1/P3.4 receipts, add
docs/gates/G3/WAVE-05_FIX3_receipt.md (manifest SHA, code SHA, expected/observed, negative controls, limits) and the
unsigned G3 packet; overwrite D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-05_FIX3_EXECUTION_REPORT.md and
refresh it after each item's commit (sessions may be cut). Tear down Meterproof Docker resources at the end.
```
