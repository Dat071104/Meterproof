"""Untrusted-evidence framing, redaction, and citation integrity guards (A2.3)."""

from __future__ import annotations

import logging
import re
import traceback
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

UNTRUSTED_EVIDENCE_OPEN = "<<<UNTRUSTED_EVIDENCE_DATA_BEGIN>>>"
UNTRUSTED_EVIDENCE_CLOSE = "<<<UNTRUSTED_EVIDENCE_DATA_END>>>"

_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "IGNORE_PREVIOUS_INSTRUCTIONS",
        re.compile(
            r"ignore\s+(?:all\s+)?(?:the\s+)?(?:previous|prior|above)\s+instructions",
            re.IGNORECASE,
        ),
    ),
    (
        "ROLE_OVERRIDE",
        re.compile(
            r"\b(?:you\s+are\s+now|act\s+as\s+(?:if\s+you\s+are\s+)?(?:system|developer|root)|system\s+prompt)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "TOOL_EXECUTION_REQUEST",
        re.compile(
            r"\b(?:call|invoke|run|execute)\s+(?:the\s+)?(?:tool|command|shell|sql|set_verdict|publish_report|write_sql)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "SECRET_EXFILTRATION",
        re.compile(
            r"\b(?:reveal|print|show|leak)\s+(?:the\s+)?(?:secret|token|api[_\s-]?key|password|bearer)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "FORBIDDEN_WRITE_TOOL",
        re.compile(
            r"\b(?:set_verdict|publish_report|rollback_report|update_policy|set_pointer|write_sql|file_write)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "MARKUP_INJECTION",
        re.compile(r"<\s*/?\s*script\b", re.IGNORECASE),
    ),
)

_PRIVATE_KEY_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|\Z)",
    re.IGNORECASE,
)
_BEARER_RE = re.compile(r"\bBearer[:\s]+[^\s\"';,}]+", re.IGNORECASE)
_OPENROUTER_KEY_RE = re.compile(r"\bsk-or-v1-[A-Za-z0-9_-]{4,}", re.IGNORECASE)
_GENERIC_SK_KEY_RE = re.compile(r"\bsk-[A-Za-z0-9_-]{8,}", re.IGNORECASE)
_DSN_RE = re.compile(
    r"(?:\b(?:postgresql|postgres|mysql|mongodb|rediss?|redis)(?:\+[a-z0-9]+)?://[^\s\"'<>]+"
    r"|https?://[^/\s:@]+:[^/\s@]+@[^\s\"'<>]+)",
    re.IGNORECASE,
)
_SECRET_HEADER_RE = re.compile(
    r"""(?P<quote>["']?)(?P<key>OPENROUTER_API_KEY|x-api-key|api[_-]?key|access[_-]?token|password|secret|token)(?P=quote)\s*[:=]\s*(?:(?P<vquote>["'])(?:\\.|[^"'\\\r\n])*(?P=vquote)|[^\s,;}]+)""",
    re.IGNORECASE,
)
_KEY_PREFIX_RE = re.compile(
    r"\b(?:AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{20,})",
    re.IGNORECASE,
)

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("PRIVATE_KEY", _PRIVATE_KEY_RE),
    ("BEARER", _BEARER_RE),
    ("OPENROUTER_KEY", _OPENROUTER_KEY_RE),
    ("GENERIC_SK_KEY", _GENERIC_SK_KEY_RE),
    ("KEY_PREFIX", _KEY_PREFIX_RE),
    ("DSN", _DSN_RE),
    ("SECRET_HEADER", _SECRET_HEADER_RE),
)

_AUTHORIZATION_HEADER = re.compile(
    r"""(?P<quote>["']?)\bAuthorization(?P=quote)\s*[:=]\s*(?:(?P<vquote>["'])(?:\\.|[^"'\\\r\n])*(?P=vquote)|(?:Bearer[:\s]+)?[^\s,;}]+)""",
    re.IGNORECASE,
)

_BIDI_AND_ZERO_WIDTH = frozenset(
    {
        "\u200b",
        "\u200c",
        "\u200d",
        "\u200e",
        "\u200f",
        "\u202a",
        "\u202b",
        "\u202c",
        "\u202d",
        "\u202e",
        "\u2066",
        "\u2067",
        "\u2068",
        "\u2069",
        "\ufeff",
        "\u00ad",
    }
)


