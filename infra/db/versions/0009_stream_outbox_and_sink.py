"""Guard outbox immutability and create isolated meterproof_stream sink schema."""

from __future__ import annotations

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


_UPGRADE_SQL = """
CREATE FUNCTION meterproof.guard_outbox_immutability() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'outbox_events is append-only; delete forbidden'
            USING ERRCODE = '55000';
    END IF;
    IF (
        NEW.tenant_id,
        NEW.source_kind,
        NEW.source_event_id,
        NEW.aggregate_id,
        NEW.invoice_import_id,
        NEW.event_type,
        NEW.payload,
        NEW.payload_sha256,
        NEW.created_at
    ) IS DISTINCT FROM (
        OLD.tenant_id,
        OLD.source_kind,
        OLD.source_event_id,
        OLD.aggregate_id,
        OLD.invoice_import_id,
        OLD.event_type,
        OLD.payload,
        OLD.payload_sha256,
        OLD.created_at
    ) THEN
        RAISE EXCEPTION 'outbox_events business identity/payload fields are immutable'
            USING ERRCODE = '55000';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_p4_outbox_immutability
    BEFORE UPDATE OR DELETE ON meterproof.outbox_events
    FOR EACH ROW EXECUTE FUNCTION meterproof.guard_outbox_immutability();

CREATE SCHEMA meterproof_stream;

CREATE TABLE meterproof_stream.raw_delivery_audit (
    audit_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    execution_id text NOT NULL,
    read_attempt_id text NOT NULL,
    topic text NOT NULL,
    partition integer NOT NULL CHECK (partition >= 0),
    kafka_offset bigint NOT NULL CHECK (kafka_offset >= 0),
    tenant_id text NOT NULL,
    source_kind text NOT NULL,
    source_event_id text NOT NULL,
    source_receipt_id text,
    payload_sha256 text NOT NULL,
    debezium_op text,
    debezium_snapshot text,
    debezium_lsn bigint,
    debezium_tx_id bigint,
    debezium_ts_ms bigint,
    in_scope boolean NOT NULL,
    disposition text NOT NULL CHECK (
        disposition IN ('ADMITTED', 'DUPLICATE_DELIVERY', 'OUT_OF_SCOPE', 'REJECTED')
    ),
    observed_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_raw_delivery_audit_attempt_coord
        UNIQUE (execution_id, read_attempt_id, topic, partition, kafka_offset)
);

CREATE TABLE meterproof_stream.stream_dead_letters (
    dead_letter_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    execution_id text NOT NULL,
    read_attempt_id text NOT NULL,
    topic text NOT NULL,
    partition integer NOT NULL CHECK (partition >= 0),
    kafka_offset bigint NOT NULL CHECK (kafka_offset >= 0),
    tenant_id text,
    source_kind text,
    source_event_id text,
    reason_code text NOT NULL,
    error_detail text NOT NULL,
    raw_record jsonb NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE meterproof_stream.stream_inbox (
    execution_id text NOT NULL,
    tenant_id text NOT NULL,
    source_kind text NOT NULL CHECK (source_kind IN ('APP', 'PROVIDER', 'INVOICE')),
    source_event_id text NOT NULL,
    source_receipt_id text NOT NULL,
    payload_sha256 text NOT NULL CHECK (payload_sha256 ~ '^[0-9a-f]{64}$'),
    first_topic text NOT NULL,
    first_partition integer NOT NULL CHECK (first_partition >= 0),
    first_offset bigint NOT NULL CHECK (first_offset >= 0),
    committed_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (execution_id, tenant_id, source_kind, source_event_id)
);

CREATE TABLE meterproof_stream.stream_candidates (
    execution_id text NOT NULL,
    tenant_id text NOT NULL,
    origin text NOT NULL CHECK (origin IN ('PRODUCTION', 'PILOT', 'SANDBOX', 'SYNTHETIC')),
    billing_period_id text NOT NULL,
    price_policy_version text NOT NULL,
    case_id text NOT NULL,
    descriptor_sha256 text NOT NULL CHECK (descriptor_sha256 ~ '^[0-9a-f]{64}$'),
    source_manifest_sha256 text NOT NULL CHECK (source_manifest_sha256 ~ '^[0-9a-f]{64}$'),
    facts jsonb NOT NULL,
    candidate_sha256 text NOT NULL CHECK (candidate_sha256 ~ '^[0-9a-f]{64}$'),
    applied_event_count integer NOT NULL DEFAULT 0 CHECK (applied_event_count >= 0),
    finalized boolean NOT NULL DEFAULT false,
    finalized_watermark_ms bigint,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (execution_id, tenant_id, origin, billing_period_id, price_policy_version, case_id)
);

CREATE FUNCTION meterproof_stream.guard_stream_candidate_monotonicity() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'stream_candidates cannot be deleted'
            USING ERRCODE = '55000';
    END IF;
    IF OLD.finalized THEN
        RAISE EXCEPTION 'finalized stream_candidates row is immutable'
            USING ERRCODE = '55000';
    END IF;
    IF NEW.applied_event_count < OLD.applied_event_count THEN
        RAISE EXCEPTION 'stream_candidates cannot be overwritten by stale partial aggregate'
            USING ERRCODE = '55000';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_stream_candidates_monotonic
    BEFORE UPDATE OR DELETE ON meterproof_stream.stream_candidates
    FOR EACH ROW EXECUTE FUNCTION meterproof_stream.guard_stream_candidate_monotonicity();

CREATE TABLE meterproof_stream.sink_commit_receipts (
    execution_id text NOT NULL,
    commit_seq bigint GENERATED ALWAYS AS IDENTITY,
    tenant_id text NOT NULL,
    descriptor_sha256 text NOT NULL CHECK (descriptor_sha256 ~ '^[0-9a-f]{64}$'),
    source_manifest_sha256 text NOT NULL CHECK (source_manifest_sha256 ~ '^[0-9a-f]{64}$'),
    case_count integer NOT NULL CHECK (case_count >= 0),
    canonical_digest text NOT NULL CHECK (canonical_digest ~ '^[0-9a-f]{64}$'),
    last_committed_offset_vector jsonb NOT NULL,
    finalized_watermark_ms bigint,
    committed_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (execution_id, commit_seq)
);

CREATE TRIGGER trg_raw_delivery_audit_immutable
    BEFORE UPDATE OR DELETE ON meterproof_stream.raw_delivery_audit
    FOR EACH ROW EXECUTE FUNCTION meterproof.reject_append_only_mutation();
CREATE TRIGGER trg_raw_delivery_audit_no_truncate
    BEFORE TRUNCATE ON meterproof_stream.raw_delivery_audit
    FOR EACH STATEMENT EXECUTE FUNCTION meterproof.reject_append_only_mutation();

CREATE TRIGGER trg_stream_dead_letters_immutable
    BEFORE UPDATE OR DELETE ON meterproof_stream.stream_dead_letters
    FOR EACH ROW EXECUTE FUNCTION meterproof.reject_append_only_mutation();
CREATE TRIGGER trg_stream_dead_letters_no_truncate
    BEFORE TRUNCATE ON meterproof_stream.stream_dead_letters
    FOR EACH STATEMENT EXECUTE FUNCTION meterproof.reject_append_only_mutation();

CREATE TRIGGER trg_stream_inbox_immutable
    BEFORE UPDATE OR DELETE ON meterproof_stream.stream_inbox
    FOR EACH ROW EXECUTE FUNCTION meterproof.reject_append_only_mutation();
CREATE TRIGGER trg_stream_inbox_no_truncate
    BEFORE TRUNCATE ON meterproof_stream.stream_inbox
    FOR EACH STATEMENT EXECUTE FUNCTION meterproof.reject_append_only_mutation();

CREATE TRIGGER trg_sink_commit_receipts_immutable
    BEFORE UPDATE OR DELETE ON meterproof_stream.sink_commit_receipts
    FOR EACH ROW EXECUTE FUNCTION meterproof.reject_append_only_mutation();
CREATE TRIGGER trg_sink_commit_receipts_no_truncate
    BEFORE TRUNCATE ON meterproof_stream.sink_commit_receipts
    FOR EACH STATEMENT EXECUTE FUNCTION meterproof.reject_append_only_mutation();
"""


