"""Bounded stdlib HTTP transport, request accounting and pacing for the spike client."""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from collections.abc import Callable, Mapping
from decimal import ROUND_FLOOR, Decimal
from http.client import HTTPException
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

from services.spike_app.client_support import (
    ALLOWED_PATHS,
    API_ROOT,
    DEFAULT_REQUEST_LEDGER,
    JSON_HEADERS,
    MAX_REQUESTS,
    MAX_RESPONSE_BYTES,
    MIN_CHAT_INTERVAL_SECONDS,
    ProviderHTTPError,
    ProviderResponseError,
    ProviderTransportError,
    RequestCapExceeded,
    json_safe,
    redact_text,
    utc_timestamp,
)


class OpenRouterHTTPTransport:
    """Transport receives a key from OpenRouterClient; it never loads credentials."""

    def __init__(
        self,
        api_key: str,
        *,
        request_cap: int,
        min_chat_interval_seconds: float,
        base_url: str = API_ROOT,
        request_ledger: Path = Path(DEFAULT_REQUEST_LEDGER),
        opener: Callable[..., Any] = urlopen,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
        allow_local_test_endpoint: bool = False,
    ) -> None:
        self._api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.request_ledger = request_ledger
        self.min_chat_interval_seconds = max(MIN_CHAT_INTERVAL_SECONDS, min_chat_interval_seconds)
        self._opener = opener
        self._sleep = sleep
        self._monotonic = monotonic
        self._lock = threading.RLock()
        self._chat_lock = threading.Lock()
        self._last_chat_dispatch: float | None = None
        self._request_cap = min(MAX_REQUESTS, max(0, request_cap))
        self._request_count = self._load_dispatch_count()
        self._validate_base_url(allow_local_test_endpoint)

    def _validate_base_url(self, allow_local_test_endpoint: bool) -> None:
        parsed = urlparse(self.base_url)
        if parsed.scheme == "https" and parsed.hostname == "openrouter.ai":
            return
        if (
            allow_local_test_endpoint
            and parsed.scheme == "http"
            and parsed.hostname in {"127.0.0.1", "localhost"}
        ):
            return
        raise ProviderResponseError("OpenRouter base URL must use the authorized HTTPS host")

    def _load_dispatch_count(self) -> int:
        if not self.request_ledger.exists():
            return 0
        count = 0
        try:
            for line in self.request_ledger.read_text(encoding="utf-8").splitlines():
                if line and json.loads(line).get("event") == "DISPATCH":
                    count += 1
        except (OSError, json.JSONDecodeError):
            raise ProviderResponseError(
                "request ledger is unreadable; refusing network calls",
                secret=self._api_key,
            ) from None
        return count

    def _append_request_ledger(self, record: Mapping[str, Any]) -> None:
        self.request_ledger.parent.mkdir(parents=True, exist_ok=True)
        encoded = (
            json.dumps(json_safe(dict(record)), sort_keys=True, separators=(",", ":")) + "\n"
        ).encode("utf-8")
        descriptor = os.open(self.request_ledger, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
        try:
            view = memoryview(encoded)
            while view:
                written = os.write(descriptor, view)
                if written <= 0:
                    raise OSError("request ledger append made no progress")
                view = view[written:]
            os.fsync(descriptor)
        finally:
            os.close(descriptor)

    def _begin_dispatch(self, path: str, purpose: str, call_id: str, retry_attempt: int) -> int:
        with self._lock:
            if self._request_count >= self._request_cap:
                raise RequestCapExceeded("OpenRouter request cap reached", secret=self._api_key)
            self._request_count += 1
            counter = self._request_count
            self._append_request_ledger(
                {
                    "event": "DISPATCH",
                    "ts": utc_timestamp(),
                    "endpoint": f"/api/v1{path}",
                    "purpose": purpose,
                    "http_status": None,
                    "attempt_counter": counter,
                    "retry_attempt": retry_attempt,
                    "call_id": call_id,
                }
            )
            return counter

    def _finish_dispatch(
        self,
        path: str,
        purpose: str,
        call_id: str,
        counter: int,
        retry_attempt: int,
        status: int | None,
    ) -> None:
        with self._lock:
            self._append_request_ledger(
                {
                    "event": "HTTP_RESULT",
                    "ts": utc_timestamp(),
                    "endpoint": f"/api/v1{path}",
                    "purpose": purpose,
                    "http_status": status,
                    "attempt_counter": counter,
                    "retry_attempt": retry_attempt,
                    "call_id": call_id,
                }
            )

    def _build_request(
        self,
        method: str,
        path: str,
        payload: Mapping[str, Any] | None,
        query: Mapping[str, str] | None,
    ) -> Request:
        if path not in ALLOWED_PATHS:
            raise ProviderResponseError("OpenRouter endpoint is outside the allowlist")
        url = f"{self.base_url}{path}"
        if query:
            url = f"{url}?{urlencode(query)}"
        headers = {**JSON_HEADERS, "Authorization": f"Bearer {self._api_key}"}
        body = (
            json.dumps(payload, separators=(",", ":")).encode("utf-8")
            if payload is not None
            else None
        )
        return Request(url, data=body, headers=headers, method=method)

    def open_once(
        self,
        method: str,
        path: str,
        purpose: str,
        *,
        payload: Mapping[str, Any] | None = None,
        query: Mapping[str, str] | None = None,
        timeout: float = 15.0,
        call_id: str,
        retry_attempt: int,
    ) -> tuple[Any, int, str]:
        request = self._build_request(method, path, payload, query)
        counter = self._begin_dispatch(path, purpose, call_id, retry_attempt)
        sent_at = utc_timestamp()
        try:
            response = self._opener(request, timeout=timeout)
        except HTTPError as error:
            try:
                body_received = bool(error.read(MAX_RESPONSE_BYTES + 1))
            except OSError:
                body_received = False
            response_observed_at = utc_timestamp()
            header_value = error.headers.get("X-Generation-Id") if error.headers else None
            self._finish_dispatch(path, purpose, call_id, counter, retry_attempt, error.code)
            error.close()
            raise ProviderHTTPError(
                error.code,
                body_received=body_received,
                sent_at=sent_at,
                response_observed_at=response_observed_at,
                provider_generation_id=header_value,
                generation_id_source="response_header:X-Generation-Id" if header_value else None,
                secret=self._api_key,
            ) from None
        except (TimeoutError, OSError, URLError, HTTPException) as error:
            self._finish_dispatch(path, purpose, call_id, counter, retry_attempt, None)
            reason = getattr(error, "reason", error)
            timed_out = isinstance(error, TimeoutError) or "timed out" in str(reason).lower()
            raise ProviderTransportError(
                redact_text(f"OpenRouter transport error: {reason}", self._api_key),
                timed_out=timed_out,
                sent_at=sent_at,
                secret=self._api_key,
            ) from None

        status = int(response.status)
        headers = {str(key): str(value) for key, value in response.headers.items()}
        response_observed_at = utc_timestamp()
        self._finish_dispatch(path, purpose, call_id, counter, retry_attempt, status)
        if status >= 400:
            response.close()
            header_value = next(
                (value for key, value in headers.items() if key.lower() == "x-generation-id"), None
            )
            raise ProviderHTTPError(
                status,
                body_received=False,
                sent_at=sent_at,
                response_observed_at=response_observed_at,
                provider_generation_id=header_value,
                generation_id_source="response_header:X-Generation-Id" if header_value else None,
                secret=self._api_key,
            )
        return response, counter, sent_at

    def request_json(
        self,
        method: str,
        path: str,
        purpose: str,
        *,
        payload: Mapping[str, Any] | None = None,
        query: Mapping[str, str] | None = None,
        timeout: float = 15.0,
        retry_http: bool = True,
    ) -> tuple[dict[str, Any], Mapping[str, str], str, str]:
        call_id = uuid.uuid4().hex
        retries = 0
        while True:
            try:
                response, _, sent_at = self.open_once(
                    method,
                    path,
                    purpose,
                    payload=payload,
                    query=query,
                    timeout=timeout,
                    call_id=call_id,
                    retry_attempt=retries + 1,
                )
            except ProviderHTTPError as error:
                if retry_http and error.status in {429, 500, 502, 503, 504} and retries < 3:
                    time_to_wait = 4.0 * (2**retries)
                    self._sleep(time_to_wait)
                    retries += 1
                    continue
                raise

            headers = {str(key).lower(): str(value) for key, value in response.headers.items()}
            header_generation_id = headers.get("x-generation-id")
            headers_observed_at = utc_timestamp()
            try:
                body = response.read(MAX_RESPONSE_BYTES + 1)
            except (TimeoutError, OSError, URLError, HTTPException) as error:
                reason = getattr(error, "reason", error)
                timed_out = isinstance(error, TimeoutError) or "timed out" in str(reason).lower()
                raise ProviderTransportError(
                    redact_text(f"OpenRouter response read failed: {reason}", self._api_key),
                    timed_out=timed_out,
                    http_status=int(response.status),
                    sent_at=sent_at,
                    response_observed_at=headers_observed_at,
                    provider_generation_id=header_generation_id,
                    generation_id_source=(
                        "response_header:X-Generation-Id" if header_generation_id else None
                    ),
                    secret=self._api_key,
                ) from None
            finally:
                response.close()
            response_observed_at = utc_timestamp()
            if len(body) > MAX_RESPONSE_BYTES:
                raise ProviderResponseError(
                    "OpenRouter response exceeded the bounded response size",
                    http_status=int(response.status),
                    sent_at=sent_at,
                    response_observed_at=response_observed_at,
                    provider_generation_id=header_generation_id,
                    generation_id_source=(
                        "response_header:X-Generation-Id" if header_generation_id else None
                    ),
                    secret=self._api_key,
                )
            try:
                decoded = json.loads(body.decode("utf-8"), parse_float=Decimal)
            except (UnicodeDecodeError, json.JSONDecodeError) as error:
                raise ProviderResponseError(
                    redact_text(f"OpenRouter returned invalid JSON: {error}", self._api_key),
                    http_status=int(response.status),
                    sent_at=sent_at,
                    response_observed_at=response_observed_at,
                    provider_generation_id=header_generation_id,
                    generation_id_source=(
                        "response_header:X-Generation-Id" if header_generation_id else None
                    ),
                    secret=self._api_key,
                ) from None
            if not isinstance(decoded, dict):
                raise ProviderResponseError(
                    "OpenRouter JSON response was not an object",
                    http_status=int(response.status),
                    sent_at=sent_at,
                    response_observed_at=response_observed_at,
                    provider_generation_id=header_generation_id,
                    generation_id_source=(
                        "response_header:X-Generation-Id" if header_generation_id else None
                    ),
                    secret=self._api_key,
                )
            return decoded, headers, sent_at, response_observed_at

    def pace_chat_dispatch(self) -> None:
        with self._chat_lock:
            now = self._monotonic()
            if self._last_chat_dispatch is not None:
                wait_for = self.min_chat_interval_seconds - (now - self._last_chat_dispatch)
                if wait_for > 0:
                    self._sleep(wait_for)
            self._last_chat_dispatch = self._monotonic()

    def ensure_request_capacity(self, additional_calls: int = 1) -> None:
        with self._lock:
            if additional_calls < 0 or self._request_count + additional_calls > self._request_cap:
                raise RequestCapExceeded("OpenRouter request cap reached", secret=self._api_key)

    def set_daily_request_limit(self, daily_limit: Decimal) -> None:
        if daily_limit < MAX_REQUESTS:
            live_cap = int((daily_limit * Decimal("0.8")).to_integral_value(rounding=ROUND_FLOOR))
            with self._lock:
                self._request_cap = min(self._request_cap, live_cap)

    @property
    def request_count(self) -> int:
        with self._lock:
            return self._request_count

    @property
    def request_cap(self) -> int:
        with self._lock:
            return self._request_cap
