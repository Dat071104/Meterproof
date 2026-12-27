# L0.3 — Packaging and Security Architecture (Lite)

**Status:** IN_PROGRESS — design evidence complete; advisor review and LG0 owner signoff pending
**Milestone / Gate:** L0 / LG0
**Related ADR:** `docs/adr/ADR_009_LITE_LOCAL_ARCHITECTURE.md`

## Scope

This document defines the threat model, secret/PII rules, constrained local export handling, safe HTML
template security contract, and packaging roadmap for Lite `L1`–`L3`. It complements ADR-009 and is a design
specification; no runtime implementation beyond the L0.4 scaffold is claimed.

## Threat model

| Threat | Example | Boundary / control | Planned verification |
|---|---|---|---|
| Secret or API-key exfiltration | User supplies a file/env containing a provider management key; report, logs, or network call leaks it. | Lite never requests, reads by default, accepts in policy, prints, stores, or uploads provider/API keys. Secret-like values are redacted in diagnostics; audit performs zero network I/O. | Negative fixture containing fake key pattern is redacted in logs/report; socket-level no-network test; `gitleaks`/repo hygiene checks. |
| Raw prompt/PII leakage in outputs | App logs include prompt/completion text or customer identifiers copied into HTML/JSON. | Reports default to opaque source IDs, aggregates, coverage booleans, and exclusions; raw free-text prompt/completion fields are not required and are excluded from generated artifacts. | Snapshot test with sentinel prompt/PII proves absent from JSON/HTML; redaction unit tests. |
| Untrusted export markup/XSS | Malicious `summary`, `model`, or ID contains `[script]`/HTML/attribute-breaking quotes. | Fixed HTML template with strict `html.escape(..., quote=True)`/autoescape on every dynamic value; no dynamic script/style/attribute injection; restrictive CSP meta header. | Payload snapshot tests for tags/quotes/attributes; CSP meta string assertion; no inline event handlers. |
| Path/input abuse | Oversized export, unsupported extension/URL, symlink or path outside intended local input, malformed JSON/CSV. | Local file allowlist (`.json`, `.jsonl`, `.ndjson`, `.csv`), explicit schema/version checks, bounded streaming parse with deterministic errors, read-only input access, output paths explicit. | Negative tests for unsupported version/format, malformed rows, oversized input bounds, and non-local path rejection. |
| CSV/HTML formula or resource injection | Leading `=`, remote image URL, or external stylesheet in report. | Report does not render active formulas or remote content; CSV parsing treats fields as data strings; HTML has no remote `src`/`href` fetch and CSP blocks default network sources. | Fixture containing formula-like and URL-like values remains inert/escaped; CSP review. |
| Supply-chain/dependency risk | Malicious or unexpectedly updated wheel fetches network or changes output. | L3 pins dependencies and hashes, reproducible build, signed/tagged release, local wheel path; no runtime extension/plugin download; deterministic report ordering. | Locked install tests, offline run test, reproducible build check (L3). |
| Telemetry/crash upload by default | Tool silently sends usage/error events without consent. | Zero default telemetry; no update check; any future opt-in diagnostics require explicit flag, disclosed fields, and no raw exports/prompts/secrets. | Source/test assertion that default path makes no network calls; opt-in policy test (L1–L3). |

## Secret and PII handling rules

1. **Never request or accept secrets:** Lite does not ask for provider management keys, cloud tokens, or
   passwords. Policy JSON and adapter schemas have no secret fields; unknown fields in `policy.v1` fail
   closed. Reports never include environment variables or config dumps.
2. **Never upload:** No audit network call exists. The tool does not require an account, license server, or
   telemetry endpoint. Opt-in diagnostics are out of scope for default flows and must be explicit if added.
3. **Redact by default:** Diagnostics and report findings use opaque IDs (`source_receipt_id`,
   `source_event_id`, `provider_attempt_id`, `provider_generation_id`, invoice line IDs) and aggregates.
   Raw prompts, completions, request bodies, and free-text customer identifiers are not part of required
   fields and are omitted from HTML/JSON output.
4. **Bounded field allowlist:** Each adapter projects only declared fields into canonical evidence; unknown
   or unexpected fields are ignored only where explicitly documented, otherwise rejected for typed
   contracts. Error messages quote field name and location, not full raw record content.
5. **Local-only temporary state:** Any temporary files are local, minimized, and cleaned after use; no
   secrets are written to logs or temp files. Core credentials/DB files are never read.

## Constrained local exports

- Supported paths are explicit local files, not URLs or remote databases. Inputs open read-only; output paths
  are explicit user arguments and existing files are not overwritten unless the documented CLI contract
  says so (L1 decision to be tested).
