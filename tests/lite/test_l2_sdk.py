"""L2.2 minimal typed Python SDK tests (failing-first)."""

from __future__ import annotations

import contextlib
import dataclasses
import json
import socket
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from products.lite import (
    GUARANTEE_TIER,
    LITE_PACKAGE_VERSION,
    LITE_REPORT_SCHEMA_ID,
    SDK_API_VERSION,
    AuditError,
    AuditRequest,
    AuditResult,
    ConvertResult,
    audit_local,
    convert_export,
)
from products.lite.cli import main
from products.lite.report import validate_report
from tests.lite.support import (
    INVOICE_HEADER,
    app_row,
    invoice_row,
    policy,
    provider_header,
    provider_row,
    write_csv,
    write_json,
    write_jsonl,
)

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "lite" / "l2_adapters"
SENTINEL = "SECRET-SDK-SENTINEL-13579"


@contextlib.contextmanager
def _blocked_sockets() -> Iterator[None]:
    original_socket = socket.socket
    original_create = socket.create_connection

    def blocked(*_: Any, **__: Any) -> Any:
        raise AssertionError("network socket use is forbidden in the Lite SDK")

    socket.socket = blocked  # type: ignore[misc,assignment]
    socket.create_connection = blocked  # type: ignore[misc,assignment]
    try:
        yield
    finally:
        socket.socket = original_socket  # type: ignore[misc,assignment]
        socket.create_connection = original_create  # type: ignore[misc,assignment]


def _scenario_inputs(tmp_path: Path, name: str) -> dict[str, Any]:
    case = tmp_path / name
    case.mkdir(parents=True)
    invoice = write_csv(case, "invoice.csv", INVOICE_HEADER, [invoice_row()])
    partial: tuple[str, ...] = ()
    if name == "verified":
        app = write_jsonl(case, "app.jsonl", [app_row()])
        provider = write_csv(case, "provider.csv", provider_header(), [provider_row()])
    elif name == "mismatch":
        app = write_jsonl(case, "app.jsonl", [app_row()])
        provider = write_csv(case, "provider.csv", provider_header(), [provider_row()])
        invoice = write_csv(
            case, "invoice.csv", INVOICE_HEADER, [invoice_row(invoice_amount="0.06")]
        )
    elif name == "incomplete":
        app = write_jsonl(case, "app.jsonl", [app_row()])
        provider = write_csv(case, "provider.csv", provider_header(), [provider_row()])
        partial = ("provider-records",)
    elif name == "undetermined":
        app = write_jsonl(
            case,
            "app.jsonl",
            [app_row(outcome="UNKNOWN_PROVIDER_OUTCOME", provider_attempt_id="att-timeout")],
        )
        provider = write_csv(case, "provider.csv", provider_header(), [provider_row()])
    else:
        raise AssertionError(name)
    policy_path = write_json(case, "policy.json", policy())
    return {
        "app_logs": app,
        "provider_records": provider,
        "policy": policy_path,
        "invoice": invoice,
        "partial": partial,
        "case": case,
    }


