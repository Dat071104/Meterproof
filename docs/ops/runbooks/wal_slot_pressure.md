# Runbook: Replication Slot WAL Pressure & Invalidation (`MeterproofSlotWalPressure`)

**Alert Rule:** `MeterproofSlotWalPressure` (`infra/observability/prometheus/alerts.yml`)  
**Trigger:** `meterproof_pg_replication_slot_retained_wal_bytes > 16777216` (`16 MiB`) for `4s`  
**Hard Bound / Safety Cap:** Temporary disposable drillPostgres uses `max_slot_wal_keep_size=32MB`; production/lab `postgres` never runs without active Debezium Connect lag checks.

## Verification & Triage Commands (Executed)

1. Query live slot state and retained WAL bytes (via least-privilege `meterproof_metrics` or operator DSN):
   ```sql
   SELECT slot_name, active, wal_status,
          pg_wal_lsn_diff(pg_current_wal_lsn(), restart_lsn)::bigint AS retained_bytes
     FROM pg_replication_slots;
   ```
2. Check Debezium Connect task state (`8083`):
   `GET http://127.0.0.1:8083/connectors/meterproof-outbox-connector/status`

## Recovery Actions

- **If slot is `wal_status IN ('reserved', 'extended')` and connector paused/stopped:**
  1. Resume or restart `meterproof-outbox-connector` (`PUT http://127.0.0.1:8083/connectors/meterproof-outbox-connector/resume`).
  2. For bounded slot cleanup drills with `pgoutput`, advance changes with required plugin parameters and checkpoint:
     ```sql
     SELECT count(*) FROM pg_logical_slot_get_binary_changes('meterproof_obs_wal_slot', NULL, NULL, 'proto_version', '1', 'publication_names', 'wal_pad_pub');
     CHECKPOINT;
     ```
  3. Confirm `MeterproofSlotWalPressure` transitions back to resolved.
- **If `wal_status = 'lost'`:**
  1. Do **not** blindly recreate or reset the lost slot; `tools.meterproof.p4_cdc.check_cdc_resume` refuses resume with `SlotLostError`.
  2. Fail closed, run fresh PostgreSQL snapshot / cut reconciliation via `tools.meterproof.p4_setup`, and rebuild stream state before admitting further runs.

## Executed Evidence (WAVE-08B Phase 3 @ `ede634f`)

- Live Prometheus drill: `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave08\wave08b\phase3\phase3-drills-summary.json` (`MeterproofSlotWalPressure` fired at `17,485,792` bytes retained WAL, `max_slot_wal_keep_size=32 MB`, resolved after binary slot consumption + `CHECKPOINT`, then refused resume with `SlotLostError` when forced past `32 MB` with `wal_status='lost'`).
- Security test: `.\.venv\Scripts\python.exe -B -m pytest -v tests/security/test_p6_obs_wal_drills.py` -> `1 passed in 6.91s` (`wave08/wave08b/phase3/test-obs-live.log`).
