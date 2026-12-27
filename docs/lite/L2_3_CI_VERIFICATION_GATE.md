# L2.3 — CI Verification Gate and Local-Only GitHub Action

**Scope:** `products/lite/ci_gate.py`, CLI `meterproof gate`, composite action
`.github/actions/meterproof-lite-gate/action.yml`, and example workflow
`docs/lite/examples/github_workflow_lite_gate.yml`.

**Guarantee boundary:** `LITE_LOCAL_EXPORT_ONLY`, `core_streaming_replay_executed: false`,
`USD 0`, offline local files only, zero network calls, zero database connections, zero raw
prompt/secret/path exfiltration. **Remote GitHub Actions execution is `NOT_RUN`** because this
branch is local-only and has not been pushed; only local synthetic/in-process tests are claimed.

## CLI

```text
meterproof gate \
  --app-logs <app_logs.v1.jsonl|csv> \
  --provider-records <provider_records.v1.json|csv> \
  --policy <policy.v1.json> \
  [--invoice <invoice_export.v1.csv>] \
  [--partial app-logs|provider-records|invoice]... \
  [--origin USER_LOCAL_EXPORT|SANDBOX|SYNTHETIC] \
  [--fail-on mismatch|incomplete|undetermined|any-non-verified]... \
  [--output-json <path>] [--output-html <path>] \
  [--output-sarif <path>] [--output-junit <path>]
```

- `--fail-on` defaults to `any-non-verified`; it is repeatable or comma-separated. Unknown
  failure policies and empty comma-separated tokens (for example `mismatch,`) exit `4` without
  echoing the supplied value.
- Exit codes: `0` = audit completed and did not trip the configured `--fail-on` policy;
  `1` = audit completed cleanly but the verdict tripped the policy; `4` = input/config/schema/
  path/overwrite error (no artifact written, one sentinel-safe diagnostic line).
- All outputs use atomic no-clobber writes; existing files, input aliases, UNC/device/
  control-character paths, and missing folders exit `4` without leaving report/temp files.

### Honest verdict policy (unknown != 0)

`VERIFIED_LOCAL_SCOPE` is the **only** verdict reported as verified. `INCOMPLETE` and
`UNDETERMINED` are **never** reported as verified in JSON, HTML, SARIF, JUnit, or stdout,
even when a caller selects `--fail-on mismatch` (or another narrower policy) so the step does
not fail. In that case outputs explicitly label them:

- `NOT VERIFIED (INCOMPLETE, unknown != 0)`
- `NOT VERIFIED (UNDETERMINED, unknown != 0)`
- `NOT VERIFIED (MISMATCH)` for mismatch

`passed: true` means only "the configured gate policy did not trip", never "verified".
`verified: true` appears only for `VERIFIED_LOCAL_SCOPE`.

| Verdict | Default gate exit | `verified` | Label |
|---|---|---|---|
| `VERIFIED_LOCAL_SCOPE` | `0` | `true` | `VERIFIED_LOCAL_SCOPE` |
| `MISMATCH` | `1` | `false` | `NOT VERIFIED (MISMATCH)` |
| `INCOMPLETE` | `1` | `false` | `NOT VERIFIED (INCOMPLETE, unknown != 0)` |
| `UNDETERMINED` | `1` | `false` | `NOT VERIFIED (UNDETERMINED, unknown != 0)` |

### Output artifacts

- **Gate JSON (`--output-json`)**: deterministic `meterproof.lite_gate_result.v1` document with
  gate fields (`passed`, `gate_passed`, `verified`, `not_verified`, `label`, `policy_tripped`,
  `exit_code`, `fail_on`, `business_verdict`, `verdict`), coverage/totals/findings, and the
  nested schema-valid `meterproof.lite_audit_report.v1` report (`report` and `audit_report`).
- **HTML (`--output-html`)**: deterministic escaped Lite report HTML with CSP header; it
  renders the underlying Lite audit report (including its audit exit code `2`/`3`), even when a
  narrower `--fail-on` policy allows the gate step itself to exit `0`.
- **SARIF 2.1.0 (`--output-sarif`)**: `$schema`, `version: "2.1.0"`, one run with tool driver,
  rule descriptors for the verdict rule (`MP-VERDICT-<VERDICT>`) and every finding category,
  and results with level `error`/`warning`/`note` mapping from finding severity and gate
  semantics. Messages use generated IDs/categories and static suggestions only; no raw input
  values, keys, prompts, or file paths.
