"""Narrow, fixture-verified local export adapters for METERPROOF Lite (L2.1)."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

from . import _adapter_io
from .adapters import AuditError
from .report import fmt12

OPENROUTER_FORMAT = "openrouter_generations.v1"
LITELLM_FORMAT = "litellm_spend_logs.v1"
CLI_FORMAT_ALIASES = {
    "openrouter-generations": OPENROUTER_FORMAT,
    "openrouter_generations.v1": OPENROUTER_FORMAT,
    "litellm-spend-logs": LITELLM_FORMAT,
    "litellm_spend_logs.v1": LITELLM_FORMAT,
}
CLI_TARGET_ALIASES = {
    "provider-records": "provider-records",
    "provider_records.v1": "provider-records",
    "app-logs": "app-logs",
    "app_logs.v1": "app-logs",
}
TARGETS = ("provider-records", "app-logs")
SENSITIVE_FIELDS = frozenset(
    {"prompt", "completion", "messages", "api_key", "authorization", "headers"}
)
OPENROUTER_FIELDS = frozenset(
    {
        "id",
        "model",
        "created_at",
        "total_cost",
        "provider_attempt_id",
        "logical_request_id",
        "status",
        "cancelled",
        "upstream_id",
    }
)
OPENROUTER_STATUSES = frozenset({"completed", "settled", "cancelled"})
LITELLM_REQUIRED_FIELDS = (
    "request_id",
    "call_type",
    "startTime",
    "endTime",
    "model",
    "custom_llm_provider",
    "status",
)
LITELLM_OPTIONAL_FIELDS = (
    "spend",
    "logical_request_id",
    "provider_attempt_id",
    "provider_generation_id",
    "timezone",
)
LITELLM_FIELDS = frozenset(("format_version", *LITELLM_REQUIRED_FIELDS, *LITELLM_OPTIONAL_FIELDS))
LITELLM_CSV_REQUIRED_HEADERS = frozenset(("format_version", *LITELLM_REQUIRED_FIELDS))
LITELLM_STATUS_OUTCOMES = {
    "success": "APP_OBSERVED_SUCCESS",
    "failure": "APP_OBSERVED_FAILURE",
    "timeout": "UNKNOWN_PROVIDER_OUTCOME",
}


def _metadata(
    *,
    records_read: int,
    converted: int,
    skipped: int,
    duplicates_ignored: int,
    timeouts: int,
    unattributed_timeouts: int,
) -> dict[str, int]:
    return {
        "records_read": records_read,
        "converted": converted,
        "skipped": skipped,
        "duplicates_ignored": duplicates_ignored,
        "timeouts": timeouts,
        "unattributed_timeouts": unattributed_timeouts,
    }


def _reject_unsupported_fields(
    record: dict[str, Any], allowed: frozenset[str], role: str, row_no: int
) -> None:
    for key in record:
        if not isinstance(key, str) or key not in allowed:
            raise AuditError(f"{role} row {row_no} undeclared field: unsupported field")


def _reject_control_chars(value: str | None, role: str, row_no: int, field: str) -> None:
    if value is None:
        return
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise AuditError(f"{role} row {row_no} field {field}: control characters are not supported")


def _load_envelope_records(
    path: str,
    *,
    role: str,
    expected_format: str,
    declared_fields: frozenset[str],
) -> list[tuple[int, dict[str, Any]]]:
    _, text = _adapter_io.load_text(path, role, (".json",))
    envelope_fields = frozenset({"format", "records"})
    obj = _adapter_io.loads_json(text, role, 1, declared_fields | envelope_fields)
    if not isinstance(obj, dict):
        raise AuditError(f"{role} row 1 field record: expected JSON envelope object")
    for key in obj:
        if key not in envelope_fields:
            raise AuditError(f"{role} row 1 undeclared field: unsupported envelope field")
    if "format" not in obj:
        raise AuditError(f"{role} row 1 field format: missing required field")
    if not isinstance(obj["format"], str):
        raise AuditError(f"{role} row 1 field format: invalid field type")
    if obj["format"] != expected_format:
        raise AuditError(f"{role} row 1 field format: unsupported format")
    if "records" not in obj:
        raise AuditError(f"{role} row 1 field records: missing required field")
    raw_records = obj["records"]
    if not isinstance(raw_records, list):
        raise AuditError(f"{role} row 1 field records: expected JSON array")
    if len(raw_records) > _adapter_io.MAX_ROWS:
        raise AuditError(f"{role} row 1 field rows: row limit exceeded")
    loaded: list[tuple[int, dict[str, Any]]] = []
    for index, item in enumerate(raw_records, start=1):
        if not isinstance(item, dict):
            raise AuditError(f"{role} row {index} field record: expected JSON object")
        compact = json.dumps(item, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(compact) > _adapter_io.MAX_RECORD_BYTES:
            raise AuditError(
                f"{role} row {index} field record: compact JSON record exceeds 1 MiB limit"
            )
        loaded.append((index, item))
    return loaded


def _parse_status_value(record: dict[str, Any], role: str, row_no: int) -> str:
    value = record.get("status")
    if value is None or value == "":
        return "completed"
    if not isinstance(value, str):
        raise AuditError(f"{role} row {row_no} field status: invalid field type")
    if value not in OPENROUTER_STATUSES:
        raise AuditError(f"{role} row {row_no} field status: unsupported status")
    return value


def convert_openrouter_generations(
    path: str,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Convert a verified openrouter_generations.v1 JSON envelope to provider_records.v1."""
    role = "openrouter_generations"
    raw_records = _load_envelope_records(
        path,
        role=role,
        expected_format=OPENROUTER_FORMAT,
        declared_fields=OPENROUTER_FIELDS,
    )
    records: list[dict[str, Any]] = []
    seen: dict[str, str] = {}
    duplicates = 0
    for row_no, record in raw_records:
        for key in record:
            if isinstance(key, str) and key in SENSITIVE_FIELDS:
                raise AuditError(f"{role} row {row_no} undeclared field: forbidden sensitive field")
        _reject_unsupported_fields(record, OPENROUTER_FIELDS, role, row_no)
        gen_id = _adapter_io.req_str(record, "id", role, row_no)
        _reject_control_chars(gen_id, role, row_no, "id")
        model = _adapter_io.req_str(record, "model", role, row_no)
        _, observed_text = _adapter_io.parse_timestamp(
            record.get("created_at"), role, row_no, "created_at"
        )
        _, cost_dec = _adapter_io.parse_money(
            record.get("total_cost"), role, row_no, "total_cost", required=True
        )
        assert cost_dec is not None
        cancelled = record.get("cancelled")
        if cancelled is None:
            cancelled = False
        elif not isinstance(cancelled, bool):
            raise AuditError(f"{role} row {row_no} field cancelled: invalid field type")
        status_raw = record.get("status")
        status = _parse_status_value(record, role, row_no)
        if cancelled and status_raw not in (None, "") and status in ("completed", "settled"):
            raise AuditError(
                f"{role} row {row_no} field status: cancelled=true conflicts with completed or "
                "settled status"
            )
        attempt = _adapter_io.opt_str(record, "provider_attempt_id", role, row_no)
        _reject_control_chars(attempt, role, row_no, "provider_attempt_id")
        logical = _adapter_io.opt_str(record, "logical_request_id", role, row_no)
        _reject_control_chars(logical, role, row_no, "logical_request_id")
        _adapter_io.opt_str(record, "upstream_id", role, row_no)
        not_billed = bool(cancelled) and cost_dec == 0
        output: dict[str, Any] = {
            "schema_version": "provider_records.v1",
            "source_receipt_id": f"or-gen-{gen_id}",
            "provider_generation_id": gen_id,
            "provider": "openrouter",
            "model": model,
            "observed_at": observed_text,
            "outcome": (
                "PROVIDER_CONFIRMED_NOT_BILLED" if not_billed else "PROVIDER_CONFIRMED_BILLED"
            ),
            "provider_cost_usd": None if not_billed else fmt12(cost_dec),
            "provider_attempt_id": attempt,
            "currency": "USD",
        }
        signature = json.dumps(output, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        if gen_id in seen:
            if seen[gen_id] != signature:
                raise AuditError(f"{role} row {row_no} field id: duplicate conflicting id")
            duplicates += 1
            continue
        seen[gen_id] = signature
        records.append(output)
    metadata = _metadata(
        records_read=len(raw_records),
        converted=len(records),
        skipped=len(raw_records) - len(records),
        duplicates_ignored=duplicates,
        timeouts=0,
        unattributed_timeouts=0,
    )
    return records, metadata


def _load_litellm_rows(path: str) -> list[tuple[int, dict[str, Any]]]:
    role = "litellm_spend_logs"
    suffix = Path(path).suffix.lower()
    if suffix == ".json":
        _adapter_io._validate_local_path(path, role)
        return _load_envelope_records(
            path,
            role=role,
            expected_format=LITELLM_FORMAT,
            declared_fields=LITELLM_FIELDS,
        )
    _, text = _adapter_io.load_text(path, role, (".jsonl", ".ndjson", ".csv"))
    if suffix == ".csv":
        if text == "":
            return []
        rows = _adapter_io.csv_rows(
            text,
            role,
            set(LITELLM_CSV_REQUIRED_HEADERS),
            allowed_headers=LITELLM_FIELDS,
            sensitive_headers=SENSITIVE_FIELDS,
        )
        return rows
    raw_lines = text.split("\n")
    if raw_lines and raw_lines[-1] == "":
        raw_lines.pop()
    loaded: list[tuple[int, dict[str, Any]]] = []
    for line_no, raw_line in enumerate(raw_lines, start=1):
        line = raw_line.removesuffix("\r")
        if len(line.encode("utf-8")) > _adapter_io.MAX_RECORD_BYTES:
            raise AuditError(f"{role} row {line_no} field record: record exceeds 1 MiB limit")
        if line_no > _adapter_io.MAX_ROWS:
            raise AuditError(f"{role} row {line_no} field rows: row limit exceeded")
        if not line.strip():
            raise AuditError(f"{role} row {line_no} field record: malformed JSON")
        obj = _adapter_io.loads_json(line, role, line_no, LITELLM_FIELDS)
        if not isinstance(obj, dict):
            raise AuditError(f"{role} row {line_no} field record: expected JSON object")
        loaded.append((line_no, obj))
    return loaded


def _check_litellm_format_version(
    record: dict[str, Any], role: str, row_no: int, *, required: bool
) -> None:
    if "format_version" not in record:
        if required:
            raise AuditError(f"{role} row {row_no} field format_version: missing required field")
        return
    value = record.get("format_version")
    if value is None or value == "":
        raise AuditError(f"{role} row {row_no} field format_version: missing required field")
    if not isinstance(value, str):
        raise AuditError(f"{role} row {row_no} field format_version: invalid field type")
    if value != LITELLM_FORMAT:
        raise AuditError(f"{role} row {row_no} field format_version: unsupported format_version")


def _litellm_timezone(record: dict[str, Any], role: str, row_no: int) -> str:
    value = record.get("timezone")
    if value is None or value == "":
        return "UTC"
    if not isinstance(value, str):
        raise AuditError(f"{role} row {row_no} field timezone: invalid field type")
    return _adapter_io.parse_zone(value, role, row_no, "timezone")


def _normalize_litellm_row(
    record: dict[str, Any],
    row_no: int,
    *,
    format_version_required: bool,
) -> dict[str, Any]:
    role = "litellm_spend_logs"
    for key in record:
        if isinstance(key, str) and key in SENSITIVE_FIELDS:
            raise AuditError(f"{role} row {row_no} undeclared field: forbidden sensitive field")
    _reject_unsupported_fields(record, LITELLM_FIELDS, role, row_no)
    _check_litellm_format_version(record, role, row_no, required=format_version_required)
    request_id = _adapter_io.req_str(record, "request_id", role, row_no)
    _reject_control_chars(request_id, role, row_no, "request_id")
    call_type = _adapter_io.req_str(record, "call_type", role, row_no)
    start, start_text = _adapter_io.parse_timestamp(
        record.get("startTime"), role, row_no, "startTime"
    )
    end, end_text = _adapter_io.parse_timestamp(record.get("endTime"), role, row_no, "endTime")
    if end < start:
        raise AuditError(f"{role} row {row_no} field endTime: endTime must not precede startTime")
    model = _adapter_io.req_str(record, "model", role, row_no)
    provider = _adapter_io.req_str(record, "custom_llm_provider", role, row_no)
    status = _adapter_io.req_str(record, "status", role, row_no)
    if status not in LITELLM_STATUS_OUTCOMES:
        raise AuditError(f"{role} row {row_no} field status: unsupported status")
    _, spend_dec = _adapter_io.parse_money(
        record.get("spend"), role, row_no, "spend", required=False
    )
    logical = _adapter_io.opt_str(record, "logical_request_id", role, row_no)
    _reject_control_chars(logical, role, row_no, "logical_request_id")
    attempt = _adapter_io.opt_str(record, "provider_attempt_id", role, row_no)
    _reject_control_chars(attempt, role, row_no, "provider_attempt_id")
    generation = _adapter_io.opt_str(record, "provider_generation_id", role, row_no)
    _reject_control_chars(generation, role, row_no, "provider_generation_id")
    timezone = _litellm_timezone(record, role, row_no)
    return {
        "request_id": request_id,
        "call_type": call_type,
        "start_text": start_text,
        "end_text": end_text,
        "model": model,
        "provider": provider,
        "status": status,
        "outcome": LITELLM_STATUS_OUTCOMES[status],
        "spend_dec": spend_dec,
        "logical_request_id": logical,
        "provider_attempt_id": attempt,
        "provider_generation_id": generation,
        "timezone": timezone,
    }


def _normalized_signature(row: dict[str, Any]) -> str:
    encoded = {**row, "spend_dec": _adapter_io.decimal_key(row["spend_dec"])}
    return json.dumps(encoded, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def convert_litellm_spend_logs(
    path: str, *, target: str
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Convert verified litellm_spend_logs.v1 JSONL/CSV/envelope records."""
    if target not in TARGETS:
        raise AuditError("convert: unsupported target")
    role = "litellm_spend_logs"
    raw_rows = _load_litellm_rows(path)
    suffix = Path(path).suffix.lower()
    envelope = suffix == ".json"
    normalized: list[dict[str, Any]] = []
    row_numbers: dict[str, int] = {}
    seen: dict[str, str] = {}
    duplicates = 0
    for row_no, record in raw_rows:
        row = _normalize_litellm_row(record, row_no, format_version_required=not envelope)
        signature = _normalized_signature(row)
        request_id = row["request_id"]
        if request_id in seen:
            if seen[request_id] != signature:
                raise AuditError(f"{role} row {row_no} field request_id: duplicate conflicting id")
            duplicates += 1
            continue
        seen[request_id] = signature
        row_numbers[request_id] = row_no
        normalized.append(row)
    timeouts = sum(1 for row in normalized if row["status"] == "timeout")
    unattributed_timeouts = sum(
        1
        for row in normalized
        if row["status"] == "timeout" and row["provider_generation_id"] is None
    )
    if target == "app-logs":
        output: list[dict[str, Any]] = []
        for row in normalized:
            request_id = row["request_id"]
            app: dict[str, Any] = {
                "schema_version": "app_logs.v1",
                "source_receipt_id": f"litellm-{request_id}",
                "source_event_id": f"litellm-{request_id}",
                "logical_request_id": row["logical_request_id"] or request_id,
                "occurred_at": row["start_text"],
                "timezone": row["timezone"],
                "outcome": row["outcome"],
                "provider": row["provider"],
                "model": row["model"],
                "provider_attempt_id": row["provider_attempt_id"]
                or f"litellm-attempt-{request_id}",
            }
            if row["provider_generation_id"] is not None:
                app["provider_generation_id"] = row["provider_generation_id"]
            output.append(app)
        metadata = _metadata(
            records_read=len(raw_rows),
            converted=len(output),
            skipped=len(raw_rows) - len(output),
            duplicates_ignored=duplicates,
            timeouts=timeouts,
            unattributed_timeouts=unattributed_timeouts,
        )
        return output, metadata
    provider_output: list[dict[str, Any]] = []
    generation_requests: dict[str, str] = {}
    for row in normalized:
        generation = row["provider_generation_id"]
        spend_dec: Decimal | None = row["spend_dec"]
        if generation is None or spend_dec is None:
            continue
        request_id = row["request_id"]
        prior_request = generation_requests.get(generation)
        if prior_request is not None and prior_request != request_id:
            raise AuditError(
                f"{role} row {row_numbers[request_id]}: "
                "duplicate conflicting provider_generation_id"
            )
        generation_requests[generation] = request_id
        provider_record: dict[str, Any] = {
            "schema_version": "provider_records.v1",
            "source_receipt_id": f"litellm-prov-{request_id}",
            "provider_generation_id": generation,
            "provider": row["provider"],
            "model": row["model"],
            "observed_at": row["end_text"],
            "outcome": "PROVIDER_CONFIRMED_BILLED",
            "provider_cost_usd": fmt12(spend_dec),
            "currency": "USD",
        }
        if row["provider_attempt_id"] is not None:
            provider_record["provider_attempt_id"] = row["provider_attempt_id"]
        provider_output.append(provider_record)
    metadata = _metadata(
        records_read=len(raw_rows),
        converted=len(provider_output),
        skipped=len(raw_rows) - len(provider_output),
        duplicates_ignored=duplicates,
        timeouts=timeouts,
        unattributed_timeouts=unattributed_timeouts,
    )
    return provider_output, metadata


def normalize_format(format_name: str) -> str:
    if not isinstance(format_name, str):
        raise AuditError("convert: unsupported format")
    canonical = CLI_FORMAT_ALIASES.get(format_name)
    if canonical is None:
        raise AuditError("convert: unsupported format")
    return canonical


def normalize_target(target: str) -> str:
    if not isinstance(target, str):
        raise AuditError("convert: unsupported target")
    canonical = CLI_TARGET_ALIASES.get(target)
    if canonical is None:
        raise AuditError("convert: unsupported target")
    return canonical


def convert_export_data(
    format_name: str, input_path: str, target: str
) -> tuple[list[dict[str, Any]], dict[str, int], str, str]:
    canonical_format = normalize_format(format_name)
    canonical_target = normalize_target(target)
    if canonical_format == OPENROUTER_FORMAT:
        if canonical_target != "provider-records":
            raise AuditError("convert: unsupported format/target combination")
        records, metadata = convert_openrouter_generations(input_path)
        return records, metadata, canonical_format, canonical_target
    if canonical_format == LITELLM_FORMAT:
        records, metadata = convert_litellm_spend_logs(input_path, target=canonical_target)
        return records, metadata, canonical_format, canonical_target
    raise AuditError("convert: unsupported format")


def records_to_bytes(target: str, records: list[dict[str, Any]]) -> bytes:
    canonical_target = normalize_target(target)
    if canonical_target == "app-logs":
        return "".join(
            json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n"
            for record in records
        ).encode("utf-8")
    document = {"schema_version": "provider_records.v1", "records": records}
    return (json.dumps(document, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def convert_to_bytes(
    format_name: str, input_path: str, target: str
) -> tuple[bytes, dict[str, int], str, str]:
    records, metadata, canonical_format, canonical_target = convert_export_data(
        format_name, input_path, target
    )
    return (
        records_to_bytes(canonical_target, records),
        metadata,
        canonical_format,
        canonical_target,
    )
