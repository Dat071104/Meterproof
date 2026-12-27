"""Deterministic fail-closed Atlas fallback payloads (A2.4)."""

from __future__ import annotations

import copy
from collections.abc import Mapping
from typing import Any

from products.atlas.security import redact_sensitive_text

_FALLBACK_DISCLOSURE = (
    "Fail-closed fallback: no metric value is asserted because authorized evidence or "
    "a typed read tool was unavailable. Unknown is never zero and never invented."
)


def _sanitize_detail(detail: str) -> str:
    redacted = redact_sensitive_text(str(detail))
    cleaned = "".join(
        char if 32 <= ord(char) < 127 or char in " .:-_/()[]" else " " for char in redacted
    )
    cleaned = " ".join(cleaned.split())
    return cleaned[:300]


def build_fail_closed_fallback(
    *,
    reason: str,
    detail: str,
    binding_key: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build an ABSTAINED fallback with zero invented numbers and sanitized detail."""
    reason_text = str(reason).strip() or "TOOL_ERROR"
    unknown_reason = "NO_EVIDENCE" if reason_text == "NO_EVIDENCE" else "TOOL_ERROR"
    key_copy: dict[str, Any] | None = (
        copy.deepcopy(dict(binding_key)) if isinstance(binding_key, Mapping) else None
    )
    return {
        "schema_version": "atlas_fail_closed_fallback.v1",
        "status": "ABSTAINED",
        "reason": reason_text,
        "unknown_reason": unknown_reason,
        "detail": _sanitize_detail(detail),
        "binding_key": key_copy,
        "values": {},
        "read_only": True,
        "ai_generated_narrative": False,
        "no_financial_conclusion": True,
        "disclosure": _FALLBACK_DISCLOSURE,
    }
