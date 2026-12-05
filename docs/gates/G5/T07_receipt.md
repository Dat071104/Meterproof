# T07 Evidence Receipt — Mutant-JAR State Divergence vs Batch, Exact Key/Slice, and Denial

Status: IN_PROGRESS - evidence complete; advisor review pending

| Field | Observed value |
|---|---|
| Row / Gate / Tier | `T07` / `G5 / P5.3` / `Flink+Mutation+DB` |
| Fresh or reused | fresh at freeze `2a4a2c70586eb9c881dfd978f98e2f1d527647e3` |
| Origin | `SYNTHETIC` |
| Freeze SHA & artifact hashes | `2a4a2c70586eb9c881dfd978f98e2f1d527647e3` ; Healthy parent `CandidateEvaluator.java` SHA `6b2439f6b71000f29ddd3f421071bdaac48cbefa6df253097f0714e86b675dab`; 3 distinct mutant JARs built in Docker Maven (`wave07b/tmatrix-final/T07-result.json`) |
| Command & exit code | `uv run --locked python -m tools.meterproof.p5_tmatrix --row T07 --output-dir .../tmatrix-final --wave-root .../wave07b --jar .../java-postcut-after/meterproof-flink-candidate-0.1.0.jar` -> exit `0` (`423.692s`, 3 item(s), skips: `0`) |
| Seed / input | 3 external Flink Java mutant builds (`flink-skip-supersede`, `flink-reverse-anchor`, `flink-drop-late-admitted`) from `tests/mutation/p5_mutants.json` |
| Manifest / Bundle / Descriptor hashes | Distinct sealed `descriptor.json` (`jar_sha256` + `flink_code_sha`) per mutant JAR (`22efbe8f...`, `8d19a7ea...`, `9d7e9a9b...`) |
| Source and provider coverage | All 3 mutant executions achieved `proof_status=VALIDATED` before failing business comparison |
| Correction / knowledge boundary | Tests revision selection (`flink-skip-supersede`), anchor earliest selection (`flink-reverse-anchor`), and Amendment 2 admission inclusion (`flink-drop-late-admitted`) |
| Kafka identities and vector | Real Flink KafkaSource replay per mutant JAR against sealed manual population `manual-b9724cfd26` |
| Completed checkpoint & sink receipt | All 3 mutant Flink jobs completed checkpoints, persisted JDBC sink candidates, and failed Core `publish()` (`PublicationDenied`, pointer `0 -> 0`) |
| Execution environment | Local Docker Compose (`postgres:18.7@sha256:eb63372c...`, `apache/kafka:4.3.2@sha256:852a0d49...`, `quay.io/debezium/connect:3.7.1.Final@sha256:15893667...`, `flink:2.2.1-java17@sha256:55ccb2ad...`), Python 3.13.2 (`uv --locked`), dbt-core 1.11.17; namespace `wave07b`, USD 0, `SYNTHETIC` |
| Expected | 3/3 Java mutants built cleanly, executed through Flink, classified `KILLED` (`DIFFERENT` + exact key + `failure_slice` + `PublicationDenied`) |
| Observed | `killed=3/3` (`flink-skip-supersede:22efbe8fe3b5, flink-reverse-anchor:8d19a7ea6b4f, flink-drop-late-admitted:9d7e9a9bd8de`), `publication_blocked=3/3`, pointer `0 -> 0`, `423.692s` |
| Negative control | Non-building mutants rejected by design (`materialize_mutant` SHA verification + full `maven-build.log` + `VALIDATED` proof required) |
| Limitations | Finite 3-mutant Java catalog; parent `CandidateEvaluator.java` updated under `F-07B-1` and pinned in `tests/mutation/p5_mutants.json` leaving `tests/mutation/mutants.json` untouched |
| Reviewer status | `PENDING` (advisor review and owner signoff pending) |
| Exact next command | `uv run --locked python -m tools.meterproof.p5_tmatrix --row T07 --wave-root D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b` |
