# METERPROOF

[![CI](https://github.com/Dat071104/Meterproof/actions/workflows/meterproof-ci.yml/badge.svg)](https://github.com/Dat071104/Meterproof/actions/workflows/meterproof-ci.yml)
[![Overlay Contracts](https://github.com/Dat071104/Meterproof/actions/workflows/meterproof-overlay-contracts.yml/badge.svg)](https://github.com/Dat071104/Meterproof/actions/workflows/meterproof-overlay-contracts.yml)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![PostgreSQL 18.7](https://img.shields.io/badge/PostgreSQL-18.7-4169E1?logo=postgresql&logoColor=white)](docs/architecture/TOOLCHAIN_PINS.md)
[![Debezium 3.7.1](https://img.shields.io/badge/Debezium-3.7.1-C8102E)](docs/architecture/TOOLCHAIN_PINS.md)
[![Kafka 4.3.2](https://img.shields.io/badge/Kafka-4.3.2-231F20?logo=apachekafka&logoColor=white)](docs/architecture/TOOLCHAIN_PINS.md)
[![Flink 2.2.1 Java 17](https://img.shields.io/badge/Flink-2.2.1%20(Java%2017)-E6526F?logo=apacheflink&logoColor=white)](docs/architecture/TOOLCHAIN_PINS.md)
[![dbt 1.11.17](https://img.shields.io/badge/dbt-1.11.17-FF694B?logo=dbt&logoColor=white)](docs/architecture/TOOLCHAIN_PINS.md)
[![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)](docs/architecture/TOOLCHAIN_PINS.md)

METERPROOF is a failure-aware reconciliation system for AI application usage, provider spend, and customer charges, proven with dual independent SQL/dbt and Flink pipelines plus an independent pure-Python oracle. It refuses to collapse timeouts, missing evidence, or engine divergence into a silent zero: every verdict is cut-bound, replayable, and backed by an executed gate receipt.

> **Honest posture:** **local demo** · **no public deployment** · **Flink lab on demand** (`v3.4`). Core `P0–P6` are signed `PASS` (`G1 CONDITIONAL_GO (condition CLOSED)`); `P7 / G7` is `IN_PROGRESS` on `p7/wave-09-p7` with `7/7` r7 live feasibility probe groups accepted; local demo/lab external cost is USD `0` (historical G1C `SANDBOX` probe: USD `0.00000099`); default demo data is `SYNTHETIC`. Every claim in this repository links to an executed receipt in [`docs/gates/`](docs/gates/) or it is not made.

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

    API["Read-Only verification_api"]
    REPORT --> API
    OBS["Optional --profile obs<br/>Prometheus / Grafana"]
    REPORT --> OBS
```

A result is `VERIFIED` only inside an explicitly covered sealed scope. A missing known segment becomes `INCOMPLETE`, an unattributable timeout becomes `UNDETERMINED`, and engine-level divergence stays `DIFFERENT` rather than being mislabeled as a business `MISMATCH`.

## Verified Correctness & Fault-Injection Proof (G4–G6 Signed Receipts)

| Gate | Verified Evidence | Receipt |
|---|---|---|
| **G4 — Real CDC & Streaming Recovery** | Real Flink TaskManager `SIGKILL` after JDBC commit / before covering checkpoint recovers identical state and coordinates (`EQUAL`). Expired Kafka start offset fails closed with `OffsetUnavailableError` (no silent `earliest`/`latest` reset). A causal disabled-idempotency mutant detects duplicate effects (`1` vs `3` rows). | [G4_GATE_RECEIPT.md](docs/gates/G4/G4_GATE_RECEIPT.md) |
| **G5 — Fault Lab, Mutation & MP-004 Incident** | `12/12` Fault Lab rows (`T01–T12`) passed. **`8/8` independent engine mutants killed** (`4` SQL `T06`, `3` Flink JAR `T07`, `1` `MP-004` SQL pricing on the covered baseline) + **`4/4` separate comparator/oracle meta-mutants killed (`T11`)**. `13/13` 3-way parity (`SQL == Flink == Pure-Python Oracle`, including `$0.025` half-even rounding). `MP-004` incident independent clean-stack replay matched `155/155` canonical business fields. `165/165` integration + `27/27` Maven unit/JDBC + `302` offline tests at G5 freeze. | [G5_GATE_RECEIPT.md](docs/gates/G5/G5_GATE_RECEIPT.md) · [MP-004](docs/gates/G5/MP-004/README.md) |
| **G6 — Demo, Observability & Security** | `8/8` operational runbooks (`34/34` steps) passed. `10/10` Prometheus alert drills + `10/10` causal mutated controls. Admission-checked WAL pressure and fresh-cut recovery (`22,526` rows). Read-only `verification_api` with `N -> N-1` rollback preserving immutable report history. `202/202` full writer regression (`0` skipped) + `414` offline tests. Gitleaks full history/tree `0` leaks. USD `0`. | [G6_GATE_RECEIPT.md](docs/gates/G6/G6_GATE_RECEIPT.md) |
| **P7 (`IN_PROGRESS`, `p7/wave-09-p7`)** | Clean-clone self-reproduction packaged ([`docs/REPRODUCE.md`](docs/REPRODUCE.md)), `53`-receipt hash-bound evidence index, and `7/7` live r7 feasibility probe groups (`14/14` cases) accepted with `C4 diff = 0` ahead of the formal `B0/B1/B2 vs METERPROOF` comparative cohort. | [TEST_EVIDENCE_INDEX.md](docs/evidence/TEST_EVIDENCE_INDEX.md) |

## Architecture Trade-offs & Breaking Points

- **Why Flink Java 17 instead of PyFlink or Spark Structured Streaming?** Event-time watermarks, checkpoints, and keyed state stay under explicit JVM control without Python UDF serialization overhead, and the Java implementation stays cleanly independent from SQL/dbt and the Python oracle per [`ADR-001`](docs/adr/ADR_001_INDEPENDENT_PROCESSING.md).
- **Why dual-path (SQL/dbt + Flink) + independent oracle + CAS pointer instead of one streaming job?** Removes single-implementation blind spots; source-consistent cuts per [`ADR-002`](docs/adr/ADR_002_SOURCE_MANIFEST.md) separate engine divergence (`DIFFERENT`) from business `MISMATCH` and evidence gaps (`INCOMPLETE`/`UNDETERMINED`); CAS-fenced publication per [`ADR-003`](docs/adr/ADR_003_PUBLICATION_AND_ISOLATION.md) prevents stale overwrites.
- **Real current limits:** Local single-node Docker lab (`~7.61 GiB` shared allocation, `SYNTHETIC` data by default, USD `0`); at-least-once transport with idempotent effects and no end-to-end exactly-once claim; `VERIFIED` applies only to a declared sealed scope and never global completeness; empirical `256 KiB` WAL checkpoint/query reservation in G6 (`SEC-13` narrowed, not universally bounded); single-writer local SQLite cut-retirement ledger; unbounded Flink state TTL and cross-version checkpoint migration remain unproven.
- **What breaks first at 100x scale:** Single-node PostgreSQL WAL/slot pressure and the local SQLite cut ledger break first, followed by JDBC sink write contention and unbounded RocksDB state growth. The cloud evolution path needs partitioned Kafka topics plus distributed transactional cut coordination, batched/async idempotent sink writes, retention-aligned RocksDB state TTL, and backward-compatible Schema Registry governance (e.g., Apache-2.0 Apicurio).

## Local Demo, Operations Disclosure & Quickstart

- **Deployment boundary:** Runs strictly on the local Docker workstation (`SYNTHETIC` demo data by default; zero public cloud deployment, zero public DNS/TLS ingress, zero paid external API/model calls, USD `0`).
- **On-demand cluster lab:** The PostgreSQL WAL -> Debezium -> Kafka -> Flink shadow pipeline (`--profile full`) and optional Prometheus/Grafana stack (`--profile obs`) run on demand locally for verification and replay drills, while the isolated local demo stack (`infra/compose/compose.p6-demo.yaml`) serves SQL/dbt-seeded immutable reports read-only through `verification_api`.
- **Operations & runbooks:** [`docs/ops/OPERATIONS_MANUAL.md`](docs/ops/OPERATIONS_MANUAL.md) and [`docs/ops/runbooks/`](docs/ops/runbooks/).

| Tier | What it proves | How to run |
|---|---|---|
| **Tier A — Offline CI** | Contracts, unit tests, static checks, overlay, ADRs, and claims audit with no Docker or network needed | Follow Phase 1 in [`docs/REPRODUCE.md`](docs/REPRODUCE.md) |
| **Tier B — Local Demo** | Read-only `verification_api` over SQL/dbt-seeded immutable reports, health/readiness, and `N -> N-1` rollback probe | Follow Phase 2 in [`docs/REPRODUCE.md`](docs/REPRODUCE.md) |
| **Tier C — Full CDC + Flink Lab + MP-004** | Clean-clone differential MP-004 reproduction through real PostgreSQL WAL, Debezium, Kafka, Flink, dbt, and the pure-Python oracle | Follow Phase 3 in [`docs/REPRODUCE.md`](docs/REPRODUCE.md) |

## Program Tracks & Roadmap

| Track | Milestones | Gate posture | Scope |
|---|---|---|---|
| **Core** | `P0–P7` | `G0, G2–G6 PASS`; `G1 CONDITIONAL_GO (condition CLOSED)`; `G7 IN_PROGRESS` | Evidence model, durable ingestion, temporal replay, CDC/Flink shadow, differential verifier, fault lab `T01–T12`, MP-004 incident, local demo/observability/security, reproducibility and benchmark preregistration |
| **Lite** | `L0–L3` | `PLANNED` | Local-first CLI/SDK/GitHub Action over the same contracts, no cluster required |
| **Atlas** | `A0–A5` | `PLANNED` | Read-only governed analytics and evidence-grounded AI incident analyst |
| **Adoption** | `U0–U2` | `PLANNED` | Problem validation, onboarding, repeat-usage evidence |

- Planned Post-G7 `Core v1.1` extensions (deferred until after the Core v1.0 G7 freeze): a Prometheus/Grafana streaming load, backpressure, and latency benchmark, plus an Apache-2.0 Schema Registry `T13` schema-evolution drill.

## Start Here & License

- Project authority and reading order: [`docs/METERPROOF_START_HERE.md`](docs/METERPROOF_START_HERE.md)
- Reproduce locally (tier-by-tier from a clean clone): [`docs/REPRODUCE.md`](docs/REPRODUCE.md)
- Gate & test evidence index: [`docs/evidence/TEST_EVIDENCE_INDEX.md`](docs/evidence/TEST_EVIDENCE_INDEX.md)
- Current status and resume point: [`docs/ops/PROJECT_STATUS.md`](docs/ops/PROJECT_STATUS.md)
- Architecture, ERD, and lineage: [`docs/architecture/ARCHITECTURE_DECISIONS.md`](docs/architecture/ARCHITECTURE_DECISIONS.md), [`docs/architecture/ERD.md`](docs/architecture/ERD.md), [`docs/architecture/LINEAGE_AND_TRACE.md`](docs/architecture/LINEAGE_AND_TRACE.md)
- Milestones and gates: [`docs/milestones/MILESTONE_INDEX.md`](docs/milestones/MILESTONE_INDEX.md)
- How the AI advisor/executor workflow runs: [`docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md`](docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md)

License: Apache-2.0 (see [LICENSE](LICENSE)). Third-party components keep their own licenses.
