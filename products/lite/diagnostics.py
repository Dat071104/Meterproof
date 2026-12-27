"""Offline onboarding diagnostics for METERPROOF Lite (L3.2).

Doctor collects only safe local runtime facts: no environment reads, no file
paths, no hostnames, no usernames, no raw input data, and zero network calls.
"""

from __future__ import annotations

import json
import sys
import tempfile
import warnings
from pathlib import Path
from typing import Any

from . import GUARANTEE_TIER, LITE_PACKAGE_VERSION, LITE_REPORT_SCHEMA_ID
from .adapters import AuditError

DIAGNOSTICS_SCHEMA_VERSION = "meterproof.lite_doctor.v1"
STORE_BACKENDS = ("auto", "duckdb", "sqlite")

_POLICY_JSON = (
    '{"schema_version":"policy.v1","policy_version":"doctor-self-check-v1",'
    '"currency":"USD","unit_price":"0.05","rounding":"ROUND_HALF_EVEN",'
    '"period_start":"2026-12-01T00:00:00Z","period_end":"2026-12-02T00:00:00Z",'
    '"timezone":"UTC"}\n'
)
_APP_JSONL = (
    '{"schema_version":"app_logs.v1","source_receipt_id":"r-1",'
    '"source_event_id":"evt-1","logical_request_id":"req-1",'
    '"occurred_at":"2026-12-01T10:00:00Z","timezone":"UTC",'
    '"outcome":"APP_OBSERVED_SUCCESS","provider":"synthetic-provider",'
    '"model":"synthetic-model","provider_attempt_id":"att-1",'
    '"provider_generation_id":"gen-1"}\n'
)
_PROVIDER_JSON = (
    '[{"schema_version":"provider_records.v1","source_receipt_id":"p-1",'
    '"provider_generation_id":"gen-1","provider":"synthetic-provider",'
    '"model":"synthetic-model","observed_at":"2026-12-01T10:00:05Z",'
    '"outcome":"PROVIDER_CONFIRMED_BILLED","provider_cost_usd":"0.012",'
    '"provider_attempt_id":"att-1","currency":"USD"}]\n'
)
_INVOICE_CSV = (
    "schema_version,invoice_id,invoice_line_id,period_start,period_end,"
    "timezone,currency,invoice_amount,line_amount\n"
    "invoice_export.v1,inv-1,line-1,2026-12-01T00:00:00Z,"
    "2026-12-02T00:00:00Z,UTC,USD,0.05,0.05\n"
)


def _probe_duckdb() -> dict[str, Any]:
    try:
        import duckdb  # type: ignore[import-not-found]

        version = str(getattr(duckdb, "__version__", "unknown"))
    except Exception:  # noqa: BLE001 - any import/metadata failure means unavailable
        return {"available": False, "version": None}
    return {"available": True, "version": version}


def _probe_sqlite() -> dict[str, Any]:
    try:
        import sqlite3

        version = str(getattr(sqlite3, "sqlite_version", "unknown"))
    except Exception:  # noqa: BLE001 - any import/metadata failure means unavailable
        return {"available": False, "version": None}
    return {
        "available": True,
        "version": version,
    }


def _module_version(module: Any) -> str:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        return str(getattr(module, "__version__", "unknown"))


def _probe_jsonschema() -> dict[str, Any]:
    try:
        import jsonschema  # type: ignore[import-untyped]

        version = _module_version(jsonschema)
    except Exception:  # noqa: BLE001 - any import/metadata failure means unavailable
        return {"available": False, "version": None}
    return {"available": True, "version": version}


def _probe_rfc3339() -> dict[str, Any]:
    try:
        import rfc3339_validator  # type: ignore[import-untyped]

        version = _module_version(rfc3339_validator)
    except Exception:  # noqa: BLE001 - any import/metadata failure means unavailable
        return {"available": False, "version": None}
    return {"available": True, "version": version}


def _probe_tzdata() -> dict[str, Any]:
    try:
        import tzdata  # type: ignore[import-untyped]

        version = _module_version(tzdata)
    except Exception:  # noqa: BLE001 - any import/metadata failure means unavailable
        return {"available": False, "version": None}
    return {"available": True, "version": version}


def _probe_dependencies() -> dict[str, dict[str, Any]]:
    return {
        "duckdb": _probe_duckdb(),
        "sqlite3": _probe_sqlite(),
        "jsonschema": _probe_jsonschema(),
        "rfc3339_validator": _probe_rfc3339(),
        "tzdata": _probe_tzdata(),
    }


def _schema_is_valid() -> bool:
    try:
        from jsonschema import Draft202012Validator  # type: ignore[import-untyped]

        from .boundary import load_lite_report_schema

        Draft202012Validator.check_schema(load_lite_report_schema())
    except Exception:  # noqa: BLE001 - any import/schema validation failure is not ready
        return False
    return True


