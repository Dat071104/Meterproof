# L2.1 — Narrow OpenRouter and LiteLLM Export Adapter Compatibility

**Scope:** Lite local-only conversion adapters (`products/lite/export_adapters.py`, CLI
`meterproof convert`). **Data origin:** all checked-in fixtures and examples are `SYNTHETIC`.
**Guarantee tier:** `LITE_LOCAL_EXPORT_ONLY`; `core_streaming_replay_executed: false`.
**Network/DB:** zero network calls, zero database connections, zero secret/env reads.

These adapters support only the exact versions and shapes below. They are **not** a universal
OpenRouter or LiteLLM exporter/importer claim: field availability differs by deployment,
model, proxy version, and logging configuration. Any other version, column, status, money
shape, timestamp shape, or unknown field fails closed with exit `4` and a sentinel-safe
single-line diagnostic. No input values, keys, raw paths, or secrets are echoed.

## CLI surface

```text
meterproof convert --format openrouter-generations --target provider-records \
  --input <export.json> --output <new-file.json>
meterproof convert --format litellm-spend-logs --target app-logs \
  --input <export.jsonl|export.csv|export.json> --output <new-file.jsonl>
meterproof convert --format litellm-spend-logs --target provider-records \
  --input <export.jsonl|export.csv|export.json> --output <new-file.json>
```

- Output is written atomically with no-clobber semantics; existing files, input aliases,
  UNC/device paths, control characters, and missing folders are refused with exit `4`.
- `openrouter-generations` only supports `--target provider-records`.
- `litellm-spend-logs` supports `--target app-logs` and `--target provider-records`.
- stdout prints only deterministic counters: `converted`, `skipped`, `duplicates_ignored`,
  `unattributed_timeouts`.
- Limits inherited from Lite adapters: 256 MiB per file, 1,000,000 rows per file, 1 MiB per
  record (provider JSON compact record; JSONL line bytes; CSV raw record bytes), duplicate JSON
  keys rejected, non-finite JSON numbers rejected, lone Unicode surrogates rejected.

## Format 1 — `openrouter_generations.v1` → `provider_records.v1`

### Accepted input

A JSON file with exactly one envelope:

```json
{"format":"openrouter_generations.v1","records":[{"...":"..."}]}
```

- Envelope keys must be exactly `format` and `records`; bare arrays/objects, missing or wrong
  `format`, unknown envelope keys, or non-array `records` exit `4`.
- Records are compact-checked at 1 MiB each and array-checked at 1,000,000 rows.
- Required record fields: `id`, `model`, `created_at` (strict RFC 3339 with explicit offset,
  no more than 6 fractional digits unless extra digits are trailing zeros), `total_cost`.
- Optional record fields: `provider_attempt_id`, `logical_request_id`, `status`,
  `cancelled` (boolean), `upstream_id`.
- Supported `status`: absent/blank, `completed`, `settled`, `cancelled`. Any other value
  exits `4`.
- `total_cost` is an unsigned fixed-point USD string (`^(0|[1-9][0-9]{0,11})(\.[0-9]{1,12})?$`):
  negative, float/JSON number, `NaN`, exponent/scientific notation, or malformed strings exit `4`.
- Forbidden sensitive fields fail closed without echoing the key or value: `prompt`,
  `completion`, `messages`, `api_key`, `authorization`, `headers`, and any other undeclared field.
- Control characters (`ord < 32` or `ord == 127`) in `id`, `provider_attempt_id`, and
  `logical_request_id` exit `4` without echoing the value.
- Duplicate `id`: identical mapped content counts once (`duplicates_ignored`); differing mapped
  content exits `4` (`duplicate conflicting id`).

Exact OpenRouter `cancelled` / `status` matrix (`total_cost` is validated before this mapping):