- Formats/schema versions are restricted to `app_logs.v1` (JSONL/CSV), `provider_records.v1` (JSON/CSV),
  `invoice_export.v1` (CSV), and `policy.v1` (JSON). Unknown versions or malformed records fail closed with
  exit `4` and no verdict report.
- Money values use Core D5 fixed-point USD strings with no leading sign/leading-zero padding:
  `^(0|[1-9][0-9]{0,11})(\.[0-9]{1,12})?$`; negative/credit inputs exit `4` in v1 and binary floats are rejected.
  Report outputs use 2 decimals for `customer_charge` and 12 decimals for every other amount. Periods require
  explicit IANA timezone and half-open `[start, end)` semantics with `start < end`.
- Bounded parsing avoids loading unbounded untrusted input blindly; any size/row guards introduced in L1 must
  have deterministic error messages and negative tests.

## Safe HTML template security contract

The HTML artifact is a local view of `lite_audit_report.v1`, never raw input echo. Requirements:

1. **Strict escaping:** Every dynamic value is rendered through `html.escape(value, quote=True)` or an
   equivalent strict autoescape layer. No unescaped user/export string appears in element text, attributes,
   CSS, URLs, or inline script. The template itself is fixed and reviewed in source.
2. **No script/remote content:** No `[script]`, inline event handlers, `javascript:` URLs, remote images,
   fonts, stylesheets, or fetch/XHR. Only fixed local CSS may be inline.
3. **CSP meta header:** Every HTML output includes a restrictive meta Content-Security-Policy, for example:
   `[meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"]`
   with no network default sources.
4. **Honesty visible in report:** HTML includes `guarantee_tier` (`LITE_LOCAL_EXPORT_ONLY`),
   `core_streaming_replay_executed` (`false`), origin, period/timezone/half-open boundary, coverage booleans,
   `unlinked_timeouts_count`, exclusions, findings with source IDs, and the weakened-guarantees notice. It
   never claims Core streaming replay, CAS publication, or complete provider attribution.
5. **Deterministic output:** Given identical report JSON and fixed template/version, HTML bytes are stable
   (ordered keys/sections, no timestamps unless supplied in report data, no random IDs).
6. **Negative controls for L1:** Snapshot tests inject `[script]alert(1)[/script]`, quotes, and URL payloads
   into IDs/summaries and assert they are escaped and CSP present; a default-run test asserts no network
   socket activity and no secret sentinel in outputs.

## Packaging roadmap (`L1`–`L3`)

| Stage | Packaging / security deliverables | Verification gates |
|---|---|---|
| `L1` Local audit CLI | Add `meterproof audit` entrypoint and local JSON/HTML engine using DuckDB primary + SQLite fallback (per ADR-009); bounded local-parser modules; deterministic exit codes `0/2/3/4`; JSON schema validation before write; HTML escaping + CSP template; no network calls. | Unit/contract fixtures, schema validation of generated report, HTML XSS/CSP snapshots, fallback parity, offline socket-block test. |
| `L2` SDK/adapters/CI action | Minimal typed Python SDK and fixture-backed, versioned adapters (`app_logs.v1`, `provider_records.v1`, `invoice_export.v1`, `policy.v1`); GitHub Action consumes declared local artifacts, emits JSON/JUnit/SARIF where suitable, never marks unknown as verified, never exfiltrates logs; reproducible failure fixtures. | Adapter negative/unsupported-shape tests, SDK/CLI output parity, Action input/output tests with no network, sanitized failure reproductions. |
| `L3` Distribution/reliability | PyPI/`uvx` release candidate with pinned dependencies, reproducible build, signed/tagged release, license/changelog/security policy, samples without secrets, external installation validation in clean environments (Windows/Linux/macOS tested or explicitly labeled untested), opt-in-only diagnostics policy. | Fresh-environment install (`uvx`/pip) and offline audit run, hash verification, repo hygiene/secret scans, security review, external onboarding evidence where available (otherwise labeled unmeasured). |

## L0.3 verification summary

- ADR-009 weighted decision table has exact weights summing to `100` and Decimal-checked totals validated by
  `python -B tools/meterproof/check_adr_scores.py --root .`.
- Token/pattern review confirms no user key upload or default telemetry design; all network-free defaults and
  opt-in-only telemetry rules are stated explicitly.
- Negative documentation control: tampering a copied ADR weighted total to an inconsistent value is rejected
  by `check_adr_scores.py` (recorded in `docs/gates/LG0/L0.3_receipt.md`).

## Limitations

- No packaging implementation, HTML renderer, telemetry flag, or SDK exists yet; L0.3 is a design contract
  with ADR verification only.
- External installation, platform matrix, and signed release remain L3; until executed they are not claimed.
- Threat controls are design requirements that must be proven by executed L1–L3 tests before gate claims.
