# Runbook: Logical PostgreSQL Backup & Verified Restore (`SEC-09`)

**Scope Claim Limit:** Covers **logical DB & published report recovery only** (`meterproof` + `meterproof_read_model` + `meterproof_stream` tables, views, triggers, functions, sequences, RLS policies, ACLs, roles, `read_report` JSON byte parity, and pointer history). It does not claim host filesystem or distributed Kafka/Flink checkpoint recovery.

## Backup & Restore Verification Commands (Executed)

1. Run verified disposable backup/restore drill (`tools/meterproof/p6_backup_restore.py`) against a clean `postgres:18.7` target container (`infra/compose/compose.p6-drill.yaml`):
   ```powershell
   .\.venv\Scripts\python.exe -B -m pytest -v tests/integration/test_p6_backup_restore.py
   ```
   (with `METERPROOF_DB_SMOKE=1`).
2. `tools.meterproof.p6_backup_restore` runs `pg_dump --format=custom`, restores into a disposable database, verifies:
   - Schema/table/view/sequence inventory, role attributes (`NOSUPERUSER`, `NOBYPASSRLS`), `meterproof_view_owner` ownership, column/relation/schema/type/function/default ACLs, trigger enabled states (`trg_report_versions_immutable`), and RLS policy presence (`p6_view_owner_tenant_select`).
   - Byte-identical `serialize_published_report` output across populated tenants (`tenant_a` / `tenant_b`), full `pointer_movements` history, `meterproof_read` tenant isolation + `SET ROLE` denial, and writer CAS triggers.
   - Fails closed (`RestoreVerificationError`) on corrupt dumps, dropped RLS policy, disabled triggers, or restored-only column/table ACL drift.

## Operator Recovery Procedure

1. Never restore directly over an unverified live volume; restore into a clean disposable PostgreSQL instance (`compose.p6-drill.yaml`) first and verify zero drift.
2. When backing up a P6.2-enabled cluster where `meterproof_metrics` has already been provisioned (`GRANT USAGE ON SCHEMA meterproof_obs TO meterproof_metrics`), pre-create `CREATE ROLE meterproof_metrics NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;` alongside `ensure_cluster_roles_for_restore` before running `pg_restore --exit-on-error` (or pass `--exclude-schema=meterproof_obs` and re-run `ensure_metrics_role` post-restore).
3. Promote/cutover only after verifying canonical `read_report` SHA-256 parity and re-provisioning ephemeral `meterproof_read` and `meterproof_metrics` login passwords outside dump/logs.

## Executed Evidence

- `WAVE-08A FIX3`: `tests/integration/test_p6_backup_restore.py` (`R03` restored column grant refusal + full ACL/trigger/policy/parity checks passed under `647bf93`; logs under `wave08/fix3/`).
- Live re-run in `WAVE-08B Phase 4` verification suite (see `docs/gates/G6/P6.4_receipt.md`).
