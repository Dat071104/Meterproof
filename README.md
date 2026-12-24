# METERPROOF

[![CI](https://github.com/Dat071104/Meterproof/actions/workflows/meterproof-ci.yml/badge.svg)](https://github.com/Dat071104/Meterproof/actions/workflows/meterproof-ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![PostgreSQL 18.7](https://img.shields.io/badge/PostgreSQL-18.7-4169E1?logo=postgresql&logoColor=white)](docs/architecture/TOOLCHAIN_PINS.md)
[![Debezium 3.7.1](https://img.shields.io/badge/Debezium-3.7.1-C8102E)](docs/architecture/TOOLCHAIN_PINS.md)
[![Kafka 4.3.2](https://img.shields.io/badge/Kafka-4.3.2-231F20?logo=apachekafka&logoColor=white)](docs/architecture/TOOLCHAIN_PINS.md)
[![Flink 2.2.1 Java 17](https://img.shields.io/badge/Flink-2.2.1%20(Java%2017)-E6526F?logo=apacheflink&logoColor=white)](docs/architecture/TOOLCHAIN_PINS.md)
[![dbt 1.11.17](https://img.shields.io/badge/dbt-1.11.17-FF694B?logo=dbt&logoColor=white)](docs/architecture/TOOLCHAIN_PINS.md)
[![Apicurio 3.4.1](https://img.shields.io/badge/Apicurio-3.4.1-8C4FFF)](docs/architecture/TOOLCHAIN_PINS.md)
[![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)](docs/architecture/TOOLCHAIN_PINS.md)

METERPROOF reconciles model-provider usage, provider spend, and customer charges with two independent calculation paths — SQL/dbt batch and a Debezium/Kafka/Flink streaming shadow — checked by a small independent pure-Python oracle. It does not turn timeouts, missing evidence, or path divergence into a silent zero. Each result is bound to a sealed source cut and can be replayed from immutable inputs.

**Release:** v1.0.0 · **Posture:** local demo · no public deployment · Flink lab on demand · synthetic demo data by default · external spend USD 0.

## Architecture

```mermaid
flowchart LR
    subgraph SRC["Three Evidence Sources"]
        A1["Application"]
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

    REPORT["Immutable Report Versions<br/>+ CAS-Fenced Pointer"]
    VERDICT --> REPORT

    API["Read-Only verification_api"]
    REPORT --> API
    OBS["Optional --profile obs<br/>Prometheus / Grafana"]
    REPORT --> OBS
```

`VERIFIED` applies only inside a declared sealed scope. A known missing mandatory segment is `INCOMPLETE`, an unattributable timeout is `UNDETERMINED`, unequal inputs are `NOT_COMPARABLE`, and calculation divergence stays `DIFFERENT` until localized as a business `MISMATCH`. The comparator consumes path outputs and the sealed manifest; it does not recompute business rules.

## Engineering Verification & Benchmarks

Results are bounded to executed local synthetic/sandbox cuts at the cited source revisions; they do not extend to untested data, topics, or durations.

| Area | Executed evidence (declared scope) | Detail |
|---|---|---|
| CDC & Streaming Crash Recovery (Debezium · Kafka · Flink Java 17) | Real PostgreSQL WAL → Debezium → Kafka → Flink Java 17 shadow. A TaskManager `SIGKILL` after JDBC commit and before the covering checkpoint recovered the same persisted keys, counts, and digest (`EQUAL`). An expired Kafka start offset failed closed with `OffsetUnavailableError` — no silent reset to earliest or latest. With the idempotency guard causally disabled, the same crash produced 3 valid duplicate-effect rows for 1 business key, versus 1 row without a crash, proving the guard is load-bearing. | [Reproduction runbook](docs/REPRODUCE.md) |
| Fault Injection (12+1 Scenarios), Mutation Testing (12/12 Killed: 8 Engine + 4 Oracle) & 3-Way Parity | 12 fault scenarios plus the MP-004 incident replay. Engine mutants killed: 4 SQL, 3 Flink, 1 incident pricing rule. Comparator/oracle meta-mutants killed: 4. No mutant produced a false `VERIFIED` in the executed set; each localized to exact keys with a failure slice. 13/13 parity cases matched across SQL, Flink, and oracle, including a $0.025 half-even rounding case. | [Reproduction runbook](docs/REPRODUCE.md) |
| Reconciliation Accuracy Benchmark (29-Case Comparative Suite) | 29 primary synthetic fault-injection scenarios across 4 strategies. METERPROOF persisted-verdict results: 13/13 affected `(origin, case, field)` localizations (2 of 15 targets missed), 10/11 abstention correctness on must-abstain scenarios, 3/3 shadow-defect detection, 0/10 false blocks on healthy scenarios, and 0/1 reconciliation-mismatch acceptance. Unsafe acceptance on 15 wrong/mismatch/insufficient-evidence scenarios: 1/15 METERPROOF vs 15/15 dbt-only, 5/15 totals parity, and 5/15 row diff. The one accepted duplicate-redelivery scenario is reported as a scored failure and not excluded; 75 total catalogue items include auxiliary tiers, repeats, and excluded cases outside the 29 primary denominator. | [docs/benchmarks/reconciliation_accuracy.md](docs/benchmarks/reconciliation_accuracy.md) |
| Streaming Performance, Backpressure & Latency Benchmark (Prometheus · Grafana) | Single local Docker run, 6 stepped `SYNTHETIC` workloads over PostgreSQL → Debezium → Kafka → Flink (heap `HashMapStateBackend`, `ListState`): 1,316.85 s (21.95 min) benchmark wall; 4,213 of 5,060 expected admitted events. `S0`–`S3` completed; `S4` and `S4c` reached their 480 s caps with 1,569/2,000 and 1,584/2,000 admitted. Peak sink drain 20.537 events/s (`S0`, n=10) and peak Flink-duration job throughput 9.044 events/s (`S2`); `S4`/`S4c` drained ~3.3 events/s with operator busy mean 997.0/998.4 ms/s and source backpressure max 1,000 ms/s. Heap state ~1.0–1.1 KB per admitted record (last state size 1,460,405/1,461,629 bytes); checkpoint duration p95 132.3 s/116.8 s. The strict saturation rule did not trigger because Kafka bounds lag continued draining. | [docs/benchmarks/streaming_performance.md](docs/benchmarks/streaming_performance.md) |
| Schema Evolution & DLQ Isolation (Apicurio BACKWARD Compatibility) | Apicurio Registry 3.4.1 (KafkaSQL) with `COMPATIBILITY=BACKWARD` and `VALIDITY=FULL`: adding an optional nullable property to closed `source_receipt.v1` registered as version 2; adding a required property was rejected on dry-run and real POST (`HTTP 400`, `RuleViolationException`, cause `/required/10`), versions stayed `["1","2"]`. Adding an optional named property to the open `cdc_transport_envelope.v1` was also rejected (`HTTP 400`, cause `/properties/source_identity/properties`), versions stayed `["1"]` — recorded as an observed compatibility-checker limit. Live `streaming-dlq`: healthy H1/H2 admitted across additive DDL with the same Flink job ID and `numRestarts=0`; hash-valid schema-breaking B1 was absent from `stream_inbox` and present in `meterproof.dlq.schema_violations` with reason `INVALID_RECEIPT`; healthy H3 admitted after isolation; 28 completed checkpoints. | [docs/benchmarks/schema_evolution.md](docs/benchmarks/schema_evolution.md) |
| Observability, WAL Recovery (22.5K Rows) & Operational Runbooks | Exported-snapshot + pgoutput fresh-cut recovery restored 22,526 rows after admission-checked WAL pressure (bounded batch, switch, total, time, and disk checks; the 256 KiB checkpoint/query reservation is empirical for this fixture, not a universal bound). 8 runbooks verified step-by-step (34 steps). 10 alert drills fired and resolved; 10 mutated controls did not fire as healthy alerts. Missing database metrics are emitted as unavailable, not zero. | [Operations manual](docs/ops/OPERATIONS_MANUAL.md) |

Transport is at-least-once; replay safety comes from transactional idempotent effects and sealed inputs.

## Streaming Performance Highlights

![Streaming latency and throughput](docs/benchmarks/assets/streaming_latency_throughput.png)

*Measured per-step latency percentiles and sink/job throughput from the local `SYNTHETIC` run (`*` marks cap-timed-out partial populations).*

![Backpressure and checkpoint state](docs/benchmarks/assets/streaming_backpressure_checkpoint.png)

*Measured Flink vertex backpressure/busy/idle and checkpoint duration/state size; heap `HashMapStateBackend` + `ListState` backend.*

## Architecture Trade-offs & Breaking Points

- **Flink Java 17 over PyFlink/Spark here:** Direct JVM control of event-time watermarks, checkpoints, and keyed state avoids Python UDF serialization overhead and keeps streaming logic independent from SQL/dbt and the oracle. Cost: duplicated policy logic must be maintained in each implementation and can drift if spec changes are not replay-tested ([ADR-001](docs/adr/ADR_001_INDEPENDENT_PROCESSING.md)).
- **Two paths + oracle + CAS pointer over one job:** Independent SQL/dbt and Flink candidates plus a comparator that does not recompute business rules reduce blind spots; sealed source-consistent cuts separate `DIFFERENT`/`NOT_COMPARABLE` from `MISMATCH`/`INCOMPLETE`/`UNDETERMINED`; immutable report versions with a CAS-fenced pointer stop stale publishers overwriting newer reports. Cost: more storage, manifest capture, and operational discipline ([ADR-002](docs/adr/ADR_002_SOURCE_MANIFEST.md), [ADR-003](docs/adr/ADR_003_PUBLICATION_AND_ISOLATION.md)).
- **Current limits, stated plainly:** The Flink candidate uses heap-backed ListState (not RocksDB) with state TTL disabled, so unbounded-state safety and cross-version checkpoint migration are unproven. The lab is a single-node local Docker allocation (~7.61 GiB), the cut-retirement ledger is a local single-writer SQLite file, and demo data is synthetic by default.
- **What saturates first at larger scale:** In the current lab, the per-record `JdbcCandidateSink` drain saturates before WAL growth becomes the limit, followed by single-node PostgreSQL WAL/replication-slot pressure, single-writer ledger contention, and heap state growth. The scaling path is partitioned Kafka topics, managed state with retention-aligned TTL, batched asynchronous idempotent sink writes, distributed transactional cut coordination, and BACKWARD-compatible schema checks (e.g., Apache-2.0 Apicurio).

## Quickstart

Clone v1.0.0, then follow [docs/REPRODUCE.md](docs/REPRODUCE.md) phase by phase. Maven builds run only inside `maven:3.10-eclipse-temurin-17`; no host JDK is used.

| Tier | What it proves | How to run |
|---|---|---|
| **Tier A — Offline checks** | Formatting, types, contract/unit tests, ADR and hygiene checks with no Docker services | Phase 1 in [docs/REPRODUCE.md](docs/REPRODUCE.md) |
| **Tier B — Local demo** | Read-only `verification_api` over SQL/dbt-seeded immutable reports, health/readiness, and application rollback `N -> N-1` with report history preserved | Phase 2 in [docs/REPRODUCE.md](docs/REPRODUCE.md) |
| **Tier C — Streaming + incident replay** | Clean-clone differential replay through PostgreSQL WAL, Debezium, Kafka, Flink, dbt, and the oracle; capsule parity asserted | Phase 3 in [docs/REPRODUCE.md](docs/REPRODUCE.md) |

## License

Apache-2.0 — see [LICENSE](LICENSE). Third-party components keep their own licenses.
