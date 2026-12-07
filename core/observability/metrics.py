"""Minimal pure-Python Prometheus text exposition (0.0.4), HTTP metrics, and conflict counters."""

from __future__ import annotations

import json
import math
import os
import tempfile
import threading
import time
from collections.abc import Iterable, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

FORBIDDEN_METRIC_LABELS: frozenset[str] = frozenset(
    {
        "source_receipt_id",
        "source_event_id",
        "logical_request_id",
        "provider_attempt_id",
        "provider_generation_id",
        "raw_payload",
        "payload",
        "prompt",
        "token",
        "password",
        "api_key",
        "authorization",
    }
)

DEFAULT_LATENCY_BUCKETS: tuple[float, ...] = (
    0.005,
    0.01,
    0.025,
    0.05,
    0.1,
    0.25,
    0.5,
    1.0,
    2.5,
    5.0,
)


def _escape_label_value(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _validate_labels(labels: Mapping[str, str]) -> dict[str, str]:
    clean: dict[str, str] = {}
    for key, val in sorted(labels.items()):
        lowered = key.lower()
        if lowered in FORBIDDEN_METRIC_LABELS:
            raise ValueError(f"forbidden high-cardinality or sensitive metric label: {key}")
        clean[key] = str(val)
    return clean


def _format_labels(labels: Mapping[str, str]) -> str:
    if not labels:
        return ""
    pairs = [f'{key}="{_escape_label_value(val)}"' for key, val in sorted(labels.items())]
    return "{" + ",".join(pairs) + "}"


def _format_value(value: float) -> str:
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, int):
        return str(value)
    if math.isnan(value):
        return "NaN"
    if math.isinf(value):
        return "+Inf" if value > 0 else "-Inf"
    return f"{value:.12g}"


@dataclass(frozen=True)
class MetricSample:
    name: str
    labels: Mapping[str, str]
    value: float | int


@dataclass(frozen=True)
class PrometheusMetricFamily:
    name: str
    metric_type: str  # counter | gauge | histogram | untyped
    help_text: str
    samples: Sequence[MetricSample]


def render_prometheus_text(families: Sequence[PrometheusMetricFamily]) -> str:
    """Render metric families into Prometheus text exposition format 0.0.4."""
    lines: list[str] = []
    for family in families:
        if family.metric_type not in {"counter", "gauge", "histogram", "summary", "untyped"}:
            raise ValueError(f"unsupported metric type: {family.metric_type}")
        lines.append(f"# HELP {family.name} {family.help_text}")
        lines.append(f"# TYPE {family.name} {family.metric_type}")
        for sample in family.samples:
            clean_labels = _validate_labels(sample.labels)
            label_str = _format_labels(clean_labels)
            lines.append(f"{sample.name}{label_str} {_format_value(sample.value)}")
    return "\n".join(lines) + ("\n" if lines else "")


UNMATCHED_ROUTE = "unmatched"

_ALLOWED_HTTP_METHODS: frozenset[str] = frozenset(
    {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}
)

VERIFICATION_ROUTE_TEMPLATES: frozenset[str] = frozenset(
    {
        "/",
        "/healthz",
        "/readyz",
        "/v1/reports",
        "/v1/reports/current",
        "/v1/reports/{report_version_id}",
        "/v1/reports/{report_version_id}/detail",
        "/v1/reports/{report_version_id}/coverage",
        "/v1/incidents",
        "/v1/incidents/{incident_id}",
        "/v1/coverage-and-limits",
        "/ui",
        "/ui/reports/{report_version_id}",
        "/ui/incidents",
        "/ui/incidents/{incident_id}",
        "/ui/coverage",
        "/openapi.json",
        "/docs",
        "/docs/oauth2-redirect",
        "/redoc",
        UNMATCHED_ROUTE,
    }
)

INGESTION_ROUTE_TEMPLATES: frozenset[str] = frozenset(
    {
        "/healthz",
        "/v1/source-receipts",
        "/v1/source-receipts/{source_receipt_id}",
        "/openapi.json",
        "/docs",
        "/docs/oauth2-redirect",
        "/redoc",
        UNMATCHED_ROUTE,
    }
)

ALL_KNOWN_ROUTE_TEMPLATES: frozenset[str] = VERIFICATION_ROUTE_TEMPLATES | INGESTION_ROUTE_TEMPLATES

DEFAULT_ALLOWED_ROUTES_BY_SERVICE: dict[str, frozenset[str]] = {
    "verification_api": VERIFICATION_ROUTE_TEMPLATES,
    "ingestion_api": INGESTION_ROUTE_TEMPLATES,
}


