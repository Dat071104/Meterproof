# Streaming Load, Backpressure, and Latency Benchmark

## Executive Summary — $O(N^2) \to O(N)$ Sink & Operator Optimization (`v2.0.0` → `v2.1.0`)

In the `v2.0.0` baseline (`JAR cbafb8fa...`), `S4` (2,000 events, 2,000 keys) and `S4c` (2,000 events, 20 keys) both hit their 8-minute caps (`SATURATED_TIMEOUT`), draining at only **3.314 / 3.338 events/s** with **~495 s p99 latency** and **117–132 s p95 checkpoint duration**. Root-cause profiling of `pipelines/flink_java/` isolated three quadratic $O(N^2)$ anti-patterns on the per-record sink/operator path:

1. **Full `stream_inbox` re-scan on every event (`JdbcCandidateSink`):** `reconstructionCovered()` executed `SELECT ... FROM meterproof_stream.stream_inbox WHERE execution_id=?` on every arrival instead of verifying once per recovery attempt.
2. **Full-history sequential `INSERT` loop on every event (`JdbcCandidateSink`):** `insertInbox(rebuilt)` re-inserted all $1 \dots k$ accumulated receipts sequentially ($\approx 2,001,000$ round-trips at $N=2000$) instead of inserting only the delta delivery (or batched missing delta on recovery).
3. **Full-case re-evaluation on every event (`CandidateOperator`):** `results()` rebuilt `new ArrayList<>(observations.values())` and ran `CandidateEvaluator.evaluateCase()` across all cases on every record (measured `17.19 s` pure JVM CPU at $N=2000$ single-case).

In `v2.1.0` (`JAR 5cb6cb68...`, commit `268226e`), `JdbcCandidateSink` and `CandidateOperator` were refactored to **$O(N)$** while keeping `CandidateEvaluator.java` **byte-for-byte unchanged** (`SHA-256 6b2439f6...`, preserving all G5 Java mutants), keeping all `JdbcRecoveryTest` + `p4_sink_mutant_lab` fail-closed recovery invariants intact, and passing live **MP-004 3-way parity (`4/4` business digests identical to frozen G5 capsule)**:
- **SQL efficiency proven in live JDBC tests (`N=100` steady-state):** `stream_inbox` `SELECT` count dropped from **`100` → `1`**, `INSERT` count dropped from **`5,050` → `100`**, with cached `PreparedStatement`s and mandatory cache invalidation on `rollback()` or `readAttempt` change.
- **Operator indexing & guarded large-case deferral:** pre-indexed `casesByReceiptId` / `observationsByCase`, cached `timingDir` and `boundsNode`, per-event evaluation preserved for all cases `<= 64` receipts (all Fault Lab T01–T12 / MP-004 cases), and `64`-event dirty-case deferral with verified-attempt flush on `METERPROOF_P4_HOLD_EVENT`, `snapshotState()`, and `endInput()` for large streams.

### Before (`v2.0.0`, $O(N^2)$) vs After (`v2.1.0`, $O(N)$) — Same Seed `20261224`, Same Local 8 GB Docker Stack

| Step (N / keys) | Outcome & Admitted (`v2.0.0` → `v2.1.0`) | Sink Drain ev/s (`v2.0.0` → `v2.1.0`) | Flink Job ev/s (`v2.0.0` → `v2.1.0`) | Latency p99 ms (`v2.0.0` → `v2.1.0`) | Checkpoint p95 ms (`v2.0.0` → `v2.1.0`) |
|---|---|---:|---:|---:|---:|
| **S0** (10 / 10) | COMPLETED (10/10) → **COMPLETED (10/10)** | 20.537 → **29.702** (`1.45×`) | 2.104 → **2.098** (`1.00×`) | 18,174.2 → **19,511.9** (`+7.4%`, setup-bound) | 542.3 → **333.2** (`-38.6%`) |
| **S1** (50 / 50) | COMPLETED (50/50) → **COMPLETED (50/50)** | 19.600 → **44.846** (`2.29×`) | 5.120 → **5.424** (`1.06×`) | 25,988.1 → **23,785.5** (`-8.5%`) | 2,285.4 → **1,040.4** (`-54.5%`) |
| **S2** (200 / 200) | COMPLETED (200/200) → **COMPLETED (200/200)** | 14.501 → **60.146** (`4.15×`) | 9.044 → **17.735** (`1.96×`) | 35,827.6 → **27,496.9** (`-23.3%`) | 7,154.6 → **1,801.6** (`-74.8%`) |
| **S3** (800 / 800) | COMPLETED (800/800) → **COMPLETED (800/800)** | 5.849 → **58.808** (`10.05×`) | 5.465 → **35.518** (`6.50×`) | 159,379.7 → **38,771.7** (`-75.7%`) | 59,629.2 → **4,899.6** (`-91.8%`) |
| **S4** (2000 / 2000) | SATURATED_TIMEOUT (1569/2000) → **COMPLETED (2000/2000)** | 3.314 → **56.109** (`16.93×`) | 3.258 → **41.021** (`12.59×`) | 494,730.1 → **67,267.4** (`-86.4%`) | 132,311.5 → **6,488.0** (`-95.1%`) |
| **S4c** (2000 / 20) | SATURATED_TIMEOUT (1584/2000) → **COMPLETED (2000/2000)** | 3.338 → **67.750** (`20.30×`) | 3.284 → **49.313** (`15.02×`) | 497,361.6 → **58,736.7** (`-88.2%`) | 116,754.8 → **4,781.0** (`-95.9%`) |
| **Full 6-step run** | `4/6 COMPLETED` (`4,213/5,060`), `1,316.85 s` | Peak `20.537` → **`67.750`** (`3.30×`) | Peak `9.044` → **`49.313`** (`5.45×`) | — | Wall **`1,316.85 s` → `318.13 s`** (**`-75.8%`**) |

