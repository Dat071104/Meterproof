# Core ERD, Schema Inventory, and v1 Field Map

**State: Core schema implemented through Alembic revision `0011`.** Revisions `0001`–`0011` implement the Core schemas (`meterproof`, `meterproof_stream`, `meterproof_read_model`), append-only source/outbox/attempt/version tables, CDC shadow storage (`meterproof_stream.stream_inbox`, `meterproof_stream.stream_candidates`, `meterproof_stream.sink_commit_receipts`, `meterproof_stream.raw_delivery_audit`, `meterproof_stream.stream_dead_letters`), source-cut / replay metadata, CAS `report_pointers` / `pointer_movements`, `meterproof_read_model` tables and read views, least-privilege roles (`meterproof_local`, `meterproof_read`, `meterproof_view_owner`), and tenant Row-Level Security policies (`p6_view_owner_tenant_select`). The conceptual diagram and v1 field map below remain preserved for reference; the exact live tables, views, columns, roles, and RLS policies extracted against PostgreSQL are listed at the bottom of this file.

```mermaid
erDiagram
    REQUEST_INTENTS {
        string tenant_id PK
        string logical_request_id PK
        string origin
        datetime created_at
    }
    PROVIDER_ATTEMPTS {
        string tenant_id PK
        string provider_attempt_id PK
        string logical_request_id FK
        string provider_id
        string provider_account_ref
        string provider_generation_id
        datetime created_at
    }
    SOURCE_RECEIPTS {
        string tenant_id PK
        string source_receipt_id PK
        string source_event_id FK
        string origin
        string source_kind
        string logical_request_id FK
        string provider_attempt_id FK
        string provider_id "server-derived from the API client binding (R-D2)"
        string provider_account_ref "server-derived from the API client binding (R-D2)"
        string provider_generation_id
        datetime occurred_at
        datetime source_committed_at
        datetime first_observed_at
        string outcome
        decimal known_provider_cost_usd
        string provider_amount_evidence_id
        string billing_period_id
        string source_reference
        decimal invoice_amount_usd
        string redaction_status
    }
    PROVIDER_OBSERVATIONS {
        string tenant_id PK
        string source_receipt_id PK
        string provider_id
        string provider_account_ref
        string provider_generation_id
    }
    INVOICE_IMPORTS {
        string tenant_id PK
        string invoice_import_id PK
        string billing_period_id
        string origin
        string export_sha256
        datetime first_observed_at
    }
    PRICE_POLICIES {
        string tenant_id PK
        string price_policy_version PK
        string currency
        decimal unit_price_usd
        string rounding_mode
    }
    OUTBOX_EVENTS {
        string tenant_id PK
        string source_kind PK
        string source_event_id PK
        string aggregate_id
        string event_type
        json payload
        datetime created_at
    }
    RAW_DELIVERY_AUDIT {
        string topic PK
        int partition PK
        int offset PK
        string tenant_id
        string source_kind
        string source_event_id
        datetime delivered_at
    }
    JOB_LEASES {
        string tenant_id PK
        string job_id PK
        string lease_owner
        int fencing_token
        datetime expires_at
    }
    SOURCE_MANIFESTS {
        string tenant_id PK
        string run_id PK
        string origin
        string manifest_sha256
        json app_source_cut
        json external_provider_scope
        json invoice_scope
        json kafka_offset_vector
        string price_policy_version FK
        datetime created_at
    }
    REPLAY_RUNS {
        string tenant_id PK
        string run_id PK
        string manifest_sha256 FK
        string state
        datetime started_at
        datetime completed_at
    }
    BATCH_CANDIDATES {
        string tenant_id PK
        string run_id PK
        string candidate_id PK
        string sql_git_sha
        string output_sha256
    }
    SHADOW_CANDIDATES {
        string tenant_id PK
        string run_id PK
        string candidate_id PK
        string flink_git_sha
        string flink_artifact_sha256
        string output_sha256
    }
    VERIFICATION_DECISIONS {
        string tenant_id PK
        string run_id PK
        string scope PK
        string origin
        string comparison_status
        string business_verdict
        json source_exclusions
        json unresolved_items
        boolean published_eligible
    }
    REPORT_VERSIONS {
        string tenant_id PK
        string report_version_id PK
        string run_id FK
        string source_manifest_sha256
        string origin
        string business_verdict
        datetime published_at
    }
    PUBLICATION_POINTER {
        string tenant_id PK
        string scope PK
        string current_report_version_id FK
        int fencing_token
        datetime updated_at
    }
    AUDIT_LOG {
        string tenant_id PK
        string audit_id PK
        string actor_id
        string action
        string source_event_id
        datetime created_at
    }

    REQUEST_INTENTS ||--o{ PROVIDER_ATTEMPTS : tenant_logical_request
    REQUEST_INTENTS ||--o{ SOURCE_RECEIPTS : optional_logical_request
    PROVIDER_ATTEMPTS ||--o{ SOURCE_RECEIPTS : optional_attempt_link
    OUTBOX_EVENTS ||--o{ SOURCE_RECEIPTS : source_event_identity
    OUTBOX_EVENTS ||--o{ RAW_DELIVERY_AUDIT : transport_redelivery
    INVOICE_IMPORTS ||--o{ OUTBOX_EVENTS : emits_source_events
    SOURCE_RECEIPTS ||--o| PROVIDER_OBSERVATIONS : provider_projection
    PRICE_POLICIES ||--o{ SOURCE_MANIFESTS : pinned_policy
    SOURCE_MANIFESTS ||--o{ REPLAY_RUNS : replay_input
    REPLAY_RUNS ||--o{ BATCH_CANDIDATES : batch_output
    REPLAY_RUNS ||--o{ SHADOW_CANDIDATES : stream_output
    BATCH_CANDIDATES ||--o{ VERIFICATION_DECISIONS : compared_candidate
    SHADOW_CANDIDATES ||--o{ VERIFICATION_DECISIONS : compared_candidate
    VERIFICATION_DECISIONS ||--o{ REPORT_VERSIONS : eligible_version
    REPORT_VERSIONS ||--o{ PUBLICATION_POINTER : current_version
    VERIFICATION_DECISIONS ||--o{ AUDIT_LOG : decision_audit
```

