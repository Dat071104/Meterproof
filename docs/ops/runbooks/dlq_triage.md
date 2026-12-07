# Runbook: Stream Dead-Letter Queue (DLQ) Triage (`MeterproofDlqArrivalRate`)

**Alert Rule:** `MeterproofDlqArrivalRate` (`infra/observability/prometheus/alerts.yml`)  
**Trigger:** `increase(meterproof_dlq_events_total{reason_code="ALL"}[1m]) > 0` (`for: 0s`)

## Core Rule (Append-Only Audit Trail)

`meterproof_stream.stream_dead_letters` is append-only. **NEVER delete or truncate DLQ rows to silence an alert.** Because the rule evaluates a bounded `[1m]` `increase(...)` over `meterproof_dlq_events_total{reason_code="ALL"}`, the alert automatically resolves once new DLQ arrivals stop without erasing historical evidence.

## Triage Commands (Executed)

1. Inspect aggregate DLQ breakdown via `meterproof_metrics` role:
   ```sql
   SELECT reason_code, row_count FROM meterproof_obs.v_dlq_counts;
   ```
2. As operator admin role only (never `meterproof_read` or `meterproof_metrics`), inspect metadata/reason code on recent entries without printing raw prompts to public reports:
   ```sql
   SELECT dead_letter_id, execution_id, topic, partition, kafka_offset, reason_code, recorded_at
     FROM meterproof_stream.stream_dead_letters
    ORDER BY dead_letter_id DESC LIMIT 20;
   ```

## Recovery Actions

1. Determine `reason_code` (malformed envelope, schema violation, unmapped partition/event).
2. Fix producer/outbox or Kafka topic defect; leave DLQ rows intact.
3. Re-run cut-bounded verification (`p5_execute` / `p6_trace`) and confirm `MeterproofDlqArrivalRate` resolves after the `[1m]` window expires while `count(*)` on `stream_dead_letters` remains unchanged or higher.

## Executed Evidence (WAVE-08B Phase 3 @ `ede634f`)

- Live DLQ arrival drill: `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave08\wave08b\phase3\phase3-drills-summary.json` (`MeterproofDlqArrivalRate` fired with `reason_code="ALL"`, resolved after `[1m]` window expired with `dlq_count_preserved: 2` untouched).
- Causal wrong-expression negative control: `wave08/wave08b/phase3/causal-wrong-expr-control.json` (`passed_negative_control: true`).