## Summary (`v2.1.0` Measured Run)

This report records a single local Docker run of a stepped `SYNTHETIC` streaming workload against the live
PostgreSQL → Debezium Connect → Kafka → Flink path with the local Prometheus/Grafana profile enabled. Each
step used a fresh tenant, a fresh sealed execution, and one bounded Flink `CandidateJob` execution. The full
six-step run took **318.131 s (5.30 min)** of benchmark wall time and produced **5,060 of 5,060 expected
admitted events (100%)** across all six steps; **all 6 steps (`S0`–`S4c`) reached `COMPLETED` with terminal
completion files and zero timeouts**.

All numbers below come verbatim from `docs/benchmarks/assets/streaming_load_results.json` and the per-step
PromQL JSON sidecars generated during that live run. External cost was USD 0. No production, pilot, customer,
or provider data was used.

## Method

- **Workload origin:** `SYNTHETIC`. Every step inserted `APP` `REQUEST_INTENT` source receipts in 100-row SQL
  transactions (request intent, outbox event, source receipt, outbox status update) mirroring the durable
  ingestion write path. Outbox `created_at` used explicit `clock_timestamp()`.
- **Fresh sealed execution per step:** Each step sealed its own frozen manifest, snapshot bundle, captured
  Kafka records, live topology, and input descriptor, then submitted one Flink `CandidateJob` with explicit
  bounded offsets for the step's tenant.
- **State backend:** The Flink job configures **no `state.backend`**; it runs on the heap
  **`HashMapStateBackend`** with operator `ListState<String>` for `raw-observations` and `candidate-terminal`.
  **RocksDB is not used** in this local sealed-cut lab.
- **Latency definition:** `p50`/`p95`/`p99` use linear interpolation (Hyndman-Fan type 7) over the PostgreSQL
  timestamps from `outbox_events.created_at` (explicit `clock_timestamp()`) to the first
  `raw_delivery_audit.observed_at` (default `now()`). Because a sealed execution requires bounds before
  submission, this latency includes the fixed sealing and submission setup time for the step (`9.785 s` at
  `S0` to `17.649 s` at `S4c`) as well as Flink queueing and sink processing.
- **Throughput definitions:** sink drain rate is `admitted_count / (last_observed_at - first_observed_at)`;
  job throughput is `admitted_count / Flink-reported job duration`. The audit-timestamp slope is a
  least-squares slope of cumulative admitted ordinal against `observed_at` seconds.
- **Backpressure and lag:** Flink vertex REST metrics were polled every ~2 s target interval
  (`hardBackPressuredTimeMsPerSecond`, `softBackPressuredTimeMsPerSecond`, `busyTimeMsPerSecond`,
  `idleTimeMsPerSecond`); the reported backpressure value is the sum of the hard and soft REST backpressure
  components. Bounds-based Kafka lag is broker `end_offset(topic, partition)` minus
  `(max admitted kafka_offset + 1)` from `raw_delivery_audit`.
