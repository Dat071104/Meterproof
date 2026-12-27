"""Shared builders and validation helpers for Lite audit report contract tests."""

from __future__ import annotations

import copy
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator  # type: ignore[import-untyped]

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "contracts" / "jsonschema" / "lite_audit_report.v1.schema.json"
FIXTURES = ROOT / "tests" / "fixtures" / "contracts" / "lite_audit_report"


def load_json(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def schema() -> dict[str, Any]:
    return load_json(SCHEMA_PATH)


def validator() -> Draft202012Validator:
    return Draft202012Validator(schema(), format_checker=Draft202012Validator.FORMAT_CHECKER)


def schema_errors(candidate: dict[str, Any]) -> list[Any]:
    return list(validator().iter_errors(candidate))


def assert_error_at_path(
    candidate: dict[str, Any],
    path: Sequence[str | int],
    keyword: str | None = None,
    message_contains: str | None = None,
) -> None:
    errors = schema_errors(candidate)
    assert errors, "expected the candidate to be rejected"
    matches = [
        error
        for error in errors
        if list(error.absolute_path) == list(path)
        and (keyword is None or error.validator == keyword)
        and (message_contains is None or message_contains in error.message)
    ]
    assert matches, [
        (list(error.absolute_path), error.validator, error.message) for error in errors
    ]


def finding(
    category: str,
    severity: str,
    *,
    finding_id: str = "F-1",
    summary: str = "Synthetic local finding.",
    suggestion: str = "Review the cited local evidence.",
    source_ids: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "finding_id": finding_id,
        "category": category,
        "severity": severity,
        "summary": summary,
        "source_ids": ["source-1"] if source_ids is None else source_ids,
        "suggestion": suggestion,
    }


def with_finding(report: dict[str, Any], item: dict[str, Any]) -> dict[str, Any]:
    report["findings"] = [copy.deepcopy(item)]
    return report


def base_report() -> dict[str, Any]:
    return {
        "schema_version": "meterproof.lite_audit_report.v1",
        "guarantee_tier": "LITE_LOCAL_EXPORT_ONLY",
        "core_streaming_replay_executed": False,
        "origin": "SYNTHETIC",
        "generator_version": "meterproof-lite/0.1.0-dev",
        "period": {
            "start": "2026-12-01T00:00:00Z",
            "end": "2026-12-02T00:00:00Z",
            "timezone": "UTC",
            "boundary": "[start, end)",
        },
        "policy_version": "demo-v1",
        "coverage": {
            "app_logs_covered": True,
            "provider_records_covered": True,
            "invoice_supplied": True,
            "invoice_covered": True,
            "unlinked_timeouts_count": 0,
            "exclusions": [],
        },
        "totals": {
            "currency": "USD",
            "known_provider_spend": "0.020000000000",
            "unattributed_provider_spend": "0.000000000000",
            "customer_charge": "0.05",
            "billable_units": 1,
            "invoice_amount": "0.050000000000",
        },
        "business_verdict": "VERIFIED_LOCAL_SCOPE",
        "findings": [],
        "inputs": [
            {
                "role": "app_logs",
                "sha256": "a" * 64,
                "rows_accepted": 2,
                "rows_excluded": 0,
            },
            {
                "role": "provider_records",
                "sha256": "b" * 64,
                "rows_accepted": 2,
                "rows_excluded": 0,
            },
            {
                "role": "policy",
                "sha256": "c" * 64,
                "rows_accepted": 1,
                "rows_excluded": 0,
            },
            {
                "role": "invoice",
                "sha256": "d" * 64,
                "rows_accepted": 1,
                "rows_excluded": 0,
            },
        ],
        "weakened_guarantees_notice": (
            "Lite analyzes user-supplied local exports only; it cannot detect an undeclared "
            "truncated export, does not execute Kafka/Flink streaming replay, verify WAL/CDC, "
            "provide CAS publication, or establish provider completeness."
        ),
    }


def verified_without_invoice() -> dict[str, Any]:
    report = base_report()
    report["coverage"]["invoice_supplied"] = False
    report["coverage"]["invoice_covered"] = False
    report["coverage"]["exclusions"] = [
        "No invoice was supplied; verified for app-log, provider and policy checks only."
    ]
    report["totals"]["invoice_amount"] = None
    report["inputs"] = [item for item in report["inputs"] if item["role"] != "invoice"]
    return report


def incomplete_partial_invoice() -> dict[str, Any]:
    report = base_report()
    report["coverage"]["invoice_supplied"] = True
    report["coverage"]["invoice_covered"] = False
    report["coverage"]["exclusions"] = [
        "Invoice export is partial; invoice coverage is not established."
    ]
    report["totals"]["invoice_amount"] = None
    report["business_verdict"] = "INCOMPLETE"
    report["findings"] = [finding("coverage_gap", "WARNING", finding_id="F-COVERAGE-1")]
    return report


def mismatch_report() -> dict[str, Any]:
    report = base_report()
    report["totals"]["invoice_amount"] = "0.060000000000"
    report["business_verdict"] = "MISMATCH"
    report["findings"] = [
        finding(
            "invoice_difference",
            "ERROR",
            finding_id="F-INVOICE-1",
            summary="Observed invoice amount differs from the policy-derived customer charge.",
            suggestion="Review the invoice difference within the declared covered scope.",
        )
    ]
    return report


def undetermined_timeout_report() -> dict[str, Any]:
    report = base_report()
    report["coverage"]["unlinked_timeouts_count"] = 1
    report["business_verdict"] = "UNDETERMINED"
    report["findings"] = [finding("unlinked_timeout", "WARNING", finding_id="F-TIMEOUT-1")]
    return report


def invoice_difference_uncovered_report() -> dict[str, Any]:
    report = base_report()
    report["coverage"]["invoice_covered"] = False
    report["coverage"]["exclusions"] = [
        "Invoice export is partial; invoice coverage is not established."
    ]
    report["totals"]["invoice_amount"] = None
    report["business_verdict"] = "INCOMPLETE"
    report["findings"] = [
        finding("invoice_difference", "ERROR", finding_id="F-INVOICE-1"),
        finding("coverage_gap", "WARNING", finding_id="F-COVERAGE-1"),
    ]
    return report


def invoice_difference_without_customer_charge_report() -> dict[str, Any]:
    report = base_report()
    report["coverage"]["app_logs_covered"] = False
    report["coverage"]["exclusions"] = ["App-log export had no usable in-period rows."]
    report["totals"]["billable_units"] = None
    report["totals"]["customer_charge"] = None
    report["business_verdict"] = "INCOMPLETE"
    report["findings"] = [
        finding("invoice_difference", "ERROR", finding_id="F-INVOICE-1"),
        finding("coverage_gap", "WARNING", finding_id="F-COVERAGE-1"),
    ]
    return report


def unlinked_timeout_without_count_report() -> dict[str, Any]:
    report = base_report()
    report["business_verdict"] = "UNDETERMINED"
    report["findings"] = [finding("unlinked_timeout", "WARNING", finding_id="F-TIMEOUT-1")]
    return report
