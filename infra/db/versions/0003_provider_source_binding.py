"""Persist the verified API-client provider binding with each source receipt."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT EXISTS (SELECT 1 FROM meterproof.source_receipts "
                "WHERE provider_generation_id IS NOT NULL)"
            )
        )
        .scalar()
    ):
        raise RuntimeError(
            "0003 requires no generation receipts: provider binding cannot be inferred"
        )
    op.add_column(
        "source_receipts",
        sa.Column("provider_id", sa.Text(), nullable=True),
        schema="meterproof",
    )
    op.add_column(
        "source_receipts",
        sa.Column("provider_account_ref", sa.Text(), nullable=True),
        schema="meterproof",
    )
    op.create_check_constraint(
        "ck_source_receipt_provider_binding_pair",
        "source_receipts",
        "(provider_id IS NULL) = (provider_account_ref IS NULL)",
        schema="meterproof",
    )
    op.create_check_constraint(
        "ck_source_receipt_provider_binding_generation",
        "source_receipts",
        "provider_generation_id IS NULL OR "
        "(provider_id IS NOT NULL AND provider_account_ref IS NOT NULL)",
        schema="meterproof",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_source_receipt_provider_binding_generation",
        "source_receipts",
        schema="meterproof",
        type_="check",
    )
    op.drop_constraint(
        "ck_source_receipt_provider_binding_pair",
        "source_receipts",
        schema="meterproof",
        type_="check",
    )
    op.drop_column("source_receipts", "provider_account_ref", schema="meterproof")
    op.drop_column("source_receipts", "provider_id", schema="meterproof")
