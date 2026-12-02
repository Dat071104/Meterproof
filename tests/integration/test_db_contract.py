"""Database contracts exercised against the opt-in local Compose database."""

from __future__ import annotations

import hashlib
import os
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import psycopg
import pytest
from psycopg.types.json import Jsonb

DATABASE_URL = os.getenv(
    "METERPROOF_DATABASE_URL",
    "postgresql://meterproof_local:meterproof_local_only@127.0.0.1:54329/meterproof",
).replace("postgresql+psycopg://", "postgresql://", 1)
NOW = datetime(2026, 11, 22, 0, 0, tzinfo=UTC)
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("METERPROOF_DB_SMOKE") != "1",
        reason="set METERPROOF_DB_SMOKE=1 to run against the local Compose database",
    ),
]


def token() -> str:
    return uuid4().hex


def payload_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def insert_request_intent(connection: psycopg.Connection, tenant_id: str, logical_id: str) -> None:
    connection.execute(
        "INSERT INTO meterproof.request_intents (tenant_id, logical_request_id, origin) "
        "VALUES (%s, %s, 'SYNTHETIC')",
        (tenant_id, logical_id),
    )


def insert_outbox_event(
    connection: psycopg.Connection,
    tenant_id: str,
    source_kind: str,
    event_id: str,
    digest: str,
    *,
    invoice_import_id: str | None = None,
    conflict_safe: bool = False,
) -> None:
    conflict_clause = (
        " ON CONFLICT (tenant_id, source_kind, source_event_id) DO NOTHING" if conflict_safe else ""
    )
    connection.execute(
        "INSERT INTO meterproof.outbox_events "
        "(tenant_id, source_kind, source_event_id, aggregate_id, invoice_import_id, event_type, "
        "payload, payload_sha256) "
        "VALUES (%s, %s, %s, %s, %s, 'source.received', %s, %s)" + conflict_clause,
        (
            tenant_id,
            source_kind,
            event_id,
            event_id,
            invoice_import_id,
            Jsonb({"source_event_id": event_id}),
            digest,
        ),
    )


def insert_receipt(
    connection: psycopg.Connection,
    tenant_id: str,
    receipt_id: str,
    event_id: str,
    digest: str,
    *,
    source_kind: str = "APP",
    outcome: str = "REQUEST_INTENT",
    logical_id: str | None = None,
    attempt_id: str | None = None,
    generation_id: str | None = None,
    billing_period_id: str | None = None,
    source_reference: str | None = None,
    invoice_amount: Decimal | None = None,
    provider_id: str | None = None,
    provider_account_ref: str | None = None,
) -> None:
    if generation_id is not None and provider_id is None and provider_account_ref is None:
        provider_id, provider_account_ref = "provider-test", "account-test"
    connection.execute(
        "INSERT INTO meterproof.source_receipts "
        "(tenant_id, source_receipt_id, schema_version, source_event_id, payload_sha256, origin, "
        "source_kind, logical_request_id, provider_attempt_id, provider_generation_id, occurred_at, "
        "first_observed_at, outcome, billing_period_id, source_reference, redaction_status, "
        "invoice_amount_usd, provider_id, provider_account_ref) "
        "VALUES (%s, %s, '1', %s, %s, 'SYNTHETIC', %s, %s, %s, %s, %s, %s, %s, %s, %s, "
        "'SANITIZED', %s, %s, %s)",
        (
            tenant_id,
            receipt_id,
            event_id,
            digest,
            source_kind,
            logical_id,
            attempt_id,
            generation_id,
            NOW,
            NOW,
            outcome,
            billing_period_id,
            source_reference,
            invoice_amount,
            provider_id,
            provider_account_ref,
        ),
    )


def test_distinct_retries_are_retained() -> None:
    tenant_id, logical_id = f"test-{token()}", token()
    attempts = (token(), token())
    with psycopg.connect(DATABASE_URL) as connection:
        insert_request_intent(connection, tenant_id, logical_id)
        for attempt_id in attempts:
            connection.execute(
                "INSERT INTO meterproof.provider_attempts "
                "(tenant_id, provider_attempt_id, logical_request_id) VALUES (%s, %s, %s)",
                (tenant_id, attempt_id, logical_id),
            )
        rows = connection.execute(
            "SELECT provider_attempt_id FROM meterproof.provider_attempts "
            "WHERE tenant_id = %s AND logical_request_id = %s ORDER BY provider_attempt_id",
            (tenant_id, logical_id),
        ).fetchall()
    assert {row[0] for row in rows} == set(attempts)


