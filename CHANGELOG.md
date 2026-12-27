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

## [2.1.0] - 2026-12-27

### Performance & Reliability (Flink Java 17 Engine)

- **Eliminated $O(N^2)$ sink & operator bottlenecks (`JdbcCandidateSink.java`, `CandidateOperator.java`, commit `268226e`):**
  - Replaced per-event full `stream_inbox` `SELECT` scans and full-history sequential `INSERT` loops with a fail-closed, attempt-scoped `committedInbox` cache, delta single/batch `INSERT`, and cached `PreparedStatement`s (mandatory cache invalidation on rollback or `readAttempt` change).
  - Pre-indexed `casesByReceiptId` / `observationsByCase`, cached `timingDir` and `boundsNode`, and added verified-attempt dirty-case flushing for large single-case streams (`> 64` receipts) while keeping per-record evaluation for all small Fault Lab / MP-004 cases and leaving `CandidateEvaluator.java` byte-for-byte unchanged (`SHA-256 6b2439f6...`).
  - Verified bit-reproducible containerized Maven JAR (`5cb6cb68...`), live `METERPROOF_JDBC_SMOKE=1` (`8/8 PASS`: `sqlSelects=1`, `sqlInsertExecs=100` for `N=100`), live clean-stack **MP-004 3-way parity (`4/4` business digests identical to frozen G5 capsule)**, and `p4_sink_mutant_lab` compatibility.
- **Measured Streaming Benchmark Before (`v2.0.0`) vs After (`v2.1.0`) (`seed=20261224`, local Docker):**
  - All `6/6` steps (`S0`–`S4c`, `5,060/5,060` events) now reach `COMPLETED` with zero timeouts (total wall `1,316.85 s` → `318.13 s`, `-75.8%`).
  - `S4` (2,000 events, 2,000 keys): `SATURATED_TIMEOUT` (`3.314 ev/s`, `p99 494.7 s`, `ckpt p95 132.3 s`) → `COMPLETED` (`56.109 ev/s` `16.93×`, `p99 67.3 s` `-86.4%`, `ckpt p95 6.5 s` `-95.1%`).
  - `S4c` (2,000 events, 20 keys): `SATURATED_TIMEOUT` (`3.338 ev/s`, `p99 497.4 s`, `ckpt p95 116.8 s`) → `COMPLETED` (`67.750 ev/s` `20.30×`, `p99 58.7 s` `-88.2%`, `ckpt p95 4.8 s` `-95.9%`).

### Hygiene, Release Guard & Documentation

- **Surface A anti-leak sanitizer & idempotency (`tools/release/prepare_surface_a.py`):** excluded internal ops/review/status docs from public Surface A, added idempotent fail-closed sanitizers for `.gitleaks.toml`, `CONTRIBUTING.md`, `.github/workflows/meterproof-ci.yml`, and `infra/compose/.dockerignore`, and added automated anti-leak verification.
- **Release notes encoding & Markdown guard (`tools/release/release_notes_guard.py`):** CommonMark line-based fence parser rejecting UTF-8 BOM, control characters (`\x08`), and unclosed code fences.
- **Flagship README storefront & doc accuracy:** refactored `README.md` top 35 lines for 30-second technical review (moving governance/gate receipts to a bottom `<details>` appendix while preserving all honest boundaries), fixed `docs/REPRODUCE.md` (`--branch main` + clean Surface A steps), cleaned `docs/REFERENCES.md`, `docs/architecture/REPOSITORY_STRUCTURE.md`, `STACK_AND_CAPABILITIES.md`, and all 17 `ARCHITECTURE_BOUNDARY.md` files.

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