_DOWNGRADE_GUARD = """
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM meterproof_stream.raw_delivery_audit)
       OR EXISTS (SELECT 1 FROM meterproof_stream.stream_dead_letters)
       OR EXISTS (SELECT 1 FROM meterproof_stream.stream_inbox)
       OR EXISTS (SELECT 1 FROM meterproof_stream.stream_candidates)
       OR EXISTS (SELECT 1 FROM meterproof_stream.sink_commit_receipts) THEN
        RAISE EXCEPTION '0009 downgrade would lose meterproof_stream history';
    END IF;
END $$;
"""


_DOWNGRADE_SQL = """
DROP TABLE meterproof_stream.sink_commit_receipts;
DROP TRIGGER trg_stream_candidates_monotonic ON meterproof_stream.stream_candidates;
DROP FUNCTION meterproof_stream.guard_stream_candidate_monotonicity();
DROP TABLE meterproof_stream.stream_candidates;
DROP TABLE meterproof_stream.stream_inbox;
DROP TABLE meterproof_stream.stream_dead_letters;
DROP TABLE meterproof_stream.raw_delivery_audit;
DROP SCHEMA meterproof_stream;
DROP TRIGGER trg_p4_outbox_immutability ON meterproof.outbox_events;
DROP FUNCTION meterproof.guard_outbox_immutability();
"""


def upgrade() -> None:
    op.execute(_UPGRADE_SQL)


def downgrade() -> None:
    op.execute(_DOWNGRADE_GUARD)
    op.execute(_DOWNGRADE_SQL)
