# T05 Evidence Receipt — Immutable V0, Late-Correction V1, Old-Version Read, and Negative Admission

Status: IN_PROGRESS - evidence complete; advisor review pending

| Field | Observed value |
|---|---|
| Row / Gate / Tier | `T05` / `G5 / P5.3` / `DB+Temporal` |
| Fresh or reused | fresh at freeze `2a4a2c70586eb9c881dfd978f98e2f1d527647e3` |
| Origin | `SYNTHETIC` |
| Freeze SHA & artifact hashes | `2a4a2c70586eb9c881dfd978f98e2f1d527647e3` ; dbt + publication boundary tests cleanly run at `2a4a2c70586eb9c881dfd978f98e2f1d527647e3` (`wave07b/tmatrix-final/T05.log`) |
| Command & exit code | `uv run --locked pytest -c pyproject.toml tests/integration/test_p3_publication.py -k test_t05_t06_real_replay_publication_and_history -v` -> exit `0` (`92.819s`, 1 item(s), skips: `0`) |
| Seed / input | `test_p3_publication::test_t05_t06_real_replay_publication_and_history` (real PostgreSQL + sealed replay + late correction bundle) |
| Manifest / Bundle / Descriptor hashes | Fresh PostgreSQL snapshot + sealed child bundle generated dynamically per test execution (`wave07b/tmatrix-final/T05.log`) |
| Source and provider coverage | Verified full persisted invoice coverage & equal candidate facts for V0 and V1 |
| Correction / knowledge boundary | V0 knowledge cut `2026-12-01T00:00:00Z`, V1 child cut `2026-12-03T00:00:00Z` |
| Kafka identities and vector | NOT_APPLICABLE — DB+Temporal tier (`replay_bundle` + PostgreSQL Core publisher) |
| Completed checkpoint & sink receipt | NOT_APPLICABLE — DB+Temporal tier (PostgreSQL `meterproof.published_reports` + `report_pointers`) |
| Execution environment | Local Docker Compose (`postgres:18.7@sha256:eb63372c...`), Python 3.13.2 (`uv --locked`), dbt-core 1.11.17; namespace `wave07b`, USD 0, `SYNTHETIC` |
| Expected | V0 immutable after V1 publication, V1 replaces active pointer cleanly, old V0 byte-readable, non-equal/stale admission denied |
| Observed | `1 passed` (exit `0`, `91.289s`, `T05.log`) |
| Negative control | Mismatch / denied admission leaves V0 and active pointer untouched |
| Limitations | Local PostgreSQL Core publication tier without Flink transport |
| Reviewer status | `PENDING` (advisor review and owner signoff pending) |
| Exact next command | `uv run --locked pytest tests/integration/test_p3_publication.py -k test_t05_t06_real_replay_publication_and_history -v` |
