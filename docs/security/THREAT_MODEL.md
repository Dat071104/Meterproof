# METERPROOF Threat Model (STRIDE per Trust Boundary)

**Scope:** Local Core P6 system (`verification_api`, `ingestion_api`, PostgreSQL `0011` read model & RLS, local CDC/stream lab, and private operator runners). No public cloud deployment is authorized.

## Trust Boundaries

1. **Public / Consumer Read Boundary (`services/verification_api`, `/v1`, `/ui`):**
   - Connects strictly as `meterproof_read` (`SET LOCAL TRANSACTION READ ONLY`) over security-barrier owner-context views in `meterproof_read_model`.
   - Authenticates private readers via isolated `METERPROOF_VERIFICATION_API_CLIENTS_FILE` (`scope="read"`) or binds anonymous demo requests strictly to one runner-configured `METERPROOF_PUBLIC_DEMO_TENANT` (`public_demo=true`, `SYNTHETIC`-only).
2. **Private Ingestion Boundary (`services/ingestion_api`, `guarded_import_local_invoice_csv`):**
   - Authenticated via `METERPROOF_API_CLIENTS_FILE`; derives `tenant_id` and `provider_binding` server-side.
   - Enforces request byte bounds (including chunked streaming), JSON nesting depth, control-character rejection, rate limits, and guarded local CSV validation before Core persistence.
3. **CDC & Stream Lab Boundary (`postgres` WAL, Debezium Connect, Kafka, Flink, `meterproof_stream`):**
   - Least-privilege `meterproof_cdc_reader` (SELECT on `meterproof.outbox_events` + `REPLICATION`) and `meterproof_stream_sink` (`meterproof_stream` only; zero Core table grants).
   - Replication-slot WAL retention can fill disk if connector is paused (`max_slot_wal_keep_size` is checkpoint-dependent, not a hard disk cap).
4. **Operator / Runner Boundary (`tools/meterproof/p6_*.py`, backups, client registries):**
   - Holds admin/migration credentials (`meterproof_local`), provisions ephemeral `meterproof_read` passwords outside migrations/logs, runs `pg_dump`/restore, and populates sanitized `meterproof_read_model` projections.

## STRIDE Analysis

| Boundary | Category | Threat | Mitigation & Residual Limit |
|---|---|---|---|
| Public Read | **Spoofing** | Caller supplies `?tenant_id=other` or invalid bearer token hoping to fall back to `public_demo`. | Bearer tokens checked only against `METERPROOF_VERIFICATION_API_CLIENTS_FILE`; invalid/missing-match `Authorization` returns `401` and never downgrades to anonymous; anonymous binds strictly to `METERPROOF_PUBLIC_DEMO_TENANT` + `public_demo=true` + `SYNTHETIC`. |
| Public Read | **Tampering** | Mutating reports, pointers, or importing files via HTTP `POST`/`PUT`/`PATCH`/`DELETE`. | Middleware returns `405` (`Allow: GET`) for every non-GET method; `meterproof_read` has zero write grants and `SET LOCAL TRANSACTION READ ONLY`. |
| Public Read | **Information Disclosure** | Cross-tenant read via missing `WHERE` predicate, XSS in HTML UI, or unapproved diagnostic/raw payload leak. | Owner-context security-barrier views (`meterproof_view_owner`) + PostgreSQL `SELECT` RLS keyed on transaction-local `set_config('meterproof.tenant_id', ..., true)` (fail-closed on unset/empty); `html.escape` + strict `Content-Security-Policy`; unapproved incidents excluded by `v_approved_incidents`. **RLS Limit:** protects against missing app predicates, not stolen `meterproof_read` DB credentials with arbitrary SQL access. |
| Public Read | **Denial of Service** | Oversized query/body or request flood on read API. | `METERPROOF_VERIFICATION_MAX_REQUEST_BYTES` (`413`) and per-client `SlidingWindowRateLimiter` (`429` + `Retry-After`). |
| Private Ingestion | **Tampering / Elevation** | Spoofed `tenant_id`, read-token reuse on write API, or CSV formula injection (`=`, `+`, `-`, `@`) / path traversal. | `403` on body tenant mismatch; `ingestion_api` ignores `verification_api` registry (`401`); `guarded_import_local_invoice_csv` rejects path traversal, BOM/bad encoding, size/row limits, and formula cells (with leading whitespace/control variants) before calling frozen adapter without rewriting source facts. |
| Private Ingestion | **Information Disclosure** | Caller submits provider management keys (`sk-or-v1-...`) or logs leak secrets. | Schema `additionalProperties: false` + endpoint scan reject key fields (`422`); conflict/error logs record only hashes/lengths/error classes; `openrouter.env` remains external and unread. |
| Private Ingestion | **Denial of Service** | Unbounded streamed JSON, deeply nested JSON, or burst traffic. | `read_bounded_body` bounds streaming chunks (`413`), iterative depth checker (`422`), and `IngestionRateLimiter` (`429`). |
| CDC / Stream Lab | **Denial of Service** | Stopped Debezium connector retains WAL segments until disk exhaustion. | Bounded disposable WAL drill (`max_slot_wal_keep_size=32MB`, `<=128 MiB / 120s` cap), `SlotLostError` resume refusal (`wal_status='lost'`), `MeterproofSlotWalPressure` live Prometheus alert firing/resolution, and operator runbook (`docs/ops/runbooks/wal_slot_pressure.md`; executed in WAVE-08B Phase 3). |
| Operator / Backup | **Repudiation / Corruption** | Corrupted backup or restored DB missing RLS/grants/views silently passes recovery. | Restore verifier checks role attributes, view ownership, RLS policies, canonical `read_report` bytes, pointer history, manifests, and `meterproof_read` query controls (negative control fails on omitted RLS/corrupted dump). |
