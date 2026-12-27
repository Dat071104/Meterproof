# L2.4 — Minimal Reproducible MP-004 Local Failure Playground

**Origin:** `SYNTHETIC` only. **Guarantee tier:** `LITE_LOCAL_EXPORT_ONLY`.
**Core streaming replay executed:** `false`. **Cost:** `USD 0`, offline, zero Docker containers,
zero network/API/LLM calls, zero `.env`/key file reads.

This playground reproduces four controlled MP-004-compatible **Lite local-export** failure
scenarios with the installed Lite CLI or Python SDK — no Kafka, Debezium, Flink, PostgreSQL WAL,
or CAS publication cluster is required or claimed.

## Provenance

The versioned fixture slices live in `docs/lite/examples/mp004_playground/` with
`MANIFEST.sha256` and `README.md`. They are derived from the synthetic MP-004 incident scenario
in Core fixture `tests/fixtures/p5_mp004/mp004_incident.json` (billing period `2026-11-01` UTC,
`policy_version: mp004-v1`, `unit_price: 0.05 USD`, `ROUND_HALF_EVEN`, `openrouter` provider,
`mp004-gen-a` = `0.012 USD`, `mp004-gen-b` = `0.009 USD`, one billable logical request, customer
charge `0.05 USD`). They are **not** a Core Kafka/Debezium/Flink/CAS reproduction and contain
no production data, provider keys, prompts, completions, or personal data.

Two Lite adaptations are explicit: `mp004-timeout-unlinked` includes one synthetic
`PROVIDER_CONFIRMED_NOT_BILLED` row (`mp004-timeout-gen-0`) so `provider_records_covered` is
`true` (yielding `UNDETERMINED` rather than `INCOMPLETE`), and `mp004-covered-billed` embeds the
settled `v1` cost `0.009` directly without replaying a `v0->v1` late correction.

`products/lite/playground.py` embeds the exact fixture bytes so `meterproof playground` works
from a standalone installed wheel outside the repository. Fixture parity is enforced by
`tests/lite/test_l2_playground.py` (`path.read_bytes() == embedded_bytes`), and the manifest
SHA-256 values are verified offline:

```text
cd docs/lite/examples/mp004_playground
sha256sum -c MANIFEST.sha256
```

## Reproduction commands

```text
meterproof playground list
meterproof playground run --scenario all --output-dir ./meterproof-playground-out
meterproof playground run --scenario mp004-covered-billed --output-dir ./pg-covered
meterproof playground run --scenario mp004-timeout-unlinked --output-dir ./pg-timeout
meterproof playground run --scenario mp004-pricing-mismatch --output-dir ./pg-mismatch
meterproof playground run --scenario mp004-partial-coverage --output-dir ./pg-partial
```

- `playground list` prints each scenario with `origin=SYNTHETIC`, expected verdict, expected
  exit code, `guarantee_tier=LITE_LOCAL_EXPORT_ONLY`, and
  `core_streaming_replay_executed=false`.
- `playground run` refuses to overwrite an existing non-empty output directory/file (exit `4`,
  no partial artifacts). It materializes each scenario slice into
  `<output-dir>/<scenario>/{app_logs.jsonl,provider_records.json,policy.json,invoice.csv}`,
  runs `audit_local` locally using DuckDB with SQLite fallback, writes deterministic
  `report.json` and `report.html`, and writes a top-level deterministic `playground_summary.json`.
  It exits `0` only when every observed verdict and exit code matches the expected pair, and
  prints `match=true` summary lines with no local absolute paths or secrets.

## Expected vs observed snapshot (executed locally)