| `status` | `cancelled` absent/`false` | `cancelled` `true` |
|---|---|---|
| absent/blank | `PROVIDER_CONFIRMED_BILLED` at `total_cost` | `PROVIDER_CONFIRMED_NOT_BILLED` (null cost) when `total_cost == 0`, else `PROVIDER_CONFIRMED_BILLED` at `total_cost` |
| `completed` | `PROVIDER_CONFIRMED_BILLED` at `total_cost` | **exit `4`** (contradictory cancellation state) |
| `settled` | `PROVIDER_CONFIRMED_BILLED` at `total_cost` | **exit `4`** (contradictory cancellation state) |
| `cancelled` | `PROVIDER_CONFIRMED_BILLED` at `total_cost` (literal `total_cost == 0` yields a zero-amount billed row) | `PROVIDER_CONFIRMED_NOT_BILLED` (null cost) when `total_cost == 0`, else `PROVIDER_CONFIRMED_BILLED` at `total_cost` |

### Exact mapping to `provider_records.v1`

| Output field | Mapping |
|---|---|
| `schema_version` | `"provider_records.v1"` |
| `source_receipt_id` | `"or-gen-" + id` |
| `provider_generation_id` | `id` |
| `provider` | `"openrouter"` |
| `model` | `model` |
| `observed_at` | `created_at` (validated RFC 3339; original text retained) |
| `outcome` | `"PROVIDER_CONFIRMED_BILLED"` for non-negative cost; `"PROVIDER_CONFIRMED_NOT_BILLED"` **only** when `cancelled == true` and `total_cost == 0` |
| `provider_cost_usd` | `total_cost` formatted to exact 12 fractional digits (`Decimal`, never float) for billed rows; `null` for not-billed rows |
| `provider_attempt_id` | optional `provider_attempt_id` or `null` |
| `currency` | `"USD"` |

`logical_request_id`, `upstream_id`, and `status` are accepted/validated metadata and are not
persisted because `provider_records.v1` has no such fields. Output is a deterministic JSON
envelope `{"schema_version":"provider_records.v1","records":[...]}` readable by the existing
`provider_records.v1` parser.

## Format 2 — `litellm_spend_logs.v1` → `app_logs.v1` / `provider_records.v1`

### Accepted input

- JSONL/NDJSON (`.jsonl`, `.ndjson`): one JSON object per non-blank line, each carrying
  `"format_version": "litellm_spend_logs.v1"`.
- JSON envelope (`.json`): `{"format":"litellm_spend_logs.v1","records":[...]}` with exactly
  the envelope keys; record-level `format_version` is optional, but if the key is present it
  must be a non-empty string equal to `litellm_spend_logs.v1` (`null`/`""`/wrong values exit `4`).
  The envelope file is read once.
- CSV (`.csv`): header must include `format_version` plus required columns and is validated
  against the allowed field list and forbidden sensitive field list **before any row is read**;
  even a header-only CSV with `prompt` or an unknown column exits `4`. Every row's
  `format_version` cell must equal `litellm_spend_logs.v1`; unknown columns exit `4`.
- Required fields/columns: `request_id`, `call_type`, `startTime`, `endTime` (strict RFC 3339,
  `endTime >= startTime`), `model`, `custom_llm_provider`, `status`.
- Optional fields/columns: `spend` (nullable/blank), `logical_request_id`,
  `provider_attempt_id`, `provider_generation_id`, `timezone` (IANA name; absent/blank = `UTC`).
- Supported `status`: `success`, `failure`, `timeout`; any other value exits `4`.
- `spend`: absent/null/blank or unsigned fixed-point USD string; negative, JSON float, `NaN`,
  scientific notation, or malformed strings exit `4`.
- Forbidden sensitive fields (`messages`, `prompt`, `completion`, `api_key`, `headers`) and any
  undeclared field fail closed without echoing key or value.
- Control characters (`ord < 32` or `ord == 127`) in `request_id`, `logical_request_id`,
  `provider_attempt_id`, and `provider_generation_id` exit `4` without echoing the value.
