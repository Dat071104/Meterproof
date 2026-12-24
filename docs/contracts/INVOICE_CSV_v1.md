# Synthetic invoice CSV v1

This contract is for synthetic invoice fixtures and offline adapter tests. The
adapter assigns `origin: SYNTHETIC` to every resulting receipt. It does not
contact a provider or accept tenant identity from the CSV; the caller supplies
the trusted tenant namespace.

## Encoding and columns

The file is UTF-8 without a byte-order mark. The first row is the exact header
below, in this order. Rows use standard CSV quoting and must have seven fields.
Blank physical rows are ignored.

```csv
invoice_line_id,segment_id,billing_period_id,source_reference,invoice_amount_usd,occurred_at,first_observed_at
```

| Column | Meaning |
|---|---|
| `invoice_line_id` | Stable identifier for one source invoice line; becomes the source event suffix. |
| `segment_id` | Source partition identifier used to compare expected and received coverage. |
| `billing_period_id` | Opaque registered billing period; the adapter does not infer it from timestamps. |
| `source_reference` | Source export reference for this row. |
| `invoice_amount_usd` | Nonnegative decimal string matching `^(0|[1-9][0-9]{0,11})(\.[0-9]{1,12})?$`; the exact spelling is retained. |
| `occurred_at` | Source event time in RFC 3339 with an explicit timezone. |
| `first_observed_at` | Synthetic observation time in RFC 3339 with an explicit timezone. |

Amounts are parsed with `Decimal`; exponent notation, signs, binary floats,
rounding and out-of-range values are rejected. No timestamp or billing period is
inferred from another field.

## Receipt mapping and coverage

Each row becomes an `INVOICE` / `INVOICE_OBSERVED` source receipt with
`logical_request_id: null`, the supplied tenant namespace, and no provider
fields. `source_event_id` is `invoice-event-<invoice_line_id>`. The
`source_receipt_id` is a deterministic SHA-256 over the canonical mapped row,
so an identical duplicate line yields the same receipt identity.

The caller supplies the expected segment IDs. Coverage JSON records expected,
received and missing segments, exclusions with enumerated exception codes,
row-level `occurred_at` and `first_observed_at`, origin, evidence state, and the
SHA-256 of the input file bytes. A missing expected segment is `INCOMPLETE`.
Coverage records evidence state only; it does not claim invoice reconciliation
or verification.

The adapter logs counts and evidence state only. It does not log CSV rows,
source references, amounts, prompts, completions, token values or keys.
