"""Low-level local file, JSON, CSV and field validation primitives for Lite adapters."""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from rfc3339_validator import validate_rfc3339  # type: ignore[import-untyped]

MAX_FILE_BYTES = 256 * 1024 * 1024
MAX_ROWS = 1_000_000
MAX_RECORD_BYTES = 1024 * 1024
MONEY_RE = re.compile(r"^(0|[1-9][0-9]{0,11})(\.[0-9]{1,12})?$")
APP_OUTCOMES = {
    "REQUEST_INTENT",
    "APP_OBSERVED_SUCCESS",
    "APP_OBSERVED_FAILURE",
    "UNKNOWN_PROVIDER_OUTCOME",
}
PROVIDER_OUTCOMES = {"PROVIDER_CONFIRMED_BILLED", "PROVIDER_CONFIRMED_NOT_BILLED"}
POLICY_FIELDS = {
    "schema_version",
    "policy_version",
    "currency",
    "unit_price",
    "rounding",
    "period_start",
    "period_end",
    "timezone",
    "billing_period_id",
    "effective_from",
    "effective_to",
    "description",
}
APP_FIELDS = frozenset(
    {
        "schema_version",
        "source_receipt_id",
        "source_event_id",
        "logical_request_id",
        "occurred_at",
        "timezone",
        "outcome",
        "provider",
        "model",
        "provider_attempt_id",
        "provider_generation_id",
        "http_status",
        "latency_ms",
    }
)
PROVIDER_FIELDS = frozenset(
    {
        "schema_version",
        "source_receipt_id",
        "provider_generation_id",
        "provider",
        "model",
        "observed_at",
        "outcome",
        "provider_cost_usd",
        "provider_attempt_id",
        "currency",
    }
)
PROVIDER_ENVELOPE_FIELDS = frozenset({"schema_version", "records", "provider_records"})
INVOICE_FIELDS = frozenset(
    {
        "schema_version",
        "invoice_id",
        "invoice_line_id",
        "period_start",
        "period_end",
        "timezone",
        "currency",
        "invoice_amount",
        "line_amount",
        "provider_generation_id",
        "provider",
        "model",
    }
)
_WINDOWS_RESERVED = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{index}" for index in range(1, 10)}
    | {f"LPT{index}" for index in range(1, 10)}
)


class AuditError(Exception):
    """Contract/input error safe to show as a one-line diagnostic."""


def content_key(parts: list[Any]) -> str:
    return json.dumps(parts, ensure_ascii=False, separators=(",", ":"))


def decimal_key(value: Decimal | None) -> str | None:
    if value is None:
        return None
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


@dataclass(frozen=True)
class Policy:
    policy_version: str
    currency: str
    unit_price: str
    unit_price_dec: Decimal
    rounding: str
    period_start: datetime
    period_end: datetime
    period_start_text: str
    period_end_text: str
    timezone: str
    row_no: int = 1


@dataclass(frozen=True)
class AppRow:
    row_no: int
    source_receipt_id: str
    source_event_id: str
    logical_request_id: str
    occurred_at: datetime
    occurred_text: str
    timezone: str
    outcome: str
    provider: str
    model: str
    provider_attempt_id: str | None
    provider_generation_id: str | None
    http_status: int | None
    latency_ms: int | None

    def content_key(self) -> str:
        return content_key(
            [
                self.source_event_id,
                self.logical_request_id,
                self.occurred_at.astimezone(UTC).isoformat(),
                self.timezone,
                self.outcome,
                self.provider,
                self.model,
                self.provider_attempt_id,
                self.provider_generation_id,
                self.http_status,
                self.latency_ms,
            ]
        )


@dataclass(frozen=True)
class ProviderRow:
    row_no: int
    source_receipt_id: str
    provider_generation_id: str
    provider: str
    model: str
    observed_at: datetime
    observed_text: str
    outcome: str
    provider_cost_usd: str | None
    provider_cost_dec: Decimal | None
    provider_attempt_id: str | None
    currency: str

    def content_key(self) -> str:
        return content_key(
            [
                self.source_receipt_id,
                self.provider_generation_id,
                self.provider,
                self.model,
                self.observed_at.astimezone(UTC).isoformat(),
                self.outcome,
                decimal_key(self.provider_cost_dec),
                self.provider_attempt_id,
                self.currency,
            ]
        )


