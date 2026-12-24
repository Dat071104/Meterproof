"""Admit append-only provider revisions and server-owned source membership."""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
LOCK TABLE meterproof.source_receipts, meterproof.provider_observations,
    meterproof.provider_attempts IN ACCESS EXCLUSIVE MODE;
DROP INDEX meterproof.uq_source_receipt_provider_generation;
DROP INDEX meterproof.uq_provider_observation_generation;

CREATE TABLE meterproof.source_admissions (
    tenant_id text NOT NULL,
    source_receipt_id text NOT NULL,
    admitted_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    admission_xid xid8 NOT NULL DEFAULT pg_current_xact_id(),
    PRIMARY KEY (tenant_id, source_receipt_id),
    FOREIGN KEY (tenant_id, source_receipt_id)
        REFERENCES meterproof.source_receipts (tenant_id, source_receipt_id)
);
INSERT INTO meterproof.source_admissions (tenant_id, source_receipt_id)
SELECT tenant_id, source_receipt_id FROM meterproof.source_receipts;

CREATE TABLE meterproof.provider_generation_owners (
    provider_id text NOT NULL,
    provider_account_ref text NOT NULL,
    provider_generation_id text NOT NULL,
    tenant_id text NOT NULL,
    provider_attempt_id text,
    origin text NOT NULL,
    PRIMARY KEY (provider_id, provider_account_ref, provider_generation_id)
);
INSERT INTO meterproof.provider_generation_owners
SELECT provider_id, provider_account_ref, provider_generation_id, min(tenant_id),
    min(provider_attempt_id), min(origin)
FROM meterproof.source_receipts WHERE provider_generation_id IS NOT NULL
GROUP BY provider_id, provider_account_ref, provider_generation_id;

CREATE TABLE meterproof.provider_observation_revisions (
    tenant_id text NOT NULL,
    source_receipt_id text NOT NULL,
    provider_id text NOT NULL,
    provider_account_ref text NOT NULL,
    provider_generation_id text NOT NULL,
    revision_number bigint NOT NULL CHECK (revision_number > 0),
    first_observed_at timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, source_receipt_id),
    UNIQUE (provider_id, provider_account_ref, provider_generation_id, revision_number),
    FOREIGN KEY (tenant_id, source_receipt_id)
        REFERENCES meterproof.source_receipts (tenant_id, source_receipt_id)
);
INSERT INTO meterproof.provider_observation_revisions
SELECT tenant_id, source_receipt_id, provider_id, provider_account_ref,
    provider_generation_id, 1, first_observed_at
FROM meterproof.source_receipts WHERE source_kind = 'PROVIDER';

CREATE OR REPLACE FUNCTION meterproof.guard_receipt_generation_link() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE owner_tenant text;
DECLARE receipt_origin text;
BEGIN
    IF NEW.provider_generation_id IS NULL OR NEW.provider_id IS NULL
       OR NEW.provider_account_ref IS NULL THEN RETURN NEW; END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(
        jsonb_build_array(NEW.provider_id, NEW.provider_account_ref,
                         NEW.provider_generation_id)::text, 0));
    IF TG_TABLE_NAME = 'provider_attempts' THEN
        SELECT origin INTO receipt_origin FROM meterproof.request_intents
        WHERE tenant_id=NEW.tenant_id AND logical_request_id=NEW.logical_request_id;
    ELSE
        receipt_origin := NEW.origin;
    END IF;
    INSERT INTO meterproof.provider_generation_owners AS owners
        (provider_id, provider_account_ref, provider_generation_id,
         tenant_id, provider_attempt_id, origin)
    VALUES (NEW.provider_id, NEW.provider_account_ref, NEW.provider_generation_id,
            NEW.tenant_id, NEW.provider_attempt_id, receipt_origin)
    ON CONFLICT (provider_id, provider_account_ref, provider_generation_id)
    DO UPDATE SET provider_attempt_id=coalesce(owners.provider_attempt_id, EXCLUDED.provider_attempt_id)
    WHERE owners.tenant_id=EXCLUDED.tenant_id AND owners.origin=EXCLUDED.origin
      AND (owners.provider_attempt_id IS NULL OR EXCLUDED.provider_attempt_id IS NULL
           OR owners.provider_attempt_id=EXCLUDED.provider_attempt_id)
    RETURNING tenant_id INTO owner_tenant;
    IF owner_tenant IS NULL THEN
        RAISE EXCEPTION 'PROVIDER_GENERATION_ATTEMPT_CONFLICT' USING ERRCODE='23505',
            CONSTRAINT='ck_receipt_generation_attempt_link';
    END IF;
    RETURN NEW;
END;
$$;

