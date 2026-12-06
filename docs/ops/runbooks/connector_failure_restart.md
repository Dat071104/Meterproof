# Runbook: Debezium Connect Failure & Connector Restart (`MeterproofConnectUnavailable`)

**Alert Rule:** `MeterproofConnectUnavailable` (`infra/observability/prometheus/alerts.yml`)  
**Trigger:** `meterproof_connect_available == 0 or meterproof_connect_task_running == 0` for `4s`

## Verification & Triage Commands (Executed)

1. Inspect connector and task state:
   ```powershell
   Invoke-RestMethod -Uri "http://127.0.0.1:8083/connectors/meterproof-outbox-connector/status"
   ```
2. Check PostgreSQL replication slot status (`pg_replication_slots`) before restarting so `SlotLostError` is not bypassed (`tools.meterproof.p4_cdc.check_cdc_resume`).
3. Confirm Kafka broker log-end offsets and consumer group lag:
   ```powershell
   docker exec meterproof-kafka-1 /opt/kafka/bin/kafka-get-offsets.sh --bootstrap-server kafka:9092 --time latest
   docker exec meterproof-kafka-1 /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server kafka:9092 --describe --group meterproof-p6-lag-drill
   ```

## Recovery Actions

1. Pause/inspect connector error trace (`http://127.0.0.1:8083/connectors/meterproof-outbox-connector/status`) without deleting slot or registry state (`cut-ledger.sqlite3`).
2. After resolving DB/network cause, resume or restart:
   - `PUT http://127.0.0.1:8083/connectors/meterproof-outbox-connector/resume` (if paused), or
   - Re-deploy connector idempotently via `tools.meterproof.p4_setup.deploy_outbox_connector()`.
3. Confirm `meterproof_connect_available == 1`, `meterproof_connect_task_running == 1`, and `MeterproofConnectUnavailable` resolved.

## Executed Evidence (WAVE-08B Phase 3 @ `ede634f`)

- Live pause/resume drill: `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave08\wave08b\phase3\phase3-drills-summary.json` (`MeterproofConnectUnavailable` fired with `value=0`, resumed, and resolved).
- Kafka consumer lag drill: `wave08/wave08b/phase3/kafka-lag-inject.log` & `wave08/wave08b/phase3/kafka-lag-resolve.log` (`MeterproofKafkaConsumerLag` fired on partitions `0`/`1`, sought to latest, and resolved).
