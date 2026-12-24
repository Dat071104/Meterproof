# Runbook: Report Version Conflict / StalePublication CAS Triage (`MeterproofReportVersionConflicts`)

**Alert Rule:** `MeterproofReportVersionConflicts` (`infra/observability/prometheus/alerts.yml`)  
**Trigger:** `increase(meterproof_report_version_conflicts_total[1m]) > 0` (`for: 0s`)

## Semantics

`StalePublication` is an expected CAS safety stop when concurrent or stale publishers attempt to move `meterproof.report_pointers` with an outdated `expected_pointer_version` or superseded `report_version_id`. It prevents silent overwrite (`CAS safe publication`).

## Triage Commands (Executed)

1. Check immutable pointer movement history and current report version for the target tenant/scope (`p6_trace`):
   ```powershell
   .\.venv\Scripts\python.exe -B -m tools.meterproof.p6_trace --report-version-id <REPORT_VERSION_ID> --tenant-id <TENANT_ID> --dsn <OPERATOR_DSN>
   ```
2. Query `meterproof.pointer_movements` as operator:
   ```sql
   SELECT movement_id, movement_kind, pointer_version, from_report_version_id, to_report_version_id, moved_at
     FROM meterproof.pointer_movements
    WHERE tenant_id = '<TENANT_ID>' AND scope = '<SCOPE>'
    ORDER BY movement_id DESC;
   ```

## Recovery Actions

1. Inspect `report_version_id` currently pointed to by `meterproof.report_pointers`; confirm `/v1/reports` returns the intended immutable version.
2. If an intentional rollback/republish is needed, use `core.publication.publisher.rollback` or `publish` with the fresh `expected_pointer_version`; never bypass CAS triggers.
3. Confirm `MeterproofReportVersionConflicts` clears after `[1m]` without deleting conflict counter state or `pointer_movements` rows.

## Executed Evidence (WAVE-08B Phase 3 @ `ede634f`)

- Live CAS conflict drill: `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave08\wave08b\phase3\phase3-drills-summary.json` (caught real `StalePublication` exception on `publish(...)` for `scope="P6-LOAD"`, `MeterproofReportVersionConflicts` fired at `1.034` and resolved after `[1m]`).
- Full join-graph trace sample: `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave08\wave08b\phase3\p6-trace-sample.json` (`report_version_id="cae0fb1eb22c4b50b3fe039275295fad"`, `debezium_lsn="35002160"`, `debezium_tx_id="901"`).
