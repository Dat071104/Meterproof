# T12 Evidence Receipt — Real API Auth Isolation with Synthetic Ephemeral Tokens & Causal Guard Control

Status: IN_PROGRESS - evidence complete; advisor review pending

| Field | Observed value |
|---|---|
| Row / Gate / Tier | `T12` / `G5 / P5.3` / `Security+API+DB` |
| Fresh or reused | reused from `eae41194a4366f0841081946a6024766e3ab48cc`, binding proof: `wave07b/r6-reuse-proof.json` (`test_p5_t12_auth.py` and `conftest.py` byte-identical at `2a4a2c70586eb9c881dfd978f98e2f1d527647e3`) |
| Origin | `SYNTHETIC` |
| Freeze SHA & artifact hashes | `eae41194a4366f0841081946a6024766e3ab48cc` ; `test_p5_t12_auth.py` `a3a0a737d7944fda07ff50cd9d268203bdb1e5b1a54ddabf4f8fe5a7a0365e0d` identical at `2a4a2c70586eb9c881dfd978f98e2f1d527647e3` |
| Command & exit code | `uv run --locked pytest -c pyproject.toml tests/integration/test_p5_t12_auth.py -v` -> exit `0` (`4.292s`, 6 item(s), skips: `0`) |
| Seed / input | FastAPI `ingestion_api` with real auth dependencies + ephemeral synthetic bearer tokens (own-tenant, foreign-tenant `404`, body-spoof `403`, missing/invalid/malformed `401`, causal disabled-guard negative control) |
| Manifest / Bundle / Descriptor hashes | NOT_APPLICABLE — Security+API+DB ingress auth tier |
| Source and provider coverage | NOT_APPLICABLE — Security+API+DB ingress auth tier |
| Correction / knowledge boundary | NOT_APPLICABLE — Security+API+DB ingress auth tier |
| Kafka identities and vector | NOT_APPLICABLE — FastAPI + PostgreSQL ingress auth tier |
| Completed checkpoint & sink receipt | Zero DB rows written in `source_receipts` / `outbox_events` / `dead_letters` across all rejected requests |
| Execution environment | Local Docker Compose (`postgres:18.7@sha256:eb63372c...`), Python 3.13.2 (`uv --locked`), dbt-core 1.11.17; namespace `wave07b`, USD 0, `SYNTHETIC` |
| Expected | Own-tenant `201`; foreign token `404`; spoofed `tenant_id` `403`; missing/invalid/bad-scheme `401`; `0` DB writes on rejections; causal negative control proves removal of tenant-match check leaks foreign-tenant spoof |
| Observed | `6 passed in 2.12s` (`T12.log`, exit `0`, `0` skipped) |
| Negative control | Causal auth-guard control proves disabling the tenant-check rejects the negative test rather than relying on unrelated HTTP failures |
| Limitations | Proves application-layer API isolation in FastAPI; explicitly does NOT claim PostgreSQL DB row-level security (RLS) |
| Reviewer status | `PENDING` (advisor review and owner signoff pending) |
| Exact next command | `uv run --locked pytest tests/integration/test_p5_t12_auth.py -v` |
