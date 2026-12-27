# L3.2 — Onboarding Diagnostics, Error Catalog and Safe Telemetry Policy (Lite)

**Status:** `PASS` (`DEC-0042`, `meterproof-lite 0.1.0`) — offline diagnostics
and documentation complete; external user measurements remain honestly unmeasured.

## Command reference

| Command | Purpose | Exit codes |
|---|---|---|
| `meterproof --help` | Show local-only CLI help, limits, and subcommands | `0` |
| `meterproof --version` | Print `meterproof-lite 0.1.0 (schema meterproof.lite_audit_report.v1, tier LITE_LOCAL_EXPORT_ONLY)` | `0` |
| `meterproof doctor [--json] [--store-backend auto\|duckdb\|sqlite] [--output-report <new-local-file>]` | Offline readiness summary or canonical diagnostic JSON; zero network calls, zero environment/secret reads, zero paths in output | `0` ready / `4` not ready or invalid usage/output |
| `meterproof playground list` | List the four synthetic MP-004 scenarios with expected verdict/exit | `0` |
| `meterproof playground run --scenario <name\|all> --output-dir <new-dir>` | One-command local demo: materialize synthetic slices, run audits, write deterministic JSON/HTML reports, verify expectations | `0` / `4` usage or overwrite refusal |
| `meterproof audit --app-logs <path> --provider-records <path> --policy <path> [--invoice <path>] [--partial ...] [--origin ...] [--output-json <new>] [--output-html <new>]` | Run the local-only audit over user-supplied exports | `0` / `2` / `3` / `4` |
| `meterproof convert --format openrouter-generations\|litellm-spend-logs --target provider-records\|app-logs --input <path> --output <new>` | Narrow offline export adapter conversion | `0` / `4` |
| `meterproof gate --app-logs <path> --provider-records <path> --policy <path> [--invoice <path>] [--fail-on ...] [--output-json <new>] [--output-html <new>] [--output-sarif <new>] [--output-junit <new>]` | Local CI verification gate with JSON/HTML/SARIF 2.1.0/JUnit artifacts | `0` policy passed / `1` policy tripped / `4` input or output error |

`meterproof doctor` validates `--store-backend` against `auto`, `duckdb`, and
`sqlite`. An unsupported value raises `AuditError("doctor: unsupported store_backend")`
(CLI usage exit `4`). When DuckDB is unavailable, `auto` falls back to the
stdlib SQLite store (`active_store_backend: sqlite_fallback`, ready `true`);
an explicit `--store-backend duckdb` request reports
``active_store_backend: `unavailable` ``, skips the SQLite self-check
(``checks.self_check: `SKIP` ``, `self_check: {"passed": false,
"business_verdict": null, "exit_code": null}`), reports
`checks.store_backend: FAIL`, `ready: false`, and exits `4`. Dependency probes
catch any exception around import and version inspection (including corrupt
modules raising `RuntimeError`/`OSError`), reporting
`{"available": false, "version": null}` so `doctor --json` always emits valid
JSON instead of crashing. `--output-report` uses the shared atomic
no-clobber writer: existing files, empty paths, URLs, UNC/device paths, control
characters, and missing parent folders are refused with exit `4`.

## Structured Error Catalog

All diagnostics are single-line, sanitized, and never echo secret values, paths,
or raw record content. Exit codes `0`, `1`, `2`, `3`, `4` map as follows:

| Exit | Category / error | Meaning | User remediation |
|---|---|---|---|
| `0` | Success | `VERIFIED_LOCAL_SCOPE` audit, successful conversion/diagnostics/playground, or gate policy passed | No action; read report scope and exclusions. |
| `1` | Gate policy tripped | `meterproof gate` ran but the configured `--fail-on` policy failed for `MISMATCH`, `INCOMPLETE`, or `UNDETERMINED`; label is `NOT VERIFIED (...)` | Read findings/exclusions; supply complete evidence or adjust policy explicitly. Never treat unknown as zero. |
| `2` | Audit mismatch | Covered app logs and covered invoice show an invoice amount differing from the policy-derived customer charge (`MISMATCH`) | Review the `invoice_difference` finding within the declared covered period. |
| `3` | Audit incomplete or undetermined | `INCOMPLETE`: a required source is uncovered/partial, no usable in-period rows exist, or a supplied invoice is partial/overlapping/non-matching/fails line-sum rule. `UNDETERMINED`: an unlinked timeout attempt, unlinked attempt, unattributed provider spend, conflicting link, or multiple generations remain | `INCOMPLETE`: obtain the complete local export for the declared period. `UNDETERMINED`: obtain provider-side evidence or reconcile identifiers; unlinked timeouts are never priced as zero. |
| `4` | Contract, input, usage, or output error | Unsupported extension/schema version or field mismatch; malformed JSON/CSV, duplicate JSON keys, bad money string, invalid/ambiguous timestamp, or nanoseconds beyond 6 fractional digits; duplicate conflicting identity/content; `--partial invoice` without `--invoice`; output path/overwrite/alias/UNC/device/control-character rejection; size/row/record limits (256 MiB per file, 1,000,000 rows per file, 1 MiB per record); unsupported options/commands; interrupted run; or doctor not ready | Fix the named field/command/output path or supply a fresh local output path. No verdict report is written on exit `4`. |