CREATE FUNCTION meterproof.admit_source_receipt() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE previous meterproof.provider_observation_revisions%ROWTYPE;
BEGIN
    INSERT INTO meterproof.source_admissions (tenant_id, source_receipt_id)
    VALUES (NEW.tenant_id, NEW.source_receipt_id);
    IF NEW.source_kind <> 'PROVIDER' THEN RETURN NEW; END IF;
    SELECT * INTO previous FROM meterproof.provider_observation_revisions
    WHERE provider_id=NEW.provider_id AND provider_account_ref=NEW.provider_account_ref
      AND provider_generation_id=NEW.provider_generation_id
    ORDER BY revision_number DESC LIMIT 1;
    IF previous.first_observed_at > NEW.first_observed_at THEN
        RAISE EXCEPTION 'REVISION_BACKDATED' USING ERRCODE='23505',
            CONSTRAINT='ck_provider_revision_no_backdating';
    END IF;
    INSERT INTO meterproof.provider_observation_revisions VALUES
        (NEW.tenant_id, NEW.source_receipt_id, NEW.provider_id, NEW.provider_account_ref,
         NEW.provider_generation_id, coalesce(previous.revision_number, 0)+1, NEW.first_observed_at);
    RETURN NEW;
END;
$$;
CREATE TRIGGER trg_admit_source_receipt AFTER INSERT ON meterproof.source_receipts
FOR EACH ROW EXECUTE FUNCTION meterproof.admit_source_receipt();

CREATE FUNCTION meterproof.guard_revision_insert() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF pg_trigger_depth() <> 2 THEN
        RAISE EXCEPTION 'revisions allocated by receipt admission only' USING ERRCODE='55000';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER trg_revision_insert BEFORE INSERT ON meterproof.provider_observation_revisions
FOR EACH ROW EXECUTE FUNCTION meterproof.guard_revision_insert();
CREATE TRIGGER trg_revision_append_only BEFORE UPDATE OR DELETE
ON meterproof.provider_observation_revisions
FOR EACH ROW EXECUTE FUNCTION meterproof.reject_append_only_mutation();
CREATE TRIGGER trg_revision_no_truncate BEFORE TRUNCATE
ON meterproof.provider_observation_revisions
FOR EACH STATEMENT EXECUTE FUNCTION meterproof.reject_append_only_mutation();
CREATE TRIGGER trg_admission_append_only BEFORE UPDATE OR DELETE ON meterproof.source_admissions
FOR EACH ROW EXECUTE FUNCTION meterproof.reject_append_only_mutation();
CREATE TRIGGER trg_admission_no_truncate BEFORE TRUNCATE ON meterproof.source_admissions
FOR EACH STATEMENT EXECUTE FUNCTION meterproof.reject_append_only_mutation();
CREATE FUNCTION meterproof.guard_admission_writer() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF pg_trigger_depth() <> 2 THEN
        RAISE EXCEPTION 'server admission trigger writes only' USING ERRCODE='55000';
    END IF;
    IF TG_TABLE_NAME='source_admissions' THEN
        NEW.admitted_at := clock_timestamp();
        NEW.admission_xid := pg_current_xact_id();
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER trg_server_admission BEFORE INSERT ON meterproof.source_admissions
FOR EACH ROW EXECUTE FUNCTION meterproof.guard_admission_writer();
CREATE TRIGGER trg_generation_owner_writer BEFORE INSERT OR UPDATE OR DELETE
ON meterproof.provider_generation_owners
FOR EACH ROW EXECUTE FUNCTION meterproof.guard_admission_writer();
CREATE TRIGGER trg_generation_owner_no_truncate BEFORE TRUNCATE
ON meterproof.provider_generation_owners
FOR EACH STATEMENT EXECUTE FUNCTION meterproof.reject_append_only_mutation();
""")


def downgrade() -> None:
    # Fail before any DDL/data change if the predecessor cannot represent history.
    op.execute("""
LOCK TABLE meterproof.source_receipts, meterproof.provider_observations,
    meterproof.provider_attempts IN ACCESS EXCLUSIVE MODE;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM meterproof.provider_observation_revisions WHERE revision_number > 1) THEN
        RAISE EXCEPTION '0005 downgrade would lose revision history';
    END IF;
END $$;
DROP TRIGGER trg_admit_source_receipt ON meterproof.source_receipts;
DROP FUNCTION meterproof.admit_source_receipt();
DROP TABLE meterproof.provider_observation_revisions;
DROP FUNCTION meterproof.guard_revision_insert();
DROP TABLE meterproof.source_admissions;
DROP TABLE meterproof.provider_generation_owners;
DROP FUNCTION meterproof.guard_admission_writer();
CREATE UNIQUE INDEX uq_source_receipt_provider_generation
ON meterproof.source_receipts (provider_id, provider_account_ref, provider_generation_id)
WHERE source_kind = 'PROVIDER';
CREATE UNIQUE INDEX uq_provider_observation_generation
ON meterproof.provider_observations (provider_id, provider_account_ref, provider_generation_id)
WHERE provider_generation_id IS NOT NULL;
""")
    # Restore the exact predecessor trigger definition without editing 0004.
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location(
        "predecessor", Path(__file__).with_name("0004_generation_policy_guards.py")
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    statements: list[str] = []

    class Capture:
        @staticmethod
        def execute(statement: str) -> None:
            statements.append(statement)

    module.op = Capture
    module.upgrade()
    predecessor = statements[0].split(
        "CREATE FUNCTION meterproof.guard_receipt_generation_link()", 1
    )[1]
    body = predecessor.split("CREATE TRIGGER trg_source_receipt_generation_link", 1)[0]
    op.execute("CREATE OR REPLACE FUNCTION meterproof.guard_receipt_generation_link()" + body)
