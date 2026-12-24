# Streaming Load, Backpressure, and Latency Benchmark

## Summary

This report records a single local Docker run of a stepped `SYNTHETIC` streaming workload against the live
PostgreSQL → Debezium Connect → Kafka → Flink path with the local Prometheus/Grafana profile enabled. Each
step used a fresh tenant, a fresh sealed execution, and one bounded Flink `CandidateJob` execution. The full
six-step run took **1316.85 s (21.95 min)** of benchmark wall time and produced **4,213 of 5,060 expected
admitted events** across all steps; `S4` and `S4c` reached their 8-minute caps and were cancelled cleanly with
partial admitted populations.

All numbers below come from `docs/benchmarks/assets/streaming_load_results.json` and the per-step PromQL
JSON sidecars generated during that live run. External cost was USD 0. No production, pilot, customer, or
provider data was used.

## Method

- **Workload origin:** `SYNTHETIC`. Every step inserted `APP` `REQUEST_INTENT` source receipts in 100-row SQL
  transactions (request intent, outbox event, source receipt, outbox status update) mirroring the durable
  ingestion write path. Outbox `created_at` used explicit `clock_timestamp()`.
- **Fresh sealed execution per step:** Each step sealed its own frozen manifest, snapshot bundle, captured
  Kafka records, live topology, and input descriptor, then submitted one Flink `CandidateJob` with explicit
  bounded offsets for the step's tenant.
- **State backend:** The Flink job configures **no `state.backend`**; it runs on the heap
  **`HashMapStateBackend`** with operator `ListState<String>` for `raw-observations` and `candidate-terminal`.
  **RocksDB is not used.**
- **Latency definition:** `p50`/`p95`/`p99` use linear interpolation (Hyndman-Fan type 7) over the PostgreSQL
  timestamps from `outbox_events.created_at` (explicit `clock_timestamp()`) to the first
  `raw_delivery_audit.observed_at` (default `now()`). Because a sealed execution requires bounds before
  submission, this latency includes the fixed sealing and submission setup time for the step as well as
  Flink queueing and sink processing.
- **Throughput definitions:** sink drain rate is `admitted_count / (last_observed_at - first_observed_at)`;
  job throughput is `admitted_count / Flink-reported job duration`. The audit-timestamp slope is a
  least-squares slope of cumulative admitted ordinal against `observed_at` seconds.
- **Backpressure and lag:** Flink vertex REST metrics were polled every ~2 s target interval
  (`hardBackPressuredTimeMsPerSecond`, `softBackPressuredTimeMsPerSecond`, `busyTimeMsPerSecond`,
  `idleTimeMsPerSecond`); the reported backpressure value is the sum of the hard and soft REST backpressure
  components. Bounds-based Kafka lag is broker `end_offset(topic, partition)` minus
  `(max admitted kafka_offset + 1)` from `raw_delivery_audit`.
- **Environment:** locked Python 3.13.9, Windows 11, 20 logical cores, Docker allocation 20 CPUs / 8.17 GB;
  Flink candidate JAR SHA-256 `cbafb8fa4723f9428c4ed9ef33efd43cce549f7d196295c7e35c22f048e3220f`; code
  revision `b95cb76dbdb542bebb2d1d637e6b8d9303fd873e`.

## Stepped Workload and Outcomes

| Step | N events | Distinct keys | Configured insert rate | Cap (s) | Outcome | Insert elapsed (s) | Actual insert rate (events/s) | Admitted | Step wall (s) | Flink job duration (s) |
|---|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|
| S0 | 10 | 10 | bulk | 120 | COMPLETED | 0.055 | 180.847 | 10 / 10 | 23.353 | 4.752 |
| S1 | 50 | 50 | bulk | 180 | COMPLETED | 0.086 | 580.345 | 50 / 50 | 31.130 | 9.766 |
| S2 | 200 | 200 | bulk | 210 | COMPLETED | 0.144 | 1387.042 | 200 / 200 | 42.252 | 22.113 |
| S3 | 800 | 800 | 200/s | 150 | COMPLETED | 3.546 | 225.611 | 800 / 800 | 171.498 | 146.376 |
| S4 | 2000 | 2000 | 500/s | 480 | SATURATED_TIMEOUT | 3.841 | 520.711 | 1569 / 2000 | 510.958 | 481.551 |
| S4c | 2000 | 20 | 500/s | 480 | SATURATED_TIMEOUT | 3.874 | 516.243 | 1584 / 2000 | 512.348 | 482.271 |

