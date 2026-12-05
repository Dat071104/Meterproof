# T04 Evidence Receipt — Both Real Event Orders with Bounded 5s Watermark Frontiers

Status: IN_PROGRESS - evidence complete; advisor review pending

| Field | Observed value |
|---|---|
| Row / Gate / Tier | `T04` / `G5 / P5.3` / `CDC+Flink+Watermark` |
| Fresh or reused | reused from Freeze v3 `2a4a2c70586eb9c881dfd978f98e2f1d527647e3`, R6 proof at Freeze v5 `64e9cdd1b2b4af7d7bbbb3a931f39660fd9a8311` in `wave07b/r6-reuse-proof.json` |
| Origin | `SYNTHETIC` |
| Freeze SHA & artifact hashes | `2a4a2c70586eb9c881dfd978f98e2f1d527647e3` ; Healthy JAR `cbafb8fa4723f9428c4ed9ef33efd43cce549f7d196295c7e35c22f048e3220f`; prior JAR `aec260b5...` superseded after `F-07B-1`; `finalize_p5_execution` AST-identical at `64e9cdd1b2b4af7d7bbbb3a931f39660fd9a8311` |
| Command & exit code | `uv run --locked python -m tools.meterproof.p5_tmatrix --row T04 --output-dir .../tmatrix-final --wave-root .../wave07b --jar .../java-postcut-after/meterproof-flink-candidate-0.1.0.jar --scope-dir .../p44-7626336d32` -> exit `0` (`310.124s`, 2 item(s), skips: `0`) |
| Seed / input | Sealed temporal scope `p44-7626336d32` under `app-first` (`p44-run-0d343bf97316`) and `provider-first` (`p44-run-8d5f8c6066fd`) |
| Manifest / Bundle / Descriptor hashes | manifest `55d2121dfbfec57a6dfcc61135e9d18c5e4e537c839a3648d736cde076def45b`, bundle `9affcae04b4c77cf378852a6ad63f2090d2a1f2a2c92446265778024fac299d1`, descriptor `a530ebfc1caf66f6b4b56e665552d4cf094abb985dd5218ea1bb08a136256dee` |
| Source and provider coverage | passed=False; source_exclusions=['p44-7626336d32-after-cut: first_observed_at 2026-12-05T00:00:00Z is after source cut 2026-12-04T00:00:00Z'] |
| Correction / knowledge boundary | `as_known_at=2026-12-04T00:00:00Z` (`first-observed-at-as-known-at-cut-v1`) |
| Kafka identities and vector | topics=['meterproof.app.events.v1:lsrFrW4lQ6eBSbxH4JT7tA', 'meterproof.provider.observations.v1:zJ5563DZRIakf7U--r0lFw', 'meterproof.invoice.observations.v1:C3k8RsluQwaBeRGp39qDWw']; offsets=[{"end": 2, "partition": 0, "start": 2, "topic": "meterproof.app.events.v1"}, {"end": 6, "partition": 1, "start": 2, "topic": "meterproof.app.events.v1"}, {"end": 2, "partition": 0, "start": 2, "topic": "meterproof.provider.observations.v1"}, {"end": 4, "partition": 1, "start": 1, "topic": "meterproof.provider.observations.v1"}, {"end": 1, "partition": 0, "start": 0, "topic": "meterproof.invoice.observations.v1"}, {"end": 1, "partition": 1, "start": 1, "topic": "meterproof.invoice.observations.v1"}] |
| Completed checkpoint & sink receipt | app-first checkpoint `80` seq `2`; provider-first job `f32ef103f3b75bb15e2269bbc1e8d268` |
| Execution environment | Local Docker Compose (`postgres:18.7@sha256:eb63372c...`, `apache/kafka:4.3.2@sha256:852a0d49...`, `quay.io/debezium/connect:3.7.1.Final@sha256:15893667...`, `flink:2.2.1-java17@sha256:55ccb2ad...`), Python 3.13.2 (`uv --locked`), dbt-core 1.11.17; namespace `wave07b`, USD 0, `SYNTHETIC` |
| Expected | Both `app-first` and `provider-first` yield `within_five_second_frontier >= 1`, `beyond_observed_watermark >= 1`, `EQUAL`, and identical canonical digests |
| Observed | `app-first` (`within=2`, `beyond=1`, `finite=7`, `EQUAL`); `provider-first` (`within=3`, `beyond=1`, `finite=7`, `EQUAL`); shared digest `86fe6c759af3ef8a5e8c03dd428ce54a826ff52ab67fd55ee5afd8862897de22` |
| Negative control | Pre-fix `T04` live execution (`p44-run-f659f157e8ec` at `0e4d74a`) rejected publication (`DIFFERENT` / `UNDETERMINED` on `source_exclusions`) until `F-07B-1` aligned SQL and Flink to `P5_SEMANTICS_NOTE:62`; pre-fix failing logs preserved externally |
| Limitations | Ordered-test instrumentation uses `autoWatermarkInterval=50ms` and per-partition topic delays while preserving production 5s out-of-orderness / 1s idleness policy |
| Reviewer status | `PENDING` (advisor review and owner signoff pending) |
| Exact next command | `uv run --locked python -m tools.meterproof.p5_tmatrix --row T04 --wave-root D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b` |

## Finding / RCA Note (`F-07B-1` / `FIX1`)

Exposed `F-07B-1`: `int_candidate_source_exclusions.sql` (`source_kind='INVOICE'` only) and `CandidateEvaluator.java` (did not compute post-cut exclusions) differed from `independent_oracle/oracle.py`. Fixed failing-first in `f9d5b33` and `1da96fc` per advisor ruling.
