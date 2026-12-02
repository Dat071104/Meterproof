"""Import the synthetic invoice CSV v1 format into INVOICE receipts."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from core.evidence.adapters.common import (
    AdapterError,
    ExceptionCode,
    build_coverage,
    ensure_coverage_destination_is_distinct,
    sha256_bytes,
    validate_timestamp,
    write_coverage_json,
)

LOGGER = logging.getLogger(__name__)

CSV_COLUMNS = (
    "invoice_line_id",
    "segment_id",
    "billing_period_id",
    "source_reference",
    "invoice_amount_usd",
    "occurred_at",
    "first_observed_at",
)
_MONEY_PATTERN = re.compile(r"^(0|[1-9][0-9]{0,11})(\.[0-9]{1,12})?$")


@dataclass(frozen=True)
class InvoiceImportResult:
    receipts: tuple[dict[str, Any], ...]
    coverage: dict[str, Any]


def import_invoice_csv(
    csv_path: Path,
    *,
    tenant_id: str,
    expected_segments: Iterable[str],
    coverage_path: Path,
) -> InvoiceImportResult:
    """Import a UTF-8 synthetic CSV and write its coverage JSON."""
    if not isinstance(tenant_id, str) or not tenant_id.strip() or tenant_id != tenant_id.strip():
        raise AdapterError(ExceptionCode.INVALID_CSV_ROW)
    expected = tuple(expected_segments)
    if not expected or any(not isinstance(segment, str) or not segment for segment in expected):
        raise AdapterError(ExceptionCode.INVALID_CSV_ROW)
    ensure_coverage_destination_is_distinct(coverage_path, (csv_path,))

    try:
        source_bytes = csv_path.read_bytes()
    except OSError as exc:
        raise AdapterError(ExceptionCode.INVALID_CSV_ENCODING) from exc
    try:
        if source_bytes.startswith(b"\xef\xbb\xbf"):
            raise AdapterError(ExceptionCode.INVALID_CSV_ENCODING)
        source_text = source_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise AdapterError(ExceptionCode.INVALID_CSV_ENCODING) from exc

    rows = _read_rows(source_text)
    receipts = tuple(_invoice_receipt(row, tenant_id=tenant_id) for row in rows)
    received_segments = {str(row["segment_id"]) for row in rows}
    exclusions: list[dict[str, Any]] = []
    timestamps: list[dict[str, str | None]] = sorted(
        (
            {
                "source_event_id": str(receipt["source_event_id"]),
                "occurred_at": str(receipt["occurred_at"]),
                "first_observed_at": str(receipt["first_observed_at"]),
            }
            for receipt in receipts
        ),
        key=lambda item: (item["source_event_id"], item["first_observed_at"]),
    )
    coverage = build_coverage(
        source_kind="INVOICE",
        origin="SYNTHETIC",
        expected_segments=expected,
        received_segments=received_segments,
        exclusions=exclusions,
        source_timestamps=timestamps,
        file_sha256=sha256_bytes(source_bytes),
    )
    write_coverage_json(coverage_path, coverage)
    LOGGER.info(
        "invoice CSV import complete: receipts=%d expected_segments=%d received_segments=%d evidence_state=%s",
        len(receipts),
        len(coverage["segments"]["expected"]),
        len(coverage["segments"]["received"]),
        coverage["evidence_state"],
    )
    return InvoiceImportResult(receipts=receipts, coverage=coverage)


def _read_rows(source_text: str) -> list[dict[str, str]]:
    reader = csv.reader(io.StringIO(source_text, newline=""), strict=True)
    try:
        header = next(reader)
    except (StopIteration, csv.Error) as exc:
        raise AdapterError(ExceptionCode.INVALID_CSV_HEADER) from exc
    if tuple(header) != CSV_COLUMNS:
        raise AdapterError(ExceptionCode.INVALID_CSV_HEADER)

    rows: list[dict[str, str]] = []
    try:
        for values in reader:
            if not values:
                continue
            if len(values) != len(CSV_COLUMNS) or any(value != value.strip() for value in values):
                raise AdapterError(ExceptionCode.INVALID_CSV_ROW)
            row = dict(zip(CSV_COLUMNS, values, strict=True))
            if any(not value for value in row.values()):
                raise AdapterError(ExceptionCode.INVALID_CSV_ROW)
            rows.append(row)
    except csv.Error as exc:
        raise AdapterError(ExceptionCode.INVALID_CSV_ROW) from exc
    return rows


def _invoice_receipt(row: dict[str, str], *, tenant_id: str) -> dict[str, Any]:
    amount_text = row["invoice_amount_usd"]
    if not _MONEY_PATTERN.fullmatch(amount_text):
        raise AdapterError(ExceptionCode.INVALID_DECIMAL)
    try:
        amount = Decimal(amount_text)
    except InvalidOperation as exc:
        raise AdapterError(ExceptionCode.INVALID_DECIMAL) from exc
    if not amount.is_finite() or amount < 0:
        raise AdapterError(ExceptionCode.INVALID_DECIMAL)

    occurred_at = validate_timestamp(row["occurred_at"])
    first_observed_at = validate_timestamp(row["first_observed_at"])
    source_event_id = f"invoice-event-{row['invoice_line_id']}"
    receipt_fields: dict[str, Any] = {
        "schema_version": "1",
        "source_event_id": source_event_id,
        "origin": "SYNTHETIC",
        "source_kind": "INVOICE",
        "tenant_id": tenant_id,
        "logical_request_id": None,
        "occurred_at": occurred_at,
        "first_observed_at": first_observed_at,
        "outcome": "INVOICE_OBSERVED",
        "billing_period_id": row["billing_period_id"],
        "source_reference": row["source_reference"],
        "invoice_amount_usd": amount_text,
        "redaction_status": "SANITIZED",
    }
    canonical = json.dumps(
        receipt_fields,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    receipt_fields["source_receipt_id"] = "invoice-" + hashlib.sha256(canonical).hexdigest()
    return receipt_fields