def insert_provider_attempt(
    connection: psycopg.Connection,
    tenant_id: str,
    logical_id: str,
    attempt_id: str,
    generation_id: str | None,
) -> None:
    connection.execute(
        "INSERT INTO meterproof.provider_attempts "
        "(tenant_id, provider_attempt_id, logical_request_id, provider_id, "
        "provider_account_ref, provider_generation_id) VALUES (%s, %s, %s, %s, %s, %s)",
        (tenant_id, attempt_id, logical_id, "provider-test", "account-test", generation_id),
    )


def insert_provider_receipt(
    connection: psycopg.Connection,
    tenant_id: str,
    logical_id: str | None,
    attempt_id: str | None,
    generation_id: str,
) -> str:
    event_id, receipt_id = token(), token()
    digest = payload_hash("provider receipt")
    insert_outbox_event(connection, tenant_id, "PROVIDER", event_id, digest)
    insert_receipt(
        connection,
        tenant_id,
        receipt_id,
        event_id,
        digest,
        source_kind="PROVIDER",
        outcome="PROVIDER_CONFIRMED_NOT_BILLED",
        logical_id=logical_id,
        attempt_id=attempt_id,
        generation_id=generation_id,
    )
    return receipt_id


def insert_provider_observation(
    connection: psycopg.Connection,
    tenant_id: str,
    receipt_id: str,
    generation_id: str,
) -> None:
    connection.execute(
        "INSERT INTO meterproof.provider_observations "
        "(tenant_id, source_receipt_id, provider_id, provider_account_ref, provider_generation_id) "
        "VALUES (%s, %s, 'provider-test', 'account-test', %s)",
        (tenant_id, receipt_id, generation_id),
    )


def test_duplicate_delivery_resolves_to_one_canonical_receipt() -> None:
    tenant_id, logical_id, event_id = f"test-{token()}", token(), token()
    digest = payload_hash("canonical receipt v1")
    receipt_id = token()
    with psycopg.connect(DATABASE_URL) as connection:
        insert_request_intent(connection, tenant_id, logical_id)
        insert_outbox_event(connection, tenant_id, "APP", event_id, digest)
        insert_receipt(connection, tenant_id, receipt_id, event_id, digest, logical_id=logical_id)

        insert_outbox_event(connection, tenant_id, "APP", event_id, digest, conflict_safe=True)
        stored_digest_row = connection.execute(
            "SELECT payload_sha256 FROM meterproof.outbox_events "
            "WHERE tenant_id = %s AND source_kind = 'APP' AND source_event_id = %s",
            (tenant_id, event_id),
        ).fetchone()
        assert stored_digest_row is not None
        stored_digest = stored_digest_row[0]
        stored_receipt_id_row = connection.execute(
            "SELECT source_receipt_id FROM meterproof.source_receipts "
            "WHERE tenant_id = %s AND source_kind = 'APP' AND source_event_id = %s",
            (tenant_id, event_id),
        ).fetchone()
        assert stored_receipt_id_row is not None
        stored_receipt_id = stored_receipt_id_row[0]
        counts = connection.execute(
            "SELECT (SELECT count(*) FROM meterproof.outbox_events WHERE tenant_id = %s), "
            "(SELECT count(*) FROM meterproof.source_receipts WHERE tenant_id = %s)",
            (tenant_id, tenant_id),
        ).fetchone()
    assert stored_digest == digest
    assert stored_receipt_id == receipt_id
    assert counts == (1, 1)


