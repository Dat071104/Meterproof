"""Additive request size, JSON depth/control-char, and rate-limit guards for ingestion_api."""

from __future__ import annotations

import json
import math
import threading
import time
from collections import OrderedDict, deque
from typing import Any

from fastapi import Request


class RequestTooLargeError(ValueError):
    """Request body exceeded configured byte ceiling."""


class InvalidContentLengthError(ValueError):
    """Content-Length header is not a valid non-negative integer."""


class InvalidJsonPayloadError(ValueError):
    """Body is not valid UTF-8 JSON."""


class JsonDepthExceededError(ValueError):
    """JSON nesting depth exceeded configured limit."""


class InvalidControlCharactersError(ValueError):
    """JSON string contains forbidden ASCII control characters."""


class IngestionRateLimiter:
    """Thread-safe in-process sliding-window rate limiter with stale eviction and LRU cap."""

    def __init__(
        self,
        *,
        max_requests: int,
        window_seconds: float,
        max_buckets: int = 4096,
        clock: object | None = None,
    ) -> None:
        self._max_requests = max_requests
        self._window_seconds = window_seconds
        self._max_buckets = max(1, max_buckets)
        self._clock = clock if callable(clock) else time.monotonic
        self._buckets: OrderedDict[str, deque[float]] = OrderedDict()
        self._lock = threading.Lock()

    def _evict_stale_locked(self, cutoff: float) -> None:
        while self._buckets:
            oldest_key, oldest_bucket = next(iter(self._buckets.items()))
            if not oldest_bucket or oldest_bucket[-1] <= cutoff:
                self._buckets.pop(oldest_key)
            else:
                break

    def bucket_count(self) -> int:
        with self._lock:
            return len(self._buckets)

    def allow(self, client_key: str) -> tuple[bool, int]:
        if self._max_requests <= 0 or self._window_seconds <= 0:
            return True, 0
        now = float(self._clock())  # type: ignore[operator]
        cutoff = now - self._window_seconds
        with self._lock:
            self._evict_stale_locked(cutoff)
            bucket = self._buckets.get(client_key)
            if bucket is None:
                while len(self._buckets) >= self._max_buckets:
                    self._buckets.popitem(last=False)
                bucket = deque()
                self._buckets[client_key] = bucket
            else:
                self._buckets.move_to_end(client_key)
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self._max_requests:
                retry_after = max(1, math.ceil(bucket[0] + self._window_seconds - now))
                return False, retry_after
            bucket.append(now)
            return True, 0


async def read_bounded_body(request: Request, *, max_bytes: int) -> bytes:
    """Read request stream without unbounded buffering, even when Content-Length is absent."""
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            declared = int(content_length)
        except ValueError:
            raise InvalidContentLengthError from None
        if declared < 0:
            raise InvalidContentLengthError
        if declared > max_bytes:
            raise RequestTooLargeError

    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        if not chunk:
            continue
        total += len(chunk)
        if total > max_bytes:
            raise RequestTooLargeError
        chunks.append(chunk)
    return b"".join(chunks)


def _check_json_depth_tokens(raw_text: str, *, max_depth: int) -> None:
    """Verify structural JSON depth iteratively before invoking json.loads."""
    depth = 0
    in_string = False
    escaped = False
    for ch in raw_text:
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch in "{[":
            depth += 1
            if depth > max_depth:
                raise JsonDepthExceededError
        elif ch in "}]":
            depth = max(0, depth - 1)


def _has_forbidden_control_chars(value: str) -> bool:
    for ch in value:
        code = ord(ch)
        if code < 32 and ch not in {"\t", "\n", "\r"}:
            return True
        if code == 127:
            return True
    return False


def _validate_parsed_controls(obj: Any) -> None:
    stack: list[Any] = [obj]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            if _has_forbidden_control_chars(item):
                raise InvalidControlCharactersError
        elif isinstance(item, list):
            stack.extend(item)
        elif isinstance(item, dict):
            for key, val in item.items():
                if isinstance(key, str) and _has_forbidden_control_chars(key):
                    raise InvalidControlCharactersError
                stack.append(val)


def parse_bounded_json(raw_bytes: bytes, *, max_depth: int) -> dict[str, Any]:
    """Decode UTF-8 JSON with pre-parse nesting depth bound and control-char check."""
    try:
        raw_text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        raise InvalidJsonPayloadError from None
    _check_json_depth_tokens(raw_text, max_depth=max_depth)
    try:
        parsed = json.loads(raw_text)
    except (json.JSONDecodeError, ValueError):
        raise InvalidJsonPayloadError from None
    if not isinstance(parsed, dict):
        raise InvalidJsonPayloadError
    _validate_parsed_controls(parsed)
    return parsed
