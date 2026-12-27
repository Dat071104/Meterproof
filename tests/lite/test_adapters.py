"""Fail-closed adapter parsing and validation tests for Lite L1.1."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from products.lite import _adapter_io, adapters
from products.lite.adapters import (
    AuditError,
    parse_app_logs,
    parse_invoice,
    parse_policy,
    parse_provider_records,
)
from tests.lite.support import (
    INVOICE_HEADER,
    app_header,
    app_row,
    invoice_row,
    policy,
    provider_header,
    provider_row,
    write_csv,
    write_json,
    write_jsonl,
    write_text,
)


def _app(tmp_path: Path, **overrides: Any) -> str:
    return write_jsonl(tmp_path, "app.jsonl", [app_row(**overrides)])


def _provider(tmp_path: Path, **overrides: Any) -> str:
    return write_csv(tmp_path, "provider.csv", provider_header(), [provider_row(**overrides)])


def _invoice(tmp_path: Path, **overrides: Any) -> str:
    return write_csv(tmp_path, "invoice.csv", INVOICE_HEADER, [invoice_row(**overrides)])


def test_policy_valid_and_bom_accepted(tmp_path: Path) -> None:
    path = write_text(tmp_path, "policy.json", "\ufeff" + json.dumps(policy()))
    parsed, digest = parse_policy(path)
    assert parsed.policy_version == "demo-v1"
    assert len(digest) == 64


@pytest.mark.parametrize(
    ("mutate", "field_hint"),
    [
        (lambda p: p.update(schema_version="policy.v2"), "schema_version"),
        (lambda p: p.pop("policy_version"), "policy_version"),
        (lambda p: p.update(policy_version="   "), "policy_version"),
        (lambda p: p.update(currency="EUR"), "currency"),
        (lambda p: p.update(rounding="ROUND_HALF_UP"), "rounding"),
        (lambda p: p.pop("rounding"), "rounding"),
        (lambda p: p.update(unit_price="1e-2"), "unit_price"),
        (lambda p: p.update(unit_price="-0.05"), "unit_price"),
        (lambda p: p.update(unit_price="000.05"), "unit_price"),
        (lambda p: p.update(unit_price=0.05), "unit_price"),
        (lambda p: p.pop("unit_price"), "unit_price"),
        (lambda p: p.update(period_start="2026-12-01T00:00:00"), "period_start"),
        (lambda p: p.update(period_start="2026-12-03T00:00:00Z"), "period_start"),
        (lambda p: p.update(timezone="Mars/Olympus"), "timezone"),
        (lambda p: p.pop("timezone"), "timezone"),
        (lambda p: p.update(effective_from="2026-12-01T00:00:01Z"), "effective_from"),
        (lambda p: p.update(effective_to="2026-12-01T23:59:59Z"), "effective_to"),
        (lambda p: p.update(undeclared="secret-sentinel"), "undeclared"),
        (lambda p: p.update(description=123), "description"),
    ],
)
def test_policy_fail_closed_conditions(tmp_path: Path, mutate: Any, field_hint: str) -> None:
    data = policy()
    mutate(data)
    path = write_json(tmp_path, "policy.json", data)
    with pytest.raises(AuditError) as exc:
        parse_policy(path)
    assert field_hint in str(exc.value)


def test_policy_duplicate_key_and_nonfinite_rejected(tmp_path: Path) -> None:
    dup = write_text(
        tmp_path, "dup.json", '{"schema_version":"policy.v1","schema_version":"policy.v1"}'
    )
    with pytest.raises(AuditError, match="duplicate JSON key"):
        parse_policy(dup)
    nan = write_text(tmp_path, "nan.json", '{"schema_version": NaN}')
    with pytest.raises(AuditError, match="non-finite"):
        parse_policy(nan)


@pytest.mark.parametrize(
    "overrides",
    [
        {"schema_version": "app_logs.v2"},
        {"schema_version": None},
        {"source_receipt_id": ""},
        {"source_event_id": None},
        {"logical_request_id": "   "},
        {"occurred_at": "2026-12-01T10:00:00"},
        {"occurred_at": "not-a-date"},
        {"timezone": "Not/AZone"},
        {"outcome": "BOGUS"},
        {"provider_attempt_id": None},
        {"http_status": 99},
        {"http_status": 600},
        {"http_status": "abc"},
        {"latency_ms": -1},
        {"provider": 5},
    ],
)
def test_app_logs_fail_closed_conditions(tmp_path: Path, overrides: dict[str, Any]) -> None:
    path = _app(tmp_path, **overrides)
    with pytest.raises(AuditError):
        parse_app_logs(path)


def test_app_logs_request_intent_allows_missing_attempt_and_optional_empty(
    tmp_path: Path,
) -> None:
    row = app_row(outcome="REQUEST_INTENT", provider_attempt_id=None, http_status="")
    path = write_jsonl(tmp_path, "app.jsonl", [row])
    parsed, _ = parse_app_logs(path)
    assert parsed[0].provider_attempt_id is None
    assert parsed[0].http_status is None


def test_app_logs_json_duplicate_key_nonfinite_and_bad_shapes(tmp_path: Path) -> None:
    dup = write_text(tmp_path, "dup.jsonl", '{"schema_version":"app_logs.v1","outcome":NaN}\n')
    with pytest.raises(AuditError):
        parse_app_logs(dup)
    dup2 = write_text(
        tmp_path, "dup2.jsonl", '{"schema_version":"app_logs.v1","schema_version":"app_logs.v1"}\n'
    )
    with pytest.raises(AuditError, match="duplicate JSON key"):
        parse_app_logs(dup2)
    arr = write_text(tmp_path, "arr.jsonl", "[]\n")
    with pytest.raises(AuditError, match="expected JSON object"):
        parse_app_logs(arr)


def test_csv_duplicate_headers_short_long_rows_and_unknown_fields(
    tmp_path: Path,
) -> None:
    dup = write_text(tmp_path, "dup.csv", "a,a\n1,2\n")
    with pytest.raises(AuditError, match="duplicate or blank CSV header"):
        parse_app_logs(dup)
    short = write_text(
        tmp_path,
        "short.csv",
        ",".join(app_header()) + "\n" + "app_logs.v1,r1,e1" + "\n",
    )
    with pytest.raises(AuditError, match="wrong number of CSV columns"):
        parse_app_logs(short)
    long_row = write_text(
        tmp_path,
        "long.csv",
        ",".join(app_header())
        + "\n"
        + "app_logs.v1,r1,e1,req1,2026-12-01T10:00:00Z,UTC,APP_OBSERVED_SUCCESS,prov,model,att-1,,,,extra"
        + "\n",
    )
    with pytest.raises(AuditError, match="wrong number of CSV columns"):
        parse_app_logs(long_row)
    unknown = write_jsonl(
        tmp_path, "unknown.jsonl", [app_row(prompt="secret-sentinel", extra_field="x")]
    )
    parsed, _ = parse_app_logs(unknown)
    assert not hasattr(parsed[0], "prompt")


@pytest.mark.parametrize(
    "overrides",
    [
        {"schema_version": "provider_records.v2"},
        {"source_receipt_id": ""},
        {"provider_generation_id": None},
        {"provider": ""},
        {"model": ""},
        {"observed_at": "2026-12-01T10:00:00"},
        {"observed_at": "2026-12-01T10:00:00+0700"},
        {"outcome": "BOGUS"},
        {"provider_cost_usd": None},
        {"provider_cost_usd": "1e-2"},
        {"provider_cost_usd": "-0.01"},
        {"provider_cost_usd": "00.01"},
        {"currency": "EUR"},
        {"provider_attempt_id": "   "},
    ],
)
def test_provider_records_fail_closed_conditions(tmp_path: Path, overrides: dict[str, Any]) -> None:
    path = _provider(tmp_path, **overrides)
    with pytest.raises(AuditError):
        parse_provider_records(path)


def test_provider_not_billed_cost_rules_and_formats(tmp_path: Path) -> None:
    not_billed = provider_row(outcome="PROVIDER_CONFIRMED_NOT_BILLED", provider_cost_usd=None)
    csv_path = write_csv(tmp_path, "p.csv", provider_header(), [not_billed])
    parsed, _ = parse_provider_records(csv_path)
    assert parsed[0].provider_cost_usd is None
    bad = provider_row(outcome="PROVIDER_CONFIRMED_NOT_BILLED", provider_cost_usd="0.01")
    with pytest.raises(AuditError, match="not-billed record carries cost"):
        parse_provider_records(write_csv(tmp_path, "bad.csv", provider_header(), [bad]))
    json_path = write_json(tmp_path, "p.json", [provider_row(currency=None)])
    parsed_json, _ = parse_provider_records(json_path)
    assert parsed_json[0].currency == "USD"
    envelope = write_json(
        tmp_path, "env.json", {"schema_version": "provider_records.v1", "records": [provider_row()]}
    )
    parsed_env, _ = parse_provider_records(envelope)
    assert len(parsed_env) == 1
    number_cost = write_json(
        tmp_path,
        "num.json",
        [provider_row(provider_cost_usd=0.012)],
    )
    with pytest.raises(AuditError, match="money must be a string"):
        parse_provider_records(number_cost)


@pytest.mark.parametrize(
    "overrides",
    [
        {"schema_version": "invoice_export.v2"},
        {"invoice_id": ""},
        {"invoice_line_id": None},
        {"period_start": "2026-12-01T00:00:00"},
        {"period_end": "not-a-date"},
        {"period_start": "2026-12-03T00:00:00Z"},
        {"timezone": "Bad/Zone"},
        {"currency": "EUR"},
        {"invoice_amount": None},
        {"invoice_amount": "1e-2"},
        {"invoice_amount": "-0.05"},
        {"line_amount": "1e-2"},
        {"line_amount": "-0.05"},
    ],
)
def test_invoice_fail_closed_conditions(tmp_path: Path, overrides: dict[str, Any]) -> None:
    path = _invoice(tmp_path, **overrides)
    with pytest.raises(AuditError):
        parse_invoice(path)


def test_invoice_line_amount_optional_and_empty_file(tmp_path: Path) -> None:
    with_line = _invoice(tmp_path, line_amount="0.05")
    parsed, _ = parse_invoice(with_line)
    assert parsed[0].line_amount_dec is not None
    empty = write_text(tmp_path, "empty.csv", "")
    parsed_empty, _ = parse_invoice(empty)
    assert parsed_empty == []
    header_only = write_text(tmp_path, "header.csv", ",".join(INVOICE_HEADER) + "\n")
    parsed_header, _ = parse_invoice(header_only)
    assert parsed_header == []


@pytest.mark.parametrize(
    "path_value",
    [
        "https://example.com/app_logs.jsonl",
        "http://127.0.0.1/provider.csv",
    ],
)
def test_urls_rejected(tmp_path: Path, path_value: str) -> None:
    with pytest.raises(AuditError, match="URLs are not supported"):
        parse_app_logs(path_value)


def test_unsupported_extensions_missing_file_and_invalid_utf8(tmp_path: Path) -> None:
    txt = write_text(tmp_path, "app.txt", "")
    with pytest.raises(AuditError, match="unsupported file extension"):
        parse_app_logs(txt)
    with pytest.raises(AuditError, match="missing or unreadable"):
        parse_app_logs(str(tmp_path / "absent.jsonl"))
    bad = tmp_path / "bad.jsonl"
    bad.write_bytes(b"\xff\xfe\x00")
    with pytest.raises(AuditError, match="not valid UTF-8"):
        parse_app_logs(str(bad))


def test_limits_constants_and_monkeypatched_guards(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert adapters.MAX_FILE_BYTES == 256 * 1024 * 1024
    assert adapters.MAX_ROWS == 1_000_000
    assert adapters.MAX_RECORD_BYTES == 1024 * 1024
    path = _app(tmp_path)
    monkeypatch.setattr(_adapter_io, "MAX_FILE_BYTES", 5)
    with pytest.raises(AuditError, match="256 MiB limit"):
        parse_app_logs(path)
    monkeypatch.setattr(_adapter_io, "MAX_FILE_BYTES", 256 * 1024 * 1024)
    monkeypatch.setattr(_adapter_io, "MAX_RECORD_BYTES", 5)
    with pytest.raises(AuditError, match="1 MiB limit"):
        parse_app_logs(path)
    monkeypatch.setattr(_adapter_io, "MAX_RECORD_BYTES", 1024 * 1024)
    monkeypatch.setattr(_adapter_io, "MAX_ROWS", 0)
    with pytest.raises(AuditError, match="row limit exceeded"):
        parse_app_logs(path)
