"""Create the P2 core schema and immutable evidence tables."""

from __future__ import annotations

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


_CORE_SCHEMA = """
CREATE TABLE meterproof.request_intents (
    tenant_id text NOT NULL,
    logical_request_id text NOT NULL,
    origin text NOT NULL CHECK (origin IN ('PRODUCTION', 'PILOT', 'SANDBOX', 'SYNTHETIC')),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, logical_request_id)
);

CREATE TABLE meterproof.provider_attempts (
    tenant_id text NOT NULL,
    provider_attempt_id text NOT NULL,
    logical_request_id text NOT NULL,
    provider_id text,
    provider_account_ref text,
    provider_generation_id text,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, provider_attempt_id),
    CONSTRAINT fk_provider_attempts_request
        FOREIGN KEY (tenant_id, logical_request_id)
        REFERENCES meterproof.request_intents (tenant_id, logical_request_id),
    CONSTRAINT ck_provider_attempt_generation_identity
        CHECK (provider_generation_id IS NULL OR (provider_id IS NOT NULL AND provider_account_ref IS NOT NULL))
);
CREATE UNIQUE INDEX uq_provider_attempt_generation
    ON meterproof.provider_attempts (provider_id, provider_account_ref, provider_generation_id)
    WHERE provider_generation_id IS NOT NULL;

CREATE TABLE meterproof.invoice_imports (
    tenant_id text NOT NULL,
    invoice_import_id text NOT NULL,
    billing_period_id text NOT NULL,
    origin text NOT NULL CHECK (origin IN ('PRODUCTION', 'PILOT', 'SANDBOX', 'SYNTHETIC')),
    export_sha256 text NOT NULL CHECK (export_sha256 ~ '^[0-9a-f]{64}$'),
    first_observed_at timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, invoice_import_id)
);

CREATE TABLE meterproof.price_policies (
    tenant_id text NOT NULL,
    price_policy_version text NOT NULL,
    currency text NOT NULL CHECK (currency = 'USD'),
    unit_price_usd numeric(24, 12) NOT NULL CHECK (unit_price_usd >= 0),
    rounding_mode text NOT NULL CHECK (rounding_mode IN ('ROUND_HALF_EVEN', 'ROUND_HALF_UP', 'ROUND_DOWN')),
    effective_from timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, price_policy_version)
);

CREATE TABLE meterproof.outbox_events (
    tenant_id text NOT NULL,
    source_kind text NOT NULL CHECK (source_kind IN ('APP', 'PROVIDER', 'INVOICE')),
    source_event_id text NOT NULL,
    aggregate_id text NOT NULL,
    invoice_import_id text,
    event_type text NOT NULL,
    payload jsonb NOT NULL,
    payload_sha256 text NOT NULL CHECK (payload_sha256 ~ '^[0-9a-f]{64}$'),
    status text NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'LEASED', 'DONE', 'DEAD')),
    attempt_count integer NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    available_at timestamptz NOT NULL DEFAULT now(),
    created_at timestamptz NOT NULL DEFAULT now(),
    processed_at timestamptz,
    error_class text,
    PRIMARY KEY (tenant_id, source_kind, source_event_id),
    CONSTRAINT fk_outbox_invoice_import
        FOREIGN KEY (tenant_id, invoice_import_id)
        REFERENCES meterproof.invoice_imports (tenant_id, invoice_import_id),
    CONSTRAINT ck_outbox_invoice_import_link
        CHECK (
            (source_kind = 'INVOICE' AND invoice_import_id IS NOT NULL)
            OR (source_kind <> 'INVOICE' AND invoice_import_id IS NULL)
        )
);
CREATE INDEX ix_outbox_ready
    ON meterproof.outbox_events (tenant_id, status, available_at, created_at);

CREATE TABLE meterproof.source_receipts (
    tenant_id text NOT NULL,
    source_receipt_id text NOT NULL,
    schema_version text NOT NULL CHECK (schema_version = '1'),
    source_event_id text NOT NULL,
    payload_sha256 text NOT NULL CHECK (payload_sha256 ~ '^[0-9a-f]{64}$'),
    origin text NOT NULL CHECK (origin IN ('PRODUCTION', 'PILOT', 'SANDBOX', 'SYNTHETIC')),
    source_kind text NOT NULL CHECK (source_kind IN ('APP', 'PROVIDER', 'INVOICE')),
    logical_request_id text,
    provider_attempt_id text,
    provider_generation_id text,
    occurred_at timestamptz NOT NULL,
    source_committed_at timestamptz,
    first_observed_at timestamptz NOT NULL,
    outcome text NOT NULL CHECK (outcome IN (
        'REQUEST_INTENT', 'APP_OBSERVED_SUCCESS', 'APP_OBSERVED_FAILURE',
        'UNKNOWN_PROVIDER_OUTCOME', 'PROVIDER_CONFIRMED_BILLED',
        'PROVIDER_CONFIRMED_NOT_BILLED', 'INVOICE_OBSERVED'
    )),
    known_provider_cost_usd numeric(24, 12) CHECK (known_provider_cost_usd >= 0),
    provider_amount_evidence_id text,
    billing_period_id text,
    source_reference text,
    redaction_status text NOT NULL CHECK (redaction_status IN ('SANITIZED', 'RESTRICTED')),
    invoice_amount_usd numeric(24, 12) CHECK (invoice_amount_usd >= 0),
    PRIMARY KEY (tenant_id, source_receipt_id),
    CONSTRAINT uq_source_receipt_generation_link
        UNIQUE (tenant_id, source_receipt_id, provider_generation_id),
    CONSTRAINT uq_source_receipt_event UNIQUE (tenant_id, source_kind, source_event_id),
    CONSTRAINT fk_source_receipt_event
        FOREIGN KEY (tenant_id, source_kind, source_event_id)
        REFERENCES meterproof.outbox_events (tenant_id, source_kind, source_event_id),
    CONSTRAINT fk_source_receipt_request
        FOREIGN KEY (tenant_id, logical_request_id)
        REFERENCES meterproof.request_intents (tenant_id, logical_request_id),
    CONSTRAINT fk_source_receipt_attempt
        FOREIGN KEY (tenant_id, provider_attempt_id)
        REFERENCES meterproof.provider_attempts (tenant_id, provider_attempt_id),
    CONSTRAINT ck_source_receipt_source_outcome
        CHECK (
            (source_kind = 'APP' AND outcome IN (
                'REQUEST_INTENT', 'APP_OBSERVED_SUCCESS', 'APP_OBSERVED_FAILURE', 'UNKNOWN_PROVIDER_OUTCOME'
            )) OR
            (source_kind = 'PROVIDER' AND outcome IN (
                'PROVIDER_CONFIRMED_BILLED', 'PROVIDER_CONFIRMED_NOT_BILLED'
            )) OR
            (source_kind = 'INVOICE' AND outcome = 'INVOICE_OBSERVED')
        ),
    CONSTRAINT ck_source_receipt_app_request
        CHECK (source_kind <> 'APP' OR logical_request_id IS NOT NULL),
    CONSTRAINT ck_source_receipt_app_attempt
        CHECK (source_kind <> 'APP' OR outcome = 'REQUEST_INTENT' OR provider_attempt_id IS NOT NULL),
    CONSTRAINT ck_source_receipt_app_no_provider_amount
        CHECK (source_kind <> 'APP' OR (
            known_provider_cost_usd IS NULL AND provider_amount_evidence_id IS NULL
            AND invoice_amount_usd IS NULL
        )),
    CONSTRAINT ck_source_receipt_provider_link
        CHECK (source_kind <> 'PROVIDER' OR ((logical_request_id IS NULL) = (provider_attempt_id IS NULL))),
    CONSTRAINT ck_source_receipt_provider_amount
        CHECK (source_kind <> 'PROVIDER' OR (
            (outcome = 'PROVIDER_CONFIRMED_BILLED' AND known_provider_cost_usd IS NOT NULL
                AND provider_amount_evidence_id IS NOT NULL AND invoice_amount_usd IS NULL)
            OR (outcome = 'PROVIDER_CONFIRMED_NOT_BILLED' AND known_provider_cost_usd IS NULL
                AND invoice_amount_usd IS NULL)
        )),
    CONSTRAINT ck_source_receipt_invoice_fields
        CHECK (source_kind <> 'INVOICE' OR (
            outcome = 'INVOICE_OBSERVED' AND billing_period_id IS NOT NULL
            AND source_reference IS NOT NULL AND invoice_amount_usd IS NOT NULL
            AND provider_attempt_id IS NULL AND provider_generation_id IS NULL
            AND known_provider_cost_usd IS NULL AND provider_amount_evidence_id IS NULL
        )),
    CONSTRAINT ck_source_receipt_provider_generation
        CHECK (source_kind <> 'PROVIDER' OR provider_generation_id IS NOT NULL)
);
CREATE INDEX ix_source_receipts_tenant_observed
    ON meterproof.source_receipts (tenant_id, first_observed_at, source_kind);

CREATE TABLE meterproof.provider_observations (
    tenant_id text NOT NULL,
    source_receipt_id text NOT NULL,
    provider_id text NOT NULL,
    provider_account_ref text NOT NULL,
    provider_generation_id text NOT NULL,
    PRIMARY KEY (tenant_id, source_receipt_id),
    CONSTRAINT fk_provider_observation_receipt_generation
        FOREIGN KEY (tenant_id, source_receipt_id, provider_generation_id)
        REFERENCES meterproof.source_receipts (tenant_id, source_receipt_id, provider_generation_id)
);
CREATE UNIQUE INDEX uq_provider_observation_generation
    ON meterproof.provider_observations (provider_id, provider_account_ref, provider_generation_id)
    WHERE provider_generation_id IS NOT NULL;

CREATE TABLE meterproof.source_manifests (
    tenant_id text NOT NULL,
    run_id text NOT NULL,
    schema_version text NOT NULL DEFAULT '1' CHECK (schema_version = '1'),
    billing_period_id text NOT NULL,
    origin text NOT NULL CHECK (origin IN ('PRODUCTION', 'PILOT', 'SANDBOX', 'SYNTHETIC')),
    manifest_sha256 text NOT NULL CHECK (manifest_sha256 ~ '^[0-9a-f]{64}$'),
    app_source_snapshot_sha256 text NOT NULL CHECK (app_source_snapshot_sha256 ~ '^[0-9a-f]{64}$'),
    app_source_cut jsonb NOT NULL,
    external_provider_scope jsonb NOT NULL,
    invoice_scope jsonb NOT NULL,
    source_exclusions jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(source_exclusions) = 'array'),
    price_policy_version text NOT NULL,
    money_currency text NOT NULL CHECK (money_currency = 'USD'),
    money_rounding_mode text NOT NULL CHECK (money_rounding_mode = 'ROUND_HALF_EVEN'),
    time_zone text NOT NULL,
    sql_git_sha text NOT NULL,
    flink_git_sha text,
    flink_artifact_sha256 text,
    oracle_fixture_sha256 text,
    correction_window_policy text NOT NULL,
    kafka_offset_vector jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(kafka_offset_vector) = 'array'),
    flink_completed_checkpoint_id text,
    flink_sink_commit_receipt text,
    previous_publication_id text,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, run_id),
    CONSTRAINT uq_source_manifest_digest UNIQUE (tenant_id, manifest_sha256),
    CONSTRAINT fk_source_manifest_policy
        FOREIGN KEY (tenant_id, price_policy_version)
        REFERENCES meterproof.price_policies (tenant_id, price_policy_version)
);

CREATE TABLE meterproof.replay_runs (
    tenant_id text NOT NULL,
    run_id text NOT NULL,
    manifest_sha256 text NOT NULL,
    state text NOT NULL CHECK (state IN ('PENDING', 'RUNNING', 'COMPLETED', 'FAILED')),
    started_at timestamptz,
    completed_at timestamptz,
    PRIMARY KEY (tenant_id, run_id),
    CONSTRAINT fk_replay_run_manifest
        FOREIGN KEY (tenant_id, manifest_sha256)
        REFERENCES meterproof.source_manifests (tenant_id, manifest_sha256),
    CONSTRAINT ck_replay_run_times
        CHECK (completed_at IS NULL OR started_at IS NOT NULL)
);

CREATE TABLE meterproof.batch_candidates (
    tenant_id text NOT NULL,
    run_id text NOT NULL,
    candidate_id text NOT NULL,
    sql_git_sha text NOT NULL,
    output_sha256 text NOT NULL CHECK (output_sha256 ~ '^[0-9a-f]{64}$'),
    PRIMARY KEY (tenant_id, run_id, candidate_id),
    CONSTRAINT fk_batch_candidate_run
        FOREIGN KEY (tenant_id, run_id)
        REFERENCES meterproof.replay_runs (tenant_id, run_id)
);

CREATE TABLE meterproof.verification_decisions (
    tenant_id text NOT NULL,
    run_id text NOT NULL,
    scope text NOT NULL,
    batch_candidate_id text NOT NULL,
    origin text NOT NULL CHECK (origin IN ('PRODUCTION', 'PILOT', 'SANDBOX', 'SYNTHETIC')),
    manifest_sha256 text NOT NULL CHECK (manifest_sha256 ~ '^[0-9a-f]{64}$'),
    comparison_status text NOT NULL CHECK (comparison_status IN ('EQUAL', 'DIFFERENT', 'NOT_COMPARABLE', 'ERROR')),
    business_verdict text NOT NULL CHECK (business_verdict IN ('VERIFIED', 'MISMATCH', 'INCOMPLETE', 'UNDETERMINED')),
    coverage_summary jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(coverage_summary) = 'object'),
    source_exclusions jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(source_exclusions) = 'array'),
    affected_business_keys jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(affected_business_keys) = 'array'),
    test_receipts jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(test_receipts) = 'array'),
    unresolved_items jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(unresolved_items) = 'array'),
    policy_version text NOT NULL,
    published_eligible boolean NOT NULL DEFAULT false,
    PRIMARY KEY (tenant_id, run_id, scope),
    CONSTRAINT fk_verification_decision_candidate
        FOREIGN KEY (tenant_id, run_id, batch_candidate_id)
        REFERENCES meterproof.batch_candidates (tenant_id, run_id, candidate_id),
    CONSTRAINT fk_verification_decision_policy
        FOREIGN KEY (tenant_id, policy_version)
        REFERENCES meterproof.price_policies (tenant_id, price_policy_version),
    CONSTRAINT ck_verification_publishable
        CHECK (NOT published_eligible OR (business_verdict = 'VERIFIED' AND comparison_status = 'EQUAL')),
    CONSTRAINT ck_verification_verified_complete
        CHECK (business_verdict <> 'VERIFIED' OR (
            comparison_status = 'EQUAL' AND unresolved_items = '[]'::jsonb
        ))
);

CREATE TABLE meterproof.report_versions (
    tenant_id text NOT NULL,
    report_version_id text NOT NULL,
    run_id text NOT NULL,
    scope text NOT NULL,
    source_manifest_sha256 text NOT NULL CHECK (source_manifest_sha256 ~ '^[0-9a-f]{64}$'),
    schema_version text NOT NULL DEFAULT '1' CHECK (schema_version = '1'),
    origin text NOT NULL CHECK (origin IN ('PRODUCTION', 'PILOT', 'SANDBOX', 'SYNTHETIC')),
    business_verdict text NOT NULL CHECK (business_verdict = 'VERIFIED'),
    published_at timestamptz NOT NULL,
    billing_period_id text NOT NULL,
    coverage_note text NOT NULL,
    source_refs jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(source_refs) = 'array'),
    known_provider_spend_usd numeric(24, 12) NOT NULL CHECK (known_provider_spend_usd >= 0),
    customer_charge_usd numeric(24, 12) NOT NULL CHECK (customer_charge_usd >= 0),
    invoice_amount_usd numeric(24, 12) CHECK (invoice_amount_usd >= 0),
    PRIMARY KEY (tenant_id, report_version_id),
    CONSTRAINT fk_report_version_run
        FOREIGN KEY (tenant_id, run_id)
        REFERENCES meterproof.replay_runs (tenant_id, run_id),
    CONSTRAINT fk_report_version_manifest
        FOREIGN KEY (tenant_id, source_manifest_sha256)
        REFERENCES meterproof.source_manifests (tenant_id, manifest_sha256),
    CONSTRAINT fk_report_version_decision
        FOREIGN KEY (tenant_id, run_id, scope)
        REFERENCES meterproof.verification_decisions (tenant_id, run_id, scope)
);

CREATE TABLE meterproof.job_leases (
    tenant_id text NOT NULL,
    job_id text NOT NULL,
    source_kind text NOT NULL,
    source_event_id text NOT NULL,
    lease_owner text NOT NULL,
    fencing_token bigint NOT NULL CHECK (fencing_token >= 0),
    expires_at timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, job_id),
    CONSTRAINT uq_job_lease_event UNIQUE (tenant_id, source_kind, source_event_id),
    CONSTRAINT fk_job_lease_outbox_event
        FOREIGN KEY (tenant_id, source_kind, source_event_id)
        REFERENCES meterproof.outbox_events (tenant_id, source_kind, source_event_id)
);
CREATE INDEX ix_job_leases_expiry ON meterproof.job_leases (tenant_id, expires_at);

CREATE FUNCTION meterproof.enforce_provider_generation_attempt_link() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    linked_attempt_id text;
BEGIN
    IF NEW.provider_generation_id IS NULL THEN
        RETURN NEW;
    END IF;

    PERFORM pg_advisory_xact_lock(
        hashtextextended(
            jsonb_build_array(NEW.provider_id, NEW.provider_account_ref, NEW.provider_generation_id)::text,
            0
        )
    );

    IF TG_TABLE_NAME = 'provider_attempts' THEN
        IF EXISTS (
            SELECT 1
            FROM meterproof.provider_observations AS observation
            JOIN meterproof.source_receipts AS receipt
              ON receipt.tenant_id = observation.tenant_id
             AND receipt.source_receipt_id = observation.source_receipt_id
             AND receipt.provider_generation_id = observation.provider_generation_id
            WHERE observation.provider_id = NEW.provider_id
              AND observation.provider_account_ref = NEW.provider_account_ref
              AND observation.provider_generation_id = NEW.provider_generation_id
              AND observation.tenant_id <> NEW.tenant_id
        ) THEN
            RAISE EXCEPTION 'provider generation belongs to another tenant'
                USING ERRCODE = '23505';
        END IF;

        IF EXISTS (
            SELECT 1
            FROM meterproof.provider_observations AS observation
            JOIN meterproof.source_receipts AS receipt
              ON receipt.tenant_id = observation.tenant_id
             AND receipt.source_receipt_id = observation.source_receipt_id
             AND receipt.provider_generation_id = observation.provider_generation_id
            WHERE observation.provider_id = NEW.provider_id
              AND observation.provider_account_ref = NEW.provider_account_ref
              AND observation.provider_generation_id = NEW.provider_generation_id
              AND receipt.provider_attempt_id IS NOT NULL
              AND (receipt.tenant_id, receipt.provider_attempt_id)
                  <> (NEW.tenant_id, NEW.provider_attempt_id)
        ) THEN
            RAISE EXCEPTION 'provider generation already maps to another attempt'
                USING ERRCODE = '23505';
        END IF;
    ELSE
        SELECT receipt.provider_attempt_id
          INTO linked_attempt_id
          FROM meterproof.source_receipts AS receipt
         WHERE receipt.tenant_id = NEW.tenant_id
           AND receipt.source_receipt_id = NEW.source_receipt_id
           AND receipt.provider_generation_id = NEW.provider_generation_id;

        IF EXISTS (
            SELECT 1
              FROM meterproof.provider_attempts AS attempt
             WHERE attempt.provider_id = NEW.provider_id
               AND attempt.provider_account_ref = NEW.provider_account_ref
               AND attempt.provider_generation_id = NEW.provider_generation_id
               AND attempt.tenant_id <> NEW.tenant_id
        ) THEN
            RAISE EXCEPTION 'provider generation belongs to another tenant'
                USING ERRCODE = '23505';
        END IF;

        IF linked_attempt_id IS NOT NULL AND EXISTS (
            SELECT 1
              FROM meterproof.provider_attempts AS attempt
             WHERE attempt.provider_id = NEW.provider_id
               AND attempt.provider_account_ref = NEW.provider_account_ref
               AND attempt.provider_generation_id = NEW.provider_generation_id
               AND (attempt.tenant_id, attempt.provider_attempt_id)
                   <> (NEW.tenant_id, linked_attempt_id)
        ) THEN
            RAISE EXCEPTION 'provider generation already maps to another attempt'
                USING ERRCODE = '23505';
        END IF;
    END IF;

    RETURN NEW;
END;
$$;

CREATE FUNCTION meterproof.reject_append_only_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'table % is append-only', TG_TABLE_NAME USING ERRCODE = '55000';
END;
$$;

CREATE TRIGGER trg_request_intents_append_only
    BEFORE UPDATE OR DELETE ON meterproof.request_intents
    FOR EACH ROW EXECUTE FUNCTION meterproof.reject_append_only_mutation();
CREATE TRIGGER trg_provider_attempts_append_only
    BEFORE UPDATE OR DELETE ON meterproof.provider_attempts
    FOR EACH ROW EXECUTE FUNCTION meterproof.reject_append_only_mutation();
CREATE TRIGGER trg_source_receipts_append_only
    BEFORE UPDATE OR DELETE ON meterproof.source_receipts
    FOR EACH ROW EXECUTE FUNCTION meterproof.reject_append_only_mutation();
CREATE TRIGGER trg_provider_observations_append_only
    BEFORE UPDATE OR DELETE ON meterproof.provider_observations
    FOR EACH ROW EXECUTE FUNCTION meterproof.reject_append_only_mutation();
CREATE TRIGGER trg_invoice_imports_append_only
    BEFORE UPDATE OR DELETE ON meterproof.invoice_imports
    FOR EACH ROW EXECUTE FUNCTION meterproof.reject_append_only_mutation();

CREATE TRIGGER trg_provider_attempt_generation_link
    BEFORE INSERT ON meterproof.provider_attempts
    FOR EACH ROW EXECUTE FUNCTION meterproof.enforce_provider_generation_attempt_link();
CREATE TRIGGER trg_provider_observation_generation_link
    BEFORE INSERT ON meterproof.provider_observations
    FOR EACH ROW EXECUTE FUNCTION meterproof.enforce_provider_generation_attempt_link();

INSERT INTO meterproof.price_policies (
    tenant_id, price_policy_version, currency, unit_price_usd, rounding_mode, effective_from
) VALUES (
    'meterproof-spike-sandbox', 'demo-v1', 'USD', 0.05, 'ROUND_HALF_EVEN', '2026-11-01T00:00:00Z'
);
"""


_DROP_SCHEMA = """
DROP TABLE meterproof.job_leases;
DROP TABLE meterproof.report_versions;
DROP TABLE meterproof.verification_decisions;
DROP TABLE meterproof.batch_candidates;
DROP TABLE meterproof.replay_runs;
DROP TABLE meterproof.source_manifests;
DROP TABLE meterproof.provider_observations;
DROP TABLE meterproof.source_receipts;
DROP TABLE meterproof.outbox_events;
DROP TABLE meterproof.price_policies;
DROP TABLE meterproof.invoice_imports;
DROP TABLE meterproof.provider_attempts;
DROP TABLE meterproof.request_intents;
DROP FUNCTION meterproof.enforce_provider_generation_attempt_link();
DROP FUNCTION meterproof.reject_append_only_mutation();
"""


def upgrade() -> None:
    op.execute(_CORE_SCHEMA)


def downgrade() -> None:
    op.execute(_DROP_SCHEMA)
