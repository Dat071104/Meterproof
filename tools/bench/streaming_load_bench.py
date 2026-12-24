"""Synthetic stepped streaming load, backpressure, checkpoint and latency benchmark.

The runner inserts SYNTHETIC APP ``REQUEST_INTENT`` receipts directly into the
meterproof outbox/receipt tables in 100-row transactions (mirroring the durable
ingestion write path), captures them through the live Debezium outbox connector
into Kafka, then runs one fresh sealed Flink execution per step with bounded
offsets.  Every reported metric comes from the live PostgreSQL/Kafka/Flink/
Prometheus stack; unavailable values are recorded as null, never synthesized.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import math
import os
import platform
import re
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast
from uuid import uuid4

import psycopg
from psycopg.types.json import Jsonb

from core.comparator import canonical_sha256
from core.replay.seal_snapshot import seal_frozen
from services.ingestion_api.contracts import canonical_payload_sha256
from tools.bench.png_charts import (
    BarSeries,
    LineSeries,
    render_bar_figure,
    render_step_panel_png,
)
from tools.meterproof.freeze_manifest import freeze_manifest
from tools.meterproof.p4_cdc import consume_topic_records
from tools.meterproof.p4_handshake import reconcile_identities, seal_descriptor, validate_topology
from tools.meterproof.p4_identities import validate_transport_and_receipt
from tools.meterproof.p4_setup import BUSINESS_TOPICS
from tools.meterproof.p6_exporter import parse_kafka_offsets_output

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = "infra/compose/compose.yaml"
DEFAULT_DSN = "postgresql://meterproof_local:meterproof_local_only@127.0.0.1:54329/meterproof"
CONNECTOR = "meterproof-outbox-connector"
SLOT_NAME = "meterproof_outbox_slot"
CASE_ID = "BENCH"
PRICE_POLICY_VERSION = "bench-v1"
BILLING_PERIOD = {
    "billing_period_id": "2026-11-01_UTC",
    "start": "2026-11-01T00:00:00Z",
    "end": "2026-12-01T00:00:00Z",
    "time_zone": "UTC",
}
AS_KNOWN_AT = "2026-12-04T00:00:00Z"
OCCURRED_AT = "2026-11-15T10:00:00Z"
FIRST_OBSERVED_AT = "2026-11-15T10:00:01Z"
POLL_INTERVAL_SECONDS = 2.0
PROM_QUERY_STEP = "4s"
SATURATION_BACKPRESSURE_MS_PER_SECOND = 500.0
SATURATION_CONSECUTIVE_POLLS = 3
SATURATION_WINDOW_SECONDS = 30.0
INSERT_CHUNK_SIZE = 100


@dataclass(frozen=True)
class StepSpec:
    step_id: str
    n_events: int
    distinct_keys: int
    insert_rate_per_sec: float | None
    timeout_seconds: int
    purpose: str


# Caps: S4/S4c use the requested 8-minute cap. S2 (210s) and S3 (150s) keep the
# full six-step live run within the 25-minute wall budget when saturation
# timeouts occur; S0-S1 complete well below their caps in practice.
STEPS: tuple[StepSpec, ...] = (
    StepSpec("S0", 10, 10, None, 120, "Sanity / latency floor"),
    StepSpec("S1", 50, 50, None, 180, "Baseline drain rate"),
    StepSpec("S2", 200, 200, None, 210, "First queueing"),
    StepSpec("S3", 800, 800, 200.0, 150, "Backpressure onset"),
    StepSpec("S4", 2000, 2000, 500.0, 480, "Saturation expected"),
    StepSpec("S4c", 2000, 20, 500.0, 480, "Cardinality isolation: 100x fewer keys"),
)
STEP_BY_ID: dict[str, StepSpec] = {step.step_id: step for step in STEPS}


@dataclass(frozen=True)
class PanelSpec:
    name: str
    title: str
    y_label: str
    queries: tuple[tuple[str, str], ...]  # (expr, metric-name)


PANEL_SPECS: tuple[PanelSpec, ...] = (
    PanelSpec(
        "vertex_backpressure",
        "Flink Vertex Backpressure (ms/s)",
        "MS/S",
        (("meterproof_flink_vertex_backpressured_ms_per_second", "vertex_backpressure"),),
    ),
    PanelSpec(
        "vertex_busy_idle",
        "Flink Vertex Busy & Idle (ms/s)",
        "MS/S",
        (
            ("meterproof_flink_vertex_busy_ms_per_second", "vertex_busy"),
            ("meterproof_flink_vertex_idle_ms_per_second", "vertex_idle"),
        ),
    ),
    PanelSpec(
        "checkpoint_duration",
        "Flink Last Checkpoint Duration (ms)",
        "MS",
        (("meterproof_flink_last_checkpoint_duration_ms", "checkpoint_duration"),),
    ),
    PanelSpec(
        "checkpoint_state_bytes",
        "Flink Checkpoint State Size & Persisted Bytes",
        "BYTES",
        (
            ("meterproof_flink_checkpoint_state_size_bytes", "state_size_bytes"),
            ("meterproof_flink_checkpoint_persisted_bytes", "persisted_bytes"),
        ),
    ),
    PanelSpec(
        "kafka_offsets_and_wal",
        "Kafka Topic End Offsets & PostgreSQL Retained WAL Bytes",
        "RAW UNITS",
        (
            ("meterproof_kafka_topic_end_offset", "kafka_end_offset"),
            ("meterproof_pg_replication_slot_retained_wal_bytes", "retained_wal_bytes"),
        ),
    ),
)


def utc_now_iso() -> str:
    return datetime.now(tz=UTC).isoformat()


def write_json_file(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def linear_percentile(sorted_values: Sequence[float], q: float) -> float:
    """Linear-interpolation percentile (Hyndman-Fan type 7) for sorted values."""
    if not sorted_values:
        raise ValueError("empty population")
    if len(sorted_values) == 1:
        return float(sorted_values[0])
    pos = (len(sorted_values) - 1) * q
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return float(sorted_values[lo])
    frac = pos - lo
    return float(sorted_values[lo] * (1.0 - frac) + sorted_values[hi] * frac)


def summarize_values(values: Sequence[float]) -> dict[str, Any]:
    """Summarize a finite numeric population with linear-interpolation percentiles."""
    finite = sorted(float(v) for v in values if isinstance(v, int | float) and math.isfinite(v))
    count = len(finite)
    if count == 0:
        return {
            "count": 0,
            "min": None,
            "p50": None,
            "p95": None,
            "p99": None,
            "max": None,
            "mean": None,
        }
    return {
        "count": count,
        "min": round(finite[0], 3),
        "p50": round(linear_percentile(finite, 0.50), 3),
        "p95": round(linear_percentile(finite, 0.95), 3),
        "p99": round(linear_percentile(finite, 0.99), 3),
        "max": round(finite[-1], 3),
        "mean": round(sum(finite) / count, 3),
    }


def summarize_latency(
    values_ms: Sequence[float],
    *,
    expected_count: int,
    not_admitted_count: int = 0,
) -> dict[str, Any]:
    stats = summarize_values(values_ms)
    return {
        "expected_count": int(expected_count),
        "sample_count": stats["count"],
        "not_admitted_count": int(not_admitted_count),
        "partial": stats["count"] < int(expected_count),
        "p50_ms": stats["p50"] if stats["count"] else None,
        "p95_ms": stats["p95"] if stats["count"] else None,
        "p99_ms": stats["p99"] if stats["count"] else None,
        "min_ms": stats["min"],
        "max_ms": stats["max"],
        "mean_ms": stats["mean"],
        "estimator": "linear_interpolation_type7",
        "clock_basis": (
            "PostgreSQL timestamptz: outbox_events.created_at (explicit clock_timestamp()) "
            "to first raw_delivery_audit.observed_at (default now())"
        ),
    }


def compute_lag_from_bounds(
    bounds: Sequence[Mapping[str, Any]],
    admitted_max_offsets: Mapping[tuple[str, int], int],
    broker_end_offsets: Mapping[tuple[str, int], int],
) -> dict[str, Any]:
    """Bounds-based completion lag: max(0, end_offset(tp) - (max admitted + 1))."""
    rows: list[dict[str, Any]] = []
    total_cut = 0
    broker_values: list[int] = []
    broker_complete = True
    for bound in bounds:
        topic = str(bound["topic"])
        partition = int(bound["partition"])
        start = int(bound["start"])
        end = int(bound["end"])
        admitted = admitted_max_offsets.get((topic, partition))
        next_expected = (int(admitted) + 1) if admitted is not None else start
        cut_lag = max(0, end - next_expected)
        broker_end = broker_end_offsets.get((topic, partition))
        broker_lag: int | None
        if broker_end is None:
            broker_lag = None
            broker_complete = False
        else:
            broker_lag = max(0, int(broker_end) - next_expected)
            broker_values.append(broker_lag)
        total_cut += cut_lag
        rows.append(
            {
                "topic": topic,
                "partition": partition,
                "bound_start": start,
                "bound_end": end,
                "max_admitted_offset": int(admitted) if admitted is not None else None,
                "next_expected_offset": next_expected,
                "cut_remaining_lag": cut_lag,
                "broker_end_offset": int(broker_end) if broker_end is not None else None,
                "broker_offset_lag": broker_lag,
            }
        )
    return {
        "partitions": rows,
        "total_cut_remaining_lag": total_cut,
        "total_broker_offset_lag": sum(broker_values) if broker_complete else None,
        "broker_lag_complete": broker_complete,
    }


def detect_saturation(
    polls: Sequence[Mapping[str, Any]],
    *,
    threshold_ms_per_second: float = SATURATION_BACKPRESSURE_MS_PER_SECOND,
    consecutive_polls: int = SATURATION_CONSECUTIVE_POLLS,
    window_seconds: float = SATURATION_WINDOW_SECONDS,
) -> dict[str, Any]:
    """Blueprint saturation rule: source backpressure > threshold for N polls + lag flat/rising."""
    streak = 0
    max_streak = 0
    for index, poll in enumerate(polls):
        elapsed = poll.get("elapsed_seconds")
        if not isinstance(elapsed, int | float) or not math.isfinite(float(elapsed)):
            continue
        backpressure = poll.get("source_backpressured_ms_per_second")
        if (
            isinstance(backpressure, int | float)
            and math.isfinite(float(backpressure))
            and float(backpressure) > threshold_ms_per_second
        ):
            streak += 1
            max_streak = max(max_streak, streak)
        else:
            streak = 0
        if streak < consecutive_polls:
            continue
        current_time = float(elapsed)
        history = [
            sample
            for sample in polls[: index + 1]
            if isinstance(sample.get("elapsed_seconds"), int | float)
            and isinstance(sample.get("lag_events"), int | float)
            and math.isfinite(float(sample["elapsed_seconds"]))
            and math.isfinite(float(sample["lag_events"]))
            and current_time - window_seconds <= float(sample["elapsed_seconds"]) <= current_time
        ]
        if len(history) < 2:
            continue
        first = history[0]
        last = history[-1]
        span = float(last["elapsed_seconds"]) - float(first["elapsed_seconds"])
        if span < window_seconds - 1e-9:
            continue
        lag_non_decreasing = float(last["lag_events"]) >= float(first["lag_events"])
        if lag_non_decreasing:
            return {
                "saturated": True,
                "threshold_ms_per_second": threshold_ms_per_second,
                "consecutive_polls_required": consecutive_polls,
                "window_seconds": window_seconds,
                "consecutive_high_polls": streak,
                "max_consecutive_high_polls": max_streak,
                "detected_at_elapsed_seconds": round(current_time, 3),
                "backpressure_ms_per_second": float(cast(int | float, backpressure)),
                "lag_at_window_start": float(cast(int | float, first["lag_events"])),
                "lag_at_detection": float(cast(int | float, last["lag_events"])),
                "lag_non_decreasing_over_window": True,
                "rule": (
                    "source backpressuredTimeMsPerSecond > "
                    f"{threshold_ms_per_second:g} for {consecutive_polls} consecutive polls and "
                    "bounds-based Kafka lag non-decreasing over "
                    f"{window_seconds:g}s"
                ),
            }
    return {
        "saturated": False,
        "threshold_ms_per_second": threshold_ms_per_second,
        "consecutive_polls_required": consecutive_polls,
        "window_seconds": window_seconds,
        "consecutive_high_polls": streak,
        "max_consecutive_high_polls": max_streak,
        "detected_at_elapsed_seconds": None,
        "lag_non_decreasing_over_window": None,
        "rule": (
            "source backpressuredTimeMsPerSecond > "
            f"{threshold_ms_per_second:g} for {consecutive_polls} consecutive polls and "
            "bounds-based Kafka lag non-decreasing over "
            f"{window_seconds:g}s"
        ),
    }


def synthetic_receipt(tenant_id: str, index: int, distinct_keys: int) -> dict[str, Any]:
    """Build one frozen-schema-compatible SYNTHETIC APP REQUEST_INTENT receipt."""
    key_index = index % max(1, distinct_keys)
    return {
        "schema_version": "1",
        "source_receipt_id": f"{tenant_id}-rcpt-{index:04d}",
        "source_event_id": f"{tenant_id}-evt-{index:04d}",
        "origin": "SYNTHETIC",
        "source_kind": "APP",
        "tenant_id": tenant_id,
        "logical_request_id": f"{tenant_id}-req-{key_index:04d}",
        "occurred_at": OCCURRED_AT,
        "first_observed_at": FIRST_OBSERVED_AT,
        "outcome": "REQUEST_INTENT",
        "redaction_status": "SANITIZED",
    }


def _coerce_metric_float(raw_value: Any) -> float | None:
    if isinstance(raw_value, bool):
        return None
    if not isinstance(raw_value, int | float | str):
        return None
    try:
        value = float(raw_value)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def parse_flink_vertex_metrics(payload: Any) -> dict[str, float]:
    """Parse Flink vertex metrics REST (subtask list or per-metric aggregate list)."""
    metric_names = (
        "backPressuredTimeMsPerSecond",
        "hardBackPressuredTimeMsPerSecond",
        "softBackPressuredTimeMsPerSecond",
        "busyTimeMsPerSecond",
        "idleTimeMsPerSecond",
    )
    if not isinstance(payload, list):
        return {}
    totals: dict[str, float] = {}
    counts: dict[str, int] = {}
    direct: dict[str, float] = {}
    for item in payload:
        if not isinstance(item, Mapping):
            continue
        metrics = item.get("metrics")
        if isinstance(metrics, Mapping):
            for name in metric_names:
                if name not in metrics:
                    continue
                entry = metrics[name]
                raw = entry.get("value") if isinstance(entry, Mapping) else entry
                value = _coerce_metric_float(raw)
                if value is None:
                    continue
                totals[name] = totals.get(name, 0.0) + value
                counts[name] = counts.get(name, 0) + 1
            continue
        metric_id = item.get("id")
        if isinstance(metric_id, str) and metric_id in metric_names:
            raw_aggregate = item["avg"] if "avg" in item else item.get("value")
            value = _coerce_metric_float(raw_aggregate)
            if value is not None:
                direct[metric_id] = value
    averaged = {name: totals[name] / counts[name] for name in totals if counts.get(name, 0) > 0}
    averaged.update(direct)
    if "backPressuredTimeMsPerSecond" not in averaged:
        split_parts = [
            averaged[key]
            for key in (
                "hardBackPressuredTimeMsPerSecond",
                "softBackPressuredTimeMsPerSecond",
            )
            if key in averaged
        ]
        if split_parts:
            averaged["backPressuredTimeMsPerSecond"] = sum(split_parts)
    return averaged


def classify_vertex_role(vertex_id: str, vertex_name: str) -> str:
    lowered = vertex_name.lower()
    if lowered.startswith("source") or "kafka" in lowered or "source:" in lowered:
        return "source"
    if "candidate" in lowered or vertex_id:
        return "operator"
    return "other"


def merge_checkpoint_history(accumulator: dict[int, dict[str, Any]], payload: Any) -> None:
    """Union Flink checkpoint history rows across polls; keep newest non-null fields."""
    if not isinstance(payload, Mapping):
        return
    candidates: list[Mapping[str, Any]] = []
    history = payload.get("history")
    if isinstance(history, list):
        candidates.extend(row for row in history if isinstance(row, Mapping))
    latest = payload.get("latest")
    if isinstance(latest, Mapping):
        completed = latest.get("completed")
        if isinstance(completed, Mapping):
            candidates.append(completed)
    keep_keys = (
        "id",
        "status",
        "is_savepoint",
        "trigger_timestamp",
        "latest_ack_timestamp",
        "state_size",
        "persisted_data",
        "processed_data",
        "end_to_end_duration",
        "duration",
        "alignment_buffered",
        "num_subtasks",
        "num_acknowledged_subtasks",
        "checkpoint_type",
    )
    for row in candidates:
        raw_id = row.get("id")
        if not isinstance(raw_id, int | float) or isinstance(raw_id, bool):
            continue
        cid = int(raw_id)
        existing = dict(accumulator.get(cid, {}))
        for key in keep_keys:
            if key in row and row[key] is not None:
                existing[key] = row[key]
        accumulator[cid] = existing


def slim_checkpoint_row(row: Mapping[str, Any]) -> dict[str, Any]:
    keys = (
        "id",
        "status",
        "is_savepoint",
        "trigger_timestamp",
        "latest_ack_timestamp",
        "state_size",
        "persisted_data",
        "processed_data",
        "end_to_end_duration",
        "duration",
        "alignment_buffered",
        "num_subtasks",
        "num_acknowledged_subtasks",
        "checkpoint_type",
    )
    return {key: row.get(key) for key in keys if key in row}


def linear_slope(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    if len(xs) != len(ys) or len(xs) < 2:
        return None
    mean_x = sum(xs) / len(xs)
    mean_y = sum(ys) / len(ys)
    denom = sum((x - mean_x) ** 2 for x in xs)
    if denom <= 0:
        return None
    numer = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True))
    return numer / denom


def _numeric_stat(rows: Sequence[Mapping[str, Any]], key: str) -> dict[str, Any]:
    values: list[float] = []
    for row in rows:
        value = row.get(key)
        if isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value):
            values.append(float(value))
    return summarize_values(values)


def summarize_checkpoints(
    accumulator: Mapping[int, Mapping[str, Any]],
    polls: Sequence[Mapping[str, Any]],
    *,
    admitted_count: int,
    rest_counts: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    rows = [accumulator[cid] for cid in sorted(accumulator)]
    completed = [row for row in rows if str(row.get("status")) == "COMPLETED"]
    # Bytes-per-record slope against poll-observed admitted counts for distinct checkpoint ids.
    seen_ids: set[int] = set()
    slope_x: list[float] = []
    slope_y: list[float] = []
    for poll in polls:
        cid = poll.get("latest_completed_checkpoint_id")
        state = poll.get("latest_completed_state_size_bytes")
        admitted = poll.get("admitted_count")
        if (
            not isinstance(cid, int | float)
            or not isinstance(state, int | float)
            or not isinstance(admitted, int | float)
            or int(cid) in seen_ids
        ):
            continue
        seen_ids.add(int(cid))
        slope_x.append(float(admitted))
        slope_y.append(float(state))
    state_slope = linear_slope(slope_x, slope_y) if len(slope_x) >= 2 else None
    last_row = completed[-1] if completed else {}
    last_state = last_row.get("state_size")
    last_persisted = last_row.get("persisted_data")
    return {
        "observed_history_rows": len(rows),
        "observed_completed_rows": len(completed),
        "rest_counts": dict(rest_counts or {}),
        "duration_ms": _numeric_stat(completed, "end_to_end_duration"),
        "state_size_bytes": _numeric_stat(completed, "state_size"),
        "persisted_bytes": _numeric_stat(completed, "persisted_data"),
        "processed_data": _numeric_stat(completed, "processed_data"),
        "last_completed_checkpoint_id": last_row.get("id"),
        "last_state_size_bytes": last_state if isinstance(last_state, int | float) else None,
        "last_persisted_bytes": (
            last_persisted if isinstance(last_persisted, int | float) else None
        ),
        "bytes_per_admitted_record": (
            float(last_state) / admitted_count
            if isinstance(last_state, int | float) and admitted_count > 0
            else None
        ),
        "state_size_slope_bytes_per_admitted_record": state_slope,
        "state_size_slope_samples": len(slope_x),
        "history": [slim_checkpoint_row(row) for row in rows],
        "slope_method": (
            "least-squares slope of latest completed checkpoint state_size vs admitted_count "
            "at distinct checkpoint ids observed during 2s polling"
        ),
    }


def summarize_backpressure(
    polls: Sequence[Mapping[str, Any]], vertices: Mapping[str, Mapping[str, Any]]
) -> dict[str, Any]:
    def series(key: str) -> list[float]:
        return [
            float(poll[key])
            for poll in polls
            if isinstance(poll.get(key), int | float) and math.isfinite(float(poll[key]))
        ]

    vertex_values: dict[str, dict[str, list[float]]] = {}
    for poll in polls:
        raw_metrics = poll.get("vertex_metrics")
        if not isinstance(raw_metrics, Mapping):
            continue
        for vid, metrics in raw_metrics.items():
            if not isinstance(metrics, Mapping):
                continue
            bucket = vertex_values.setdefault(str(vid), {})
            for metric_name, value in metrics.items():
                if isinstance(value, int | float) and math.isfinite(float(value)):
                    bucket.setdefault(str(metric_name), []).append(float(value))
    vertices_summary = {
        str(vid): {
            "name": (vertices.get(str(vid)) or {}).get("name"),
            "role": (vertices.get(str(vid)) or {}).get("role"),
            "metrics": {name: summarize_values(values) for name, values in sorted(bucket.items())},
        }
        for vid, bucket in sorted(vertex_values.items())
    }
    return {
        "poll_count": len(polls),
        "poll_interval_seconds": POLL_INTERVAL_SECONDS,
        "source_backpressured_ms_per_second": summarize_values(
            series("source_backpressured_ms_per_second")
        ),
        "source_busy_ms_per_second": summarize_values(series("source_busy_ms_per_second")),
        "operator_busy_ms_per_second": summarize_values(series("operator_busy_ms_per_second")),
        "operator_idle_ms_per_second": summarize_values(series("operator_idle_ms_per_second")),
        "operator_backpressured_ms_per_second": summarize_values(
            series("operator_backpressured_ms_per_second")
        ),
        "vertices": vertices_summary,
        "state_backend_note": (
            "CandidateJob configures no state.backend; Flink uses the heap HashMapStateBackend "
            "with operator ListState<String> (raw-observations and candidate-terminal). "
            "RocksDB is not used."
        ),
    }


def diagnose_bottleneck(step: Mapping[str, Any]) -> dict[str, Any]:
    backpressure = step.get("backpressure") or {}
    source_bp = backpressure.get("source_backpressured_ms_per_second") or {}
    operator_busy = backpressure.get("operator_busy_ms_per_second") or {}
    source_busy = backpressure.get("source_busy_ms_per_second") or {}
    op_busy_mean = operator_busy.get("mean")
    op_busy_p95 = operator_busy.get("p95")
    src_bp_max = source_bp.get("max")
    src_busy_mean = source_busy.get("mean")
    outcome = str(step.get("outcome"))
    signals: list[str] = []
    if isinstance(op_busy_mean, int | float) and op_busy_mean >= 800:
        signals.append(
            f"operator vertex mean busy {op_busy_mean:.1f} ms/s (p95 {op_busy_p95}) "
            "is JDBC-sink dominated"
        )
    if isinstance(src_bp_max, int | float) and src_bp_max > SATURATION_BACKPRESSURE_MS_PER_SECOND:
        signals.append(
            f"source vertex max backpressure {src_bp_max:.1f} ms/s exceeded "
            f"{SATURATION_BACKPRESSURE_MS_PER_SECOND:g} ms/s threshold"
        )
    if (
        isinstance(src_busy_mean, int | float)
        and src_busy_mean < 300
        and (isinstance(op_busy_mean, int | float) and op_busy_mean >= 800)
    ):
        signals.append(
            f"source vertex mean busy {src_busy_mean:.1f} ms/s is low while operator is busy; "
            "Kafka source is backpressured by downstream rather than broker-bound"
        )
    if step.get("saturation_rule_triggered"):
        signals.append("blueprint saturation detector rule triggered")
    if outcome == "SATURATED_TIMEOUT":
        signals.append("step reached its execution timeout cap and was cancelled cleanly")
    if op_busy_mean is None and src_bp_max is None:
        return {
            "category": "unavailable_or_no_polls",
            "signals": signals,
            "summary": "vertex metrics were not available during the recorded poll window",
        }
    if (
        isinstance(op_busy_mean, int | float)
        and op_busy_mean >= 800
        and isinstance(src_bp_max, int | float)
        and src_bp_max > SATURATION_BACKPRESSURE_MS_PER_SECOND
    ):
        return {
            "category": "jdbc_sink_operator_bound",
            "signals": signals,
            "summary": (
                "Operator vertex is busy near the per-second maximum while the Kafka source is "
                "backpressured; the per-record CandidateOperator+JdbcCandidateSink path "
                "(per-event full inbox/State scan, candidate re-evaluation and JDBC commit) is "
                "the observed bottleneck; Kafka broker end offsets trail the source/operator "
                "and PostgreSQL replication-slot WAL is a secondary sink-commit pressure point."
            ),
        }
    if isinstance(op_busy_mean, int | float) and op_busy_mean >= 700:
        return {
            "category": "downstream_operator_bound",
            "signals": signals,
            "summary": (
                "Operator vertex dominates busy time; per-record JDBC sink and operator work "
                "limit drain rate while source-side pressure is lower than saturated steps."
            ),
        }
    if (
        isinstance(src_busy_mean, int | float)
        and src_busy_mean >= 700
        and (not isinstance(op_busy_mean, int | float) or op_busy_mean < 500)
    ):
        return {
            "category": "kafka_source_or_deserialization_bound",
            "signals": signals,
            "summary": "Kafka source/deserialization vertex dominates busy time, not the sink.",
        }
    return {
        "category": "completed_without_operator_saturation",
        "signals": signals,
        "summary": (
            "Step completed or remained below the saturated operator-busy threshold during the "
            "recorded poll window; see measured busy/backpressure values."
        ),
    }


def step_tenant(seed: int, step_id: str) -> str:
    return f"bench-{seed}-{step_id.lower()}"


def parse_job_id(output: str) -> str:
    match = re.search(r"JobID\s+([0-9a-fA-F]+)", output)
    if match:
        return match.group(1)
    token = output.strip().split()[-1] if output.strip() else ""
    if re.fullmatch(r"[0-9a-fA-F]{8,}", token):
        return token
    raise RuntimeError(f"unable to parse Flink job id from submit output: {output[-500:]}")


def http_json(
    url: str,
    *,
    method: str = "GET",
    payload: Any = None,
    headers: Mapping[str, str] | None = None,
    timeout: float = 5.0,
) -> tuple[int | None, Any]:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request_headers = {"Accept": "application/json"}
    if headers:
        request_headers.update(headers)
    if data is not None:
        request_headers.setdefault("Content-Type", "application/json")
    request = urllib.request.Request(url, data=data, headers=request_headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(raw) if raw.strip() else None
            except json.JSONDecodeError:
                parsed = raw
            return int(response.status), parsed
    except urllib.error.HTTPError as error:
        raw = error.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw) if raw.strip() else None
        except json.JSONDecodeError:
            parsed = raw
        return int(error.code), parsed
    except (urllib.error.URLError, OSError, TimeoutError):
        return None, None


def docker_exec(
    container: str, args: Sequence[str], *, timeout: float = 10.0
) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            ["docker", "exec", container, *args],
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return proc.returncode, proc.stdout, proc.stderr
    except (OSError, subprocess.SubprocessError) as error:
        return 1, "", str(error)


def kafka_offsets_for_time(
    kafka_container: str, topics: Iterable[str], time_flag: str
) -> dict[tuple[str, int], int] | None:
    topic_set = set(topics)
    rc, out, _err = docker_exec(
        kafka_container,
        [
            "/opt/kafka/bin/kafka-get-offsets.sh",
            "--bootstrap-server",
            "kafka:9092",
            "--time",
            time_flag,
        ],
        timeout=12.0,
    )
    if rc != 0:
        return None
    rows = [row for row in parse_kafka_offsets_output(out) if row[0] in topic_set]
    if not rows:
        return None
    return {(topic, partition): offset for topic, partition, offset in rows}


def kafka_latest_end_offsets(
    kafka_container: str, topics: Iterable[str]
) -> dict[tuple[str, int], int] | None:
    return kafka_offsets_for_time(kafka_container, topics, "-1")


def kafka_topic_ids(kafka_container: str) -> dict[str, str]:
    rc, out, _err = docker_exec(
        kafka_container,
        [
            "/opt/kafka/bin/kafka-topics.sh",
            "--bootstrap-server",
            "kafka:9092",
            "--describe",
        ],
        timeout=15.0,
    )
    if rc != 0:
        return {}
    topic_ids: dict[str, str] = {}
    for line in out.splitlines():
        match = re.match(r"^Topic:\s*(\S+)\s+TopicId:\s*(\S+)", line.strip())
        if match:
            topic_ids[match.group(1)] = match.group(2)
    return topic_ids


def build_live_topology(
    topics: Sequence[str],
    *,
    topic_ids: Mapping[str, str],
    earliest_offsets: Mapping[tuple[str, int], int],
    latest_offsets: Mapping[tuple[str, int], int],
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for topic in topics:
        topic_id = topic_ids.get(topic)
        if not topic_id:
            raise RuntimeError(f"broker topic metadata unavailable for {topic}")
        partitions = sorted(
            {
                partition
                for (t_name, partition) in list(latest_offsets) + list(earliest_offsets)
                if t_name == topic
            }
        )
        if not partitions:
            raise RuntimeError(f"broker partitions unavailable for {topic}")
        out.append(
            {
                "topic": topic,
                "topic_id": topic_id,
                "partitions": partitions,
                "start_offsets": {
                    str(partition): int(earliest_offsets.get((topic, partition), 0))
                    for partition in partitions
                },
                "end_offsets": {
                    str(partition): int(
                        latest_offsets.get(
                            (topic, partition), earliest_offsets.get((topic, partition), 0)
                        )
                    )
                    for partition in partitions
                },
            }
        )
    return out


def capture_and_seal_step(
    *,
    dsn: str,
    root: Path,
    directory: Path,
    tenant_id: str,
    case_id: str,
    billing_period: Mapping[str, str],
    price_policy_version: str,
    as_known_at: str,
    receipt_ids: list[str],
    jar_path: Path,
    connector: str,
    run_label: str,
    kafka_container: str,
    topic_ids: Mapping[str, str],
    earliest_offsets: Mapping[tuple[str, int], int],
) -> dict[str, Any]:
    """Seal one bench execution reusing the existing manifest/bundle/descriptor helpers."""
    directory.mkdir(parents=True, exist_ok=True)
    code_sha = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=root, text=True, timeout=15
    ).strip()
    oracle_hash = hashlib.sha256(
        json.dumps(
            {"case_id": case_id, "receipt_ids": sorted(receipt_ids)}, sort_keys=True
        ).encode()
    ).hexdigest()
    with psycopg.connect(dsn) as db:
        frozen = freeze_manifest(
            db,
            tenant_id=tenant_id,
            run_id=run_label,
            billing_period=dict(billing_period),
            origin="SYNTHETIC",
            as_known_at=as_known_at,
            price_policy_version=price_policy_version,
            candidate_receipt_ids={case_id: sorted(receipt_ids)},
            candidate_source_exclusions={case_id: []},
            sql_git_sha=code_sha,
            oracle_fixture_sha256=oracle_hash,
            include_snapshot=True,
        )
    bundle_digest = seal_frozen(frozen, directory / "sealed", root)
    snapshot = json.loads((directory / "sealed/snapshot.json").read_text(encoding="utf-8"))
    manifest = frozen.manifest
    tables = snapshot["tables"]
    by_id = {r["source_receipt_id"]: r for r in tables["source_receipts"]}

    captures: list[dict[str, Any]] = []
    for kind, topic in BUSINESS_TOPICS.items():
        wanted = {rid for rid, r in by_id.items() if r["source_kind"] == kind}
        if not wanted:
            continue
        deadline = time.monotonic() + 60
        while True:
            records = [
                r
                for r in consume_topic_records(COMPOSE, topic, timeout_ms=2000)
                if r["value"]
                and r["value"].get("source_identity", {}).get("tenant_id") == tenant_id
            ]
            seen_rids = {r["value"]["payload"]["source_receipt_id"] for r in records}
            if wanted <= seen_rids:
                captures.extend(records)
                break
            if time.monotonic() > deadline:
                raise RuntimeError(
                    f"CDC delivery timeout for {tenant_id} {kind}: "
                    f"{len(wanted - seen_rids)} receipt(s) missing"
                )
            time.sleep(2)

    expected = [
        (
            tenant_id,
            r["source_kind"],
            r["source_event_id"],
            r["source_receipt_id"],
            r["payload_sha256"],
        )
        for r in by_id.values()
    ]
    transport: list[dict[str, Any]] = []
    for cap in captures:
        valid = validate_transport_and_receipt(cap["value"])
        payload = valid["payload"]
        transport.append(
            {
                "identity": (
                    payload["tenant_id"],
                    payload["source_kind"],
                    payload["source_event_id"],
                    payload["source_receipt_id"],
                    valid["source_identity"]["payload_sha256"],
                ),
                "topic": cap["topic"],
                "partition": cap["partition"],
                "offset": cap["offset"],
            }
        )
    reconciliation = reconcile_identities(expected, transport, tenant_id=tenant_id)
    write_json_file(directory / "identity-reconciliation.json", reconciliation)
    write_json_file(directory / "captures.json", captures)

    latest_offsets = kafka_latest_end_offsets(kafka_container, BUSINESS_TOPICS.values())
    if latest_offsets is None:
        raise RuntimeError("kafka end offsets unavailable during seal")
    topics = list(BUSINESS_TOPICS.values())
    topology = build_live_topology(
        topics,
        topic_ids=topic_ids,
        earliest_offsets=earliest_offsets,
        latest_offsets=latest_offsets,
    )
    offsets: list[dict[str, Any]] = []
    for topic_info in topology:
        for partition in topic_info["partitions"]:
            selected = [
                c["offset"]
                for c in captures
                if c["topic"] == topic_info["topic"] and c["partition"] == partition
            ]
            start = min(selected) if selected else topic_info["end_offsets"][str(partition)]
            end = max(selected) + 1 if selected else start
            offsets.append(
                {
                    "topic": topic_info["topic"],
                    "partition": partition,
                    "start": start,
                    "end": end,
                }
            )

    admissions = {r["source_receipt_id"]: r for r in tables["source_admissions"]}
    revisions = {r["source_receipt_id"]: r for r in tables["provider_observation_revisions"]}
    outbox = {r["payload"]["source_receipt_id"]: r for r in tables["outbox_events"]}
    metadata = {
        rid: {
            "provider_id": r["provider_id"],
            "provider_account_ref": r["provider_account_ref"],
            "admitted_at": admissions[rid]["admitted_at"],
            "revision_number": revisions.get(rid, {}).get("revision_number"),
            "invoice_import_id": outbox[rid]["invoice_import_id"],
            "payload_sha256": r["payload_sha256"],
        }
        for rid, r in by_id.items()
    }
    imports: dict[str, Any] = {}
    for imp in tables["invoice_imports"]:
        coverage = imp["coverage_evidence"]
        imports[imp["invoice_import_id"]] = {
            **imp,
            "coverage_evidence": {**coverage, "status": coverage["evidence_state"]},
            "expected_source_event_ids": sorted(
                r["source_event_id"]
                for r in tables["outbox_events"]
                if r["invoice_import_id"] == imp["invoice_import_id"]
            ),
        }
    sidecar = {
        "schema": "meterproof.p4.flink-sidecar.v1",
        "tenant_id": tenant_id,
        "origin": "SYNTHETIC",
        "billing_period": dict(billing_period),
        "as_known_at": manifest["as_known_at"],
        "price_policy": tables["price_policies"][0],
        "candidate_receipt_ids": manifest["candidate_receipt_ids"],
        "candidate_source_exclusions": manifest["candidate_source_exclusions"],
        "external_provider_scope": manifest["external_provider_scope"],
        "receipt_metadata": metadata,
        "invoice_imports": imports,
        "source_manifest_sha256": manifest["manifest_sha256"],
    }
    descriptor = seal_descriptor(
        {
            "schema": "meterproof.p4.input.v1",
            "source_manifest_sha256": manifest["manifest_sha256"],
            "bundle_digest": bundle_digest,
            "tenant_id": tenant_id,
            "origin": "SYNTHETIC",
            "case_ids": [case_id],
            "policy_sha256": canonical_sha256(sidecar["price_policy"]),
            "flink_code_sha": code_sha,
            "jar_sha256": hashlib.sha256(jar_path.read_bytes()).hexdigest(),
            "metadata_sha256": canonical_sha256(sidecar),
            "postgres_snapshot": manifest["app_source_cut"]["postgres_snapshot_cut"],
            "postgres_lsn": manifest["app_source_cut"]["postgres_lsn"],
            "cdc_handoff": {
                "connector": connector,
                "identity_sha256": reconciliation["identity_sha256"],
                "capture_provenance": sorted({c["value"]["debezium"]["op"] for c in captures}),
            },
            "offsets": offsets,
            "topics": [
                {k: v for k, v in t.items() if k not in {"start_offsets", "end_offsets"}}
                for t in topology
            ],
        }
    )
    validate_topology(descriptor, topology)
    write_json_file(directory / "descriptor.json", descriptor)
    write_json_file(directory / "metadata.json", sidecar)
    write_json_file(directory / "topology.json", topology)
    return {
        "manifest": manifest,
        "bundle_digest": bundle_digest,
        "descriptor": descriptor,
        "reconciliation": reconciliation,
        "topology": topology,
    }


def parse_prometheus_matrix(payload: Any) -> list[dict[str, Any]]:
    """Parse Prometheus query_range matrix into label sets and finite (ts, value) points."""
    if not isinstance(payload, Mapping) or payload.get("status") != "success":
        return []
    data = payload.get("data")
    if not isinstance(data, Mapping):
        return []
    result = data.get("result")
    if not isinstance(result, list):
        return []
    parsed: list[dict[str, Any]] = []
    for series in result:
        if not isinstance(series, Mapping):
            continue
        metric = series.get("metric")
        labels = {str(k): str(v) for k, v in metric.items()} if isinstance(metric, Mapping) else {}
        values = series.get("values")
        points: list[tuple[float, float]] = []
        if isinstance(values, list):
            for item in values:
                if not isinstance(item, list) or len(item) != 2:
                    continue
                try:
                    ts = float(item[0])
                    value = float(item[1])
                except (TypeError, ValueError):
                    continue
                if math.isfinite(ts) and math.isfinite(value):
                    points.append((ts, value))
        parsed.append({"labels": labels, "points": points})
    return parsed


def format_series_label(metric_name: str, labels: Mapping[str, str]) -> str:
    if "vertex_id" in labels:
        base = f"V {labels['vertex_id']}"
    elif "topic" in labels and "partition" in labels:
        base = f"{labels['topic']}:{labels['partition']}"
    elif "slot_name" in labels:
        base = f"SLOT {labels['slot_name']}"
    elif "job_id" in labels:
        base = f"JOB {labels['job_id'][:8]}"
    elif labels:
        base = ",".join(f"{key}={value}" for key, value in sorted(labels.items()))
    else:
        base = metric_name
    return base[:34]


def prometheus_query_range(
    prometheus_url: str,
    expr: str,
    *,
    start_epoch: float,
    end_epoch: float,
    step: str = PROM_QUERY_STEP,
) -> dict[str, Any]:
    params = urllib.parse.urlencode(
        {"query": expr, "start": f"{start_epoch:.3f}", "end": f"{end_epoch:.3f}", "step": step}
    )
    code, payload = http_json(
        f"{prometheus_url.rstrip('/')}/api/v1/query_range?{params}", timeout=12.0
    )
    if code != 200 or not isinstance(payload, Mapping):
        return {
            "status": "error",
            "error": f"prometheus query_range unavailable (HTTP {code})",
            "data": {"resultType": "matrix", "result": []},
        }
    return dict(payload)


def collect_prometheus_panel_assets(
    *,
    prometheus_url: str,
    assets_dir: Path,
    step_id: str,
    query_start_epoch: float,
    query_end_epoch: float,
) -> list[dict[str, Any]]:
    outputs: list[dict[str, Any]] = []
    for panel in PANEL_SPECS:
        query_entries: list[dict[str, Any]] = []
        lines: list[LineSeries] = []
        point_count = 0
        series_count = 0
        for expr, metric_name in panel.queries:
            response = prometheus_query_range(
                prometheus_url,
                expr,
                start_epoch=query_start_epoch,
                end_epoch=query_end_epoch,
            )
            query_entries.append({"expr": expr, "metric": metric_name, "response": response})
            matrix = parse_prometheus_matrix(response)
            for parsed_series in matrix:
                label = format_series_label(metric_name, parsed_series["labels"])
                points = tuple(
                    (ts - query_start_epoch, value) for ts, value in parsed_series["points"]
                )
                series_count += 1
                point_count += len(points)
                lines.append(LineSeries(label=label, points=points))
        sidecar = {
            "schema": "meterproof.streaming_bench.promql.v1",
            "origin": "SYNTHETIC",
            "step_id": step_id,
            "panel": panel.name,
            "panel_title": panel.title,
            "prometheus_source": "local --profile obs Prometheus query_range",
            "query": {
                "start_epoch": round(query_start_epoch, 3),
                "end_epoch": round(query_end_epoch, 3),
                "step": PROM_QUERY_STEP,
            },
            "exprs": [expr for expr, _ in panel.queries],
            "queries": query_entries,
            "series_count": series_count,
            "point_count": point_count,
            "caption": (
                "Plotted from PromQL query_range; same expressions as the Grafana panel "
                "(not a Grafana screenshot)."
            ),
        }
        stem = f"step-{step_id.lower()}_{panel.name}"
        sidecar_path = assets_dir / f"{stem}.json"
        png_path = assets_dir / f"{stem}.png"
        write_json_file(sidecar_path, sidecar)
        render_step_panel_png(
            png_path,
            step_id=step_id,
            panel_name=panel.name,
            series=lines,
            y_label=panel.y_label,
        )
        outputs.append(
            {
                "panel": panel.name,
                "sidecar": sidecar_path.name,
                "png": png_path.name,
                "series_count": series_count,
                "point_count": point_count,
            }
        )
    return outputs


def post_grafana_annotation(
    grafana_url: str,
    *,
    user: str,
    password: str,
    step_id: str,
    spec: StepSpec,
    outcome: str,
    start_epoch: float,
    end_epoch: float,
) -> bool:
    token = base64.b64encode(f"{user}:{password}".encode()).decode("ascii")
    body = {
        "text": f"streaming-bench {step_id} N={spec.n_events} keys={spec.distinct_keys} {outcome}",
        "time": int(start_epoch * 1000),
        "timeEnd": int(end_epoch * 1000),
        "tags": ["meterproof", "streaming-bench", step_id.lower()],
    }
    code, _ = http_json(
        f"{grafana_url.rstrip('/')}/api/annotations",
        method="POST",
        payload=body,
        headers={"Authorization": f"Basic {token}"},
        timeout=4.0,
    )
    return code in (200, 201)


def collect_environment(jar_path: Path) -> dict[str, Any]:
    docker_allocation: dict[str, Any] = {}
    try:
        proc = subprocess.run(
            ["docker", "info", "--format", "{{json .}}"],
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode == 0 and proc.stdout.strip():
            info = json.loads(proc.stdout)
            docker_allocation = {
                "ncpu": info.get("NCPU"),
                "mem_total_bytes": info.get("MemTotal"),
                "server_version": info.get("ServerVersion"),
            }
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
        docker_allocation = {}
    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "logical_cores": os.cpu_count(),
        "docker_allocation": docker_allocation,
        "flink_jar_sha256": hashlib.sha256(jar_path.read_bytes()).hexdigest(),
        "flink_jar_name": jar_path.name,
        "origin_tag": "SYNTHETIC",
    }


def preflight(
    args: argparse.Namespace, specs: Sequence[StepSpec]
) -> tuple[dict[str, Any], dict[str, Any]]:
    errors: list[str] = []
    jar_path = Path(args.jar).expanduser()
    if not jar_path.is_file():
        errors.append(f"Flink jar not found: {jar_path}")
    if not (Path.cwd() / COMPOSE).is_file():
        errors.append(f"run from repository root so {COMPOSE} resolves")
    dsn = args.dsn
    fresh_ok = True
    try:
        with psycopg.connect(dsn, connect_timeout=4) as conn:
            tables = [
                "meterproof.outbox_events",
                "meterproof.source_receipts",
                "meterproof.price_policies",
                "meterproof_stream.raw_delivery_audit",
                "meterproof_stream.stream_inbox",
                "meterproof_stream.sink_commit_receipts",
                "meterproof_stream.stream_candidates",
            ]
            for table in tables:
                row = conn.execute("SELECT to_regclass(%s)", (table,)).fetchone()
                if row is None or row[0] is None:
                    errors.append(f"missing table {table}")
            slot = conn.execute(
                "SELECT active, wal_status FROM pg_replication_slots WHERE slot_name=%s",
                (args.slot,),
            ).fetchone()
            if slot is None:
                errors.append(f"replication slot {args.slot} missing")
            elif slot[1] == "lost":
                errors.append(f"replication slot {args.slot} wal_status=lost")
            for spec in specs:
                tenant = step_tenant(args.seed, spec.step_id)
                exists = conn.execute(
                    "SELECT 1 FROM meterproof.outbox_events WHERE tenant_id=%s "
                    "UNION ALL SELECT 1 FROM meterproof.source_receipts WHERE tenant_id=%s LIMIT 1",
                    (tenant, tenant),
                ).fetchone()
                if exists is not None:
                    fresh_ok = False
                    errors.append(f"tenant {tenant} already has rows; refusing to mix runs")
    except Exception as error:  # noqa: BLE001
        errors.append(f"PostgreSQL preflight failed: {type(error).__name__}")

    flink_code, flink_payload = http_json(f"{args.flink_url.rstrip('/')}/taskmanagers")
    if flink_code != 200 or not isinstance(flink_payload, Mapping):
        errors.append("Flink REST /taskmanagers unavailable")
    elif not flink_payload.get("taskmanagers"):
        errors.append("Flink REST reports no registered TaskManagers")

    connect_code, connect_payload = http_json(
        f"{args.connect_url.rstrip('/')}/connectors/{args.connector}/status"
    )
    if connect_code != 200 or not isinstance(connect_payload, Mapping):
        errors.append("Debezium Connect connector status unavailable")
    else:
        connector = connect_payload.get("connector") or {}
        tasks = connect_payload.get("tasks") or []
        if connector.get("state") != "RUNNING":
            errors.append(f"connector state is {connector.get('state')!r}, expected RUNNING")
        if not tasks or any(task.get("state") != "RUNNING" for task in tasks):
            errors.append("connector task is not RUNNING")

    prom_ready_code, _ = http_json(f"{args.prometheus_url.rstrip('/')}/-/ready", timeout=4.0)
    if prom_ready_code != 200:
        errors.append("Prometheus /-/ready unavailable (is --profile obs running?)")
    else:
        query = urllib.parse.quote('up{job="meterproof-operator-exporter"}')
        up_code, up_payload = http_json(
            f"{args.prometheus_url.rstrip('/')}/api/v1/query?query={query}"
        )
        up_ok = False
        if up_code == 200 and isinstance(up_payload, Mapping):
            data = up_payload.get("data")
            if isinstance(data, Mapping) and isinstance(data.get("result"), list):
                for row in data["result"]:
                    value = row.get("value") if isinstance(row, Mapping) else None
                    if isinstance(value, list) and len(value) == 2:
                        try:
                            up_ok = float(value[1]) == 1.0
                        except (TypeError, ValueError):
                            up_ok = False
        if not up_ok:
            errors.append('Prometheus does not report up{job="meterproof-operator-exporter"} == 1')

    kafka_offsets = kafka_latest_end_offsets(args.kafka_container, BUSINESS_TOPICS.values())
    if kafka_offsets is None:
        errors.append("Kafka offset CLI unavailable")
    topic_ids = kafka_topic_ids(args.kafka_container)
    for topic in BUSINESS_TOPICS.values():
        if topic not in topic_ids:
            errors.append(f"Kafka topic metadata unavailable for {topic}")
    earliest_offsets = kafka_offsets_for_time(args.kafka_container, BUSINESS_TOPICS.values(), "-2")
    if earliest_offsets is None:
        errors.append("Kafka log-start offsets unavailable")
    if errors:
        raise RuntimeError("benchmark preflight refused: " + "; ".join(errors))

    grafana_dash_ok = False
    token = base64.b64encode(f"{args.grafana_user}:{args.grafana_password}".encode()).decode(
        "ascii"
    )
    dash_code, _ = http_json(
        f"{args.grafana_url.rstrip('/')}/api/dashboards/uid/meterproof-streaming-bench",
        headers={"Authorization": f"Basic {token}"},
        timeout=4.0,
    )
    grafana_dash_ok = dash_code == 200
    return (
        {
            "fresh_tenants_verified": fresh_ok,
            "flink_taskmanagers": len(
                ((flink_payload or {}) if isinstance(flink_payload, Mapping) else {}).get(
                    "taskmanagers", []
                )
            ),
            "prometheus_ready": True,
            "exporter_target_up": True,
            "grafana_dashboard_provisioned": grafana_dash_ok,
            "kafka_known_partitions": len(kafka_offsets or {}),
        },
        {
            "topic_ids": topic_ids,
            "earliest_offsets": earliest_offsets or {},
        },
    )


def select_steps(selection: str) -> list[StepSpec]:
    if selection.strip().lower() in {"all", "*"}:
        return list(STEPS)
    ids = [item.strip() for item in selection.split(",") if item.strip()]
    unknown = [item for item in ids if item not in STEP_BY_ID]
    if unknown:
        raise ValueError(f"unknown step ids: {unknown}; expected {sorted(STEP_BY_ID)}")
    return [STEP_BY_ID[item] for item in ids]


def insert_bench_events(dsn: str, tenant: str, spec: StepSpec) -> dict[str, Any]:
    receipts = [
        synthetic_receipt(tenant, index, spec.distinct_keys) for index in range(spec.n_events)
    ]
    receipt_ids = [str(receipt["source_receipt_id"]) for receipt in receipts]
    event_ids = [str(receipt["source_event_id"]) for receipt in receipts]
    payload_hashes = [canonical_payload_sha256(receipt) for receipt in receipts]
    started_epoch = time.time()
    started_mono = time.monotonic()
    chunks = 0
    with psycopg.connect(dsn) as conn:
        conn.execute(
            "INSERT INTO meterproof.price_policies "
            "(tenant_id, price_policy_version, currency, unit_price_usd, rounding_mode, effective_from) "
            "VALUES (%s, %s, 'USD', 0.05, 'ROUND_HALF_EVEN', %s) ON CONFLICT DO NOTHING",
            (tenant, PRICE_POLICY_VERSION, "2026-11-01T00:00:00Z"),
        )
        conn.commit()
        for offset in range(0, spec.n_events, INSERT_CHUNK_SIZE):
            chunk_start_index = offset // INSERT_CHUNK_SIZE
            if spec.insert_rate_per_sec:
                target = chunk_start_index * (INSERT_CHUNK_SIZE / spec.insert_rate_per_sec)
                delay = target - (time.monotonic() - started_mono)
                if delay > 0:
                    time.sleep(delay)
            end = min(spec.n_events, offset + INSERT_CHUNK_SIZE)
            chunk_indices = list(range(offset, end))
            chunk_receipts = [receipts[i] for i in chunk_indices]
            chunk_hashes = [payload_hashes[i] for i in chunk_indices]
            logical_ids = sorted({str(r["logical_request_id"]) for r in chunk_receipts})
            with conn.transaction():
                if logical_ids:
                    intent_values = ",".join(["(%s,%s,'SYNTHETIC')"] * len(logical_ids))
                    intent_params: list[Any] = []
                    for logical_id in logical_ids:
                        intent_params.extend([tenant, logical_id])
                    conn.execute(
                        "INSERT INTO meterproof.request_intents "
                        "(tenant_id, logical_request_id, origin) VALUES "
                        f"{intent_values} ON CONFLICT (tenant_id, logical_request_id) DO NOTHING",
                        intent_params,
                    )
                outbox_values = ",".join(
                    ["(%s,'APP',%s,%s,'source.received',%s,%s,'PENDING',clock_timestamp())"]
                    * len(chunk_receipts)
                )
                outbox_params: list[Any] = []
                for receipt, digest in zip(chunk_receipts, chunk_hashes, strict=True):
                    outbox_params.extend(
                        [
                            tenant,
                            receipt["source_event_id"],
                            receipt["logical_request_id"],
                            Jsonb(receipt),
                            digest,
                        ]
                    )
                conn.execute(
                    "INSERT INTO meterproof.outbox_events "
                    "(tenant_id, source_kind, source_event_id, aggregate_id, event_type, payload, "
                    "payload_sha256, status, created_at) VALUES "
                    f"{outbox_values}",
                    outbox_params,
                )
                conn.execute(
                    "UPDATE meterproof.outbox_events SET status='DONE', processed_at=clock_timestamp() "
                    "WHERE tenant_id=%s AND source_kind='APP' AND source_event_id = ANY(%s)",
                    (tenant, [str(r["source_event_id"]) for r in chunk_receipts]),
                )
                receipt_values = ",".join(
                    ["(%s,%s,'1',%s,%s,'SYNTHETIC','APP',%s,%s,%s,'REQUEST_INTENT','SANITIZED')"]
                    * len(chunk_receipts)
                )
                receipt_params: list[Any] = []
                for receipt, digest in zip(chunk_receipts, chunk_hashes, strict=True):
                    receipt_params.extend(
                        [
                            tenant,
                            receipt["source_receipt_id"],
                            receipt["source_event_id"],
                            digest,
                            receipt["logical_request_id"],
                            OCCURRED_AT,
                            FIRST_OBSERVED_AT,
                        ]
                    )
                conn.execute(
                    "INSERT INTO meterproof.source_receipts "
                    "(tenant_id, source_receipt_id, schema_version, source_event_id, payload_sha256, "
                    "origin, source_kind, logical_request_id, occurred_at, first_observed_at, "
                    "outcome, redaction_status) VALUES "
                    f"{receipt_values}",
                    receipt_params,
                )
            chunks += 1
    finished_epoch = time.time()
    return {
        "receipt_ids": receipt_ids,
        "event_ids": event_ids,
        "chunks": chunks,
        "chunk_size": INSERT_CHUNK_SIZE,
        "events_inserted": len(receipts),
        "insert_started_epoch": round(started_epoch, 3),
        "insert_finished_epoch": round(finished_epoch, 3),
        "elapsed_seconds": round(time.monotonic() - started_mono, 3),
        "actual_insert_events_per_sec": (
            round(len(receipts) / max(1e-9, finished_epoch - started_epoch), 3)
            if finished_epoch > started_epoch
            else None
        ),
    }


def collect_latency_and_throughput(
    dsn: str,
    *,
    tenant: str,
    execution: str,
    expected_count: int,
) -> dict[str, Any]:
    with psycopg.connect(dsn) as conn:
        rows = conn.execute(
            "SELECT e.source_event_id, e.created_at, "
            "min(a.observed_at) AS first_observed_at, "
            "min(i.committed_at) AS inbox_committed_at, "
            "min(a.audit_id) AS first_audit_id "
            "FROM meterproof.outbox_events AS e "
            "LEFT JOIN meterproof_stream.raw_delivery_audit AS a "
            "ON a.execution_id=%s AND a.tenant_id=e.tenant_id "
            "AND a.source_kind=e.source_kind AND a.source_event_id=e.source_event_id "
            "AND a.disposition IN ('ADMITTED','DUPLICATE_DELIVERY') "
            "LEFT JOIN meterproof_stream.stream_inbox AS i "
            "ON i.execution_id=%s AND i.tenant_id=e.tenant_id "
            "AND i.source_kind=e.source_kind AND i.source_event_id=e.source_event_id "
            "WHERE e.tenant_id=%s AND e.source_kind='APP' "
            "GROUP BY e.source_event_id, e.created_at "
            "ORDER BY e.source_event_id",
            (execution, execution, tenant),
        ).fetchall()
        audit_ts_row = conn.execute(
            "SELECT count(*) FROM meterproof_stream.raw_delivery_audit "
            "WHERE execution_id=%s AND debezium_ts_ms IS NOT NULL",
            (execution,),
        ).fetchone()
        committed_row = conn.execute(
            "SELECT count(*), max(commit_seq) FROM meterproof_stream.sink_commit_receipts "
            "WHERE execution_id=%s",
            (execution,),
        ).fetchone()
    admitted: list[dict[str, Any]] = []
    not_admitted = 0
    inbox_deltas_ms: list[float] = []
    for source_event_id, created_at, observed_at, inbox_at, audit_id in rows:
        if observed_at is None:
            not_admitted += 1
            continue
        latency_ms = (observed_at - created_at).total_seconds() * 1000.0
        admitted.append(
            {
                "source_event_id": str(source_event_id),
                "source_kind": "APP",
                "observed_at": observed_at,
                "latency_ms": round(latency_ms, 3),
                "first_audit_id": int(audit_id) if audit_id is not None else None,
            }
        )
        if inbox_at is not None:
            inbox_deltas_ms.append((inbox_at - observed_at).total_seconds() * 1000.0)
    values = [row["latency_ms"] for row in admitted]
    summary = summarize_latency(
        values, expected_count=expected_count, not_admitted_count=not_admitted
    )
    ordered = sorted(
        admitted,
        key=lambda row: (row["observed_at"], row["first_audit_id"] or 0),
    )
    drain_seconds: float | None = None
    drain_rate: float | None = None
    slope: float | None = None
    if ordered:
        first_t = ordered[0]["observed_at"]
        last_t = ordered[-1]["observed_at"]
        drain_seconds = (last_t - first_t).total_seconds()
        if drain_seconds > 0:
            drain_rate = len(ordered) / drain_seconds
        xs = [(row["observed_at"] - first_t).total_seconds() for row in ordered]
        ys = [float(idx + 1) for idx in range(len(ordered))]
        slope = linear_slope(xs, ys)
    return {
        "latency": summary,
        "latency_values_ms": [row["latency_ms"] for row in ordered],
        "throughput": {
            "admitted_count": len(admitted),
            "expected_count": expected_count,
            "not_admitted_count": not_admitted,
            "sink_window_seconds": round(drain_seconds, 3) if drain_seconds is not None else None,
            "drain_events_per_sec": round(drain_rate, 3) if drain_rate is not None else None,
            "audit_timestamp_slope_events_per_sec": (
                round(slope, 3) if slope is not None else None
            ),
            "definition": (
                "drain_events_per_sec = admitted_count / (last_observed_at - first_observed_at); "
                "slope = least-squares slope of cumulative admitted ordinal vs observed_at seconds"
            ),
        },
        "inbox_committed_minus_observed_ms": summarize_values(inbox_deltas_ms),
        "raw_delivery_audit_debezium_ts_non_null_rows": int(audit_ts_row[0] if audit_ts_row else 0),
        "sink_commit_receipts_count": int(committed_row[0] if committed_row else 0),
        "sink_max_commit_seq": int(committed_row[1])
        if committed_row and committed_row[1]
        else None,
    }


def collect_debezium_ts_sanity(step_dir: Path) -> dict[str, Any]:
    captures_path = step_dir / "captures.json"
    if not captures_path.is_file():
        return {"available": False}
    captures = json.loads(captures_path.read_text(encoding="utf-8"))
    timestamps: list[int] = []
    for record in captures if isinstance(captures, list) else []:
        value = record.get("value") if isinstance(record, Mapping) else None
        debezium = value.get("debezium") if isinstance(value, Mapping) else None
        ts_ms = debezium.get("ts_ms") if isinstance(debezium, Mapping) else None
        if isinstance(ts_ms, int | float):
            timestamps.append(int(ts_ms))
    if not timestamps:
        return {"available": False, "capture_count": len(captures)}
    return {
        "available": True,
        "capture_count": len(captures),
        "sample_ts_ms": timestamps[0],
        "min_ts_ms": min(timestamps),
        "max_ts_ms": max(timestamps),
        "source": "console-consumer captures captured during step seal (Debezium ts_ms headers)",
    }


def run_step(
    *,
    spec: StepSpec,
    args: argparse.Namespace,
    work_root: Path,
    assets_dir: Path,
    jar_path: Path,
    runtime_topology: Mapping[str, Any],
) -> dict[str, Any]:
    tenant = step_tenant(args.seed, spec.step_id)
    step_dir = work_root / "steps" / tenant
    step_dir.mkdir(parents=True, exist_ok=True)
    started_epoch = time.time()
    started_utc = utc_now_iso()
    started_mono = time.monotonic()
    print(
        f"STEP_{spec.step_id}_INSERT tenant={tenant} n={spec.n_events} keys={spec.distinct_keys}",
        flush=True,
    )
    insert_info = insert_bench_events(args.dsn, tenant, spec)
    print(
        f"STEP_{spec.step_id}_INSERT_DONE seconds={insert_info['elapsed_seconds']}",
        flush=True,
    )
    seal_started_mono = time.monotonic()
    captured = capture_and_seal_step(
        dsn=args.dsn,
        root=ROOT,
        directory=step_dir,
        tenant_id=tenant,
        case_id=CASE_ID,
        billing_period=BILLING_PERIOD,
        price_policy_version=PRICE_POLICY_VERSION,
        as_known_at=AS_KNOWN_AT,
        receipt_ids=insert_info["receipt_ids"],
        jar_path=jar_path,
        connector=args.connector,
        run_label=f"{tenant}-run",
        kafka_container=args.kafka_container,
        topic_ids=runtime_topology["topic_ids"],
        earliest_offsets=runtime_topology["earliest_offsets"],
    )
    seal_seconds = time.monotonic() - seal_started_mono
    descriptor = captured["descriptor"]
    metadata = json.loads((step_dir / "metadata.json").read_text(encoding="utf-8"))
    execution = "bench-run-" + uuid4().hex[:12]
    flink_checkpoints_root = work_root / "flink-checkpoints"
    inputs = flink_checkpoints_root / "inputs" / execution
    inputs.mkdir(parents=True, exist_ok=True)
    sidecar = {
        **metadata,
        "execution_id": execution,
        "descriptor_sha256": descriptor["descriptor_sha256"],
    }
    sidecar["sidecar_sha256"] = canonical_sha256(sidecar)
    write_json_file(inputs / "sidecar.json", sidecar)
    write_json_file(inputs / "bounds.json", descriptor["offsets"])
    print(f"STEP_{spec.step_id}_SEALED seconds={seal_seconds:.3f} exec={execution}", flush=True)

    prefix = f"/opt/meterproof/checkpoints/inputs/{execution}"
    submit_epoch = time.time()
    submit_mono = time.monotonic()
    rc, out, err = docker_exec(
        args.jobmanager_container,
        [
            "/opt/flink/bin/flink",
            "run",
            "-d",
            "-c",
            "io.meterproof.flink.CandidateJob",
            "/tmp/bench-candidate.jar",
            f"{prefix}/sidecar.json",
            f"{prefix}/bounds.json",
            "/opt/meterproof/checkpoints/candidate-evidence",
        ],
        timeout=60.0,
    )
    (step_dir / "submit.log").write_text(out + err, encoding="utf-8")
    if rc != 0:
        raise RuntimeError(f"Flink submit failed rc={rc}: {err[-500:]}")
    job_id = parse_job_id(out)
    job_url = f"{args.flink_url.rstrip('/')}/jobs/{job_id}"
    print(f"STEP_{spec.step_id}_SUBMITTED job={job_id} exec={execution}", flush=True)

    polls: list[dict[str, Any]] = []
    checkpoint_accumulator: dict[int, dict[str, Any]] = {}
    vertices_by_id: dict[str, dict[str, str]] = {}
    last_cp_counts: dict[str, Any] = {}
    timed_out = False
    final_state = "UNKNOWN"
    final_job_payload: Any = None
    poll_origin_mono = submit_mono
    poll_index = 0
    with psycopg.connect(args.dsn, autocommit=True) as pconn:
        while True:
            loop_start = time.monotonic()
            elapsed = loop_start - poll_origin_mono
            code, job_payload = http_json(job_url)
            if code == 200 and isinstance(job_payload, Mapping):
                final_job_payload = job_payload
                final_state = str(job_payload.get("state") or "UNKNOWN")
                raw_vertices = job_payload.get("vertices")
                if isinstance(raw_vertices, list):
                    for vertex in raw_vertices:
                        if not isinstance(vertex, Mapping):
                            continue
                        vid = str(vertex.get("id") or "")
                        if not vid or vid in vertices_by_id:
                            continue
                        vname = str(vertex.get("name") or "")
                        vertices_by_id[vid] = {
                            "vertex_id": vid,
                            "name": vname,
                            "role": classify_vertex_role(vid, vname),
                        }
            else:
                final_state = "UNKNOWN"

            vertex_metrics: dict[str, dict[str, float]] = {}
            for vid in vertices_by_id:
                m_code, m_payload = http_json(
                    f"{job_url}/vertices/{vid}/subtasks/metrics"
                    "?get=hardBackPressuredTimeMsPerSecond,"
                    "softBackPressuredTimeMsPerSecond,busyTimeMsPerSecond,"
                    "idleTimeMsPerSecond"
                )
                if m_code == 200:
                    parsed_metrics = parse_flink_vertex_metrics(m_payload)
                    if parsed_metrics:
                        vertex_metrics[vid] = parsed_metrics
                elif vertices_by_id[vid]["role"] == "source":
                    print(
                        f"STEP_{spec.step_id}_VERTEX_METRIC_HTTP vid={vid} code={m_code} "
                        f"payload={str(m_payload)[:300]}",
                        flush=True,
                    )

            cp_code, cp_payload = http_json(f"{job_url}/checkpoints")
            latest_completed: Mapping[str, Any] | None = None
            if cp_code == 200 and isinstance(cp_payload, Mapping):
                merge_checkpoint_history(checkpoint_accumulator, cp_payload)
                raw_counts = cp_payload.get("counts")
                if isinstance(raw_counts, Mapping):
                    last_cp_counts = dict(raw_counts)
                latest = cp_payload.get("latest")
                if isinstance(latest, Mapping) and isinstance(latest.get("completed"), Mapping):
                    latest_completed = latest["completed"]

            audit_rows = pconn.execute(
                "SELECT topic, partition, count(*), max(kafka_offset) "
                "FROM meterproof_stream.raw_delivery_audit "
                "WHERE execution_id=%s AND in_scope=true "
                "AND disposition IN ('ADMITTED','DUPLICATE_DELIVERY') "
                "GROUP BY topic, partition",
                (execution,),
            ).fetchall()
            admitted_max_offsets: dict[tuple[str, int], int] = {}
            admitted_count = 0
            for topic, partition, row_count, max_offset in audit_rows:
                admitted_count += int(row_count)
                if max_offset is not None:
                    admitted_max_offsets[(str(topic), int(partition))] = int(max_offset)
            inbox_row = pconn.execute(
                "SELECT count(*) FROM meterproof_stream.stream_inbox WHERE execution_id=%s",
                (execution,),
            ).fetchone()
            inbox_count = int(inbox_row[0]) if inbox_row else 0
            commit_row = pconn.execute(
                "SELECT count(*) FROM meterproof_stream.sink_commit_receipts WHERE execution_id=%s",
                (execution,),
            ).fetchone()
            commit_count = int(commit_row[0]) if commit_row else 0

            broker_offsets = kafka_latest_end_offsets(
                args.kafka_container, BUSINESS_TOPICS.values()
            )
            lag_info = compute_lag_from_bounds(
                descriptor["offsets"],
                admitted_max_offsets,
                broker_offsets or {},
            )
            if lag_info["total_broker_offset_lag"] is not None:
                lag_events = int(lag_info["total_broker_offset_lag"])
                lag_basis = "broker_end_offset_from_kafka_get_offsets"
            else:
                lag_events = int(lag_info["total_cut_remaining_lag"])
                lag_basis = "cut_bound_fallback_when_broker_offsets_unavailable"

            source_bp_values: list[float] = []
            source_busy_values: list[float] = []
            op_bp_values: list[float] = []
            op_busy_values: list[float] = []
            op_idle_values: list[float] = []
            for vid, info in vertices_by_id.items():
                metrics = vertex_metrics.get(vid, {})
                role = info["role"]
                if role == "source":
                    if "backPressuredTimeMsPerSecond" in metrics:
                        source_bp_values.append(metrics["backPressuredTimeMsPerSecond"])
                    if "busyTimeMsPerSecond" in metrics:
                        source_busy_values.append(metrics["busyTimeMsPerSecond"])
                else:
                    if "backPressuredTimeMsPerSecond" in metrics:
                        op_bp_values.append(metrics["backPressuredTimeMsPerSecond"])
                    if "busyTimeMsPerSecond" in metrics:
                        op_busy_values.append(metrics["busyTimeMsPerSecond"])
                    if "idleTimeMsPerSecond" in metrics:
                        op_idle_values.append(metrics["idleTimeMsPerSecond"])

            def _mean_or_max(values: list[float], *, use_max: bool) -> float | None:
                if not values:
                    return None
                if use_max:
                    return round(max(values), 3)
                return round(sum(values) / len(values), 3)

            poll = {
                "poll_index": poll_index,
                "elapsed_seconds": round(elapsed, 3),
                "timestamp_epoch": round(time.time(), 3),
                "timestamp_utc": utc_now_iso(),
                "job_state": final_state,
                "admitted_count": admitted_count,
                "inbox_count": inbox_count,
                "sink_commit_receipts_count": commit_count,
                "audit_max_offsets": {
                    f"{topic}:{partition}": offset
                    for (topic, partition), offset in sorted(admitted_max_offsets.items())
                },
                "broker_end_offsets": (
                    {
                        f"{topic}:{partition}": offset
                        for (topic, partition), offset in sorted((broker_offsets or {}).items())
                    }
                    if broker_offsets is not None
                    else None
                ),
                "lag_events": lag_events,
                "lag_basis": lag_basis,
                "lag_cut_remaining": int(lag_info["total_cut_remaining_lag"]),
                "lag_partitions": lag_info["partitions"],
                "source_backpressured_ms_per_second": _mean_or_max(source_bp_values, use_max=True),
                "source_busy_ms_per_second": _mean_or_max(source_busy_values, use_max=False),
                "operator_backpressured_ms_per_second": _mean_or_max(op_bp_values, use_max=False),
                "operator_busy_ms_per_second": _mean_or_max(op_busy_values, use_max=False),
                "operator_idle_ms_per_second": _mean_or_max(op_idle_values, use_max=False),
                "vertex_metrics": vertex_metrics,
                "latest_completed_checkpoint_id": (
                    int(latest_completed["id"])
                    if latest_completed is not None
                    and isinstance(latest_completed.get("id"), int | float)
                    else None
                ),
                "latest_completed_state_size_bytes": (
                    latest_completed.get("state_size")
                    if latest_completed is not None
                    and isinstance(latest_completed.get("state_size"), int | float)
                    else None
                ),
                "latest_completed_persisted_bytes": (
                    latest_completed.get("persisted_data")
                    if latest_completed is not None
                    and isinstance(latest_completed.get("persisted_data"), int | float)
                    else None
                ),
                "checkpoints_completed_reported": last_cp_counts.get("completed"),
            }
            polls.append(poll)

            if final_state in {"FINISHED", "FAILED", "CANCELED"}:
                break
            if elapsed >= spec.timeout_seconds:
                timed_out = True
                http_json(f"{job_url}?mode=cancel", method="PATCH")
                cancel_deadline = time.monotonic() + 30.0
                while time.monotonic() < cancel_deadline:
                    c_code, c_payload = http_json(job_url)
                    if c_code == 200 and isinstance(c_payload, Mapping):
                        final_job_payload = c_payload
                        final_state = str(c_payload.get("state") or "UNKNOWN")
                        if final_state in {"FINISHED", "FAILED", "CANCELED"}:
                            break
                    time.sleep(1.0)
                print(
                    f"STEP_{spec.step_id}_CAP_TIMEOUT elapsed={elapsed:.1f} state={final_state}",
                    flush=True,
                )
                break
            next_poll_mono = poll_origin_mono + (poll_index + 1) * POLL_INTERVAL_SECONDS
            remaining = next_poll_mono - time.monotonic()
            if remaining > 0:
                time.sleep(remaining)
            poll_index += 1

    ended_epoch = time.time()
    ended_mono = time.monotonic()
    final_checkpoints_payload: Any = None
    final_cp_code, final_cp = http_json(f"{job_url}/checkpoints")
    if final_cp_code == 200 and isinstance(final_cp, Mapping):
        final_checkpoints_payload = final_cp
        merge_checkpoint_history(checkpoint_accumulator, final_cp)
        raw_counts = final_cp.get("counts")
        if isinstance(raw_counts, Mapping):
            last_cp_counts = dict(raw_counts)
    final_job_code, final_job = http_json(job_url)
    if final_job_code == 200 and isinstance(final_job, Mapping):
        final_job_payload = final_job
        final_state = str(final_job.get("state") or final_state)
    _exc_code, exceptions_payload = http_json(f"{job_url}/exceptions")
    write_json_file(step_dir / "final-job.json", final_job_payload or {})
    write_json_file(step_dir / "final-checkpoints.json", final_checkpoints_payload or {})
    write_json_file(step_dir / "final-exceptions.json", exceptions_payload or {})

    evidence_dir = flink_checkpoints_root / "candidate-evidence" / execution
    completion_path = evidence_dir / "completion.json"
    completion: dict[str, Any] | None = None
    if completion_path.is_file():
        try:
            loaded = json.loads(completion_path.read_text(encoding="utf-8"))
            completion = loaded if isinstance(loaded, dict) else None
        except (OSError, json.JSONDecodeError):
            completion = None

    sql_collection = collect_latency_and_throughput(
        args.dsn, tenant=tenant, execution=execution, expected_count=spec.n_events
    )
    debezium_sanity = collect_debezium_ts_sanity(step_dir)
    debezium_sanity["raw_delivery_audit_debezium_ts_non_null_rows"] = sql_collection[
        "raw_delivery_audit_debezium_ts_non_null_rows"
    ]
    backpressure_summary = summarize_backpressure(polls, vertices_by_id)
    checkpoint_summary = summarize_checkpoints(
        checkpoint_accumulator,
        polls,
        admitted_count=sql_collection["throughput"]["admitted_count"],
        rest_counts=last_cp_counts,
    )
    saturation = detect_saturation(polls)

    if final_state == "FINISHED":
        outcome = "COMPLETED"
    elif timed_out:
        outcome = "SATURATED_TIMEOUT"
    elif final_state == "FAILED":
        outcome = "FAILED"
    else:
        outcome = f"UNEXPECTED_{final_state}"

    job_wall_seconds = max(1e-9, ended_mono - submit_mono)
    flink_duration_ms: float | None = None
    if isinstance(final_job_payload, Mapping):
        raw_duration = final_job_payload.get("duration")
        if isinstance(raw_duration, int | float) and raw_duration > 0:
            flink_duration_ms = float(raw_duration)
    job_run_seconds = (
        flink_duration_ms / 1000.0 if flink_duration_ms is not None else job_wall_seconds
    )
    admitted_count = int(sql_collection["throughput"]["admitted_count"])
    throughput = dict(sql_collection["throughput"])
    throughput.update(
        {
            "submit_to_terminal_seconds": round(job_wall_seconds, 3),
            "submit_to_terminal_events_per_sec": round(admitted_count / job_wall_seconds, 3),
            "flink_reported_duration_ms": flink_duration_ms,
            "job_elapsed_seconds": round(job_run_seconds, 3),
            "job_events_per_sec": round(admitted_count / max(1e-9, job_run_seconds), 3),
            "job_duration_basis": (
                "Flink REST job duration when available, else submit-to-terminal wall"
            ),
            "audit_commit_receipts_count": sql_collection["sink_commit_receipts_count"],
        }
    )

    normalised_vertices = {vid: dict(info) for vid, info in sorted(vertices_by_id.items())}
    exception_block = exceptions_payload if isinstance(exceptions_payload, Mapping) else {}
    all_exceptions = exception_block.get("all-exceptions")
    root_exception = exception_block.get("root-exception")
    if isinstance(all_exceptions, list):
        exception_count = len(all_exceptions)
    elif isinstance(root_exception, str) and root_exception:
        exception_count = 1
    else:
        exception_count = 0
    step_result: dict[str, Any] = {
        "step_id": spec.step_id,
        "tenant_id": tenant,
        "origin": "SYNTHETIC",
        "n_events": spec.n_events,
        "distinct_keys": spec.distinct_keys,
        "insert_rate_per_sec": spec.insert_rate_per_sec,
        "timeout_cap_seconds": spec.timeout_seconds,
        "purpose": spec.purpose,
        "outcome": outcome,
        "timed_out": timed_out,
        "saturation_rule_triggered": bool(saturation.get("saturated")),
        "saturation": saturation,
        "job_id": job_id,
        "execution_id": execution,
        "descriptor_sha256": descriptor["descriptor_sha256"],
        "source_manifest_sha256": descriptor["source_manifest_sha256"],
        "bundle_digest": descriptor["bundle_digest"],
        "jar_sha256": descriptor["jar_sha256"],
        "vertices": normalised_vertices,
        "timeline": {
            "started_utc": started_utc,
            "started_epoch": round(started_epoch, 3),
            "insert_started_epoch": insert_info["insert_started_epoch"],
            "insert_finished_epoch": insert_info["insert_finished_epoch"],
            "seal_seconds": round(seal_seconds, 3),
            "submitted_epoch": round(submit_epoch, 3),
            "ended_epoch": round(ended_epoch, 3),
            "ended_utc": utc_now_iso(),
            "submit_to_terminal_seconds": round(job_wall_seconds, 3),
            "flink_reported_duration_ms": flink_duration_ms,
            "job_elapsed_seconds": round(job_run_seconds, 3),
            "step_wall_seconds": round(ended_mono - started_mono, 3),
        },
        "insert": {
            "chunks": insert_info["chunks"],
            "chunk_size": insert_info["chunk_size"],
            "events_inserted": insert_info["events_inserted"],
            "elapsed_seconds": insert_info["elapsed_seconds"],
            "actual_insert_events_per_sec": insert_info["actual_insert_events_per_sec"],
        },
        "latency": sql_collection["latency"],
        "latency_values_ms": sql_collection["latency_values_ms"],
        "throughput": throughput,
        "inbox_committed_minus_observed_ms": sql_collection["inbox_committed_minus_observed_ms"],
        "backpressure": backpressure_summary,
        "lag": {
            "final_poll_lag": (
                {
                    "lag_events": polls[-1].get("lag_events"),
                    "lag_cut_remaining": polls[-1].get("lag_cut_remaining"),
                    "lag_basis": polls[-1].get("lag_basis"),
                    "partitions": polls[-1].get("lag_partitions"),
                }
                if polls
                else None
            ),
            "min_lag_events": min(
                (
                    int(p["lag_events"])
                    for p in polls
                    if isinstance(p.get("lag_events"), int | float)
                ),
                default=None,
            ),
            "max_lag_events": max(
                (
                    int(p["lag_events"])
                    for p in polls
                    if isinstance(p.get("lag_events"), int | float)
                ),
                default=None,
            ),
            "initial_expected_events": spec.n_events,
            "lag_basis": (
                "bounds-based: broker end_offset(topic,partition) from kafka-get-offsets.sh "
                "minus (max admitted kafka_offset + 1) from raw_delivery_audit"
            ),
        },
        "poll_series": polls,
        "checkpoints": checkpoint_summary,
        "debezium_ts_ms_sanity": debezium_sanity,
        "completion_evidence": {
            "completion_file_present": completion is not None,
            "checkpoint_id": completion.get("checkpoint_id") if completion else None,
            "covering_checkpoint_id": completion.get("covering_checkpoint_id")
            if completion
            else None,
            "sink_commit_seq": completion.get("sink_commit_seq") if completion else None,
            "final_watermark_ms": completion.get("final_watermark_ms") if completion else None,
            "finalized": completion.get("finalized") if completion else None,
            "canonical_digest": completion.get("canonical_digest") if completion else None,
        },
        "job_final_state": final_state,
        "exceptions_count": exception_count,
        "promql_assets": [],
    }
    step_result["bottleneck_diagnosis"] = diagnose_bottleneck(step_result)

    # Allow Prometheus 2s scrape to capture final job state before raw query_range assets.
    time.sleep(3.0)
    prom_query_start = float(insert_info["insert_started_epoch"]) - 1.0
    prom_query_end = time.time()
    promql_assets = collect_prometheus_panel_assets(
        prometheus_url=args.prometheus_url,
        assets_dir=assets_dir,
        step_id=spec.step_id,
        query_start_epoch=prom_query_start,
        query_end_epoch=prom_query_end,
    )
    step_result["promql_assets"] = promql_assets
    step_result["prometheus_query_window"] = {
        "start_epoch": round(prom_query_start, 3),
        "end_epoch": round(prom_query_end, 3),
        "step": PROM_QUERY_STEP,
    }
    step_result["grafana_annotation_posted"] = post_grafana_annotation(
        args.grafana_url,
        user=args.grafana_user,
        password=args.grafana_password,
        step_id=spec.step_id,
        spec=spec,
        outcome=outcome,
        start_epoch=started_epoch,
        end_epoch=ended_epoch,
    )
    write_json_file(step_dir / "step-result.json", step_result)
    print(
        f"STEP_{spec.step_id}_DONE outcome={outcome} admitted={admitted_count}/"
        f"{spec.n_events} p50={sql_collection['latency']['p50_ms']} "
        f"p95={sql_collection['latency']['p95_ms']} "
        f"p99={sql_collection['latency']['p99_ms']}",
        flush=True,
    )
    return step_result


def _ratio(numerator: Any, denominator: Any) -> float | None:
    if (
        isinstance(numerator, int | float)
        and isinstance(denominator, int | float)
        and denominator != 0
    ):
        return round(float(numerator) / float(denominator), 4)
    return None


def build_cardinality_comparison(step_results: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    by_id = {str(step["step_id"]): step for step in step_results}
    out: dict[str, Any] = {}
    if "S4" in by_id and "S4c" in by_id:
        s4 = by_id["S4"]
        s4c = by_id["S4c"]
        out["S4_vs_S4c_same_volume_100x_keys"] = {
            "S4_admitted_count": s4["throughput"]["admitted_count"],
            "S4c_admitted_count": s4c["throughput"]["admitted_count"],
            "S4_operator_busy_mean_ms_per_second": s4["backpressure"][
                "operator_busy_ms_per_second"
            ]["mean"],
            "S4c_operator_busy_mean_ms_per_second": s4c["backpressure"][
                "operator_busy_ms_per_second"
            ]["mean"],
            "S4_source_backpressure_max_ms_per_second": s4["backpressure"][
                "source_backpressured_ms_per_second"
            ]["max"],
            "S4c_source_backpressure_max_ms_per_second": s4c["backpressure"][
                "source_backpressured_ms_per_second"
            ]["max"],
            "S4_p50_ms": s4["latency"]["p50_ms"],
            "S4c_p50_ms": s4c["latency"]["p50_ms"],
            "S4_p95_ms": s4["latency"]["p95_ms"],
            "S4c_p95_ms": s4c["latency"]["p95_ms"],
            "S4_checkpoint_last_state_size_bytes": s4["checkpoints"]["last_state_size_bytes"],
            "S4c_checkpoint_last_state_size_bytes": s4c["checkpoints"]["last_state_size_bytes"],
            "S4_bytes_per_admitted_record": s4["checkpoints"]["bytes_per_admitted_record"],
            "S4c_bytes_per_admitted_record": s4c["checkpoints"]["bytes_per_admitted_record"],
            "bytes_per_record_ratio_S4_over_S4c": _ratio(
                s4["checkpoints"]["bytes_per_admitted_record"],
                s4c["checkpoints"]["bytes_per_admitted_record"],
            ),
            "S4_checkpoint_duration_p95_ms": s4["checkpoints"]["duration_ms"]["p95"],
            "S4c_checkpoint_duration_p95_ms": s4c["checkpoints"]["duration_ms"]["p95"],
        }
    if "S2" in by_id and "S4" in by_id:
        s2 = by_id["S2"]
        s4 = by_id["S4"]
        out["S2_to_S4_10x_volume_and_keys"] = {
            "S2_admitted_count": s2["throughput"]["admitted_count"],
            "S4_admitted_count": s4["throughput"]["admitted_count"],
            "S2_checkpoint_last_state_size_bytes": s2["checkpoints"]["last_state_size_bytes"],
            "S4_checkpoint_last_state_size_bytes": s4["checkpoints"]["last_state_size_bytes"],
            "state_size_ratio_S4_over_S2": _ratio(
                s4["checkpoints"]["last_state_size_bytes"],
                s2["checkpoints"]["last_state_size_bytes"],
            ),
            "S2_bytes_per_admitted_record": s2["checkpoints"]["bytes_per_admitted_record"],
            "S4_bytes_per_admitted_record": s4["checkpoints"]["bytes_per_admitted_record"],
            "S2_p95_ms": s2["latency"]["p95_ms"],
            "S4_p95_ms": s4["latency"]["p95_ms"],
            "p95_ratio_S4_over_S2": _ratio(s4["latency"]["p95_ms"], s2["latency"]["p95_ms"]),
        }
    return out


def render_consolidated_charts(assets_dir: Path, step_results: Sequence[Mapping[str, Any]]) -> None:
    categories = [
        f"{step['step_id']}*"
        if step.get("outcome") == "SATURATED_TIMEOUT"
        else str(step["step_id"])
        for step in step_results
    ]

    def latency_value(step: Mapping[str, Any], key: str) -> float | None:
        value = (step.get("latency") or {}).get(key)
        return float(value) if isinstance(value, int | float) else None

    def throughput_value(step: Mapping[str, Any], key: str) -> float | None:
        value = (step.get("throughput") or {}).get(key)
        return float(value) if isinstance(value, int | float) else None

    latency_panels: list[dict[str, Any]] = [
        {
            "title": "End-to-End Latency (created_at to first observed_at, ms)",
            "categories": categories,
            "series": [
                BarSeries(
                    "p50 ms",
                    tuple(latency_value(step, "p50_ms") for step in step_results),
                    (37, 99, 235),
                ),
                BarSeries(
                    "p95 ms",
                    tuple(latency_value(step, "p95_ms") for step in step_results),
                    (217, 119, 6),
                ),
                BarSeries(
                    "p99 ms",
                    tuple(latency_value(step, "p99_ms") for step in step_results),
                    (220, 38, 38),
                ),
            ],
            "y_label": "MS",
            "subtitle": (
                "LINEAR INTERPOLATION TYPE 7; * = TIMEOUT CAP, PARTIAL ADMITTED POPULATION"
            ),
        },
        {
            "title": "Sink Drain and Job Throughput (events/sec)",
            "categories": categories,
            "series": [
                BarSeries(
                    "sink drain events/s",
                    tuple(throughput_value(step, "drain_events_per_sec") for step in step_results),
                    (5, 150, 105),
                ),
                BarSeries(
                    "job events/s",
                    tuple(throughput_value(step, "job_events_per_sec") for step in step_results),
                    (124, 58, 237),
                ),
            ],
            "y_label": "EVENTS/S",
            "subtitle": (
                "DRAIN = ADMITTED / FIRST-TO-LAST OBSERVED WINDOW; JOB = ADMITTED / SUBMIT-TO-TERMINAL"
            ),
        },
    ]
    render_bar_figure(
        assets_dir / "streaming_latency_throughput.png",
        title="METERPROOF STREAMING BENCH - LATENCY AND THROUGHPUT (SYNTHETIC)",
        panels=latency_panels,
        width=1360,
        height=900,
        columns=1,
    )

    def bp_value(step: Mapping[str, Any], key: str, stat: str) -> float | None:
        value = ((step.get("backpressure") or {}).get(key) or {}).get(stat)
        return float(value) if isinstance(value, int | float) else None

    def cp_value(step: Mapping[str, Any], section: str, stat: str) -> float | None:
        checkpoints = step.get("checkpoints") or {}
        block = checkpoints.get(section)
        if isinstance(block, Mapping):
            value = block.get(stat) if stat else None
        else:
            value = block
        return float(value) if isinstance(value, int | float) else None

    backpressure_panels: list[dict[str, Any]] = [
        {
            "title": "Source Vertex Backpressure (max across source vertices, ms/s)",
            "categories": categories,
            "series": [
                BarSeries(
                    "max backpressured ms/s",
                    tuple(
                        bp_value(step, "source_backpressured_ms_per_second", "max")
                        for step in step_results
                    ),
                    (220, 38, 38),
                )
            ],
            "y_label": "MS/S",
            "y_max": 1000.0,
            "reference_line": (500.0, "SATURATION THRESHOLD 500"),
        },
        {
            "title": "Operator Vertex Busy and Idle Time (ms/s)",
            "categories": categories,
            "series": [
                BarSeries(
                    "busy mean ms/s",
                    tuple(
                        bp_value(step, "operator_busy_ms_per_second", "mean")
                        for step in step_results
                    ),
                    (37, 99, 235),
                ),
                BarSeries(
                    "idle mean ms/s",
                    tuple(
                        bp_value(step, "operator_idle_ms_per_second", "mean")
                        for step in step_results
                    ),
                    (148, 163, 184),
                ),
            ],
            "y_label": "MS/S",
            "y_max": 1000.0,
        },
        {
            "title": "Checkpoint End-to-End Duration (ms)",
            "categories": categories,
            "series": [
                BarSeries(
                    "p50 duration ms",
                    tuple(cp_value(step, "duration_ms", "p50") for step in step_results),
                    (5, 150, 105),
                ),
                BarSeries(
                    "p95 duration ms",
                    tuple(cp_value(step, "duration_ms", "p95") for step in step_results),
                    (217, 119, 6),
                ),
                BarSeries(
                    "max duration ms",
                    tuple(cp_value(step, "duration_ms", "max") for step in step_results),
                    (220, 38, 38),
                ),
            ],
            "y_label": "MS",
        },
        {
            "title": "Checkpoint State Size and Persisted Data (bytes)",
            "categories": categories,
            "series": [
                BarSeries(
                    "last state_size bytes",
                    tuple(cp_value(step, "last_state_size_bytes", "") for step in step_results),
                    (37, 99, 235),
                ),
                BarSeries(
                    "last persisted_data bytes",
                    tuple(cp_value(step, "last_persisted_bytes", "") for step in step_results),
                    (124, 58, 237),
                ),
            ],
            "y_label": "BYTES",
            "subtitle": "HEAP HashMapStateBackend + OPERATOR ListState (NOT ROCKSDB)",
        },
    ]
    render_bar_figure(
        assets_dir / "streaming_backpressure_checkpoint.png",
        title="METERPROOF STREAMING BENCH - BACKPRESSURE AND CHECKPOINT STATE (SYNTHETIC)",
        panels=backpressure_panels,
        width=1440,
        height=1120,
        columns=2,
    )


def build_report(
    *,
    args: argparse.Namespace,
    specs: Sequence[StepSpec],
    step_results: Sequence[Mapping[str, Any]],
    preflight_info: Mapping[str, Any],
    jar_path: Path,
    work_root: Path,
    started_epoch: float,
    started_mono: float,
) -> dict[str, Any]:
    completed = [step for step in step_results if step["outcome"] == "COMPLETED"]
    timeouts = [step for step in step_results if step["outcome"] == "SATURATED_TIMEOUT"]
    peak_drain = max(
        (
            step["throughput"]["drain_events_per_sec"]
            for step in step_results
            if isinstance(step["throughput"].get("drain_events_per_sec"), int | float)
        ),
        default=None,
    )
    peak_job = max(
        (
            step["throughput"]["job_events_per_sec"]
            for step in step_results
            if isinstance(step["throughput"].get("job_events_per_sec"), int | float)
        ),
        default=None,
    )
    report = {
        "schema_version": "meterproof.streaming_bench.v1",
        "origin": "SYNTHETIC",
        "seed": args.seed,
        "executed_from_git_head": _git_head(),
        "environment": collect_environment(jar_path),
        "workload": {
            "steps": [
                {
                    "step_id": spec.step_id,
                    "n_events": spec.n_events,
                    "distinct_keys": spec.distinct_keys,
                    "insert_rate_per_sec": spec.insert_rate_per_sec,
                    "timeout_seconds": spec.timeout_seconds,
                    "purpose": spec.purpose,
                }
                for spec in specs
            ],
            "event_template": (
                "SYNTHETIC APP REQUEST_INTENT canonical source_receipt.v1 payload; "
                "100-row SQL transactions mirroring durable ingestion write path; "
                "outbox_events.created_at explicit clock_timestamp()"
            ),
            "origin_tag": "SYNTHETIC",
        },
        "preflight": dict(preflight_info),
        "timeline": {
            "started_epoch": round(started_epoch, 3),
            "started_utc": datetime.fromtimestamp(started_epoch, tz=UTC).isoformat(),
            "ended_epoch": round(time.time(), 3),
            "ended_utc": utc_now_iso(),
            "total_wall_seconds": round(time.monotonic() - started_mono, 3),
        },
        "steps": list(step_results),
        "summary": {
            "step_count": len(step_results),
            "completed_steps": [step["step_id"] for step in completed],
            "timed_out_steps": [step["step_id"] for step in timeouts],
            "saturated_timeout_outcome_steps": [step["step_id"] for step in timeouts],
            "saturation_rule_triggered_steps": [
                step["step_id"] for step in step_results if step.get("saturation_rule_triggered")
            ],
            "peak_sink_drain_throughput_events_per_sec": peak_drain,
            "peak_job_throughput_events_per_sec": peak_job,
            "total_events_expected": sum(int(step["n_events"]) for step in step_results),
            "total_events_admitted": sum(
                int(step["throughput"]["admitted_count"]) for step in step_results
            ),
            "state_backend": "heap HashMapStateBackend + operator ListState (not RocksDB)",
        },
        "cardinality_comparison": build_cardinality_comparison(step_results),
        "charts": [
            {
                "file": "streaming_latency_throughput.png",
                "description": "Measured latency percentiles and throughput per step (SYNTHETIC).",
            },
            {
                "file": "streaming_backpressure_checkpoint.png",
                "description": (
                    "Measured Flink vertex backpressure/busy/idle and checkpoint duration/state "
                    "size per step (SYNTHETIC)."
                ),
            },
        ],
        "promql_caption": (
            "Per-step PromQL query_range sidecars use the same expressions as Grafana panels; "
            "images are plotted from PromQL data, not Grafana screenshots."
        ),
        "limitations": [
            "Single-host local Docker run; numbers are not production or cross-host measurements.",
            "Small S0/S1 populations; percentiles use linear interpolation without extrapolation.",
            "Flink CandidateJob is a finite sealed replay; each step is a fresh sealed execution.",
            "State backend is heap HashMapStateBackend with operator ListState, not RocksDB.",
            (
                "raw_delivery_audit.observed_at uses the default now() transaction timestamp; "
                "created_at uses explicit clock_timestamp() on insert."
            ),
            (
                "Debezium ts_ms is sampled from the exit-step console-consumer captures; "
                "the sink does not populate raw_delivery_audit.debezium_ts_ms."
            ),
        ],
    }
    return report


def _git_head() -> str | None:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, timeout=10
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return None


def run_bench(args: argparse.Namespace) -> dict[str, Any]:
    specs = select_steps(args.steps)
    jar_path = Path(args.jar).expanduser().resolve()
    assets_dir = Path(args.assets_dir).expanduser().resolve()
    work_root = Path(args.work_dir).expanduser().resolve()
    assets_dir.mkdir(parents=True, exist_ok=True)
    work_root.mkdir(parents=True, exist_ok=True)
    (work_root / "flink-checkpoints" / "inputs").mkdir(parents=True, exist_ok=True)
    preflight_info, runtime_topology = preflight(args, specs)
    # Copy the pinned healthy candidate jar once for every fresh sealed execution.
    cp_proc = subprocess.run(
        [
            "docker",
            "cp",
            str(jar_path),
            f"{args.jobmanager_container}:/tmp/bench-candidate.jar",
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if cp_proc.returncode != 0:
        raise RuntimeError(f"docker cp jar failed: {cp_proc.stderr.strip()}")
    started_epoch = time.time()
    started_mono = time.monotonic()
    step_results: list[dict[str, Any]] = []
    for spec in specs:
        try:
            result = run_step(
                spec=spec,
                args=args,
                work_root=work_root,
                assets_dir=assets_dir,
                jar_path=jar_path,
                runtime_topology=runtime_topology,
            )
        except Exception as error:  # noqa: BLE001
            message = f"{type(error).__name__}: {error}"
            message = message.replace(str(work_root), "<work_dir>").replace(
                str(ROOT), "<repo_root>"
            )
            print(f"STEP_{spec.step_id}_FAILED {message}", flush=True)
            result = {
                "step_id": spec.step_id,
                "tenant_id": step_tenant(args.seed, spec.step_id),
                "origin": "SYNTHETIC",
                "n_events": spec.n_events,
                "distinct_keys": spec.distinct_keys,
                "insert_rate_per_sec": spec.insert_rate_per_sec,
                "timeout_cap_seconds": spec.timeout_seconds,
                "purpose": spec.purpose,
                "outcome": "FAILED",
                "error": message,
                "latency": summarize_latency([], expected_count=spec.n_events),
                "throughput": {
                    "admitted_count": 0,
                    "expected_count": spec.n_events,
                    "drain_events_per_sec": None,
                    "job_events_per_sec": None,
                },
                "backpressure": {
                    "source_backpressured_ms_per_second": summarize_values([]),
                    "operator_busy_ms_per_second": summarize_values([]),
                    "operator_idle_ms_per_second": summarize_values([]),
                    "poll_count": 0,
                },
                "checkpoints": {
                    "duration_ms": summarize_values([]),
                    "state_size_bytes": summarize_values([]),
                    "persisted_bytes": summarize_values([]),
                    "last_state_size_bytes": None,
                    "last_persisted_bytes": None,
                    "bytes_per_admitted_record": None,
                    "state_size_slope_bytes_per_admitted_record": None,
                    "rest_counts": {},
                },
                "saturation": {"saturated": False},
                "saturation_rule_triggered": False,
                "timeline": {},
                "promql_assets": [],
            }
            result["bottleneck_diagnosis"] = diagnose_bottleneck(result)
        step_results.append(result)

    render_consolidated_charts(assets_dir, step_results)
    report = build_report(
        args=args,
        specs=specs,
        step_results=step_results,
        preflight_info=preflight_info,
        jar_path=jar_path,
        work_root=work_root,
        started_epoch=started_epoch,
        started_mono=started_mono,
    )
    write_json_file(assets_dir / "streaming_load_results.json", report)
    return report


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run the SYNTHETIC stepped streaming load/backpressure/latency benchmark."
    )
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument(
        "--steps",
        default="S0,S1,S2,S3,S4,S4c",
        help="Comma-separated step IDs (S0,S1,S2,S3,S4,S4c) or 'all'.",
    )
    parser.add_argument("--dsn", default=os.getenv("METERPROOF_P5_DATABASE_URL", DEFAULT_DSN))
    parser.add_argument("--jar", default=os.getenv("METERPROOF_BENCH_JAR", ""))
    parser.add_argument(
        "--work-dir",
        default=os.getenv("METERPROOF_BENCH_WORK_DIR")
        or str(Path(tempfile.gettempdir()) / "meterproof-streaming-bench"),
    )
    parser.add_argument("--assets-dir", default=str(ROOT / "docs" / "benchmarks" / "assets"))
    parser.add_argument(
        "--flink-url", default=os.getenv("METERPROOF_FLINK_URL", "http://127.0.0.1:8081")
    )
    parser.add_argument(
        "--prometheus-url",
        default=os.getenv("METERPROOF_PROMETHEUS_URL", "http://127.0.0.1:9090"),
    )
    parser.add_argument(
        "--grafana-url", default=os.getenv("METERPROOF_GRAFANA_URL", "http://127.0.0.1:3000")
    )
    parser.add_argument(
        "--grafana-user",
        default=os.getenv("METERPROOF_GRAFANA_ADMIN_USER", "meterproof_local"),
    )
    parser.add_argument(
        "--grafana-password",
        default=os.getenv("METERPROOF_GRAFANA_ADMIN_PASSWORD", "local_ephemeral_only"),
    )
    parser.add_argument(
        "--connect-url", default=os.getenv("METERPROOF_CONNECT_URL", "http://127.0.0.1:8083")
    )
    parser.add_argument("--connector", default=os.getenv("METERPROOF_P5_CONNECTOR", CONNECTOR))
    parser.add_argument("--slot", default=os.getenv("METERPROOF_P5_SLOT", SLOT_NAME))
    parser.add_argument(
        "--kafka-container", default=os.getenv("METERPROOF_KAFKA_CONTAINER", "meterproof-kafka-1")
    )
    parser.add_argument(
        "--jobmanager-container",
        default=os.getenv("METERPROOF_FLINK_JM_CONTAINER", "meterproof-flink-jobmanager-1"),
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    if not args.jar:
        parser.error("--jar or METERPROOF_BENCH_JAR is required")
    try:
        report = run_bench(args)
    except Exception as error:  # noqa: BLE001
        print(f"STREAMING_BENCH_FAILED {type(error).__name__}: {error}", flush=True)
        return 2
    summary = report["summary"]
    print(
        json.dumps(
            {
                "status": "completed",
                "assets": sorted(
                    path.name
                    for path in (Path(args.assets_dir).expanduser().resolve()).glob("streaming_*")
                ),
                "outcomes": {step["step_id"]: step["outcome"] for step in report["steps"]},
                "peak_drain_events_per_sec": summary["peak_sink_drain_throughput_events_per_sec"],
                "peak_job_events_per_sec": summary["peak_job_throughput_events_per_sec"],
                "total_wall_seconds": report["timeline"]["total_wall_seconds"],
            },
            indent=2,
        ),
        flush=True,
    )
    failed = [step for step in report["steps"] if step["outcome"] == "FAILED"]
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