- **JUnit (`--output-junit`)**: valid XML built with stdlib `xml.etree.ElementTree`
  (`<testsuites><testsuite><properties>...<testcase>...`), one testcase per finding plus the
  verdict testcase. Non-verified verdicts are named `NOT VERIFIED (...)`, properties carry
  `verified=false`/`not_verified=true`, and a `<failure type="GATE_POLICY_TRIPPED">` appears
  only when the configured policy trips.
- stdout always prints a deterministic one-line summary including `gate_passed`, `exit`,
  `business_verdict`, `verified`, `not_verified`, `label`, and `fail_on`.

## GitHub Action (`.github/actions/meterproof-lite-gate/action.yml`)

Composite local action; it only runs `meterproof gate` on declared local paths and writes
local artifacts. It performs no uploads, no telemetry, no network commands, and no secret/env
reads.

| Input | Required | Default | Meaning |
|---|---|---|---|
| `app-logs` | yes | — | local `app_logs.v1` JSONL/CSV path |
| `provider-records` | yes | — | local `provider_records.v1` JSON/CSV path |
| `policy` | yes | — | local `policy.v1` JSON path |
| `invoice` | no | `""` | optional local `invoice_export.v1` CSV path |
| `partial` | no | `""` | optional comma-separated partial roles |
| `origin` | no | `USER_LOCAL_EXPORT` | provenance label |
| `fail-on` | no | `any-non-verified` | failure policy |
| `output-dir` | no | `meterproof-lite-out` | local artifact folder |
| `emit-sarif` | no | `true` | emit SARIF 2.1.0 |
| `emit-junit` | no | `true` | emit JUnit XML |
| `python-version` | no | `3.13` | Python used by setup step (L3 runtime is 3.13) |

| Output | Meaning |
|---|---|
| `verdict` | audit business verdict string |
| `exit-code` | `meterproof gate` exit code (`0`/`1`/`4`) |
| `passed` | `true` only when configured policy passed; not a verification claim |
| `report-json` | path to deterministic gate JSON artifact |
| `sarif-path` | path to SARIF artifact when emitted (empty otherwise) |
| `junit-path` | path to JUnit artifact when emitted (empty otherwise) |

The action requires `meterproof` to be installed in the runner environment (for example from
a locally built wheel); the example workflow's wheel-install step is illustrative and has not
been executed remotely. See `docs/lite/examples/github_workflow_lite_gate.yml`.

The action validates single-line `output-dir` (rejecting newlines/control characters before
touching outputs or files), accepts only literal `"true"`/`"false"` for `emit-sarif` and
`emit-junit`, trims whitespace around comma-separated `partial` entries and rejects empty
entries, captures command output in a temporary file outside `output-dir`, and emits
`report-json`/`sarif-path`/`junit-path` only for exit `0`/`1` when the corresponding artifact
exists; on exit `4` (or any unexpected exit) `verdict`, `report-json`, `sarif-path`, and
`junit-path` are emitted empty with `passed=false`.

### Wrong input / unknown behavior

- Missing/malformed/unsupported input files, invalid versions, unknown status/money shapes,
  unknown `--fail-on`, or invalid output paths exit `4`, write no gate artifacts, and print a
  single sanitized line without echoing raw values, paths, keys, or secrets.
- `INCOMPLETE`/`UNDETERMINED` verdicts are actionable non-verified outcomes: they either fail
  the default `any-non-verified` policy (exit `1`) or, under a narrower policy, pass the step
  (exit `0`) while every artifact and summary still says `NOT VERIFIED (... unknown != 0)`.
- `INCOMPLETE`/`UNDETERMINED` are never silently upgraded to `VERIFIED_LOCAL_SCOPE`.

## Verification and limits

- Local integration tests: `tests/lite/test_l2_ci_gate.py` (all four verdicts, `--fail-on`
  combinations, bad inputs/outputs, SARIF 2.1.0 structure, JUnit XML parsing, sentinel sweep,
  socket blocking, deterministic outputs, action YAML structure and no-exfiltration scan).
- **Remote GitHub Actions execution remains `NOT_RUN`** before push; no CI run, hosted runner,
  or remote artifact upload claim is made.
- The gate analyzes only the supplied local export files; it cannot detect undeclared
  truncated exports or establish global provider completeness.