## Planned key constraints and history marks

| Identity / table | Planned key or constraint | Planned history behavior |
|---|---|---|
| `logical_request_id` | Unique/PK `(tenant_id, logical_request_id)` in `request_intents` | Append-only intent history. |
| `provider_attempt_id` | Unique/PK `(tenant_id, provider_attempt_id)` in `provider_attempts` | Append-only; each actual retry is a new attempt. |
| `provider_generation_id` | Partial unique `(provider_id, provider_account_ref, provider_generation_id) WHERE provider_generation_id IS NOT NULL`; each generation maps to at most one attempt | Nullable until observed; observations are append-only. |
| `source_event_id` | PK `(tenant_id, source_kind, source_event_id)` in `outbox_events` | Stable across redelivery; outbox retention/archival policy is not implemented here. |
| `source_receipt_id` | PK/unique `(tenant_id, source_receipt_id)` in `source_receipts` | One ID per persisted observation; append-only. |
| `tenant_id` | Derived from verified auth; leading component of tenant-owned composite keys/FKs | Never sourced from an untrusted payload. |
| `transport_delivery_id` | PK/unique `(topic, partition, offset)` in `raw_delivery_audit` | Append-only transport audit; absent from `source_receipt.v1`. |
| Source/history tables | `source_receipts`, `provider_observations`, `invoice_imports`, `outbox_events`, `price_policies`, `source_manifests`, `replay_runs`, candidates, decisions, `report_versions`, `raw_delivery_audit`, `audit_log` retain immutable history | Planned append-only or insert-only records; concrete retention and migrations belong to implementation gates. |
| Mutable coordination | `job_leases` and `publication_pointer` use explicit lease/fencing or CAS keys | Mutable operational state; pointer moves only through an approved CAS transaction. |

## v1 JSON Schema field → planned column