@pytest.mark.parametrize(
    ("name", "verdict", "exit_code"),
    [
        ("verified", "VERIFIED_LOCAL_SCOPE", 0),
        ("mismatch", "MISMATCH", 2),
        ("incomplete", "INCOMPLETE", 3),
        ("undetermined", "UNDETERMINED", 3),
    ],
)
def test_sdk_cli_byte_equivalence_across_all_verdicts_and_backends(
    tmp_path: Path,
    name: str,
    verdict: str,
    exit_code: int,
    capsys: pytest.CaptureFixture[str],
) -> None:
    inputs = _scenario_inputs(tmp_path, name)
    cli_json = inputs["case"] / "cli.json"
    cli_html = inputs["case"] / "cli.html"
    argv = [
        "audit",
        "--app-logs",
        inputs["app_logs"],
        "--provider-records",
        inputs["provider_records"],
        "--policy",
        inputs["policy"],
        "--invoice",
        inputs["invoice"],
        "--origin",
        "SYNTHETIC",
        "--output-json",
        str(cli_json),
        "--output-html",
        str(cli_html),
    ]
    for item in inputs["partial"]:
        argv += ["--partial", item]
    assert main(argv) == exit_code
    capsys.readouterr()
    cli_json_bytes = cli_json.read_bytes()
    cli_html_bytes = cli_html.read_bytes()
    cli_report = json.loads(cli_json_bytes)
    assert cli_report["business_verdict"] == verdict

    for backend in ("duckdb", "sqlite"):
        result = audit_local(
            inputs["app_logs"],
            inputs["provider_records"],
            inputs["policy"],
            invoice=inputs["invoice"],
            partial=inputs["partial"],
            origin="SYNTHETIC",
            store_backend=backend,
        )
        assert isinstance(result, AuditResult)
        assert result.exit_code == exit_code
        assert result.business_verdict == verdict
        assert result.guarantee_tier == "LITE_LOCAL_EXPORT_ONLY"
        assert result.core_streaming_replay_executed is False
        assert result.report["schema_version"] == LITE_REPORT_SCHEMA_ID
        validate_report(result.report)
        assert result.coverage == cli_report["coverage"]
        assert result.totals == cli_report["totals"]
        assert result.findings == cli_report["findings"]
        assert result.to_json_bytes() == cli_json_bytes
        assert result.to_html().encode("utf-8") == cli_html_bytes

    # auto fallback also byte-identical when DuckDB is blocked.
    saved = __import__("sys").modules.get("duckdb", "absent")
    try:
        __import__("sys").modules["duckdb"] = None  # type: ignore[assignment]
        fallback = audit_local(
            inputs["app_logs"],
            inputs["provider_records"],
            inputs["policy"],
            invoice=inputs["invoice"],
            partial=inputs["partial"],
            origin="SYNTHETIC",
            store_backend="auto",
        )
    finally:
        if saved == "absent":
            __import__("sys").modules.pop("duckdb", None)
        else:
            __import__("sys").modules["duckdb"] = saved
    assert fallback.exit_code == exit_code
    assert fallback.to_json_bytes() == cli_json_bytes
    assert fallback.to_html().encode("utf-8") == cli_html_bytes


def test_package_constants_and_api_version_unchanged_and_reexported() -> None:
    assert GUARANTEE_TIER == "LITE_LOCAL_EXPORT_ONLY"
    assert LITE_PACKAGE_VERSION == "0.1.0"
    assert LITE_REPORT_SCHEMA_ID == "meterproof.lite_audit_report.v1"
    assert SDK_API_VERSION == "0.1.0"


def test_sdk_zero_sockets_and_core_execution_false(tmp_path: Path) -> None:
    inputs = _scenario_inputs(tmp_path, "verified")
    with _blocked_sockets():
        result = audit_local(
            inputs["app_logs"],
            inputs["provider_records"],
            inputs["policy"],
            invoice=inputs["invoice"],
            origin="SYNTHETIC",
        )
        converted = convert_export(
            "openrouter-generations",
            str(FIXTURES / "openrouter_generations.json"),
            target="provider-records",
        )
        converted_app = convert_export(
            "litellm-spend-logs",
            str(FIXTURES / "litellm_spend_logs.jsonl"),
            target="app-logs",
        )
    assert result.core_streaming_replay_executed is False
    assert result.guarantee_tier == "LITE_LOCAL_EXPORT_ONLY"
    assert converted.converted == 3
    assert converted_app.converted == 3


