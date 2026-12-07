# Runbook: Ephemeral Database & API Credential Rotation (`SEC-01`, `P6.1`–`P6.3`)

**Rules:** Never commit passwords, tokens, or `openrouter.env` values into repo files, Alembic migrations, logs, or Docker images. Database service roles (`meterproof_read`, `meterproof_metrics`, `meterproof_cdc_reader`, `meterproof_stream_sink`) receive ephemeral runtime passwords provisioned by operator helpers.

## Initial Provisioning vs. Rotation

- **Initial provisioning:** Creates `meterproof_read` / `meterproof_metrics` / `meterproof_cdc_reader` / `meterproof_stream_sink` logins on a freshly migrated cluster (`alembic upgrade head`) and seeds initial bearer client registries.
- **Rotation:** Replaces passwords on already-managed roles (after verifying provenance comment, attributes, memberships, ownership, and ACLs) and replaces bearer token hashes in client registries, **then verifies that old credentials fail** (`OperationalError` for DB passwords; HTTP `401` for bearer tokens) while new credentials succeed.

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
- Confirm old DB passwords fail with `psycopg.OperationalError`, old bearer tokens fail with `401` on both `verification_api` and `ingestion_api`, new bearer tokens succeed (`200`/`201`), and `meterproof_metrics` denies `SELECT` on `meterproof.source_receipts` / `meterproof_read_model.v_published_reports` (`InsufficientPrivilege`).

## Executed Evidence (WAVE-08B Phase 3 @ `ede634f`)

- Ephemeral password rotation for `meterproof_metrics`, `meterproof_read`, `meterproof_cdc_reader`, and `meterproof_stream_sink`: exercised live in `tools.meterproof.p6_phase3_drills` (`wave08/wave08b/phase3/p6-load-results.json`) and `tests/integration/test_p6_observability_live.py::test_p6_metrics_role_least_privilege_and_exporter_read` (`wave08/wave08b/phase3/test-obs-live.log`).
- Secret/leak hygiene checked via `JsonLogFormatter` live logging test (`test_p6_json_logging_live_apis_no_secrets_or_prompts`) and pinned Gitleaks scans (`v8.30.1`).