`S4` and `S4c` were cancelled through the Flink REST cancel endpoint after their caps; partial admitted
results were retained. `S4`/`S4c` have no completion file because the sealed job did not reach terminal
closure before cancellation. `S0`–`S3` completed with completion files present.

## End-to-End Latency and Throughput

| Step | Admitted samples | p50 (ms) | p95 (ms) | p99 (ms) | Min (ms) | Max (ms) | Sink window (s) | Sink drain (events/s) | Flink job throughput (events/s) | Audit slope (events/s) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| S0 | 10 | 17946.798 | 18156.618 | 18174.229 | 17692.412 | 18178.632 | 0.487 | 20.537 | 2.104 | 19.158 |
| S1 | 50 | 24617.545 | 25871.723 | 25988.144 | 23470.524 | 26018.754 | 2.551 | 19.600 | 5.120 | 19.153 |
| S2 | 200 | 27803.507 | 34964.047 | 35827.646 | 22325.810 | 36053.275 | 13.792 | 14.501 | 9.044 | 14.292 |
| S3 | 800 | 65077.406 | 149955.939 | 159379.692 | 27985.385 | 161299.421 | 136.786 | 5.849 | 5.465 | 5.575 |
| S4 | 1569 | 157128.376 | 460205.429 | 494730.082 | 33921.022 | 504037.619 | 473.489 | 3.314 | 3.258 | 3.143 |
| S4c | 1584 | 172979.093 | 459152.989 | 497361.602 | 34565.873 | 506766.419 | 474.563 | 3.338 | 3.284 | 3.149 |

The peak sink-drain throughput was **20.537 events/s** at `S0` (small sample; 10 events) and the peak
Flink-duration job throughput was **9.044 events/s** at `S2`. `S4` and `S4c` drained at ~3.3 events/s while
capped. The `S0`/`S1` percentiles carry a fixed sealed-execution setup cost (seal 8.842 s and 12.040 s,
respectively); this is why absolute latency at small N is dominated by setup rather than per-event sink work.

`stream_inbox.committed_at - raw_delivery_audit.observed_at` measured **0.0 ms** for every admitted row in
every step; both columns use the same transaction timestamp, which is why this cross-check is zero rather
than an independent timing signal. The Debezium `ts_ms` samples from the capture-step console consumers
matched the step insert window (for example, `S4` sample `1798120043001`, `S4c` sample `1798120558127`),
while `raw_delivery_audit.debezium_ts_ms` had **0 non-null rows** in every step because the sink does not
populate that column.

## Backpressure, Bounds Lag, and Saturation Rule

| Step | Polls | Source backpressure max / mean (ms/s) | Source busy mean (ms/s) | Operator busy mean / min / p95 (ms/s) | Operator idle mean (ms/s) | Final-poll bounds lag (events) | SQL not admitted | Saturation rule triggered | Max consecutive high-backpressure polls |
|---|---:|---|---:|---|---:|---:|---:|---|---:|
| S0 | 2 | n/a (no metric sample) | n/a | n/a | n/a | 0 | 0 | false | 0 |
| S1 | 4 | 0.0 / 0.0 | 1000.0 | 1000.0 / 1000.0 / 1000.0 | 0.0 | 0 | 0 | false | 0 |
| S2 | 7 | 0.0 / 0.0 | 1000.0 | 1000.0 / 1000.0 / 1000.0 | 0.0 | 0 | 0 | false | 0 |
| S3 | 42 | 1000.0 / 692.575 | 270.974 | 983.342 / 913.0 / 1000.0 | 15.825 | 0 | 0 | false | 27 |
| S4 | 139 | 1000.0 / 955.674 | 30.272 | 996.985 / 941.0 / 1000.0 | 2.950 | 438 | 431 | false | 132 |
| S4c | 143 | 1000.0 / 977.700 | 22.300 | 998.393 / 966.0 / 1000.0 | 1.607 | 423 | 416 | false | 137 |

