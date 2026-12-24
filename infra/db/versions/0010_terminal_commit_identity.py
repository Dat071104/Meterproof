"""Durable identity for recoverable stream terminal receipts; legacy rows remain unchanged."""

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    ALTER TABLE meterproof_stream.sink_commit_receipts
      ADD COLUMN covering_checkpoint_id bigint,
      ADD COLUMN completed_checkpoint_id bigint,
      ADD COLUMN flink_job_id text,
      ADD CONSTRAINT ck_terminal_coordinates CHECK (
        (covering_checkpoint_id IS NULL AND completed_checkpoint_id IS NULL AND flink_job_id IS NULL)
        OR (covering_checkpoint_id IS NOT NULL AND completed_checkpoint_id IS NOT NULL
            AND covering_checkpoint_id > 0 AND completed_checkpoint_id >= covering_checkpoint_id
            AND flink_job_id IS NOT NULL));
    CREATE UNIQUE INDEX uq_stream_terminal_identity ON meterproof_stream.sink_commit_receipts
      (execution_id, descriptor_sha256, covering_checkpoint_id)
      WHERE covering_checkpoint_id IS NOT NULL;
    """)


def downgrade():
    op.execute("""
    DO $$ BEGIN
      IF EXISTS (SELECT 1 FROM meterproof_stream.sink_commit_receipts WHERE covering_checkpoint_id IS NOT NULL)
      THEN RAISE EXCEPTION '0010 downgrade would lose terminal recovery identity'; END IF;
    END $$;
    DROP INDEX meterproof_stream.uq_stream_terminal_identity;
    ALTER TABLE meterproof_stream.sink_commit_receipts DROP CONSTRAINT ck_terminal_coordinates,
      DROP COLUMN covering_checkpoint_id, DROP COLUMN completed_checkpoint_id, DROP COLUMN flink_job_id;
    """)
