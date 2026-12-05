# T09 Evidence Receipt — Two-Connection Blocking DB CAS Race (Commit and Abort)

Status: IN_PROGRESS - evidence complete; advisor review pending

| Field | Observed value |
|---|---|
| Row / Gate / Tier | `T09` / `G5 / P5.3` / `DB+Concurrency` |
| Fresh or reused | reused from `eae41194a4366f0841081946a6024766e3ab48cc`, binding proof: `wave07b/r6-reuse-proof.json` (zero change in `publisher.py`, `verification.py`, `test_p3_publication.py`) |
| Origin | `SYNTHETIC` |
| Freeze SHA & artifact hashes | `eae41194a4366f0841081946a6024766e3ab48cc` ; `publisher.py` `4112856c4ff9c657889d49e8f4aa609d7557b7ade46b54bab8f09fa34881ab43` identical at `2a4a2c70586eb9c881dfd978f98e2f1d527647e3` |
| Command & exit code | `uv run --locked pytest -c pyproject.toml tests/integration/test_p3_publication.py -k test_t09_two_connections_block_then_commit_or_abort -v` -> exit `0` (`43.112s`, 2 item(s), skips: `0`) |
| Seed / input | `test_t09_two_connections_block_then_commit_or_abort` (2 parametrized concurrent PostgreSQL connection lock races: commit vs rollback) |
| Manifest / Bundle / Descriptor hashes | Fresh PostgreSQL manifests/bundles generated per test case |
| Source and provider coverage | Equal verified candidate facts prior to CAS publication |
| Correction / knowledge boundary | `as_known_at=2026-12-01T00:00:00Z` |
| Kafka identities and vector | NOT_APPLICABLE — DB+Concurrency tier (Core PostgreSQL CAS lock test) |
| Completed checkpoint & sink receipt | NOT_APPLICABLE — DB+Concurrency tier (`meterproof.report_pointers` `SELECT FOR UPDATE` / CAS version guard) |
| Execution environment | Local Docker Compose (`postgres:18.7@sha256:eb63372c...`), Python 3.13.2 (`uv --locked`), dbt-core 1.11.17; namespace `wave07b`, USD 0, `SYNTHETIC` |
| Expected | When connection 1 commits, stale connection 2 raises `StalePublication` with zero orphan report; when connection 1 aborts, waiting connection 2 succeeds cleanly |
| Observed | `2 passed, 3 deselected in 40.62s` (`T09.log`) |
| Negative control | Committed stale-CAS racer refused cleanly with rollback; old V0 report rows untouched |
| Limitations | Local two-connection PostgreSQL lock race; does not test multi-region split-brain quorum |
| Reviewer status | `PENDING` (advisor review and owner signoff pending) |
| Exact next command | `uv run --locked pytest tests/integration/test_p3_publication.py -k test_t09_two_connections_block_then_commit_or_abort -v` |