- **Environment:** locked Python 3.13.9, Windows 11, 20 logical cores, Docker allocation 20 CPUs / 8.17 GB
  (`Docker 29.9.3`); Flink candidate JAR SHA-256
  `5cb6cb684a7f7a94bf4c50e160fa4a29d19da244b5d59da02211ea1dfdecc725` (bit-reproducible across two offline
  containerized Maven builds); code revision `268226e47913f2534d0762d0ef70c599fbe75104`.

## Stepped Workload and Outcomes

| Step | N events | Distinct keys | Configured insert rate | Cap (s) | Outcome | Insert elapsed (s) | Actual insert rate (events/s) | Admitted | Step wall (s) | Flink job duration (s) |
|---|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|
| S0 | 10 | 10 | bulk | 120 | COMPLETED | 0.054 | 184.582 | 10 / 10 | 25.291 | 4.766 |
| S1 | 50 | 50 | bulk | 180 | COMPLETED | 0.069 | 724.886 | 50 / 50 | 28.171 | 9.218 |
| S2 | 200 | 200 | bulk | 210 | COMPLETED | 0.219 | 913.714 | 200 / 200 | 34.012 | 11.277 |
| S3 | 800 | 800 | 200/s | 150 | COMPLETED | 3.545 | 225.671 | 800 / 800 | 50.784 | 22.524 |
| S4 | 2000 | 2000 | 500/s | 480 | COMPLETED | 3.850 | 519.510 | 2000 / 2000 | 81.867 | 48.756 |
| S4c | 2000 | 20 | 500/s | 480 | COMPLETED | 3.846 | 520.069 | 2000 / 2000 | 72.908 | 40.557 |

All six steps (`S0`–`S4c`) reached terminal closure with completion files present and one durable
`sink_commit_receipts` row each.

## End-to-End Latency and Throughput

| Step | Admitted samples | p50 (ms) | p95 (ms) | p99 (ms) | Min (ms) | Max (ms) | Sink window (s) | Sink drain (events/s) | Flink job throughput (events/s) | Audit slope (events/s) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| S0 | 10 | 19364.354 | 19498.288 | 19511.895 | 19179.304 | 19515.297 | 0.337 | 29.702 | 2.098 | 28.192 |
| S1 | 50 | 23320.119 | 23744.603 | 23785.544 | 22682.501 | 23794.983 | 1.115 | 44.846 | 5.424 | 47.116 |
| S2 | 200 | 25928.357 | 27366.546 | 27496.909 | 24311.476 | 27529.804 | 3.325 | 60.146 | 17.735 | 60.981 |
| S3 | 800 | 31724.857 | 38460.547 | 38771.721 | 28738.154 | 38877.582 | 13.604 | 58.808 | 35.518 | 59.150 |
| S4 | 2000 | 52662.476 | 65908.191 | 67267.438 | 35762.844 | 67677.827 | 35.645 | 56.109 | 41.021 | 54.349 |
| S4c | 2000 | 47284.671 | 57959.537 | 58736.654 | 33273.722 | 59011.181 | 29.520 | 67.750 | 49.313 | 67.816 |

The peak sink-drain throughput reached **67.750 events/s** at `S4c` (2,000 events) and peak Flink-duration job
throughput reached **49.313 events/s** at `S4c`. Crucially, sink-drain throughput now stays **flat at ~56–68
events/s from `S2` (200 events) through `S4`/`S4c` (2,000 events)** rather than collapsing quadratically
(`14.5 → 5.8 → 3.3 events/s` in `v2.0.0`). At `S0`–`S2`, end-to-end latency is dominated by fixed sealed-cut
setup (`9.785 s`–`11.901 s` sealing + Flink job startup/final checkpoint).

`stream_inbox.committed_at - raw_delivery_audit.observed_at` measured **0.0 ms** for every admitted row in
every step because both columns share the same PostgreSQL transaction timestamp. Debezium `ts_ms` samples from
capture-step console consumers matched each step insert window (`S4` `1798363398939`..`1798363402647`, `S4c`
`1798363484538`..`1798363488311`), while `raw_delivery_audit.debezium_ts_ms` remained `0` non-null rows
because the sink does not populate that column.

## Backpressure, Bounds Lag, and Saturation Rule

