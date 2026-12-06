"""Unit tests for P6.2 structured JSON logging, Prometheus text exporter, and percentile guards."""

from __future__ import annotations

import asyncio
import json
import logging
from io import StringIO
from pathlib import Path

import httpx
import pytest

from core.observability.logging import (
    JsonLogFormatter,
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
from services.verification_api.app import create_app as create_verification_app
from tools.meterproof.p6_exporter import (
    parse_kafka_consumer_group_output,
    parse_kafka_offsets_output,
    render_exporter_text,
)
from tools.meterproof.p6_load import summarize_population


def test_json_log_formatter_redacts_secrets_and_drops_forbidden_keys() -> None:
    stream = StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonLogFormatter(service="verification_api"))
    log = logging.getLogger("test.p6.json.safe")
    log.handlers = [handler]
    log.setLevel(logging.INFO)
    log.propagate = False

    log.info(
        "receipt processed Bearer supersecrettoken sk-or-v1-abcdefgh123456",
        extra={
            "tenant_id": "demo-tenant",
            "source_receipt_id": "rcpt-1",
            "source_manifest_sha256": "a" * 64,
            "prompt": "SECRET PROMPT MUST BE DROPPED",
            "invoice_line_id": "line-secret-1",
            "raw_payload": {"messages": ["secret"]},
        },
    )
    line = stream.getvalue().strip()
    parsed = json.loads(line)
    assert parsed["tenant_id"] == "demo-tenant"
    assert parsed["source_receipt_id"] == "rcpt-1"
    assert "sk-or-v1-abcdefgh123456" not in line
    assert "supersecrettoken" not in line
    assert "SECRET PROMPT MUST BE DROPPED" not in line
    assert "line-secret-1" not in line
    assert contains_sensitive_log_content(line) == []

    # F01: raw path fields are dropped and unallowlisted route strings coerce to "unmatched"
    stream.seek(0)
    stream.truncate(0)
    log.info(
        "raw path guard",
        extra={"path": "/secret/raw-canary", "route": "/secret/raw-route-canary"},
    )
    route_line = stream.getvalue().strip()
    route_parsed = json.loads(route_line)
    assert "path" not in route_parsed
    assert "raw-canary" not in route_line
    assert "raw-route-canary" not in route_line
    assert route_parsed["route"] == "unmatched"


def test_sensitive_log_detector_negative_control() -> None:
    bad_line = json.dumps({"message": "leaked sk-or-v1-1234567890", "prompt": "secret"})
    violations = contains_sensitive_log_content(bad_line)
    assert any(v.startswith("sensitive_pattern:") for v in violations)
    assert "forbidden_key:prompt" in violations
    assert "<REDACTED>" in redact_sensitive_text("password=hunter2")


def test_prometheus_text_renderer_and_forbidden_labels() -> None:
    text = render_prometheus_text(
        [
            PrometheusMetricFamily(
                "meterproof_test_counter_total",
                "counter",
                "Test counter help.",
                [MetricSample("meterproof_test_counter_total", {"service": 'ver"1'}, 3)],
            )
        ]
    )
    assert "# HELP meterproof_test_counter_total Test counter help." in text
    assert "# TYPE meterproof_test_counter_total counter" in text
    assert 'meterproof_test_counter_total{service="ver\\"1"} 3' in text

    with pytest.raises(ValueError, match="forbidden high-cardinality"):
        render_prometheus_text(
            [
                PrometheusMetricFamily(
                    "bad_metric",
                    "gauge",
                    "Bad",
                    [MetricSample("bad_metric", {"source_receipt_id": "r1"}, 1)],
                )
            ]
        )


def test_api_metrics_collector_and_public_endpoint_absence() -> None:
    app = create_verification_app()
    paths = {getattr(r, "path", "") for r in app.routes}
    assert "/metrics" not in paths

    collector = ApiMetricsCollector(service="verification_api")
    collector.observe(method="GET", route="/v1/reports", status_code=200, duration_seconds=0.012)
    collector.observe(method="GET", route="/v1/reports", status_code=429, duration_seconds=0.002)
    collector.observe(method="GET", route="/v1/reports", status_code=503, duration_seconds=0.05)
    rendered = collector.render_prometheus()
    assert 'meterproof_api_5xx_total{service="verification_api"} 1' in rendered
    assert 'meterproof_api_429_total{service="verification_api"} 1' in rendered
    assert 'meterproof_api_request_duration_seconds_count{service="verification_api"} 3' in rendered


def test_stale_publication_conflict_counter_and_exporter_unavailable_flags(tmp_path: Path) -> None:
    state_file = tmp_path / "conflicts.json"
    assert read_stale_publication_conflicts(state_file) == 0
    assert record_stale_publication_conflict(scope="P3-F1", state_file=state_file) == 1
    assert record_stale_publication_conflict(scope="P3-F1", state_file=state_file) == 2
    assert read_stale_publication_conflicts(state_file) == 2

    text = render_exporter_text(
        conflict_state_file=state_file,
        connect_url="http://127.0.0.1:59999",
        flink_url="http://127.0.0.1:59998",
    )
    assert "meterproof_report_version_conflicts_total 2" in text
    assert "meterproof_sink_jdbc_internal_retries_applicable 0" in text
    assert 'meterproof_connect_available{connector="meterproof-outbox-connector"} 0' in text
    assert "meterproof_flink_available 0" in text
    assert (
        'meterproof_source_unavailable{component="connect",target="meterproof-outbox-connector"} 1'
        in text
    )


