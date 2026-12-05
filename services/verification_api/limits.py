"""Bounded request reading and LRU/TTL sliding-window rate limiter for verification_api."""

from __future__ import annotations

import math
import threading
import time
from collections import OrderedDict, deque

from fastapi import Request


class RequestTooLargeError(ValueError):
    """Request body exceeded configured byte ceiling."""


class InvalidContentLengthError(ValueError):
    """Content-Length header is not a valid non-negative integer."""


async def read_bounded_body(request: Request, *, max_bytes: int) -> bytes:
    """Read request stream without unbounded buffering, aborting as soon as limit is exceeded."""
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


class SlidingWindowRateLimiter:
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
        self._events: OrderedDict[str, deque[float]] = OrderedDict()
        self._lock = threading.Lock()

    def _evict_stale_locked(self, cutoff: float) -> None:
        while self._events:
            oldest_key, oldest_bucket = next(iter(self._events.items()))
            if not oldest_bucket or oldest_bucket[-1] <= cutoff:
                self._events.pop(oldest_key)
            else:
                break

    def bucket_count(self) -> int:
        with self._lock:
            return len(self._events)

    def allow(self, client_key: str) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds) for client_key."""
        if self._max_requests <= 0 or self._window_seconds <= 0:
            return True, 0
        now = float(self._clock())  # type: ignore[operator]
        cutoff = now - self._window_seconds
        with self._lock:
            self._evict_stale_locked(cutoff)
            bucket = self._events.get(client_key)
            if bucket is None:
                while len(self._events) >= self._max_buckets:
                    self._events.popitem(last=False)
                bucket = deque()
                self._events[client_key] = bucket
            else:
                self._events.move_to_end(client_key)
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self._max_requests:
                retry_after = max(1, math.ceil(bucket[0] + self._window_seconds - now))
                return False, retry_after
            bucket.append(now)
            return True, 0
