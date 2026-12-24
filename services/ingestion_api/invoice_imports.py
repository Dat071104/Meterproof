"""Atomic persistence boundary for CSV-normalized invoice receipts."""

from __future__ import annotations

import csv
import io
import os
import re
import tempfile
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import psycopg
from psycopg.pq import TransactionStatus
from psycopg.types.json import Jsonb

from core.evidence.adapters.common import AdapterError, ExceptionCode
from core.evidence.adapters.invoice_csv import CSV_COLUMNS, InvoiceImportResult, import_invoice_csv
from services.ingestion_api.contracts import canonical_payload_sha256, validate_source_receipt

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_FORMULA_PREFIX_CHARS = frozenset({"=", "+", "-", "@"})
_TEXTUAL_CSV_COLUMNS = frozenset(
    {"invoice_line_id", "segment_id", "billing_period_id", "source_reference"}
)


class CsvGuardError(ValueError):
    """Guarded local CSV import rejected an unsafe path, size, encoding, or formula cell."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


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


def _is_within_root(target: Path, root: Path) -> bool:
    try:
        target.resolve().relative_to(root.resolve())
    except (OSError, ValueError):
        return False
    return True


def _validate_csv_pre_adapter(
    csv_path: Path,
    *,
    max_bytes: int,
    max_rows: int,
    max_cell_chars: int,
) -> None:
    try:
        stat = csv_path.stat()
    except OSError as exc:
        raise CsvGuardError("CSV_NOT_READABLE") from exc
    if stat.st_size > max_bytes:
        raise CsvGuardError("CSV_TOO_LARGE")

    raw_bytes = csv_path.read_bytes()
    if len(raw_bytes) > max_bytes:
        raise CsvGuardError("CSV_TOO_LARGE")
    if raw_bytes.startswith(b"\xef\xbb\xbf"):
        raise CsvGuardError(ExceptionCode.INVALID_CSV_ENCODING.value)
    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CsvGuardError(ExceptionCode.INVALID_CSV_ENCODING.value) from exc

    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    try:
        header = next(reader)
    except (StopIteration, csv.Error) as exc:
        raise CsvGuardError(ExceptionCode.INVALID_CSV_HEADER.value) from exc
    if tuple(header) != CSV_COLUMNS:
        raise CsvGuardError(ExceptionCode.INVALID_CSV_HEADER.value)

    row_count = 0
    try:
        for values in reader:
            if not values:
                continue
            row_count += 1
            if row_count > max_rows:
                raise CsvGuardError("CSV_TOO_MANY_ROWS")
            if len(values) != len(CSV_COLUMNS):
                raise CsvGuardError(ExceptionCode.INVALID_CSV_ROW.value)
            for col_name, cell in zip(CSV_COLUMNS, values, strict=True):
                if len(cell) > max_cell_chars:
                    raise CsvGuardError("CSV_CELL_TOO_LARGE")
                lead_idx = 0
                while lead_idx < len(cell) and (
                    ord(cell[lead_idx]) <= 32 or ord(cell[lead_idx]) == 127
                ):
                    lead_idx += 1
                stripped_leading = cell[lead_idx:]
                if col_name in _TEXTUAL_CSV_COLUMNS and (
                    not stripped_leading or stripped_leading[0] in _FORMULA_PREFIX_CHARS
                ):
                    raise CsvGuardError("CSV_FORMULA_INJECTION_REJECTED")
                if any(ord(ch) < 32 or ord(ch) == 127 for ch in cell):
                    raise CsvGuardError("CSV_CONTROL_CHARACTER_REJECTED")
    except csv.Error as exc:
        raise CsvGuardError(ExceptionCode.INVALID_CSV_ROW.value) from exc
    if row_count == 0:
        raise CsvGuardError("CSV_EMPTY")


def _publish_coverage_no_clobber(
    staged_path: Path, coverage_path: Path
) -> tuple[bool, tuple[int, int] | None]:
    """Install staged bytes atomically without replacing another writer's destination."""
    try:
        os.link(staged_path, coverage_path)
    except FileExistsError as exc:
        if coverage_path.is_symlink():
            raise CsvGuardError("SYMLINK_PATH_REJECTED") from exc
        try:
            existing_bytes = coverage_path.read_bytes()
        except OSError as read_exc:
            raise CsvGuardError("COVERAGE_DESTINATION_EXISTS") from read_exc
        if existing_bytes != staged_path.read_bytes():
            raise CsvGuardError("COVERAGE_DESTINATION_EXISTS") from exc
        return False, None

    installed_stat = coverage_path.stat(follow_symlinks=False)
    return True, (installed_stat.st_dev, installed_stat.st_ino)


