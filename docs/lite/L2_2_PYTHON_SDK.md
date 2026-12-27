# L2.2 — Minimal Typed Local-Only Python SDK

**API version:** `SDK_API_VERSION = "0.1.0-dev"` (package distribution `meterproof-lite`,
import package `meterproof_lite`, local-only). **Data origin:** synthetic tests/examples are
`SYNTHETIC`; the SDK performs zero network calls, zero database connections, and reads only
explicit local input files.

## Typed API reference

```python
from meterproof_lite import (
    SDK_API_VERSION,
    GUARANTEE_TIER,
    LITE_PACKAGE_VERSION,
    LITE_REPORT_SCHEMA_ID,
    AuditError,
    AuditRequest,
    AuditResult,
    ConvertResult,
    audit_local,
    convert_export,
)
```

### `audit_local(...) -> AuditResult`

```python
audit_local(
    app_logs,
    provider_records,
    policy,
    *,
    invoice=None,
    partial=(),
    origin="USER_LOCAL_EXPORT",
    store_backend="auto",
) -> AuditResult
```

- Paths accept `str` or `os.PathLike[str]`; empty, control-character, URL, UNC/device paths,
  wrong runtime types, unsupported `origin`, unknown `partial`, unknown `store_backend`, or
  `partial=("invoice",)` without `invoice` raise `AuditError` with a single printable line
  that never echoes the value, path, or secret.
- `origin` is one of `USER_LOCAL_EXPORT`, `SANDBOX`, `SYNTHETIC` (default `USER_LOCAL_EXPORT`).
- `partial` is a tuple/list of `app-logs`, `provider-records`, `invoice` (deduplicated in order).
- `store_backend` is `auto` (DuckDB when importable, else stdlib SQLite), `duckdb`, or `sqlite`.
  Both stores produce byte-identical JSON and HTML artifacts.
- No production DB connection, no network socket, no Docker, no provider API, no secret/env read.

### `AuditRequest` (frozen dataclass)

Fields: `app_logs`, `provider_records`, `policy`, `invoice=None`, `partial=()`,
`origin="USER_LOCAL_EXPORT"`, `store_backend="auto"`. Validates runtime types and local paths
in `__post_init__`. `.run() -> AuditResult` executes the local audit. Assignment raises
`dataclasses.FrozenInstanceError`.

### `AuditResult` (frozen dataclass)

| Member | Type | Notes |
|---|---|---|
| `report` | `dict[str, Any]` property | deep-copied, schema-validated `meterproof.lite_audit_report.v1` |
| `exit_code` | `int` field | `0`, `2`, or `3` matching CLI audit exit codes |
| `business_verdict` | `str` property | `VERIFIED_LOCAL_SCOPE`, `MISMATCH`, `INCOMPLETE`, `UNDETERMINED` |
| `guarantee_tier` | `str` property | always `LITE_LOCAL_EXPORT_ONLY` |
| `core_streaming_replay_executed` | `bool` property | always `False` |
| `coverage` | `dict[str, Any]` property | deep copy of coverage flags/exclusions/timeouts |
| `totals` | `dict[str, Any]` property | deep copy of canonical money/unit totals |
| `findings` | `list[dict[str, Any]]` property | deep copy of deterministic findings |
| `to_json_bytes()` | `bytes` | deterministic, byte-identical to CLI `--output-json` |
| `to_html()` | `str` | deterministic escaped HTML, byte-identical (UTF-8) to CLI `--output-html` |
| `write_outputs(json_path=None, html_path=None)` | `None` | shared atomic no-clobber writer; refuses existing files, aliases, input paths, invalid paths |

Mutating any returned `report`/`coverage`/`totals`/`findings` copy never changes the stored
result or later calls. `to_html()` returns `str`; `write_outputs` writes UTF-8 bytes.

### `convert_export(format_name, input_path, *, target) -> ConvertResult`

Wraps the L2.1 narrow adapters without network access:

```python
result = convert_export("openrouter-generations", "export.json", target="provider-records")
result = convert_export("litellm-spend-logs", "spend.jsonl", target="app-logs")
result = convert_export("litellm-spend-logs", "spend.csv", target="provider-records")
```

- Accepted format names: CLI aliases `openrouter-generations`, `litellm-spend-logs` and
  canonical `openrouter_generations.v1`, `litellm_spend_logs.v1`.
- Accepted targets: `provider-records`, `app-logs` (and canonical `provider_records.v1`,
  `app_logs.v1`). Unsupported pairs raise sentinel-safe `AuditError`.
- `ConvertResult` (frozen dataclass) exposes `format_name` (canonical), `target` (canonical),
  `converted`, `skipped`, `duplicates_ignored`, `unattributed_timeouts`, `metadata` copy,
  `records` deep copy, `output_bytes` (`bytes`), `to_bytes() -> bytes`, and
  `write_output(output_path)` using the same atomic no-clobber writer (refuses overwrite and
  output aliasing the input path).
- On LiteLLM timeout rows the adapter never fabricates a provider generation or zero cost;
  `unattributed_timeouts` explicitly counts skipped unattributed timeouts.

## Examples

```python
from meterproof_lite import audit_local, convert_export

converted = convert_export(
    "openrouter-generations", "openrouter_generations.json", target="provider-records"
)
converted.write_output("provider_records.json")

result = audit_local(
    "app_logs.jsonl",
    "provider_records.json",
    "policy.json",
    invoice="invoice.csv",
    origin="SYNTHETIC",
    store_backend="auto",
)
result.write_outputs(json_path="lite_report.json", html_path="lite_report.html")
print(result.business_verdict, result.exit_code, result.guarantee_tier)
```

`UNDETERMINED`/`INCOMPLETE` remain non-verified verdicts (exit `3`); unknown/unattributed
timeouts are never treated as zero. `VERIFIED_LOCAL_SCOPE` means only that the supplied local
exports agree within declared coverage; Lite cannot detect an undeclared truncated export.

## Security guarantees and limits

- Zero sockets/network calls and zero database connections during SDK invocation.
- Reports/artifacts contain only opaque IDs, aggregates, coverage booleans, exclusions, and
  findings; raw prompts/completions/secrets are never accepted as declared fields.
- All errors surface as one-line sentinel-safe `AuditError`; internal unexpected errors are
  never converted into a verdict report.
- Input limits inherited from Lite: 256 MiB per file, 1,000,000 rows per file, 1 MiB per record;
  UTC half-open periods; Decimal USD fixed-point.
- The SDK is local observation tooling only: no Kafka/Debezium/Flink shadow, no CAS publication,
  no Core streaming replay guarantee, no global provider completeness claim. External user
  adoption and remote CI execution are not claimed.

## SemVer compatibility policy

- The package follows Semantic Versioning 2.0.0 with pre-1.0 (`0.y.z`) semantics: while the
  major version is `0`, incompatible API changes require a minor version bump and are recorded
  in this document; backward-compatible fixes add to the patch component.
- `SDK_API_VERSION` tracks the package development version (`0.1.0-dev` here).
- The JSON report wire contract is pinned separately to `meterproof.lite_audit_report.v1`
  (`LITE_REPORT_SCHEMA_ID`); additive report changes require a new schema id or documented
  additive schema changelog entry and never silently change existing frozen schemas.
- `GUARANTEE_TIER` stays `LITE_LOCAL_EXPORT_ONLY` and `core_streaming_replay_executed` stays
  `false`; changing those would be a breaking semantic change requiring a major/minor bump and
  new gate evidence.
- No stable 1.0 API, PyPI release, or long-term support commitment is claimed here.
