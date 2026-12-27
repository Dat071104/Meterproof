"""Tool budget/rate limits, circuit breaker, and read-only telemetry (A2.4)."""

from __future__ import annotations

import math
import threading
import time
from collections import OrderedDict, defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from products.atlas.security import redact_sensitive_text


@dataclass
class ToolBudgetPolicy:
    """Bounded per-request calls, per-token sliding rate limit, and circuit breaker."""

    max_calls_per_request: int = 6
    max_requests_per_token_per_window: int = 30
    window_seconds: float = 60.0
    timeout_seconds: float = 20.0
    failure_threshold: int = 5
    reset_timeout_seconds: float = 60.0
    clock: Callable[[], float] = field(
        default_factory=lambda: time.monotonic, repr=False, compare=False
    )
    max_tracked_keys: int = 1024
    _lock: threading.Lock = field(
        default_factory=threading.Lock, init=False, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        if not 1 <= self.max_calls_per_request <= 6:
            raise ValueError("max_calls_per_request must be between 1 and 6")
        if self.max_requests_per_token_per_window < 1:
            raise ValueError("max_requests_per_token_per_window must be >= 1")
        if self.window_seconds <= 0 or self.timeout_seconds <= 0:
            raise ValueError("window_seconds and timeout_seconds must be positive")
        if self.failure_threshold < 1:
            raise ValueError("failure_threshold must be >= 1")
        if self.reset_timeout_seconds <= 0:
            raise ValueError("reset_timeout_seconds must be positive")
        if (
            isinstance(self.max_tracked_keys, bool)
            or not isinstance(self.max_tracked_keys, int)
            or self.max_tracked_keys < 1
        ):
            raise ValueError("max_tracked_keys must be an integer >= 1")
        self._request_calls: OrderedDict[str, int] = OrderedDict()
        self._token_windows: OrderedDict[str, deque[float]] = OrderedDict()
        self._consecutive_failures = 0
        self._opened_at: float | None = None

    @staticmethod
    def _require_key(value: Any, name: str) -> str:
        if not isinstance(value, str) or not value.strip() or "\n" in value or "\r" in value:
            raise ValueError(f"{name} must be a non-blank single-line string")
        return value

    def allow_request_call(self, request_key: str) -> bool:
        key = self._require_key(request_key, "request_key")
        with self._lock:
            if key not in self._request_calls:
                while len(self._request_calls) >= self.max_tracked_keys:
                    self._request_calls.popitem(last=False)
                self._request_calls[key] = 0
            else:
                self._request_calls.move_to_end(key)
            if self._request_calls[key] >= self.max_calls_per_request:
                return False
            self._request_calls[key] += 1
            return True

    def check_token_rate(self, token_key: str) -> tuple[bool, int]:
        key = self._require_key(token_key, "token_key")
        with self._lock:
            now = self.clock()
            bucket = self._token_windows.get(key)
            if bucket is None:
                while len(self._token_windows) >= self.max_tracked_keys:
                    self._token_windows.popitem(last=False)
                bucket = deque()
                self._token_windows[key] = bucket
            else:
                self._token_windows.move_to_end(key)
            cutoff = now - self.window_seconds
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests_per_token_per_window:
                oldest = bucket[0]
                retry_after = max(1, math.ceil(oldest + self.window_seconds - now))
                return False, retry_after
            bucket.append(now)
            return True, 0

    def circuit_open(self) -> bool:
        with self._lock:
            if self._opened_at is None:
                return False
            if self.clock() - self._opened_at >= self.reset_timeout_seconds:
                self._opened_at = None
                self._consecutive_failures = 0
                return False
            return True

    def record_failure(self) -> None:
        with self._lock:
            self._consecutive_failures += 1
            if self._consecutive_failures >= self.failure_threshold and self._opened_at is None:
                self._opened_at = self.clock()

    def record_success(self) -> None:
        with self._lock:
            self._consecutive_failures = 0
            self._opened_at = None

    def reset(self) -> None:
        with self._lock:
            self._request_calls.clear()
            self._token_windows.clear()
            self._consecutive_failures = 0
            self._opened_at = None


class ToolMetricsCollector:
    """In-memory read-only tool telemetry with Prometheus text export."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._calls: dict[tuple[str, str], int] = defaultdict(int)
        self._errors: dict[tuple[str, str], int] = defaultdict(int)
        self._latencies: list[float] = []
        self._budget_rejections = 0
        self._rate_limit_rejections = 0
        self._circuit_open = 0
        self._stale_version_hits = 0
        self._injection_signals = 0
        self._cache_hits = 0
        self._cache_misses = 0
        self._model_calls = 0
        self._model_fallbacks = 0

    def record_call(
        self,
        tool_name: str,
        status: str,
        latency_ms: float,
        error_reason: str | None = None,
    ) -> None:
        safe_tool = redact_sensitive_text(str(tool_name))
        safe_status = redact_sensitive_text(str(status))
        safe_reason = redact_sensitive_text(str(error_reason)) if error_reason is not None else None
        with self._lock:
            self._calls[(safe_tool, safe_status)] += 1
            if safe_reason is not None:
                self._errors[(safe_tool, safe_reason)] += 1
            self._latencies.append(max(0.0, float(latency_ms)))

    def record_budget_rejection(self) -> None:
        with self._lock:
            self._budget_rejections += 1

    def record_rate_limit_rejection(self) -> None:
        with self._lock:
            self._rate_limit_rejections += 1

    def record_circuit_open(self) -> None:
        with self._lock:
            self._circuit_open += 1

    def record_stale_version_hit(self) -> None:
        with self._lock:
            self._stale_version_hits += 1

    def record_injection_signal(self) -> None:
        with self._lock:
            self._injection_signals += 1

    def record_cache_hit(self) -> None:
        with self._lock:
            self._cache_hits += 1

    def record_cache_miss(self) -> None:
        with self._lock:
            self._cache_misses += 1

    def record_model_call(self, status: str = "OK") -> None:
        del status
        with self._lock:
            self._model_calls += 1

    def record_model_fallback(self) -> None:
        with self._lock:
            self._model_fallbacks += 1

    @staticmethod
    def _percentile(sorted_values: list[float], fraction: float) -> float:
        if not sorted_values:
            return 0.0
        index = max(0, min(len(sorted_values) - 1, math.ceil(fraction * len(sorted_values)) - 1))
        return round(sorted_values[index], 3)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            calls = sorted(self._calls.items())
            errors = sorted(self._errors.items())
            latencies = sorted(self._latencies)
            budget = self._budget_rejections
            rate_limited = self._rate_limit_rejections
            circuit_open = self._circuit_open
            stale = self._stale_version_hits
            injections = self._injection_signals
            cache_hits = self._cache_hits
            cache_misses = self._cache_misses
            model_calls = self._model_calls
            model_fallbacks = self._model_fallbacks
        latency_summary = {
            "count": len(latencies),
            "sum_ms": round(sum(latencies), 3),
            "max_ms": round(latencies[-1], 3) if latencies else 0.0,
            "p50_ms": self._percentile(latencies, 0.50),
            "p95_ms": self._percentile(latencies, 0.95),
        }
        return {
            "schema_version": "atlas_tool_metrics.v1",
            "read_only": True,
            "calls_total": [
                {"tool": tool, "status": status, "count": count} for (tool, status), count in calls
            ],
            "errors_total": [
                {"tool": tool, "reason": reason, "count": count} for (tool, reason), count in errors
            ],
            "latency_ms": latency_summary,
            "budget_rejections_total": budget,
            "rate_limit_rejections_total": rate_limited,
            "circuit_open_total": circuit_open,
            "stale_version_hits_total": stale,
            "injection_signals_total": injections,
            "cache_hits_total": cache_hits,
            "cache_misses_total": cache_misses,
            "model_calls_total": model_calls,
            "model_fallbacks_total": model_fallbacks,
        }

    @staticmethod
    def _escape_label(value: str) -> str:
        return (
            value.replace("\\", "\\\\")
            .replace('"', '\\"')
            .replace("\n", "\\n")
            .replace("\r", "\\r")
        )

    @classmethod
    def _prom_line(cls, name: str, labels: dict[str, str], value: Any) -> str:
        label_text = ",".join(
            f'{key}="{cls._escape_label(label_value)}"' for key, label_value in labels.items()
        )
        return f"{name}{{{label_text}}} {value}"

    def export_prometheus(self) -> str:
        snap = self.snapshot()
        lines: list[str] = []
        for entry in snap["calls_total"]:
            lines.append(
                self._prom_line(
                    "meterproof_atlas_tool_calls_total",
                    {"tool": entry["tool"], "status": entry["status"]},
                    entry["count"],
                )
            )
        for entry in snap["errors_total"]:
            lines.append(
                self._prom_line(
                    "meterproof_atlas_tool_errors_total",
                    {"tool": entry["tool"], "reason": entry["reason"]},
                    entry["count"],
                )
            )
        latency = snap["latency_ms"]
        lines.append(f"meterproof_atlas_tool_latency_ms_count {latency['count']}")
        lines.append(f"meterproof_atlas_tool_latency_ms_sum {latency['sum_ms']}")
        lines.append(f"meterproof_atlas_tool_latency_ms_max {latency['max_ms']}")
        lines.append(
            f"meterproof_atlas_tool_budget_rejections_total {snap['budget_rejections_total']}"
        )
        lines.append(
            "meterproof_atlas_tool_rate_limit_rejections_total "
            f"{snap['rate_limit_rejections_total']}"
        )
        lines.append(f"meterproof_atlas_tool_circuit_open_total {snap['circuit_open_total']}")
        lines.append(
            f"meterproof_atlas_tool_stale_version_hits_total {snap['stale_version_hits_total']}"
        )
        lines.append(
            f"meterproof_atlas_tool_injection_signals_total {snap['injection_signals_total']}"
        )
        lines.append(f"meterproof_atlas_cache_hits_total {snap['cache_hits_total']}")
        lines.append(f"meterproof_atlas_cache_misses_total {snap['cache_misses_total']}")
        lines.append(f"meterproof_atlas_model_calls_total {snap['model_calls_total']}")
        lines.append(f"meterproof_atlas_model_fallbacks_total {snap['model_fallbacks_total']}")
        return "\n".join(lines) + "\n"
