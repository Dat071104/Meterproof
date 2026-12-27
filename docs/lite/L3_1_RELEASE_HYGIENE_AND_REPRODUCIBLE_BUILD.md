# L3.1 — Release Hygiene and Reproducible Build Preparation (Lite)

**Status:** `PASS` (`DEC-0042`, `meterproof-lite 0.1.0`) — reproducible wheel,
sdist, CycloneDX 1.5 SBOM, and `SHA256SUMS.txt` verified; PyPI publication
remains `NOT_PUBLISHED` until Owner enables Trusted Publishing OIDC on `pypi.org`.

## Scope and provenance

This subphase prepares deterministic, reproducible **Lite** distribution
artifacts and root open-source governance documents. All builds and scans are
**offline**, cost **USD 0**, use zero network calls, zero Docker containers, and
`SYNTHETIC` sample fixtures only. No dependency was added to `pyproject.toml` or
`uv.lock`; the pinned runtime dependencies remain:

- `duckdb==2.0.1`
- `jsonschema==4.23.0`
- `rfc3339-validator==0.1.4`
- `tzdata==2026.6`

## Governance documents

- `SECURITY.md` — private GitHub Security Advisory reporting, zero-custody secret
  and PII rule, Lite security posture, supported versions.
- `CHANGELOG.md` — Keep a Changelog / SemVer 2.0.0 changelog separating Core
  `v1.0.0`/`v2.0.0`, Lite `0.1.0`, and Atlas `v1.0.0`.
- `CONTRIBUTING.md` — Python 3.13 offline verification commands, package
  boundary rules, no-new-dependency policy, secret/PII hygiene, Apache-2.0.
- `LICENSE` — Apache License 2.0 (bundled into wheel and sdist).

## Deterministic PEP 517 builds

`packaging/lite/backend.py` keeps the existing wheel contract unchanged and adds
PEP 517 sdist hooks:

- `get_requires_for_build_sdist(config_settings=None) -> []`
- `build_sdist(sdist_directory, config_settings=None)` producing the canonical
  filename `meterproof_lite-0.1.0.tar.gz`.

The sdist contains deterministic sorted members under a single PEP 625 top-level
directory `meterproof_lite-0.1.0/` (`PKG-INFO`, `pyproject.toml`,
`backend.py`, `LICENSE`, `SECURITY.md`, `CHANGELOG.md`, `products/lite/*.py`,
and `contracts/jsonschema/lite_audit_report.v1.schema.json`). Every member uses
fixed `mtime = 315532800` (1980-01-01T00:00:00Z), `uid = 0`, `gid = 0`,
`uname = ""`, `gname = ""`, normalized `0o644` mode, and the archive is wrapped
in a deterministic gzip stream with `mtime=0`. Two independent builds are
byte-for-byte identical.

`backend.py` resolves its build root strictly and lazily: an extracted sdist
uses its own top-level directory, the repository layout uses
`packaging/lite`'s repository root, and any other layout raises `RuntimeError`
instead of silently reading an unrelated parent directory. Extracting the sdist
into a clean directory builds a byte-identical wheel with both direct
`backend.build_wheel()` and `uv build --wheel --no-build-isolation --offline`.
`prepare_metadata_for_build_wheel()` also writes `licenses/LICENSE` to match the
wheel payload and `License-File: LICENSE`.

The wheel filename is
`meterproof_lite-0.1.0-py3-none-any.whl`, with `LICENSE` and
`lite_audit_report.v1.schema.json` bundled from their single sources. `METADATA`
uses `Metadata-Version: 2.4` with PEP 639 `License-Expression: Apache-2.0` and
`License-File: LICENSE` (no legacy `License:` header) plus standard `Project-URL`,
`Classifier`, and `Keywords` fields for PyPI compatibility.

## Offline release preparation tool

Run from the repository root, writing **outside the repository**:

```text
python -B packaging/lite/release_prep.py --out-dir <external-dir> --source-commit <sha>
```

The tool is pure stdlib plus the local backend; it makes zero network calls and
**refuses repository-internal output directories** (`ValueError`, CLI exit `2`)
so no `dist/` directory is ever written into the working tree.

### Deterministic outputs

Written to the external `--out-dir`:

| File | Purpose |
|---|---|
| `meterproof_lite-0.1.0-py3-none-any.whl` | Reproducible wheel |
| `meterproof_lite-0.1.0.tar.gz` | Reproducible sdist |
| `SHA256SUMS.txt` | Sorted lowercase hex SHA-256 + two spaces + filename, LF line endings |
| `lite_sbom.cdx.json` | Deterministic CycloneDX 1.5 JSON SBOM (no wall-clock timestamps) |
| `release_prep_manifest.json` | `meterproof.lite_release_prep.v1` honest release manifest |

### Verification rules