**Saturation rule interpretation:** the pre-declared rule required source backpressure `> 500 ms/s` for three
consecutive polls **and** bounds-based Kafka lag non-decreasing over 30 s. The backpressure condition held
for long streaks (`S4`: 132 consecutive high polls; `S4c`: 137; `S3`: 27), but the strict lag clause did not
fire because Kafka lag continued to drain slowly: during the last 30 s before cancellation, `S4` lag fell
from 487 to 438 events and `S4c` lag fell from 471 to 423 events. The detector therefore reports
`saturation_rule_triggered = false` even though both steps hit the execution cap with the operator vertex
near full busy time and source backpressure at 1000 ms/s. The final-poll bounds lag is 438 (`S4`) and 423
(`S4c`); final SQL admitted counts were 1569 and 1584 (a few additional in-flight commits completed between
the last poll and cancellation). These values are reported as measured rather than forced into a binary
saturation label.

`S0` completed before a vertex metric sample was available (the next poll saw `FINISHED`), so its
backpressure fields are omitted rather than filled with zeros. `S1`/`S2` had no source backpressure and
operator busy at 1000 ms/s per observed sample; `S3` showed the transition where source backpressure reached
1000 ms/s while the operator remained busy.

## Checkpoints and Heap State Size

Checkpoint history was unioned across ~2 s REST polls because Flink keeps a bounded history window.
Duration and state statistics below use completed checkpoint rows only; the REST `failed` counter is shown
separately and was not counted as completed evidence.

| Step | Completed rows observed | REST counts completed / failed / total | Duration p50 / p95 / max (ms) | Last state size (bytes) | Last persisted data (bytes) | State bytes per admitted record | Slope from poll points (bytes/record) | `processed_data` max (bytes) |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| S0 | 4 | 4 / 4 / 8 | 271.5 / 542.3 / 572.0 | 11,445 | 0 | 1144.50 | n/a (1 sample) | 0 |
| S1 | 3 | 3 / 3 / 6 | 192.0 / 2285.4 / 2518.0 | 52,367 | 0 | 1047.34 | 1053.19 | 0 |
| S2 | 4 | 4 / 3 / 7 | 3621.5 / 7154.55 / 7194.0 | 205,891 | 0 | 1029.46 | 1114.14 | 0 |
| S3 | 6 | 6 / 3 / 9 | 12058.0 / 59629.25 / 62418.0 | 821,233 | 0 | 1026.54 | 1054.69 | 0 |
| S4 | 6 | 6 / 4 / 10 | 59804.5 / 132311.5 / 139309.0 | 1,460,405 | 0 | 930.79 | 1025.90 | 0 |
| S4c | 6 | 6 / 4 / 10 | 66707.5 / 116754.75 / 119854.0 | 1,461,629 | 0 | 922.75 | 1047.43 | 0 |

Flink REST reported `persisted_data = 0` and `processed_data = 0` for all completed rows in this heap state
mode. `state_size` grew from 11,445 bytes at `S0` to 1,460,405 bytes at `S4` and 1,461,629 bytes at `S4c`;
the fitted slopes are ~1.0–1.1 KB per admitted record, consistent with storing raw delivery strings in the
heap operator `ListState`. Checkpoint duration rose from a 542 ms p95 at `S0` to 132,312 ms p95 at `S4` and
116,755 ms p95 at `S4c` as the heap state grew and the operator contended with the per-record sink loop.
Some REST counts include failed checkpoints that were declined during task startup/closure; the completed
rows above are the rows with `status = COMPLETED`.

### Cardinality isolation (`S4` vs `S4c`) and volume growth (`S2` → `S4`)