def _remove_coverage_if_owned(coverage_path: Path, file_identity: tuple[int, int]) -> None:
    """Remove an installed target only while it still names this invocation's inode."""
    try:
        installed_stat = coverage_path.stat(follow_symlinks=False)
        if (installed_stat.st_dev, installed_stat.st_ino) == file_identity:
            coverage_path.unlink()
    except FileNotFoundError:
        pass
    except OSError:
        # Preserve the transaction error; cleanup must never target an unverified file.
        pass


@contextmanager
def _coverage_reservation(coverage_path: Path) -> Iterator[None]:
    """Serialize all destination claimants until commit or rollback cleanup completes."""
    lock_path = coverage_path.with_name(f".{coverage_path.name}.claim")
    deadline = time.monotonic() + 30
    while True:
        try:
            descriptor = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            break
        except FileExistsError as exc:
            # Never steal a reservation: a crashed owner requires operator recovery.
            if time.monotonic() >= deadline:
                raise CsvGuardError("COVERAGE_DESTINATION_BUSY") from exc
            time.sleep(0.05)
    owned_identity: tuple[int, int] | None = None
    try:
        owned = os.fstat(descriptor)
        owned_identity = (owned.st_dev, owned.st_ino)
        yield
    finally:
        # Windows requires closing our handle before unlinking our reservation.
        os.close(descriptor)
        if owned_identity is not None:
            _remove_coverage_if_owned(lock_path, owned_identity)


def guarded_import_local_invoice_csv(
    connection: psycopg.Connection[Any],
    *,
    csv_path: Path,
    allowed_input_root: Path,
    coverage_path: Path,
    allowed_output_root: Path,
    tenant_id: str,
    invoice_import_id: str,
    billing_period_id: str,
    first_observed_at: datetime,
    expected_segments: Iterable[str],
    max_bytes: int = 1_048_576,
    max_rows: int = 5_000,
    max_cell_chars: int = 512,
) -> PersistedInvoiceImport:
    """Private guarded local-CSV entry point: bounds paths/size/rows/formulas before frozen adapter."""
    if connection.info.transaction_status != TransactionStatus.IDLE:
        raise CsvGuardError("ACTIVE_DB_TRANSACTION_REJECTED")
    if "\x00" in str(csv_path) or "\x00" in str(coverage_path):
        raise CsvGuardError("INVALID_PATH")
    if not _is_within_root(csv_path, allowed_input_root):
        raise CsvGuardError("CSV_PATH_OUTSIDE_ALLOWED_ROOT")
    if not _is_within_root(coverage_path, allowed_output_root):
        raise CsvGuardError("COVERAGE_PATH_OUTSIDE_ALLOWED_ROOT")
    if csv_path.is_symlink() or coverage_path.is_symlink():
        raise CsvGuardError("SYMLINK_PATH_REJECTED")
    if coverage_path.exists() and coverage_path.is_dir():
        raise CsvGuardError("COVERAGE_DESTINATION_INVALID")

    _validate_csv_pre_adapter(
        csv_path,
        max_bytes=max_bytes,
        max_rows=max_rows,
        max_cell_chars=max_cell_chars,
    )

    coverage_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        dir=coverage_path.parent,
        prefix=f".{coverage_path.name}.",
        suffix=".tmp",
        delete=False,
    ) as tmp_handle:
        staged_path = Path(tmp_handle.name)

    try:
        try:
            import_result = import_invoice_csv(
                csv_path,
                tenant_id=tenant_id,
                expected_segments=expected_segments,
                coverage_path=staged_path,
            )
        except AdapterError as exc:
            raise CsvGuardError(exc.code.value) from exc

        with _coverage_reservation(coverage_path):
            staged_bytes = staged_path.read_bytes()
            if coverage_path.is_symlink():
                raise CsvGuardError("SYMLINK_PATH_REJECTED")
            if coverage_path.exists() and coverage_path.read_bytes() != staged_bytes:
                raise CsvGuardError("COVERAGE_DESTINATION_EXISTS")

            installed_identity: tuple[int, int] | None = None
            try:
                with connection.transaction():
                    persisted = persist_invoice_import(
                        connection,
                        tenant_id=tenant_id,
                        invoice_import_id=invoice_import_id,
                        billing_period_id=billing_period_id,
                        first_observed_at=first_observed_at,
                        import_result=import_result,
                    )
                    _created, installed_identity = _publish_coverage_no_clobber(
                        staged_path, coverage_path
                    )
                return persisted
            except BaseException:
                if installed_identity is not None:
                    _remove_coverage_if_owned(coverage_path, installed_identity)
                raise
    finally:
        if staged_path.exists():
            staged_path.unlink()