def resolve_asgi_route_template(
    app: Any,
    request: Any,
    *,
    allowed_routes: AbstractSet[str],
) -> str:
    """Resolve a request to a declared route template or the bounded 'unmatched' sentinel."""
    matched = request.scope.get("route")
    if matched is not None:
        path_tmpl = getattr(matched, "path", None)
        if isinstance(path_tmpl, str) and path_tmpl in allowed_routes:
            return path_tmpl
    from starlette.routing import Match

    for candidate in getattr(app, "routes", ()):
        matches_fn = getattr(candidate, "matches", None)
        if not callable(matches_fn):
            continue
        match, _ = matches_fn(request.scope)
        if match == Match.FULL:
            path_tmpl = getattr(candidate, "path", None)
            if isinstance(path_tmpl, str) and path_tmpl in allowed_routes:
                return path_tmpl
    return UNMATCHED_ROUTE


class ApiMetricsCollector:
    """Thread-safe in-process HTTP request counters and latency histogram."""

    def __init__(
        self,
        *,
        service: str,
        buckets: Sequence[float] = DEFAULT_LATENCY_BUCKETS,
        allowed_routes: Iterable[str] | None = None,
    ) -> None:
        self._service = service
        self._buckets = tuple(sorted(float(b) for b in buckets))
        default_routes = DEFAULT_ALLOWED_ROUTES_BY_SERVICE.get(
            service, frozenset({"/healthz", "/readyz", UNMATCHED_ROUTE})
        )
        self._allowed_routes: frozenset[str] = (
            frozenset(allowed_routes) if allowed_routes is not None else default_routes
        ) | {UNMATCHED_ROUTE}
        self._lock = threading.Lock()
        self._requests_total: dict[tuple[str, str, str], int] = {}
        self._errors_5xx_total = 0
        self._rate_limited_429_total = 0
        self._duration_buckets: dict[float, int] = {b: 0 for b in self._buckets}
        self._duration_count = 0
        self._duration_sum = 0.0

    def set_allowed_routes(self, routes: Iterable[str]) -> None:
        with self._lock:
            self._allowed_routes = frozenset(routes) | {UNMATCHED_ROUTE}

    def observe(
        self,
        *,
        method: str,
        route: str,
        status_code: int,
        duration_seconds: float,
    ) -> None:
        upper_method = method.upper()
        clean_method = upper_method if upper_method in _ALLOWED_HTTP_METHODS else "OTHER"
        status_class = f"{status_code // 100}xx" if 100 <= status_code <= 599 else "other"
        elapsed = max(0.0, float(duration_seconds))
        with self._lock:
            clean_route = route if route in self._allowed_routes else UNMATCHED_ROUTE
            key = (clean_method, clean_route, status_class)
            self._requests_total[key] = self._requests_total.get(key, 0) + 1
            if status_code >= 500:
                self._errors_5xx_total += 1
            if status_code == 429:
                self._rate_limited_429_total += 1
            for bound in self._buckets:
                if elapsed <= bound:
                    self._duration_buckets[bound] += 1
            self._duration_count += 1
            self._duration_sum += elapsed

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "service": self._service,
                "requests_total": [
                    {"method": m, "route": r, "status_class": sc, "value": count}
                    for (m, r, sc), count in sorted(self._requests_total.items())
                ],
                "errors_5xx_total": self._errors_5xx_total,
                "rate_limited_429_total": self._rate_limited_429_total,
                "duration_buckets": {str(b): c for b, c in sorted(self._duration_buckets.items())},
                "duration_count": self._duration_count,
                "duration_sum": self._duration_sum,
            }

    def to_families(self) -> list[PrometheusMetricFamily]:
        snap = self.snapshot()
        return snapshot_to_prometheus_families(snap)

    def render_prometheus(self) -> str:
        return render_prometheus_text(self.to_families())


