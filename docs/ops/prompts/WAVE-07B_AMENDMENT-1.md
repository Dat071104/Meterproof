# WAVE-07B Amendment 1 — dbt reference-cut test alignment with F-07B-1

Status: ADVISOR DECISION (2026-12-05). It answers the executor STOP `STOP_PHASE4_DBT_REFERENCE_CUT_ALLOWED_WRITES` at `911da8c`. The owner may override it. The rest of WAVE-07B Rev 2 is unchanged.

## Finding

The full integration run failed in `tests/integration/test_dbt_reference_cut.py::test_dbt_candidate_applies_as_known_at_to_every_source_kind`.

The fixture seeded by `tests/integration/test_dbt_seed_fixture.py` has three receipts observed after the cut:

| Receipt | Source kind |
|---|---|
| `app_late` | APP |
| `provider_late` | PROVIDER |
| `invoice_late` | INVOICE |

All three have a `first_observed_at` later than `as_known_at`. Even so, the test's expected `source_exclusions` lists only the INVOICE item. That expectation was written against the defective `source_kind = 'INVOICE'` filter, which was fixed under F-07B-1 (`f9d5b33`). P5_SEMANTICS_NOTE:62 requires the late-knowledge exclusion item for every source receipt. The test's own name also says the cut applies "to every source kind". The test expectation is stale; the business code is correct.

## Decision

**A1.1 — Allowed writes.** The executor may write to these two files only, and only for this alignment:

- `tests/integration/test_dbt_seed_fixture.py`
- `tests/integration/test_dbt_reference_cut.py`

**A1.2 — Allowed edits.**

- Add the canonical exclusion items for `app_late` and `provider_late` to the fixture's expected `source_exclusions`, at line 199, and to any sidecar or config copy, at line 385.
- Use exactly the P5_SEMANTICS_NOTE:62 format. Build each item the same way the existing `late_exclusion` is built, using each receipt's own identifier.
- Return the new items in the fixture dict so the test can assert on them.
- In the test, assert the exact set: invoice late, app late, provider late, plus the scope exclusion.

Do not change anything else:

- the seeded receipts;
- timestamps;
- amounts;
- other assertions;
- the billable, charge, spend or invoice expectations.

The money facts must stay identical. Late receipts never count toward any total.

**A1.3 — Independent cross-check.** Run the independent oracle on the same seeded fixture, or on its sealed export. Show that the oracle emits the same `source_exclusions` set. Record the result in the report, so the expectation is not derived only from dbt output.

**A1.4 — Failing-first evidence.** The existing full-integration failure (`wave07b/phase4/full-integration.log`) is the failing-before log. Rerun:

- the two tests, targeted;
- then the full integration suite.

**A1.5 — `METERPROOF_SQL_DSN`.** The skipped `test_sql_spike_round_half_even.py` test only needs `METERPROOF_SQL_DSN`. If the local project Postgres can serve it, set that variable to the same local project database and run the test. Otherwise keep it skipped and disclose the reason in the receipt.

**A1.6 — Commit and close.**

- Commit as `test(p5): align dbt reference-cut expectations with post-cut exclusions (F-07B-1)`, staging these two files plus this amendment by explicit path.
- This is a test-only change. Executable business code at freeze v3 stays unchanged.
- Record it as a successor freeze v4, with only the affected rows rerun: the full integration suite. State this in the R6 records.
- Then finish Phase 4:
  - the unsigned G5 packet;
  - PROJECT_STATUS;
  - HANDOFF;
  - final CI and hygiene checks;
  - teardown.
- End with `Result: READY_FOR_REVIEW`.
