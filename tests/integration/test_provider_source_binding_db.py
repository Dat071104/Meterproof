"""P2.2 revision 0003 storage invariants and negative controls."""

from __future__ import annotations

import hashlib
import os
from datetime import UTC, datetime
from uuid import uuid4

import psycopg
import pytest
from psycopg.types.json import Jsonb

DATABASE_URL = os.getenv(
    "METERPROOF_DATABASE_URL",
    "postgresql://meterproof_local:meterproof_local_only@127.0.0.1:54329/meterproof",
).replace("postgresql+psycopg://", "postgresql://", 1)
NOW = datetime(2026, 12, 1, tzinfo=UTC)

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("METERPROOF_DB_SMOKE") != "1",
        reason="set METERPROOF_DB_SMOKE=1 to run against the local Compose database",
    ),
]


def new_id() -> str:
    return uuid4().hex


def insert_outbox(connection: psycopg.Connection, tenant_id: str, event_id: str) -> None:
    digest = hashlib.sha256(event_id.encode("utf-8")).hexdigest()
    connection.execute(
        "INSERT INTO meterproof.outbox_events "
        "(tenant_id, source_kind, source_event_id, aggregate_id, event_type, payload, payload_sha256) "
        "VALUES (%s, 'APP', %s, %s, 'source.received', %s, %s)",
        (tenant_id, event_id, event_id, Jsonb({"source_event_id": event_id}), digest),
    )


def insert_receipt(
    connection: psycopg.Connection,
    *,
    tenant_id: str,
    receipt_id: str,
    event_id: str,
    logical_request_id: str,
    outcome: str,
    provider_attempt_id: str | None = None,
    provider_generation_id: str | None = None,
    provider_id: str | None = None,
    provider_account_ref: str | None = None,
) -> None:
    digest = hashlib.sha256(receipt_id.encode("utf-8")).hexdigest()
    connection.execute(
        "INSERT INTO meterproof.source_receipts "
        "(tenant_id, source_receipt_id, schema_version, source_event_id, payload_sha256, origin, "
        "source_kind, logical_request_id, provider_attempt_id, provider_generation_id, occurred_at, "
        "first_observed_at, outcome, redaction_status, provider_id, provider_account_ref) "
        "VALUES (%s, %s, '1', %s, %s, 'SANDBOX', 'APP', %s, %s, %s, %s, %s, %s, 'SANITIZED', %s, %s)",
        (
            tenant_id,
            receipt_id,
            event_id,
            digest,
            logical_request_id,
            provider_attempt_id,
            provider_generation_id,
            NOW,
            NOW,
            outcome,
            provider_id,
            provider_account_ref,
        ),
    )


def test_revision_adds_nullable_provider_binding_columns_and_checks() -> None:
    with psycopg.connect(DATABASE_URL) as connection:
        columns = connection.execute(
            "SELECT column_name, is_nullable FROM information_schema.columns "
            "WHERE table_schema = 'meterproof' AND table_name = 'source_receipts' "
            "AND column_name IN ('provider_id', 'provider_account_ref')"
        ).fetchall()
        checks = connection.execute(
            "SELECT conname FROM pg_constraint "
            "WHERE conrelid = 'meterproof.source_receipts'::regclass AND contype = 'c'"
        ).fetchall()
    assert set(columns) == {
        ("provider_id", "YES"),
        ("provider_account_ref", "YES"),
    }
    assert {row[0] for row in checks} >= {
        "ck_source_receipt_provider_binding_pair",
        "ck_source_receipt_provider_binding_generation",
    }


def test_provider_binding_columns_must_be_set_as_a_pair() -> None:
    tenant_id = f"p2-binding-{new_id()}"
    logical_request_id, event_id, receipt_id = new_id(), new_id(), new_id()
    with psycopg.connect(DATABASE_URL) as connection:
        with pytest.raises(psycopg.errors.CheckViolation) as excinfo, connection.transaction():
            insert_outbox(connection, tenant_id, event_id)
            connection.execute(
                "INSERT INTO meterproof.request_intents (tenant_id, logical_request_id, origin) "
                "VALUES (%s, %s, 'SANDBOX')",
                (tenant_id, logical_request_id),
            )
            insert_receipt(
                connection,
                tenant_id=tenant_id,
                receipt_id=receipt_id,
                event_id=event_id,
                logical_request_id=logical_request_id,
                outcome="REQUEST_INTENT",
                provider_id="openrouter",
                provider_account_ref=None,
            )
        assert excinfo.value.sqlstate == "23514"
        rows = connection.execute(
            "SELECT count(*) FROM meterproof.source_receipts "
            "WHERE tenant_id = %s AND source_receipt_id = %s",
            (tenant_id, receipt_id),
        ).fetchone()
    assert rows == (0,)


def test_generation_requires_both_provider_binding_fields() -> None:
    tenant_id = f"p2-binding-{new_id()}"
    logical_request_id, attempt_id, generation_id = new_id(), new_id(), new_id()
    event_id, receipt_id = new_id(), new_id()
    with psycopg.connect(DATABASE_URL) as connection:
        with pytest.raises(psycopg.errors.CheckViolation) as excinfo, connection.transaction():
            insert_outbox(connection, tenant_id, event_id)
            connection.execute(
                "INSERT INTO meterproof.request_intents (tenant_id, logical_request_id, origin) "
                "VALUES (%s, %s, 'SANDBOX')",
                (tenant_id, logical_request_id),
            )
            connection.execute(
                "INSERT INTO meterproof.provider_attempts "
                "(tenant_id, provider_attempt_id, logical_request_id) VALUES (%s, %s, %s)",
                (tenant_id, attempt_id, logical_request_id),
            )
            insert_receipt(
                connection,
                tenant_id=tenant_id,
                receipt_id=receipt_id,
                event_id=event_id,
                logical_request_id=logical_request_id,
                outcome="APP_OBSERVED_SUCCESS",
                provider_attempt_id=attempt_id,
                provider_generation_id=generation_id,
            )
        assert excinfo.value.sqlstate == "23514"
        rows = connection.execute(
            "SELECT count(*) FROM meterproof.source_receipts "
            "WHERE tenant_id = %s AND source_receipt_id = %s",
            (tenant_id, receipt_id),
        ).fetchone()
    assert rows == (0,)
