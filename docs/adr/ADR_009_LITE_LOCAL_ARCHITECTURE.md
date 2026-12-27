# ADR-009 — Lite local-only storage, packaging, and security architecture

## Status

Accepted (LG0 signed PASS `DEC-0037`; LG1 conditional signoff `DEC-0038`; L2–L3 continue)

## Context

Track Lite (`L0`–`L3`) provides a local-first CLI/SDK/CI wrapper over shared input contracts and selected
evidence checks. Per `INV-11`, Lite must never claim Kafka/Flink streaming replay, WAL/CDC verification, CAS
publication guarantees, complete provider attribution, or resolution of unlinked provider timeouts. Lite must
run from user-supplied local exports (`JSON`/`JSONL`/`CSV`) with no required Docker service, no cloud
account, no default telemetry, and no upload of user keys or raw content.

L0.2 defines the local audit contract, deterministic exit codes, status taxonomy, and
`lite_audit_report.v1` schema. L0.3 selects the local storage/execution engine and packaging and security
architecture so that L1–L3 can implement a bounded, auditable local tool without weakening Core guarantees or
creating an implicit network dependency.

## Decision

1. **Select Option B — DuckDB as the primary embedded local engine with a stdlib `sqlite3` fallback.**
   Audit analysis runs in-process on local files with no server, no Docker container, and no required
   Postgres service. DuckDB handles JSONL/CSV projection and SQL aggregation efficiently for local audit
   sizes; the stdlib SQLite fallback preserves a dependency-minimal path for small exports and constrained
   environments. No runtime extension download is allowed: DuckDB extensions are either disabled or bundled
   offline; SQLite uses the Python standard library `sqlite3` module. The engine choice does not change Core
   business semantics; it is a local execution detail under weaker Lite guarantees.
2. **Package for `uvx` / PyPI distribution with a local-only runtime.** L1–L3 will ship a Python wheel
   installable via `uvx` or PyPI with pinned dependencies (DuckDB optional/primary as declared in package
   metadata, SQLite fallback dependency-free). The CLI entrypoint is `meterproof audit`. Installation may
   obtain the wheel/package through normal package tooling, but an audit execution itself performs zero
   network calls and never fetches models, schemas, plugins, or extensions at runtime. A locally built wheel
   plus hash-checked release artifacts are the offline distribution path; signing/tagging and external
   installation validation are L3 gates. Reproducible builds use locked dependencies and deterministic
   report ordering.
3. **Zero secret/API-key handling and zero default telemetry.** Lite never asks for, accepts, stores,
   transmits, or logs provider management keys or API keys. Reports and diagnostics redact secret-like
   values. Telemetry is **disabled by default** and there is no implicit remote metric, crash upload, or
   update check; any future opt-in diagnostics require an explicit user flag, clear disclosure of fields,
   and never include raw logs, prompts, completions, or secrets.
4. **Safe HTML report contract.** HTML output is generated from a fixed template with strict escaping: every
   dynamic value passes through Python stdlib `html.escape(..., quote=True)` (equivalent to strict
   autoescape); no raw user string is interpolated into HTML, attributes, CSS, or scripts. The template has
   no `[script]` content, no remote resources, and includes a restrictive CSP meta header
   (`[meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"]`)
   with only fixed template CSS allowed inline. Snapshot/negative tests inject markup payloads and assert
   escaped output.
5. **PII/secret redaction boundaries and constrained local exports.** Inputs are limited to declared file
   types and adapter versions (`app_logs.v1`, `provider_records.v1`, `invoice_export.v1`, `policy.v1`).
   Raw prompts/completions are never required and are not written into reports by default; findings reference
   opaque source IDs and declared coverage/exclusions. Export files are opened read-only, validated with
   bounded parsing and deterministic error messages, and output paths are explicit user-selected local
   paths. No source URL ingestion, no automatic network lookup, and no secret-bearing config files are
   accepted.
6. **No Postgres/Docker runtime requirement.** Option 0 (Postgres/Docker required) is rejected for Lite
   because it violates local-first packaging, increases install and security surface, and is unnecessary for
   bounded local batch analysis. Core remains the streaming/WAL/CDC/CAS authority; Lite never writes Core
   report state or imports Core reducers/oracle.

## Alternatives — weighted options debate

Weights sum to exactly 100. Scores are 1–5 (5 is strongest); weighted score is `sum(weight × score) / 100`.
Option 0: Postgres/Docker required; Option A: SQLite stdlib only; Option B: DuckDB primary with stdlib
fallback / local-only Python wheel via `uvx`/PyPI.