| Scenario | Expected verdict / exit | Observed verdict / exit | Observed key evidence |
|---|---|---|---|
| `mp004-covered-billed` | `VERIFIED_LOCAL_SCOPE` / `0` | `VERIFIED_LOCAL_SCOPE` / `0` | Attempt A dropped response linked to billed `mp004-gen-a` `0.012` + retry Attempt B billed `mp004-gen-b` `0.009` = `known_provider_spend: 0.021000000000`; `billable_units: 1`; `customer_charge: 0.05`; `invoice_amount: 0.050000000000`; invoice reconciled; findings none; one `REQUEST_INTENT` exclusion disclosed. |
| `mp004-timeout-unlinked` | `UNDETERMINED` / `3` | `UNDETERMINED` / `3` | Genuine timeout `UNKNOWN_PROVIDER_OUTCOME` with no `provider_generation_id`; `unlinked_timeouts_count: 1`; `known_provider_spend: 0.000000000000` (confirmed provider not-billed evidence, not timeout pricing); findings `unlinked_timeout` + `unlinked_not_billed`; **unknown != 0**. |
| `mp004-pricing-mismatch` | `MISMATCH` / `2` | `MISMATCH` / `2` | Covered scope; `known_provider_spend: 0.020000000000`; `billable_units: 1`; `customer_charge: 0.05`; `invoice_amount: 0.060000000000`; finding `invoice_difference` (`ERROR`) only. |
| `mp004-partial-coverage` | `INCOMPLETE` / `3` | `INCOMPLETE` / `3` | Same covered evidence with declared `--partial provider-records`; `provider_records_covered: false`; `known_provider_spend: 0.021000000000` (partial known value, not complete scope); finding `coverage_gap` (`WARNING`); partial-provider exclusion disclosed. |

Observed summary output shape (deterministic, no paths/secrets):

```text
scenario=mp004-covered-billed expected_verdict=VERIFIED_LOCAL_SCOPE observed_verdict=VERIFIED_LOCAL_SCOPE expected_exit=0 observed_exit=0 match=true origin=SYNTHETIC guarantee_tier=LITE_LOCAL_EXPORT_ONLY core_streaming_replay_executed=false
scenario=mp004-timeout-unlinked expected_verdict=UNDETERMINED observed_verdict=UNDETERMINED expected_exit=3 observed_exit=3 match=true origin=SYNTHETIC guarantee_tier=LITE_LOCAL_EXPORT_ONLY core_streaming_replay_executed=false
scenario=mp004-pricing-mismatch expected_verdict=MISMATCH observed_verdict=MISMATCH expected_exit=2 observed_exit=2 match=true origin=SYNTHETIC guarantee_tier=LITE_LOCAL_EXPORT_ONLY core_streaming_replay_executed=false
scenario=mp004-partial-coverage expected_verdict=INCOMPLETE observed_verdict=INCOMPLETE expected_exit=3 observed_exit=3 match=true origin=SYNTHETIC guarantee_tier=LITE_LOCAL_EXPORT_ONLY core_streaming_replay_executed=false
```

## Guarantee Boundaries

- **SYNTHETIC data only:** every fixture and embedded payload is labeled `SYNTHETIC`; there are
  zero `PRODUCTION`/`PILOT` claims, zero money-saved claims, and zero external adoption claims.
- **No Kafka:** no broker, topic, offset vector, or delivery protocol is started or verified.
- **No Debezium / WAL CDC:** no database connection, logical replication slot, snapshot, or
  source-cut proof exists; Lite cannot detect an undeclared truncated export.
- **No Flink / streaming replay:** no Flink job, keyed state, checkpoint, watermark, or
  `core_streaming_replay_executed` evidence; `core_streaming_replay_executed` is always `false`.
- **No independent oracle/differential replay:** this is the local Lite engine reporting its own
  local results, not Core SQL/dbt-vs-Flink-vs-oracle comparison.
- **No CAS publication:** reports are ordinary local files with no immutable version pointer,
  no Core publication guarantee, and no global report-version claim.
- **Unknown != 0:** unlinked timeouts stay `UNKNOWN_PROVIDER_OUTCOME` with no fabricated
  generation/cost and yield `UNDETERMINED` (or `INCOMPLETE` when coverage is missing); partial
  exports stay `INCOMPLETE`. None are marked verified.
- The recovered `0.05 USD` customer charge and `0.021000000000 USD` provider spend describe only
  this synthetic local slice, not production billing accuracy or provider completeness.
