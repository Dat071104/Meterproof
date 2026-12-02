"""Map one generation metadata record to sanitized, attempt-scoped evidence."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

GENERATION_METADATA_DOC_URL = (
    "https://openrouter.ai/docs/api/api-reference/generations/"
    "get-request-&-usage-metadata-for-a-generation.md"
)
GENERATION_METADATA_DOC_READ_DATE = "2026-11-21"
TENANT_ID = "meterproof-spike-sandbox"
BILLING_PERIOD_ID = "2026-11-01_UTC"
_MISSING = object()
_COST_PATTERN = re.compile(r"^(0|[1-9][0-9]{0,11})(\.[0-9]{1,12})?$")

_SAFE_METADATA_FIELDS = (
    "model",
    "provider_name",
    "tokens_prompt",
    "tokens_completion",
    "native_tokens_prompt",
    "native_tokens_completion",
    "finish_reason",
    "cancelled",
    "latency",
    "generation_time",
    "created_at",
)


def generation_evidence_id(generation_id: str) -> str:
    """Return a stable local evidence ID without copying provider metadata IDs."""
    digest = hashlib.sha256(generation_id.encode("utf-8")).hexdigest()
    return f"p1.2-generation-{digest}"


def _exact_cost(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, (Decimal, int)):
        raise TypeError("generation total_cost was present but not a JSON number")
    amount = Decimal(value) if isinstance(value, int) else value
    if not amount.is_finite() or amount < 0:
        raise ValueError("generation total_cost was not a finite nonnegative amount")
    rendered = format(amount, "f")
    if not _COST_PATTERN.fullmatch(rendered):
        raise ValueError("generation total_cost is outside frozen source_receipt.v1 precision")
    return rendered


def _safe_metadata(metadata: Mapping[str, Any]) -> dict[str, Any]:
    safe: dict[str, Any] = {}
    for name in _SAFE_METADATA_FIELDS:
        if name not in metadata:
            continue
        value = metadata[name]
        if name in {
            "tokens_prompt",
            "tokens_completion",
            "native_tokens_prompt",
            "native_tokens_completion",
        }:
            if isinstance(value, bool) or not isinstance(value, int | Decimal | type(None)):
                continue
            if isinstance(value, Decimal) and value != value.to_integral_value():
                continue
            if isinstance(value, Decimal):
                value = int(value)
        elif name in {"latency", "generation_time"}:
            if value is not None:
                if isinstance(value, bool) or not isinstance(value, int | Decimal):
                    continue
                value = format(Decimal(value), "f")
        elif name == "cancelled":
            if value is not None and not isinstance(value, bool):
                continue
        elif name in {"model", "provider_name", "finish_reason", "created_at"} and (
            value is not None and not isinstance(value, str)
        ):
            continue
        safe[name] = value
    return safe


def build_provider_evidence(
    metadata: Mapping[str, Any],
    *,
    generation_id: str,
    logical_request_id: str | None,
    provider_attempt_id: str | None,
    occurred_at_fallback: str,
    observed_at: str,
    tenant_id: str = TENANT_ID,
    app_model: str | None = None,
) -> dict[str, Any]:
    """Create a schema-shaped provider receipt using only generation metadata.

    Aggregate key usage and the generation response's `usage` alias are not inputs
    to this mapper; only a numeric `total_cost` establishes a billed amount.
    """
    returned_id = metadata.get("id")
    if returned_id is not None and returned_id != generation_id:
        raise ValueError("generation metadata ID did not match the requested ID")

    evidence_id = generation_evidence_id(generation_id)
    cost_value = metadata.get("total_cost", _MISSING)
    if cost_value is _MISSING:
        outcome = "PROVIDER_CONFIRMED_NOT_BILLED"
        cost_text = None
        not_billed_signal = "total_cost_absent"
        amount_evidence_id = None
    else:
        outcome = "PROVIDER_CONFIRMED_BILLED"
        cost_text = _exact_cost(cost_value)
        not_billed_signal = None
        amount_evidence_id = evidence_id

    safe_metadata = _safe_metadata(metadata)
    if cost_text is not None:
        safe_metadata["total_cost"] = cost_text
    created_at = safe_metadata.get("created_at")
    if created_at is None:
        raise ValueError("provider created_at is required")
    if not isinstance(created_at, str):
        raise TypeError("provider created_at is required")
    timestamp = datetime.fromisoformat(created_at)
    if timestamp.tzinfo is None:
        raise ValueError("provider created_at must include a timezone")
    occurred_at = timestamp.astimezone(UTC).isoformat().replace("+00:00", "Z")
    safe_metadata["created_at_source"] = "generation_metadata.created_at"

    receipt: dict[str, Any] = {
        "schema_version": "1",
        "source_receipt_id": evidence_id,
        "source_event_id": generation_id,
        "origin": "SANDBOX",
        "source_kind": "PROVIDER",
        "tenant_id": tenant_id,
        "logical_request_id": logical_request_id,
        "provider_attempt_id": provider_attempt_id,
        "provider_generation_id": generation_id,
        "occurred_at": occurred_at,
        "first_observed_at": observed_at,
        "outcome": outcome,
        "known_provider_cost_usd": cost_text,
        "provider_amount_evidence_id": amount_evidence_id,
        "billing_period_id": BILLING_PERIOD_ID,
        "source_reference": "OpenRouter GET /api/v1/generation",
        "redaction_status": "SANITIZED",
    }
    record: dict[str, Any] = {
        "snapshot_record_id": evidence_id,
        "provider_generation_id": generation_id,
        "logical_request_id": logical_request_id,
        "provider_attempt_id": provider_attempt_id,
        "app_model": app_model,
        "origin": "SANDBOX",
        "redaction_status": "SANITIZED",
        "outcome": outcome,
        "known_provider_cost_usd": cost_text,
        "provider_amount_evidence_id": amount_evidence_id,
        "not_billed_signal": not_billed_signal,
        "metadata": safe_metadata,
        "source_receipt": receipt,
    }
    return record


def unknown_timeout_record(observation: Mapping[str, Any]) -> dict[str, Any]:
    """Preserve an L3 timeout as unresolved; it is never a zero-cost receipt."""
    source_receipt = observation.get("source_receipt")
    if not isinstance(source_receipt, Mapping):
        raise TypeError("timeout observation lacks its app source receipt")
    if observation.get("outcome") != "UNKNOWN_PROVIDER_OUTCOME":
        raise ValueError("unknown register accepts only unknown app outcomes")
    if source_receipt.get("provider_generation_id") is not None:
        raise ValueError("timeout observation unexpectedly has a generation ID")
    return {
        "case_id": "L3",
        "logical_request_id": source_receipt.get("logical_request_id"),
        "provider_attempt_id": source_receipt.get("provider_attempt_id"),
        "provider_generation_id": None,
        "source_outcome": "UNKNOWN_PROVIDER_OUTCOME",
        "resolution": "UNDETERMINED",
        "reason_code": "timeout_without_documented_generation_id",
        "known_provider_cost_usd": None,
        "origin": "SANDBOX",
        "redaction_status": "SANITIZED",
    }


def unknown_lookup_record(
    *,
    case_id: str,
    generation_id: str,
    logical_request_id: str | None,
    provider_attempt_id: str | None,
    reason_code: str,
) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "logical_request_id": logical_request_id,
        "provider_attempt_id": provider_attempt_id,
        "provider_generation_id": generation_id,
        "source_outcome": "PROVIDER_METADATA_NOT_FOUND",
        "resolution": "UNDETERMINED",
        "reason_code": reason_code,
        "known_provider_cost_usd": None,
        "origin": "SANDBOX",
        "redaction_status": "SANITIZED",
    }
