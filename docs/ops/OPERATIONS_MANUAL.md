# METERPROOF Operations Manual (P6 Local Demo & On-Demand Shadow Lab)

**Deployment Posture:** `local demo; no public deployment; Flink lab on demand`.  
This manual documents local workstation operation for the METERPROOF Core (`P0`–`P6`) pipeline, isolated local demo (`infra/compose/compose.p6-demo.yaml`), optional observability profile (`--profile obs`), application rollback (`N -> N-1`), logical backup/restore, and safe project-only teardown. It claims no cloud deployment, no public ingress, no 24/7 availability SLA, and no `Lite`/`Atlas` completion.

---

## 1. Topology & Compose Profiles

| Profile / File | Services | Purpose & Network Boundary |
|---|---|---|
| `infra/compose/compose.yaml --profile db` | `postgres` (`postgres:18.7`) | Local Core DB + `meterproof_read_model` RLS views (`127.0.0.1:54329`). |
| `infra/compose/compose.yaml --profile full` | `postgres`, `kafka`, `connect`, `flink-jobmanager`, `flink-taskmanager` | On-demand WAL -> Debezium -> Kafka -> Flink Java shadow lab (`no continuous 24/7 Flink claim`). |
| `infra/compose/compose.yaml --profile obs` | `prometheus` (`prom/prometheus:v3.2.1`), `grafana` (`grafana/grafana:11.5.2`) | Optional operator metrics & alerts scraping pure-Python `tools.meterproof.p6_exporter`. Core profiles run independently when `--profile obs` is omitted. |
| `infra/compose/compose.p6-demo.yaml` | `demo-postgres` (`postgres:18`), `verify-api` (`meterproof/verify-api:<tag>`) + optional `obs` | Isolated local demo on an `internal: true` Docker bridge network (`demo_internal`) with blocked outbound external egress. |

## 2. Building Local `verification_api` Images (`N` / `N-1`)

Build distinct immutable local image tags with `METERPROOF_SERVICE_VERSION` baked into `/healthz` and `/readyz`:

```powershell
docker build -f infra/compose/Dockerfile.verify_api --build-arg METERPROOF_SERVICE_VERSION=0.1.0 -t meterproof/verify-api:0.1.0 .
docker build -f infra/compose/Dockerfile.verify_api --build-arg METERPROOF_SERVICE_VERSION=0.1.1 -t meterproof/verify-api:0.1.1 .
```

Separately from runtime demo verification, build/pull operations require explicitly authorized temporary image/package fetch egress; the demo interval runs strictly on `demo_internal` (`internal: true`, offline runtime).

## 3. Starting, Inspecting, and Rolling Back the Local Demo (`compose.p6-demo.yaml`)

1. Apply Alembic schema `0001`–`0011`, seed a `SYNTHETIC` SQL/dbt admitted report, enable the `public_demo` allowlist via `tools.meterproof.p6_read_model`, provision an ephemeral `meterproof_read` login, and mount read-only bearer token hashes (`METERPROOF_DEMO_CLIENTS_FILE`). Flink/Kafka/Debezium remain stopped (`Flink lab on demand`).
2. Start the isolated stack (`demo-postgres` + `verify-api` on `demo_internal` with `internal: true`):
   - `GET /healthz` and `GET /readyz` report `"status": "ok"` and exact `"release_version"` (`0.1.1` for release `N`).
   - `GET /v1/reports` and `GET /v1/reports/{v1}` return `published_read_report.v1` bytes matching `serialize_published_report`.
   - `GET /ui` and `GET /ui/reports/{v1}` render escaped HTML with strict `Content-Security-Policy` and clear `"SYNTHETIC"` / local-demo disclosure.
3. **Application Rollback (`N -> N-1`):**
   - Switch `METERPROOF_VERIFY_IMAGE_TAG=0.1.0` and `METERPROOF_VERIFY_SERVICE_VERSION=0.1.0` and recreate only `verify-api` (`docker compose ... up -d --no-deps --pull never verify-api`).
   - Verify `/healthz` and `/readyz` switch cleanly to `"release_version": "0.1.0"` while PostgreSQL `report_pointers`, `pointer_movements`, and `/v1/reports` bytes stay bit-for-bit identical.
4. Automated runner: `.\.venv\Scripts\python.exe -B -m tools.meterproof.p6_demo_release` (and live integration test `tests/integration/test_p6_demo_release.py`).

## 4. Operator Observability & Traceability

- Trace any `report_version_id` down to receipts, outbox, Kafka offsets, Debezium `lsn`/`tx_id`, sink commit receipts, and Flink `COMMIT.json`:
  ```powershell
  .\.venv\Scripts\python.exe -B -m tools.meterproof.p6_trace --report-version-id <ID> --dsn <OPERATOR_DSN>
  ```
