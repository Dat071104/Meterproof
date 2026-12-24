# T09 Evidence Receipt — Two-Connection Blocking DB CAS Race (Commit and Abort)

Status: IN_PROGRESS - evidence complete; advisor review pending

| Field | Observed value |
|---|---|
| Row / Gate / Tier | `T09` / `G5 / P5.3` / `DB+Concurrency` |
| Fresh or reused | fresh at Freeze v5 `64e9cdd1b2b4af7d7bbbb3a931f39660fd9a8311` (rerun per F1/F2 after F1 restored legacy `finalize_execution`) |
| Origin | `SYNTHETIC` |
| Freeze SHA & artifact hashes | `64e9cdd1b2b4af7d7bbbb3a931f39660fd9a8311` ; `core/publication/publisher.py` `4112856c4ff9c657889d49e8f4aa609d7557b7ade46b54bab8f09fa34881ab43`, `core/publication/verification.py` `f8f9b885da684f5e42ebc90fd689a2d433c09dba27241ed7d8211f40c945f81d`, `tests/integration/test_p3_publication.py` `31b8718153f2673a79b15836ad101eb92236094f1efb55e2ce29e40d67c12a73`; logs `wave07b/tmatrix-v5/T09.log`, `wave07b/tmatrix-v5/T09-result.json` |
| Command & exit code | `uv run --locked python -m tools.meterproof.p5_tmatrix --row T09 --output-dir D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b/tmatrix-v5 --wave-root D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b` -> exit `0` (`39.172s`, 2 item(s), skips: `0`) |
| Seed / input | `test_t09_two_connections_block_then_commit_or_abort` (`winner_abort=True` dir `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave07b\regression\wave07b\regression\wave05\p34-races\4ab77337c7444770b998391c1e410aa7`, `winner_abort=False` dir `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave07b\regression\wave07b\regression\wave05\p34-races\ad9f26dac36a428a98ca51f09de30c86`) |
| Manifest / Bundle / Descriptor hashes | `winner_abort=True`: manifest `055b6161cc405e0499e89326444960b57df986bf0c947f5394393284ef60a737`, bundle `0f57c6f24e9616897c9f0635d1ab6c0603559b12ded5e2785f26acc0aeb0ab0e`, receipt `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave07b\regression\wave07b\regression\wave05\p34-races\4ab77337c7444770b998391c1e410aa7\receipt.json`; `winner_abort=False`: manifest `f82c9660e04eaac06e27861cac41e12f7e82024610b121d713f7d76a5268d2c4`, bundle `ae8e4d44a4b8d3cc02a5a2e83682313f680421412e6f45ea00cf0869d0b8c1a2`, receipt `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave07b\regression\wave07b\regression\wave05\p34-races\ad9f26dac36a428a98ca51f09de30c86\receipt.json`; descriptor: NOT_APPLICABLE — DB+Concurrency tier (Core PostgreSQL CAS lock test without Flink descriptor) |
| Source and provider coverage | Equal verified candidate facts (`evidence_state=COMPLETE`, `published_eligible=true`) prior to concurrent CAS publication |
| Correction / knowledge boundary | `as_known_at=2026-12-01T00:00:00Z` |
| Kafka identities and vector | NOT_APPLICABLE — DB+Concurrency tier (Core PostgreSQL CAS lock test without Kafka transport) |
| Completed checkpoint & sink receipt | NOT_APPLICABLE — DB+Concurrency tier (`meterproof.report_pointers` `SELECT FOR UPDATE` / CAS version guard; `waiter_blocked_on_db_lock=true`, `report_count=1`, `pointer_version=1` in both cases) |
| Execution environment | Local Docker Compose (`postgres:18.7@sha256:eb63372c...`), Python 3.13.2 (`uv --locked`), dbt-core 1.11.17; namespace `wave07b`, USD 0, `SYNTHETIC` |
| Expected | When connection 1 commits, stale connection 2 blocks on DB lock then raises `StalePublication` with zero orphan report; when connection 1 aborts, waiting connection 2 succeeds cleanly |
| Observed | `2 passed, 3 deselected in 38.14s` (wrapper `39.172s`, exit `0`, `wave07b/tmatrix-v5/T09.log`); also passed in `f1-legacy-finalizer` and `full-integration` at `64e9cdd1b2b4af7d7bbbb3a931f39660fd9a8311` |
| Negative control | Committed stale-CAS racer refused cleanly with rollback (`report_count=1`, `pointer_version=1`); old V0 report rows untouched |
| Limitations | Local two-connection PostgreSQL lock race; does not test multi-region split-brain quorum |
| Reviewer status | `PENDING` (advisor review and owner signoff pending) |
| Exact next command | `uv run --locked pytest tests/integration/test_p3_publication.py -k test_t09_two_connections_block_then_commit_or_abort -v` |
