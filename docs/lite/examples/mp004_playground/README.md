# MP-004 Lite Local Failure Playground Fixtures (`SYNTHETIC`)

**Origin:** `SYNTHETIC`. **Guarantee tier:** `LITE_LOCAL_EXPORT_ONLY`. **Core streaming replay
executed:** `false`. **Billing period:** `2026-11-01T00:00:00Z` to `2026-12-01T00:00:00Z`
(`UTC`, half-open `[start, end)`). **Policy version:** `mp004-v1`, `unit_price = 0.05 USD`,
`ROUND_HALF_EVEN`.

## Provenance (exact link, no execution claim)

These are minimal, reproducible **Lite local-export slices** derived from the synthetic MP-004
incident scenario documented by Core fixture `tests/fixtures/p5_mp004/mp004_incident.json`
(provider `openrouter`, generation `mp004-gen-a`, `mp004-gen-b`, retry-after-dropped-response
retry with `0.012 + 0.009 = 0.021 USD` provider spend and `0.05 USD` customer charge for one
billable logical request). They are **not** a Core Kafka/Debezium/Flink/CAS reproduction, do
not claim full Core execution, and contain no production data, provider keys, prompts,
completions, or personal data.

## Scenarios

| Scenario | Expected verdict | Expected exit | Boundary |
|---|---|---|---|
| `mp004-covered-billed` | `VERIFIED_LOCAL_SCOPE` | `0` | Attempt A dropped response linked to billed `mp004-gen-a` `0.012`; retry Attempt B success billed `mp004-gen-b` `0.009`; total `0.021000000000`; 1 billable logical request; customer charge `0.05`; invoice `0.05` reconciled. |
| `mp004-timeout-unlinked` | `UNDETERMINED` | `3` | True timeout `UNKNOWN_PROVIDER_OUTCOME` with no `provider_generation_id`; unknown is never zero. |
| `mp004-pricing-mismatch` | `MISMATCH` | `2` | Covered scope with invoice `0.06` vs policy-derived customer charge `0.05` (`invoice_difference`). |
| `mp004-partial-coverage` | `INCOMPLETE` | `3` | Same covered evidence run with declared `--partial provider-records`; partial export cannot verify. |

## Integrity and verification limits

- `MANIFEST.sha256` lists SHA-256 digests for every checked-in fixture file and this README.
- `products/lite/playground.py` embeds the same bytes so `meterproof playground` works from an
  installed wheel outside the repository; `tests/lite/test_l2_playground.py` proves byte parity.
- All data is synthetic. No Kafka broker, Debezium connector, Flink job/shadow, PostgreSQL WAL,
  or CAS publication is executed or claimed. Lite cannot detect an undeclared truncated export
  or establish global provider completeness.
