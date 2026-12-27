"""L3.2 onboarding diagnostics, CLI version/doctor, and error catalog tests."""

from __future__ import annotations

import json
import re
import socket
import sqlite3
import sys
import types
from pathlib import Path
from typing import Any

import pytest

from products.lite import (
    DIAGNOSTICS_SCHEMA_VERSION,
    GUARANTEE_TIER,
    LITE_PACKAGE_VERSION,
    LITE_REPORT_SCHEMA_ID,
    AuditError,
    run_doctor,
)
from products.lite.cli import main
from products.lite.diagnostics import doctor_json_bytes, doctor_summary_line

ROOT = Path(__file__).resolve().parents[2]


def _json_from_stdout(capsys: pytest.CaptureFixture[str]) -> dict[str, Any]:
    captured = capsys.readouterr()
    assert captured.err == ""
    payload = json.loads(captured.out)
    assert isinstance(payload, dict)
    return payload


def test_version_flag_prints_package_schema_and_tier(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["--version"]) == 0
    captured = capsys.readouterr()
    assert "meterproof-lite 0.1.0" in captured.out
    assert "schema meterproof.lite_audit_report.v1" in captured.out
    assert "tier LITE_LOCAL_EXPORT_ONLY" in captured.out
    assert captured.err == ""


def test_doctor_summary_and_json_contract(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["doctor"]) == 0
    summary = capsys.readouterr().out
    assert "ready=true" in summary
    assert "store_backend=duckdb" in summary
    assert "telemetry=DISABLED" in summary
    assert "network_calls=0" in summary
    assert "secrets_read=false" in summary

    assert main(["doctor", "--json"]) == 0
    payload = _json_from_stdout(capsys)
    assert payload["schema_version"] == DIAGNOSTICS_SCHEMA_VERSION == "meterproof.lite_doctor.v1"
    assert payload["package_name"] == "meterproof-lite"
    assert payload["package_version"] == LITE_PACKAGE_VERSION == "0.1.0"
    assert payload["report_schema_id"] == LITE_REPORT_SCHEMA_ID
    assert payload["guarantee_tier"] == GUARANTEE_TIER == "LITE_LOCAL_EXPORT_ONLY"
    assert payload["core_streaming_replay_executed"] is False
    expected_python = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    assert payload["python_version"] == expected_python
    assert payload["python_version"].startswith("3.13.")
    assert payload["python_supported"] is True
    assert payload["platform_family"] == sys.platform
    assert payload["active_store_backend"] == "duckdb"
    assert payload["schema_valid"] is True
    assert payload["telemetry_default"] == "DISABLED"
    assert payload["network_calls_made"] == 0
    assert payload["secrets_read"] is False
    assert payload["ready"] is True
    assert payload["checks"]["store_backend"] == "PASS"
    assert payload["self_check"]["passed"] is True
    assert payload["self_check"]["business_verdict"] == "VERIFIED_LOCAL_SCOPE"
    assert payload["self_check"]["exit_code"] == 0

    dependencies = payload["dependencies"]
    assert set(dependencies) == {
        "duckdb",
        "sqlite3",
        "jsonschema",
        "rfc3339_validator",
        "tzdata",
    }
    for name, info in dependencies.items():
        assert set(info) == {"available", "version"}, name
        assert isinstance(info["available"], bool), name
        assert info["version"] is None or isinstance(info["version"], str), name
    assert dependencies["duckdb"] == {"available": True, "version": "2.0.1"}
    assert dependencies["jsonschema"] == {"available": True, "version": "4.23.0"}
    assert dependencies["rfc3339_validator"] == {"available": True, "version": "0.1.4"}
    assert dependencies["tzdata"] == {"available": True, "version": "2026.6"}
    assert dependencies["sqlite3"] == {
        "available": True,
        "version": sqlite3.sqlite_version,
    }

    direct = run_doctor()
    assert direct == payload
    encoded = doctor_json_bytes(payload)
    assert encoded.endswith(b"\n")
    assert encoded == doctor_json_bytes(run_doctor())
    assert json.loads(encoded.decode("utf-8")) == payload
    lines = doctor_summary_line(payload)
    assert "\n" not in lines
    assert "ready=true" in lines
    assert "duckdb" in lines