| Schema | Field | Planned column / path |
|---|---|---|
| `source_receipt.v1` | `schema_version` | `source_receipts.schema_version` |
| `source_receipt.v1` | `source_receipt_id` | `source_receipts.source_receipt_id` (composite PK with tenant) |
| `source_receipt.v1` | `source_event_id` | `source_receipts.source_event_id` → `outbox_events.source_event_id` |
| `source_receipt.v1` | `origin` | `source_receipts.origin` |
| `source_receipt.v1` | `source_kind` | `source_receipts.source_kind` |
| `source_receipt.v1` | `tenant_id` | `source_receipts.tenant_id` (server-derived) |
| `source_receipt.v1` | `logical_request_id` | `source_receipts.logical_request_id` (nullable FK when linked) |
| `source_receipt.v1` | `provider_attempt_id` | `source_receipts.provider_attempt_id` (nullable composite FK) |
| `source_receipt.v1` | `provider_generation_id` | `source_receipts.provider_generation_id` / provider observation link |
| `source_receipt.v1` | `occurred_at` | `source_receipts.occurred_at` |
| `source_receipt.v1` | `source_committed_at` | `source_receipts.source_committed_at` |
| `source_receipt.v1` | `first_observed_at` | `source_receipts.first_observed_at` |
| `source_receipt.v1` | `outcome` | `source_receipts.outcome` |
| `source_receipt.v1` | `known_provider_cost_usd` | `source_receipts.known_provider_cost_usd` |
| `source_receipt.v1` | `provider_amount_evidence_id` | `source_receipts.provider_amount_evidence_id` |
| `source_receipt.v1` | `billing_period_id` | `source_receipts.billing_period_id` |
| `source_receipt.v1` | `source_reference` | `source_receipts.source_reference` |
| `source_receipt.v1` | `redaction_status` | `source_receipts.redaction_status` |
| `source_receipt.v1` | `invoice_amount_usd` | `source_receipts.invoice_amount_usd` |
| `verification_decision.v1` | `schema_version` | `verification_decisions.schema_version` |
| `verification_decision.v1` | `origin` | `verification_decisions.origin` |
| `verification_decision.v1` | `run_id` | `verification_decisions.run_id` |
| `verification_decision.v1` | `manifest_sha256` | `verification_decisions.manifest_sha256` |
| `verification_decision.v1` | `scope` | `verification_decisions.scope` |
| `verification_decision.v1` | `comparison_status` | `verification_decisions.comparison_status` |
| `verification_decision.v1` | `business_verdict` | `verification_decisions.business_verdict` |
| `verification_decision.v1` | `coverage_summary` | `verification_decisions.coverage_summary` |
| `verification_decision.v1` | `source_exclusions` | `verification_decisions.source_exclusions` (JSON/array) |
| `verification_decision.v1` | `affected_business_keys` | `verification_decisions.affected_business_keys` (JSON/array) |
| `verification_decision.v1` | `test_receipts` | `verification_decisions.test_receipts` (JSON/array) |
| `verification_decision.v1` | `unresolved_items` | `verification_decisions.unresolved_items` (JSON/array) |
| `verification_decision.v1` | `policy_version` | `verification_decisions.policy_version` |
| `verification_decision.v1` | `published_eligible` | `verification_decisions.published_eligible` |
| `published_read_report.v1` | `schema_version` | `report_versions.schema_version` |
| `published_read_report.v1` | `report_version_id` | `report_versions.report_version_id` |
| `published_read_report.v1` | `tenant_id` | `report_versions.tenant_id` |
| `published_read_report.v1` | `origin` | `report_versions.origin` |
| `published_read_report.v1` | `source_manifest_sha256` | `report_versions.source_manifest_sha256` |
| `published_read_report.v1` | `published_at` | `report_versions.published_at` |
| `published_read_report.v1` | `billing_period_id` | `report_versions.billing_period_id` |
| `published_read_report.v1` | `business_verdict` | `report_versions.business_verdict` (const VERIFIED) |
| `published_read_report.v1` | `coverage_note` | `report_versions.coverage_note` |
| `published_read_report.v1` | `read_only` | Serialized constant `true` in the read API projection |
| `published_read_report.v1` | `source_refs` | `report_versions.source_refs` (JSON/array) |
| `published_read_report.v1` | `known_provider_spend_usd` | `report_versions.known_provider_spend_usd` |
| `published_read_report.v1` | `customer_charge_usd` | `report_versions.customer_charge_usd` |
| `published_read_report.v1` | `invoice_amount_usd` | `report_versions.invoice_amount_usd` |
| `replay_manifest.v1` | `schema_version` | `source_manifests.schema_version` |
| `replay_manifest.v1` | `run_id` | `source_manifests.run_id` |
| `replay_manifest.v1` | `tenant_id` | `source_manifests.tenant_id` |
| `replay_manifest.v1` | `billing_period_id` | `source_manifests.billing_period_id` |
| `replay_manifest.v1` | `origin` | `source_manifests.origin` |
| `replay_manifest.v1` | `app_source_snapshot_sha256` | `source_manifests.app_source_snapshot_sha256` |
| `replay_manifest.v1` | `app_source_cut.consistent_snapshot_reference` | `source_manifests.app_source_cut.consistent_snapshot_reference` (JSONB path) |
| `replay_manifest.v1` | `app_source_cut.source_event_ids_sha256` | `source_manifests.app_source_cut.source_event_ids_sha256` (JSONB path) |
| `replay_manifest.v1` | `app_source_cut.postgres_lsn` | `source_manifests.app_source_cut.postgres_lsn` (JSONB path) |
| `replay_manifest.v1` | `app_source_cut.snapshot_notes` | `source_manifests.app_source_cut.snapshot_notes` (JSONB path) |
| `replay_manifest.v1` | `external_provider_scope.retrieved_generation_ids` | `source_manifests.external_provider_scope.retrieved_generation_ids` (JSONB path) |
| `replay_manifest.v1` | `external_provider_scope.unknown_attempt_ids` | `source_manifests.external_provider_scope.unknown_attempt_ids` (JSONB path) |
| `replay_manifest.v1` | `external_provider_scope.observation_window` | `source_manifests.external_provider_scope.observation_window` (JSONB path) |
| `replay_manifest.v1` | `external_provider_scope.coverage_note` | `source_manifests.external_provider_scope.coverage_note` (JSONB path) |
| `replay_manifest.v1` | `external_provider_scope.export_sha256` | `source_manifests.external_provider_scope.export_sha256` (JSONB path) |
| `replay_manifest.v1` | `invoice_scope.import_ids` | `source_manifests.invoice_scope.import_ids` (JSONB path) |
| `replay_manifest.v1` | `invoice_scope.period` | `source_manifests.invoice_scope.period` (JSONB path) |
| `replay_manifest.v1` | `invoice_scope.origin` | `source_manifests.invoice_scope.origin` (JSONB path) |
| `replay_manifest.v1` | `invoice_scope.coverage_note` | `source_manifests.invoice_scope.coverage_note` (JSONB path) |
| `replay_manifest.v1` | `invoice_scope.export_sha256` | `source_manifests.invoice_scope.export_sha256` (JSONB path) |
| `replay_manifest.v1` | `source_exclusions` | `source_manifests.source_exclusions` (JSONB/array) |
| `replay_manifest.v1` | `price_policy_version` | `source_manifests.price_policy_version` |
| `replay_manifest.v1` | `money_currency` | `source_manifests.money_currency` |
| `replay_manifest.v1` | `money_rounding_mode` | `source_manifests.money_rounding_mode` |
| `replay_manifest.v1` | `time_zone` | `source_manifests.time_zone` |
| `replay_manifest.v1` | `sql_git_sha` | `source_manifests.sql_git_sha` |
| `replay_manifest.v1` | `flink_git_sha` | `source_manifests.flink_git_sha` |
| `replay_manifest.v1` | `flink_artifact_sha256` | `source_manifests.flink_artifact_sha256` |
| `replay_manifest.v1` | `oracle_fixture_sha256` | `source_manifests.oracle_fixture_sha256` |
| `replay_manifest.v1` | `correction_window_policy` | `source_manifests.correction_window_policy` |
| `replay_manifest.v1` | `kafka_offset_vector[].topic` | `source_manifests.kafka_offset_vector[].topic` (JSONB path) |
| `replay_manifest.v1` | `kafka_offset_vector[].partition` | `source_manifests.kafka_offset_vector[].partition` (JSONB path) |
| `replay_manifest.v1` | `kafka_offset_vector[].offset` | `source_manifests.kafka_offset_vector[].offset` (JSONB path) |
| `replay_manifest.v1` | `flink_completed_checkpoint_id` | `source_manifests.flink_completed_checkpoint_id` |
| `replay_manifest.v1` | `flink_sink_commit_receipt` | `source_manifests.flink_sink_commit_receipt` |
| `replay_manifest.v1` | `previous_publication_id` | `source_manifests.previous_publication_id` |
| `replay_manifest.v1` | `created_at` | `source_manifests.created_at` |