def snapshot_to_prometheus_families(snap: Mapping[str, Any]) -> list[PrometheusMetricFamily]:
    """Convert an ApiMetricsCollector snapshot dict into PrometheusMetricFamily list."""
    service = str(snap["service"])
    req_samples = [
        MetricSample(
            name="meterproof_api_requests_total",
            labels={
                "service": service,
                "method": str(item["method"]),
                "route": str(item["route"]),
                "status_class": str(item["status_class"]),
            },
            value=int(item["value"]),
        )
        for item in snap.get("requests_total", [])
    ]
    if not req_samples:
        req_samples = [
            MetricSample(
                name="meterproof_api_requests_total",
                labels={
                    "service": service,
                    "method": "GET",
                    "route": "/healthz",
                    "status_class": "2xx",
                },
                value=0,
            )
        ]

    hist_samples: list[MetricSample] = []
    for bound_str, count in sorted(
        ((str(k), int(v)) for k, v in (snap.get("duration_buckets") or {}).items()),
        key=lambda item: float(item[0]),
    ):
        hist_samples.append(
            MetricSample(
                name="meterproof_api_request_duration_seconds_bucket",
                labels={"service": service, "le": bound_str},
                value=count,
            )
        )
    hist_samples.append(
        MetricSample(
            name="meterproof_api_request_duration_seconds_bucket",
            labels={"service": service, "le": "+Inf"},
            value=int(snap.get("duration_count", 0)),
        )
    )
    hist_samples.append(
        MetricSample(
            name="meterproof_api_request_duration_seconds_sum",
            labels={"service": service},
            value=float(snap.get("duration_sum", 0.0)),
        )
    )
    hist_samples.append(
        MetricSample(
            name="meterproof_api_request_duration_seconds_count",
            labels={"service": service},
            value=int(snap.get("duration_count", 0)),
        )
    )

    return [
        PrometheusMetricFamily(
            name="meterproof_api_requests_total",
            metric_type="counter",
            help_text="Total HTTP requests observed by service, method, route, and status class.",
            samples=req_samples,
        ),
        PrometheusMetricFamily(
            name="meterproof_api_5xx_total",
            metric_type="counter",
            help_text="Total HTTP 5xx responses emitted by the API service.",
            samples=[
                MetricSample(
                    name="meterproof_api_5xx_total",
                    labels={"service": service},
                    value=int(snap.get("errors_5xx_total", 0)),
                )
            ],
        ),
        PrometheusMetricFamily(
            name="meterproof_api_429_total",
            metric_type="counter",
            help_text="Total HTTP 429 rate-limited responses emitted by the API service.",
            samples=[
                MetricSample(
                    name="meterproof_api_429_total",
                    labels={"service": service},
                    value=int(snap.get("rate_limited_429_total", 0)),
                )
            ],
        ),
        PrometheusMetricFamily(
            name="meterproof_api_request_duration_seconds",
            metric_type="histogram",
            help_text="HTTP request latency in seconds per service.",
            samples=hist_samples,
        ),
    ]


_METRICS_FILE_LOCK = threading.Lock()


def _atomic_replace(src: str, dst: Path, *, attempts: int = 20) -> None:
    """Replace dst with src atomically, retrying transient Windows sharing locks."""
    for attempt in range(attempts):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt >= attempts - 1:
                raise
            time.sleep(0.01 * (attempt + 1))


def write_metrics_snapshot(collector: ApiMetricsCollector, state_file: Path) -> None:
    """Atomically persist an API metrics snapshot for operator scraping without public exposure."""
    state_file.parent.mkdir(parents=True, exist_ok=True)
    with _METRICS_FILE_LOCK:
        fd, tmp_name = tempfile.mkstemp(
            prefix=".metrics.", suffix=".tmp", dir=str(state_file.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(collector.snapshot(), handle, sort_keys=True)
            _atomic_replace(tmp_name, state_file)
        except BaseException:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise


def start_internal_metrics_server(
    collector: ApiMetricsCollector,
    *,
    host: str = "127.0.0.1",
    port: int = 9101,
) -> ThreadingHTTPServer:
    """Start an operator-only HTTP /metrics server separate from the public FastAPI app."""

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path != "/metrics":
                self.send_response(404)
                self.end_headers()
                return
            body = collector.render_prometheus().encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            return

    server = ThreadingHTTPServer((host, port), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def default_conflict_state_file() -> Path:
    explicit = os.getenv("METERPROOF_CONFLICT_COUNTER_FILE")
    if explicit:
        return Path(explicit)
    root = Path(
        os.getenv(
            "METERPROOF_P6_ARTIFACT_ROOT",
            str(Path(__file__).resolve().parents[3] / ".meterproof" / "wave08"),
        )
    )
    return root / "observability" / "stale_conflicts.json"


_CONFLICT_FILE_LOCK = threading.Lock()


def read_stale_publication_conflicts(state_file: Path | None = None) -> int:
    """Read cumulative StalePublication conflict count recorded by operator runners/wrappers."""
    target = state_file or default_conflict_state_file()
    if not target.is_file():
        return 0
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        return max(0, int(data.get("total", 0)))
    except (OSError, json.JSONDecodeError, ValueError, TypeError):
        return 0


def record_stale_publication_conflict(
    *,
    scope: str = "unknown",
    reason: str = "STALE_PUBLICATION",
    state_file: Path | None = None,
) -> int:
    """Atomically increment the StalePublication conflict counter without mutating publisher.py."""
    target = state_file or default_conflict_state_file()
    target.parent.mkdir(parents=True, exist_ok=True)
    with _CONFLICT_FILE_LOCK:
        current = read_stale_publication_conflicts(target)
        new_total = current + 1
        payload = {
            "total": new_total,
            "last_scope": str(scope),
            "last_reason": str(reason),
            "updated_epoch": time.time(),
        }
        fd, tmp_name = tempfile.mkstemp(prefix=".conflict.", suffix=".tmp", dir=str(target.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, sort_keys=True)
            _atomic_replace(tmp_name, target)
        except BaseException:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise
        return new_total
