# T12 Evidence Receipt — Real API Auth Isolation with Synthetic Ephemeral Tokens & Strict Causal Guard Control

Status: IN_PROGRESS - evidence complete; advisor review pending

| Field | Observed value |
|---|---|
| Row / Gate / Tier | `T12` / `G5 / P5.3` / `Security+API+DB` |
| Fresh or reused | fresh at Freeze v5 `64e9cdd1b2b4af7d7bbbb3a931f39660fd9a8311` (rerun per F4 after strict causal control fix in `a0bda1e`) |
| Origin | `SYNTHETIC` |
| Freeze SHA & artifact hashes | `64e9cdd1b2b4af7d7bbbb3a931f39660fd9a8311` ; `tests/integration/test_p5_t12_auth.py` `74d9b81cbdf5d76f1b82f690eac2c29265f6b6d657cb1fd836f1152b16419b87`, `tests/integration/conftest.py` `1ff066e970ef237310f2ce3f12174e5231ac7f1db581eed66610660c1a2a0425`, `services/ingestion_api/app.py` `b06bd8798fc2ff0ba4b0256a9be6aa7f1132d7c7589b9c08fa3458fd505a0a59`; logs `wave07b/tmatrix-v5/T12.log`, `wave07b/tmatrix-v5/T12-result.json`, failing-first 503 probes `wave07b/fix1/f4-503-probe-before-fix.log` & `f4-503-probe-strict-fails.log` |
| Command & exit code | `uv run --locked python -m tools.meterproof.p5_tmatrix --row T12 --output-dir D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b/tmatrix-v5 --wave-root D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b` -> exit `0` (`2.611s`, 6 item(s), skips: `0`) |
| Seed / input | FastAPI `ingestion_api` with real auth dependencies + ephemeral synthetic bearer tokens (own-tenant `201`/`200`, foreign-tenant `404`, body-spoof `403`, missing/invalid/malformed `401`, strict causal disabled-guard negative control) |
| Manifest / Bundle / Descriptor hashes | NOT_APPLICABLE — Security+API+DB ingress auth tier (FastAPI endpoints + PostgreSQL ingestion tables without sealed replay bundle or Flink descriptor) |
| Source and provider coverage | NOT_APPLICABLE — Security+API+DB ingress auth tier (ingress auth boundary, prior to replay/coverage) |
| Correction / knowledge boundary | NOT_APPLICABLE — Security+API+DB ingress auth tier (ingress auth boundary) |
| Kafka identities and vector | NOT_APPLICABLE — Security+API+DB ingress auth tier (FastAPI + PostgreSQL without Kafka transport) |
| Completed checkpoint & sink receipt | NOT_APPLICABLE — Security+API+DB ingress auth tier (no Flink checkpoint/sink; PostgreSQL persistence verified directly: `0` rows in `meterproof.source_receipts` and `meterproof.outbox_events` across all 401/403 rejections; `1` row each in `source_receipts` and `outbox_events` under expected tenant on F4 bypass before restoring 401/403) |
| Execution environment | Local Docker Compose (`postgres:18.7@sha256:eb63372c...`), Python 3.13.2 (`uv --locked`), dbt-core 1.11.17; namespace `wave07b`, USD 0, `SYNTHETIC` |
| Expected | Own-tenant `201`; foreign token `404`; spoofed `tenant_id` `403`; missing/invalid/bad-scheme `401`; `0` rows in `source_receipts`/`outbox_events` on rejections; strict causal control requires `201` + DB writes + foreign GET `200` / own GET `404` when guard removed (any non-201 including `503` fails), then restored `401`/`403` + zero writes |
| Observed | `6 passed in 1.78s` (wrapper `2.611s`, exit `0`, `0` skipped, `wave07b/tmatrix-v5/T12.log`); also passed in `full-integration` at `64e9cdd1b2b4af7d7bbbb3a931f39660fd9a8311` |
| Negative control | F4 strict causal control (`test_t12_causal_auth_guard_negative_control`): 503 probe falsely passed old control (`f4-503-probe-before-fix.log` exit 0) and fails strict control (`f4-503-probe-strict-fails.log` exit 1, `AssertionError` on `status_code == 201`); real guard removal returns `201` + persisted writes + foreign read, then restored dependency returns `401`/`403` + zero writes |
| Limitations | Proves application-layer API isolation in FastAPI; explicitly does NOT claim PostgreSQL DB row-level security (RLS) |
| Reviewer status | `PENDING` (advisor review and owner signoff pending) |
| Exact next command | `uv run --locked pytest tests/integration/test_p5_t12_auth.py -v` |
