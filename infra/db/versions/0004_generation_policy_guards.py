"""Guard canonical provider evidence, receipt links and frozen policy rows."""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
LOCK TABLE meterproof.source_receipts, meterproof.provider_attempts IN ACCESS EXCLUSIVE MODE;

DO $$
BEGIN
    IF EXISTS (
        WITH links AS (
            SELECT tenant_id, provider_attempt_id, provider_id, provider_account_ref,
                   provider_generation_id
            FROM meterproof.source_receipts
            WHERE provider_attempt_id IS NOT NULL AND provider_generation_id IS NOT NULL
            UNION ALL
            SELECT tenant_id, provider_attempt_id, provider_id, provider_account_ref,
                   provider_generation_id
            FROM meterproof.provider_attempts
            WHERE provider_attempt_id IS NOT NULL AND provider_generation_id IS NOT NULL
        )
        SELECT 1
        FROM links
        GROUP BY provider_id, provider_account_ref, provider_generation_id
        HAVING count(DISTINCT (tenant_id, provider_attempt_id)) > 1
    ) OR EXISTS (
        SELECT 1
        FROM meterproof.source_receipts
        WHERE source_kind = 'PROVIDER' AND provider_generation_id IS NOT NULL
        GROUP BY provider_id, provider_account_ref, provider_generation_id
        HAVING count(*) > 1
    ) THEN
        RAISE EXCEPTION '%',
          '0004 requires one attempt and one PROVIDER receipt per provider generation: resolve conflicting links first';
    END IF;
END;
$$;

CREATE UNIQUE INDEX uq_source_receipt_provider_generation
ON meterproof.source_receipts (provider_id, provider_account_ref, provider_generation_id)
WHERE source_kind = 'PROVIDER';

CREATE FUNCTION meterproof.guard_receipt_generation_link() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.provider_generation_id IS NULL OR NEW.provider_attempt_id IS NULL THEN
        RETURN NEW;
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(
        jsonb_build_array(NEW.provider_id, NEW.provider_account_ref, NEW.provider_generation_id)::text, 0));
    IF EXISTS (
        SELECT 1 FROM (
            SELECT tenant_id, provider_attempt_id, provider_id, provider_account_ref, provider_generation_id
            FROM meterproof.source_receipts
            UNION ALL
            SELECT tenant_id, provider_attempt_id, provider_id, provider_account_ref, provider_generation_id
            FROM meterproof.provider_attempts
        ) AS links
        WHERE links.provider_id = NEW.provider_id
          AND links.provider_account_ref = NEW.provider_account_ref
          AND links.provider_generation_id = NEW.provider_generation_id
          AND links.provider_attempt_id IS NOT NULL
          AND (links.tenant_id, links.provider_attempt_id) <> (NEW.tenant_id, NEW.provider_attempt_id)
    ) THEN
        RAISE EXCEPTION 'PROVIDER_GENERATION_ATTEMPT_CONFLICT' USING ERRCODE = '23505',
            CONSTRAINT = 'ck_receipt_generation_attempt_link';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER trg_source_receipt_generation_link BEFORE INSERT ON meterproof.source_receipts
FOR EACH ROW EXECUTE FUNCTION meterproof.guard_receipt_generation_link();
CREATE TRIGGER trg_attempt_receipt_generation_link BEFORE INSERT ON meterproof.provider_attempts
FOR EACH ROW EXECUTE FUNCTION meterproof.guard_receipt_generation_link();
CREATE TRIGGER trg_price_policies_append_only BEFORE UPDATE OR DELETE ON meterproof.price_policies
FOR EACH ROW EXECUTE FUNCTION meterproof.reject_append_only_mutation();
""")


def downgrade() -> None:
    op.execute("""
DROP TRIGGER trg_price_policies_append_only ON meterproof.price_policies;
DROP TRIGGER trg_attempt_receipt_generation_link ON meterproof.provider_attempts;
DROP TRIGGER trg_source_receipt_generation_link ON meterproof.source_receipts;
DROP FUNCTION meterproof.guard_receipt_generation_link();
DROP INDEX meterproof.uq_source_receipt_provider_generation;
""")