- Duplicate `request_id`: identical normalized content counts once; differing content exits `4`.

### Exact mapping to `app_logs.v1`

| Output field | Mapping |
|---|---|
| `schema_version` | `"app_logs.v1"` |
| `source_receipt_id` / `source_event_id` | `"litellm-" + request_id` |
| `logical_request_id` | input `logical_request_id`, else `request_id` |
| `occurred_at` | `startTime` (validated RFC 3339; original text retained) |
| `timezone` | input `timezone`, else `"UTC"` |
| `outcome` | `success` → `APP_OBSERVED_SUCCESS`; `failure` → `APP_OBSERVED_FAILURE`; `timeout` → `UNKNOWN_PROVIDER_OUTCOME` |
| `provider` | `custom_llm_provider` |
| `model` | `model` |
| `provider_attempt_id` | input `provider_attempt_id`, else deterministic `"litellm-attempt-" + request_id` (required by `app_logs.v1`) |
| `provider_generation_id` | input `provider_generation_id` only when explicitly non-blank; **never fabricated**, omitted on timeouts without explicit evidence |

`call_type` is validated as a required non-blank string and not persisted (`app_logs.v1` has no
such field). CSV/JSONL output is compact JSONL; UTC `timezone` is always a valid IANA name.

### Exact mapping to `provider_records.v1`

A `PROVIDER_CONFIRMED_BILLED` row is emitted **only** when the input row has both an explicit
non-blank `provider_generation_id` and an explicit non-null/blank `spend` (non-negative Decimal).
Rows lacking either are skipped and counted in conversion metadata. Two distinct `request_id`
rows that carry the same `provider_generation_id` are rejected fail-closed with
`AuditError("litellm_spend_logs row ...: duplicate conflicting provider_generation_id")`,
so conflicting provider records are never written. The adapter never invents a provider
generation receipt or a zero provider cost on timeout.

`unattributed_timeouts` counts **unique normalized rows** (after identical-`request_id`
deduplication) with `status == "timeout"` whose explicit `provider_generation_id` is absent;
it does not count duplicates ignored or timeout rows that do carry an explicit generation (for
example a timeout row with an explicit generation but blank/null `spend` is skipped and
`converted=0`, yet it is not counted as an unattributed timeout because a generation link is
present). It is a row counter, not a provider-cost or completeness claim.

| Output field | Mapping |
|---|---|
| `schema_version` | `"provider_records.v1"` |
| `source_receipt_id` | `"litellm-prov-" + request_id` |
| `provider_generation_id` | explicit input `provider_generation_id` |
| `provider` | `custom_llm_provider` |
| `model` | `model` |
| `observed_at` | `endTime` (validated RFC 3339; original text retained) |
| `outcome` | `"PROVIDER_CONFIRMED_BILLED"` |
| `provider_cost_usd` | `spend` formatted to exact 12 fractional digits |
| `provider_attempt_id` | input `provider_attempt_id` when present (omitted otherwise; no invented link) |
| `currency` | `"USD"` |

Conversion metadata counters (`records_read`, `converted`, `skipped`, `duplicates_ignored`,
`timeouts`, `unattributed_timeouts`) are returned by the Python API and summarized on CLI stdout.

## Synthetic fixtures and limitations

- Fixtures: `tests/fixtures/lite/l2_adapters/` (`README.md`, `openrouter_generations.json`,
  `litellm_spend_logs.jsonl`, `litellm_spend_logs.csv`, `litellm_spend_logs_envelope.json`),
  all explicitly `SYNTHETIC`.
- Unsupported shapes are rejected fail-closed rather than guessed or silently repaired.
- The adapter is local conversion only; it does not call OpenRouter/LiteLLM, verify provider
  authenticity, prove export completeness, or replace Core source-cut evidence.
- No word "universal" support is claimed for any provider export version.
