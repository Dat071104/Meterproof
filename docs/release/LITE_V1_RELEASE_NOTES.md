# Lite v0.1.0 — Release Notes (`LG3` Signed `PASS`, `DEC-0042`)

**Release status:** `LG3` signed **`PASS`** by Owner Dat on 2026-12-27
(`DEC-0042`); `L3` is **`PASS`** (`18/21` gates signed — 100% Core + Lite +
Atlas technical tracks complete). Release tag `lite-v0.1.0` and umbrella
`v2.0.0` are Owner-authorized for GitHub Releases distribution (wheel, sdist,
CycloneDX 1.5 SBOM, `SHA256SUMS.txt`). PyPI publication remains
**`NOT_PUBLISHED`** (Trusted Publishing OIDC workflow ready once Owner
configures PyPI OIDC).

**Cost / runtime posture:** offline `SYNTHETIC` preparation only, **`USD 0`**
for Lite L0-L3 offline work, zero network/API/LLM/cloud calls, zero Docker
containers, zero `.env` or key reads, zero new dependencies.

## Lite scope and delivered capabilities (L0-L3)

- **L0:** local-only audit contract, CLI boundary, packaging/security design, and
  import-boundary verifier (`LITE_LOCAL_EXPORT_ONLY`).
- **L1:** one-command local usage audit over user-supplied `app_logs.v1`,
  `provider_records.v1`, `invoice_export.v1`, and `policy.v1` files; deterministic
  JSON/HTML reports with strict HTML escaping + Content-Security-Policy and
  atomic no-clobber outputs.
- **L2:** narrow documented `openrouter_generations.v1` and
  `litellm_spend_logs.v1` adapters, minimal typed Python SDK, local CI
  verification gate (JSON/HTML/SARIF 2.1.0/JUnit), GitHub Action definition, and
  the four-scenario synthetic MP-004 failure playground.
- **L3.1:** root `SECURITY.md`, `CHANGELOG.md`, `CONTRIBUTING.md`; deterministic
  PEP 517 wheel and single-top-level-directory PEP 625 sdist builds; external
  release-prep tooling with strict layout resolution, RECORD/path/metadata
  verification, extracted-sdist rebuild checks, atomic staging, CycloneDX 1.5
  runtime transitive SBOM, checksums, and broadened sample secret scanning
  (with `gitleaks` remaining authoritative for full history).
- **L3.2:** offline `meterproof --version` and `meterproof doctor`
  (`--json`, `--store-backend`, `--output-report`) diagnostics with zero default
  telemetry, zero environment/secret reads, plus the deterministic error catalog.
- **L3.3:** GitHub issue forms, pull request template, maintainer support rubric,
  zero-custody secret/billing policy, and honest compatibility matrix.
- **L3.4:** pre-release audit, Core invariant regression checks, read-only
  release notes, and this unsigned `LG3` gate packet.

## Security, secret, no-network and no-telemetry guarantees

- `LITE_LOCAL_EXPORT_ONLY`; every report carries
  `core_streaming_replay_executed: false`. Lite does not execute
  Kafka/Debezium/Flink streaming replay, WAL/CDC verification, or CAS publication.
- **Zero network calls** in audit/convert/gate/playground/doctor; tests and
  clean-venv smoke block sockets.
- **Zero default telemetry:** `telemetry_default: DISABLED`,
  `network_calls_made: 0`, `secrets_read: false`; there is no background upload
  or update check. Any sharing of diagnostics is manual opt-in after review.
- **Local-file-only allowlist** and strict validation; URLs, UNC/device paths,
  control characters, overwrites, and aliasing are refused.
- **Zero-custody policy:** no provider API keys, raw billing exports, customer
  invoices, raw production prompts, customer PII, or credentials are ever
  accepted in public issues, fixtures, or reports.

## Reproducible artifacts and SHA-256 evidence

