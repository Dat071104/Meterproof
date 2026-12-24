"""Strict allowlist sanitization for diagnostic incident projections."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

ALLOWED_ORIGINS = frozenset({"PRODUCTION", "PILOT", "SANDBOX", "SYNTHETIC"})
ALLOWED_COMPARISON_STATUSES = frozenset({"DIFFERENT", "NOT_COMPARABLE", "ERROR", "EQUAL"})
ALLOWED_BUSINESS_VERDICTS = frozenset({"MISMATCH", "INCOMPLETE", "UNDETERMINED"})

# Incident metadata is stored as these codes and rendered only through fixed templates.
# No caller-supplied prose or substitutions are accepted at this projection boundary.
DIAGNOSTIC_REASON_TEMPLATES = {
    "COMPARISON_MISMATCH": "One or more allowlisted business fields differ.",
    "SOURCE_COVERAGE_INCOMPLETE": "A required source coverage segment is missing.",
    "SOURCE_COVERAGE_UNAVAILABLE": "Source coverage could not be determined.",
    "EVIDENCE_UNDETERMINED": "Available evidence cannot determine the result.",
    "RESTORE_CONTROL": "A backup and restore integrity control was exercised.",
    "TENANT_ISOLATION_CONTROL": "A tenant isolation control was exercised.",
}

MONEY_SLICE_FIELDS = frozenset(
    {
        "customer_charge_usd",
        "known_provider_spend_usd",
        "unattributed_known_spend_usd",
        "invoice_amount_usd",
        "invoice_delta",
    }
)
INT_SLICE_FIELDS = frozenset({"billable_units"})
ARRAY_ID_SLICE_FIELDS = frozenset(
    {
        "provider_generation_ids_counted",
        "counted_invoice_source_event_ids",
        "source_exclusions",
        "unresolved_items",
    }
)
CANDIDATE_PRESENCE_FIELDS = frozenset({"candidate"})
ALLOWED_SLICE_FIELDS = (
    MONEY_SLICE_FIELDS | INT_SLICE_FIELDS | ARRAY_ID_SLICE_FIELDS | CANDIDATE_PRESENCE_FIELDS
)
ALLOWED_BUSINESS_KEY_FIELDS = ALLOWED_SLICE_FIELDS | frozenset({"origin", "charge"})
ALLOWED_SLICE_ENTRY_KEYS = frozenset({"case_id", "field", "origin", "left_value", "right_value"})
ALLOWED_REFERENCE_KINDS = frozenset(
    {
        "APP",
        "PROVIDER",
        "INVOICE",
        "OUTBOX",
        "MANIFEST",
        "CANDIDATE",
        "DECISION",
        "REPORT",
        "RECEIPT",
        "RUN",
    }
)

_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}$")
_MONEY_RE = re.compile(r"^-?(?:0|[1-9][0-9]{0,14})(?:\.[0-9]{1,12})?$")
_INT_RE = re.compile(r"^(?:0|[1-9][0-9]{0,11})$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_REDACTED_REF_RE = re.compile(
    r"^(?:APP|PROVIDER|INVOICE|OUTBOX|MANIFEST|CANDIDATE|DECISION|REPORT|RECEIPT|RUN):sha256:[0-9a-f]{12,64}$"
)
_BUSINESS_KEY_CASE_RE = re.compile(
    r"^(?:missing_case|unexpected_case):[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}$"
)
_BUSINESS_KEY_QUALIFIED_RE = re.compile(
    r"^(?P<prefix>[A-Za-z0-9][A-Za-z0-9_-]{0,60})(?:\.(?P<field>[A-Za-z0-9_]+))?$"
)

_FORBIDDEN_TEXT_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"ghp_[A-Za-z0-9]{10,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{10,}"),
    re.compile(r"xox[baprs]-[A-Za-z0-9-]+"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"AIza[0-9A-Za-z_-]{10,}"),
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"),
    re.compile(r"\bBearer\s+[A-Za-z0-9._~+/-]+", re.IGNORECASE),
    re.compile(
        r"\b(?:api_key|secret_key|password|token|authorization)\s*[:=]\s*\S+", re.IGNORECASE
    ),
    re.compile(r"[a-zA-Z][a-zA-Z0-9+.-]*://[^\s/@]+@"),
    re.compile(r"[A-Za-z]:\\"),
    re.compile(r"(?i)\bfile:[^\s\"'<>|]+"),
    re.compile(r"(?:^|[\s\"'(=:,])[A-Za-z]:[\\/][^\s\"'<>|]*"),
    re.compile(r"(?:^|[\s\"'(=:,])\\\\[^\\/\s]+[\\/][^\\/\s]+"),
    re.compile(r"(?:^|[\s\"'(=:,])/(?!/)[^\s\"'<>|]*"),
    re.compile(r"\\\\[A-Za-z0-9_.-]+\\"),
    re.compile(
        r"(?:^|[\s\"'(=:,])/(?:(?:srv|etc|var|opt|home|root|usr|tmp|proc|sys|dev|mnt|media|bin|lib|sbin|boot|run|app|data|Users|Volumes)(?:/[^\s\"'<>|]*)?|(?:[A-Za-z0-9._-]+/)+[A-Za-z0-9._-]+)"
    ),
    re.compile(r"[{\}\[\]]"),
    re.compile(
        r"(?:raw_payload|system_prompt|user_prompt|prompt_canary|prompt_text|\bprompt\b)",
        re.IGNORECASE,
    ),
)


def check_safe_diagnostic_text(value: object, *, max_len: int = 200) -> str:
    """Validate bounded single-line diagnostic text free of paths, tokens, prompts, and blobs."""
    if not isinstance(value, str):
        raise TypeError("diagnostic text must be a plain string")
    cleaned = value.strip()
    if not cleaned or len(cleaned) > max_len:
        raise ValueError("diagnostic text must be non-empty and within length bounds")
    for ch in cleaned:
        code = ord(ch)
        if code < 32 or code == 127:
            raise ValueError("forbidden control character in diagnostic text")
    for pattern in _FORBIDDEN_TEXT_PATTERNS:
        if pattern.search(cleaned):
            raise ValueError("forbidden secret or local path, URL credential, or payload pattern")
    return cleaned


def validate_diagnostic_reason_code(value: object) -> str:
    """Accept only a bounded allowlisted incident reason code, never free text."""
    if not isinstance(value, str) or value not in DIAGNOSTIC_REASON_TEMPLATES:
        raise ValueError("diagnostic metadata must use an allowlisted reason code")
    return value


def render_diagnostic_reason(value: object) -> str:
    """Render an allowlisted reason code through its fixed, non-interpolated template."""
    return DIAGNOSTIC_REASON_TEMPLATES[validate_diagnostic_reason_code(value)]


def validate_identifier(value: object, *, field_name: str, max_len: int = 80) -> str:
    """Validate a bounded scalar identifier."""
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a string")
    cleaned = check_safe_diagnostic_text(value, max_len=max_len)
    if _IDENTIFIER_RE.fullmatch(cleaned) is None:
        raise ValueError(f"invalid {field_name} identifier")
    return cleaned


def validate_sha256_hex(value: object, *, field_name: str) -> str:
    """Validate a lowercase 64-char SHA-256 hex digest."""
    if not isinstance(value, str) or _SHA256_RE.fullmatch(value) is None:
        raise ValueError(f"{field_name} must be a 64-char lowercase hex SHA-256")
    return value


def validate_business_key(value: object) -> str:
    """Validate an allowlisted business key or diff key."""
    if not isinstance(value, str):
        raise TypeError("business key must be a string")
    cleaned = check_safe_diagnostic_text(value, max_len=120)
    if _BUSINESS_KEY_CASE_RE.fullmatch(cleaned) is not None:
        return cleaned
    match = _BUSINESS_KEY_QUALIFIED_RE.fullmatch(cleaned)
    if match is None:
        raise ValueError("invalid affected business key format")
    field = match.group("field")
    if field is not None:
        if field not in ALLOWED_BUSINESS_KEY_FIELDS:
            raise ValueError(f"unallowlisted business field in key: {field}")
    elif cleaned not in ALLOWED_BUSINESS_KEY_FIELDS:
        raise ValueError(f"unallowlisted bare business key: {cleaned}")
    return cleaned


def validate_redacted_reference(value: object) -> str:
    """Validate a redacted sha256 reference identifier."""
    if not isinstance(value, str):
        raise TypeError("redacted reference must be a string")
    cleaned = check_safe_diagnostic_text(value, max_len=96)
    if _REDACTED_REF_RE.fullmatch(cleaned) is None:
        raise ValueError("reference must use KIND:sha256:<hex> format")
    return cleaned


def _validate_scalar_id_list(value: object) -> str:
    if not isinstance(value, (list, tuple)) or len(value) > 20:
        raise ValueError("allowlisted business ID array must be a bounded list")
    cleaned_ids: list[str] = []
    for item in value:
        cleaned_ids.append(validate_identifier(item, field_name="business_array_id", max_len=80))
    rendered = ", ".join(cleaned_ids) if cleaned_ids else "[]"
    if len(rendered) > 240:
        raise ValueError("formatted business ID array exceeds max length")
    return rendered


def _validate_slice_side(field: str, side: object) -> str:
    if not isinstance(side, Mapping):
        raise TypeError("slice side must be a mapping")
    if set(side) - {"present", "value"}:
        raise ValueError("unexpected keys in slice side")
    present = side.get("present")
    if not isinstance(present, bool):
        raise TypeError("slice side 'present' must be a boolean")
    if not present:
        if side.get("value") is not None:
            raise ValueError("absent slice side cannot carry a value")
        return "missing"
    value = side.get("value")
    if value is None:
        return "null"
    if field in MONEY_SLICE_FIELDS:
        if not isinstance(value, str) or _MONEY_RE.fullmatch(value) is None:
            raise ValueError(f"invalid money value for {field}")
        try:
            dec = Decimal(value)
        except InvalidOperation as exc:
            raise ValueError(f"invalid decimal for {field}") from exc
        if not dec.is_finite():
            raise ValueError(f"non-finite decimal for {field}")
        return value
    if field in INT_SLICE_FIELDS:
        if isinstance(value, bool) or not isinstance(value, int) or value < 0 or value > 10**12:
            raise ValueError(f"invalid integer value for {field}")
        return str(value)
    if field in ARRAY_ID_SLICE_FIELDS:
        return _validate_scalar_id_list(value)
    if field in CANDIDATE_PRESENCE_FIELDS:
        raise ValueError("candidate presence field cannot carry a non-null value")
    raise ValueError(f"unallowlisted slice field: {field}")


def validate_formatted_slice_value(field: str, value: object) -> str:
    """Validate a serialized slice side string read back from storage."""
    if not isinstance(value, str):
        raise TypeError("formatted slice value must be a string")
    if value in {"missing", "null", "present"}:
        if field not in CANDIDATE_PRESENCE_FIELDS and value == "present":
            raise ValueError("unexpected 'present' value for non-candidate field")
        return value
    if field in MONEY_SLICE_FIELDS:
        if _MONEY_RE.fullmatch(value) is None:
            raise ValueError(f"invalid money string for {field}")
        return value
    if field in INT_SLICE_FIELDS:
        if _INT_RE.fullmatch(value) is None:
            raise ValueError(f"invalid integer string for {field}")
        return value
    if field in ARRAY_ID_SLICE_FIELDS:
        if value == "[]":
            return value
        parts = [part.strip() for part in value.split(",")]
        if not parts or len(parts) > 20:
            raise ValueError("invalid formatted business ID list")
        for part in parts:
            validate_identifier(part, field_name="business_array_id", max_len=80)
        return ", ".join(parts)
    raise ValueError(f"unallowlisted or invalid slice field/value: {field}")


def sanitize_slice_rows(
    row_diffs: Mapping[str, Sequence[Mapping[str, Any]]] | None,
    *,
    expected_origin: str,
) -> list[dict[str, str]]:
    """Build strictly allowlisted diff-slice rows or raise ValueError on unsafe payloads."""
    if row_diffs is None:
        return []
    if not isinstance(row_diffs, Mapping):
        raise TypeError("row_diffs must be a mapping")
    if expected_origin not in ALLOWED_ORIGINS:
        raise ValueError("invalid expected_origin")
    unexpected_groups = set(row_diffs) - {"sql_flink", "sql_oracle", "flink_oracle"}
    if unexpected_groups:
        raise ValueError("unexpected diff group in row_diffs")

    sanitized: list[dict[str, str]] = []
    for group_name in ("sql_flink", "sql_oracle", "flink_oracle"):
        items = row_diffs.get(group_name, ())
        if not isinstance(items, Sequence) or isinstance(items, (str, bytes)):
            raise TypeError("row_diffs group must be a sequence")
        for item in items:
            if len(sanitized) >= 25:
                break
            if not isinstance(item, Mapping):
                raise TypeError("diff item must be a mapping")
            if set(item) - {"case_id", "field", "origin", "left", "right"}:
                raise ValueError("unexpected keys in diff item")
            field = item.get("field")
            if not isinstance(field, str) or field not in ALLOWED_SLICE_FIELDS:
                raise ValueError(f"unallowlisted diff field: {field!r}")
            origin = item.get("origin", expected_origin)
            if origin != expected_origin:
                raise ValueError("slice origin mismatch")
            case_id = validate_identifier(item.get("case_id"), field_name="case_id", max_len=80)
            left_val = (
                "present"
                if field in CANDIDATE_PRESENCE_FIELDS
                and isinstance(item.get("left"), Mapping)
                and item["left"].get("present") is True
                and item["left"].get("value") is None
                and set(item["left"]) == {"present"}
                else _validate_slice_side(field, item.get("left"))
            )
            right_val = (
                "present"
                if field in CANDIDATE_PRESENCE_FIELDS
                and isinstance(item.get("right"), Mapping)
                and item["right"].get("present") is True
                and item["right"].get("value") is None
                and set(item["right"]) == {"present"}
                else _validate_slice_side(field, item.get("right"))
            )
            entry = {
                "case_id": case_id,
                "field": field,
                "origin": expected_origin,
                "left_value": left_val,
                "right_value": right_val,
            }
            if set(entry) != ALLOWED_SLICE_ENTRY_KEYS:
                raise ValueError("invalid sanitized slice entry")
            sanitized.append(entry)
    return sanitized


def sanitize_slice_for_read(raw_slice: object, *, expected_origin: str) -> list[dict[str, str]]:
    """Defense-in-depth read-time sanitizer: strips any non-allowlisted or unsafe slice row."""
    if not isinstance(raw_slice, Sequence) or isinstance(raw_slice, (str, bytes)):
        return []
    if expected_origin not in ALLOWED_ORIGINS:
        return []
    cleaned: list[dict[str, str]] = []
    for item in raw_slice:
        if len(cleaned) >= 25:
            break
        if not isinstance(item, Mapping) or set(item) != ALLOWED_SLICE_ENTRY_KEYS:
            continue
        field = item.get("field")
        origin = item.get("origin")
        if not isinstance(field, str) or field not in ALLOWED_SLICE_FIELDS:
            continue
        if origin != expected_origin:
            continue
        try:
            case_id = validate_identifier(item.get("case_id"), field_name="case_id", max_len=80)
            left_value = validate_formatted_slice_value(field, item.get("left_value"))
            right_value = validate_formatted_slice_value(field, item.get("right_value"))
        except (ValueError, TypeError):
            continue
        cleaned.append(
            {
                "case_id": case_id,
                "field": field,
                "origin": origin,
                "left_value": left_value,
                "right_value": right_value,
            }
        )
    return cleaned


def _filter_list(items: object, validator: Any, *, max_items: int = 20) -> list[str]:
    if not isinstance(items, Sequence) or isinstance(items, (str, bytes)):
        return []
    out: list[str] = []
    for item in items:
        if len(out) >= max_items:
            break
        try:
            out.append(validator(item))
        except (ValueError, TypeError):
            continue
    return out


def sanitize_incident_for_read(row: Mapping[str, Any]) -> dict[str, Any]:
    """Read-time defense-in-depth sanitization of an approved incident projection."""
    origin = str(row.get("origin", ""))
    if origin not in ALLOWED_ORIGINS:
        origin = "SYNTHETIC"

    def _safe_id(val: object, fallback: str) -> str:
        try:
            return validate_identifier(val, field_name="metadata", max_len=80)
        except (ValueError, TypeError):
            return fallback

    approved_by_raw = row.get("approved_by")
    approved_by: str | None = None
    if approved_by_raw is not None:
        try:
            approved_by = validate_identifier(approved_by_raw, field_name="approved_by", max_len=80)
        except (ValueError, TypeError):
            approved_by = None

    try:
        summary_note = render_diagnostic_reason(row.get("summary_note"))
    except (ValueError, TypeError):
        summary_note = "[REDACTED_UNSAFE_DIAGNOSTIC_TEXT]"

    diff_digest_raw = row.get("diff_digest")
    try:
        diff_digest = (
            None
            if diff_digest_raw is None
            else validate_sha256_hex(diff_digest_raw, field_name="diff_digest")
        )
    except (ValueError, TypeError):
        diff_digest = None

    try:
        manifest_sha = validate_sha256_hex(
            row.get("source_manifest_sha256"), field_name="source_manifest_sha256"
        )
    except (ValueError, TypeError):
        manifest_sha = "0" * 64

    approved_at = row.get("approved_at")
    created_at = row.get("created_at")

    comparison_status = row.get("comparison_status")
    if comparison_status not in ALLOWED_COMPARISON_STATUSES:
        comparison_status = "ERROR"
    business_verdict = row.get("business_verdict")
    if business_verdict not in ALLOWED_BUSINESS_VERDICTS:
        business_verdict = "UNDETERMINED"

    return {
        "incident_id": _safe_id(row.get("incident_id"), "redacted-incident"),
        "run_id": _safe_id(row.get("run_id"), "redacted-run"),
        "scope": _safe_id(row.get("scope"), "redacted-scope"),
        "billing_period_id": _safe_id(row.get("billing_period_id"), "redacted-period"),
        "origin": origin,
        "source_manifest_sha256": manifest_sha,
        "comparison_status": comparison_status,
        "business_verdict": business_verdict,
        "published_eligible": False,
        "non_billing_label": "UNPUBLISHED_NON_BILLING_EVIDENCE",
        "approved_by": approved_by,
        "approved_at": approved_at.isoformat() if isinstance(approved_at, datetime) else None,
        "affected_business_keys": _filter_list(
            row.get("affected_business_keys"), validate_business_key
        ),
        "coverage_reasons": _filter_list(
            row.get("coverage_reasons"),
            render_diagnostic_reason,
        ),
        "diff_digest": diff_digest,
        "sanitized_slice": sanitize_slice_for_read(
            row.get("sanitized_slice"), expected_origin=origin
        ),
        "redacted_references": _filter_list(
            row.get("redacted_references"), validate_redacted_reference
        ),
        "summary_note": summary_note,
        "created_at": created_at.isoformat()
        if isinstance(created_at, datetime)
        else str(created_at),
    }
