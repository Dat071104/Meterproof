# Security Policy

## Reporting a vulnerability

Report suspected vulnerabilities privately through a **GitHub Security Advisory**
on the repository's Security tab, or contact the maintainers through the private
maintainer channel listed on the repository profile. **Never open a public issue
with real secrets, credentials, billing records, or customer data.**

Include only the minimum sanitized information needed to reproduce the problem:
affected version/commit, the command and exit code, and a synthetic/minimal
reproduction. You may redact all identifiers before sending.

## Zero-custody rule

Maintainers apply a strict zero-custody rule and must **never** attach, paste,
or transmit any of the following into issues, pull requests, advisories, logs,
fixtures, or test data:

- provider API keys, bearer tokens, cloud credentials, or `.env` contents;
- real customer invoices, raw billing exports, or account statements;
- raw production prompts, completions, request bodies, or customer PII.

If sensitive material is posted accidentally, delete it immediately, rotate the
exposed credential, and notify the maintainers so the history can be reviewed.
Use only `SYNTHETIC` fixtures with fabricated identifiers and amounts.

## Lite security posture

METERPROOF Lite is a local-only audit CLI (`LITE_LOCAL_EXPORT_ONLY`). Its
security contract is documented in
[`docs/lite/L0_3_PACKAGING_AND_SECURITY.md`](docs/lite/L0_3_PACKAGING_AND_SECURITY.md):

- **zero network calls** in the default audit, convert, gate, playground, and
  diagnostics paths;
- **zero default telemetry** (`telemetry_default: DISABLED`, no background
  upload, no update check);
- **local-file-only allowlist** for inputs (`.json`, `.jsonl`, `.ndjson`, `.csv`)
  with URLs, UNC/device paths, and control characters rejected;
- **strict HTML escaping + Content-Security-Policy** in generated reports (no
  scripts, no remote resources, no active formulas);
- **atomic no-clobber output writing** that refuses to overwrite existing files
  or alias inputs and cleans up failed writes.

Lite reads only the explicit local input files passed on the command line. It
does not read environment variables, provider configuration, or credential files
during an audit or diagnostics run.

## Supported versions

| Component | Version | Support status |
|---|---|---|
| `Core` | `v2.0.0` (`v1.0.0` baseline `efd6a4c`) | Public release line (`G0, G2–G7 PASS`; `G1 HUMAN_CONDITIONAL_GO` closed). |
| `Lite` | `0.1.0` | Pre-1.0 release signed `LG3 PASS` (`DEC-0042`); wheel/sdist/SBOM distributed via GitHub Releases (`lite-v0.1.0`); **not yet published to PyPI** (OIDC Trusted Publishing workflow ready). |
| `Atlas` | `v1.0.0` | Read-only analytics release signed `AG5 PASS` (`DEC-0041`, tag `atlas-v1.0.0`). |

## Disclosure expectations

Please allow maintainers reasonable time to investigate and prepare a fix before
public disclosure. This project is maintained locally; no bug bounty or SLA is
offered, and no production deployment or hosted service is operated from this
repository.
