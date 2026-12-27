"""Report assembly and schema validation for METERPROOF Lite (L1.2)."""

from __future__ import annotations

import json
import re
from decimal import ROUND_HALF_EVEN, Decimal, Inexact, localcontext
from typing import Any

from jsonschema import Draft202012Validator  # type: ignore[import-untyped]

from . import GUARANTEE_TIER, LITE_PACKAGE_VERSION, LITE_REPORT_SCHEMA_ID
from .adapters import AuditError, Policy
from .boundary import load_lite_report_schema

GENERATOR_VERSION = f"meterproof-lite/{LITE_PACKAGE_VERSION}"
WEAKENED_GUARANTEES_NOTICE = (
    "Lite analyzes user-supplied local exports only; it cannot detect an undeclared "
    "truncated export, does not execute Kafka/Flink streaming replay, verify WAL/CDC, "
    "provide CAS publication, or establish provider completeness."
)
SCHEMA_VERSION = LITE_REPORT_SCHEMA_ID
CURRENCY = "USD"


class ReportValidationError(RuntimeError):
    """Internal invariant failure; never contains record values."""


def check_report_amount(value: str | None, message: str) -> None:
    if value is None:
        return
    integer_part = value.split(".", 1)[0]
    if not re.fullmatch(r"(0|[1-9][0-9]{0,11})", integer_part):
        raise AuditError(message)


def decimal_sum(values: list[Decimal]) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = 80
        ctx.traps[Inexact] = True
        total = Decimal(0)
        for value in values:
            total += value
        return total


def charge_amount(units: int, unit_price: Decimal) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = 80
        ctx.traps[Inexact] = True
        gross = Decimal(units) * unit_price
    with localcontext() as ctx:
        ctx.prec = 80
        ctx.traps[Inexact] = False
        return gross.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)


def fmt12(value: Decimal) -> str:
    text = format(value, "f")
    whole, _, frac = text.partition(".")
    if len(frac) > 12:
        raise ArithmeticError("money result exceeds 12 fractional digits")
    return f"{whole}.{frac.ljust(12, '0')}"


def fmt2(value: Decimal) -> str:
    return format(value, "f")


_VALIDATOR: Any | None = None


def _validator() -> Any:
    global _VALIDATOR
    if _VALIDATOR is None:
        schema = load_lite_report_schema()
        _VALIDATOR = Draft202012Validator(
            schema, format_checker=Draft202012Validator.FORMAT_CHECKER
        )
    return _VALIDATOR


def validate_report(report: dict[str, Any]) -> None:
    errors = list(_validator().iter_errors(report))
    if errors:
        first = errors[0]
        path = "/".join(str(part) for part in first.absolute_path)
        raise ReportValidationError(f"report schema validation failed at {path or 'root'}")
    ids = [item["finding_id"] for item in report["findings"]]
    if len(ids) != len(set(ids)):
        raise ReportValidationError("report contains duplicate finding_id values")


def finalize_findings(
    findings: list[tuple[str, str, str, str, list[str], str]],
    category_order: dict[str, int],
) -> list[dict[str, Any]]:
    findings.sort(key=lambda item: (category_order[item[0]], tuple(item[4]), item[2], item[5]))
    counters: dict[str, int] = {}
    rendered: list[dict[str, Any]] = []
    for category, severity, summary, suggestion, ids, prefix in findings:
        counters[prefix] = counters.get(prefix, 0) + 1
        rendered.append(
            {
                "finding_id": f"{prefix}-{counters[prefix]}",
                "category": category,
                "severity": severity,
                "summary": summary,
                "source_ids": ids,
                "suggestion": suggestion,
            }
        )
    return rendered


def build_inputs(
    *,
    app_sha: str,
    app_accepted: int,
    app_excluded: int,
    provider_sha: str,
    provider_accepted: int,
    provider_excluded: int,
    policy_sha: str,
    invoice_supplied: bool,
    invoice_sha: str = "",
    invoice_accepted: int = 0,
    invoice_excluded: int = 0,
) -> list[dict[str, Any]]:
    inputs: list[dict[str, Any]] = [
        {
            "role": "app_logs",
            "sha256": app_sha,
            "rows_accepted": app_accepted,
            "rows_excluded": app_excluded,
        },
        {
            "role": "provider_records",
            "sha256": provider_sha,
            "rows_accepted": provider_accepted,
            "rows_excluded": provider_excluded,
        },
        {"role": "policy", "sha256": policy_sha, "rows_accepted": 1, "rows_excluded": 0},
    ]
    if invoice_supplied:
        inputs.append(
            {
                "role": "invoice",
                "sha256": invoice_sha,
                "rows_accepted": invoice_accepted,
                "rows_excluded": invoice_excluded,
            }
        )
    return inputs


def build_report(
    *,
    origin: str,
    policy: Policy,
    app_logs_covered: bool,
    provider_records_covered: bool,
    invoice_supplied: bool,
    invoice_covered: bool,
    unlinked_timeouts_count: int,
    exclusions: list[str],
    known_provider_spend: str | None,
    unattributed_provider_spend: str | None,
    customer_charge: str | None,
    billable_units: int | None,
    invoice_amount: str | None,
    business_verdict: str,
    findings: list[dict[str, Any]],
    inputs: list[dict[str, Any]],
) -> dict[str, Any]:
    coverage = {
        "app_logs_covered": app_logs_covered,
        "provider_records_covered": provider_records_covered,
        "invoice_supplied": invoice_supplied,
        "invoice_covered": invoice_covered,
        "unlinked_timeouts_count": unlinked_timeouts_count,
        "exclusions": exclusions,
    }
    totals = {
        "known_provider_spend": known_provider_spend,
        "unattributed_provider_spend": unattributed_provider_spend,
        "customer_charge": customer_charge,
        "billable_units": billable_units,
        "invoice_amount": invoice_amount,
    }
    report: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "guarantee_tier": GUARANTEE_TIER,
        "core_streaming_replay_executed": False,
        "origin": origin,
        "generator_version": GENERATOR_VERSION,
        "period": {
            "start": policy.period_start_text,
            "end": policy.period_end_text,
            "timezone": policy.timezone,
            "boundary": "[start, end)",
        },
        "policy_version": policy.policy_version,
        "coverage": coverage,
        "totals": {"currency": CURRENCY, **totals},
        "business_verdict": business_verdict,
        "findings": findings,
        "inputs": inputs,
        "weakened_guarantees_notice": WEAKENED_GUARANTEES_NOTICE,
    }
    validate_report(report)
    return report


def to_json_bytes(report: dict[str, Any]) -> bytes:
    return (json.dumps(report, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def exit_code_for(verdict: str) -> int:
    if verdict == "VERIFIED_LOCAL_SCOPE":
        return 0
    if verdict == "MISMATCH":
        return 2
    if verdict in ("INCOMPLETE", "UNDETERMINED"):
        return 3
    raise ReportValidationError("unknown business verdict")
