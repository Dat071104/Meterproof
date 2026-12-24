"""Offline unit tests for the SYNTHETIC streaming load benchmark helpers and charts."""

from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Any

import jsonschema  # type: ignore[import-untyped]
import pytest

from services.ingestion_api.contracts import canonical_payload_sha256
from tools.bench.png_charts import (
    BarSeries,
    LineSeries,
    render_bar_figure,
    render_step_panel_png,
)
from tools.bench.streaming_load_bench import (
    PANEL_SPECS,
    STEP_BY_ID,
    STEPS,
    compute_lag_from_bounds,
    detect_saturation,
    format_series_label,
    linear_percentile,
    merge_checkpoint_history,
    parse_flink_vertex_metrics,
    parse_prometheus_matrix,
    step_tenant,
    summarize_checkpoints,
    synthetic_receipt,
)

ROOT = Path(__file__).resolve().parents[2]


def test_step_budgets_touch_all_required_steps_and_cardinality_isolation() -> None:
    ids = [step.step_id for step in STEPS]
    assert ids == ["S0", "S1", "S2", "S3", "S4", "S4c"]
    assert STEP_BY_ID["S0"].n_events == 10
    assert STEP_BY_ID["S1"].n_events == 50
    assert STEP_BY_ID["S2"].n_events == 200
    assert STEP_BY_ID["S3"].n_events == 800
    assert STEP_BY_ID["S4"].n_events == 2000
    assert STEP_BY_ID["S4c"].n_events == 2000
    assert STEP_BY_ID["S4"].distinct_keys == 2000
    assert STEP_BY_ID["S4c"].distinct_keys == 20
    assert STEP_BY_ID["S4"].distinct_keys == STEP_BY_ID["S4c"].distinct_keys * 100
    assert STEP_BY_ID["S4"].timeout_seconds == 480
    assert STEP_BY_ID["S4c"].timeout_seconds == 480
    assert STEP_BY_ID["S3"].insert_rate_per_sec == 200.0
    assert STEP_BY_ID["S4"].insert_rate_per_sec == 500.0
    assert STEP_BY_ID["S4c"].insert_rate_per_sec == 500.0
    assert all(step.timeout_seconds > 0 for step in STEPS)
    # Offline guard that tenant naming keeps the requested bench-<seed>-s<i> prefix.
    assert step_tenant(99, "S4c") == "bench-99-s4c"


def test_linear_percentiles_and_latency_summary() -> None:
    values = [float(i) for i in range(1, 11)]
    sorted_values = sorted(values)
    assert linear_percentile(sorted_values, 0.50) == pytest.approx(5.5)
    assert linear_percentile(sorted_values, 0.95) == pytest.approx(9.55)
    assert linear_percentile(sorted_values, 0.99) == pytest.approx(9.91)
    assert linear_percentile([4.2], 0.99) == pytest.approx(4.2)
    with pytest.raises(ValueError, match="empty"):
        linear_percentile([], 0.5)

    from tools.bench.streaming_load_bench import summarize_latency

    summary = summarize_latency(values, expected_count=12, not_admitted_count=2)
    assert summary["sample_count"] == 10
    assert summary["expected_count"] == 12
    assert summary["not_admitted_count"] == 2
    assert summary["partial"] is True
    assert summary["p50_ms"] == pytest.approx(5.5)
    assert summary["p95_ms"] == pytest.approx(9.55)
    assert summary["p99_ms"] == pytest.approx(9.91)
    assert summary["min_ms"] == 1.0
    assert summary["max_ms"] == 10.0
    assert summary["estimator"] == "linear_interpolation_type7"

    empty = summarize_latency([], expected_count=5, not_admitted_count=5)
    assert empty["sample_count"] == 0
    assert empty["p50_ms"] is None
    assert empty["p95_ms"] is None
    assert empty["p99_ms"] is None
    assert empty["partial"] is True


