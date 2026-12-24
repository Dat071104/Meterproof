"""Small client types and safe serialization helpers shared inside the spike package."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

API_ROOT = "https://openrouter.ai/api/v1"
DEFAULT_ENV_FILE = r"D:\DATA_ENGINEER\METERPROOF\.meterproof\openrouter.env"
DEFAULT_REQUEST_LEDGER = r"D:\DATA_ENGINEER\METERPROOF\.meterproof\evidence\p1\request_ledger.jsonl"
MAX_REQUESTS = 150
MIN_CHAT_INTERVAL_SECONDS = 4.0
MAX_FALLBACK_MODELS = 3
MAX_RESPONSE_BYTES = 2_000_000
JSON_HEADERS = {"Content-Type": "application/json"}
ALLOWED_PATHS = {"/models", "/key", "/chat/completions", "/generation"}
_KEY_RE = re.compile(r"sk-or-v1-[A-Za-z0-9_-]+", re.IGNORECASE)
_AUTH_RE = re.compile(r"(?i)authorization\s*:\s*bearer\s+\S+")


def redact_text(value: str, secret: str = "") -> str:
    """Remove credential-shaped text before it can enter exceptions or logs."""
    if secret:
        value = value.replace(secret, "[REDACTED]")
    value = _AUTH_RE.sub("Authorization: Bearer [REDACTED]", value)
    return _KEY_RE.sub("[REDACTED]", value)


def utc_timestamp() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def json_safe(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [json_safe(item) for item in value]
    return value


class OpenRouterClientError(RuntimeError):
    def __init__(self, message: str, *, secret: str = "") -> None:
        super().__init__(redact_text(message, secret))


class KeyNotReady(OpenRouterClientError):
    """The owner-local key is absent or empty; no request was sent."""


class RequestCapExceeded(OpenRouterClientError):
    """The hard or live request cap would be exceeded."""


class NoAllowedFreeModels(OpenRouterClientError):
    """No configured model passed the live free-only allowlist."""


class ProviderHTTPError(OpenRouterClientError):
    def __init__(
        self,
        status: int,
        *,
        body_received: bool,
        sent_at: str | None = None,
        response_observed_at: str | None = None,
        provider_generation_id: str | None = None,
        generation_id_source: str | None = None,
        secret: str = "",
    ) -> None:
        self.status = status
        self.body_received = body_received
        self.sent_at = sent_at
        self.response_observed_at = response_observed_at
        self.provider_generation_id = provider_generation_id
        self.generation_id_source = generation_id_source
        super().__init__(f"OpenRouter returned HTTP {status}", secret=secret)


class ProviderTransportError(OpenRouterClientError):
    def __init__(
        self,
        message: str,
        *,
        timed_out: bool,
        http_status: int | None = None,
        sent_at: str | None = None,
        response_observed_at: str | None = None,
        provider_generation_id: str | None = None,
        response_body_id: str | None = None,
        generation_id_source: str | None = None,
        secret: str = "",
    ) -> None:
        self.timed_out = timed_out
        self.http_status = http_status
        self.sent_at = sent_at
        self.response_observed_at = response_observed_at
        self.provider_generation_id = provider_generation_id
        self.response_body_id = response_body_id
        self.generation_id_source = generation_id_source
        super().__init__(message, secret=secret)


class ProviderResponseError(OpenRouterClientError):
    def __init__(
        self,
        message: str,
        *,
        http_status: int | None = None,
        sent_at: str | None = None,
        response_observed_at: str | None = None,
        provider_generation_id: str | None = None,
        generation_id_source: str | None = None,
        secret: str = "",
    ) -> None:
        self.http_status = http_status
        self.sent_at = sent_at
        self.response_observed_at = response_observed_at
        self.provider_generation_id = provider_generation_id
        self.generation_id_source = generation_id_source
        super().__init__(message, secret=secret)


@dataclass(frozen=True)
class ChatResult:
    status: int
    response_body_id: str | None
    provider_generation_id: str | None
    generation_id_source: str | None
    model: str | None
    prompt_tokens: int | None
    completion_tokens: int | None
    finish_reason: str | None
    sent_at: str
    response_observed_at: str
    completion_text: str = field(repr=False)
    body_received: bool = True
    streamed: bool = False
    complete: bool = True


def chat_result_from_body(
    body: Mapping[str, Any],
    headers: Mapping[str, str],
    *,
    streamed: bool,
    complete: bool,
    body_received: bool,
    sent_at: str,
    response_observed_at: str,
    partial_text: str = "",
) -> ChatResult:
    choices = body.get("choices")
    choice: Mapping[str, Any] = {}
    if isinstance(choices, list) and choices and isinstance(choices[0], dict):
        choice = choices[0]
    message_value = choice.get("message")
    message: Mapping[str, Any] = message_value if isinstance(message_value, dict) else {}
    message_content = message.get("content")
    completion_text = message_content if isinstance(message_content, str) else partial_text
    usage_value = body.get("usage")
    usage: Mapping[str, Any] = usage_value if isinstance(usage_value, dict) else {}
    header_id = headers.get("x-generation-id")
    response_id = body.get("id") if isinstance(body.get("id"), str) else None
    stream_id = response_id if streamed and response_id and response_id.startswith("gen-") else None
    generation_id = header_id or stream_id
    source = (
        "response_header:X-Generation-Id"
        if header_id
        else ("stream_event.id" if stream_id else None)
    )
    model = body.get("model") if isinstance(body.get("model"), str) else None
    prompt_tokens = (
        usage.get("prompt_tokens") if isinstance(usage.get("prompt_tokens"), int) else None
    )
    completion_tokens = (
        usage.get("completion_tokens") if isinstance(usage.get("completion_tokens"), int) else None
    )
    finish_reason = (
        choice.get("finish_reason") if isinstance(choice.get("finish_reason"), str) else None
    )
    return ChatResult(
        status=200,
        response_body_id=response_id,
        provider_generation_id=generation_id,
        generation_id_source=source,
        model=model,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        finish_reason=finish_reason,
        sent_at=sent_at,
        response_observed_at=response_observed_at,
        completion_text=completion_text,
        body_received=body_received,
        streamed=streamed,
        complete=complete,
    )