def test_changed_content_duplicate_is_rejected_without_new_rows() -> None:
    tenant_id, logical_id, event_id = f"test-{token()}", token(), token()
    digest = payload_hash("canonical receipt v1")
    changed_digest = payload_hash("same event identity, different content")
    with psycopg.connect(DATABASE_URL) as connection:
        insert_request_intent(connection, tenant_id, logical_id)
        insert_outbox_event(connection, tenant_id, "APP", event_id, digest)
        insert_receipt(connection, tenant_id, token(), event_id, digest, logical_id=logical_id)
        with pytest.raises(psycopg.errors.UniqueViolation), connection.transaction():
            insert_outbox_event(connection, tenant_id, "APP", event_id, changed_digest)
        stored_digest_row = connection.execute(
            "SELECT payload_sha256 FROM meterproof.outbox_events "
            "WHERE tenant_id = %s AND source_kind = 'APP' AND source_event_id = %s",
            (tenant_id, event_id),
        ).fetchone()
        assert stored_digest_row is not None
        stored_digest = stored_digest_row[0]
        counts = connection.execute(
            "SELECT (SELECT count(*) FROM meterproof.outbox_events WHERE tenant_id = %s), "
            "(SELECT count(*) FROM meterproof.source_receipts WHERE tenant_id = %s)",
            (tenant_id, tenant_id),
        ).fetchone()
    assert stored_digest == digest
    assert stored_digest != changed_digest
    assert counts == (1, 1)


def test_append_only_tables_reject_update_and_delete() -> None:
    tenant_id, logical_id, attempt_id = f"test-{token()}", token(), token()
    event_id, receipt_id, generation_id = token(), token(), token()
    invoice_id = token()
    digest = payload_hash("provider receipt")
    with psycopg.connect(DATABASE_URL) as connection:
        insert_request_intent(connection, tenant_id, logical_id)
        connection.execute(
            "INSERT INTO meterproof.provider_attempts "
            "(tenant_id, provider_attempt_id, logical_request_id, provider_id, "
            "provider_account_ref, provider_generation_id) VALUES (%s, %s, %s, %s, %s, %s)",
            (tenant_id, attempt_id, logical_id, "provider-test", "account-test", generation_id),
        )
        insert_outbox_event(connection, tenant_id, "PROVIDER", event_id, digest)
        insert_receipt(
            connection,
            tenant_id,
            receipt_id,
            event_id,
            digest,
            source_kind="PROVIDER",
            outcome="PROVIDER_CONFIRMED_NOT_BILLED",
            logical_id=logical_id,
            attempt_id=attempt_id,
            generation_id=generation_id,
        )
        connection.execute(
            "INSERT INTO meterproof.provider_observations "
            "(tenant_id, source_receipt_id, provider_id, provider_account_ref, provider_generation_id) "
            "VALUES (%s, %s, 'provider-test', 'account-test', %s)",
            (tenant_id, receipt_id, generation_id),
        )
        connection.execute(
            "INSERT INTO meterproof.invoice_imports "
            "(tenant_id, invoice_import_id, billing_period_id, origin, export_sha256, first_observed_at) "
            "VALUES (%s, %s, '2026-11-01_UTC', 'SYNTHETIC', %s, %s)",
            (tenant_id, invoice_id, payload_hash("invoice"), NOW),
        )

        cases = (
            ("request_intents", "logical_request_id", logical_id, "origin"),
            ("provider_attempts", "provider_attempt_id", attempt_id, "created_at"),
            ("source_receipts", "source_receipt_id", receipt_id, "outcome"),
            ("provider_observations", "source_receipt_id", receipt_id, "provider_id"),
            ("invoice_imports", "invoice_import_id", invoice_id, "origin"),
        )
        for table, key_column, key_value, mutable_column in cases:
            with pytest.raises(psycopg.Error) as update_error, connection.transaction():
                connection.execute(
                    f"UPDATE meterproof.{table} SET {mutable_column} = {mutable_column} "
                    f"WHERE tenant_id = %s AND {key_column} = %s",
                    (tenant_id, key_value),
                )
            assert update_error.value.sqlstate == "55000"
            with pytest.raises(psycopg.Error) as delete_error, connection.transaction():
                connection.execute(
                    f"DELETE FROM meterproof.{table} WHERE tenant_id = %s AND {key_column} = %s",
                    (tenant_id, key_value),
                )
            assert delete_error.value.sqlstate == "55000"