def test_bounds_based_lag_math_and_unavailable_broker_offsets() -> None:
    bounds = [
        {"topic": "t.app", "partition": 0, "start": 100, "end": 110},
        {"topic": "t.app", "partition": 1, "start": 40, "end": 50},
    ]
    admitted = {("t.app", 0): 104, ("t.app", 1): 43}
    broker = {("t.app", 0): 110, ("t.app", 1): 50}
    lag = compute_lag_from_bounds(bounds, admitted, broker)
    assert lag["total_cut_remaining_lag"] == (110 - 105) + (50 - 44)
    assert lag["total_broker_offset_lag"] == 11
    assert lag["broker_lag_complete"] is True
    assert lag["partitions"][0]["next_expected_offset"] == 105
    assert lag["partitions"][1]["broker_offset_lag"] == 6

    # No admitted event in a partition: next expected is the declared bound start.
    no_admitted = compute_lag_from_bounds(bounds, {}, broker)
    assert no_admitted["partitions"][0]["next_expected_offset"] == 100
    assert no_admitted["total_broker_offset_lag"] == 20

    # Admitted past bound clamps lag to zero, never negative.
    overshoot = compute_lag_from_bounds(bounds, {("t.app", 0): 115, ("t.app", 1): 60}, broker)
    assert overshoot["total_cut_remaining_lag"] == 0
    assert overshoot["total_broker_offset_lag"] == 0

    # Missing broker partition is reported unavailable instead of synthesized as zero.
    partial = compute_lag_from_bounds(bounds, admitted, {("t.app", 0): 110})
    assert partial["total_broker_offset_lag"] is None
    assert partial["broker_lag_complete"] is False
    assert partial["partitions"][1]["broker_offset_lag"] is None
    assert partial["total_cut_remaining_lag"] == 11


def _poll(
    elapsed: float,
    *,
    backpressure: float | None = 600.0,
    lag: float | None = 100.0,
) -> dict[str, Any]:
    return {
        "elapsed_seconds": elapsed,
        "source_backpressured_ms_per_second": backpressure,
        "lag_events": lag,
    }


def test_saturation_detector_requires_three_high_polls_and_lag_non_decreasing_30s() -> None:
    polls = [_poll(float(t)) for t in range(0, 42, 2)]
    result = detect_saturation(polls)
    assert result["saturated"] is True
    assert result["detected_at_elapsed_seconds"] == pytest.approx(30.0)
    assert result["consecutive_high_polls"] >= 3
    assert result["consecutive_polls_required"] == 3
    assert result["lag_non_decreasing_over_window"] is True

    # Lag dropping over the 30-second window does not meet the saturation rule.
    dropping = [_poll(float(t), lag=100.0 - (t / 2.0)) for t in range(0, 42, 2)]
    drop_result = detect_saturation(dropping)
    assert drop_result["saturated"] is False
    assert drop_result["lag_non_decreasing_over_window"] is None

    # Three consecutive high polls broken by one <= threshold poll resets the streak.
    short_highs = [
        _poll(0.0, backpressure=600.0, lag=100.0),
        _poll(2.0, backpressure=600.0, lag=100.0),
        _poll(4.0, backpressure=500.0, lag=100.0),
        _poll(6.0, backpressure=600.0, lag=100.0),
        _poll(8.0, backpressure=600.0, lag=100.0),
    ]
    assert detect_saturation(short_highs)["saturated"] is False

    # Fewer than 30 seconds of observation cannot satisfy the lag window.
    short_window = [_poll(float(t)) for t in range(0, 30, 2)]
    assert detect_saturation(short_window)["saturated"] is False

    # Missing source backpressure breaks the streak; threshold is strictly > 500.
    missing_metric = [_poll(float(t), backpressure=None) for t in range(0, 42, 2)]
    assert detect_saturation(missing_metric)["saturated"] is False
    equal_threshold = [_poll(float(t), backpressure=500.0) for t in range(0, 42, 2)]
    assert detect_saturation(equal_threshold)["saturated"] is False

    # Increasing lag also counts as non-decreasing.
    rising = [_poll(float(t), lag=100.0 + t) for t in range(0, 42, 2)]
    assert detect_saturation(rising)["saturated"] is True