| Comparison | Metric | Left | Right | Ratio / note |
|---|---|---:|---:|---|
| S4 (2000 keys) vs S4c (20 keys) | Admitted events in 480 s cap | 1569 | 1584 | S4c admitted 15 more |
| S4 vs S4c | Latency p50 (ms) | 157128.376 | 172979.093 | S4c higher by 10.1% |
| S4 vs S4c | Latency p95 (ms) | 460205.429 | 459152.989 | ~equal (-0.2%) |
| S4 vs S4c | Sink drain throughput (events/s) | 3.314 | 3.338 | ~equal |
| S4 vs S4c | Operator busy mean (ms/s) | 996.985 | 998.393 | both near 1000 |
| S4 vs S4c | Source backpressure max (ms/s) | 1000.0 | 1000.0 | both at maximum |
| S4 vs S4c | Last state size (bytes) | 1,460,405 | 1,461,629 | ~equal |
| S4 vs S4c | Bytes per admitted record | 930.79 | 922.75 | ratio 1.0087 |
| S4 vs S4c | Poll slope (bytes/record) | 1025.90 | 1047.43 | ~1 KB/record both |
| S4 vs S4c | Checkpoint duration p95 (ms) | 132311.5 | 116754.75 | S4c lower p95 |
| S2 (200 keys) vs S4 (2000 keys) | Admitted events | 200 | 1569 | S4 partial due cap |
| S2 vs S4 | Latency p95 (ms) | 34964.047 | 460205.429 | 13.16× |
| S2 vs S4 | Last state size (bytes) | 205,891 | 1,460,405 | 7.09× |
| S2 vs S4 | Bytes per admitted record | 1029.46 | 930.79 | ~same order |
| S2 vs S4 | Operator busy mean (ms/s) | 1000.0 | 996.985 | saturated both |
| S2 vs S4 | Source backpressure max (ms/s) | 0.0 | 1000.0 | onset at higher N |

Reducing logical key cardinality 100× at the same event count (`S4c`) did not reduce operator busy time,
source backpressure, latency, or state bytes per admitted record relative to `S4`. The bottleneck tracks
record volume and the per-record operator/sink path more than Kafka key cardinality.

## Bottleneck Analysis

- **Per-record JDBC sink and operator work (observed dominant bottleneck):** `S3`, `S4`, and `S4c` showed the
  operator vertex busy at 983.3, 997.0, and 998.4 ms/s mean (p95 1000 ms/s) while the app source vertex was
  backpressured at 1000 ms/s max and its own busy time was low (271.0 ms/s at `S3`, 30.3 at `S4`, 22.3 at
  `S4c`). The source is therefore backpressured by downstream work rather than Kafka delivery. The sink
  commits per record and the operator re-scans/re-inserts inbox and candidate state per record; this matches
  the rising latency and timeout behavior as N increases.
- **Kafka delivery is not the bottleneck:** broker end offsets stayed within the declared bounds and
  bounds-based lag drained continuously while source busy time was low; `S2` delivered 200 events with zero
  source backpressure and 1000 ms/s operator busy time. In `S4`/`S4c`, lag remained high only because the
  downstream sink drained at ~3.3 events/s rather than broker delivery being stalled.
- **PostgreSQL WAL / sink commit pressure is secondary but visible:** the per-step PromQL sidecars recorded
  maximum replication-slot retained WAL rising from 389,856 bytes (`S0`) to 13,720,440 bytes (`S4`) and
  18,938,848 bytes (`S4c`, about 18.06 MiB), consistent with cumulative outbox/sink work during the run and
  far below the 1024 MB slot cap. The completed steps had one terminal sink commit receipt each; the
  cancelled `S4`/`S4c` jobs had none because terminal closure was not reached.
- **Checkpoint behavior:** checkpoint duration grew with heap state size (p95 132.3 s at `S4`, 116.8 s at
  `S4c`), but the operator remained busy at near 1000 ms/s between checkpoints and the sink loop continued to
  limit draining, so checkpoint work is not the sole limiter.

## Charts and Prometheus Assets

![Latency and throughput](assets/streaming_latency_throughput.png)

*Latency percentiles and sink/job throughput per step plotted from the measured run results
(`streaming_load_results.json`); `*` marks cap-timed-out partial populations.*

![Backpressure and checkpoint state](assets/streaming_backpressure_checkpoint.png)

*Flink vertex backpressure/busy/idle and checkpoint duration/state size per step plotted from measured
results; the heap `HashMapStateBackend` + `ListState` backend is noted on the chart.*

Per-step PromQL `query_range` assets are saved in `docs/benchmarks/assets/` as
`step-<step>_<panel>.png` and matching `.json` sidecars for the five panels
(`vertex_backpressure`, `vertex_busy_idle`, `checkpoint_duration`, `checkpoint_state_bytes`,
`kafka_offsets_and_wal`). Each sidecar records the exact expression, query window, step, and raw Prometheus
response. These images are **plotted from PromQL query_range data using the same expressions as the Grafana
panels, not Grafana screenshots**. Short `S0`/`S1` executions produced no Prometheus vertex scrape points
before the job left the running state; those sidecars contain empty result matrices rather than fabricated
values.

