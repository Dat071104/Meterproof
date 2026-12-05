# T02 Evidence Receipt — Three-Way Same-Cut Retried Attempts and Generations

Status: IN_PROGRESS - evidence complete; advisor review pending

| Field | Observed value |
|---|---|
| Row / Gate / Tier | `T02` / `G5 / P5.3` / `CDC+Flink+SQL+Oracle+DB` |
| Fresh or reused | reused from Freeze v3 `2a4a2c70586eb9c881dfd978f98e2f1d527647e3`, R6 proof at Freeze v5 `64e9cdd1b2b4af7d7bbbb3a931f39660fd9a8311` in `wave07b/r6-reuse-proof.json` |
| Origin | `SYNTHETIC` |
| Freeze SHA & artifact hashes | `2a4a2c70586eb9c881dfd978f98e2f1d527647e3` ; Healthy JAR `cbafb8fa4723f9428c4ed9ef33efd43cce549f7d196295c7e35c22f048e3220f`; `finalize_p5_execution` AST-identical at `64e9cdd1b2b4af7d7bbbb3a931f39660fd9a8311` |
| Command & exit code | `uv run --locked python -m tools.meterproof.p5_tmatrix --row T02 --output-dir .../tmatrix-final --wave-root .../wave07b --jar .../java-postcut-after/meterproof-flink-candidate-0.1.0.jar` -> exit `0` (`196.231s`, 1 item(s), skips: `0`) |
| Seed / input | Directory `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave07b\tmatrix-final\t02-4d194750a3` (one logical request with retry Attempts 1+2, two billed generations `$0.012` + `$0.008`, invoice `$0.05`) |
| Manifest / Bundle / Descriptor hashes | manifest `e17ef5a1aa70285824053eb1c16c420a9519ef48afb19706d4123177ecdf0cfe`, bundle `03552f5270868a00b3a413ffa424734b3c3223f1ddef2bcda18e3ca7286c0911`, descriptor `1525086db7af897c52eee5fbcc287e8a4479becf51cdb293df386f4b4765baea` |
| Source and provider coverage | passed=True; provider_generations=['t02-4d194750a3-gen-1', 't02-4d194750a3-gen-2']; source_exclusions=[] |
| Correction / knowledge boundary | `as_known_at=2026-12-01T00:00:00Z` (`first-observed-at-as-known-at-cut-v1`) |
| Kafka identities and vector | topics=['meterproof.app.events.v1:lsrFrW4lQ6eBSbxH4JT7tA', 'meterproof.provider.observations.v1:zJ5563DZRIakf7U--r0lFw', 'meterproof.invoice.observations.v1:C3k8RsluQwaBeRGp39qDWw']; offsets=[{"end": 5, "partition": 0, "start": 2, "topic": "meterproof.app.events.v1"}, {"end": 6, "partition": 1, "start": 6, "topic": "meterproof.app.events.v1"}, {"end": 3, "partition": 0, "start": 2, "topic": "meterproof.provider.observations.v1"}, {"end": 5, "partition": 1, "start": 4, "topic": "meterproof.provider.observations.v1"}, {"end": 1, "partition": 0, "start": 1, "topic": "meterproof.invoice.observations.v1"}, {"end": 2, "partition": 1, "start": 1, "topic": "meterproof.invoice.observations.v1"}] |
| Completed checkpoint & sink receipt | execution `p44-run-457b0d24e89e`, checkpoint `3`, sink_commit_seq `1`, final_watermark_ms `9223372036854775807` |
| Execution environment | Local Docker Compose (`postgres:18.7@sha256:eb63372c...`, `apache/kafka:4.3.2@sha256:852a0d49...`, `quay.io/debezium/connect:3.7.1.Final@sha256:15893667...`, `flink:2.2.1-java17@sha256:55ccb2ad...`), Python 3.13.2 (`uv --locked`), dbt-core 1.11.17; namespace `wave07b`, USD 0, `SYNTHETIC` |
| Expected | `EQUAL` + `VERIFIED`; `billable_units=1`, `customer_charge_usd=0.05`, `known_provider_spend_usd=0.020000000000`, `invoice_delta=0.000000000000` |
| Observed | `comparison_status=EQUAL`, `business_verdict=VERIFIED`, `facts={"billable_units": 1, "counted_invoice_source_event_ids": ["invoice-event-t02-4d194750a3-line"], "customer_charge_usd": "0.05", "invoice_amount_usd": "0.050000000000", "invoice_delta": "0.000000000000", "known_provider_spend_usd": "0.020000000000", "provider_generation_ids_counted": ["t02-4d194750a3-gen-1", "t02-4d194750a3-gen-2"], "source_exclusions": [], "unattributed_known_spend_usd": "0.000000000000", "unresolved_items": []}`, `report_version_id=13c3b5d7972e4854af3587d61a749f9c`, log `wave07b/tmatrix-final/T02.log` |
| Negative control | SQL `sql-bill-attempt` billing mutation (`T06`) and `mp004-sql-pricing` (`MP-004`) catch bill-per-attempt overcharge and deny publication |
| Limitations | Finite two-attempt SYNTHETIC case; zero real provider billing or production completeness claim |
| Reviewer status | `PENDING` (advisor review and owner signoff pending) |
| Exact next command | `uv run --locked python -m tools.meterproof.p5_tmatrix --row T02 --wave-root D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b` |