def test_tenant_leading_foreign_key_rejects_cross_tenant_link() -> None:
    owner_tenant, different_tenant, logical_id = f"test-{token()}", f"test-{token()}", token()
    with psycopg.connect(DATABASE_URL) as connection:
        insert_request_intent(connection, owner_tenant, logical_id)
        with pytest.raises(psycopg.errors.ForeignKeyViolation), connection.transaction():
            connection.execute(
                "INSERT INTO meterproof.provider_attempts "
                "(tenant_id, provider_attempt_id, logical_request_id) VALUES (%s, %s, %s)",
                (different_tenant, token(), logical_id),
            )
        count_row = connection.execute(
            "SELECT count(*) FROM meterproof.provider_attempts WHERE tenant_id = %s",
            (different_tenant,),
        ).fetchone()
        assert count_row is not None
        count = count_row[0]
    assert count == 0


def test_numeric_scale_is_preserved_exactly() -> None:
    tenant_id, event_id, receipt_id, import_id = (f"test-{token()}", token(), token(), token())
    digest = payload_hash("invoice row")
    expected = Decimal("0.123456789012")
    with psycopg.connect(DATABASE_URL) as connection:
        connection.execute(
            "INSERT INTO meterproof.invoice_imports "
            "(tenant_id, invoice_import_id, billing_period_id, origin, export_sha256, first_observed_at) "
            "VALUES (%s, %s, '2026-11-01_UTC', 'SYNTHETIC', %s, %s)",
            (tenant_id, import_id, payload_hash("invoice export"), NOW),
        )
        insert_outbox_event(
            connection, tenant_id, "INVOICE", event_id, digest, invoice_import_id=import_id
        )
        insert_receipt(
            connection,
            tenant_id,
            receipt_id,
            event_id,
            digest,
            source_kind="INVOICE",
            outcome="INVOICE_OBSERVED",
            billing_period_id="2026-11-01_UTC",
            source_reference="invoice-row-1",
            invoice_amount=expected,
        )
        observed_row = connection.execute(
            "SELECT invoice_amount_usd FROM meterproof.source_receipts "
            "WHERE tenant_id = %s AND source_receipt_id = %s",
            (tenant_id, receipt_id),
        ).fetchone()
        assert observed_row is not None
        observed = observed_row[0]
    assert observed == expected
    assert observed.as_tuple().exponent == -12


def test_only_demo_v1_policy_is_seeded_at_period_start() -> None:
    with psycopg.connect(DATABASE_URL) as connection:
        rows = connection.execute(
            "SELECT tenant_id, price_policy_version, currency, unit_price_usd, rounding_mode, effective_from "
            "FROM meterproof.price_policies ORDER BY tenant_id, price_policy_version"
        ).fetchall()
    assert len(rows) == 1
    tenant_id, version, currency, unit_price, rounding_mode, effective_from = rows[0]
    assert tenant_id == "meterproof-spike-sandbox"
    assert version == "demo-v1"
    assert currency == "USD"
    assert unit_price == Decimal("0.05")
    assert rounding_mode == "ROUND_HALF_EVEN"
    assert effective_from == datetime(2026, 11, 1, tzinfo=UTC)


def test_provider_generation_partial_unique_key_prevents_double_mapping() -> None:
    tenant_a, tenant_b = f"test-{token()}", f"test-{token()}"
    logical_a, logical_b = token(), token()
    attempt_a, attempt_b, generation_id = token(), token(), token()
    with psycopg.connect(DATABASE_URL) as connection:
        insert_request_intent(connection, tenant_a, logical_a)
        insert_request_intent(connection, tenant_b, logical_b)
        connection.execute(
            "INSERT INTO meterproof.provider_attempts "
            "(tenant_id, provider_attempt_id, logical_request_id, provider_id, "
            "provider_account_ref, provider_generation_id) VALUES (%s, %s, %s, %s, %s, %s)",
            (tenant_a, attempt_a, logical_a, "provider-test", "account-test", generation_id),
        )
        with pytest.raises(psycopg.errors.UniqueViolation), connection.transaction():
            connection.execute(
                "INSERT INTO meterproof.provider_attempts "
                "(tenant_id, provider_attempt_id, logical_request_id, provider_id, "
                "provider_account_ref, provider_generation_id) VALUES (%s, %s, %s, %s, %s, %s)",
                (tenant_b, attempt_b, logical_b, "provider-test", "account-test", generation_id),
            )
        count_row = connection.execute(
            "SELECT count(*) FROM meterproof.provider_attempts WHERE provider_generation_id = %s",
            (generation_id,),
        ).fetchone()
        assert count_row is not None
        count = count_row[0]
    assert count == 1