Additional categories covered by exit `4` diagnostics:

- **Extension or schema mismatch:** unsupported file extension or wrong
  `schema_version` (only `app_logs.v1`, `provider_records.v1`,
  `invoice_export.v1`, `policy.v1` are accepted).
- **Malformed data:** invalid JSON/CSV shape, wrong column count, missing
  required field, negative/float/exponent/`NaN` money, non-UTF-8 bytes, or
  timestamps without an explicit offset (including `-00:00`).
- **Duplicate identity/content:** repeated receipt/event identifiers with
  conflicting content are rejected; identical duplicate redeliveries are
  reported as exclusions/findings rather than silently multiplied.
- **Output safety:** empty, existing, input-aliasing, mutually aliased, URL,
  UNC/device, control-character, or missing-folder output paths are refused.
- **Store fallback:** DuckDB is primary when importable; the stdlib SQLite
  store is used automatically when DuckDB is unavailable and produces
  byte-identical reports.

## Provenance and known limits

- Every report carries `guarantee_tier: LITE_LOCAL_EXPORT_ONLY` and
  `core_streaming_replay_executed: false`.
- Local reports prove only the declared supplied-file scope; they cannot detect
  an undeclared truncated export or establish provider/account completeness.
- Lite executes no Kafka/Debezium/Flink streaming replay, WAL/CDC verification,
  or CAS publication.
- Unlinked timeouts, unlinked attempts, and unattributed provider spend stay
  explicit (`UNDETERMINED`/`INCOMPLETE`), never silently zero.
- Diagnostics expose only aggregate status, versions, platform family
  (`win32`/`linux`/`darwin`), dependency availability, and self-check outcome.

## Opt-In Safe Telemetry and Install-Failure Report Policy

- **Zero default telemetry:** `telemetry_default: DISABLED`,
  `network_calls_made: 0`, `secrets_read: false`. No background network call,
  update check, or automatic upload exists anywhere in Lite.
- **Opt-in only:** sharing is strictly opt-in and manual. A user may manually choose to share sanitized output from
  `meterproof doctor --json --output-report <new-local-file>` in a bug report
  after reviewing it. Nothing is sent automatically.
- **Strict allowlist of emitted fields:** `schema_version`, `package_name`,
  `package_version`, `report_schema_id`, `guarantee_tier`,
  `core_streaming_replay_executed`, `python_version`, `python_supported`,
  `platform_family`, `dependencies` (availability/version only),
  `active_store_backend`, `schema_valid`, `self_check`, `checks`,
  `telemetry_default`, `network_calls_made`, `secrets_read`, `ready`.
- **Never included:** raw logs, prompts, completions, invoices, billing
  exports, API keys, environment variables, secrets, file paths, hostnames,
  usernames, or customer PII. Review the file manually before sharing.

## Onboarding Measurement Status (Honest)

- **Median time-to-first-successful-audit (external consenting users): UNMEASURED.**
- `L1.4` external human user test: `NOT_RUN` (per `DEC-0038`; no fabricated
  external testers or customers).
- `U0.2` real external interviews: `NOT_STARTED`; `U1` onboarding activation:
  `NOT_STARTED`.
- Internal synthetic clean-venv smoke timings may be cited separately only with
  the explicit label `INTERNAL_SYNTHETIC_NOT_USER_ACTIVATION`; they are not
  external user activation evidence and are not replaced by a fabricated median.
