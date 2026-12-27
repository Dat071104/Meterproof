# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html)
(SemVer 2.0.0). Dates use `YYYY-MM-DD`.

## [Unreleased]

### Notes

- PyPI Trusted Publishing OIDC publication for `meterproof-lite` remains
  **not published** to PyPI until the Owner enables Trusted Publishing on
  `pypi.org` and sets `PYPI_TRUSTED_PUBLISHING_ENABLED=true` (or dispatches
  `.github/workflows/publish-lite.yml`).
- Human-gated adoption milestones (`U0.2` external interviews, `U1–U2`, and
  `L1.4` external human user) remain honestly `NOT_STARTED` / `NOT_RUN`.

## [2.0.0] - 2026-12-27

### Added

- **METERPROOF Lite `0.1.0` (`L0–L3`, `LG0`/`LG2`/`LG3 PASS` per `DEC-0042`, `LG1 HUMAN_CONDITIONAL_GO`):**
  - Local-only CLI (`meterproof audit`, `convert`, `gate`, `playground`,
    `doctor`, `--version`), typed Python SDK, narrow OpenRouter/LiteLLM export
    adapters, composite GitHub Action CI gate (JSON/HTML/SARIF 2.1.0/JUnit),
    and 4-scenario synthetic MP-004 Failure Playground (`LITE_LOCAL_EXPORT_ONLY`,
    DuckDB with byte-identical SQLite fallback, zero network calls, zero default
    telemetry).
  - Deterministic PEP 517/625/639 wheel and sdist builds
    (`packaging/lite/backend.py`), external release-prep tooling
    (`packaging/lite/release_prep.py`) emitting `SHA256SUMS.txt`, CycloneDX 1.5
    runtime transitive SBOM (`lite_sbom.cdx.json`), and
    `release_prep_manifest.json`.
  - GitHub issue forms, pull request template, maintainer support rubric,
    compatibility matrix, and root open-source governance documents
    (`SECURITY.md`, `CHANGELOG.md`, `CONTRIBUTING.md`).
- **METERPROOF Atlas `v1.0.0` (`A0–A5`, `AG0–AG5 PASS` per `DEC-0041`):**
  - Strictly read-only governed KPI mart (`18 canonical metrics`), evidence
    capsule drill-down, bounded 7-node grounded AI Incident Analyst (`30/30`
    golden eval, `ai_enabled=false`, `usd_cost=0.00`), Core non-interference
    proof `NI-1..NI-12`, unified read-only UX, 13-step deterministic MP-004
    capstone walkthrough (`trace_sha256=b5a465f401bf969e815db51e43988c3ebb28719c388ae7f5e2ace93bf99dec12`),
    editable 3-page draw.io architecture, and 2-page Mentor Package.
- **Online Release Engineering & Static Showcase:**
  - Full-matrix 3-OS GitHub Actions CI (`ubuntu-latest`, `windows-latest`,
    `macos-latest`) including sdist-to-wheel reproducibility, DuckDB/SQLite
    parity, live composite action smoke, and `uvx` verification.
  - Deterministic `$0/month` static `SYNTHETIC` read-only showcase generator
    (`tools/release/build_showcase.py`) and manual-only GitHub Pages workflow
    (`.github/workflows/pages-showcase.yml`).
  - OIDC Trusted Publishing workflow (`.github/workflows/publish-lite.yml`,
    zero static tokens).

### Notes

- `meterproof-lite 0.1.0` is distributed via GitHub Releases (`lite-v0.1.0`,
  `v2.0.0`) with attached wheel, sdist, CycloneDX 1.5 SBOM, and `SHA256SUMS.txt`;
  PyPI publication is **not published** yet (`NOT_PUBLISHED`).
- All examples and test fixtures are `SYNTHETIC`; no production data, customer
  data, or money-saved claims are included.

## [1.0.0] - 2026-12-24

### Added

- Core `v1.0.0` public release (`efd6a4c`): real WAL/CDC (`Debezium`/`Kafka`) and
  `Flink` streaming path, independent SQL/dbt and pure-Python oracle reference,
  temporal replay and immutable CAS publication, differential verification,
  failure drills `T01-T12`, MP-004 incident evidence, local observability/security
  hardening, reproduction package, and benchmark/case-study documentation.

### Notes

- Core `v1.0.0` claims are scoped to their signed receipts and declared
  `SYNTHETIC`/historical `SANDBOX` evidence; no global completeness or
  production-accuracy claim is made.
