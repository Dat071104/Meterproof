"""Governed, version-keyed KPI mart over immutable published verification payloads.

All fixture data is treated as read-only and SYNTHETIC. Money and ratios use
Python Decimal with exact string serialization; binary floats are rejected.
Unknown is never zero, and NOT_PROJECTED_IN_V1 metrics are never guessed.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

ALLOWED_ORIGINS: tuple[str, ...] = ("PRODUCTION", "PILOT", "SANDBOX", "SYNTHETIC")
ALLOWED_EVIDENCE_STATES: tuple[str, ...] = ("COMPLETE", "INCOMPLETE", "UNDETERMINED", "PENDING")
ALLOWED_POINTER_STATUSES: tuple[str, ...] = (
    "CURRENT",
    "NOT_CURRENT_VERSION",
    "UNKNOWN_POINTER_STATUS",
)
UNKNOWN_REASONS: tuple[str, ...] = (
    "NO_EVIDENCE",
    "NOT_IN_REPORT_VERSION",
    "NOT_COMPARABLE",
    "UNRESOLVED_ATTRIBUTION",
    "INCOMPLETE_COVERAGE",
    "INVOICE_ABSENT",
    "SOURCE_NOT_PROJECTED_IN_V1",
    "TOOL_ERROR",
)

CANONICAL_REPORT_METRIC_KEYS: tuple[str, ...] = (
    "report.business_verdict",
    "report.comparison_status",
    "report.coverage_passed",
    "report.known_provider_spend_usd",
    "report.customer_charge_usd",
    "report.invoice_amount_usd",
    "report.spend_vs_invoice_discrepancy_usd",
    "report.coverage.unresolved_count",
    "report.coverage.exclusion_count",
    "report.coverage.receipt_count",
    "report.billable_units",
    "report.usage.request_intents",
    "report.usage.provider_attempts",
    "report.retry_rate",
    "report.unknown_rate",
    "report.unknown_count",
    "report.confirmed_provider_spend_breakdown",
    "report.unlinked_spend_usd",
)

NOT_PROJECTED_IN_V1_METRICS: tuple[str, ...] = (
    "report.billable_units",
    "report.usage.request_intents",
    "report.usage.provider_attempts",
    "report.retry_rate",
    "report.unknown_rate",
    "report.unknown_count",
    "report.confirmed_provider_spend_breakdown",
    "report.unlinked_spend_usd",
)

_NOT_PROJECTED_UNITS: dict[str, str] = {
    "report.billable_units": "COUNT",
    "report.usage.request_intents": "COUNT",
    "report.usage.provider_attempts": "COUNT",
    "report.retry_rate": "RATIO",
    "report.unknown_rate": "RATIO",
    "report.unknown_count": "COUNT",
    "report.confirmed_provider_spend_breakdown": "USD",
    "report.unlinked_spend_usd": "USD",
}

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_DECIMAL_STRING_RE = re.compile(r"^(0|[1-9][0-9]{0,11})(?:\.[0-9]+)?$")
_SIGNED_DECIMAL_STRING_RE = re.compile(r"^-?(0|[1-9][0-9]{0,11})(?:\.[0-9]+)?$")
_INCIDENT_ALLOWLIST_KEYS: tuple[str, ...] = (
    "incident_id",
    "run_id",
    "scope",
    "billing_period_id",
    "origin",
    "source_manifest_sha256",
    "comparison_status",
    "business_verdict",
    "affected_business_keys",
    "coverage_reasons",
    "diff_digest",
    "sanitized_slice",
    "redacted_references",
    "summary_note",
    "created_at",
    "approved_at",
    "approved_by",
    "unknown_outcome",
)

_CROSS_VERSION_DISCLOSURE = (
    "Explicit cross-version disclosure: left and right values each apply only to "
    "their own immutable report version, source manifest, declared scope, and billing period. "
    "Deltas are computed with exact Decimal arithmetic only where both operands are "
    "KNOWN and numeric; they are not a verdict, not aggregate evidence, and not a "
    "financial conclusion."
)


class BindingKeyError(ValueError):
    """A required binding-key field is missing, blank, or structurally invalid."""


class MartPayloadError(ValueError):
    """A supplied read payload is malformed, cross-tenant, or inconsistent."""


def _has_control_character(value: str) -> bool:
    return any(ord(char) < 32 or ord(char) == 127 or 0x80 <= ord(char) <= 0x9F for char in value)


def _require_non_blank(value: Any, field_name: str, *, max_len: int = 128) -> str:
    if not isinstance(value, str):
        raise BindingKeyError(f"{field_name} must be a non-blank string")
    if (
        not value.strip()
        or len(value) > max_len
        or "\n" in value
        or "\r" in value
        or _has_control_character(value)
    ):
        raise BindingKeyError(f"{field_name} must be a bounded non-blank single-line string")
    return value


@dataclass(frozen=True)
class BindingKey:
    """All seven mandatory binding fields for a governed metric row."""

    tenant_id: str
    report_version_id: str
    source_manifest_sha256: str
    run_id: str
    scope: str
    billing_period_id: str
    origin: str

    def __post_init__(self) -> None:
        for field_name in (
            "tenant_id",
            "report_version_id",
            "source_manifest_sha256",
            "run_id",
            "scope",
            "billing_period_id",
            "origin",
        ):
            _require_non_blank(getattr(self, field_name), field_name)
        if _SHA256_RE.fullmatch(self.source_manifest_sha256) is None:
            raise BindingKeyError("source_manifest_sha256 must be 64 lowercase hex characters")
        if self.origin not in ALLOWED_ORIGINS:
            raise BindingKeyError("origin must be one of PRODUCTION, PILOT, SANDBOX, SYNTHETIC")

    def to_dict(self) -> dict[str, str]:
        return {
            "tenant_id": self.tenant_id,
            "report_version_id": self.report_version_id,
            "source_manifest_sha256": self.source_manifest_sha256,
            "run_id": self.run_id,
            "scope": self.scope,
            "billing_period_id": self.billing_period_id,
            "origin": self.origin,
        }


def _metric_known(value: Any, unit: str) -> dict[str, Any]:
    return {"value": value, "state": "KNOWN", "unit": unit, "unknown_reason": None}


def _metric_unknown(unit: str, reason: str) -> dict[str, Any]:
    if reason not in UNKNOWN_REASONS:
        raise MartPayloadError(f"unknown_reason must be one of {UNKNOWN_REASONS}")
    return {"value": None, "state": "UNKNOWN", "unit": unit, "unknown_reason": reason}


def _decimal_value(value: Any, field_name: str, *, allow_negative: bool = False) -> Decimal:
    if isinstance(value, (bool, float)):
        raise MartPayloadError(f"{field_name} must not be a boolean or binary float")
    if isinstance(value, Decimal):
        parsed = value
        if not parsed.is_finite():
            raise MartPayloadError(f"{field_name} must be finite")
        if not allow_negative and parsed < 0:
            raise MartPayloadError(f"{field_name} must be non-negative")
        if parsed == 0 and parsed.is_signed():
            raise MartPayloadError(f"{field_name} must not use a negative zero representation")
        if abs(parsed) >= Decimal(10) ** 12:
            raise MartPayloadError(f"{field_name} exceeds 12 integer digits")
        return parsed
    if isinstance(value, int):
        text = str(value)
    elif isinstance(value, str):
        text = value
    else:
        raise MartPayloadError(f"{field_name} must be an exact decimal string")
    if _has_control_character(text):
        raise MartPayloadError(f"{field_name} contains control characters")
    pattern = _SIGNED_DECIMAL_STRING_RE if allow_negative else _DECIMAL_STRING_RE
    if pattern.fullmatch(text) is None:
        raise MartPayloadError(f"{field_name} must be an exact canonical decimal string")
    parsed = Decimal(text)
    if not parsed.is_finite():
        raise MartPayloadError(f"{field_name} must be finite")
    if not allow_negative and parsed < 0:
        raise MartPayloadError(f"{field_name} must be non-negative")
    if parsed == 0 and text.startswith("-"):
        raise MartPayloadError(f"{field_name} must not use a negative zero representation")
    return parsed


def _format_decimal(value: Any, places: int, field_name: str) -> str:
    parsed = _decimal_value(value, field_name)
    formatted = format(parsed, f".{places}f")
    if Decimal(formatted) != parsed:
        raise MartPayloadError(f"{field_name} cannot be represented exactly at {places} dp")
    if formatted.startswith("-0.") and Decimal(formatted) == 0:
        return formatted[1:]
    return formatted


def _decimal_plain(value: Decimal, places: int = 12) -> str:
    if value == 0:
        value = Decimal(0)
    formatted = format(value, f".{places}f")
    if Decimal(formatted) != value:
        raise MartPayloadError("decimal delta cannot be represented exactly")
    return formatted


def _pointer_status_for(report_version_id: str, current_report_version_id: str | None) -> str:
    if current_report_version_id is None:
        return "UNKNOWN_POINTER_STATUS"
    if current_report_version_id == report_version_id:
        return "CURRENT"
    return "NOT_CURRENT_VERSION"


def _coverage_identity_ok(summary: Mapping[str, Any], binding: BindingKey) -> bool:
    if "tenant_id" in summary and summary["tenant_id"] != binding.tenant_id:
        return False
    expected = {
        "report_version_id": binding.report_version_id,
        "run_id": binding.run_id,
        "scope": binding.scope,
        "billing_period_id": binding.billing_period_id,
        "origin": binding.origin,
        "source_manifest_sha256": binding.source_manifest_sha256,
    }
    for key, expected_value in expected.items():
        if key not in summary or summary[key] != expected_value:
            return False
    return True


def build_report_metrics(
    detail_payload: Mapping[str, Any],
    coverage_payload: Mapping[str, Any] | None,
    *,
    tenant_id: str,
    current_report_version_id: str | None,
) -> dict[str, Any]:
    """Build a schema-shaped atlas_report_metrics.v1 document deterministically."""
    if not isinstance(detail_payload, Mapping):
        raise MartPayloadError("detail_payload must be a mapping")
    if not isinstance(tenant_id, str) or not tenant_id.strip():
        raise MartPayloadError("tenant_id must be a non-blank string")
    report = detail_payload.get("report")
    if not isinstance(report, Mapping):
        raise MartPayloadError("detail_payload must contain a report mapping")
    if report.get("tenant_id") != tenant_id:
        raise MartPayloadError("report payload tenant does not match authorized tenant")
    if coverage_payload is not None and not isinstance(coverage_payload, Mapping):
        raise MartPayloadError("coverage_payload must be a mapping or None")

    try:
        binding = BindingKey(
            tenant_id=tenant_id,
            report_version_id=_require_non_blank(
                report.get("report_version_id"), "report_version_id"
            ),
            source_manifest_sha256=_require_non_blank(
                report.get("source_manifest_sha256"), "source_manifest_sha256"
            ),
            run_id=_require_non_blank(detail_payload.get("run_id"), "run_id"),
            scope=_require_non_blank(detail_payload.get("scope"), "scope"),
            billing_period_id=_require_non_blank(
                report.get("billing_period_id"), "billing_period_id"
            ),
            origin=_require_non_blank(report.get("origin"), "origin"),
        )
    except BindingKeyError as exc:
        raise MartPayloadError(str(exc)) from exc

    summary_raw: Any = coverage_payload
    if summary_raw is None:
        summary_raw = detail_payload.get("coverage_summary")
    if summary_raw is not None and not isinstance(summary_raw, Mapping):
        raise MartPayloadError("coverage summary must be a mapping or None")
    summary: Mapping[str, Any] | None = summary_raw
    if summary is not None and not _coverage_identity_ok(summary, binding):
        raise MartPayloadError("coverage payload does not match report binding key")

    pointer_status = _pointer_status_for(binding.report_version_id, current_report_version_id)
    stale_warning = pointer_status != "CURRENT"

    evidence_state_raw = summary.get("evidence_state") if summary is not None else None
    if evidence_state_raw is not None and evidence_state_raw not in ALLOWED_EVIDENCE_STATES:
        raise MartPayloadError("coverage evidence_state is not an approved value")
    evidence_state = evidence_state_raw if isinstance(evidence_state_raw, str) else None

    metrics: dict[str, dict[str, Any]] = {}

    business_verdict = report.get("business_verdict")
    if isinstance(business_verdict, str) and business_verdict.strip():
        metrics["report.business_verdict"] = _metric_known(business_verdict, "ENUM")
    else:
        metrics["report.business_verdict"] = _metric_unknown("ENUM", "NO_EVIDENCE")

    comparison_status = summary.get("comparison_status") if summary is not None else None
    if summary is None:
        metrics["report.comparison_status"] = _metric_unknown("ENUM", "NO_EVIDENCE")
    elif isinstance(comparison_status, str) and comparison_status.strip():
        metrics["report.comparison_status"] = _metric_known(comparison_status, "ENUM")
    else:
        metrics["report.comparison_status"] = _metric_unknown("ENUM", "NOT_IN_REPORT_VERSION")

    raw_coverage_passed = summary.get("coverage_passed") if summary is not None else None
    if summary is None:
        metrics["report.coverage_passed"] = _metric_unknown("BOOL", "NO_EVIDENCE")
    elif isinstance(raw_coverage_passed, bool):
        metrics["report.coverage_passed"] = _metric_known(raw_coverage_passed, "BOOL")
    elif raw_coverage_passed is None:
        metrics["report.coverage_passed"] = _metric_unknown("BOOL", "NOT_IN_REPORT_VERSION")
    else:
        raise MartPayloadError("coverage_passed must be a boolean")

    known_spend_raw = report.get("known_provider_spend_usd")
    if known_spend_raw is None:
        metrics["report.known_provider_spend_usd"] = _metric_unknown("USD", "NO_EVIDENCE")
        spend_known = False
    else:
        spend_known = True
        metrics["report.known_provider_spend_usd"] = _metric_known(
            _format_decimal(known_spend_raw, 12, "known_provider_spend_usd"), "USD"
        )

    customer_charge_raw = report.get("customer_charge_usd")
    if customer_charge_raw is None:
        metrics["report.customer_charge_usd"] = _metric_unknown("USD", "NO_EVIDENCE")
    else:
        metrics["report.customer_charge_usd"] = _metric_known(
            _format_decimal(customer_charge_raw, 2, "customer_charge_usd"), "USD"
        )

    invoice_raw = report.get("invoice_amount_usd")
    if invoice_raw is None:
        metrics["report.invoice_amount_usd"] = _metric_unknown("USD", "INVOICE_ABSENT")
    else:
        metrics["report.invoice_amount_usd"] = _metric_known(
            _format_decimal(invoice_raw, 12, "invoice_amount_usd"), "USD"
        )

    if invoice_raw is None:
        metrics["report.spend_vs_invoice_discrepancy_usd"] = _metric_unknown(
            "USD", "INVOICE_ABSENT"
        )
    elif not spend_known or summary is None:
        metrics["report.spend_vs_invoice_discrepancy_usd"] = _metric_unknown(
            "USD", "NOT_COMPARABLE"
        )
    else:
        comparable = (
            summary.get("comparison_status") == "EQUAL"
            and summary.get("coverage_passed") is True
            and summary.get("evidence_state") == "COMPLETE"
            and summary.get("business_verdict") == "VERIFIED"
            and report.get("business_verdict") == "VERIFIED"
        )
        if not comparable:
            metrics["report.spend_vs_invoice_discrepancy_usd"] = _metric_unknown(
                "USD", "NOT_COMPARABLE"
            )
        else:
            difference = _decimal_value(invoice_raw, "invoice_amount_usd") - _decimal_value(
                known_spend_raw, "known_provider_spend_usd"
            )
            metrics["report.spend_vs_invoice_discrepancy_usd"] = _metric_known(
                _decimal_plain(difference), "USD"
            )

    for key, field_name in (
        ("report.coverage.unresolved_count", "unresolved_count"),
        ("report.coverage.exclusion_count", "exclusion_count"),
        ("report.coverage.receipt_count", "receipt_count"),
    ):
        if summary is None:
            metrics[key] = _metric_unknown("COUNT", "NO_EVIDENCE")
            continue
        value = summary.get(field_name)
        if value is None:
            metrics[key] = _metric_unknown("COUNT", "NOT_IN_REPORT_VERSION")
        elif isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise MartPayloadError(f"{field_name} must be a non-negative integer")
        else:
            metrics[key] = _metric_known(value, "COUNT")

    for key in NOT_PROJECTED_IN_V1_METRICS:
        metrics[key] = _metric_unknown(_NOT_PROJECTED_UNITS[key], "SOURCE_NOT_PROJECTED_IN_V1")

    return {
        "schema_version": "atlas_report_metrics.v1",
        "binding_key": binding.to_dict(),
        "pointer_status": pointer_status,
        "stale_warning": stale_warning,
        "published_eligible": evidence_state == "COMPLETE",
        "evidence_state": evidence_state,
        "metrics": {key: metrics[key] for key in CANONICAL_REPORT_METRIC_KEYS},
    }


class AtlasKpiMart:
    """In-memory immutable version-keyed KPI mart/cache isolated by tenant/manifest."""

    def __init__(self) -> None:
        self._entries: dict[tuple[str, str, str], dict[str, Any]] = {}

    def put_report(
        self,
        detail_payload: Mapping[str, Any],
        coverage_payload: Mapping[str, Any] | None,
        *,
        tenant_id: str,
        current_report_version_id: str | None,
    ) -> dict[str, Any]:
        document = build_report_metrics(
            detail_payload,
            coverage_payload,
            tenant_id=tenant_id,
            current_report_version_id=current_report_version_id,
        )
        binding = document["binding_key"]
        cache_key = (
            binding["tenant_id"],
            binding["report_version_id"],
            binding["source_manifest_sha256"],
        )
        stored = copy.deepcopy(document)
        if cache_key in self._entries:
            existing = self._entries[cache_key]
            if existing["binding_key"] != stored["binding_key"]:
                raise MartPayloadError("cache key collides across binding scopes or origins")
            if existing["metrics"] != stored["metrics"]:
                raise MartPayloadError("immutable cached KPI values cannot be overwritten")
            if (
                existing["evidence_state"] != stored["evidence_state"]
                or existing["published_eligible"] != stored["published_eligible"]
            ):
                raise MartPayloadError("immutable cached report metadata cannot be overwritten")
        else:
            self._entries[cache_key] = stored
        return self._fresh(cache_key, current_report_version_id)

    def _fresh(
        self, cache_key: tuple[str, str, str], current_report_version_id: str | None
    ) -> dict[str, Any]:
        existing = self._entries[cache_key]
        refreshed = copy.deepcopy(existing)
        pointer_status = _pointer_status_for(
            refreshed["binding_key"]["report_version_id"], current_report_version_id
        )
        refreshed["pointer_status"] = pointer_status
        refreshed["stale_warning"] = pointer_status != "CURRENT"
        return refreshed

    def get_report(
        self,
        tenant_id: str,
        report_version_id: str,
        source_manifest_sha256: str,
        *,
        current_report_version_id: str | None,
    ) -> dict[str, Any] | None:
        cache_key = (tenant_id, report_version_id, source_manifest_sha256)
        if cache_key not in self._entries:
            return None
        return self._fresh(cache_key, current_report_version_id)

    def refresh_pointer_status(
        self,
        tenant_id: str,
        report_version_id: str,
        source_manifest_sha256: str,
        *,
        current_report_version_id: str | None,
    ) -> dict[str, Any] | None:
        return self.get_report(
            tenant_id,
            report_version_id,
            source_manifest_sha256,
            current_report_version_id=current_report_version_id,
        )

    def compare_report_versions(
        self, version_a: Mapping[str, Any], version_b: Mapping[str, Any]
    ) -> dict[str, Any]:
        for label, doc in (("left", version_a), ("right", version_b)):
            if not isinstance(doc, Mapping):
                raise MartPayloadError(f"{label} version document must be a mapping")
            if not isinstance(doc.get("binding_key"), Mapping):
                raise MartPayloadError(f"{label} version document missing binding_key")
            if not isinstance(doc.get("metrics"), Mapping):
                raise MartPayloadError(f"{label} version document missing metrics")
        left_binding = dict(version_a["binding_key"])
        right_binding = dict(version_b["binding_key"])
        if left_binding.get("tenant_id") != right_binding.get("tenant_id"):
            raise MartPayloadError("cross-tenant report comparison is forbidden")
        if left_binding.get("origin") != right_binding.get("origin"):
            raise MartPayloadError("cross-origin report comparison is forbidden")
        if left_binding.get("scope") != right_binding.get("scope"):
            raise MartPayloadError("cross-scope report comparison is forbidden")
        if left_binding.get("billing_period_id") != right_binding.get("billing_period_id"):
            raise MartPayloadError("cross-period report comparison is forbidden")
        left_metrics = version_a["metrics"]
        right_metrics = version_b["metrics"]

        deltas: dict[str, dict[str, Any]] = {}
        unavailable: list[str] = []
        for key in CANONICAL_REPORT_METRIC_KEYS:
            left_metric = left_metrics.get(key)
            right_metric = right_metrics.get(key)
            if not isinstance(left_metric, Mapping) or not isinstance(right_metric, Mapping):
                unavailable.append(key)
                continue
            if left_metric.get("state") != "KNOWN" or right_metric.get("state") != "KNOWN":
                unavailable.append(key)
                continue
            unit = left_metric.get("unit")
            if unit not in {"USD", "RATIO", "COUNT"} or right_metric.get("unit") != unit:
                unavailable.append(key)
                continue
            if unit == "COUNT":
                left_int = left_metric.get("value")
                right_int = right_metric.get("value")
                if (
                    isinstance(left_int, bool)
                    or isinstance(right_int, bool)
                    or not isinstance(left_int, int)
                    or not isinstance(right_int, int)
                ):
                    unavailable.append(key)
                    continue
                deltas[key] = {
                    "left_value": str(left_int),
                    "right_value": str(right_int),
                    "delta": str(right_int - left_int),
                    "unit": unit,
                }
            else:
                allow_negative = key == "report.spend_vs_invoice_discrepancy_usd"
                left_dec = _decimal_value(
                    left_metric.get("value"), key, allow_negative=allow_negative
                )
                right_dec = _decimal_value(
                    right_metric.get("value"), key, allow_negative=allow_negative
                )
                deltas[key] = {
                    "left_value": left_metric["value"],
                    "right_value": right_metric["value"],
                    "delta": _decimal_plain(right_dec - left_dec),
                    "unit": unit,
                }

        return {
            "comparison_type": "EXPLICIT_CROSS_VERSION_DISCLOSURE",
            "disclosure": _CROSS_VERSION_DISCLOSURE,
            "delta_definition": "right - left, exact Decimal, only where both values are KNOWN and numeric",
            "left": {
                "binding_key": left_binding,
                "metrics": copy.deepcopy(dict(left_metrics)),
                "pointer_status": version_a.get("pointer_status"),
                "stale_warning": version_a.get("stale_warning"),
            },
            "right": {
                "binding_key": right_binding,
                "metrics": copy.deepcopy(dict(right_metrics)),
                "pointer_status": version_b.get("pointer_status"),
                "stale_warning": version_b.get("stale_warning"),
            },
            "deltas": deltas,
            "delta_unavailable_metrics": unavailable,
        }


def project_incident_non_billing(
    incident_payload: Mapping[str, Any], *, tenant_id: str
) -> dict[str, Any]:
    """Project an approved incident as untrusted, non-billing, non-publishable evidence."""
    if not isinstance(incident_payload, Mapping):
        raise MartPayloadError("incident_payload must be a mapping")
    if not isinstance(tenant_id, str) or not tenant_id.strip():
        raise MartPayloadError("tenant_id must be a non-blank string")
    if "tenant_id" in incident_payload and (
        not isinstance(incident_payload["tenant_id"], str)
        or incident_payload["tenant_id"] != tenant_id
    ):
        raise MartPayloadError("cross-tenant incident payload")
    incident: dict[str, Any] = {}
    for key in _INCIDENT_ALLOWLIST_KEYS:
        if key in incident_payload:
            incident[key] = copy.deepcopy(incident_payload[key])
    incident["published_eligible"] = False
    incident["non_billing_label"] = "UNPUBLISHED_NON_BILLING_EVIDENCE"
    return {
        "projection_kind": "UNPUBLISHED_NON_BILLING_EVIDENCE",
        "tenant_id": tenant_id,
        "incident_id": incident.get("incident_id"),
        "non_billing_label": "UNPUBLISHED_NON_BILLING_EVIDENCE",
        "published_eligible": False,
        "incident": incident,
    }
