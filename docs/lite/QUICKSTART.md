# METERPROOF Lite Quickstart

METERPROOF Lite is a local-only audit of user-supplied `app_logs.v1`, `provider_records.v1`,
`invoice_export.v1` and `policy.v1` files. It needs no cluster, account, Docker or network call.
Reports are tagged `LITE_LOCAL_EXPORT_ONLY` and `core_streaming_replay_executed: false`; they never
claim Core streaming replay, WAL/CDC, CAS publication or complete provider attribution.

**Requirements:** Python **3.13** and `uv` (for example `uv 0.11.20`; `uv venv --python 3.13` can
provide Python 3.13).

## Quick diagnostics and playground

- `meterproof --version` prints the package version, report schema id, and guarantee tier.
- `meterproof doctor` prints an offline readiness summary; `meterproof doctor --json` prints
  canonical JSON, and `meterproof doctor --output-report <new-local-file>` writes it atomically
  (no overwrite, no environment/secrets, zero network calls).
- `meterproof playground run --scenario all --output-dir <new-local-folder>` runs the four
  reproducible synthetic MP-004 scenarios.
- Full command reference, deterministic error catalog, and opt-in-only telemetry policy:
  `docs/lite/L3_2_ONBOARDING_DIAGNOSTICS_AND_ERROR_CATALOG.md`.

## 1. Build the wheel from the repository root

PowerShell and bash use the same command from the repository root:

```text
uv build --wheel --out-dir dist packaging/lite
```

This creates `dist/meterproof_lite-0.1.0-py3-none-any.whl` (distribution `meterproof-lite`,
import package `meterproof_lite`, command `meterproof`). Runtime dependencies are pinned `duckdb`,
`jsonschema`, `rfc3339-validator` and `tzdata`; the report schema is copied into the wheel at build
time from `contracts/jsonschema/lite_audit_report.v1.schema.json`.

## 2. Make a new folder outside the repository and copy the wheel + example

PowerShell:

```powershell
$demo = Join-Path $env:TEMP "lite-demo"
New-Item -ItemType Directory -Force -Path $demo | Out-Null
Copy-Item dist\meterproof_lite-0.1.0-py3-none-any.whl $demo
Copy-Item docs\lite\examples\synthetic\* $demo
Set-Location $demo
```

bash:

```bash
demo="$(mktemp -d)"
cp dist/meterproof_lite-0.1.0-py3-none-any.whl "$demo/"
cp docs/lite/examples/synthetic/* "$demo/"
cd "$demo"
```

## 3. Create and activate a clean environment, then install the wheel

PowerShell (commands are single-line; no backslash continuation):

```powershell
uv venv .venv-lite --python 3.13
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force
.\.venv-lite\Scripts\Activate.ps1
uv pip install .\meterproof_lite-0.1.0-py3-none-any.whl
```

bash (Linux/macOS and Git Bash on Windows):

```bash
uv venv .venv-lite --python 3.13
if [ -f .venv-lite/bin/activate ]; then source .venv-lite/bin/activate; else source .venv-lite/Scripts/activate; fi
uv pip install ./meterproof_lite-0.1.0-py3-none-any.whl
```

After activation, `meterproof` is on `PATH` in that shell.

## 4. Run the synthetic example

PowerShell (single line, no backslash continuation):

```powershell
meterproof --help
meterproof audit --app-logs .\app_logs.jsonl --provider-records .\provider_records.csv --policy .\policy.json --invoice .\invoice.csv --origin SYNTHETIC --output-json .\lite_report.json --output-html .\lite_report.html
```

bash:

```bash
meterproof --help
meterproof audit --app-logs ./app_logs.jsonl --provider-records ./provider_records.csv --policy ./policy.json --invoice ./invoice.csv --origin SYNTHETIC --output-json ./lite_report.json --output-html ./lite_report.html
```

The example is complete local synthetic evidence with one linked success, one confirmed billed
provider generation and a matching invoice, so it exits `0` with
`business_verdict: VERIFIED_LOCAL_SCOPE`. With no output option the command prints a short summary
to stdout. Use `deactivate` when finished.

## 5. Read the verdict and exit code

