"""Retain typed invoice coverage; legacy evidence remains explicitly absent."""

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE meterproof.invoice_imports ADD COLUMN coverage_evidence jsonb")


def downgrade() -> None:
    op.execute("""DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM meterproof.invoice_imports WHERE coverage_evidence IS NOT NULL) THEN
        RAISE EXCEPTION 'refuse loss of invoice coverage evidence';
    END IF;
    END $$;""")
    op.execute("ALTER TABLE meterproof.invoice_imports DROP COLUMN coverage_evidence")
