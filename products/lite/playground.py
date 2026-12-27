"""Minimal reproducible MP-004 local failure playground (L2.4, SYNTHETIC only)."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

from . import _adapter_io
from .adapters import AuditError

PLAYGROUND_ORIGIN = "SYNTHETIC"
PLAYGROUND_GUARANTEE_TIER = "LITE_LOCAL_EXPORT_ONLY"
PLAYGROUND_CORE_STREAMING_REPLAY_EXECUTED = False
PLAYGROUND_SUMMARY_SCHEMA_VERSION = "meterproof.lite_playground_summary.v1"
SCENARIO_ORDER = (
    "mp004-covered-billed",
    "mp004-timeout-unlinked",
    "mp004-pricing-mismatch",
    "mp004-partial-coverage",
)
SCENARIOS: dict[str, dict[str, Any]] = {
    "mp004-covered-billed": {
        "name": "mp004-covered-billed",
        "origin": PLAYGROUND_ORIGIN,
        "guarantee_tier": PLAYGROUND_GUARANTEE_TIER,
        "core_streaming_replay_executed": PLAYGROUND_CORE_STREAMING_REPLAY_EXECUTED,
        "expected_verdict": "VERIFIED_LOCAL_SCOPE",
        "expected_exit_code": 0,
        "partial": (),
        "description": "SYNTHETIC MP-004-compatible retry-after-dropped-response slice: Attempt A billed 0.012 + Attempt B billed 0.009 = 0.021000000000 USD; 1 billable request; customer charge 0.05 USD; invoice reconciled.",
        "files": {
            "app_logs.jsonl": b'{"schema_version":"app_logs.v1","source_receipt_id":"mp004-rcpt-intent-1","source_event_id":"mp004-evt-intent-1","logical_request_id":"mp004-req-001","occurred_at":"2026-11-15T10:00:00Z","timezone":"UTC","outcome":"REQUEST_INTENT","provider":"openrouter","model":"synthetic/mp004-model"}\n{"schema_version":"app_logs.v1","source_receipt_id":"mp004-rcpt-app-a","source_event_id":"mp004-evt-app-a","logical_request_id":"mp004-req-001","occurred_at":"2026-11-15T10:00:02Z","timezone":"UTC","outcome":"UNKNOWN_PROVIDER_OUTCOME","provider":"openrouter","model":"synthetic/mp004-model","provider_attempt_id":"mp004-att-a"}\n{"schema_version":"app_logs.v1","source_receipt_id":"mp004-rcpt-app-b","source_event_id":"mp004-evt-app-b","logical_request_id":"mp004-req-001","occurred_at":"2026-11-15T10:00:06Z","timezone":"UTC","outcome":"APP_OBSERVED_SUCCESS","provider":"openrouter","model":"synthetic/mp004-model","provider_attempt_id":"mp004-att-b","provider_generation_id":"mp004-gen-b"}\n',
            "provider_records.json": b'{\n  "schema_version": "provider_records.v1",\n  "records": [\n    {\n      "schema_version": "provider_records.v1",\n      "source_receipt_id": "mp004-rcpt-prov-a",\n      "provider_generation_id": "mp004-gen-a",\n      "provider": "openrouter",\n      "model": "synthetic/mp004-model",\n      "observed_at": "2026-11-15T10:00:04Z",\n      "outcome": "PROVIDER_CONFIRMED_BILLED",\n      "provider_cost_usd": "0.012",\n      "provider_attempt_id": "mp004-att-a",\n      "currency": "USD"\n    },\n    {\n      "schema_version": "provider_records.v1",\n      "source_receipt_id": "mp004-rcpt-prov-b-v1",\n      "provider_generation_id": "mp004-gen-b",\n      "provider": "openrouter",\n      "model": "synthetic/mp004-model",\n      "observed_at": "2026-11-15T10:00:08Z",\n      "outcome": "PROVIDER_CONFIRMED_BILLED",\n      "provider_cost_usd": "0.009",\n      "provider_attempt_id": "mp004-att-b",\n      "currency": "USD"\n    }\n  ]\n}\n',
            "policy.json": b'{\n  "schema_version": "policy.v1",\n  "policy_version": "mp004-v1",\n  "currency": "USD",\n  "unit_price": "0.05",\n  "rounding": "ROUND_HALF_EVEN",\n  "period_start": "2026-11-01T00:00:00Z",\n  "period_end": "2026-12-01T00:00:00Z",\n  "timezone": "UTC",\n  "billing_period_id": "2026-11-01_UTC"\n}\n',
            "invoice.csv": b"schema_version,invoice_id,invoice_line_id,period_start,period_end,timezone,currency,invoice_amount,line_amount\ninvoice_export.v1,mp004-inv-1,mp004-line-1,2026-11-01T00:00:00Z,2026-12-01T00:00:00Z,UTC,USD,0.05,0.05\n",
        },
    },
    "mp004-timeout-unlinked": {
        "name": "mp004-timeout-unlinked",
        "origin": PLAYGROUND_ORIGIN,
        "guarantee_tier": PLAYGROUND_GUARANTEE_TIER,
        "core_streaming_replay_executed": PLAYGROUND_CORE_STREAMING_REPLAY_EXECUTED,
        "expected_verdict": "UNDETERMINED",
        "expected_exit_code": 3,
        "partial": (),
        "description": "SYNTHETIC MP-004-compatible true timeout with UNKNOWN_PROVIDER_OUTCOME and no provider_generation_id; unknown is never zero.",
        "files": {
            "app_logs.jsonl": b'{"schema_version":"app_logs.v1","source_receipt_id":"mp004-timeout-rcpt-app-1","source_event_id":"mp004-timeout-evt-app-1","logical_request_id":"mp004-timeout-req-1","occurred_at":"2026-11-15T11:00:02Z","timezone":"UTC","outcome":"UNKNOWN_PROVIDER_OUTCOME","provider":"openrouter","model":"synthetic/mp004-model","provider_attempt_id":"mp004-timeout-att-1"}\n',
            "provider_records.json": b'{\n  "schema_version": "provider_records.v1",\n  "records": [\n    {\n      "schema_version": "provider_records.v1",\n      "source_receipt_id": "mp004-timeout-rcpt-prov-0",\n      "provider_generation_id": "mp004-timeout-gen-0",\n      "provider": "openrouter",\n      "model": "synthetic/mp004-model",\n      "observed_at": "2026-11-15T11:00:04Z",\n      "outcome": "PROVIDER_CONFIRMED_NOT_BILLED",\n      "provider_cost_usd": null,\n      "currency": "USD"\n    }\n  ]\n}\n',
            "policy.json": b'{\n  "schema_version": "policy.v1",\n  "policy_version": "mp004-v1",\n  "currency": "USD",\n  "unit_price": "0.05",\n  "rounding": "ROUND_HALF_EVEN",\n  "period_start": "2026-11-01T00:00:00Z",\n  "period_end": "2026-12-01T00:00:00Z",\n  "timezone": "UTC",\n  "billing_period_id": "2026-11-01_UTC"\n}\n',
            "invoice.csv": b"schema_version,invoice_id,invoice_line_id,period_start,period_end,timezone,currency,invoice_amount,line_amount\ninvoice_export.v1,mp004-timeout-inv-1,mp004-timeout-line-1,2026-11-01T00:00:00Z,2026-12-01T00:00:00Z,UTC,USD,0.00,0.00\n",
        },
    },
    "mp004-pricing-mismatch": {
        "name": "mp004-pricing-mismatch",
        "origin": PLAYGROUND_ORIGIN,
        "guarantee_tier": PLAYGROUND_GUARANTEE_TIER,
        "core_streaming_replay_executed": PLAYGROUND_CORE_STREAMING_REPLAY_EXECUTED,
        "expected_verdict": "MISMATCH",
        "expected_exit_code": 2,
        "partial": (),
        "description": "SYNTHETIC MP-004-compatible covered scope whose 0.06 USD invoice differs from the 0.05 USD policy-derived customer charge.",
        "files": {
            "app_logs.jsonl": b'{"schema_version":"app_logs.v1","source_receipt_id":"mp004-mm-rcpt-app-1","source_event_id":"mp004-mm-evt-app-1","logical_request_id":"mp004-mm-req-1","occurred_at":"2026-11-15T12:00:02Z","timezone":"UTC","outcome":"APP_OBSERVED_SUCCESS","provider":"openrouter","model":"synthetic/mp004-model","provider_attempt_id":"mp004-mm-att-1","provider_generation_id":"mp004-mm-gen-1"}\n',
            "provider_records.json": b'{\n  "schema_version": "provider_records.v1",\n  "records": [\n    {\n      "schema_version": "provider_records.v1",\n      "source_receipt_id": "mp004-mm-rcpt-prov-1",\n      "provider_generation_id": "mp004-mm-gen-1",\n      "provider": "openrouter",\n      "model": "synthetic/mp004-model",\n      "observed_at": "2026-11-15T12:00:04Z",\n      "outcome": "PROVIDER_CONFIRMED_BILLED",\n      "provider_cost_usd": "0.020",\n      "provider_attempt_id": "mp004-mm-att-1",\n      "currency": "USD"\n    }\n  ]\n}\n',
            "policy.json": b'{\n  "schema_version": "policy.v1",\n  "policy_version": "mp004-v1",\n  "currency": "USD",\n  "unit_price": "0.05",\n  "rounding": "ROUND_HALF_EVEN",\n  "period_start": "2026-11-01T00:00:00Z",\n  "period_end": "2026-12-01T00:00:00Z",\n  "timezone": "UTC",\n  "billing_period_id": "2026-11-01_UTC"\n}\n',
            "invoice.csv": b"schema_version,invoice_id,invoice_line_id,period_start,period_end,timezone,currency,invoice_amount,line_amount\ninvoice_export.v1,mp004-mm-inv-1,mp004-mm-line-1,2026-11-01T00:00:00Z,2026-12-01T00:00:00Z,UTC,USD,0.06,0.06\n",
        },
    },
    "mp004-partial-coverage": {
        "name": "mp004-partial-coverage",
        "origin": PLAYGROUND_ORIGIN,
        "guarantee_tier": PLAYGROUND_GUARANTEE_TIER,
        "core_streaming_replay_executed": PLAYGROUND_CORE_STREAMING_REPLAY_EXECUTED,
        "expected_verdict": "INCOMPLETE",
        "expected_exit_code": 3,
        "partial": ("provider-records",),
        "description": "SYNTHETIC MP-004-compatible covered evidence run with declared partial provider-records; a partial export cannot be verified.",
        "files": {
            "app_logs.jsonl": b'{"schema_version":"app_logs.v1","source_receipt_id":"mp004-rcpt-intent-1","source_event_id":"mp004-evt-intent-1","logical_request_id":"mp004-req-001","occurred_at":"2026-11-15T10:00:00Z","timezone":"UTC","outcome":"REQUEST_INTENT","provider":"openrouter","model":"synthetic/mp004-model"}\n{"schema_version":"app_logs.v1","source_receipt_id":"mp004-rcpt-app-a","source_event_id":"mp004-evt-app-a","logical_request_id":"mp004-req-001","occurred_at":"2026-11-15T10:00:02Z","timezone":"UTC","outcome":"UNKNOWN_PROVIDER_OUTCOME","provider":"openrouter","model":"synthetic/mp004-model","provider_attempt_id":"mp004-att-a"}\n{"schema_version":"app_logs.v1","source_receipt_id":"mp004-rcpt-app-b","source_event_id":"mp004-evt-app-b","logical_request_id":"mp004-req-001","occurred_at":"2026-11-15T10:00:06Z","timezone":"UTC","outcome":"APP_OBSERVED_SUCCESS","provider":"openrouter","model":"synthetic/mp004-model","provider_attempt_id":"mp004-att-b","provider_generation_id":"mp004-gen-b"}\n',
            "provider_records.json": b'{\n  "schema_version": "provider_records.v1",\n  "records": [\n    {\n      "schema_version": "provider_records.v1",\n      "source_receipt_id": "mp004-rcpt-prov-a",\n      "provider_generation_id": "mp004-gen-a",\n      "provider": "openrouter",\n      "model": "synthetic/mp004-model",\n      "observed_at": "2026-11-15T10:00:04Z",\n      "outcome": "PROVIDER_CONFIRMED_BILLED",\n      "provider_cost_usd": "0.012",\n      "provider_attempt_id": "mp004-att-a",\n      "currency": "USD"\n    },\n    {\n      "schema_version": "provider_records.v1",\n      "source_receipt_id": "mp004-rcpt-prov-b-v1",\n      "provider_generation_id": "mp004-gen-b",\n      "provider": "openrouter",\n      "model": "synthetic/mp004-model",\n      "observed_at": "2026-11-15T10:00:08Z",\n      "outcome": "PROVIDER_CONFIRMED_BILLED",\n      "provider_cost_usd": "0.009",\n      "provider_attempt_id": "mp004-att-b",\n      "currency": "USD"\n    }\n  ]\n}\n',
            "policy.json": b'{\n  "schema_version": "policy.v1",\n  "policy_version": "mp004-v1",\n  "currency": "USD",\n  "unit_price": "0.05",\n  "rounding": "ROUND_HALF_EVEN",\n  "period_start": "2026-11-01T00:00:00Z",\n  "period_end": "2026-12-01T00:00:00Z",\n  "timezone": "UTC",\n  "billing_period_id": "2026-11-01_UTC"\n}\n',
            "invoice.csv": b"schema_version,invoice_id,invoice_line_id,period_start,period_end,timezone,currency,invoice_amount,line_amount\ninvoice_export.v1,mp004-inv-1,mp004-line-1,2026-11-01T00:00:00Z,2026-12-01T00:00:00Z,UTC,USD,0.05,0.05\n",
        },
    },
}

_PAYLOAD_FILENAMES = (
    "app_logs.jsonl",
    "provider_records.json",
    "policy.json",
    "invoice.csv",
)


def _coerce_output_dir(value: Any) -> Path:
    if isinstance(value, str):
        raw = value
    elif isinstance(value, os.PathLike):
        raw_value = os.fspath(value)
        if not isinstance(raw_value, str):
            raise AuditError("playground: invalid output folder path")
        raw = raw_value
    else:
        raise AuditError("playground: invalid output folder path")
    _adapter_io._validate_local_path(raw, "output-dir")
    return Path(raw)


def list_scenarios() -> list[str]:
    """Return deterministic scenario names available in the local playground."""
    return list(SCENARIO_ORDER)


def scenario_listing() -> list[dict[str, Any]]:
    listing: list[dict[str, Any]] = []
    for name in SCENARIO_ORDER:
        scenario = SCENARIOS[name]
        listing.append(
            {
                "scenario": name,
                "origin": scenario["origin"],
                "expected_verdict": scenario["expected_verdict"],
                "expected_exit_code": scenario["expected_exit_code"],
                "guarantee_tier": scenario["guarantee_tier"],
                "core_streaming_replay_executed": scenario["core_streaming_replay_executed"],
                "partial": list(scenario["partial"]),
                "description": scenario["description"],
            }
        )
    return listing


def _selected_scenarios(name: str) -> list[str]:
    if not isinstance(name, str):
        raise AuditError("playground: unsupported scenario")
    if name == "all":
        return list(SCENARIO_ORDER)
    if name not in SCENARIOS:
        raise AuditError("playground: unsupported scenario")
    return [name]


def run_playground(scenario_name: str, output_dir: Any) -> list[dict[str, Any]]:
    """Materialize synthetic MP-004 slices, run local audits and verify expectations."""
    from .sdk import audit_local

    selected = _selected_scenarios(scenario_name)
    target = _coerce_output_dir(output_dir)
    resolved_target = target.resolve()
    resolved_cwd = Path.cwd().resolve()
    if (
        resolved_target == resolved_cwd
        or resolved_target == resolved_cwd.parent
        or resolved_target == resolved_target.parent
    ):
        raise AuditError("playground: refusing to overwrite current, parent, or root directory")
    if target.exists():
        if not target.is_dir():
            raise AuditError("playground: refusing to overwrite existing output path")
        if any(target.iterdir()):
            raise AuditError("playground: refusing to overwrite existing output directory")
    parent = target.parent
    staging: Path | None = None
    try:
        parent.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix=".meterproof-playground-", dir=str(parent)))
    except OSError as exc:
        raise AuditError("playground: output folder cannot be created") from exc
    results: list[dict[str, Any]] = []
    try:
        assert staging is not None
        for name in selected:
            scenario = SCENARIOS[name]
            scenario_dir = staging / name
            scenario_dir.mkdir(parents=True, exist_ok=False)
            payloads: dict[str, bytes] = scenario["files"]
            fixture_hashes: dict[str, str] = {}
            for filename in _PAYLOAD_FILENAMES:
                data = payloads[filename]
                (scenario_dir / filename).write_bytes(data)
                fixture_hashes[filename] = hashlib.sha256(data).hexdigest()
            result = audit_local(
                str(scenario_dir / "app_logs.jsonl"),
                str(scenario_dir / "provider_records.json"),
                str(scenario_dir / "policy.json"),
                invoice=str(scenario_dir / "invoice.csv"),
                partial=tuple(scenario["partial"]),
                origin=PLAYGROUND_ORIGIN,
                store_backend="auto",
            )
            result.write_outputs(
                json_path=str(scenario_dir / "report.json"),
                html_path=str(scenario_dir / "report.html"),
            )
            expected_verdict = str(scenario["expected_verdict"])
            expected_exit = int(scenario["expected_exit_code"])
            observed_verdict = result.business_verdict
            observed_exit = result.exit_code
            matched = observed_verdict == expected_verdict and observed_exit == expected_exit
            item: dict[str, Any] = {
                "scenario": name,
                "origin": PLAYGROUND_ORIGIN,
                "guarantee_tier": PLAYGROUND_GUARANTEE_TIER,
                "core_streaming_replay_executed": False,
                "partial": list(scenario["partial"]),
                "expected_verdict": expected_verdict,
                "observed_verdict": observed_verdict,
                "expected_exit_code": expected_exit,
                "observed_exit_code": observed_exit,
                "match": matched,
                "report_json": f"{name}/report.json",
                "report_html": f"{name}/report.html",
                "fixture_sha256": fixture_hashes,
            }
            if not matched:
                raise AuditError("playground: scenario observed verdict/exit mismatch")
            results.append(item)
        summary = {
            "schema_version": PLAYGROUND_SUMMARY_SCHEMA_VERSION,
            "origin": PLAYGROUND_ORIGIN,
            "guarantee_tier": PLAYGROUND_GUARANTEE_TIER,
            "core_streaming_replay_executed": False,
            "scenarios": results,
        }
        summary_bytes = (json.dumps(summary, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
        (staging / "playground_summary.json").write_bytes(summary_bytes)
        try:
            if target.exists():
                target.rmdir()
            os.replace(staging, target)
        except OSError as exc:
            raise AuditError("playground: failed to publish output directory") from exc
        staging = None
    finally:
        if staging is not None:
            shutil.rmtree(staging, ignore_errors=True)
    return results


def summary_line(item: dict[str, Any]) -> str:
    return (
        f"scenario={item['scenario']} "
        f"expected_verdict={item['expected_verdict']} "
        f"observed_verdict={item['observed_verdict']} "
        f"expected_exit={item['expected_exit_code']} "
        f"observed_exit={item['observed_exit_code']} "
        f"match={str(item['match']).lower()} "
        f"origin={PLAYGROUND_ORIGIN} "
        f"guarantee_tier={PLAYGROUND_GUARANTEE_TIER} "
        f"core_streaming_replay_executed=false"
    )