def test_synthetic_receipt_matches_frozen_source_receipt_v1_schema() -> None:
    schema = json.loads(
        (ROOT / "contracts/jsonschema/source_receipt.v1.schema.json").read_text(encoding="utf-8")
    )
    validator = jsonschema.Draft202012Validator(schema)
    for index in range(5):
        receipt = synthetic_receipt("bench-20261224-s0", index, 10)
        validator.validate(receipt)
        assert receipt["origin"] == "SYNTHETIC"
        assert receipt["source_kind"] == "APP"
        assert receipt["outcome"] == "REQUEST_INTENT"
        assert len(canonical_payload_sha256(receipt)) == 64

    # 100x cardinality isolation: 2000 events over 20 keys -> 20 unique logical ids.
    logical_ids = {
        synthetic_receipt("bench-20261224-s4c", index, 20)["logical_request_id"]
        for index in range(2000)
    }
    assert len(logical_ids) == 20
    distinct_receipts = {
        synthetic_receipt("bench-20261224-s4c", index, 20)["source_receipt_id"]
        for index in range(2000)
    }
    assert len(distinct_receipts) == 2000


def test_vertex_metrics_parse_averages_and_omits_missing_values() -> None:
    parsed = parse_flink_vertex_metrics(
        [
            {
                "metrics": {
                    "backPressuredTimeMsPerSecond": {"value": "400"},
                    "busyTimeMsPerSecond": {"value": "1000"},
                    "idleTimeMsPerSecond": {"value": "0"},
                }
            },
            {
                "metrics": {
                    "backPressuredTimeMsPerSecond": {"value": "600"},
                    "busyTimeMsPerSecond": {"value": "not-a-number"},
                }
            },
        ]
    )
    assert parsed["backPressuredTimeMsPerSecond"] == pytest.approx(500.0)
    assert parsed["busyTimeMsPerSecond"] == pytest.approx(1000.0)
    assert parsed["idleTimeMsPerSecond"] == pytest.approx(0.0)
    split = parse_flink_vertex_metrics(
        [
            {
                "metrics": {
                    "hardBackPressuredTimeMsPerSecond": "700",
                    "softBackPressuredTimeMsPerSecond": "200",
                    "busyTimeMsPerSecond": "100",
                    "idleTimeMsPerSecond": "200",
                }
            }
        ]
    )
    assert split["backPressuredTimeMsPerSecond"] == pytest.approx(900.0)
    assert split["busyTimeMsPerSecond"] == pytest.approx(100.0)
    aggregate = parse_flink_vertex_metrics(
        [
            {"id": "hardBackPressuredTimeMsPerSecond", "avg": 600.0, "max": 800.0},
            {"id": "softBackPressuredTimeMsPerSecond", "avg": "100.0", "max": 200.0},
            {"id": "busyTimeMsPerSecond", "avg": "NaN", "max": "NaN"},
            {"id": "idleTimeMsPerSecond", "avg": 0.0, "max": 0.0},
        ]
    )
    assert aggregate["backPressuredTimeMsPerSecond"] == pytest.approx(700.0)
    assert "busyTimeMsPerSecond" not in aggregate
    assert aggregate["idleTimeMsPerSecond"] == pytest.approx(0.0)
    assert (
        parse_flink_vertex_metrics([{"metrics": {"busyTimeMsPerSecond": {"value": "NaN"}}}]) == {}
    )
    assert parse_flink_vertex_metrics({"unexpected": "shape"}) == {}


def test_checkpoint_history_union_slope_and_bytes_per_admitted_record() -> None:
    accumulator: dict[int, dict[str, Any]] = {}
    merge_checkpoint_history(
        accumulator,
        {
            "history": [
                {
                    "id": 1,
                    "status": "IN_PROGRESS",
                    "state_size": None,
                    "end_to_end_duration": None,
                }
            ]
        },
    )
    merge_checkpoint_history(
        accumulator,
        {
            "history": [
                {
                    "id": 1,
                    "status": "COMPLETED",
                    "state_size": 1000,
                    "persisted_data": 800,
                    "end_to_end_duration": 10.0,
                },
                {
                    "id": 2,
                    "status": "COMPLETED",
                    "state_size": 2000,
                    "persisted_data": 1600,
                    "end_to_end_duration": 20.0,
                },
            ],
            "latest": {"completed": {"id": 2, "status": "COMPLETED", "state_size": 2000}},
        },
    )
    assert sorted(accumulator) == [1, 2]
    assert accumulator[1]["status"] == "COMPLETED"
    polls = [
        {
            "elapsed_seconds": 2.0,
            "latest_completed_checkpoint_id": 1,
            "latest_completed_state_size_bytes": 1000,
            "admitted_count": 10,
        },
        {
            "elapsed_seconds": 4.0,
            "latest_completed_checkpoint_id": 2,
            "latest_completed_state_size_bytes": 2000,
            "admitted_count": 20,
        },
    ]
    summary = summarize_checkpoints(
        accumulator, polls, admitted_count=20, rest_counts={"completed": 2}
    )
    assert summary["observed_completed_rows"] == 2
    assert summary["duration_ms"]["p50"] == pytest.approx(15.0)
    assert summary["state_size_bytes"]["max"] == 2000.0
    assert summary["persisted_bytes"]["max"] == 1600.0
    assert summary["last_state_size_bytes"] == 2000
    assert summary["bytes_per_admitted_record"] == pytest.approx(100.0)
    assert summary["state_size_slope_bytes_per_admitted_record"] == pytest.approx(100.0)
    assert summary["state_size_slope_samples"] == 2


