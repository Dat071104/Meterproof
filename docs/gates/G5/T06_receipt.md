# T06 Evidence Receipt — Real SQL Mutants vs Independent Oracle and Publisher Denial

Status: IN_PROGRESS - evidence complete; advisor review pending

| Field | Observed value |
|---|---|
| Row / Gate / Tier | `T06` / `G5 / P5.3` / `SQL+Mutation+Oracle+DB` |
| Fresh or reused | fresh at freeze `2a4a2c70586eb9c881dfd978f98e2f1d527647e3` |
| Origin | `SYNTHETIC` |
| Freeze SHA & artifact hashes | `2a4a2c70586eb9c881dfd978f98e2f1d527647e3` ; Healthy JAR `cbafb8fa4723f9428c4ed9ef33efd43cce549f7d196295c7e35c22f048e3220f`; 4 patches in `tests/mutation/mutants.json` (unchanged) |
| Command & exit code | `uv run --locked python -m tools.meterproof.p5_tmatrix --row T06 --output-dir .../tmatrix-final --wave-root .../wave07b --jar .../java-postcut-after/meterproof-flink-candidate-0.1.0.jar` -> exit `0` (`389.37s`, 4 item(s), skips: `0`) |
| Seed / input | 4 external SQL mutant trees (`sql-bill-attempt`, `sql-round-half-up`, `sql-closed-end`, `sql-wrong-revision-key`) executed against sealed manual reference populations |
| Manifest / Bundle / Descriptor hashes | Healthy 0.05 manual parent `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave07b\manual-b9724cfd26` (`p44-run-a747395f60a8`), 0.025 parent `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave07b\manual-3184cc4862` (`p44-run-fd7f73f7b834`) |
| Source and provider coverage | All 4 mutant proofs `VALIDATED` with passing source/invoice coverage before divergence check |
| Correction / knowledge boundary | Manual reference `as_known_at` boundaries verified cleanly across repeated SQL replays (`cand == rep`) |
| Kafka identities and vector | Reused healthy JAR `cbafb8fa...` baseline descriptors in `manual-b9724cfd26` and `manual-3184cc4862` |
| Completed checkpoint & sink receipt | All 4 DB `verify_execution` runs persisted `DIFFERENT` + blocked `publish()` (`PublicationDenied`, pointer `0 -> 0`) |
| Execution environment | Local Docker Compose (`postgres:18.7@sha256:eb63372c...`, `apache/kafka:4.3.2@sha256:852a0d49...`, `quay.io/debezium/connect:3.7.1.Final@sha256:15893667...`, `flink:2.2.1-java17@sha256:55ccb2ad...`), Python 3.13.2 (`uv --locked`), dbt-core 1.11.17; namespace `wave07b`, USD 0, `SYNTHETIC` |
| Expected | 4/4 SQL mutants `KILLED`, `false-VERIFIED=0/4`, `publication_blocked=True`, exact differing keys localized |
| Observed | `killed=4/4`, `false-VERIFIED=0/4`, `publication_blocked=4/4` (`pointer 0 -> 0`), exact keys localized for all 4 trials (`T06-result.json`, `389.37s`) |
| Negative control | Each mutant explicitly fails three-way equality and fails `publish()` with `PublicationDenied` (pointer unchanged) |
| Limitations | Finite 4-mutant SQL catalog; parent healthy manual runs reused across trials per `p5_tmatrix_mutants.py` |
| Reviewer status | `PENDING` (advisor review and owner signoff pending) |
| Exact next command | `uv run --locked python -m tools.meterproof.p5_tmatrix --row T06 --wave-root D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b` |
