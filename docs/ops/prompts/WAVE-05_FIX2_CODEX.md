# WAVE-05 FIX2 — FIX1 residuals R1–R4

Advisor, 2026-12-03. One pragmatic pass on the same branch; no over-engineering.

```text
@start-here Execute METERPROOF WAVE-05 FIX2 exactly as written below.
Branch p3/wave-05-p3.1-p3.4 @ 6f7c1ad (+ docs/ops/reviews/WAVE-05_REVIEW.md modified and this file untracked;
commit both first: "docs(advisor): WAVE-05 FIX1 re-review + FIX2 order"). USD 0.
Model/effort are set by the advisor at launch and verified in the Codex rollout; never block on your self-reported
model name. No push/merge. You are the ONLY writer in this checkout; if you see another session's edits, stop and report.
Read: the "FIX1 RE-REVIEW" section of docs/ops/reviews/WAVE-05_REVIEW.md and
D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-05_FIX1_COADVISOR_REVIEW.md (R1=F1 residual, R2=F3 residual,
R3=N1, R4=test-quality notes; line evidence and fix directions there). Keep DEC-0021 ([start,end) on money,
period filtering is not an incompleteness exclusion, unresolved obligations fail closed).

Rules: additive only (new migration 0009 only if storage must change; never edit 0001-0008 or frozen v1 schemas).
For each item: a failing real test first (or a mutation control), then the fix, then passing. One commit per item.

R1 BLOCKER  Bind invoice coverage to the candidate population. The freezer derives the invoice population itself:
            for every in-scope import, ALL admitted invoice receipts/events of that import at the snapshot, sealed as
            invoice_scope.event_ids_by_import_id (do not trust a caller subset). The coverage gate denies
            (INVOICE_POPULATION_MISMATCH) unless, per import, sealed event IDs == the candidate's sealed invoice
            receipts == the coverage document's received event identities. Period filtering then happens in
            SQL/oracle as ordinary DEC-0021 filtering. Real control: one import COMPLETE [A,B], caller selects only A
            -> importer -> DB -> sealed dbt/oracle -> publisher denies, report count and pointer unchanged; plus a
            positive control where A+B are both admitted and publication succeeds.
R2 MAJOR    Apply DEC-0021 to invoices and timeouts, independently in dbt and oracle: invoice money uses the
            half-open period predicate on event time; candidate unresolved_items are period-scoped in both (the
            cut-level external_provider_scope obligation stays and still denies). Real sealed full-field SAME on:
            invoice line exactly at end/start, out-of-period invoice line in a period-labelled import, November
            unresolved timeout in a December cut (publication still denied by coverage), resolved timeout.
            Update the P3.1 receipt policy text and DEC-0021 (append, do not rewrite history).
R3 MAJOR    0008 downgrade: lock invoice_imports against writers (e.g. SHARE ROW EXCLUSIVE or stronger) BEFORE the
            populated-coverage check and hold it through the DROP, in one transaction (new migration only if the
            fix cannot live in 0008's downgrade path without changing upgrade semantics; explain the choice).
            Tests: two-connection race (insert vs downgrade -> either insert blocked/excluded or downgrade refuses;
            no evidence lost, version consistent), serial populated refusal, NULL-only downgrade/re-upgrade.
R4 MINOR    F1 missing-evidence control: start from an otherwise COMPLETE import whose durable coverage is NULL
            (legacy), freeze+seal it, assert ABSENT_INVOICE_COVERAGE specifically. F2: add a no-generation timeout
            control asserting the explicit UNDETERMINED verdict, including a later revision that removes linkage.

Finish: full fresh-DB integration, offline contracts+unit, P2 E2E, the T05/T06/T09/T10 set, ruff/format/mypy exactly
as .github/workflows/meterproof-ci.yml runs them, validate_overlay, check_adr_scores, strict hygiene, gitleaks.
Logs under D:\DATA_ENGINEER\METERPROOF\.meterproof\wave05\fix2-*. Update P3.1/P3.4 receipts, add
docs/gates/G3/WAVE-05_FIX2_receipt.md (manifest SHA, code SHA, expected/observed, negative controls, limits) and the
unsigned G3 packet; overwrite D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-05_FIX2_EXECUTION_REPORT.md and
refresh it after each item's commit (sessions may be cut). Tear down Meterproof Docker resources at the end.
```