The `invoice_imports` to `outbox_events` relationship is logical write lineage, implemented in Alembic revision `0002` with `outbox_events.invoice_import_id` and a tenant-leading foreign key. No DDL, migrations, indexes or application code were added by this P0.3 design artifact.
# FIX2 revision 0004 guards (no key/FK changes)

Revision 0004 adds the partial UNIQUE index `uq_source_receipt_provider_generation`
on `(provider_id, provider_account_ref, provider_generation_id)` for PROVIDER rows.
Receipt and attempt INSERT triggers serialize by the existing binding/generation
advisory-lock key and reject links to a different tenant/attempt across both tables.
The additional attempt INSERT trigger closes the reverse insertion order; attempt
rows remain append-only and are never backfilled. `price_policies` now reuses
`reject_append_only_mutation()` for UPDATE/DELETE. No primary/foreign key changed.


## P3 implementation mapping (WAVE-05)

Revisions0005-0007 add source_admissions,provider_observation_revisions and the
binding/generation ownership index; publication_executions (fence before
computation),candidate_payloads,coverage_evidence,report_pointers and
pointer_movements. The planned PUBLICATION_POINTER/AUDIT_LOG roles map to
report_pointers/pointer_movements for the implemented Core publication path.
RAW_DELIVERY_AUDIT and SHADOW_CANDIDATES remain planned P4 work.