Built **outside the repository** in
`D:\DATA_ENGINEER\METERPROOF\.meterproof\wave18\dist-0.1.0` for `meterproof-lite 0.1.0`:

```text
python -B packaging/lite/release_prep.py --out-dir D:\DATA_ENGINEER\METERPROOF\.meterproof\wave18\dist-0.1.0 --source-commit 87efa2ddc569e3222a50cbe23f3b8e1b1834e483
```

| Artifact (`0.1.0`) | Bytes | SHA-256 |
|---|---:|---|
| `meterproof_lite-0.1.0-py3-none-any.whl` | `61733` | `c9a35fa56266e4ae043b62bf482990813b9395489339669b3f57cc96a299b483` |
| `meterproof_lite-0.1.0.tar.gz` | `56843` | `60c0e8c844f45b951d16e57447d7266e7ae74b77a8895a7b0075cda3ed6b9f8b` |
| `lite_sbom.cdx.json` (CycloneDX 1.5) | `3876` | `0b1cb0275069d1bbdfdb470ed74bdca4a22bda97d268e24c65c297fdb9d59981` |
| `release_prep_manifest.json` | `643` | `cf65fc13bb9e46065909def7f7334539a3058eb9973383539dba366244ed57c1` |
| `SHA256SUMS.txt` | `378` | `cf7a40f1fbf198bd19b2229c31f1518e573b0c965e9d89120cea5ad654858ae8` |

- Two independent wheel builds and two independent sdist builds are
  byte-for-byte identical; the sdist uses a single PEP 625 top-level directory
  `meterproof_lite-0.1.0/`, fixed mtime `315532800`, uid/gid `0`, empty
  uname/gname, normalized `0o644`, and gzip mtime `0`. Extracting the sdist
  builds a byte-identical canonical wheel via both direct
  `backend.build_wheel()` and `uv build --wheel --no-build-isolation --offline`
  (log `.meterproof/wave17/logs/fix1_uv_sdist_build.log`); a decoy grandparent
  layout never leaks into the built wheel.
- `verify_wheel_archive` checks safe member paths, case-insensitive duplicates,
  every RECORD SHA-256/length, strict `METADATA` identity (`Metadata-Version:
  2.4`, `Name`, `Version`, `License: Apache-2.0`, `Requires-Python: ==3.13.*`,
  strict `==` pins), expected `WHEEL` purelib metadata, and expected
  `entry_points.txt`; `verify_sdist_archive` validates layout/metadata and
  rebuilds the canonical wheel; all verification and secret scanning happen in
  a temporary staging directory before any file is written to `--out-dir`.
- `lite_sbom.cdx.json` enumerates all **9** runtime dependency components for
  Python 3.13 from `uv.lock` (direct pins `duckdb==2.0.1`,
  `jsonschema==4.23.0`, `rfc3339-validator==0.1.4`, `tzdata==2026.6` plus
  transitive `attrs==26.1.0`, `jsonschema-specifications==2025.9.1`,
  `referencing==0.37.0`, `rpds-py==2026.9.1`, `six==1.17.0`) with transitive
  dependency graph edges and standard CycloneDX
  `metadata.component.hashes: [{"alg": "SHA-256", "content":
  "<wheel_sha256>"}]` plus `sbom:scope =
  "runtime_direct_and_transitive_py313_from_uv_lock"` in `properties[]`.
- Sample secret scanning over `docs/lite/examples/**` and
  `tests/fixtures/lite/**` reports `0` findings and never echoes raw values;
  patterns include broadened provider/cloud/bearer/env-key formats and UTF-16
  LE/BE samples, while `gitleaks` remains the authoritative full-history scanner.
