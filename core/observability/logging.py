"""Structured JSON logging with strict secret, prompt, and invoice-line redaction."""

from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime
from typing import Any

from core.observability.metrics import ALL_KNOWN_ROUTE_TEMPLATES, UNMATCHED_ROUTE

ALLOWED_LOG_FIELDS: frozenset[str] = frozenset(
    {
        "event",
        "tenant_id",
        "run_id",
        "scope",
        "billing_period_id",
        "origin",
        "report_version_id",
        "execution_id",
        "job_id",
        "source_kind",
        "source_receipt_id",
        "source_event_id",
        "source_event_id_sha256",
        "source_event_id_length",
        "source_manifest_sha256",
        "payload_sha256",
        "descriptor_sha256",
        "method",
        "route",
        "status_code",
        "duration_ms",
        "error_class",
        "request_id",
        "client_digest_prefix",
        "service",
    }
)

FORBIDDEN_LOG_KEYS: frozenset[str] = frozenset(
    {
        "prompt",
        "prompts",
        "messages",
        "raw_payload",
        "payload",
        "invoice_line_id",
        "source_reference",
        "invoice_amount_usd",
        "provider_api_key",
        "api_key",
        "authorization",
        "cookie",
        "secret",
        "password",
        "token",
        "bearer",
    }
)

_SENSITIVE_VALUE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"sk-or-v1-[A-Za-z0-9_-]{8,}", re.IGNORECASE),
    re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{6,}", re.IGNORECASE),
    re.compile(r"\b(?:password|passwd|secret|api_key|token)\s*[:=]\s*\S+", re.IGNORECASE),
    re.compile(r"postgresql(?:\+psycopg)?://[^:@\s]+:[^@\s]+@", re.IGNORECASE),
)


def redact_sensitive_text(text: str) -> str:
    """Scrub secret/credential patterns from log strings without mutating business data."""
    out = text
    for pattern in _SENSITIVE_VALUE_PATTERNS:
        out = pattern.sub("<REDACTED>", out)
    return out


def contains_sensitive_log_content(raw_json_line: str) -> list[str]:
    """Return violations if a JSON log line leaks secrets, prompts, or invoice lines."""
    violations: list[str] = []
    for pattern in _SENSITIVE_VALUE_PATTERNS:
        if pattern.search(raw_json_line):
            violations.append(f"sensitive_pattern:{pattern.pattern}")
    try:
        parsed = json.loads(raw_json_line)
    except json.JSONDecodeError as exc:
        return [*violations, f"invalid_json:{exc}"]
    if not isinstance(parsed, dict):
        return [*violations, "non_object_json_log"]
    for key in parsed:
        if key.lower() in FORBIDDEN_LOG_KEYS:
            violations.append(f"forbidden_key:{key}")
    return violations


class JsonLogFormatter(logging.Formatter):
    """Emit single-line structured JSON log records containing IDs/hashes only."""

    def __init__(self, *, service: str = "meterproof") -> None:
        super().__init__()
        self._service = service

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "service": self._service,
            "message": redact_sensitive_text(record.getMessage()),
        }
        for key in ALLOWED_LOG_FIELDS:
            if key in record.__dict__ and key not in payload:
                val = record.__dict__[key]
                if key == "route":
                    val = (
                        val
                        if isinstance(val, str) and val in ALL_KNOWN_ROUTE_TEMPLATES
                        else UNMATCHED_ROUTE
                    )
                elif isinstance(val, str):
                    val = redact_sensitive_text(val)
                payload[key] = val
        if record.exc_info and record.exc_info[0] is not None:
            payload["error_class"] = record.exc_info[0].__name__
        return json.dumps(payload, separators=(",", ":"), sort_keys=True, ensure_ascii=False)


def configure_json_logging(logger: logging.Logger, *, service: str) -> None:
    """Attach a stream handler with JsonLogFormatter if not already configured."""
    for handler in logger.handlers:
        if isinstance(handler.formatter, JsonLogFormatter):
            return
    handler = logging.StreamHandler()
    handler.setFormatter(JsonLogFormatter(service=service))
    logger.addHandler(handler)
    if logger.level == logging.NOTSET:
        logger.setLevel(logging.INFO)
    logger.propagate = False
