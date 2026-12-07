# Runbook: Ephemeral Database & API Credential Rotation (`SEC-01`, `P6.1`–`P6.3`)

**Rules:** Never commit passwords, tokens, or `openrouter.env` values into repo files, Alembic migrations, logs, or Docker images. Database service roles (`meterproof_read`, `meterproof_metrics`, `meterproof_cdc_reader`, `meterproof_stream_sink`) receive ephemeral runtime passwords provisioned by operator helpers.

## Initial Provisioning vs. Rotation

- **Initial provisioning:** Creates `meterproof_read` / `meterproof_metrics` / `meterproof_cdc_reader` / `meterproof_stream_sink` logins on a freshly migrated cluster (`alembic upgrade head`), seeds initial bearer client registries, and confirms the initial credentials authenticate cleanly.
- **Rotation:** Operates on already-provisioned roles and registries:
  1. Confirm the **old** DB password / bearer token is **accepted** before rotation;
  2. Rotate the DB role password (after verifying provenance comment, attributes, memberships, ownership, and ACLs) or replace the SHA-256 token hash in the client registry and reload/restart the API service;
  3. Confirm the **old** credential is **rejected** (`OperationalError` for DB passwords; HTTP `401` for bearer tokens) while the **new** credential is **accepted** (`SELECT` for DB roles; HTTP `200` on `verification_api` and `ingestion_api`).

## Rotation Commands (Executed)

1. Rotate read API DB login (`meterproof_read`) using operator helper:
   ```python
   from tools.meterproof.p6_read_model import provision_ephemeral_read_login
   read_dsn = provision_ephemeral_read_login(admin_dsn, password=new_random_password)
   ```
2. Rotate operator metrics DB login (`meterproof_metrics`) with collision/ACL verification:
   ```python
   from tools.meterproof.p6_exporter import ensure_metrics_role
   metrics_dsn = ensure_metrics_role(admin_dsn, password=new_random_password)
   ```
3. Rotate CDC & sink DB logins via `tools.meterproof.p4_setup.ensure_p4_database_setup(admin_dsn)` with fresh `METERPROOF_CDC_PG_PASSWORD` / `METERPROOF_SINK_PG_PASSWORD`.
4. Rotate HTTP client registries (`METERPROOF_API_CLIENTS_FILE`, `METERPROOF_VERIFICATION_API_CLIENTS_FILE`): store SHA-256 token hashes + explicit scopes only (`scope="read"` vs ingestion); reload/restart `verification_api` / `ingestion_api` processes so old bearer tokens are evicted.

## Verification

- Verify `verification_api` `/readyz` returns `200` and `/healthz` returns `200` with new `METERPROOF_VERIFICATION_DATABASE_URL`, and `ingestion_api` `/healthz` returns `200` (note: `ingestion_api` exposes `/healthz`, not `/readyz`).
- Confirm pre-rotation old credentials are accepted (`SELECT` for DB roles, HTTP `200` on `/v1/reports` and `/v1/source-receipts/{id}`), then after rotation + API reload/restart, old DB passwords fail with `psycopg.OperationalError`, old bearer tokens fail with `401` on both `verification_api` and `ingestion_api`, new DB passwords and new bearer tokens succeed (`200`), and `meterproof_metrics` denies `SELECT` on `meterproof.source_receipts` / `meterproof_read_model.v_published_reports` (`InsufficientPrivilege`).

## Executed Evidence

- Step-level rotation crosswalk (`ROT-DB-READ`, `ROT-DB-METRICS`, `ROT-DB-CDC-SINK`, `ROT-API-VERIFY`, `ROT-API-INGEST`): executed live in `tools/meterproof/p6_runbook_verify.py` (`wave08/wave08b/fix2/phase3/runbooks/credential_rotation.log` & `runbook-crosswalk.json`).
- Secret/leak hygiene checked via `JsonLogFormatter` live logging test (`test_p6_json_logging_live_apis_no_secrets_or_prompts`) and pinned Gitleaks scans (`v8.30.1`).