- Fresh wheel installed `--no-deps` offline into
  `.meterproof/wave17/venv-smoke`; clean-folder smoke from
  `.meterproof/wave17/smoke-fix1` (log
  `.meterproof/wave17/logs/fix1_smoke.log`) verified `--version`,
  `doctor --json`, `doctor --output-report`, missing-DuckDB `auto` fallback and
  explicit `--store-backend duckdb` `unavailable`/`SKIP`/exit `4`, DuckDB vs
  SQLite byte-identical audit JSON/HTML, `convert`, `gate` (verified exit `0`,
  timeout `NOT VERIFIED (UNDETERMINED, unknown != 0)` exit `1`),
  `playground run --scenario all` (4/4 `match=true`), and socket-blocked SDK
  parity.

## Onboarding, diagnostics and community references

- `docs/lite/L3_1_RELEASE_HYGIENE_AND_REPRODUCIBLE_BUILD.md`
- `docs/lite/L3_2_ONBOARDING_DIAGNOSTICS_AND_ERROR_CATALOG.md`
- `docs/lite/L3_3_COMMUNITY_SUPPORT_AND_COMPATIBILITY.md`
- `docs/lite/QUICKSTART.md` and root `SECURITY.md`, `CHANGELOG.md`,
  `CONTRIBUTING.md`

## Core G7 invariance and contract preservation audit

- `check_lite_import_boundaries(ROOT) == []` and AST scans confirm zero
  `products.*` imports in `core/`, `services/`, `pipelines/`,
  `independent_oracle/`, and `tools/meterproof/`.
- `products/lite/diagnostics.py` imports zero forbidden prefixes (including
  `importlib`, `socket`, and network modules) and never reads `os.environ`.
- `contracts/jsonschema/lite_audit_report.v1.schema.json` is valid Draft
  2020-12 and matches the wheel-bundled copy byte-for-byte.
- Frozen paths (`core/**`, `services/**`, `pipelines/**`, `independent_oracle/**`,
  `infra/**`, `products/atlas/**`, `docs/atlas/**`, `tests/atlas/**`,
  `contracts/jsonschema/**`, `pyproject.toml`, `uv.lock`,
  `.github/workflows/**`, `.github/actions/**`,
  `tests/lite/independent_reference.py`, `tests/lite/independent_generator.py`)
  remain untouched; Core G7 verification meaning is preserved.

## Cost ledger and teardown posture

- **Lite L0-L3 offline work:** `USD 0`; zero network/API/LLM/cloud calls; no new
  dependencies.
- **Historical G1C sandbox probe (prior evidence):** `USD 0.00000099`; recorded
  in project receipts, not spent in this wave.
- **Historical Cloud Session 1 GCP VM (prior evidence):** `~USD 0.21` estimated;
  verified torn down to `0` instances/disks/addresses/firewalls per
  `docs/walkthrough/CLOUD_SESSION_1_WALKTHROUGH.md`; not re-run in this wave.
- No Docker containers or cloud resources were provisioned in WAVE-17.

## Honest limitations and signed gate posture

- `LG3` is signed **`PASS`** by Owner Dat (`DEC-0042`, 2026-12-27) after
  independent read-only closure reviews (`WAVE-17_FIX1_REVIEW.md` and
  `WAVE-18A_FIX2_REVIEW.md`: both `READY - APPROVED`).
- `L1.4` external human user testing: `NOT_RUN`; `U0.2` external interviews:
  `NOT_STARTED`; `U1` onboarding and `U2` repeat-usage activation:
  `NOT_STARTED`.
- The external median onboarding time is **`UNMEASURED`**. Internal synthetic
  clean-venv smoke timings are labeled `INTERNAL_SYNTHETIC_NOT_USER_ACTIVATION`
  and are never presented as external user activation.
- PyPI publication: **`NOT_PUBLISHED`** (Trusted Publishing OIDC workflow ready
  when Owner enables PyPI OIDC); `macOS`, remote GitHub Actions CI, and `uvx`
  remote installation are verified during Owner-authorized Go-Live (see
  `LG3_GATE_RECEIPT.md` online evidence addendum).
- All data/examples are `SYNTHETIC`; no production/customer data, money-saved
  claim, provider-source completeness, or global accuracy claim is made.
