"""Operator-only HTTP metrics adapter for ingestion_api (never alters write semantics)."""

from __future__ import annotations

import os
from pathlib import Path

from core.observability.metrics import (
    ApiMetricsCollector,
    start_internal_metrics_server,
    write_metrics_snapshot,
)


def create_ingestion_metrics() -> ApiMetricsCollector:
    """Create the ingestion_api metrics collector."""
    return ApiMetricsCollector(service="ingestion_api")


def maybe_persist_ingestion_metrics(collector: ApiMetricsCollector) -> None:
    """Persist metrics snapshot to an operator path when configured."""
    state_file = os.getenv("METERPROOF_INGESTION_METRICS_STATE_FILE")
    if state_file:
        write_metrics_snapshot(collector, Path(state_file))


def maybe_start_ingestion_metrics_server(collector: ApiMetricsCollector) -> object | None:
    """Start an operator-only HTTP metrics server if METERPROOF_INGESTION_METRICS_PORT is set."""
    raw_port = os.getenv("METERPROOF_INGESTION_METRICS_PORT", "").strip()
    if not raw_port:
        return None
    port = int(raw_port)
    host = os.getenv("METERPROOF_INGESTION_METRICS_HOST", "127.0.0.1")
    return start_internal_metrics_server(collector, host=host, port=port)