| Verdict / exit | Meaning |
|---|---|
| `VERIFIED_LOCAL_SCOPE` / `0` | The supplied files agree for this audit period within the declared local scope: declared coverage is complete, no unlinked timeout or warning exists, and (when supplied) the covered invoice matches the policy-derived customer charge. It does not claim global completeness. |
| `MISMATCH` / `2` | Covered app logs and covered invoice show an invoice amount differing from the policy-derived customer charge. Provider cost versus customer charge is normal provider/customer margin, not `MISMATCH`. |
| `INCOMPLETE` / `3` | A required source is uncovered/partial, no usable in-period rows exist, or a supplied invoice is partial, overlapping/non-matching, or fails the line-sum rule. |
| `UNDETERMINED` / `3` | Available local evidence cannot resolve attribution: unlinked timeout, unlinked attempt, unattributed provider spend, conflicting link or multiple generations for one attempt. |
| contract/input error / `4` | Missing/unreadable file, unsupported extension/version/currency/rounding, malformed JSON/CSV or money, invalid timezone/period/timestamp, duplicate conflicting identity/content, `--partial invoice` without `--invoice`, interrupted run, or output-path error. No verdict report is written. |

Every finding has a severity (`ERROR`/`WARNING`/`INFO`), a `summary`, sorted `source_ids` and an
actionable `suggestion`. The HTML report puts a plain-language result and next step first, then
findings most severe first, amounts (provider cost differing from customer charge is normal
margin), coverage/exclusions, and technical details. `null` totals mean "not established"; an
observed zero is displayed as zero (padding zeros are removed only when the exact value is
unchanged). The fixed template strictly escapes every dynamic value, includes a restrictive
Content-Security-Policy meta header, and has no script or remote resources.

## 6. Use your own data

Put your four files anywhere local and pass their paths. The required columns are:

**`policy.v1` — JSON object**

Required: `schema_version` (`policy.v1`), `policy_version`, `currency` (`USD`), `unit_price`
(fixed-point USD string), `rounding` (`ROUND_HALF_EVEN`), `period_start`, `period_end`
(RFC 3339 with explicit offset, `period_start < period_end`), `timezone` (IANA name).
Optional: `billing_period_id`, `effective_from`, `effective_to`, `description`.

Example row:

```json
{"schema_version":"policy.v1","policy_version":"my-v1","currency":"USD","unit_price":"0.05","rounding":"ROUND_HALF_EVEN","period_start":"2026-12-01T00:00:00Z","period_end":"2026-12-02T00:00:00Z","timezone":"UTC"}
```

**`app_logs.v1` — JSONL (one object per line) or CSV with header**

Required: `schema_version` (`app_logs.v1`), `source_receipt_id`, `source_event_id`,
`logical_request_id`, `occurred_at` (RFC 3339 with offset), `timezone` (IANA name), `outcome`
(`REQUEST_INTENT`, `APP_OBSERVED_SUCCESS`, `APP_OBSERVED_FAILURE`, or
`UNKNOWN_PROVIDER_OUTCOME`), `provider`, `model`; `provider_attempt_id` is required for every
outcome except `REQUEST_INTENT`.
Optional: `provider_generation_id`, `http_status` (integer 100–599), `latency_ms` (integer).

Example JSONL row:

```json
{"schema_version":"app_logs.v1","source_receipt_id":"r-1","source_event_id":"evt-1","logical_request_id":"req-1","occurred_at":"2026-12-01T10:00:00Z","timezone":"UTC","outcome":"APP_OBSERVED_SUCCESS","provider":"my-provider","model":"my-model","provider_attempt_id":"att-1"}
```

**`provider_records.v1` — JSON array, JSON envelope, or CSV with header**

JSON input is an array of records or an envelope with exactly one of `records` and
`provider_records` (an optional envelope `schema_version`, when present, must be
`provider_records.v1`).

Required: `schema_version` (`provider_records.v1`), `source_receipt_id`, `provider_generation_id`,
`provider`, `model`, `observed_at` (RFC 3339 with offset), `outcome`
(`PROVIDER_CONFIRMED_BILLED` or `PROVIDER_CONFIRMED_NOT_BILLED`); `provider_cost_usd` is required
fixed-point USD for a billed record and must be absent/null for a not-billed record.
Optional: `provider_attempt_id`, `currency` (`USD`).