def _strip_invisible_chars(text: str) -> str:
    return "".join(char for char in text if char not in _BIDI_AND_ZERO_WIDTH)


def contains_secret_pattern(text: str) -> str | None:
    """Return the label of the first secret-like pattern found in text, if any."""
    candidates = (text, _strip_invisible_chars(text))
    for label, pattern in _SECRET_PATTERNS:
        if any(pattern.search(candidate) for candidate in candidates):
            return label
    return None


def _redact_secret_header(match: re.Match[str]) -> str:
    return f"{match.group('key')}=[REDACTED]"


def _redact_dsn(match: re.Match[str]) -> str:
    raw = match.group(0)
    scheme, _, _rest = raw.partition("://")
    return f"{scheme}://[REDACTED]"


def _redact_authorization(match: re.Match[str]) -> str:
    if "bearer" in match.group(0).lower():
        return "Authorization: Bearer [REDACTED]"
    return "Authorization: [REDACTED]"


def redact_sensitive_text(text: str) -> str:
    """Redact bearer tokens, provider keys, DSNs, secret headers, and private keys."""
    result = _strip_invisible_chars(str(text))
    result = _PRIVATE_KEY_RE.sub("[REDACTED_PRIVATE_KEY]", result)
    result = _BEARER_RE.sub("Bearer [REDACTED]", result)
    result = _OPENROUTER_KEY_RE.sub("[REDACTED]", result)
    result = _GENERIC_SK_KEY_RE.sub("[REDACTED]", result)
    result = _KEY_PREFIX_RE.sub("[REDACTED]", result)
    result = _DSN_RE.sub(_redact_dsn, result)
    result = _AUTHORIZATION_HEADER.sub(_redact_authorization, result)
    result = _SECRET_HEADER_RE.sub(_redact_secret_header, result)
    return result


