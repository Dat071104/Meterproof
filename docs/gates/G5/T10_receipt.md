# T10 Evidence Receipt — Three Fresh Batch and Three Fresh Stream Repeatability Runs

Status: IN_PROGRESS - evidence complete; advisor review pending

| Field | Observed value |
|---|---|
| Row / Gate / Tier | `T10` / `G5 / P5.3` / `SQL+Flink+Replay` |
| Fresh or reused | reused from Freeze v3 `2a4a2c70586eb9c881dfd978f98e2f1d527647e3`, R6 proof at Freeze v5 `64e9cdd1b2b4af7d7bbbb3a931f39660fd9a8311` in `wave07b/r6-reuse-proof.json` |
| Origin | `SYNTHETIC` |
| Freeze SHA & artifact hashes | `2a4a2c70586eb9c881dfd978f98e2f1d527647e3` ; Healthy JAR `cbafb8fa4723f9428c4ed9ef33efd43cce549f7d196295c7e35c22f048e3220f`; `finalize_p5_execution` AST-identical at `64e9cdd1b2b4af7d7bbbb3a931f39660fd9a8311` |
| Command & exit code | `uv run --locked python -m tools.meterproof.p5_tmatrix --row T10 --output-dir .../tmatrix-final --wave-root .../wave07b --jar .../java-postcut-after/meterproof-flink-candidate-0.1.0.jar --scope-dir .../p44-7626336d32` -> exit `0` (`333.408s`, 6 item(s), skips: `0`) |
| Seed / input | Sealed scope `p44-7626336d32`: `3` fresh `replay_bundle` SQL runs + `3` fresh `run_one` Flink runs on identical sealed cut |
| Manifest / Bundle / Descriptor hashes | manifest `55d2121dfbfec57a6dfcc61135e9d18c5e4e537c839a3648d736cde076def45b`, bundle `9affcae04b4c77cf378852a6ad63f2090d2a1f2a2c92446265778024fac299d1`, descriptor `a530ebfc1caf66f6b4b56e665552d4cf094abb985dd5218ea1bb08a136256dee` |
| Source and provider coverage | passed=False; source_exclusions=['p44-7626336d32-after-cut: first_observed_at 2026-12-05T00:00:00Z is after source cut 2026-12-04T00:00:00Z'] |
| Correction / knowledge boundary | `as_known_at=2026-12-04T00:00:00Z` (`first-observed-at-as-known-at-cut-v1`) |
| Kafka identities and vector | topics=['meterproof.app.events.v1:lsrFrW4lQ6eBSbxH4JT7tA', 'meterproof.provider.observations.v1:zJ5563DZRIakf7U--r0lFw', 'meterproof.invoice.observations.v1:C3k8RsluQwaBeRGp39qDWw']; offsets=[{"end": 2, "partition": 0, "start": 2, "topic": "meterproof.app.events.v1"}, {"end": 6, "partition": 1, "start": 2, "topic": "meterproof.app.events.v1"}, {"end": 2, "partition": 0, "start": 2, "topic": "meterproof.provider.observations.v1"}, {"end": 4, "partition": 1, "start": 1, "topic": "meterproof.provider.observations.v1"}, {"end": 1, "partition": 0, "start": 0, "topic": "meterproof.invoice.observations.v1"}, {"end": 1, "partition": 1, "start": 1, "topic": "meterproof.invoice.observations.v1"}] |
| Completed checkpoint & sink receipt | Distinct execution IDs `['p44-run-48f02c568656', 'p44-run-7a96a47193de', 'p44-run-b8c453c4d5af']`; verified final checkpoint `2`, sink seq `6` |
| Execution environment | Local Docker Compose (`postgres:18.7@sha256:eb63372c...`, `apache/kafka:4.3.2@sha256:852a0d49...`, `quay.io/debezium/connect:3.7.1.Final@sha256:15893667...`, `flink:2.2.1-java17@sha256:55ccb2ad...`), Python 3.13.2 (`uv --locked`), dbt-core 1.11.17; namespace `wave07b`, USD 0, `SYNTHETIC` |
| Expected | `3` distinct SQL `execution_id`s with identical `candidate_digest`; `3` distinct Flink `execution_id`s & `job_id`s with identical `digest`; three-way `EQUAL` |
| Observed | All 3 SQL repeats + all 3 Flink repeats shared canonical digest `86fe6c759af3ef8a5e8c03dd428ce54a826ff52ab67fd55ee5afd8862897de22`; `comparison_status=EQUAL`, `business_verdict=UNDETERMINED` (`wave07b/tmatrix-final/T10-result.json`) |
| Negative control | Pre-fix replay discrepancy detected by `F-07B-1` before `8804c74` (superseded by fix); zero mismatched repeats post-fix |
| Limitations | Same-stack repeatability within one clean session; cross-stack clean teardown reproducibility proved separately by `MP-004` (`Run 1`, `Run 2`, `Freeze`) |
| Reviewer status | `PENDING` (advisor review and owner signoff pending) |
| Exact next command | `uv run --locked python -m tools.meterproof.p5_tmatrix --row T10 --wave-root D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b` |