def test_audit_request_frozen_and_strict_validation(tmp_path: Path) -> None:
    inputs = _scenario_inputs(tmp_path, "verified")
    request = AuditRequest(
        inputs["app_logs"],
        inputs["provider_records"],
        inputs["policy"],
        invoice=inputs["invoice"],
        partial=("app-logs",),
        origin="SYNTHETIC",
        store_backend="sqlite",
    )
    assert dataclasses.is_dataclass(request)
    with pytest.raises(dataclasses.FrozenInstanceError):
        request.origin = "SANDBOX"  # type: ignore[misc]
    result = request.run()
    assert result.business_verdict == "INCOMPLETE"
    assert result.exit_code == 3

    bad_calls: list[dict[str, Any]] = [
        {"app_logs": 123},
        {"origin": "bad-" + SENTINEL},
        {"partial": ("bogus-" + SENTINEL,)},
        {"store_backend": "bad-" + SENTINEL},
        {"invoice": None, "partial": ("invoice",)},
        {"policy": str(tmp_path / f"{SENTINEL}-missing.json")},
        {"app_logs": "\\\\" + SENTINEL + "\\share\\app.jsonl"},
    ]
    base: dict[str, Any] = {
        "app_logs": inputs["app_logs"],
        "provider_records": inputs["provider_records"],
        "policy": inputs["policy"],
    }
    for override in bad_calls:
        call = {**base, **override}
        with pytest.raises(AuditError) as exc:
            audit_local(
                call["app_logs"],
                call["provider_records"],
                call["policy"],
                invoice=call.get("invoice"),
                partial=call.get("partial", ()),
                origin=call.get("origin", "SYNTHETIC"),
                store_backend=call.get("store_backend", "auto"),
            )
        message = str(exc.value)
        assert SENTINEL not in message
        assert "\n" not in message
        assert "internal error" not in message.lower()
        assert len(message) < 300

    with pytest.raises(AuditError):
        AuditRequest(
            inputs["app_logs"],
            inputs["provider_records"],
            inputs["policy"],
            partial=("not-allowed",),
        )
    with pytest.raises(AuditError):
        AuditRequest(
            inputs["app_logs"],
            inputs["provider_records"],
            inputs["policy"],
            partial="app-logs",  # type: ignore[arg-type]
        )


def test_audit_result_immutable_and_returns_safe_copies(tmp_path: Path) -> None:
    inputs = _scenario_inputs(tmp_path, "mismatch")
    result = audit_local(
        inputs["app_logs"],
        inputs["provider_records"],
        inputs["policy"],
        invoice=inputs["invoice"],
        origin="SYNTHETIC",
        store_backend="sqlite",
    )
    assert dataclasses.is_dataclass(result)
    with pytest.raises(dataclasses.FrozenInstanceError):
        result.exit_code = 0  # type: ignore[misc]
    original_bytes = result.to_json_bytes()
    original_verdict = result.business_verdict
    report_copy = result.report
    assert isinstance(report_copy, dict)
    report_copy["business_verdict"] = "HACKED"
    report_copy["totals"]["known_provider_spend"] = "999.000000000000"
    findings_copy = result.findings
    assert isinstance(findings_copy, list)
    findings_copy.append({"finding_id": "FAKE"})
    coverage_copy = result.coverage
    assert isinstance(coverage_copy, dict)
    coverage_copy["app_logs_covered"] = False
    totals_copy = result.totals
    assert isinstance(totals_copy, dict)
    totals_copy["customer_charge"] = "999.00"
    assert result.business_verdict == original_verdict == "MISMATCH"
    assert result.report["business_verdict"] == "MISMATCH"
    assert result.report["totals"]["known_provider_spend"] == "0.012000000000"
    assert all(item.get("finding_id") != "FAKE" for item in result.findings)
    assert result.coverage["app_logs_covered"] is True
    assert result.totals["customer_charge"] == "0.05"
    assert result.to_json_bytes() == original_bytes
    assert result.to_html() == result.to_html()
    assert "<script>" not in result.to_html()