| Criterion | Weight | Why it matters | Option 0: Postgres/Docker required | Option A: SQLite stdlib only | Option B: DuckDB primary + stdlib fallback (chosen) |
|---|---:|---|---:|---:|---:|
| Local-first portability (no server/Docker) | 15 | Lite must run on a developer laptop without containers or a database service. | 1 | 5 | 4 |
| Offline/zero-network minimalism | 15 | Audits must execute locally with no runtime network/extension/plugin fetches. | 1 | 5 | 4 |
| Local JSONL/CSV analytics capability | 30 | Real exports need reliable joins, deduplication-aware grouping, and period aggregation at local scale. | 5 | 3 | 5 |
| Security & least-privilege footprint | 15 | Fewer services/secrets and in-process parsing reduce attack surface; no key upload. | 2 | 5 | 4 |
| Packaging & install simplicity (`uvx`/PyPI) | 15 | One-command installation without cluster/account is central to the Lite UX. | 1 | 4 | 4 |
| Deterministic reproducibility | 10 | Same exports and policy must produce byte-stable reports and exit codes. | 3 | 5 | 4 |
| **Weighted total / 5** | **100** |  | **2.55** | **4.25** | **4.30** |

| Option | Summary | Why not selected / trade-off |
|---|---|---|
| 0 | Postgres/Docker required | Closest to Core infrastructure but requires Docker/service lifecycle, credentials, and heavier install; unsuitable for local-first Lite and conflicts with zero-Docker local use. |
| A | SQLite stdlib only | Excellent minimal footprint and deterministic behavior, but weaker SQL/JSONL analytics for larger local exports and limits future adapter/analysis evolution. |
| B | DuckDB primary with stdlib SQLite fallback via local wheel on `uvx`/PyPI | Best balance of local analytics, offline runtime, deterministic packaging, and fallback minimalism; adds one embedded wheel dependency to pin and reproduce. |

The weighted totals were verified with `python -B tools/meterproof/check_adr_scores.py --root .` using exact
Decimal arithmetic (weights `15+15+30+15+15+10 = 100`; stated totals `2.55 / 4.25 / 4.30`).

## Consequences

- Positive: Lite remains a single local process with no required server/cloud, can analyze moderate JSONL/CSV
  exports efficiently, and can fall back to stdlib SQLite; packaging stays one-command via `uvx`/PyPI.
- Negative/limits: the DuckDB wheel adds packaging size and must be pinned and tested for reproducibility;
  fallback parity tests between DuckDB and SQLite are required in L1; neither engine provides Core-level
  streaming replay, WAL/CDC, CAS publication, or provider completeness.
- Security: no user API/provider key upload; no network calls during audit; no default telemetry; HTML output
  is strictly escaped with CSP; reports default to ID/aggregate evidence rather than raw prompts/content.
- Core isolation: `products/lite` never imports `independent_oracle`, `pipelines`, `services`,
  `core.comparator`, `core.replay`, `core.publication`, or `products.atlas`, and Core packages never import
  `products.lite` or `products.atlas` (enforced in L0.4 AST boundary tests).

## Failure modes -> evidence that will test them

- Secret/API-key leakage in report/log/diagnostic -> secret-pattern fixture and negative scan test (L1/L2).
- Raw prompt/PII persistence in HTML/JSON output -> default-redaction and payload-injection snapshot tests (L1/L2).
- XSS or CSP regression in HTML report -> escaped markup snapshot test and CSP meta header assertion (L1).
- Runtime network attempt / silent telemetry -> offline socket-blocked test and no-network code review (L1/L3).
- DuckDB vs SQLite divergence -> parity fixture suite in L1; fallback path tested separately.
- Unlinked timeout overclaim -> `lite_audit_report.v1` schema conditional and negative control in L0.2 tests.

## Invariants

Preserves `INV-01`–`INV-12`, especially `INV-05` (fixed-point USD/time), `INV-06` (source coverage/origin),
`INV-10` (no key leakage), `INV-11` (honest Lite boundaries), and Core non-interference. Does not alter Core
report schemas, verdicts, or publication authority.

## Reopen conditions

Reopen if local export sizes exceed bounded in-process analysis memory/value, if a dependency-free single-file
packaging constraint becomes mandatory, if a supported adapter requires remote API retrieval (which must not
be added to Lite's default path), or if any security test demonstrates network, secret, or unescaped output
regression.