def test_provider_observation_cannot_map_one_generation_to_two_attempts() -> None:
    tenant_id = f"test-{token()}"
    logical_a, logical_b = token(), token()
    attempt_a, attempt_b = token(), token()
    event_a, event_b = token(), token()
    receipt_a, receipt_b = token(), token()
    generation_id = token()
    digest_a, digest_b = payload_hash("provider event a"), payload_hash("provider event b")
    with psycopg.connect(DATABASE_URL) as connection:
        insert_request_intent(connection, tenant_id, logical_a)
        insert_request_intent(connection, tenant_id, logical_b)
        for attempt_id, logical_id in ((attempt_a, logical_a), (attempt_b, logical_b)):
            connection.execute(
                "INSERT INTO meterproof.provider_attempts "
                "(tenant_id, provider_attempt_id, logical_request_id) VALUES (%s, %s, %s)",
                (tenant_id, attempt_id, logical_id),
            )
        insert_outbox_event(connection, tenant_id, "PROVIDER", event_a, digest_a)
        insert_receipt(
            connection,
            tenant_id,
            receipt_a,
            event_a,
            digest_a,
            source_kind="PROVIDER",
            outcome="PROVIDER_CONFIRMED_NOT_BILLED",
            logical_id=logical_a,
            attempt_id=attempt_a,
            generation_id=generation_id,
        )
        insert_outbox_event(connection, tenant_id, "PROVIDER", event_b, digest_b)
        with pytest.raises(psycopg.errors.UniqueViolation), connection.transaction():
            insert_receipt(
                connection,
                tenant_id,
                receipt_b,
                event_b,
                digest_b,
                source_kind="PROVIDER",
                outcome="PROVIDER_CONFIRMED_NOT_BILLED",
                logical_id=logical_b,
                attempt_id=attempt_b,
                generation_id=generation_id,
            )
        with pytest.raises(psycopg.errors.ForeignKeyViolation), connection.transaction():
            connection.execute(
                "INSERT INTO meterproof.provider_observations "
                "(tenant_id, source_receipt_id, provider_id, provider_account_ref, provider_generation_id) "
                "VALUES (%s, %s, 'provider-test', 'account-test', %s)",
                (tenant_id, receipt_a, token()),
            )
        connection.execute(
            "INSERT INTO meterproof.provider_observations "
            "(tenant_id, source_receipt_id, provider_id, provider_account_ref, provider_generation_id) "
            "VALUES (%s, %s, 'provider-test', 'account-test', %s)",
            (tenant_id, receipt_a, generation_id),
        )
        with pytest.raises(psycopg.errors.UniqueViolation), connection.transaction():
            connection.execute(
                "INSERT INTO meterproof.provider_observations "
                "(tenant_id, source_receipt_id, provider_id, provider_account_ref, provider_generation_id) "
                "VALUES (%s, %s, 'provider-test', 'account-test', %s)",
                (tenant_id, receipt_b, generation_id),
            )
        rows = connection.execute(
            "SELECT source_receipt_id FROM meterproof.provider_observations "
            "WHERE provider_id = 'provider-test' AND provider_account_ref = 'account-test' "
            "AND provider_generation_id = %s",
            (generation_id,),
        ).fetchall()
    assert rows == [(receipt_a,)]


