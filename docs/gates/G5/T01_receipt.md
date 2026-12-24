# T01 Evidence Receipt — Live Kafka Redelivery Duplicate Handling

Status: IN_PROGRESS - evidence complete; advisor review pending

| Field | Observed value |
|---|---|
| Row / Gate / Tier | `T01` / `G5 / P5.3` / `CDC+Flink` |
| Fresh or reused | reused from Freeze v3 `2a4a2c70586eb9c881dfd978f98e2f1d527647e3`, R6 proof at Freeze v5 `64e9cdd1b2b4af7d7bbbb3a931f39660fd9a8311` in `wave07b/r6-reuse-proof.json` |
| Origin | `SYNTHETIC` |
| Freeze SHA & artifact hashes | `2a4a2c70586eb9c881dfd978f98e2f1d527647e3` ; Healthy JAR `cbafb8fa4723f9428c4ed9ef33efd43cce549f7d196295c7e35c22f048e3220f`; prior JAR `aec260b5...` superseded under `F-07B-1`; `run_t01` fixed at `39d0a60`; `finalize_p5_execution` AST-identical at `64e9cdd1b2b4af7d7bbbb3a931f39660fd9a8311` |
| Command & exit code | `uv run --locked python -m tools.meterproof.p5_tmatrix --row T01 --output-dir .../tmatrix-final --wave-root .../wave07b --jar .../java-postcut-after/meterproof-flink-candidate-0.1.0.jar` -> exit `0` (`105.809s`, 1 item(s), skips: `0`) |
| Seed / input | Duplicated real PROVIDER Kafka record from sealed scope `tmatrix-final` into `duplicate-boundary` (`P44-SAME-CUT`) |
| Manifest / Bundle / Descriptor hashes | manifest `e93f52b845a31bb6832344c1537d5ef3acece4a446bddfe691af73d96c801926`, bundle `149ebead21be1bcb5520a0768f3441f22eaa5c38802828d5f8597944eab31fd5`, descriptor `30e4e2c80af62536d915418c6cbe3cb1f9aa8993c3b995655821eefb09753312` |
| Source and provider coverage | passed=False; source_exclusions=['p44-ec3f12e9ea-after-cut: first_observed_at 2026-12-05T00:00:00Z is after source cut 2026-12-04T00:00:00Z']; unresolved_items=[] |
| Correction / knowledge boundary | `as_known_at=2026-12-04T00:00:00Z` (`first_observed_at-as-known-at-cut-v1`); post-cut `APP` receipt excluded consistently across SQL/Flink/Oracle per `F-07B-1` |
| Kafka identities and vector | topics=['meterproof.app.events.v1:UvtAzzxQRX-nn9v54GF1Jw', 'meterproof.provider.observations.v1:XQE7PMtvRZ6lEaN25fMkpQ', 'meterproof.invoice.observations.v1:25SZFe58Sm2K4UABFnqicw']; offsets=[{"end": 15, "partition": 0, "start": 13, "topic": "meterproof.app.events.v1"}, {"end": 26, "partition": 1, "start": 24, "topic": "meterproof.app.events.v1"}, {"end": 13, "partition": 0, "start": 10, "topic": "meterproof.provider.observations.v1"}, {"end": 13, "partition": 1, "start": 12, "topic": "meterproof.provider.observations.v1"}, {"end": 2, "partition": 0, "start": 1, "topic": "meterproof.invoice.observations.v1"}, {"end": 8, "partition": 1, "start": 8, "topic": "meterproof.invoice.observations.v1"}] |
| Completed checkpoint & sink receipt | execution `p44-run-a492cba1dad0`, checkpoint `2` (covering `2`), sink_commit_seq `9`, final_watermark_ms `9223372036854775807` |
| Execution environment | Local Docker Compose (`postgres:18.7@sha256:eb63372c...`, `apache/kafka:4.3.2@sha256:852a0d49...`, `quay.io/debezium/connect:3.7.1.Final@sha256:15893667...`, `flink:2.2.1-java17@sha256:55ccb2ad...`), Python 3.13.2 (`uv --locked`), dbt-core 1.11.17; namespace `wave07b`, USD 0, `SYNTHETIC` |
| Expected | Raw duplicate retained in audit (`DUPLICATE_DELIVERY >= 1`), `stream_candidate_count == 1`, `EQUAL` across SQL/Flink/Oracle |
| Observed | `raw_delivery_audit=[['ADMITTED', 8], ['DUPLICATE_DELIVERY', 1]]`, `stream_candidate_count=1`, `comparison_status=EQUAL`, `digest=1bfab7c49384a9b2629db34f427eeee7459b6a01da188e44309db19969b62140`, log `wave07b/tmatrix-final/T01.log` |
| Negative control | Baseline duplicate injection verified retained in `raw_delivery_audit` (`DUPLICATE_DELIVERY=1`, `ADMITTED=8`) without inflating `stream_candidates`; stale `manifest.sha256` copy failure fixed pre-freeze-v3 (`39d0a60`) |
| Limitations | Finite SYNTHETIC local single-tenant slice; `P44-SAME-CUT` remains `UNDETERMINED` due to declared temporal `after-cut` receipt; at-least-once transport, no exactly-once claim |
| Reviewer status | `PENDING` (advisor review and owner signoff pending) |
| Exact next command | `uv run --locked python -m tools.meterproof.p5_tmatrix --row T01 --wave-root D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b` |

## Finding / RCA Note (`F-07B-1` / `FIX1`)

Includes `F-07B-1` (`f9d5b33` dbt + `1da96fc` Java JAR `cbafb8fa...`) plus `39d0a60` fixing `run_t01` sealed copy (`verify_bundle`) and temporal `business_verdict` alignment.
