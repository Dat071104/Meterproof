"""Local input adapter contracts for METERPROOF Lite (L1.1)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from . import _adapter_io
from ._adapter_io import (
    APP_FIELDS,
    APP_OUTCOMES,
    MAX_FILE_BYTES,
    MAX_RECORD_BYTES,
    MAX_ROWS,
    MONEY_RE,
    POLICY_FIELDS,
    PROVIDER_ENVELOPE_FIELDS,
    PROVIDER_FIELDS,
    PROVIDER_OUTCOMES,
    AppRow,
    AuditError,
    InvoiceRow,
    Policy,
    ProviderRow,
    check_schema,
    csv_rows,
    load_text,
    loads_json,
    opt_http_status,
    opt_int,
    opt_str,
    parse_money,
    parse_timestamp,
    parse_zone,
    req_str,
)

__all__ = [
    "APP_OUTCOMES",
    "MAX_FILE_BYTES",
    "MAX_RECORD_BYTES",
    "MAX_ROWS",
    "MONEY_RE",
    "POLICY_FIELDS",
    "PROVIDER_OUTCOMES",
    "AppRow",
    "AuditError",
    "InvoiceRow",
    "Policy",
    "ProviderRow",
    "parse_app_logs",
    "parse_invoice",
    "parse_policy",
    "parse_provider_records",
]


def parse_policy(path: str) -> tuple[Policy, str]:
    data, text = load_text(path, "policy", (".json",))
    obj = loads_json(text, "policy", 1, POLICY_FIELDS)
    if not isinstance(obj, dict):
        raise AuditError("policy row 1 field record: expected JSON object")
    extra = sorted(set(obj) - POLICY_FIELDS)
    if extra:
        raise AuditError("policy row 1 undeclared field: undeclared field")
    check_schema(obj, "policy.v1", "policy", 1)
    version = req_str(obj, "policy_version", "policy", 1)
    if obj.get("currency") != "USD":
        raise AuditError("policy row 1 field currency: unsupported currency")
    unit_price, unit_dec = parse_money(
        obj.get("unit_price"), "policy", 1, "unit_price", required=True
    )
    assert unit_price is not None and unit_dec is not None
    if obj.get("rounding") != "ROUND_HALF_EVEN":
        raise AuditError("policy row 1 field rounding: unsupported rounding")
    start, start_text = parse_timestamp(obj.get("period_start"), "policy", 1, "period_start")
    end, end_text = parse_timestamp(obj.get("period_end"), "policy", 1, "period_end")
    if not start < end:
        raise AuditError("policy row 1 field period_start: period_start must precede period_end")
    tz = parse_zone(obj.get("timezone"), "policy", 1, "timezone")
    for optional in ("billing_period_id", "description"):
        if optional in obj and obj[optional] is not None and not isinstance(obj[optional], str):
            raise AuditError(f"policy row 1 field {optional}: invalid field type")
    for field in ("effective_from", "effective_to"):
        if field in obj and obj[field] not in (None, ""):
            eff, _ = parse_timestamp(obj[field], "policy", 1, field)
            if field == "effective_from" and eff > start:
                raise AuditError(
                    "policy row 1 field effective_from: effective window does not cover period"
                )
            if field == "effective_to" and eff < end:
                raise AuditError(
                    "policy row 1 field effective_to: effective window does not cover period"
                )
    policy = Policy(
        policy_version=version,
        currency="USD",
        unit_price=unit_price,
        unit_price_dec=unit_dec,
        rounding="ROUND_HALF_EVEN",
        period_start=start,
        period_end=end,
        period_start_text=start_text,
        period_end_text=end_text,
        timezone=tz,
    )
    return policy, hashlib.sha256(data).hexdigest()


def parse_app_logs(path: str) -> tuple[list[AppRow], str]:
    data, text = load_text(path, "app_logs", (".jsonl", ".ndjson", ".csv"))
    records: list[tuple[int, dict[str, Any]]] = []
    is_csv = Path(path).suffix.lower() == ".csv"
    if is_csv:
        required = {
            "schema_version",
            "source_receipt_id",
            "source_event_id",
            "logical_request_id",
            "occurred_at",
            "timezone",
            "outcome",
            "provider",
            "model",
        }
        records = csv_rows(text, "app_logs", required)
    elif text != "":
        raw_lines = text.split("\n")
        if raw_lines and raw_lines[-1] == "":
            raw_lines.pop()
        for line_no, raw_line in enumerate(raw_lines, start=1):
            line = raw_line.removesuffix("\r")
            if len(line.encode("utf-8")) > _adapter_io.MAX_RECORD_BYTES:
                raise AuditError(f"app_logs row {line_no} field record: record exceeds 1 MiB limit")
            if line_no > _adapter_io.MAX_ROWS:
                raise AuditError(f"app_logs row {line_no} field rows: row limit exceeded")
            if not line.strip():
                raise AuditError(f"app_logs row {line_no} field record: malformed JSON")
            obj = loads_json(line, "app_logs", line_no, APP_FIELDS)
            if not isinstance(obj, dict):
                raise AuditError(f"app_logs row {line_no} field record: expected JSON object")
            records.append((line_no, obj))
    rows: list[AppRow] = []
    for row_no, record in records:
        check_schema(record, "app_logs.v1", "app_logs", row_no)
        receipt = req_str(record, "source_receipt_id", "app_logs", row_no)
        event = req_str(record, "source_event_id", "app_logs", row_no)
        logical = req_str(record, "logical_request_id", "app_logs", row_no)
        occurred, occurred_text = parse_timestamp(
            record.get("occurred_at"), "app_logs", row_no, "occurred_at"
        )
        tz = parse_zone(record.get("timezone"), "app_logs", row_no, "timezone")
        outcome = req_str(record, "outcome", "app_logs", row_no)
        if outcome not in APP_OUTCOMES:
            raise AuditError(f"app_logs row {row_no} field outcome: unknown outcome")
        provider = req_str(record, "provider", "app_logs", row_no)
        model = req_str(record, "model", "app_logs", row_no)
        attempt = opt_str(record, "provider_attempt_id", "app_logs", row_no)
        if outcome != "REQUEST_INTENT" and attempt is None:
            raise AuditError(
                f"app_logs row {row_no} field provider_attempt_id: missing required field"
            )
        generation = opt_str(record, "provider_generation_id", "app_logs", row_no)
        status = opt_http_status(record, "app_logs", row_no, allow_string=is_csv)
        latency = opt_int(record, "latency_ms", "app_logs", row_no, allow_string=is_csv)
        if latency is not None and latency < 0:
            raise AuditError(f"app_logs row {row_no} field latency_ms: invalid field type")
        rows.append(
            AppRow(
                row_no=row_no,
                source_receipt_id=receipt,
                source_event_id=event,
                logical_request_id=logical,
                occurred_at=occurred,
                occurred_text=occurred_text,
                timezone=tz,
                outcome=outcome,
                provider=provider,
                model=model,
                provider_attempt_id=attempt,
                provider_generation_id=generation,
                http_status=status,
                latency_ms=latency,
            )
        )
    return rows, hashlib.sha256(data).hexdigest()


def parse_provider_records(path: str) -> tuple[list[ProviderRow], str]:
    data, text = load_text(path, "provider_records", (".json", ".csv"))
    records: list[tuple[int, dict[str, Any]]] = []
    if Path(path).suffix.lower() == ".csv":
        required = {
            "schema_version",
            "source_receipt_id",
            "provider_generation_id",
            "provider",
            "model",
            "observed_at",
            "outcome",
        }
        records = csv_rows(text, "provider_records", required)
    else:
        obj = loads_json(
            text,
            "provider_records",
            1,
            PROVIDER_FIELDS | PROVIDER_ENVELOPE_FIELDS,
        )
        if isinstance(obj, dict):
            has_records = "records" in obj
            has_provider_records = "provider_records" in obj
            if has_records and has_provider_records:
                raise AuditError(
                    "provider_records row 1 field records: both records and provider_records "
                    "envelopes are present"
                )
            if not (has_records or has_provider_records):
                raise AuditError(
                    "provider_records row 1 field record: expected JSON array or envelope"
                )
            if "schema_version" in obj:
                if not isinstance(obj["schema_version"], str):
                    raise AuditError(
                        "provider_records row 1 field schema_version: invalid field type"
                    )
                if obj["schema_version"] != "provider_records.v1":
                    raise AuditError(
                        "provider_records row 1 field schema_version: unsupported schema_version"
                    )
            key = "records" if has_records else "provider_records"
            payload = obj[key]
            if not isinstance(payload, list):
                raise AuditError(f"provider_records row 1 field {key}: expected JSON array")
            raw_records = payload
        elif isinstance(obj, list):
            raw_records = obj
        else:
            raise AuditError("provider_records row 1 field record: expected JSON array or envelope")
        if len(raw_records) > _adapter_io.MAX_ROWS:
            raise AuditError("provider_records row 1 field rows: row limit exceeded")
        for index, item in enumerate(raw_records, start=1):
            if not isinstance(item, dict):
                raise AuditError(f"provider_records row {index} field record: expected JSON object")
            compact = json.dumps(item, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            if len(compact) > _adapter_io.MAX_RECORD_BYTES:
                raise AuditError(
                    f"provider_records row {index} field record: compact JSON record exceeds "
                    "1 MiB limit"
                )
            records.append((index, item))
    rows: list[ProviderRow] = []
    for row_no, record in records:
        check_schema(record, "provider_records.v1", "provider_records", row_no)
        receipt = req_str(record, "source_receipt_id", "provider_records", row_no)
        generation = req_str(record, "provider_generation_id", "provider_records", row_no)
        provider = req_str(record, "provider", "provider_records", row_no)
        model = req_str(record, "model", "provider_records", row_no)
        observed, observed_text = parse_timestamp(
            record.get("observed_at"), "provider_records", row_no, "observed_at"
        )
        outcome = req_str(record, "outcome", "provider_records", row_no)
        if outcome not in PROVIDER_OUTCOMES:
            raise AuditError(f"provider_records row {row_no} field outcome: unknown outcome")
        currency = record.get("currency")
        if currency not in (None, "", "USD"):
            raise AuditError(f"provider_records row {row_no} field currency: unsupported currency")
        cost_value = record.get("provider_cost_usd")
        if outcome == "PROVIDER_CONFIRMED_BILLED":
            cost, cost_dec = parse_money(
                cost_value, "provider_records", row_no, "provider_cost_usd", required=True
            )
        else:
            if cost_value not in (None, ""):
                raise AuditError(
                    f"provider_records row {row_no} field provider_cost_usd: "
                    "not-billed record carries cost"
                )
            cost, cost_dec = None, None
        attempt = opt_str(record, "provider_attempt_id", "provider_records", row_no)
        rows.append(
            ProviderRow(
                row_no=row_no,
                source_receipt_id=receipt,
                provider_generation_id=generation,
                provider=provider,
                model=model,
                observed_at=observed,
                observed_text=observed_text,
                outcome=outcome,
                provider_cost_usd=cost,
                provider_cost_dec=cost_dec,
                provider_attempt_id=attempt,
                currency="USD",
            )
        )
    return rows, hashlib.sha256(data).hexdigest()


def parse_invoice(path: str) -> tuple[list[InvoiceRow], str]:
    data, text = load_text(path, "invoice", (".csv",))
    required = {
        "schema_version",
        "invoice_id",
        "invoice_line_id",
        "period_start",
        "period_end",
        "timezone",
        "currency",
        "invoice_amount",
    }
    rows: list[InvoiceRow] = []
    for row_no, record in csv_rows(text, "invoice", required):
        check_schema(record, "invoice_export.v1", "invoice", row_no)
        invoice_id = req_str(record, "invoice_id", "invoice", row_no)
        line_id = req_str(record, "invoice_line_id", "invoice", row_no)
        start, start_text = parse_timestamp(
            record.get("period_start"), "invoice", row_no, "period_start"
        )
        end, end_text = parse_timestamp(record.get("period_end"), "invoice", row_no, "period_end")
        if not start < end:
            raise AuditError(
                f"invoice row {row_no} field period_start: period_start must precede period_end"
            )
        tz = parse_zone(record.get("timezone"), "invoice", row_no, "timezone")
        if record.get("currency") != "USD":
            raise AuditError(f"invoice row {row_no} field currency: unsupported currency")
        amount, amount_dec = parse_money(
            record.get("invoice_amount"), "invoice", row_no, "invoice_amount", required=True
        )
        assert amount is not None and amount_dec is not None
        line_amount, line_dec = parse_money(
            record.get("line_amount"), "invoice", row_no, "line_amount", required=False
        )
        rows.append(
            InvoiceRow(
                row_no=row_no,
                invoice_id=invoice_id,
                invoice_line_id=line_id,
                period_start=start,
                period_end=end,
                period_start_text=start_text,
                period_end_text=end_text,
                timezone=tz,
                currency="USD",
                invoice_amount=amount,
                invoice_amount_dec=amount_dec,
                line_amount=line_amount,
                line_amount_dec=line_dec,
                provider_generation_id=opt_str(record, "provider_generation_id", "invoice", row_no),
                provider=opt_str(record, "provider", "invoice", row_no),
                model=opt_str(record, "model", "invoice", row_no),
            )
        )
    return rows, hashlib.sha256(data).hexdigest()