def test_invoice_import_lineage_fk_is_tenant_scoped() -> None:
    import_tenant, other_tenant = f"test-{token()}", f"test-{token()}"
    import_id, event_id = token(), token()
    with psycopg.connect(DATABASE_URL) as connection:
        connection.execute(
            "INSERT INTO meterproof.invoice_imports "
            "(tenant_id, invoice_import_id, billing_period_id, origin, export_sha256, first_observed_at) "
            "VALUES (%s, %s, '2026-11-01_UTC', 'SYNTHETIC', %s, %s)",
            (import_tenant, import_id, payload_hash("invoice export"), NOW),
        )
        insert_outbox_event(
            connection,
            import_tenant,
            "INVOICE",
            event_id,
            payload_hash("invoice event"),
            invoice_import_id=import_id,
        )
        with pytest.raises(psycopg.errors.ForeignKeyViolation), connection.transaction():
            insert_outbox_event(
                connection,
                other_tenant,
                "INVOICE",
                token(),
                payload_hash("cross tenant invoice event"),
                invoice_import_id=import_id,
            )
        rows = connection.execute(
            "SELECT tenant_id, invoice_import_id FROM meterproof.outbox_events "
            "WHERE tenant_id = %s AND source_kind = 'INVOICE'",
            (import_tenant,),
        ).fetchall()
        other_rows_row = connection.execute(
            "SELECT count(*) FROM meterproof.outbox_events "
            "WHERE tenant_id = %s AND source_kind = 'INVOICE'",
            (other_tenant,),
        ).fetchone()
        assert other_rows_row is not None
        other_rows = other_rows_row[0]
    assert rows == [(import_tenant, import_id)]
    assert other_rows == 0


def test_provider_generation_cannot_conflict_across_attempt_and_observation_tables() -> None:
    tenant_id = f"test-{token()}"
    logical_a, logical_b = token(), token()
    attempt_a, attempt_b = token(), token()
    event_b, receipt_b = token(), token()
    generation_id = token()
    digest_b = payload_hash("provider receipt linked to second attempt")
    with psycopg.connect(DATABASE_URL) as connection:
        insert_request_intent(connection, tenant_id, logical_a)
        insert_request_intent(connection, tenant_id, logical_b)
        connection.execute(
            "INSERT INTO meterproof.provider_attempts "
            "(tenant_id, provider_attempt_id, logical_request_id, provider_id, "
            "provider_account_ref, provider_generation_id) VALUES (%s, %s, %s, %s, %s, %s)",
            (tenant_id, attempt_a, logical_a, "provider-test", "account-test", generation_id),
        )
        connection.execute(
            "INSERT INTO meterproof.provider_attempts "
            "(tenant_id, provider_attempt_id, logical_request_id) VALUES (%s, %s, %s)",
            (tenant_id, attempt_b, logical_b),
        )
        insert_outbox_event(connection, tenant_id, "PROVIDER", event_b, digest_b)
        with pytest.raises(psycopg.errors.UniqueViolation) as excinfo, connection.transaction():
            insert_receipt(
                connection,
                tenant_id,
                receipt_b,
                event_b,
                digest_b,
                source_kind="PROVIDER",
                outcome="PROVIDER_CONFIRMED_NOT_BILLED",
                logical_id=logical_b,
                attempt_id=attempt_b,
                generation_id=generation_id,
            )
        assert excinfo.value.sqlstate == "23505"
        assert excinfo.value.diag.message_primary == "PROVIDER_GENERATION_ATTEMPT_CONFLICT"
        count_row = connection.execute(
            "SELECT count(*) FROM meterproof.provider_observations WHERE tenant_id = %s",
            (tenant_id,),
        ).fetchone()
        assert count_row is not None
        count = count_row[0]
    assert count == 0