The live run verified Prometheus scraped the local exporter (`up{job="meterproof-operator-exporter"} == 1`),
Grafana provisioned the dashboard `meterproof-streaming-bench`, all six step-boundary annotations posted
successfully to Grafana, and the preflight confirmed a healthy TaskManager, connector, Kafka offsets, and
fresh tenants.

## Limitations and Honest Caveats

1. **Single-host local run.** These timings describe one serial local Docker stack and are not general or
   cross-host performance measurements.
2. **Sealed replay is not a continuous streaming deployment.** Each step starts a fresh finite bounded
   execution. Latency includes the fixed sealing/capture/submission setup required before a sealed job can
   start, which is material at small N.
3. **Timeout caps are part of the measurement.** `S4` and `S4c` reached their 480 s caps with partial
   admitted populations; their percentiles, state sizes, and throughputs describe the partial populations
   explicitly marked in the tables. They are not extrapolated to full 2000-event completion.
4. **Saturation detector stricter clause not met.** Source backpressure remained above 500 ms/s for long
   streaks, but Kafka lag kept decreasing over the 30 s window, so the strict non-decreasing lag clause did
   not fire. The timeout outcome and the direct backpressure/busy metrics are reported separately.
5. **Heap state only.** Flink used heap `HashMapStateBackend` with operator `ListState`; no RocksDB state
   numbers are claimed. `persisted_data` and `processed_data` were 0 in the REST response for completed
   checkpoints.
6. **Small populations and setup-dominated short steps.** `S0` (n=10) and `S1` (n=50) have small latency
   populations, and `S0` completed before the first vertex metric sample was available; no zeros were
   invented for missing values.
7. **Timestamp caveat.** `outbox_events.created_at` uses explicit `clock_timestamp()`; `raw_delivery_audit.observed_at`
   uses the default `now()` transaction timestamp, so clock skew is bounded by the per-record sink
   transaction. Debezium `ts_ms` was sampled once per step from capture records; the sink does not populate
   `raw_delivery_audit.debezium_ts_ms`.
8. **No provider-cost or output-accuracy claim.** This benchmark measures streaming behavior on synthetic
   `REQUEST_INTENT` events only; it makes no provider cost, production, or availability claim.

## Reproducible Commands

Run from the repository root with the locked Python environment and a host directory outside the repository
for `METERPROOF_RUN_ROOT` (and a prebuilt candidate JAR in `METERPROOF_FLINK_JAR`). Set local ephemeral
passwords for `METERPROOF_CDC_PG_PASSWORD` and `METERPROOF_SINK_PG_PASSWORD`, and point
`METERPROOF_CONNECT_PLUGINS_DIR` at the local compiled outbox SMT plugin directory.

```sh
docker compose -f infra/compose/compose.yaml --profile full --profile obs down -v --remove-orphans
docker compose -f infra/compose/compose.yaml --profile full --profile obs up -d --wait --pull never
python -B -m alembic -c infra/db/alembic.ini upgrade head
```

Provision the local database roles/slot, pre-create Kafka topics, deploy the local Debezium connector, and
start the local operator exporter on port 9100 using the existing helper modules under `tools/meterproof/`
for database setup, connector deployment, and operator metric export (the exporter must be reachable from
Prometheus at `host.docker.internal:9100`). Then execute the benchmark:

```sh
python -B -m tools.bench.streaming_load_bench \
  --seed 20261224 \
  --steps S0,S1,S2,S3,S4,S4c \
  --dsn "postgresql://meterproof_local:${METERPROOF_POSTGRES_PASSWORD:-meterproof_local_only}@127.0.0.1:54329/meterproof" \
  --jar "$METERPROOF_FLINK_JAR" \
  --work-dir "$METERPROOF_RUN_ROOT" \
  --assets-dir docs/benchmarks/assets
```

The benchmark writes `docs/benchmarks/assets/streaming_load_results.json`, the two consolidated charts, and
the per-step PromQL sidecars. Tear down with:

```sh
docker compose -f infra/compose/compose.yaml --profile full --profile obs down -v --remove-orphans
```

Offline checks used for this change:

```sh
python -B -m pytest tests/contracts tests/unit -q
ruff check infra core services tools tests independent_oracle pipelines
ruff format --check infra core services tools tests independent_oracle pipelines
mypy infra core services tools tests
python -B tools/meterproof/claims_audit.py --root .
git diff --check
```