def test_prometheus_matrix_parse_and_series_label() -> None:
    response = {
        "status": "success",
        "data": {
            "resultType": "matrix",
            "result": [
                {
                    "metric": {"job_id": "abcdef0123456789", "vertex_id": "v-op"},
                    "values": [
                        [1700000000.0, "1000"],
                        [1700000002.0, "950.5"],
                        [1700000004.0, "NaN"],
                    ],
                }
            ],
        },
    }
    parsed = parse_prometheus_matrix(response)
    assert len(parsed) == 1
    assert parsed[0]["labels"]["vertex_id"] == "v-op"
    assert parsed[0]["points"] == [(1700000000.0, 1000.0), (1700000002.0, 950.5)]
    assert parse_prometheus_matrix({"status": "error"}) == []
    assert format_series_label("m", {"vertex_id": "v-op", "job_id": "x"}) == "V v-op"
    assert (
        format_series_label("m", {"topic": "meterproof.app.events.v1", "partition": "1"})
        == "meterproof.app.events.v1:1"
    )
    assert format_series_label("m", {"slot_name": "s"}) == "SLOT s"


def _png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    assert data[12:16] == b"IHDR"
    width, height = struct.unpack(">II", data[16:24])
    return int(width), int(height)


def test_pure_python_png_charts_render_valid_images(tmp_path: Path) -> None:
    bar_path = tmp_path / "bars.png"
    render_bar_figure(
        bar_path,
        title="TEST BAR CHART",
        panels=[
            {
                "title": "Panel A",
                "categories": ["S0", "S1*"],
                "series": [
                    BarSeries("p50", (10.0, 200.0)),
                    BarSeries("p95", (20.0, None)),
                ],
                "y_label": "MS",
                "reference_line": (500.0, "THRESHOLD 500"),
            }
        ],
        width=640,
        height=360,
    )
    assert _png_size(bar_path) == (640, 360)
    assert bar_path.stat().st_size > 1000

    line_path = tmp_path / "line.png"
    render_step_panel_png(
        line_path,
        step_id="S0",
        panel_name="vertex_backpressure",
        series=[
            LineSeries(
                label="V op",
                points=((0.0, 10.0), (2.0, 500.0), (4.0, 900.0)),
            )
        ],
        y_label="MS/S",
    )
    assert _png_size(line_path) == (1100, 520)
    assert line_path.stat().st_size > 1000


def test_streaming_dashboard_json_has_expected_panels_and_expressions() -> None:
    dashboard = json.loads(
        (ROOT / "infra/observability/grafana/dashboards/meterproof_streaming_bench.json").read_text(
            encoding="utf-8"
        )
    )
    assert dashboard["uid"] == "meterproof-streaming-bench"
    assert len(dashboard["panels"]) >= 5
    exprs = {
        target["expr"]
        for panel in dashboard["panels"]
        for target in panel.get("targets", [])
        if isinstance(target, dict)
    }
    assert "meterproof_flink_vertex_backpressured_ms_per_second" in exprs
    assert "meterproof_flink_vertex_busy_ms_per_second" in exprs
    assert "meterproof_flink_vertex_idle_ms_per_second" in exprs
    assert "meterproof_flink_checkpoint_state_size_bytes" in exprs
    assert "meterproof_flink_checkpoint_persisted_bytes" in exprs
    assert len(PANEL_SPECS) == 5
    for panel in dashboard["panels"]:
        for target in panel.get("targets", []):
            assert target["datasource"]["uid"] == "meterproof-prometheus"
