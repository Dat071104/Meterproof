"""SSE framing for the OpenRouter chat-completions endpoint."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from http.client import HTTPException
from typing import Any
from urllib.error import URLError

from services.spike_app.client_support import ProviderTransportError, redact_text, utc_timestamp


@dataclass(frozen=True)
class StreamReadResult:
    body: dict[str, Any]
    headers: Mapping[str, str]
    partial_text: str
    complete: bool
    body_received: bool
    response_observed_at: str


def read_chat_stream(
    response: Any,
    headers: Mapping[str, str],
    sent_at: str,
    *,
    stop_after_generation_id: bool,
    secret: str,
) -> StreamReadResult:
    normalized_headers = {str(key).lower(): str(value) for key, value in headers.items()}
    headers_observed_at = utc_timestamp()
    body: dict[str, Any] = {}
    partial_text = ""
    complete = False
    body_observed_at: str | None = None
    try:
        for raw_line in response:
            line = raw_line.decode("utf-8", errors="replace").strip()
            if not line or line.startswith(":") or not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                complete = True
                break
            try:
                chunk = json.loads(data, parse_float=Decimal)
            except json.JSONDecodeError:
                continue
            if not isinstance(chunk, dict):
                continue
            body = chunk
            body_observed_at = body_observed_at or utc_timestamp()
            choices = chunk.get("choices")
            if isinstance(choices, list) and choices and isinstance(choices[0], dict):
                delta = choices[0].get("delta")
                if isinstance(delta, dict) and isinstance(delta.get("content"), str):
                    partial_text += delta["content"]
            chunk_id = chunk.get("id")
            if (
                stop_after_generation_id
                and isinstance(chunk_id, str)
                and chunk_id.startswith("gen-")
            ):
                break
    except (TimeoutError, OSError, URLError, HTTPException) as error:
        reason = getattr(error, "reason", error)
        timed_out = isinstance(error, TimeoutError) or "timed out" in str(reason).lower()
        header_id = normalized_headers.get("x-generation-id")
        body_id = body.get("id") if isinstance(body.get("id"), str) else None
        generation_id = header_id or (body_id if body_id and body_id.startswith("gen-") else None)
        source = (
            "response_header:X-Generation-Id"
            if header_id
            else ("stream_event.id" if generation_id else None)
        )
        raise ProviderTransportError(
            redact_text(f"OpenRouter stream interrupted: {reason}", secret),
            timed_out=timed_out,
            http_status=int(response.status),
            sent_at=sent_at,
            response_observed_at=body_observed_at or headers_observed_at,
            provider_generation_id=generation_id,
            response_body_id=body_id,
            generation_id_source=source,
            secret=secret,
        ) from None
    finally:
        response.close()

    return StreamReadResult(
        body=body,
        headers=normalized_headers,
        partial_text=partial_text,
        complete=complete,
        body_received=bool(body),
        response_observed_at=body_observed_at or headers_observed_at,
    )