@dataclass(frozen=True)
class InvoiceRow:
    row_no: int
    invoice_id: str
    invoice_line_id: str
    period_start: datetime
    period_end: datetime
    period_start_text: str
    period_end_text: str
    timezone: str
    currency: str
    invoice_amount: str
    invoice_amount_dec: Decimal
    line_amount: str | None
    line_amount_dec: Decimal | None
    provider_generation_id: str | None
    provider: str | None
    model: str | None

    def content_key(self) -> str:
        return content_key(
            [
                self.invoice_id,
                self.invoice_line_id,
                self.period_start.astimezone(UTC).isoformat(),
                self.period_end.astimezone(UTC).isoformat(),
                self.timezone,
                self.currency,
                decimal_key(self.invoice_amount_dec),
                decimal_key(self.line_amount_dec),
                self.provider_generation_id,
                self.provider,
                self.model,
            ]
        )


def field_label(field: str, declared: frozenset[str] | set[str]) -> str:
    if field in declared:
        return f"field {field}"
    return "undeclared field"


def _validate_local_path(path: str, role: str) -> None:
    if not isinstance(path, str) or path == "":
        raise AuditError(f"{role}: path is empty")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in path):
        raise AuditError(f"{role}: path contains control characters")
    if re.match(r"^\s*[A-Za-z][A-Za-z0-9+.-]*://", path):
        raise AuditError(f"{role}: URLs are not supported")
    if path.startswith(("\\\\", "//")):
        raise AuditError(f"{role}: UNC and device paths are not supported")
    for index, part in enumerate(re.split(r"[\\/]+", path)):
        if not part:
            continue
        if ":" in part and not (index == 0 and re.fullmatch(r"[A-Za-z]:", part)):
            raise AuditError(
                f"{role}: alternate data streams and invalid drive paths are not supported"
            )
        if part not in (".", "..") and part.endswith((".", " ")):
            raise AuditError(f"{role}: trailing dots and spaces are not supported")
        base = part.split(".", 1)[0].rstrip(" ").upper()
        if base in _WINDOWS_RESERVED:
            raise AuditError(f"{role}: device paths are not supported")


def load_text(path: str, role: str, extensions: tuple[str, ...]) -> tuple[bytes, str]:
    _validate_local_path(path, role)
    file_path = Path(path)
    if file_path.suffix.lower() not in extensions:
        raise AuditError(f"{role}: unsupported file extension")
    try:
        if not file_path.is_file():
            raise AuditError(f"{role}: input file is missing or unreadable")
        if file_path.stat().st_size > MAX_FILE_BYTES:
            raise AuditError(f"{role}: file exceeds 256 MiB limit")
        data = file_path.read_bytes()
    except AuditError:
        raise
    except OSError as exc:
        raise AuditError(f"{role}: input file is missing or unreadable") from exc
    if len(data) > MAX_FILE_BYTES:
        raise AuditError(f"{role}: file exceeds 256 MiB limit")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise AuditError(f"{role}: input is not valid UTF-8") from exc
    return data, text


def parse_timestamp(value: Any, role: str, row_no: int, field: str) -> tuple[datetime, str]:
    if not isinstance(value, str) or not value:
        raise AuditError(f"{role} row {row_no} field {field}: missing or invalid timestamp")
    if not validate_rfc3339(value) or value.endswith("-00:00"):
        raise AuditError(
            f"{role} row {row_no} field {field}: invalid or ambiguous RFC 3339 timestamp"
        )
    fractional = re.search(
        r"T[0-9]{2}:[0-9]{2}:[0-9]{2}\.([0-9]+)(?:Z|[+-][0-9]{2}:[0-9]{2})$", value
    )
    if fractional and len(fractional.group(1)) > 6 and fractional.group(1)[6:].strip("0"):
        raise AuditError(
            f"{role} row {row_no} field {field}: fractional seconds beyond microseconds "
            "are not supported; reduce nanoseconds before export"
        )
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise AuditError(f"{role} row {row_no} field {field}: invalid timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise AuditError(
            f"{role} row {row_no} field {field}: timestamp requires an explicit offset"
        )
    return parsed, value