Replay source membership/anchor metadata is pinned under repeatable read. A sealed
bundle exports raw receipts/outbox,revision links,bindings,invoice/policy rows,
period/correction semantics and versions from that snapshot. Each execution owns
an input schema,output schema and restricted role; publication uses a separate
Core writer. report_versions remains append-only. Its scope key includes origin;
CAS pointer movements increment a counter and append an audit row. See G3/P3.1-
P3.4 receipts for executed bounds; this mapping makes no stream/completeness claim.

## Implemented Database Schema, Role, and Policy Inventory (Alembic 0001–0011)

### Tables and views

- `meterproof.batch_candidates` (BASE TABLE): `tenant_id`, `run_id`, `candidate_id`, `sql_git_sha`, `output_sha256`
- `meterproof.candidate_payloads` (BASE TABLE): `tenant_id`, `run_id`, `candidate_id`, `canonical_payload`, `payload`, `policy_version`
- `meterproof.coverage_evidence` (BASE TABLE): `tenant_id`, `manifest_sha256`, `scope`, `evidence`
- `meterproof.invoice_imports` (BASE TABLE): `tenant_id`, `invoice_import_id`, `billing_period_id`, `origin`, `export_sha256`, `first_observed_at`, `coverage_evidence`
- `meterproof.job_leases` (BASE TABLE): `tenant_id`, `job_id`, `source_kind`, `source_event_id`, `lease_owner`, `fencing_token`, `expires_at`
- `meterproof.outbox_events` (BASE TABLE): `tenant_id`, `source_kind`, `source_event_id`, `aggregate_id`, `invoice_import_id`, `event_type`, `payload`, `payload_sha256`, `status`, `attempt_count`, `available_at`, `created_at`, `processed_at`, `error_class`
- `meterproof.pointer_movements` (BASE TABLE): `movement_id`, `tenant_id`, `scope`, `billing_period_id`, `origin`, `from_report_version_id`, `to_report_version_id`, `pointer_version`, `movement_kind`, `moved_at`
- `meterproof.price_policies` (BASE TABLE): `tenant_id`, `price_policy_version`, `currency`, `unit_price_usd`, `rounding_mode`, `effective_from`
- `meterproof.provider_attempts` (BASE TABLE): `tenant_id`, `provider_attempt_id`, `logical_request_id`, `provider_id`, `provider_account_ref`, `provider_generation_id`, `created_at`
- `meterproof.provider_generation_owners` (BASE TABLE): `provider_id`, `provider_account_ref`, `provider_generation_id`, `tenant_id`, `provider_attempt_id`, `origin`
- `meterproof.provider_observation_revisions` (BASE TABLE): `tenant_id`, `source_receipt_id`, `provider_id`, `provider_account_ref`, `provider_generation_id`, `revision_number`, `first_observed_at`
- `meterproof.provider_observations` (BASE TABLE): `tenant_id`, `source_receipt_id`, `provider_id`, `provider_account_ref`, `provider_generation_id`
- `meterproof.publication_executions` (BASE TABLE): `tenant_id`, `run_id`, `scope`, `billing_period_id`, `origin`, `expected_pointer_version`, `captured_at`
- `meterproof.replay_runs` (BASE TABLE): `tenant_id`, `run_id`, `manifest_sha256`, `state`, `started_at`, `completed_at`
- `meterproof.report_pointers` (BASE TABLE): `tenant_id`, `scope`, `billing_period_id`, `origin`, `current_report_version_id`, `pointer_version`, `movement_kind`
- `meterproof.report_versions` (BASE TABLE): `tenant_id`, `report_version_id`, `run_id`, `scope`, `source_manifest_sha256`, `schema_version`, `origin`, `business_verdict`, `published_at`, `billing_period_id`, `coverage_note`, `source_refs`, `known_provider_spend_usd`, `customer_charge_usd`, `invoice_amount_usd`
- `meterproof.request_intents` (BASE TABLE): `tenant_id`, `logical_request_id`, `origin`, `created_at`
- `meterproof.source_admissions` (BASE TABLE): `tenant_id`, `source_receipt_id`, `admitted_at`, `admission_xid`
- `meterproof.source_manifests` (BASE TABLE): `tenant_id`, `run_id`, `schema_version`, `billing_period_id`, `origin`, `manifest_sha256`, `app_source_snapshot_sha256`, `app_source_cut`, `external_provider_scope`, `invoice_scope`, `source_exclusions`, `price_policy_version`, `money_currency`, `money_rounding_mode`, `time_zone`, `sql_git_sha`, `flink_git_sha`, `flink_artifact_sha256`, `oracle_fixture_sha256`, `correction_window_policy`, `kafka_offset_vector`, `flink_completed_checkpoint_id`, `flink_sink_commit_receipt`, `previous_publication_id`, `created_at`
- `meterproof.source_receipts` (BASE TABLE): `tenant_id`, `source_receipt_id`, `schema_version`, `source_event_id`, `payload_sha256`, `origin`, `source_kind`, `logical_request_id`, `provider_attempt_id`, `provider_generation_id`, `occurred_at`, `source_committed_at`, `first_observed_at`, `outcome`, `known_provider_cost_usd`, `provider_amount_evidence_id`, `billing_period_id`, `source_reference`, `redaction_status`, `invoice_amount_usd`, `provider_id`, `provider_account_ref`
- `meterproof.verification_decisions` (BASE TABLE): `tenant_id`, `run_id`, `scope`, `batch_candidate_id`, `origin`, `manifest_sha256`, `comparison_status`, `business_verdict`, `coverage_summary`, `source_exclusions`, `affected_business_keys`, `test_receipts`, `unresolved_items`, `policy_version`, `published_eligible`
- `meterproof_read_model.incident_summaries` (BASE TABLE): `tenant_id`, `incident_id`, `run_id`, `scope`, `billing_period_id`, `origin`, `source_manifest_sha256`, `comparison_status`, `business_verdict`, `published_eligible`, `non_billing_label`, `approved_for_explorer`, `approved_by`, `approved_at`, `affected_business_keys`, `coverage_reasons`, `diff_digest`, `sanitized_slice`, `redacted_references`, `summary_note`, `created_at`
- `meterproof_read_model.published_scope_summaries` (BASE TABLE): `tenant_id`, `report_version_id`, `run_id`, `scope`, `billing_period_id`, `origin`, `source_manifest_sha256`, `comparison_status`, `business_verdict`, `coverage_passed`, `unresolved_count`, `exclusion_count`, `receipt_count`, `evidence_state`, `profile_disclosure`, `created_at`
- `meterproof_read_model.tenant_demo_settings` (BASE TABLE): `tenant_id`, `public_demo`, `allowed_origins`, `seeded_at`
- `meterproof_read_model.v_approved_incidents` (VIEW): `tenant_id`, `incident_id`, `run_id`, `scope`, `billing_period_id`, `origin`, `source_manifest_sha256`, `comparison_status`, `business_verdict`, `published_eligible`, `non_billing_label`, `approved_by`, `approved_at`, `affected_business_keys`, `coverage_reasons`, `diff_digest`, `sanitized_slice`, `redacted_references`, `summary_note`, `created_at`
- `meterproof_read_model.v_demo_tenants` (VIEW): `tenant_id`, `public_demo`, `allowed_origins`, `seeded_at`
- `meterproof_read_model.v_pointer_movements` (VIEW): `movement_id`, `tenant_id`, `scope`, `billing_period_id`, `origin`, `from_report_version_id`, `to_report_version_id`, `pointer_version`, `movement_kind`, `moved_at`
- `meterproof_read_model.v_published_reports` (VIEW): `tenant_id`, `report_version_id`, `run_id`, `scope`, `source_manifest_sha256`, `origin`, `business_verdict`, `published_at`, `billing_period_id`, `coverage_note`, `source_refs`, `known_provider_spend_usd`, `customer_charge_usd`, `invoice_amount_usd`, `is_current`, `current_pointer_version`, `current_movement_kind`, `previous_report_version_id`
- `meterproof_read_model.v_published_scope_summaries` (VIEW): `tenant_id`, `report_version_id`, `run_id`, `scope`, `billing_period_id`, `origin`, `source_manifest_sha256`, `comparison_status`, `business_verdict`, `coverage_passed`, `unresolved_count`, `exclusion_count`, `receipt_count`, `evidence_state`, `profile_disclosure`, `created_at`
- `meterproof_read_model.v_report_pointers` (VIEW): `tenant_id`, `scope`, `billing_period_id`, `origin`, `current_report_version_id`, `pointer_version`, `movement_kind`
- `meterproof_stream.raw_delivery_audit` (BASE TABLE): `audit_id`, `execution_id`, `read_attempt_id`, `topic`, `partition`, `kafka_offset`, `tenant_id`, `source_kind`, `source_event_id`, `source_receipt_id`, `payload_sha256`, `debezium_op`, `debezium_snapshot`, `debezium_lsn`, `debezium_tx_id`, `debezium_ts_ms`, `in_scope`, `disposition`, `observed_at`
- `meterproof_stream.sink_commit_receipts` (BASE TABLE): `execution_id`, `commit_seq`, `tenant_id`, `descriptor_sha256`, `source_manifest_sha256`, `case_count`, `canonical_digest`, `last_committed_offset_vector`, `finalized_watermark_ms`, `committed_at`, `covering_checkpoint_id`, `completed_checkpoint_id`, `flink_job_id`
- `meterproof_stream.stream_candidates` (BASE TABLE): `execution_id`, `tenant_id`, `origin`, `billing_period_id`, `price_policy_version`, `case_id`, `descriptor_sha256`, `source_manifest_sha256`, `facts`, `candidate_sha256`, `applied_event_count`, `finalized`, `finalized_watermark_ms`, `updated_at`
- `meterproof_stream.stream_dead_letters` (BASE TABLE): `dead_letter_id`, `execution_id`, `read_attempt_id`, `topic`, `partition`, `kafka_offset`, `tenant_id`, `source_kind`, `source_event_id`, `reason_code`, `error_detail`, `raw_record`, `recorded_at`
- `meterproof_stream.stream_inbox` (BASE TABLE): `execution_id`, `tenant_id`, `source_kind`, `source_event_id`, `source_receipt_id`, `payload_sha256`, `first_topic`, `first_partition`, `first_offset`, `committed_at`

### Roles

- Role `meterproof_local` (login=True, bypassrls=True, comment=None)
- Role `meterproof_read` (login=False, bypassrls=False, comment='meterproof:managed_role:p6_read:v1')
- Role `meterproof_view_owner` (login=False, bypassrls=False, comment='meterproof:managed_role:p6_view_owner:v1')

### Row-Level Security policies

- Policy `p6_view_owner_tenant_select` on `meterproof.pointer_movements` (`SELECT` to `meterproof_view_owner`)
- Policy `p6_view_owner_tenant_select` on `meterproof.report_pointers` (`SELECT` to `meterproof_view_owner`)
- Policy `p6_view_owner_tenant_select` on `meterproof.report_versions` (`SELECT` to `meterproof_view_owner`)
- Policy `p6_view_owner_tenant_select` on `meterproof_read_model.incident_summaries` (`SELECT` to `meterproof_view_owner`)
- Policy `p6_view_owner_tenant_select` on `meterproof_read_model.published_scope_summaries` (`SELECT` to `meterproof_view_owner`)
- Policy `p6_view_owner_tenant_select` on `meterproof_read_model.tenant_demo_settings` (`SELECT` to `meterproof_view_owner`)