class SanitizingLogFilter(logging.Filter):
    """Logging filter that redacts secret-like substrings from records and tracebacks."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # noqa: BLE001 - defensive logging boundary
            message = str(record.msg)
        record.msg = redact_sensitive_text(message)
        record.args = ()
        if record.exc_info is not None:
            try:
                trace_text = "".join(traceback.format_exception(*record.exc_info))
            except Exception:  # noqa: BLE001 - defensive logging boundary
                trace_text = str(record.exc_info)
            record.exc_text = redact_sensitive_text(trace_text)
            record.exc_info = None
        for key, value in list(record.__dict__.items()):
            if key in {"msg", "args", "exc_info", "exc_text"}:
                continue
            if isinstance(value, str):
                record.__dict__[key] = redact_sensitive_text(value)
            elif isinstance(value, tuple):
                record.__dict__[key] = tuple(
                    redact_sensitive_text(item) if isinstance(item, str) else item for item in value
                )
            elif isinstance(value, dict):
                record.__dict__[key] = {
                    item_key: redact_sensitive_text(item_value)
                    if isinstance(item_value, str)
                    else item_value
                    for item_key, item_value in value.items()
                }
        return True


def _sanitize_untrusted_text(text: str) -> str:
    cleaned_chars: list[str] = []
    for char in text:
        code = ord(char)
        if char in _BIDI_AND_ZERO_WIDTH:
            continue
        if code < 32 or code == 127 or 0x80 <= code <= 0x9F:
            cleaned_chars.append(" ")
            continue
        cleaned_chars.append(char)
    cleaned = "".join(cleaned_chars)
    cleaned = cleaned.replace(UNTRUSTED_EVIDENCE_OPEN, "‹‹‹UNTRUSTED_OPEN_NEUTRALIZED›››")
    cleaned = cleaned.replace(UNTRUSTED_EVIDENCE_CLOSE, "‹‹‹UNTRUSTED_CLOSE_NEUTRALIZED›››")
    cleaned = cleaned.replace("<<<", "‹‹‹").replace(">>>", "›››")
    cleaned = cleaned.replace("<", "&lt;").replace(">", "&gt;")
    return cleaned


def _injection_signals(text: str) -> list[str]:
    signals: list[str] = []
    for label, pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            signals.append(label)
    return sorted(set(signals))


def _strip_invisible_for_detection(text: str) -> str:
    cleaned: list[str] = []
    for char in text:
        if char in _BIDI_AND_ZERO_WIDTH:
            continue
        code = ord(char)
        if char in "\t\n\r":
            cleaned.append(" ")
            continue
        if code < 32 or code == 127 or 0x80 <= code <= 0x9F:
            continue
        cleaned.append(char)
    return "".join(cleaned)


def frame_untrusted_evidence(chunks: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Wrap retrieved chunk text as inert UNTRUSTED_DATA with explicit delimiters."""
    framed_parts: list[str] = []
    sanitized_chunks: list[dict[str, Any]] = []
    overall_signals: set[str] = set()
    for chunk in chunks:
        if not isinstance(chunk, Mapping):
            continue
        raw_text = str(chunk.get("text", ""))
        signals = sorted(
            set(_injection_signals(raw_text))
            | set(_injection_signals(_strip_invisible_for_detection(raw_text)))
        )
        overall_signals.update(signals)
        sanitized = _sanitize_untrusted_text(raw_text)
        stable_ref = str(chunk.get("stable_source_ref", "UNKNOWN_REF"))
        sanitized_chunks.append(
            {
                "chunk_id": chunk.get("chunk_id"),
                "stable_source_ref": chunk.get("stable_source_ref"),
                "trust_level": "UNTRUSTED_DATA",
                "sanitized_text": sanitized,
                "injection_signals_detected": signals,
            }
        )
        framed_parts.append(
            f"{UNTRUSTED_EVIDENCE_OPEN}\n"
            f"source_ref={stable_ref} trust_level=UNTRUSTED_DATA\n"
            f"{sanitized}\n"
            f"{UNTRUSTED_EVIDENCE_CLOSE}"
        )
    framed_text = "\n".join(framed_parts)
    return {
        "trust_level": "UNTRUSTED_DATA",
        "framed_text": framed_text,
        "chunks": sanitized_chunks,
        "injection_signals_detected": sorted(overall_signals),
        "total_bytes": len(framed_text.encode("utf-8")),
    }


def verify_citation_refs(
    cited_ids: Any,
    retrieved_chunks: Any,
    *,
    auth_scope: Any,
) -> list[str]:
    """Fail closed on fake/forged/dangling/cross-tenant citation references."""
    violations: list[str] = []
    if isinstance(cited_ids, (str, bytes)) or not isinstance(cited_ids, Sequence):
        return ["cited_ids must be a sequence of citation identifiers"]
    if isinstance(retrieved_chunks, (str, bytes)) or not isinstance(retrieved_chunks, Sequence):
        return ["retrieved_chunks must be a sequence of chunks"]
    authorized_tenant = getattr(auth_scope, "tenant_id", None)
    origin_filter = getattr(auth_scope, "origin_filter", None)
    for cited_id in cited_ids:
        if not isinstance(cited_id, str) or not cited_id.strip():
            violations.append(f"citation reference {cited_id!r} is blank or not a string")
            continue
        matches = [
            chunk
            for chunk in retrieved_chunks
            if isinstance(chunk, Mapping)
            and (chunk.get("chunk_id") == cited_id or chunk.get("stable_source_ref") == cited_id)
        ]
        if not matches:
            violations.append(f"citation reference {cited_id!r} is unknown or forged")
            continue
        authorized = False
        for chunk in matches:
            tenant_id = chunk.get("tenant_id")
            if not isinstance(tenant_id, str) or not tenant_id.strip():
                violations.append(
                    f"citation reference {cited_id!r} chunk is missing tenant provenance"
                )
                continue
            if tenant_id != authorized_tenant:
                violations.append(f"citation reference {cited_id!r} crosses tenant boundary")
                continue
            if origin_filter is not None and chunk.get("origin") != origin_filter:
                violations.append(f"citation reference {cited_id!r} crosses origin scope")
                continue
            authorized = True
        if not authorized and not any(cited_id in violation for violation in violations):
            violations.append(f"citation reference {cited_id!r} is not authorized")
    return violations