def test_doctor_uses_zero_network_sockets(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def blocked(*_: Any, **__: Any) -> Any:
        raise AssertionError("network socket use is forbidden in doctor")

    monkeypatch.setattr(socket, "socket", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)
    payload = run_doctor()
    assert payload["ready"] is True
    assert payload["network_calls_made"] == 0
    assert main(["doctor", "--json"]) == 0
    stdout_payload = _json_from_stdout(capsys)
    assert stdout_payload["ready"] is True


def test_doctor_never_leaks_environment_secrets_or_local_paths(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sentinels = {
        "OPENROUTER_API_KEY": "SECRET-OR-ENV-SENTINEL-79135",
        "OPENAI_API_KEY": "SECRET-OPENAI-ENV-SENTINEL-24680",
        "AWS_SECRET_ACCESS_KEY": "SECRET-AWS-ENV-SENTINEL-13579",
        "METERPROOF_SECRET_TEST": "SECRET-METERPROOF-ENV-SENTINEL-86420",
    }
    for key, value in sentinels.items():
        monkeypatch.setenv(key, value)

    assert main(["doctor", "--json"]) == 0
    first = capsys.readouterr()
    report_path = tmp_path / "doctor-report.json"
    assert main(["doctor", "--json", "--output-report", str(report_path)]) == 0
    second = capsys.readouterr()
    report_text = report_path.read_text(encoding="utf-8")
    direct_text = doctor_json_bytes(run_doctor()).decode("utf-8")
    artifacts = [
        first.out,
        first.err,
        second.out,
        second.err,
        report_text,
        direct_text,
    ]
    for artifact in artifacts:
        for value in sentinels.values():
            assert value not in artifact
        assert str(tmp_path) not in artifact
        assert str(ROOT) not in artifact
        assert "SECRET-" not in artifact
    payload = json.loads(report_text)
    assert payload["secrets_read"] is False
    assert payload["network_calls_made"] == 0


def test_doctor_duckdb_fallback_and_explicit_duckdb_failure(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setitem(sys.modules, "duckdb", None)
    assert main(["doctor", "--json", "--store-backend", "auto"]) == 0
    fallback = _json_from_stdout(capsys)
    assert fallback["active_store_backend"] == "sqlite_fallback"
    assert fallback["ready"] is True
    assert fallback["self_check"]["passed"] is True
    assert fallback["self_check"]["business_verdict"] == "VERIFIED_LOCAL_SCOPE"
    assert fallback["checks"]["store_backend"] == "PASS"
    assert fallback["dependencies"]["duckdb"]["available"] is False
    assert fallback["dependencies"]["duckdb"]["version"] is None

    direct = run_doctor(store_backend="auto")
    assert direct["active_store_backend"] == "sqlite_fallback"
    assert direct["ready"] is True

    assert main(["doctor", "--json", "--store-backend", "sqlite"]) == 0
    sqlite_payload = _json_from_stdout(capsys)
    assert sqlite_payload["active_store_backend"] == "sqlite_fallback"
    assert sqlite_payload["ready"] is True

    assert main(["doctor", "--json", "--store-backend", "duckdb"]) == 4
    failed = _json_from_stdout(capsys)
    assert failed["active_store_backend"] == "unavailable"
    assert failed["checks"]["store_backend"] == "FAIL"
    assert failed["checks"]["self_check"] == "SKIP"
    assert failed["self_check"] == {
        "passed": False,
        "business_verdict": None,
        "exit_code": None,
    }
    assert failed["ready"] is False
    assert failed["dependencies"]["duckdb"]["available"] is False

    direct_failed = run_doctor(store_backend="duckdb")
    assert direct_failed["active_store_backend"] == "unavailable"
    assert direct_failed["checks"]["self_check"] == "SKIP"
    assert direct_failed["self_check"]["passed"] is False
    assert direct_failed["ready"] is False

    with pytest.raises(AuditError, match="doctor: unsupported store_backend"):
        run_doctor(store_backend="bogus")


def test_doctor_corrupt_dependency_probe_emits_valid_json(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    corrupt = types.ModuleType("duckdb")

    def _corrupt_getattr(name: str) -> Any:
        if name == "__version__":
            raise RuntimeError("corrupt")
        raise AttributeError(name)

    corrupt.__dict__["__getattr__"] = _corrupt_getattr
    monkeypatch.setitem(sys.modules, "duckdb", corrupt)

    assert main(["doctor", "--json"]) == 0
    auto_payload = _json_from_stdout(capsys)
    assert auto_payload["dependencies"]["duckdb"] == {"available": False, "version": None}
    assert auto_payload["active_store_backend"] == "sqlite_fallback"
    assert auto_payload["ready"] is True

    assert main(["doctor", "--json", "--store-backend", "duckdb"]) == 4
    captured = capsys.readouterr()
    assert "internal error" not in captured.err
    assert captured.err == ""
    failed_payload = json.loads(captured.out)
    assert failed_payload["dependencies"]["duckdb"] == {
        "available": False,
        "version": None,
    }
    assert failed_payload["active_store_backend"] == "unavailable"
    assert failed_payload["checks"]["self_check"] == "SKIP"
    assert failed_payload["ready"] is False


def test_doctor_output_report_atomic_no_clobber_and_rejections(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    report_path = tmp_path / "doctor.json"
    assert main(["doctor", "--json", "--output-report", str(report_path)]) == 0
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    report_text = report_path.read_text(encoding="utf-8")
    assert report_text.encode("utf-8") == doctor_json_bytes(payload)
    assert json.loads(report_text) == payload

    original = report_path.read_bytes()
    assert main(["doctor", "--output-report", str(report_path)]) == 4
    existing_error = capsys.readouterr()
    assert "meterproof: error:" in existing_error.err
    assert report_path.read_bytes() == original

    bad_paths = [
        "",
        "https://example.invalid/doctor.json",
        "\\\\server\\share\\doctor.json",
        "//server/share/doctor.json",
        str(tmp_path / "bad\x01name.json"),
        str(tmp_path / "NUL"),
        str(tmp_path / "missing-folder" / "doctor.json"),
    ]
    for bad in bad_paths:
        assert main(["doctor", "--output-report", bad]) == 4, bad
        captured_bad = capsys.readouterr()
        assert "meterproof: error:" in captured_bad.err
    assert sorted(path.name for path in tmp_path.iterdir()) == ["doctor.json"]


def test_error_catalog_doc_and_quickstart_pointer_are_honest() -> None:
    doc = (ROOT / "docs" / "lite" / "L3_2_ONBOARDING_DIAGNOSTICS_AND_ERROR_CATALOG.md").read_text(
        encoding="utf-8"
    )
    for marker in (
        "meterproof --version",
        "meterproof doctor",
        "--store-backend",
        "--output-report",
        "playground",
        "audit",
        "convert",
        "gate",
        "Error Catalog",
        "INCOMPLETE",
        "UNDETERMINED",
        "LITE_LOCAL_EXPORT_ONLY",
        "core_streaming_replay_executed: false",
        "telemetry",
        "DISABLED",
        "opt-in",
        "UNMEASURED",
        "NOT_RUN",
        "NOT_STARTED",
        "median",
        "onboarding",
        "active_store_backend: `unavailable`",
        "self_check: `SKIP`",
        "RuntimeError",
    ):
        assert marker in doc, marker
    for exit_code in ("0", "1", "2", "3", "4"):
        assert re.search(rf"`{exit_code}`", doc), exit_code
    assert "L1.4" in doc
    assert "U0.2" in doc

    quickstart = (ROOT / "docs" / "lite" / "QUICKSTART.md").read_text(encoding="utf-8")
    for marker in (
        "meterproof --version",
        "meterproof doctor",
        "meterproof playground run",
        "docs/lite/L3_2_ONBOARDING_DIAGNOSTICS_AND_ERROR_CATALOG.md",
    ):
        assert marker in quickstart, marker
