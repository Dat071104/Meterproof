# WAVE-05 FIX1 — co-advisor findings F1–F5

Advisor, 2026-12-02. One pragmatic pass on the same branch; no over-engineering.

```text
@start-here Execute METERPROOF WAVE-05 FIX1 exactly as written below.
Branch p3/wave-05-p3.1-p3.4 @ 7922600 (+ this file and docs/ops/reviews/WAVE-05_REVIEW.md untracked; commit both
first: "docs(advisor): WAVE-05 review + FIX1 order"). Executor gpt-6.1-sol medium. USD 0. No push/merge.
Read: docs/ops/reviews/WAVE-05_REVIEW.md and D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-05_COADVISOR_REVIEW.md
(findings 1-5 with line evidence and fix directions; follow them).

Rules: additive only (new migration 0008 if storage changes; never edit 0001-0007 or the frozen v1 schemas). For each
finding: a failing real test first (or a mutation control), then the fix, then passing. One commit per finding.

F1 BLOCKER  Persist and seal the importer's typed coverage evidence (status, expected/received/missing segments, bound
            to export hash + declared scope); the coverage gate denies on missing/incomplete/absent evidence. Real control:
            importer -> persistence -> sealed replay -> publisher with one absent declared segment => publication denied,
            no report/pointer movement; plus a missing-evidence case.
F2 MAJOR    Coverage uses CURRENT unresolved obligations at the cut (from admitted revision/anchor selection and explicit
            resolution), keeping historical lists as history. Sealed cases: timeout -> attributable provider evidence;
            unlinked -> linked correction; old cuts unchanged; truly unresolved cuts still denied.
F3 MAJOR    One exclusion policy for out-of-period/cross-period evidence, implemented independently in dbt and oracle
            (document it in the P3.1 receipt). Run the real sealed dbt path + oracle on midnight, half-open boundary and
            unlinked->linked cases in both periods, comparing ALL canonical fields => SAME.
F4 MAJOR    Migration 0008 validates/backfills ownership from attempts UNION receipts under the advisory-lock protocol,
            refusing contradictory predecessor state before any change. Test attempt-only populated 0004 -> head, then
            competing-owner admission (raw SQL + API, linked and unlinked) rejected before receipt/outbox/revision insert.
F5 MINOR    Make each sealed-bundle negative control reach its own guard (same-length byte flip; canonical descriptor with
            bad digest; canonical descriptor with valid digest and unsafe path); assert the reason.

Finish: full fresh-DB integration, offline contracts+unit, P2 E2E, the T05/T06/T09/T10 set, ruff/format/mypy exactly
as .github/workflows/meterproof-ci.yml runs them, validate_overlay, hygiene, gitleaks. Update P3.x receipts and the
unsigned G3 packet; overwrite D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-05_FIX1_EXECUTION_REPORT.md and
refresh it after each finding's commit (sessions may be cut). Tear down Docker at the end.
```