- **Reproducibility and atomic staging:** wheel and sdist are each built twice in
  separate staging directories and compared byte-for-byte; `verify_wheel_archive()`,
  `verify_sdist_archive()`, and the secret scan all run in a temporary staging
  directory before any file is written to `--out-dir` (a failed check leaves the
  output directory empty).
- **Wheel archive integrity:** every member's SHA-256 and byte length is checked
  against `meterproof_lite-0.1.0.dist-info/RECORD`; missing, extra, or
  one-byte-tampered members fail verification. Member paths must be relative,
  slash-separated, free of `.`/`..`/empty/absolute/drive segments and
  case-insensitive duplicates.
- **Strict wheel identity:** `METADATA` must declare `Metadata-Version: 2.4`,
  `Name: meterproof-lite`, `Version: 0.1.0`,
  `License-Expression: Apache-2.0`, `License-File: LICENSE`, the required
  `Project-URL` entries, `Requires-Python: ==3.13.*`, and exact strict `==`
  `Requires-Dist` pins; the deprecated legacy `License:` header is rejected;
  `WHEEL` must match the purelib `py3-none-any` template and `entry_points.txt`
  must match `meterproof = meterproof_lite.cli:main`.
- **Sdist verification:** `verify_sdist_archive()` checks the single top-level
  directory `meterproof_lite-0.1.0/`, fixed member metadata/gzip mtime,
  required files, and extracts the sdist to rebuild a wheel byte-identical to the
  canonical wheel that also passes `verify_wheel_archive()`.
- **Bundled sources:** `meterproof_lite/lite_audit_report.v1.schema.json` must
  match `contracts/jsonschema/lite_audit_report.v1.schema.json` byte-for-byte;
  `dist-info/licenses/LICENSE` must match root `LICENSE` byte-for-byte.
- **Metadata:** PEP 639 `License-Expression: Apache-2.0`, `License-File: LICENSE`,
  the required `Project-URL` entries, `Requires-Python: ==3.13.*`, and every
  `Requires-Dist` must be strictly pinned with `==` and equal the declared
  dependency set.
- **Sample secret scan:** `scan_sample_trees_for_secrets()` scans
  `docs/lite/examples/**`, `tests/fixtures/lite/**`, and optional caller paths
  for secret-like patterns including provider/cloud prefixes
  (`sk-or-v1-`, `sk-proj-`, `sk-...`, `sk-ant-api03-`, `sk_live_`/`sk_test_`,
  `AKIA...`, `ASIA...`, PEM private-key headers, `ghp_...`, `github_pat_...`,
  `gho_...`, `AIza...`, `xox[baprs]-...`), case-insensitive `Bearer` tokens, and
  JSON/YAML/env assignments for `OPENROUTER_API_KEY`, `OPENAI_API_KEY`,
  `ANTHROPIC_API_KEY`, and `AWS_SECRET_ACCESS_KEY`. UTF-16LE/BE samples are
  decoded cleanly (BOM or interleaved NUL bytes). Findings contain only
  path/line/pattern and never echo raw secret values; repository samples must
  yield `0` findings. This sample-tree scan is a defense-in-depth check:
  `gitleaks` remains the authoritative full-history scanner.

### CycloneDX 1.5 SBOM and SHA-256

`lite_sbom.cdx.json` records `bomFormat: "CycloneDX"`, `specVersion: "1.5"`,
root component `meterproof-lite@0.1.0` with purl
`pkg:pypi/meterproof-lite@0.1.0`, Apache-2.0 license, standard
`hashes: [{"alg": "SHA-256", "content": wheel_sha256}]`, and the wheel/sdist
SHA-256 hashes plus `sbom:scope:
"runtime_direct_and_transitive_py313_from_uv_lock"` in `properties[]`. The
component graph enumerates the full deterministic runtime dependency closure for
Python 3.13 derived from `uv.lock` via stdlib `tomllib`: the 4 direct pins plus
all 5 transitive runtime dependencies (`attrs==26.1.0`,
`jsonschema-specifications==2025.9.1`, `referencing==0.37.0`,
`rpds-py==2026.9.1`, `six==1.17.0`), including graph edges for both the root
package and every component with transitive dependencies. Keys, components, and
dependencies are sorted and no wall-clock timestamp is emitted, so the SBOM is
byte-identical across runs.

Verify downloaded artifacts with a SHA-256 tool against `SHA256SUMS.txt` before
installing. The manifest records `pypi_published: false`,
`uvx_remote_verified: false`, and `git_tag_created: false`.

## Gate posture and limitations

- **PyPI publication:** `NOT_PUBLISHED`.
- **`uvx` remote installation:** `NOT_RUN`.
- **Proposed Git tag (`lite-v0.1.0`):** `NOT created`.
- External onboarding/user activation and macOS runs are not claimed here.
- All sample data is `SYNTHETIC`; Lite remains `LITE_LOCAL_EXPORT_ONLY` with
  `core_streaming_replay_executed: false`.