Example row:

```json
{"schema_version":"provider_records.v1","source_receipt_id":"p-1","provider_generation_id":"gen-1","provider":"my-provider","model":"my-model","observed_at":"2026-12-01T10:00:05Z","outcome":"PROVIDER_CONFIRMED_BILLED","provider_cost_usd":"0.012","provider_attempt_id":"att-1","currency":"USD"}
```

**`invoice_export.v1` — CSV with header**

Required: `schema_version` (`invoice_export.v1`), `invoice_id`, `invoice_line_id`, `period_start`,
`period_end` (RFC 3339 with offset), `timezone`, `currency` (`USD`), `invoice_amount`
(fixed-point USD string).
Optional: `line_amount`, `provider_generation_id`, `provider`, `model`.

Example row:

```csv
invoice_export.v1,inv-1,line-1,2026-12-01T00:00:00Z,2026-12-02T00:00:00Z,UTC,USD,0.05,
```

**The three most likely errors and their fixes**

1. **Exit `4`, unsupported version / bad file shape.** Check `schema_version` and the file
   extension/format pair: app logs use `.jsonl`/`.ndjson`/`.csv`, provider records `.json`/`.csv`,
   invoice `.csv`, policy `.json`. JSON must be valid JSON (no duplicate keys, `NaN` or numbers where
   strings are required); CSV header names must match the required columns and every row must have
   the same number of columns.
2. **Exit `4`, malformed money or timestamp.** Money must be an unsigned fixed-point string such as
   `"0.05"` (no `-`, no leading zeros, no exponent, no JSON float). Timestamps need an explicit
   offset (`Z` or `+07:00`) and must not use `-00:00`. Non-zero digits beyond six fractional places
   are rejected: reduce nanosecond exports to microseconds yourself and own that rounding. Check
   the field named in the one-line diagnostic; it never echoes your input value.
3. **Exit `3`, `INCOMPLETE` or `UNDETERMINED`.** Read the verdict sentence, exclusions and findings.
   `INCOMPLETE` means a required source is missing/partial/outside the period or an invoice failed
   its period/line-sum rule; supply the complete export for the declared period. `UNDETERMINED`
   means a warning remains (unlinked timeout/attempt, unattributed provider cost, conflicting link
   or multiple generations); add provider-side evidence or reconcile the identifiers before
   relying on the result.

## 7. Known limits

- Local reports cannot prove source completeness beyond the supplied files and cannot detect an
  undeclared truncated export.
- Unlinked timeouts are never priced as zero; they stay unknown (`UNDETERMINED`/`INCOMPLETE`).
- Token-based customer pricing and historical provider corrections are unsupported in v1.
- Timestamps with a non-zero fractional digit beyond microseconds (more than 6 places) exit `4`
  in every timestamp field; trailing zeros are accepted. Nanosecond exports must be reduced by the
  user, who then owns the rounding.
- Provider usage token fields are not declared by L0.1/L0.2 and are ignored; they are not compared
  even when two records with the same `source_receipt_id` differ in those fields.
- Input limits (`meterproof --help` states them): 256 MiB per file, 1,000,000 rows per file, 1 MiB
  per record. For CSV the 1 MiB per-record limit applies to raw record bytes including quoted line
  breaks (a field up to the record limit is accepted); for provider JSON it applies to the compact
  serialized record; for app JSONL it applies to line bytes. The 256 MiB per-file limit covers
  JSON whitespace padding.
- Only local files are accepted; URLs, UNC/device paths, network calls, provider keys and telemetry
  are not part of the default path. Diagnostics name the role, row and declared field only (never
  the value, undeclared key, path or option text), are one line and contain no control characters.
- Output files are refused if empty, existing, aliasing an input or aliasing each other by real
  path; failed or interrupted runs leave no new report and no temporary file.
- External-user installation validation (`L1.4`) and PyPI publication (`L3`) are not claimed here.
