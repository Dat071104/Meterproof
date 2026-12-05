"""Additive P6.2 observability primitives: structured logging, Prometheus exposition, and lineage trace."""

from __future__ import annotations

from core.observability.logging import (
    JsonLogFormatter,
    configure_json_logging,
    contains_sensitive_log_content,
    redact_sensitive_text,
)
from core.observability.metrics import (
    ApiMetricsCollector,
    MetricSample,
    PrometheusMetricFamily,
    read_stale_publication_conflicts,
    record_stale_publication_conflict,
    render_prometheus_text,
)
from core.observability.trace import TraceNotFoundError, trace_report_version

__all__ = [
    "ApiMetricsCollector",
    "JsonLogFormatter",
    "MetricSample",
    "PrometheusMetricFamily",
    "TraceNotFoundError",
    "configure_json_logging",
    "contains_sensitive_log_content",
    "read_stale_publication_conflicts",
    "record_stale_publication_conflict",
    "redact_sensitive_text",
    "render_prometheus_text",
    "trace_report_version",
]