@pytest.mark.parametrize(
    ("source_linked", "attempt_first"),
    [(True, True), (True, False), (False, True), (False, False)],
    ids=[
        "linked-attempt-first",
        "linked-observation-first",
        "unlinked-attempt-first",
        "unlinked-observation-first",
    ],
)
def test_provider_generation_rejects_cross_tenant_attempt_mapping(
    source_linked: bool, attempt_first: bool
) -> None:
    tenant_a, tenant_b = f"test-{token()}", f"test-{token()}"
    logical_a, logical_b = token(), token()
    shared_attempt_id, generation_id = token(), token()
    with psycopg.connect(DATABASE_URL) as connection:
        insert_request_intent(connection, tenant_a, logical_a)
        insert_request_intent(connection, tenant_b, logical_b)
        if attempt_first:
            insert_provider_attempt(
                connection, tenant_a, logical_a, shared_attempt_id, generation_id
            )
        insert_provider_attempt(connection, tenant_b, logical_b, shared_attempt_id, None)
        if source_linked and attempt_first:
            with pytest.raises(psycopg.errors.UniqueViolation) as excinfo, connection.transaction():
                insert_provider_receipt(
                    connection, tenant_b, logical_b, shared_attempt_id, generation_id
                )
            assert excinfo.value.diag.message_primary == "PROVIDER_GENERATION_ATTEMPT_CONFLICT"
            return
        receipt_id = insert_provider_receipt(
            connection,
            tenant_b,
            logical_b if source_linked else None,
            shared_attempt_id if source_linked else None,
            generation_id,
        )
        if not attempt_first:
            insert_provider_observation(connection, tenant_b, receipt_id, generation_id)

        with pytest.raises(psycopg.errors.UniqueViolation) as excinfo, connection.transaction():
            if attempt_first:
                insert_provider_observation(connection, tenant_b, receipt_id, generation_id)
            else:
                insert_provider_attempt(
                    connection, tenant_a, logical_a, shared_attempt_id, generation_id
                )

        assert excinfo.value.sqlstate == "23505"
        assert excinfo.value.diag.message_primary in {
            "provider generation belongs to another tenant",
            "PROVIDER_GENERATION_ATTEMPT_CONFLICT",
        }


def test_provider_generation_accepts_linked_attempt_and_observation_in_one_tenant() -> None:
    tenant_id, logical_id = f"test-{token()}", token()
    attempt_id, generation_id = token(), token()
    with psycopg.connect(DATABASE_URL) as connection:
        insert_request_intent(connection, tenant_id, logical_id)
        insert_provider_attempt(connection, tenant_id, logical_id, attempt_id, generation_id)
        receipt_id = insert_provider_receipt(
            connection, tenant_id, logical_id, attempt_id, generation_id
        )
        insert_provider_observation(connection, tenant_id, receipt_id, generation_id)
        count_row = connection.execute(
            "SELECT count(*) FROM meterproof.provider_observations "
            "WHERE tenant_id = %s AND source_receipt_id = %s",
            (tenant_id, receipt_id),
        ).fetchone()
        assert count_row is not None
        count = count_row[0]
    assert count == 1


def test_provider_generation_accepts_unlinked_observation_and_attempt_in_one_tenant() -> None:
    tenant_id, logical_id = f"test-{token()}", token()
    attempt_id, generation_id = token(), token()
    with psycopg.connect(DATABASE_URL) as connection:
        insert_request_intent(connection, tenant_id, logical_id)
        insert_provider_attempt(connection, tenant_id, logical_id, attempt_id, generation_id)
        receipt_id = insert_provider_receipt(connection, tenant_id, None, None, generation_id)
        insert_provider_observation(connection, tenant_id, receipt_id, generation_id)
        count_row = connection.execute(
            "SELECT count(*) FROM meterproof.provider_observations "
            "WHERE tenant_id = %s AND source_receipt_id = %s",
            (tenant_id, receipt_id),
        ).fetchone()
        assert count_row is not None
        count = count_row[0]
    assert count == 1


def test_same_attempt_id_in_two_tenants_is_allowed_for_different_generations() -> None:
    tenant_a, tenant_b = f"test-{token()}", f"test-{token()}"
    logical_a, logical_b = token(), token()
    shared_attempt_id = token()
    generation_a, generation_b = token(), token()
    with psycopg.connect(DATABASE_URL) as connection:
        insert_request_intent(connection, tenant_a, logical_a)
        insert_request_intent(connection, tenant_b, logical_b)
        insert_provider_attempt(connection, tenant_a, logical_a, shared_attempt_id, generation_a)
        insert_provider_attempt(connection, tenant_b, logical_b, shared_attempt_id, generation_b)
        count_row = connection.execute(
            "SELECT count(*) FROM meterproof.provider_attempts WHERE provider_attempt_id = %s",
            (shared_attempt_id,),
        ).fetchone()
        assert count_row is not None
        count = count_row[0]
    assert count == 2