def test_kafka_parser_keeps_missing_lag_as_none_not_zero() -> None:
    offsets = parse_kafka_offsets_output("meterproof.outbox.APP:0:12\nmeterproof.outbox.APP:1:7\n")
    assert offsets == [("meterproof.outbox.APP", 0, 12), ("meterproof.outbox.APP", 1, 7)]

    raw_group = (
        "GROUP TOPIC PARTITION CURRENT-OFFSET LOG-END-OFFSET LAG\n"
        "g1 meterproof.outbox.APP 0 10 15 5\n"
        "g1 meterproof.outbox.APP 1 - 7 -\n"
    )
    parsed = parse_kafka_consumer_group_output(raw_group)
    assert parsed[0]["lag"] == 5
    assert parsed[1]["lag"] is None


def test_load_percentile_guard_n_lt_20_vs_n_ge_20() -> None:
    small = summarize_population(
        [10.0, 20.0, 30.0], member_ids=["a", "b", "c"], denominator="n=3", clock_basis="mono"
    )
    assert small["p50_ms"].startswith("NOT_MEASURED")
    assert small["p95_ms"].startswith("NOT_MEASURED")

    large = summarize_population(
        [float(i) for i in range(1, 25)],
        member_ids=[f"id-{i}" for i in range(24)],
        denominator="n=24",
        clock_basis="mono",
    )
    assert isinstance(large["p50_ms"], float)
    assert isinstance(large["p95_ms"], float)
    assert large["p50_ms"] == pytest.approx(12.5)
    assert large["p95_ms"] > large["p50_ms"]


def test_api_metrics_collector_bounds_10000_adversarial_paths_and_blocks_canary() -> None:
    collector = ApiMetricsCollector(service="verification_api")
    canary = "SENSITIVE_PATH_CANARY_TOKEN_987654"
    for i in range(10_000):
        collector.observe(
            method="GET",
            route=f"/v1/reports/adversarial-{i}",
            status_code=404,
            duration_seconds=0.001,
        )
    collector.observe(
        method="GET",
        route=f"/v1/reports/{canary}",
        status_code=429,
        duration_seconds=0.001,
    )
    snap = collector.snapshot()
    assert len(snap["requests_total"]) <= 5
    rendered = collector.render_prometheus()
    assert canary not in rendered
    assert "adversarial-9999" not in rendered
    assert 'route="unmatched"' in rendered


def test_api_apps_bound_route_labels_and_logs_on_rejected_and_429_canary_requests(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from services.ingestion_api.app import create_app as create_ingestion_app

    monkeypatch.setenv("METERPROOF_PUBLIC_DEMO_TENANT", "")
    monkeypatch.setenv("METERPROOF_VERIFICATION_RATE_LIMIT_REQUESTS", "2")
    monkeypatch.setenv("METERPROOF_VERIFICATION_RATE_LIMIT_WINDOW_SECONDS", "60")
    monkeypatch.setenv("METERPROOF_INGESTION_RATE_LIMIT_REQUESTS", "2")
    monkeypatch.setenv("METERPROOF_INGESTION_RATE_LIMIT_WINDOW_SECONDS", "60")

    stream = StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonLogFormatter(service="test_api"))
    for mod_name in ("services.verification_api.app", "services.ingestion_api.app"):
        lg = logging.getLogger(mod_name)
        lg.handlers = [handler]
        lg.setLevel(logging.INFO)
        lg.propagate = False

    v_app = create_verification_app()
    i_app = create_ingestion_app()
    canary = "CANARY_SECRET_PATH_XYZ_9911"

    async def _exercise() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=v_app), base_url="http://verify.local"
        ) as vcli:
            # 1) Unmatched 404 (1st unauth request)
            r404 = await vcli.get(f"/not-a-route/{canary}")
            assert r404.status_code == 404
            # 2) Rejected 405 (before rate limiter)
            r405 = await vcli.post(f"/v1/reports/{canary}")
            assert r405.status_code == 405
            # 3) Matched template 404 (2nd unauth request), then 429 rate limit (3rd)
            r_match = await vcli.get(f"/v1/reports/{canary}")
            assert r_match.status_code == 404
            r429 = await vcli.get(f"/v1/reports/{canary}")
            assert r429.status_code == 429
            # 4) Oversized path -> 413
            r413 = await vcli.get(f"/v1/reports/{canary}/" + ("a" * 20000))
            assert r413.status_code == 413

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=i_app), base_url="http://ingest.local"
        ) as icli:
            r_unmatched = await icli.get(f"/unknown/{canary}")
            assert r_unmatched.status_code == 404
            r_unauth = await icli.get(f"/v1/source-receipts/{canary}")
            assert r_unauth.status_code == 401
            r_i429 = await icli.get(f"/v1/source-receipts/{canary}")
            assert r_i429.status_code == 429

    asyncio.run(_exercise())

    v_metrics_text = v_app.state.metrics.render_prometheus()
    i_metrics_text = i_app.state.metrics.render_prometheus()
    logs_text = stream.getvalue()
    assert canary not in v_metrics_text
    assert canary not in i_metrics_text
    assert canary not in logs_text
    assert 'route="/v1/reports/{report_version_id}"' in v_metrics_text
    assert 'route="unmatched"' in v_metrics_text
    assert 'route="/v1/source-receipts/{source_receipt_id}"' in i_metrics_text
    assert 'route="unmatched"' in i_metrics_text
    for line in [ln for ln in logs_text.splitlines() if ln.strip()]:
        parsed = json.loads(line)
        assert "path" not in parsed
        assert parsed.get("route") in {
            "/v1/reports/{report_version_id}",
            "/v1/source-receipts/{source_receipt_id}",
            "unmatched",
        }
