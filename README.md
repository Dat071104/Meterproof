# METERPROOF

[![CI](https://github.com/Dat071104/Meterproof/actions/workflows/meterproof-ci.yml/badge.svg)](https://github.com/Dat071104/Meterproof/actions/workflows/meterproof-ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![PostgreSQL 18.7](https://img.shields.io/badge/PostgreSQL-18.7-4169E1?logo=postgresql&logoColor=white)](docs/architecture/TOOLCHAIN_PINS.md)
[![Debezium 3.7.1](https://img.shields.io/badge/Debezium-3.7.1-C8102E)](docs/architecture/TOOLCHAIN_PINS.md)
[![Kafka 4.3.2](https://img.shields.io/badge/Kafka-4.3.2-231F20?logo=apachekafka&logoColor=white)](docs/architecture/TOOLCHAIN_PINS.md)
[![Flink 2.2.1 Java 17](https://img.shields.io/badge/Flink-2.2.1%20(Java%2017)-E6526F?logo=apacheflink&logoColor=white)](docs/architecture/TOOLCHAIN_PINS.md)
[![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)](docs/architecture/TOOLCHAIN_PINS.md)

METERPROOF reconciles AI metered usage across application logs, provider billing records, and invoices, preventing silent revenue leakage, unlinked spend, and unattributed timeout misbilling. It pairs two independent SQL/dbt and CDC/Flink paths with a pure-Python oracle so missing or divergent evidence never collapses silently to zero.

**Interactive static showcase (`USD 0/month`, strict CSP, zero scripts):** [https://dat071104.github.io/Meterproof/](https://dat071104.github.io/Meterproof/)

**1-command local CLI preview via `uvx` (no Docker needed):**
```text
uvx --python 3.13 --from https://github.com/Dat071104/Meterproof/releases/download/lite-v0.1.0/meterproof_lite-0.1.0-py3-none-any.whl meterproof doctor --json
```

### Headline Engineering Results

| Area | Measured result |
|---|---|
| Reconciliation Safety (29 fault scenarios) | `100%` (`15/15`, dbt-only) and `33.3%` (`5/15`, totals/row-diff) → **`6.7%` (`1/15`, METERPROOF)** unsafe acceptance; `0/10` false blocks; `12/12` mutants killed ([reconciliation_accuracy.md](docs/benchmarks/reconciliation_accuracy.md)) |
| Dual-Path Streaming & $O(N^2) \to O(N)$ Optimization | PostgreSQL 18.7 WAL → Debezium 3.7.1 → Kafka 4.3.2 → Flink 2.2.1 (Java 17) + Apicurio Registry 3.4.1 `T13` DLQ isolation; Flink sink/operator optimization lifted `S4`/`S4c` (2,000 events) from `SATURATED_TIMEOUT` (`3.3 ev/s`, `p99 494.7–497.4 s`) to **`COMPLETED` (`56.1` / `67.8 ev/s`, `16.9×`–`20.3×`, `p99 -86.4%`–`-88.2%`, `ckpt p95 -95.1%`–`-95.9%`)** ([streaming_performance.md](docs/benchmarks/streaming_performance.md), [schema_evolution.md](docs/benchmarks/schema_evolution.md)) |
| Local-First CLI & Supply Chain (`meterproof-lite 0.1.0`) | Reproducible PEP 625/639 wheel + sdist, CycloneDX 1.5 SBOM, byte-identical DuckDB/SQLite parity, 3-OS CI + composite GitHub Action |
| Read-Only Governed Analytics (`Atlas`) | `18 canonical metrics`, zero-dependency `7-node` typed state-graph Incident Analyst (`30/30` golden eval, `ai_enabled=false`, `USD 0`), `NI-1..NI-12` Core byte-invariance |

## Architecture at a Glance

```mermaid
flowchart LR
    subgraph SRC["Three Evidence Sources"]
        A1["Owner App"]
        A2["Provider Records"]
        A3["Invoice / Export"]
    end

    PG["PostgreSQL 18.7<br/>WAL + Immutable Receipts"]
    A1 --> PG
    A2 --> PG
    A3 --> PG

    subgraph PATHS["Two Independent Paths"]
        SQL["SQL/dbt Batch Reference"]
        CDC["Debezium 3.7.1"] --> KAFKA["Kafka 4.3.2"] --> FLINK["Flink 2.2.1 (Java 17) Shadow"]
    end
    PG --> SQL
    PG --> CDC

    CUT["Source-Consistent Cut<br/>+ Independent Pure-Python Oracle"]
    SQL --> CUT
    FLINK --> CUT

    VERDICT["Verification Decision<br/>VERIFIED / MISMATCH / INCOMPLETE / UNDETERMINED / NOT_COMPARABLE"]
    CUT --> VERDICT

    REPORT["Immutable Report<br/>+ CAS-Fenced Pointer"]
    VERDICT --> REPORT

    API["Read-Only verification_api / Atlas read-only UI"]
    REPORT --> API
    LITE["Lite local-only CLI / SDK / Action"] -. "user exports" .-> VERDICT
    OBS["Optional --profile obs<br/>Prometheus / Grafana"] -.-> API
```

A result is `VERIFIED` only inside an explicitly covered sealed scope. A missing known segment becomes `INCOMPLETE`, an unattributable timeout becomes `UNDETERMINED`, and engine-level divergence stays `DIFFERENT` rather than being mislabeled as a business `MISMATCH`.

Further architecture references: [`ARCHITECTURE_DECISIONS.md`](docs/architecture/ARCHITECTURE_DECISIONS.md), [`ERD.md`](docs/architecture/ERD.md), [`LINEAGE_AND_TRACE.md`](docs/architecture/LINEAGE_AND_TRACE.md), [`SOURCE_CUT_PROTOCOL.md`](docs/architecture/SOURCE_CUT_PROTOCOL.md), [`ADR_009`](docs/adr/ADR_009_LITE_LOCAL_ARCHITECTURE.md), [`ADR_010`](docs/adr/ADR_010_ATLAS_EVIDENCE_GROUNDED_AI.md), and [`reconciliation_accuracy.md`](docs/benchmarks/reconciliation_accuracy.md).

## Shipped Technical Tracks

### Track 1 — METERPROOF Core (`P0–P7`)

- **Dual-path + independent oracle:** SQL/dbt batch reference and PostgreSQL 18.7 WAL → Debezium 3.7.1 → Kafka 4.3.2 → Flink 2.2.1 (Java 17) shadow pipeline, compared against an independent pure-Python oracle on a source-consistent cut.
- **Verified failure semantics:** `12/12` Fault Lab rows (`T01–T12`), `12/12` mutants killed (`8` engine mutants + `4` comparator/oracle meta-mutants), `29/29` comparative benchmark cases, and 3-way parity including half-even money rounding.
- **Streaming performance & backpressure evidence:** [`docs/benchmarks/streaming_performance.md`](docs/benchmarks/streaming_performance.md) with charts [`streaming_latency_throughput.png`](docs/benchmarks/assets/streaming_latency_throughput.png) and [`streaming_backpressure_checkpoint.png`](docs/benchmarks/assets/streaming_backpressure_checkpoint.png).
- **Schema evolution:** Apicurio Registry 3.4.1 `T13` schema-evolution and DLQ-isolation evidence in [`docs/benchmarks/schema_evolution.md`](docs/benchmarks/schema_evolution.md).
- **Receipts:** [`G4`](docs/gates/G4/G4_GATE_RECEIPT.md), [`G5`](docs/gates/G5/G5_GATE_RECEIPT.md), [MP-004 incident](docs/gates/G5/MP-004/README.md), [`G6`](docs/gates/G6/G6_GATE_RECEIPT.md), [`G7`](docs/gates/G7/G7_GATE_RECEIPT.md).

### Track 2 — METERPROOF Lite (`L0–L3`)

METERPROOF Lite is a 1-command local-only usage audit over user-supplied `app_logs.v1`, `provider_records.v1`, `invoice_export.v1`, and `policy.v1` exports — no cluster, account, Docker, or network call required.

```text
meterproof audit      # local audit producing deterministic JSON + HTML reports
meterproof convert    # narrow offline adapters for OpenRouter generations / LiteLLM spend logs
meterproof gate       # CI gate emitting JSON, HTML, SARIF 2.1.0, and JUnit artifacts
meterproof playground # 4 synthetic MP-004 failure scenarios (covered, timeout, mismatch, partial)
meterproof doctor     # offline readiness / diagnostics summary (--json supported)
```

- **Honest local boundary:** guarantee tier `LITE_LOCAL_EXPORT_ONLY`, `core_streaming_replay_executed: false`, zero network calls, zero default telemetry.
- **Storage parity:** DuckDB default local store with a stdlib SQLite fallback producing byte-identical JSON and HTML reports when DuckDB is unavailable.
- **SDK & GitHub Action:** typed Python SDK and composite action [`.github/actions/meterproof-lite-gate/action.yml`](.github/actions/meterproof-lite-gate/action.yml); example workflow [`docs/lite/examples/github_workflow_lite_gate.yml`](docs/lite/examples/github_workflow_lite_gate.yml).
- **Reproducible release prep:** deterministic PEP 625 sdist + PEP 639 wheel metadata, CycloneDX 1.5 SBOM, `SHA256SUMS.txt`, and secret scan via [`packaging/lite/release_prep.py`](packaging/lite/release_prep.py); Trusted Publishing OIDC workflow [`.github/workflows/publish-lite.yml`](.github/workflows/publish-lite.yml) (no static tokens).
- **Docs:** [`docs/lite/QUICKSTART.md`](docs/lite/QUICKSTART.md), [`L2_3_CI_VERIFICATION_GATE.md`](docs/lite/L2_3_CI_VERIFICATION_GATE.md), [`L2_4_FAILURE_PLAYGROUND.md`](docs/lite/L2_4_FAILURE_PLAYGROUND.md), [`L3_1_RELEASE_HYGIENE_AND_REPRODUCIBLE_BUILD.md`](docs/lite/L3_1_RELEASE_HYGIENE_AND_REPRODUCIBLE_BUILD.md), [`L3_2_ONBOARDING_DIAGNOSTICS_AND_ERROR_CATALOG.md`](docs/lite/L3_2_ONBOARDING_DIAGNOSTICS_AND_ERROR_CATALOG.md), [`L3_3_COMMUNITY_SUPPORT_AND_COMPATIBILITY.md`](docs/lite/L3_3_COMMUNITY_SUPPORT_AND_COMPATIBILITY.md), and [`MP-004 playground`](docs/lite/examples/mp004_playground/README.md).

### Track 3 — METERPROOF Atlas (`A0–A5`)

- **Strictly read-only governed analytics:** `18 canonical metrics` in a KPI mart with evidence capsules and claim-to-evidence drill-down; `READ-ONLY — Core is sole authoritative verifier; Atlas cannot alter financial state`.
- **Bounded grounded AI Incident Analyst:** zero-dependency `7-node` typed state-graph Incident Analyst (LangGraph-compatible interface; no external `langgraph` runtime dependency) with `30/30` golden eval (`1.0` numeric exact match, `1.0` citation precision, `0.0` unsupported certainty, `1.0` correct abstention, `0.0` policy violation escape); `ai_enabled=false`, `usd_cost=0.00` deterministic offline mode.
- **Non-interference proof:** `NI-1..NI-12` Core byte-invariance proof.
- **Deterministic E2E capstone:** 13-step read-only walkthrough with `trace_sha256=b5a465f401bf969e815db51e43988c3ebb28719c388ae7f5e2ace93bf99dec12` ([`A5_2_MP004_CAPSTONE_DEMO_AND_EVIDENCE_INDEX.md`](docs/atlas/A5_2_MP004_CAPSTONE_DEMO_AND_EVIDENCE_INDEX.md)).
- **Docs:** [`A0_2_KPI_AND_ANALYTICS_CATALOGUE.md`](docs/atlas/A0_2_KPI_AND_ANALYTICS_CATALOGUE.md), [`A3_INCIDENT_ANALYST_AND_FAILURE_CASES.md`](docs/atlas/A3_INCIDENT_ANALYST_AND_FAILURE_CASES.md), [`A4_EVALUATION_AND_NON_INTERFERENCE.md`](docs/atlas/A4_EVALUATION_AND_NON_INTERFERENCE.md), [`A5_1_UNIFIED_READ_ONLY_UX.md`](docs/atlas/A5_1_UNIFIED_READ_ONLY_UX.md), and [`AG5`](docs/gates/AG5/AG5_GATE_RECEIPT.md).
- **Editable architecture:** 3-page [`METERPROOF_CORE_ATLAS_LITE.drawio`](docs/architecture/METERPROOF_CORE_ATLAS_LITE.drawio) plus rendered [`METERPROOF_ARCHITECTURE.svg`](docs/architecture/METERPROOF_ARCHITECTURE.svg).

## Quickstart Tiers

| Tier | What it proves | How to run |
|---|---|---|
| **Tier A — Offline CI** | Contracts, unit, Lite, Atlas, release, and static checks with no Docker or network needed | Phase 1 in [`docs/REPRODUCE.md`](docs/REPRODUCE.md) |
| **Tier B — Local Demo** | Read-only `verification_api` over SQL/dbt-seeded immutable reports, health/readiness, and `N -> N-1` rollback probe | Phase 2 in [`docs/REPRODUCE.md`](docs/REPRODUCE.md) |
| **Tier C — Full CDC + Flink Lab + MP-004** | Clean-clone differential MP-004 reproduction through real PostgreSQL WAL, Debezium, Kafka, Flink, dbt, and the pure-Python oracle | Phase 3 in [`docs/REPRODUCE.md`](docs/REPRODUCE.md) |

## Static USD 0 Showcase

- **Interactive static preview (USD 0/month, no public backend):** [https://dat071104.github.io/Meterproof/](https://dat071104.github.io/Meterproof/) (`SYNTHETIC DEMO — READ-ONLY — NO PUBLIC BACKEND`).
- Generated deterministically by [`tools/release/build_showcase.py`](tools/release/build_showcase.py) capturing real offline Lite MP-004 HTML reports, read-only Atlas pages, the 13-step E2E walkthrough JSON, and Core benchmark charts into self-contained HTML with strict CSP, zero CDN assets, and zero scripts. Deployed strictly via manual `workflow_dispatch` ([`.github/workflows/pages-showcase.yml`](.github/workflows/pages-showcase.yml)).

<details>
<summary>Verification Receipts, Governance & Honest Scope Boundaries</summary>

> **Honest posture:** **local demo** · **no public deployment** · **Flink lab on demand**. Default demo data is `SYNTHETIC`; local lab and static showcase external cost is USD `0`. No production-ready, uptime, money-saved, or global-completeness claim is made.

| Program | Gate posture | Honest limitations |
|---|---|---|
| **Core** | `G0, G2–G7 PASS`; `G1 HUMAN_CONDITIONAL_GO` (condition closed) | `VERIFIED` applies only to a declared sealed scope; at-least-once transport with idempotent effects and no end-to-end exactly-once claim; local single-node lab only. |
| **Atlas** | `AG0–AG5 PASS` (`DEC-0041`, tag `atlas-v1.0.0`) | Strictly read-only; no mutation of financial state; AI mode default `ai_enabled=false` with USD 0 deterministic grounding; zero-dependency 7-node typed state graph (no external `langgraph` runtime dependency). |
| **Lite** | `LG0, LG2, LG3 PASS` (`DEC-0042`, `0.1.0`, tag `lite-v0.1.0`); `LG1 HUMAN_CONDITIONAL_GO` | `L1.4 NOT_RUN`; `PyPI NOT_PUBLISHED` (OIDC workflow ready; wheel/sdist/SBOM published on GitHub Releases). |
| **Adoption** | `U0` `IN_PROGRESS`; `U0.2 NOT_STARTED`; `U1–U2 NOT_STARTED` | External median onboarding time `UNMEASURED`; no fabricated users, interviews, or savings. |

### Verified Evidence & Benchmarks

| Evidence | Verified result | Receipt |
|---|---|---|
| Real CDC & streaming recovery | Flink `SIGKILL` recovery identical state; expired offset fails closed; disabled-idempotency mutant detected (`1` vs `3` rows) | [G4](docs/gates/G4/G4_GATE_RECEIPT.md) |
| Fault Lab, mutation & MP-004 | `12/12` Fault Lab rows, `12/12` mutants killed, `13/13` 3-way parity, MP-004 clean-stack replay `155/155` fields | [G5](docs/gates/G5/G5_GATE_RECEIPT.md) · [MP-004](docs/gates/G5/MP-004/README.md) |
| Demo, observability & security | `8/8` runbooks, `10/10` alert drills, read-only `verification_api` with `N -> N-1` rollback, `0` secret leaks, USD `0` | [G6](docs/gates/G6/G6_GATE_RECEIPT.md) |
| Lite local audit & release hygiene | 4-scenario playground, byte-identical DuckDB/SQLite outputs, reproducible wheel/sdist, CycloneDX 1.5 SBOM, `0` secret findings | [LG0](docs/gates/LG0/LG0_GATE_RECEIPT.md) · [LG2](docs/gates/LG2/LG2_GATE_RECEIPT.md) · [L3.1](docs/gates/LG3/L3.1_receipt.md) |
| Atlas KPI mart, analyst & E2E | `18 canonical metrics`, `7-node` analyst, `30/30` golden eval, `NI-1..NI-12` non-interference, 13-step walkthrough | [AG5](docs/gates/AG5/AG5_GATE_RECEIPT.md) · [A5.2](docs/gates/AG5/A5.2_receipt.md) |
| Reproducibility & benchmark index | Clean-clone reproduction and hash-bound evidence index | [REPRODUCE.md](docs/REPRODUCE.md) · [TEST_EVIDENCE_INDEX.md](docs/evidence/TEST_EVIDENCE_INDEX.md) |

### Operations & Release Packet

- **Deployment boundary:** **local demo** only — **no public deployment**, zero public DNS/TLS ingress, zero paid external API/model calls, default demo data `SYNTHETIC`, USD `0`.
- **On-demand cluster lab:** PostgreSQL WAL → Debezium → Kafka → Flink shadow pipeline (`--profile full`) and optional Prometheus/Grafana (`--profile obs`) run as **Flink lab on demand** locally for verification and replay drills; the isolated local demo stack (`infra/compose/compose.p6-demo.yaml`) serves SQL/dbt-seeded immutable reports read-only through `verification_api`.
- **Operations:** [`docs/ops/OPERATIONS_MANUAL.md`](docs/ops/OPERATIONS_MANUAL.md), [`docs/architecture/STACK_AND_CAPABILITIES.md`](docs/architecture/STACK_AND_CAPABILITIES.md), [`docs/architecture/SECURITY_PRIVACY_COST.md`](docs/architecture/SECURITY_PRIVACY_COST.md).
- **Release notes & manifests:** [`CORE_V1_RELEASE_MANIFEST.md`](docs/release/CORE_V1_RELEASE_MANIFEST.md), [`LITE_V1_RELEASE_NOTES.md`](docs/release/LITE_V1_RELEASE_NOTES.md), [`ATLAS_V1_RELEASE_NOTES.md`](docs/release/ATLAS_V1_RELEASE_NOTES.md).
- **Evidence & repository map:** [`TEST_EVIDENCE_INDEX.md`](docs/evidence/TEST_EVIDENCE_INDEX.md), [`MILESTONE_INDEX.md`](docs/milestones/MILESTONE_INDEX.md), [`TOOLCHAIN_PINS.md`](docs/architecture/TOOLCHAIN_PINS.md), [`BRANCH_AND_RELEASE_POLICY.md`](docs/architecture/BRANCH_AND_RELEASE_POLICY.md).
- **Contributing, security, changelog:** [`CONTRIBUTING.md`](CONTRIBUTING.md), [`SECURITY.md`](SECURITY.md), [`CHANGELOG.md`](CHANGELOG.md).

</details>

License: Apache-2.0 (see [LICENSE](LICENSE)). Third-party components keep their own licenses.
