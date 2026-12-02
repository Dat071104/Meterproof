"""Atomic persistence boundary for CSV-normalized invoice receipts."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from core.evidence.adapters.invoice_csv import InvoiceImportResult
from services.ingestion_api.contracts import canonical_payload_sha256, validate_source_receipt

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class InvoiceImportConflict(Exception):
    """An invoice import identity conflicts with previously persisted evidence."""


class InvoiceImportInvariantError(Exception):
    """CSV adapter output violates the durable invoice import contract."""


@dataclass(frozen=True)
class PersistedInvoiceImport:
    invoice_import_id: str
    source_event_ids: tuple[str, ...]
    new_receipt_count: int
    duplicate_receipt_count: int
    payload_sha256_by_event: dict[str, str]


def persist_invoice_import(
    connection: psycopg.Connection[Any],
    *,
    tenant_id: str,
    invoice_import_id: str,
    billing_period_id: str,
    first_observed_at: datetime,
    import_result: InvoiceImportResult,
) -> PersistedInvoiceImport:
    """Persist a CSV import, receipts, and outbox rows in one transaction.

    Invoice identity is supplied by the trusted importer caller and is stored on
    the import and outbox rows; it is not added to the frozen v1 receipt body.
    Identical duplicate source events within one CSV are retained once.
    """
    if not tenant_id or tenant_id != tenant_id.strip() or not invoice_import_id:
        raise InvoiceImportInvariantError
    if not billing_period_id or not billing_period_id.strip():
        raise InvoiceImportInvariantError
    if first_observed_at.tzinfo is None or first_observed_at.utcoffset() is None:
        raise InvoiceImportInvariantError

    coverage = import_result.coverage
    export_sha256 = coverage.get("file_sha256")
    if (
        coverage.get("source_kind") != "INVOICE"
        or coverage.get("origin") != "SYNTHETIC"
        or not isinstance(export_sha256, str)
        or _SHA256_RE.fullmatch(export_sha256) is None
    ):
        raise InvoiceImportInvariantError

    unique_receipts: dict[str, tuple[dict[str, Any], str]] = {}
    duplicate_count = 0
    for receipt in import_result.receipts:
        try:
            validate_source_receipt(receipt)
        except ValueError as exc:
            raise InvoiceImportInvariantError from exc
        if (
            receipt.get("source_kind") != "INVOICE"
            or receipt.get("origin") != "SYNTHETIC"
            or receipt.get("tenant_id") != tenant_id
            or receipt.get("billing_period_id") != billing_period_id
        ):
            raise InvoiceImportInvariantError
        source_event_id = receipt.get("source_event_id")
        source_receipt_id = receipt.get("source_receipt_id")
        if not isinstance(source_event_id, str) or not source_event_id:
            raise InvoiceImportInvariantError
        if not isinstance(source_receipt_id, str) or not source_receipt_id:
            raise InvoiceImportInvariantError
        payload_sha256 = canonical_payload_sha256(receipt)
        existing = unique_receipts.get(source_event_id)
        if existing is not None:
            if (
                existing[1] != payload_sha256
                or existing[0]["source_receipt_id"] != source_receipt_id
            ):
                raise InvoiceImportConflict
            duplicate_count += 1
            continue
        unique_receipts[source_event_id] = (receipt, payload_sha256)

    if not unique_receipts:
        raise InvoiceImportInvariantError

    new_count = 0
    payload_sha256_by_event = {event_id: pair[1] for event_id, pair in unique_receipts.items()}
    with connection.transaction():
        connection.execute(
            "INSERT INTO meterproof.invoice_imports "
            "(tenant_id, invoice_import_id, billing_period_id, origin, export_sha256, first_observed_at, coverage_evidence) "
            "VALUES (%s, %s, %s, 'SYNTHETIC', %s, %s, %s) "
            "ON CONFLICT (tenant_id, invoice_import_id) DO NOTHING",
            (
                tenant_id,
                invoice_import_id,
                billing_period_id,
                export_sha256,
                first_observed_at,
                Jsonb(coverage),
            ),
        )
        existing_import = connection.execute(
            "SELECT billing_period_id, origin, export_sha256, first_observed_at, coverage_evidence "
            "FROM meterproof.invoice_imports WHERE tenant_id = %s AND invoice_import_id = %s",
            (tenant_id, invoice_import_id),
        ).fetchone()
        if existing_import != (
            billing_period_id,
            "SYNTHETIC",
            export_sha256,
            first_observed_at,
            coverage,
        ):
            raise InvoiceImportConflict

        for source_event_id in sorted(unique_receipts):
            receipt, payload_sha256 = unique_receipts[source_event_id]
            inserted = connection.execute(
                "INSERT INTO meterproof.outbox_events "
                "(tenant_id, source_kind, source_event_id, aggregate_id, invoice_import_id, "
                "event_type, payload, payload_sha256) "
                "VALUES (%s, 'INVOICE', %s, %s, %s, 'source.received', %s, %s) "
                "ON CONFLICT (tenant_id, source_kind, source_event_id) DO NOTHING "
                "RETURNING source_event_id",
                (
                    tenant_id,
                    source_event_id,
                    invoice_import_id,
                    invoice_import_id,
                    Jsonb(receipt),
                    payload_sha256,
                ),
            ).fetchone()
            if inserted is None:
                existing = connection.execute(
                    "SELECT payload_sha256, invoice_import_id "
                    "FROM meterproof.outbox_events "
                    "WHERE tenant_id = %s AND source_kind = 'INVOICE' AND source_event_id = %s",
                    (tenant_id, source_event_id),
                ).fetchone()
                if existing != (payload_sha256, invoice_import_id):
                    raise InvoiceImportConflict
                existing_receipt = connection.execute(
                    "SELECT source_receipt_id, payload_sha256 FROM meterproof.source_receipts "
                    "WHERE tenant_id = %s AND source_kind = 'INVOICE' AND source_event_id = %s",
                    (tenant_id, source_event_id),
                ).fetchone()
                if existing_receipt != (receipt["source_receipt_id"], payload_sha256):
                    raise InvoiceImportConflict
                duplicate_count += 1
                continue

            connection.execute(
                "INSERT INTO meterproof.source_receipts "
                "(tenant_id, source_receipt_id, schema_version, source_event_id, payload_sha256, "
                "origin, source_kind, logical_request_id, provider_attempt_id, provider_generation_id, "
                "occurred_at, source_committed_at, first_observed_at, outcome, known_provider_cost_usd, "
                "provider_amount_evidence_id, billing_period_id, source_reference, redaction_status, "
                "invoice_amount_usd, provider_id, provider_account_ref) "
                "VALUES (%s, %s, '1', %s, %s, 'SYNTHETIC', 'INVOICE', NULL, NULL, NULL, %s, NULL, %s, "
                "'INVOICE_OBSERVED', NULL, NULL, %s, %s, %s, %s, NULL, NULL)",
                (
                    tenant_id,
                    receipt["source_receipt_id"],
                    source_event_id,
                    payload_sha256,
                    receipt["occurred_at"],
                    receipt["first_observed_at"],
                    billing_period_id,
                    receipt["source_reference"],
                    receipt["redaction_status"],
                    receipt["invoice_amount_usd"],
                ),
            )
            new_count += 1

    return PersistedInvoiceImport(
        invoice_import_id=invoice_import_id,
        source_event_ids=tuple(sorted(unique_receipts)),
        new_receipt_count=new_count,
        duplicate_receipt_count=duplicate_count,
        payload_sha256_by_event=payload_sha256_by_event,
    )