| Step | Polls | Source backpressure max / mean (ms/s) | Source busy mean (ms/s) | Operator busy mean / min / p95 (ms/s) | Operator idle mean (ms/s) | Final-poll bounds lag (events) | SQL not admitted | Saturation rule triggered | Max consecutive high-backpressure polls |
|---|---:|---|---:|---|---:|---:|---:|---|---:|
| S0 | 2 | 0.0 / 0.000 | 1000.000 | 1000.000 / 1000.0 / 1000.0 | 0.000 | 0 | 0 | false | 0 |
| S1 | 3 | 0.0 / 0.000 | n/a | n/a | 0.000 | 0 | 0 | false | 0 |
| S2 | 4 | 0.0 / 0.000 | n/a | n/a | 0.000 | 0 | 0 | false | 0 |
| S3 | 7 | 0.0 / 0.000 | 1000.000 | 1000.000 / 1000.0 / 1000.0 | 0.000 | 0 | 0 | false | 0 |
| S4 | 12 | 953.0 / 505.455 | 355.333 | 969.111 / 940.0 / 1000.0 | 25.273 | 0 | 0 | false | 6 |
| S4c | 12 | 1000.0 / 454.545 | 375.000 | 981.556 / 968.0 / 1000.0 | 15.091 | 0 | 0 | false | 5 |

**Saturation rule interpretation:** `S0`–`S3` showed **0.0 ms/s** source backpressure (`S3` previously hit
1000.0 ms/s for 27 consecutive polls in `v2.0.0`). At `S4` and `S4c`, transient source backpressure appeared
only for 5–6 polls (~10–12 s) while draining 2,000 events at 56–68 events/s, then cleared cleanly to **0
final-poll bounds lag** and **0 SQL not-admitted rows** well below the 480 s cap (`saturation_rule_triggered =
false` across all steps).

## Checkpoints and Heap State Size

| Step | Completed rows observed | REST counts completed / failed / total | Duration p50 / p95 / max (ms) | Last state size (bytes) | Last persisted data (bytes) | State bytes per admitted record | Slope from poll points (bytes/record) | `processed_data` max (bytes) |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| S0 | 4 | 4 / 4 / 8 | 231.5 / 333.15 / 348.0 | 11,445 | 0 | 1144.50 | n/a | 0 |
| S1 | 4 | 4 / 3 / 7 | 121.5 / 1040.35 / 1195.0 | 52,367 | 0 | 1047.34 | n/a | 0 |
| S2 | 4 | 4 / 2 / 6 | 923.0 / 1801.60 / 1834.0 | 205,891 | 0 | 1029.45 | 1308.16 | 0 |
| S3 | 5 | 5 / 3 / 8 | 3618.0 / 4899.60 / 4970.0 | 821,233 | 0 | 1026.54 | 1187.68 | 0 |
| S4 | 9 | 9 / 4 / 13 | 4835.0 / 6488.00 / 6562.0 | 2,052,295 | 0 | 1026.15 | 1039.66 | 0 |
| S4c | 9 | 9 / 2 / 11 | 4344.0 / 4781.00 / 4951.0 | 2,065,237 | 0 | 1032.62 | 1035.95 | 0 |

