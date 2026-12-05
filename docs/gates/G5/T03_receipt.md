# T03 Evidence Receipt — TaskManager SIGKILL Recovery and R3 Causal Idempotency Control

Status: IN_PROGRESS - evidence complete; advisor review pending

| Field | Observed value |
|---|---|
| Row / Gate / Tier | `T03` / `G5 / P5.3` / `CDC+Flink+Crash+Causal` |
| Fresh or reused | reused from Freeze v3 `2a4a2c70586eb9c881dfd978f98e2f1d527647e3`, R6 proof at Freeze v5 `64e9cdd1b2b4af7d7bbbb3a931f39660fd9a8311` in `wave07b/r6-reuse-proof.json` |
| Origin | `SYNTHETIC` |
| Freeze SHA & artifact hashes | `2a4a2c70586eb9c881dfd978f98e2f1d527647e3` ; Healthy JAR `cbafb8fa4723f9428c4ed9ef33efd43cce549f7d196295c7e35c22f048e3220f`; external R3 disabled-idempotency mutant JAR `ce0e9ae8a84c1fa7f4cfeba63dbce8e7567f58550da58f7db484859e368aba53`; `finalize_p5_execution` AST-identical at `64e9cdd1b2b4af7d7bbbb3a931f39660fd9a8311` |
| Command & exit code | `uv run --locked python -m tools.meterproof.p5_tmatrix --row T03 --output-dir .../tmatrix-final --wave-root .../wave07b --jar .../java-postcut-after/meterproof-flink-candidate-0.1.0.jar` -> exit `0` (`310.96s`, 3 item(s), skips: `0`) |
| Seed / input | Sealed scope `p44-ec3f12e9ea` under `crash=True` (SIGKILL TaskManager after `E-commit.json` before `C0`), plus `no-crash` & `crash` R3 causal control branches |
| Manifest / Bundle / Descriptor hashes | manifest `e93f52b845a31bb6832344c1537d5ef3acece4a446bddfe691af73d96c801926`, bundle `149ebead21be1bcb5520a0768f3441f22eaa5c38802828d5f8597944eab31fd5`, descriptor `d4136c98584613e5e1362dfd42658a7a0b64de357e03b593dae7744a22287170` |
| Source and provider coverage | passed=False; source_exclusions=['p44-ec3f12e9ea-after-cut: first_observed_at 2026-12-05T00:00:00Z is after source cut 2026-12-04T00:00:00Z'] |
| Correction / knowledge boundary | `as_known_at=2026-12-04T00:00:00Z` (`first-observed-at-as-known-at-cut-v1`) |
| Kafka identities and vector | topics=['meterproof.app.events.v1:UvtAzzxQRX-nn9v54GF1Jw', 'meterproof.provider.observations.v1:XQE7PMtvRZ6lEaN25fMkpQ', 'meterproof.invoice.observations.v1:25SZFe58Sm2K4UABFnqicw']; offsets=[{"end": 15, "partition": 0, "start": 13, "topic": "meterproof.app.events.v1"}, {"end": 26, "partition": 1, "start": 24, "topic": "meterproof.app.events.v1"}, {"end": 12, "partition": 0, "start": 10, "topic": "meterproof.provider.observations.v1"}, {"end": 13, "partition": 1, "start": 12, "topic": "meterproof.provider.observations.v1"}, {"end": 2, "partition": 0, "start": 1, "topic": "meterproof.invoice.observations.v1"}, {"end": 8, "partition": 1, "start": 8, "topic": "meterproof.invoice.observations.v1"}]; reread_attempts=2 |
| Completed checkpoint & sink receipt | execution `p44-run-e81ac925ebc5`, checkpoint `4` (covering `4`), sink_commit_seq `10` |
| Execution environment | Local Docker Compose (`postgres:18.7@sha256:eb63372c...`, `apache/kafka:4.3.2@sha256:852a0d49...`, `quay.io/debezium/connect:3.7.1.Final@sha256:15893667...`, `flink:2.2.1-java17@sha256:55ccb2ad...`), Python 3.13.2 (`uv --locked`), dbt-core 1.11.17; namespace `wave07b`, USD 0, `SYNTHETIC` |
| Expected | Healthy crash recovery completes `EQUAL` (`reread_attempts >= 2`); R3 causal control succeeds (`1` row) without crash and duplicates (`> 1` rows for `1` normalized key) after crash |
| Observed | Healthy `EQUAL` in `77.196s` (`digest=1bfab7c49384a9b2629db34f427eeee7459b6a01da188e44309db19969b62140`, `reread_attempts=2`); R3 causal `no-crash`: exit `0`, `persisted_row_count=1`; `crash`: exit `1`, `crash_reached=True`, `persisted_row_count=3`, `normalized_business_keys=['P44-SAME-CUT']` |
| Negative control | R3 external disabled-idempotency variant proves SIGKILL recovery (`3` persisted rows for `1` business key) causally tests sink idempotency rather than harness exit status |
| Limitations | Bounded post-JDBC commit barrier in TaskManager recovery drill; unbounded state TTL and cross-version checkpoint migration unproven |
| Reviewer status | `PENDING` (advisor review and owner signoff pending) |
| Exact next command | `uv run --locked python -m tools.meterproof.p5_tmatrix --row T03 --wave-root D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b` |
