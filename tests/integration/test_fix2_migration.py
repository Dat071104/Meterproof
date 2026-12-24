"""F3: populated 0002 must fail with an actionable precheck, without inference."""

import os

import psycopg
import pytest
from test_migration_smoke import DB_DIR, PSYCOPG_DATABASE_URL, require_success, run_alembic

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.getenv("METERPROOF_DB_SMOKE") != "1", reason="local DB opt-in required"),
]


def test_f3_populated_0002_precheck() -> None:
    require_success(run_alembic(DB_DIR, "downgrade", "0001"))
    require_success(run_alembic(DB_DIR, "upgrade", "0002"))
    try:
        with psycopg.connect(PSYCOPG_DATABASE_URL) as connection:
            connection.execute(
                "INSERT INTO meterproof.outbox_events "
                "(tenant_id, source_kind, source_event_id, aggregate_id, event_type, payload, payload_sha256) "
                "VALUES ('f3','PROVIDER','event','event','source.received','{}',%s)",
                ("a" * 64,),
            )
            connection.execute(
                "INSERT INTO meterproof.source_receipts "
                "(tenant_id,source_receipt_id,schema_version,source_event_id,payload_sha256,origin,source_kind,"
                "provider_generation_id,occurred_at,first_observed_at,outcome,redaction_status) "
                "VALUES ('f3','receipt','1','event',%s,'SYNTHETIC','PROVIDER','generation',now(),now(),"
                "'PROVIDER_CONFIRMED_NOT_BILLED','SANITIZED')",
                ("a" * 64,),
            )
        result = run_alembic(DB_DIR, "upgrade", "0003")
        assert result.returncode != 0
        assert (
            "0003 requires no generation receipts: provider binding cannot be inferred"
            in result.stderr
        )
    finally:
        require_success(run_alembic(DB_DIR, "downgrade", "0001"))
        require_success(run_alembic(DB_DIR, "upgrade", "head"))