def parse_zone(value: Any, role: str, row_no: int, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise AuditError(f"{role} row {row_no} field {field}: missing timezone")
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise AuditError(f"{role} row {row_no} field {field}: unknown timezone") from exc
    return value


def parse_money(
    value: Any,
    role: str,
    row_no: int,
    field: str,
    *,
    required: bool,
) -> tuple[str | None, Decimal | None]:
    if value is None or value == "":
        if required:
            raise AuditError(f"{role} row {row_no} field {field}: missing required field")
        return None, None
    if not isinstance(value, str):
        raise AuditError(f"{role} row {row_no} field {field}: money must be a string")
    if not MONEY_RE.fullmatch(value):
        raise AuditError(f"{role} row {row_no} field {field}: malformed money")
    try:
        dec = Decimal(value)
    except InvalidOperation as exc:
        raise AuditError(f"{role} row {row_no} field {field}: malformed money") from exc
    return value, dec


def req_str(record: dict[str, Any], field: str, role: str, row_no: int) -> str:
    value = record.get(field)
    if value is None or value == "" or not isinstance(value, str) or not value.strip():
        raise AuditError(f"{role} row {row_no} field {field}: missing required field")
    return value


def opt_str(record: dict[str, Any], field: str, role: str, row_no: int) -> str | None:
    value = record.get(field)
    if value is None or value == "":
        return None
    if not isinstance(value, str) or not value.strip():
        raise AuditError(f"{role} row {row_no} field {field}: invalid field type")
    return value


def check_schema(record: dict[str, Any], expected: str, role: str, row_no: int) -> None:
    value = record.get("schema_version")
    if value is None or value == "":
        raise AuditError(f"{role} row {row_no} field schema_version: missing required field")
    if not isinstance(value, str):
        raise AuditError(f"{role} row {row_no} field schema_version: invalid field type")
    if value != expected:
        raise AuditError(f"{role} row {row_no} field schema_version: unsupported schema_version")


def opt_int(
    record: dict[str, Any],
    field: str,
    role: str,
    row_no: int,
    *,
    allow_string: bool = False,
) -> int | None:
    value = record.get(field)
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise AuditError(f"{role} row {row_no} field {field}: invalid field type")
    if isinstance(value, int):
        parsed = value
    elif allow_string and isinstance(value, str) and re.fullmatch(r"(0|[1-9][0-9]*)", value):
        if len(value) > 19:
            raise AuditError(
                f"{role} row {row_no} field {field}: integer outside signed 64-bit range"
            )
        parsed = int(value)
    else:
        raise AuditError(f"{role} row {row_no} field {field}: invalid field type")
    if not -(2**63) <= parsed <= 2**63 - 1:
        raise AuditError(f"{role} row {row_no} field {field}: integer outside signed 64-bit range")
    return parsed


def opt_http_status(
    record: dict[str, Any], role: str, row_no: int, *, allow_string: bool = False
) -> int | None:
    value = opt_int(record, "http_status", role, row_no, allow_string=allow_string)
    if value is not None and not 100 <= value <= 599:
        raise AuditError(f"{role} row {row_no} field http_status: invalid http_status")
    return value


class _DuplicateKey(Exception):
    pass


class _BadConstant(Exception):
    pass


def _pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateKey(key)
        result[key] = value
    return result


def _has_surrogate(value: str) -> bool:
    return any(0xD800 <= ord(char) <= 0xDFFF for char in value)


def _validate_json_strings(
    obj: Any, role: str, row_no: int, declared: frozenset[str] | set[str]
) -> None:
    stack: list[tuple[Any, str | None]] = [(obj, None)]
    while stack:
        value, key = stack.pop()
        if isinstance(value, str):
            if _has_surrogate(value):
                label = field_label(key, declared) if key is not None else "field record"
                raise AuditError(f"{role} row {row_no} {label}: invalid Unicode surrogate")
        elif isinstance(value, list):
            for item in value:
                stack.append((item, key))
        elif isinstance(value, dict):
            for child_key, child_value in value.items():
                if isinstance(child_key, str) and _has_surrogate(child_key):
                    raise AuditError(
                        f"{role} row {row_no} undeclared field: invalid Unicode surrogate"
                    )
                stack.append((child_value, child_key))


def loads_json(
    text: str, role: str, row_no: int, declared: frozenset[str] | set[str] = frozenset()
) -> Any:
    def _constant(_: str) -> Any:
        raise _BadConstant()

    try:
        parsed = json.loads(text, object_pairs_hook=_pairs, parse_constant=_constant)
    except _DuplicateKey as exc:
        key = str(exc.args[0]) if exc.args else ""
        raise AuditError(
            f"{role} row {row_no} {field_label(key, declared)}: duplicate JSON key"
        ) from exc
    except _BadConstant as exc:
        raise AuditError(f"{role} row {row_no} field record: non-finite JSON number") from exc
    except RecursionError as exc:
        raise AuditError(f"{role} row {row_no} field record: JSON nesting is too deep") from exc
    except json.JSONDecodeError as exc:
        raise AuditError(f"{role} row {exc.lineno or row_no} field record: malformed JSON") from exc
    except (ValueError, TypeError) as exc:
        raise AuditError(
            f"{role} row {row_no} field record: malformed JSON or integer literal too long"
        ) from exc
    _validate_json_strings(parsed, role, row_no, declared)
    return parsed


def _csv_physical_lines(text: str) -> list[str]:
    segments = text.split("\n")
    lines: list[str] = []
    for index, segment in enumerate(segments):
        if index == len(segments) - 1 and segment == "":
            break
        lines.append(segment + ("\n" if index < len(segments) - 1 else ""))
    return lines


class _LineTracker:
    def __init__(self, lines: list[str]) -> None:
        self.lines = lines
        self.index = 0

    def __iter__(self) -> _LineTracker:
        return self

    def __next__(self) -> str:
        if self.index >= len(self.lines):
            raise StopIteration
        line = self.lines[self.index]
        self.index += 1
        return line


def csv_rows(
    text: str,
    role: str,
    required_headers: set[str],
    *,
    allowed_headers: frozenset[str] | None = None,
    sensitive_headers: frozenset[str] = frozenset(),
) -> list[tuple[int, dict[str, str]]]:
    if text == "":
        return []
    lines = _csv_physical_lines(text)
    byte_lengths = [len(line.encode("utf-8")) for line in lines]
    tracker = _LineTracker(lines)
    previous_limit = csv.field_size_limit(MAX_RECORD_BYTES + 1)
    try:
        reader = csv.reader(tracker, strict=True)

        def _consumed_bytes(start: int, end: int) -> int:
            if end <= start:
                return 0
            total = sum(byte_lengths[start:end])
            last = lines[end - 1]
            if last.endswith("\r\n"):
                total -= 2
            elif last.endswith(("\n", "\r")):
                total -= 1
            return total

        header_start = tracker.index
        try:
            header = next(reader, None)
        except csv.Error as exc:
            if "field larger" in str(exc).lower():
                raise AuditError(f"{role} row 1 field record: record exceeds 1 MiB limit") from exc
            raise AuditError(f"{role} row 1 field row: malformed CSV") from exc
        header_end = tracker.index
        if _consumed_bytes(header_start, header_end) > MAX_RECORD_BYTES:
            raise AuditError(f"{role} row 1 field record: record exceeds 1 MiB limit")
        if header is None:
            return []
        if len(set(header)) != len(header) or any(not name for name in header):
            raise AuditError(f"{role} row 1 field header: duplicate or blank CSV header")
        missing = sorted(required_headers - set(header))
        if missing:
            raise AuditError(f"{role} row 1 field {missing[0]}: missing required header")
        if allowed_headers is not None:
            for name in header:
                if name in sensitive_headers:
                    raise AuditError(f"{role} row 1 undeclared field: forbidden sensitive field")
                if name not in allowed_headers:
                    raise AuditError(f"{role} row 1 undeclared field: unsupported field")
        rows: list[tuple[int, dict[str, str]]] = []
        while True:
            record_start = tracker.index
            try:
                row = next(reader, None)
            except csv.Error as exc:
                if "field larger" in str(exc).lower():
                    raise AuditError(
                        f"{role} row {reader.line_num} field record: record exceeds 1 MiB limit"
                    ) from exc
                raise AuditError(f"{role} row {reader.line_num} field row: malformed CSV") from exc
            if row is None:
                break
            record_end = tracker.index
            row_no = reader.line_num
            if _consumed_bytes(record_start, record_end) > MAX_RECORD_BYTES:
                raise AuditError(f"{role} row {row_no} field record: record exceeds 1 MiB limit")
            if len(row) != len(header):
                raise AuditError(f"{role} row {row_no} field row: wrong number of CSV columns")
            if len(rows) >= MAX_ROWS:
                raise AuditError(f"{role} row {row_no} field rows: row limit exceeded")
            rows.append((row_no, dict(zip(header, row, strict=True))))
        return rows
    finally:
        csv.field_size_limit(previous_limit)
