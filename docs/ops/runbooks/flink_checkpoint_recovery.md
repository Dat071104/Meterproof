# Runbook: Flink Checkpoint Age & TaskManager Recovery (`MeterproofFlinkCheckpointAgeHigh`)

**Alert Rule:** `MeterproofFlinkCheckpointAgeHigh` (`infra/observability/prometheus/alerts.yml`)  
**Trigger:** `meterproof_flink_last_checkpoint_age_seconds > 15` for `4s` (emitted **only** when Flink job `state == "RUNNING"`).

## Verification & Triage Commands (Executed)

1. Query Flink JobManager overview and checkpoint stats:
   - `GET http://127.0.0.1:8081/jobs/overview`
   - `GET http://127.0.0.1:8081/jobs/<job_id>/checkpoints`
   - `GET http://127.0.0.1:8081/taskmanagers`
2. Check JDBC sink commit receipts & redelivery counters in `meterproof_stream`:
   - `SELECT sink_commit_count, stream_candidate_count FROM meterproof_obs.v_sink_activity;`
3. Trace affected execution/report version:
   ```powershell
   .\.venv\Scripts\python.exe -B -m tools.meterproof.p6_trace --report-version-id <REPORT_VERSION_ID> --dsn <OPERATOR_DSN>
   ```

## Recovery Actions

1. On TaskManager loss (`SIGKILL` / OOM / container restart), wait for Flink JobManager restart-strategy recovery from retained `METERPROOF_FLINK_CHECKPOINTS_DIR` and verify `/taskmanagers` reports >= 1 active TaskManager.
2. Confirm covering checkpoint completes (`completed_checkpoint_id >= covering_checkpoint_id`) and persisted `meterproof_stream.sink_commit_receipts` canonical digest matches same-cut replay oracle (`EQUAL`).
3. Verify `MeterproofFlinkCheckpointAgeHigh` resolves when checkpoint cadence resumes. Do **not** skip covering checkpoint checks or publish unverified stream output.

## Executed Evidence (WAVE-08B Phase 3 @ `ede634f`)

- Live hold-barrier drill: `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave08\wave08b\phase3\phase3-drills-summary.json` (`MeterproofFlinkCheckpointAgeHigh` fired at `20.88s > 15s`, released hold barrier, resolved).
- 3 T03 TaskManager `SIGKILL` recovery trials (`p6rec-a871ca7143`, `p6rec-f4d88610f7`, `p6rec-534bf203e1`): all recovered same-cut `EQUAL` in `35,465.746 ms`, `40,729.021 ms`, `40,814.328 ms` (`p6-load-results.json`, `n=3 < 20` percentile guard enforced `NOT_MEASURED`).