def test_sdk_write_outputs_matches_bytes_and_refuses_overwrite_and_alias(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    inputs = _scenario_inputs(tmp_path, "verified")
    result = audit_local(
        inputs["app_logs"],
        inputs["provider_records"],
        inputs["policy"],
        invoice=inputs["invoice"],
        origin="SYNTHETIC",
        store_backend="sqlite",
    )
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    out_json = out_dir / "report.json"
    out_html = out_dir / "report.html"
    result.write_outputs(json_path=str(out_json), html_path=str(out_html))
    assert out_json.read_bytes() == result.to_json_bytes()
    assert out_html.read_text(encoding="utf-8") == result.to_html()
    before = out_json.read_bytes()
    with pytest.raises(AuditError, match="refusing to overwrite"):
        result.write_outputs(json_path=str(out_json))
    assert out_json.read_bytes() == before
    with pytest.raises(AuditError, match="output path is an input file"):
        result.write_outputs(json_path=inputs["app_logs"])
    with pytest.raises(AuditError) as exc:
        result.write_outputs(json_path=str(out_dir / ("bad\n" + SENTINEL + ".json")))
    assert SENTINEL not in str(exc.value)
    assert "\n" not in str(exc.value)
    assert sorted(p.name for p in out_dir.iterdir()) == ["report.html", "report.json"]
    capsys.readouterr()


def test_convert_result_mappings_and_immutability(tmp_path: Path) -> None:
    openrouter = convert_export(
        "openrouter-generations",
        str(FIXTURES / "openrouter_generations.json"),
        target="provider-records",
    )
    assert isinstance(openrouter, ConvertResult)
    assert dataclasses.is_dataclass(openrouter)
    assert openrouter.format_name == "openrouter_generations.v1"
    assert openrouter.target == "provider-records"
    assert openrouter.converted == 3
    assert openrouter.skipped == 0
    assert openrouter.unattributed_timeouts == 0
    assert openrouter.metadata["records_read"] == 3
    assert len(openrouter.records) == 3
    assert json.loads(openrouter.output_bytes)["records"][2]["outcome"] == (
        "PROVIDER_CONFIRMED_NOT_BILLED"
    )
    with pytest.raises(dataclasses.FrozenInstanceError):
        openrouter.converted = 99  # type: ignore[misc]
    records_copy = openrouter.records
    assert isinstance(records_copy, list)
    records_copy[0]["provider_cost_usd"] = "999.000000000000"
    assert openrouter.records[0]["provider_cost_usd"] == "0.012000000000"
    assert json.loads(openrouter.output_bytes)["records"][0]["provider_cost_usd"] == (
        "0.012000000000"
    )

    litellm_provider = convert_export(
        "litellm-spend-logs",
        str(FIXTURES / "litellm_spend_logs.jsonl"),
        target="provider-records",
    )
    assert litellm_provider.converted == 1
    assert litellm_provider.skipped == 2
    assert litellm_provider.unattributed_timeouts == 1
    assert litellm_provider.metadata == {
        "records_read": 3,
        "converted": 1,
        "skipped": 2,
        "duplicates_ignored": 0,
        "timeouts": 1,
        "unattributed_timeouts": 1,
    }

    litellm_app = convert_export(
        "litellm-spend-logs",
        str(FIXTURES / "litellm_spend_logs.csv"),
        target="app-logs",
    )
    assert litellm_app.converted == 2
    assert litellm_app.output_bytes.decode("utf-8").endswith("\n")
    out_path = tmp_path / "converted.jsonl"
    litellm_app.write_output(str(out_path))
    assert out_path.read_bytes() == litellm_app.output_bytes
    with pytest.raises(AuditError, match="refusing to overwrite"):
        litellm_app.write_output(str(out_path))


def test_convert_export_invalid_inputs_raise_clean_audit_error(tmp_path: Path) -> None:
    fixture = str(FIXTURES / "openrouter_generations.json")
    for kwargs in (
        {"format_name": "bad-" + SENTINEL, "input_path": fixture, "target": "provider-records"},
        {
            "format_name": "openrouter-generations",
            "input_path": fixture,
            "target": "bad-" + SENTINEL,
        },
        {"format_name": "openrouter-generations", "input_path": fixture, "target": "app-logs"},
        {
            "format_name": "litellm-spend-logs",
            "input_path": str(tmp_path / f"{SENTINEL}-missing.jsonl"),
            "target": "app-logs",
        },
        {"format_name": "openrouter-generations", "input_path": 123, "target": "provider-records"},
    ):
        with pytest.raises(AuditError) as exc:
            convert_export(**kwargs)  # type: ignore[arg-type]
        message = str(exc.value)
        assert SENTINEL not in message
        assert "\n" not in message
        assert "internal error" not in message.lower()
        assert len(message) < 300


def test_sdk_missing_duckdb_and_invalid_result_raise_clean_audit_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inputs = _scenario_inputs(tmp_path, "verified")
    monkeypatch.setitem(sys.modules, "duckdb", None)
    with pytest.raises(AuditError) as exc_info:
        audit_local(
            inputs["app_logs"],
            inputs["provider_records"],
            inputs["policy"],
            invoice=inputs["invoice"],
            origin="SYNTHETIC",
            store_backend="duckdb",
        )
    message = str(exc_info.value)
    assert SENTINEL not in message
    assert "\n" not in message
    assert "internal error" not in message.lower()
    assert len(message) < 300

    with pytest.raises(AuditError) as exc_info2:
        AuditResult(_report={"bad": 1})
    message2 = str(exc_info2.value)
    assert "\n" not in message2
    assert "internal error" not in message2.lower()
    assert len(message2) < 300
