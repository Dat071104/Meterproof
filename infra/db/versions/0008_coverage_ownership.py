"""Retain typed invoice coverage; legacy evidence remains explicitly absent."""

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Stabilize the authoritative union before validation or any data/DDL change.
    op.execute("""
LOCK TABLE meterproof.provider_attempts, meterproof.request_intents,
    meterproof.source_receipts, meterproof.provider_generation_owners
    IN ACCESS EXCLUSIVE MODE;
DO $$
DECLARE binding record;
BEGIN
    FOR binding IN
        SELECT provider_id, provider_account_ref, provider_generation_id FROM (
            SELECT provider_id, provider_account_ref, provider_generation_id
            FROM meterproof.provider_attempts WHERE provider_generation_id IS NOT NULL
            UNION SELECT provider_id, provider_account_ref, provider_generation_id
            FROM meterproof.source_receipts WHERE provider_generation_id IS NOT NULL
            UNION SELECT provider_id, provider_account_ref, provider_generation_id
            FROM meterproof.provider_generation_owners
        ) all_bindings ORDER BY provider_id, provider_account_ref, provider_generation_id
    LOOP
        PERFORM pg_advisory_xact_lock(hashtextextended(jsonb_build_array(
            binding.provider_id, binding.provider_account_ref,
            binding.provider_generation_id)::text, 0));
    END LOOP;
    IF EXISTS (
        WITH evidence AS (
            SELECT a.provider_id, a.provider_account_ref, a.provider_generation_id,
                a.tenant_id, a.provider_attempt_id, r.origin
            FROM meterproof.provider_attempts a JOIN meterproof.request_intents r
                USING (tenant_id, logical_request_id)
            WHERE a.provider_generation_id IS NOT NULL
            UNION ALL
            SELECT provider_id, provider_account_ref, provider_generation_id,
                tenant_id, provider_attempt_id, origin
            FROM meterproof.source_receipts WHERE provider_generation_id IS NOT NULL
            UNION ALL
            SELECT * FROM meterproof.provider_generation_owners
        )
        SELECT 1 FROM evidence
        GROUP BY provider_id, provider_account_ref, provider_generation_id
        HAVING count(DISTINCT tenant_id)>1 OR count(DISTINCT origin)>1
            OR count(DISTINCT provider_attempt_id)>1
    ) THEN
        RAISE EXCEPTION 'CONTRADICTORY_GENERATION_OWNERSHIP';
    END IF;
END $$;
ALTER TABLE meterproof.provider_generation_owners DISABLE TRIGGER trg_generation_owner_writer;
INSERT INTO meterproof.provider_generation_owners AS owners
    (provider_id, provider_account_ref, provider_generation_id,
     tenant_id, provider_attempt_id, origin)
SELECT provider_id, provider_account_ref, provider_generation_id,
    min(tenant_id), min(provider_attempt_id), min(origin)
FROM (
    SELECT a.provider_id, a.provider_account_ref, a.provider_generation_id,
        a.tenant_id, a.provider_attempt_id, r.origin
    FROM meterproof.provider_attempts a JOIN meterproof.request_intents r
        USING (tenant_id, logical_request_id)
    WHERE a.provider_generation_id IS NOT NULL
    UNION ALL
    SELECT provider_id, provider_account_ref, provider_generation_id,
        tenant_id, provider_attempt_id, origin
    FROM meterproof.source_receipts WHERE provider_generation_id IS NOT NULL
) evidence
GROUP BY provider_id, provider_account_ref, provider_generation_id
ON CONFLICT (provider_id, provider_account_ref, provider_generation_id)
DO UPDATE SET provider_attempt_id=coalesce(owners.provider_attempt_id, EXCLUDED.provider_attempt_id);
ALTER TABLE meterproof.provider_generation_owners ENABLE TRIGGER trg_generation_owner_writer;
ALTER TABLE meterproof.invoice_imports ADD COLUMN coverage_evidence jsonb;
""")


def downgrade() -> None:
    # Hold writer exclusion from the evidence check through transactional DDL.
    op.execute("LOCK TABLE meterproof.invoice_imports IN SHARE ROW EXCLUSIVE MODE")
    op.execute("""DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM meterproof.invoice_imports WHERE coverage_evidence IS NOT NULL) THEN
        RAISE EXCEPTION 'refuse loss of invoice coverage evidence';
    END IF;
    END $$;""")
    op.execute("ALTER TABLE meterproof.invoice_imports DROP COLUMN coverage_evidence")