- Export Prometheus 0.0.4 metrics using least-privilege `meterproof_metrics`:
  ```powershell
  .\.venv\Scripts\python.exe -B -m tools.meterproof.p6_exporter --pg-dsn <METRICS_DSN> --listen-port 9100
  ```
- `meterproof_metrics` reads only `pg_read_all_stats` and `meterproof_obs.*` aggregate views and never accesses `meterproof.source_receipts` or `meterproof_read_model.*`.

## 5. Runbooks & Security Boundaries

| Incident / Operation | Runbook |
|---|---|
| Replication slot WAL pressure / `SlotLostError` | [`docs/ops/runbooks/wal_slot_pressure.md`](runbooks/wal_slot_pressure.md) |
| Debezium Connect pause / Kafka lag | [`docs/ops/runbooks/connector_failure_restart.md`](runbooks/connector_failure_restart.md) |
| Flink checkpoint age / TaskManager recovery | [`docs/ops/runbooks/flink_checkpoint_recovery.md`](runbooks/flink_checkpoint_recovery.md) |
| Stream DLQ arrivals (append-only audit preserved) | [`docs/ops/runbooks/dlq_triage.md`](runbooks/dlq_triage.md) |
| `StalePublication` CAS conflicts | [`docs/ops/runbooks/report_version_conflict.md`](runbooks/report_version_conflict.md) |
| Logical PostgreSQL backup & verified restore | [`docs/ops/runbooks/backup_restore.md`](runbooks/backup_restore.md) |
| Ephemeral DB & API credential rotation | [`docs/ops/runbooks/credential_rotation.md`](runbooks/credential_rotation.md) |
| Project-only Compose teardown & C4 integrity check | [`docs/ops/runbooks/teardown.md`](runbooks/teardown.md) |

## 6. Hard Operational Limits

- **Backup/Restore (`SEC-09`):** `tools.meterproof.p6_backup_restore` proves logical PostgreSQL dump/restore parity (`meterproof`, `meterproof_read_model`, `meterproof_stream`, roles, triggers, RLS, ACLs, `read_report` JSON bytes), not host filesystem or full distributed Flink cluster state recovery.
- **RLS Scope Limit:** PostgreSQL RLS defends `verification_api` against missing/buggy app `WHERE` predicates; it does not defend against compromised `meterproof_read` DBA/arbitrary-SQL credentials.
- **Teardown Safety:** Always scope teardowns to project Compose files/names (`down -v --remove-orphans`). Never touch unrelated containers (e.g., `dataforge-postgres`), never mutate historical `wave06`/`wave07`/`wave07b`, and never run `docker system prune`.

## 7. P6.4 Local-Demo Release Notes (WAVE-08B)

- The verified release remains `local demo; no public deployment; Flink lab on demand`. Release `N` (`verification_api` 0.1.1) and rollback `N-1` (0.1.0) both passed health/readiness checks; report bytes, pointers and movement history remained unchanged. The local-demo lifecycle receipt and logs are in `docs/gates/G6/P6.4_receipt.md` and the external `wave08/wave08b/phase4/demo/` evidence directory.
- Egress was checked with the runtime on an `internal: true` bridge. The API reached its permitted database; a host-controlled listener outside that bridge remained unreachable from the actual release `N` and rollback `N-1` API containers (`connect_ex=101` for both, zero container hits). A host-side positive control confirmed the listener was active. The test found no provider/cloud credentials mounted. This is local network isolation evidence, not a public deployment claim.
- **Base-image CVEs remain open.** The exact P6 and local-demo image digests were scanned with pinned Trivy. The HIGH/CRITICAL findings, per-CVE reachability limits, fixed versions where reported, and residual risks are enumerated in [`docs/security/BASE_IMAGE_CVE_DISPOSITION.md`](../security/BASE_IMAGE_CVE_DISPOSITION.md). No CVE was silently waived; the pins were retained to preserve tested inputs. A future digest update requires the affected regression/release checks to be rerun.
- To repeat the disposable P2 E2E after dropping the read-model/Core schemas, revoke database-level ACLs from `meterproof_read` and `meterproof_view_owner` before applying migration 0011. The migration deliberately refuses to reuse roles with unexpected pre-existing grants. The reset helper implements only that test-fixture cleanup; the migration's refusal behavior remains unchanged.
- The unsigned G6 packet is pending advisor review and owner signoff. No public deployment, gate PASS, owner signoff, push, or merge is included in this release.