def _run_self_check(store_backend: str) -> dict[str, Any]:
    try:
        from .engine import audit_files

        with tempfile.TemporaryDirectory(prefix="meterproof-lite-doctor-") as folder:
            base = Path(folder)
            policy_path = base / "policy.json"
            app_logs_path = base / "app_logs.jsonl"
            provider_path = base / "provider_records.json"
            invoice_path = base / "invoice.csv"
            policy_path.write_text(_POLICY_JSON, encoding="utf-8")
            app_logs_path.write_text(_APP_JSONL, encoding="utf-8")
            provider_path.write_text(_PROVIDER_JSON, encoding="utf-8")
            invoice_path.write_text(_INVOICE_CSV, encoding="utf-8")
            report, exit_code = audit_files(
                app_logs_path=str(app_logs_path),
                provider_records_path=str(provider_path),
                policy_path=str(policy_path),
                invoice_path=str(invoice_path),
                origin="SYNTHETIC",
                store_backend=store_backend,
            )
    except Exception:  # noqa: BLE001 - local self-check failures map to not-ready
        return {"passed": False, "business_verdict": None, "exit_code": None}
    verdict = report.get("business_verdict")
    verdict_text = verdict if isinstance(verdict, str) else None
    return {
        "passed": verdict_text == "VERIFIED_LOCAL_SCOPE" and exit_code == 0,
        "business_verdict": verdict_text,
        "exit_code": exit_code,
    }


def run_doctor(*, store_backend: str = "auto") -> dict[str, Any]:
    """Return safe deterministic local diagnostics with zero network access."""
    if store_backend not in STORE_BACKENDS:
        raise AuditError("doctor: unsupported store_backend")
    dependencies = _probe_dependencies()
    duckdb_available = bool(dependencies["duckdb"]["available"])

    self_check_skipped = False
    if store_backend == "sqlite":
        active_store_backend = "sqlite_fallback"
        store_check = "PASS"
        audit_backend = "sqlite"
    elif store_backend == "duckdb":
        if duckdb_available:
            active_store_backend = "duckdb"
            store_check = "PASS"
            audit_backend = "duckdb"
        else:
            active_store_backend = "unavailable"
            store_check = "FAIL"
            audit_backend = "sqlite"
            self_check_skipped = True
    else:
        if duckdb_available:
            active_store_backend = "duckdb"
            store_check = "PASS"
            audit_backend = "duckdb"
        else:
            active_store_backend = "sqlite_fallback"
            store_check = "PASS"
            audit_backend = "sqlite"

    python_version = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    python_supported = bool(sys.version_info[:2] == (3, 13))
    schema_valid = _schema_is_valid()
    if self_check_skipped:
        self_check: dict[str, Any] = {
            "passed": False,
            "business_verdict": None,
            "exit_code": None,
        }
    else:
        self_check = _run_self_check(audit_backend)
    dependencies_ready = all(
        bool(dependencies[name]["available"])
        for name in ("jsonschema", "rfc3339_validator", "tzdata")
    )
    if self_check_skipped:
        self_check_check = "SKIP"
    else:
        self_check_check = "PASS" if bool(self_check["passed"]) else "FAIL"
    checks = {
        "python": "PASS" if python_supported else "FAIL",
        "schema": "PASS" if schema_valid else "FAIL",
        "dependencies": "PASS" if dependencies_ready else "FAIL",
        "self_check": self_check_check,
        "store_backend": store_check,
    }
    ready = bool(
        python_supported
        and schema_valid
        and dependencies["jsonschema"]["available"]
        and dependencies["rfc3339_validator"]["available"]
        and dependencies["tzdata"]["available"]
        and self_check["passed"]
        and active_store_backend in ("duckdb", "sqlite_fallback")
        and store_check == "PASS"
    )
    return {
        "schema_version": DIAGNOSTICS_SCHEMA_VERSION,
        "package_name": "meterproof-lite",
        "package_version": LITE_PACKAGE_VERSION,
        "report_schema_id": LITE_REPORT_SCHEMA_ID,
        "guarantee_tier": GUARANTEE_TIER,
        "core_streaming_replay_executed": False,
        "python_version": python_version,
        "python_supported": python_supported,
        "platform_family": sys.platform,
        "dependencies": dependencies,
        "active_store_backend": active_store_backend,
        "schema_valid": schema_valid,
        "self_check": self_check,
        "checks": checks,
        "telemetry_default": "DISABLED",
        "network_calls_made": 0,
        "secrets_read": False,
        "ready": ready,
    }


def doctor_json_bytes(payload: dict[str, Any]) -> bytes:
    """Serialize a doctor payload to deterministic canonical UTF-8 JSON."""
    return (json.dumps(payload, sort_keys=True, indent=2, ensure_ascii=True) + "\n").encode("utf-8")


def doctor_summary_line(payload: dict[str, Any]) -> str:
    """Render a concise single-line human status summary."""
    self_check = payload.get("self_check", {})
    self_check_passed = bool(self_check.get("passed")) if isinstance(self_check, dict) else False
    return (
        f"doctor ready={str(bool(payload.get('ready'))).lower()} "
        f"store_backend={payload.get('active_store_backend')} "
        f"python={payload.get('python_version')} "
        f"python_supported={str(bool(payload.get('python_supported'))).lower()} "
        f"schema_valid={str(bool(payload.get('schema_valid'))).lower()} "
        f"self_check_passed={str(self_check_passed).lower()} "
        f"telemetry={payload.get('telemetry_default')} "
        f"network_calls={payload.get('network_calls_made')} "
        f"secrets_read={str(bool(payload.get('secrets_read'))).lower()}"
    )
