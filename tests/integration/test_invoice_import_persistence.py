from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest

from core.evidence.adapters.invoice_csv import import_invoice_csv
from services.durable_worker.worker import process_event_once
from services.ingestion_api.invoice_imports import (
    InvoiceImportConflict,
    persist_invoice_import,
)

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("METERPROOF_DB_SMOKE") != "1",
        reason="set METERPROOF_DB_SMOKE=1 to run against the local Compose database",
    ),
]

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "p2_invoice"
FIRST_OBSERVED_AT = datetime(2026, 12, 1, tzinfo=UTC)


def _database_url() -> str:
    value = os.environ["METERPROOF_DATABASE_URL"]
    return value.replace("postgresql+psycopg://", "postgresql://", 1)


def _import_result(tmp_path: Path, csv_path: Path, tenant_id: str):
    return import_invoice_csv(
        csv_path,
        tenant_id=tenant_id,
        expected_segments=("invoice-2026-11",),
        coverage_path=tmp_path / f"{uuid4().hex}-coverage.json",
    )


def test_invoice_csv_persistence_is_atomic_and_worker_safe(tmp_path: Path) -> None:
    token = uuid4().hex
    tenant_id = f"invoice-persist-{token}"
    invoice_import_id = f"invoice-import-{token}"
    result = _import_result(tmp_path, FIXTURES / "f3_duplicate_delivery.csv", tenant_id)

    with psycopg.connect(_database_url()) as connection:
        persisted = persist_invoice_import(
            connection,
            tenant_id=tenant_id,
            invoice_import_id=invoice_import_id,
            billing_period_id="2026-11-01_UTC",
            first_observed_at=FIRST_OBSERVED_AT,
            import_result=result,
        )

    assert persisted.new_receipt_count == 1
    assert persisted.duplicate_receipt_count == 1
    assert len(persisted.source_event_ids) == 1
    with psycopg.connect(_database_url()) as connection:
        invoice_import = connection.execute(
            "SELECT origin, export_sha256, first_observed_at "
            "FROM meterproof.invoice_imports "
            "WHERE tenant_id = %s AND invoice_import_id = %s",
            (tenant_id, invoice_import_id),
        ).fetchone()
        outbox = connection.execute(
            "SELECT invoice_import_id, payload_sha256, status "
            "FROM meterproof.outbox_events "
            "WHERE tenant_id = %s AND source_kind = 'INVOICE' AND source_event_id = %s",
            (tenant_id, persisted.source_event_ids[0]),
        ).fetchone()
        receipts = connection.execute(
            "SELECT count(*), min(origin), min(source_kind), min(provider_id), min(provider_account_ref) "
            "FROM meterproof.source_receipts "
            "WHERE tenant_id = %s AND source_kind = 'INVOICE' AND source_event_id = %s",
            (tenant_id, persisted.source_event_ids[0]),
        ).fetchone()

    assert invoice_import == ("SYNTHETIC", result.coverage["file_sha256"], FIRST_OBSERVED_AT)
    assert outbox is not None
    assert outbox[0] == invoice_import_id
    assert outbox[1] == persisted.payload_sha256_by_event[persisted.source_event_ids[0]]
    assert outbox[2] == "PENDING"
    assert receipts == (1, "SYNTHETIC", "INVOICE", None, None)

    assert process_event_once(
        tenant_id=tenant_id,
        source_kind="INVOICE",
        source_event_id=persisted.source_event_ids[0],
        worker_id=f"invoice-worker-{token}",
    )
    with psycopg.connect(_database_url()) as connection:
        status = connection.execute(
            "SELECT status FROM meterproof.outbox_events "
            "WHERE tenant_id = %s AND source_kind = 'INVOICE' AND source_event_id = %s",
            (tenant_id, persisted.source_event_ids[0]),
        ).fetchone()
    assert status == ("DONE",)

    with psycopg.connect(_database_url()) as connection:
        duplicate = persist_invoice_import(
            connection,
            tenant_id=tenant_id,
            invoice_import_id=invoice_import_id,
            billing_period_id="2026-11-01_UTC",
            first_observed_at=FIRST_OBSERVED_AT,
            import_result=result,
        )
    assert duplicate.new_receipt_count == 0
    assert duplicate.duplicate_receipt_count == 2


def test_invoice_import_changed_content_conflicts_without_partial_writes(tmp_path: Path) -> None:
    token = uuid4().hex
    tenant_id = f"invoice-conflict-{token}"
    original = _import_result(tmp_path, FIXTURES / "f3_duplicate_delivery.csv", tenant_id)
    changed_path = tmp_path / "changed_invoice.csv"
    content = (FIXTURES / "f3_duplicate_delivery.csv").read_text(encoding="utf-8")
    changed_path.write_text(content.replace(",0.05,", ",0.06,"), encoding="utf-8")
    changed = _import_result(tmp_path, changed_path, tenant_id)

    with psycopg.connect(_database_url()) as connection:
        first = persist_invoice_import(
            connection,
            tenant_id=tenant_id,
            invoice_import_id=f"invoice-import-first-{token}",
            billing_period_id="2026-11-01_UTC",
            first_observed_at=FIRST_OBSERVED_AT,
            import_result=original,
        )
    assert first.new_receipt_count == 1

    with psycopg.connect(_database_url()) as connection, pytest.raises(InvoiceImportConflict):
        persist_invoice_import(
            connection,
            tenant_id=tenant_id,
            invoice_import_id=f"invoice-import-second-{token}",
            billing_period_id="2026-11-01_UTC",
            first_observed_at=FIRST_OBSERVED_AT,
            import_result=changed,
        )

    with psycopg.connect(_database_url()) as connection:
        import_count = connection.execute(
            "SELECT count(*) FROM meterproof.invoice_imports WHERE tenant_id = %s",
            (tenant_id,),
        ).fetchone()
        outbox_count = connection.execute(
            "SELECT count(*) FROM meterproof.outbox_events WHERE tenant_id = %s",
            (tenant_id,),
        ).fetchone()
        receipt_count = connection.execute(
            "SELECT count(*) FROM meterproof.source_receipts WHERE tenant_id = %s",
            (tenant_id,),
        ).fetchone()
    assert import_count == (1,)
    assert outbox_count == (1,)
    assert receipt_count == (1,)
