"""Protect replay facts and enforce the narrow replay-run lifecycle."""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

IMMUTABLE = ("source_manifests", "batch_candidates", "verification_decisions", "report_versions")
TRUNCATE_ONLY = (
    "replay_runs",
    "source_receipts",
    "provider_observations",
    "price_policies",
    "invoice_imports",
    "outbox_events",
    "request_intents",
    "provider_attempts",
)


def upgrade() -> None:
    op.execute("""
CREATE FUNCTION meterproof.guard_replay_run() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='INSERT' THEN
   IF NEW.state='PENDING' AND NEW.started_at IS NULL AND NEW.completed_at IS NULL THEN RETURN NEW; END IF;
 ELSIF TG_OP='UPDATE' THEN
   IF (NEW.tenant_id,NEW.run_id,NEW.manifest_sha256) IS DISTINCT FROM
      (OLD.tenant_id,OLD.run_id,OLD.manifest_sha256) THEN
      RAISE EXCEPTION 'immutable run identity' USING ERRCODE='55000';
   END IF;
   IF OLD.state='PENDING' AND NEW.state='RUNNING' AND OLD.started_at IS NULL
      AND NEW.started_at IS NOT NULL AND NEW.completed_at IS NULL THEN RETURN NEW; END IF;
   IF OLD.state='RUNNING' AND NEW.state IN ('COMPLETED','FAILED')
      AND NEW.started_at IS NOT DISTINCT FROM OLD.started_at
      AND NEW.completed_at >= NEW.started_at AND OLD.completed_at IS NULL THEN RETURN NEW; END IF;
 END IF;
 RAISE EXCEPTION 'illegal replay run lifecycle transition' USING ERRCODE='55000';
END $$;
CREATE TRIGGER trg_replay_run_lifecycle BEFORE INSERT OR UPDATE OR DELETE ON meterproof.replay_runs
FOR EACH ROW EXECUTE FUNCTION meterproof.guard_replay_run();
""")
    for table in IMMUTABLE:
        op.execute(
            f"CREATE TRIGGER trg_{table}_immutable BEFORE UPDATE OR DELETE ON meterproof.{table} FOR EACH ROW EXECUTE FUNCTION meterproof.reject_append_only_mutation()"
        )
    for table in (*IMMUTABLE, *TRUNCATE_ONLY):
        op.execute(
            f"CREATE TRIGGER trg_p32_{table}_no_truncate BEFORE TRUNCATE ON meterproof.{table} FOR EACH STATEMENT EXECUTE FUNCTION meterproof.reject_append_only_mutation()"
        )


def downgrade() -> None:
    for table in (*IMMUTABLE, *TRUNCATE_ONLY):
        op.execute(f"DROP TRIGGER trg_p32_{table}_no_truncate ON meterproof.{table}")
    for table in IMMUTABLE:
        op.execute(f"DROP TRIGGER trg_{table}_immutable ON meterproof.{table}")
    op.execute(
        "DROP TRIGGER trg_replay_run_lifecycle ON meterproof.replay_runs; DROP FUNCTION meterproof.guard_replay_run();"
    )