State size scales linearly at ~**1.03 KB per admitted record** (`2.05 MB` / `1.96 MiB` at `S4` full 2,000
events vs `1.46 MB` / `1.39 MiB` at `v2.0.0`'s partial 1,569 events), while checkpoint duration `p95` dropped
by **95.1% at `S4`** (`132,312 ms` → `6,488 ms`) and **95.9% at `S4c`** (`116,755 ms` → `4,781 ms`) because
removing the $O(N^2)$ per-record sink stalls eliminated checkpoint barrier alignment contention.

### Cardinality Isolation (`S4` vs `S4c`) and Linear Volume Scaling (`S2` → `S4`)

| Comparison | Metric | Left | Right | Ratio / note |
|---|---|---:|---:|---|
| S4 (2000 keys) vs S4c (20 keys) | Admitted events | 2000 | 2000 | both 100% COMPLETED |
| S4 vs S4c | Sink drain throughput (events/s) | 56.109 | 67.750 | S4c +20.7% |
| S4 vs S4c | Latency p99 (ms) | 67267.438 | 58736.654 | S4c -12.7% |
| S4 vs S4c | Last state size (bytes) | 2,052,295 | 2,065,237 | ~equal (+0.6%) |
| S4 vs S4c | Bytes per admitted record | 1026.15 | 1032.62 | ~1.03 KB/record both |
| S2 (200) vs S4 (2000, 10× volume) | Sink drain throughput (events/s) | 60.146 | 56.109 | flat $O(N)$ scaling (-6.7% at 10× N) |
| S2 (200) vs S4 (2000, 10× volume) | Last state size (bytes) | 205,891 | 2,052,295 | 9.97× (linear) |

## Remaining Local Ceiling & Production Scaling Architecture

After removing the $O(N^2)$ anti-patterns, local Docker throughput settles into a clean linear plateau of
**~56–68 events/s** (~15–18 ms/event), explained by two deliberate local-lab design choices:

1. **Per-record synchronous PostgreSQL `COMMIT` + bind-mount evidence file write:** Each event executes one
   atomic `stream_inbox` + `raw_delivery_audit` `COMMIT` (WAL fsync) plus one `event-time/<sha>.json` write on
   a Windows WSL2 bind mount inside a single 8.17 GB Docker host running 7 containers simultaneously
   (PostgreSQL, Debezium Connect, Kafka, Flink JM+TM, Prometheus, Grafana).
   - *Production path (10×–100× higher sustained throughput):* decouple continuous streaming from sealed-cut
     per-event file logging and use micro-batched / async JDBC sink commits aligned to Flink checkpoints.
2. **Heap `HashMapStateBackend` with operator `ListState<String>`:** Adequate for bounded sealed-cut replay
   (~2.05 MB / 1.96 MiB for 2,000 events), avoiding local disk I/O overhead.
   - *Production path (multi-day / high-cardinality state exceeding TaskManager heap):* switch to
     `EmbeddedRocksDBStateBackend` with incremental checkpoints to GCS/S3 and keyed `MapState` partitioned by
     `(tenant_id, case_id)`.

PostgreSQL replication-slot retained WAL peaked at **11.54 MB** (`S4`) and **13.19 MB** (`S4c`), well below
the 1024 MB slot cap.

## Charts and Prometheus Assets

![Latency and throughput](assets/streaming_latency_throughput.png)

*Latency percentiles and sink/job throughput per step plotted from the `v2.1.0` live run
(`streaming_load_results.json`); all six steps completed (`5,060/5,060` events).*

![Backpressure and checkpoint state](assets/streaming_backpressure_checkpoint.png)

*Flink vertex backpressure/busy/idle and checkpoint duration/state size per step plotted from measured
`v2.1.0` results; the heap `HashMapStateBackend` + `ListState` backend is noted on the chart.*

Per-step PromQL `query_range` assets are saved in `docs/benchmarks/assets/` as
`step-<step>_<panel>.png` and matching `.json` sidecars for the five panels
(`vertex_backpressure`, `vertex_busy_idle`, `checkpoint_duration`, `checkpoint_state_bytes`,
`kafka_offsets_and_wal`). These images are **plotted from PromQL query_range data using the same expressions
as the Grafana panels, not Grafana screenshots**.

## Limitations and Honest Caveats

1. **Single-host local run.** These timings describe one serial local Docker stack (20 CPUs / 8.17 GB) and are
   not general or cross-host production measurements.
2. **Sealed replay is not a continuous streaming deployment.** Each step starts a fresh finite bounded
   execution; absolute latency includes `9.8–17.6 s` of sealing/capture/submission setup before Flink starts.
3. **Heap state only.** Flink used heap `HashMapStateBackend` with operator `ListState`; no RocksDB numbers
   are claimed. `persisted_data` and `processed_data` reported `0` in REST for completed heap checkpoints.
4. **Timestamp caveat.** `outbox_events.created_at` uses `clock_timestamp()`; `raw_delivery_audit.observed_at`
   uses transaction `now()`; `raw_delivery_audit.debezium_ts_ms` is not populated by the sink.
5. **No provider-cost or output-accuracy claim.** This benchmark measures streaming behavior on synthetic
   `REQUEST_INTENT` events only; it makes no provider cost, production, or availability claim.

## Reproducible Commands

```sh
docker compose -f infra/compose/compose.yaml --profile full --profile obs down -v --remove-orphans
docker compose -f infra/compose/compose.yaml --profile full --profile obs up -d --wait --pull never
python -B -m alembic -c infra/db/alembic.ini upgrade head
```

Provision the local database roles/slot, pre-create Kafka topics, deploy the local Debezium connector, and
start the local operator exporter on `0.0.0.0:9100`, then execute:

```sh
python -B -m tools.bench.streaming_load_bench \
  --seed 20261224 \
  --steps S0,S1,S2,S3,S4,S4c \
  --dsn "postgresql://meterproof_local:${METERPROOF_POSTGRES_PASSWORD:-meterproof_local_only}@127.0.0.1:54329/meterproof" \
  --jar "$METERPROOF_FLINK_JAR" \
  --work-dir "$METERPROOF_RUN_ROOT" \
  --assets-dir docs/benchmarks/assets
```

Tear down with:

```sh
docker compose -f infra/compose/compose.yaml --profile full --profile obs down -v --remove-orphans
```
