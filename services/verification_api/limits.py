"""In-process sliding-window rate limiter for verification_api."""

from __future__ import annotations

import math
import threading
import time
from collections import deque


class SlidingWindowRateLimiter:
    """Thread-safe in-process per-client sliding-window rate limiter."""

    def __init__(
        self,
        *,
        max_requests: int,
        window_seconds: float,
        clock: object | None = None,
    ) -> None:
        self._max_requests = max_requests
        self._window_seconds = window_seconds
        self._clock = clock if callable(clock) else time.monotonic
        self._events: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, client_key: str) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds) for client_key."""
        if self._max_requests <= 0 or self._window_seconds <= 0:
            return True, 0
        now = float(self._clock())  # type: ignore[operator]
        cutoff = now - self._window_seconds
        with self._lock:
            bucket = self._events.setdefault(client_key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self._max_requests:
                retry_after = max(1, math.ceil(bucket[0] + self._window_seconds - now))
                return False, retry_after
            bucket.append(now)
            return True, 0
