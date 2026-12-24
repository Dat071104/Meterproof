"""Unit tests for P6.2 structured JSON logging, Prometheus text exporter, and percentile guards."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import UTC, datetime
from io import StringIO
from pathlib import Path
from typing import Any, Self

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


def test_p6_trace_uses_sealed_cut_binds_p5_proof_and_handles_no_artifact_cli(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from core.observability import trace as trace_mod
    from tools.meterproof.p6_trace import main as p6_trace_main

    manifest_sha = "1" * 64
    desc_sha = "2" * 64
    h_in = "3" * 64
    h_out = "4" * 64
    pub_at = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)

    all_receipts = [
        {
            "tenant_id": "tenant-t1",
            "source_receipt_id": "r-in",
            "source_kind": "APP",
            "source_event_id": "e-in",
            "logical_request_id": "req-1",
            "provider_attempt_id": "att-1",
            "provider_generation_id": None,
            "receipt_payload_sha256": h_in,
            "outcome": "APP_OBSERVED_SUCCESS",
            "first_observed_at": datetime(2026, 12, 6, 10, 0, tzinfo=UTC),
            "outbox_status": "DONE",
            "outbox_payload_sha256": h_in,
            "invoice_import_id": None,
            "revision_number": None,
        },
        {
            "tenant_id": "tenant-t1",
            "source_receipt_id": "r-outside",
            "source_kind": "APP",
            "source_event_id": "e-outside",
            "logical_request_id": "req-2",
            "provider_attempt_id": "att-2",
            "provider_generation_id": None,
            "receipt_payload_sha256": h_out,
            "outcome": "APP_OBSERVED_SUCCESS",
            "first_observed_at": datetime(2026, 12, 6, 11, 0, tzinfo=UTC),
            "outbox_status": "DONE",
            "outbox_payload_sha256": h_out,
            "invoice_import_id": None,
            "revision_number": None,
        },
    ]

    class _FakeResult:
        def __init__(self, rows: list[dict[str, Any]]) -> None:
            self._rows = rows

        def fetchone(self) -> dict[str, Any] | None:
            return self._rows[0] if self._rows else None

        def fetchall(self) -> list[dict[str, Any]]:
            return list(self._rows)

    class _FakeConn:
        def __enter__(self) -> Self:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, sql_text: str, params: tuple[Any, ...] = ()) -> _FakeResult:
            if "FROM meterproof.report_versions" in sql_text:
                return _FakeResult(
                    [
                        {
                            "report_version_id": "rv-1",
                            "tenant_id": "tenant-t1",
                            "run_id": "run-1",
                            "scope": "S1",
                            "origin": "SYNTHETIC",
                            "billing_period_id": "2026-11-01_UTC",
                            "source_manifest_sha256": manifest_sha,
                            "business_verdict": "VERIFIED",
                            "published_at": pub_at,
                        }
                    ]
                )
            if "FROM meterproof.report_pointers" in sql_text:
                return _FakeResult(
                    [
                        {
                            "current_report_version_id": "rv-1",
                            "pointer_version": 1,
                            "movement_kind": "PUBLISH",
                        }
                    ]
                )
            if "FROM meterproof.pointer_movements" in sql_text:
                return _FakeResult([])
            if "FROM meterproof.replay_runs" in sql_text:
                return _FakeResult([{"state": "COMPLETED"}])
            if "FROM meterproof.source_manifests" in sql_text:
                return _FakeResult(
                    [
                        {
                            "tenant_id": "tenant-t1",
                            "run_id": "run-1",
                            "manifest_sha256": manifest_sha,
                            "app_source_snapshot_sha256": "5" * 64,
                            "app_source_cut": {
                                "receipt_ids": ["r-in"],
                                "payload_sha256_by_receipt_id": {"r-in": h_in},
                                "pinned_cut": {"cut_sha256": "6" * 64},
                            },
                            "sql_git_sha": "a" * 40,
                            "flink_git_sha": "b" * 40,
                            "flink_artifact_sha256": "7" * 64,
                            "oracle_fixture_sha256": "8" * 64,
                            "kafka_offset_vector": [],
                            "flink_completed_checkpoint_id": "1",
                            "flink_sink_commit_receipt": None,
                        }
                    ]
                )
            if "FROM meterproof.verification_decisions" in sql_text:
                return _FakeResult(
                    [
                        {
                            "comparison_status": "EQUAL",
                            "business_verdict": "VERIFIED",
                            "published_eligible": True,
                            "policy_version": "p6-v1",
                            "batch_candidate_id": "dbt-v1",
                        }
                    ]
                )
            if "FROM meterproof.batch_candidates" in sql_text:
                return _FakeResult(
                    [{"candidate_id": "dbt-v1", "sql_git_sha": "a" * 40, "output_sha256": "9" * 64}]
                )
            if "FROM meterproof_stream.sink_commit_receipts" in sql_text:
                return _FakeResult(
                    [
                        {
                            "execution_id": "exec-bound",
                            "commit_seq": 1,
                            "descriptor_sha256": desc_sha,
                            "canonical_digest": "9" * 64,
                            "case_count": 1,
                            "last_committed_offset_vector": [],
                            "covering_checkpoint_id": 1,
                            "completed_checkpoint_id": 1,
                            "flink_job_id": "job-1",
                        },
                        {
                            "execution_id": "exec-recovery",
                            "commit_seq": 2,
                            "descriptor_sha256": desc_sha,
                            "canonical_digest": "9" * 64,
                            "case_count": 1,
                            "last_committed_offset_vector": [],
                            "covering_checkpoint_id": 4,
                            "completed_checkpoint_id": 4,
                            "flink_job_id": "job-2",
                        },
                    ]
                )
            if "FROM meterproof_stream.stream_candidates" in sql_text:
                return _FakeResult(
                    [
                        {
                            "execution_id": "exec-bound",
                            "case_id": "S1",
                            "candidate_sha256": "c" * 64,
                            "applied_event_count": 1,
                            "finalized": True,
                            "finalized_watermark_ms": 9223372036854775807,
                        },
                        {
                            "execution_id": "exec-recovery",
                            "case_id": "S1",
                            "candidate_sha256": "c" * 64,
                            "applied_event_count": 1,
                            "finalized": True,
                            "finalized_watermark_ms": 9223372036854775807,
                        },
                    ]
                )
            if "FROM meterproof.source_receipts sr" in sql_text:
                if "sr.source_receipt_id = ANY" in sql_text:
                    wanted = set(params[1])
                    return _FakeResult(
                        [r for r in all_receipts if r["source_receipt_id"] in wanted]
                    )
                return _FakeResult(all_receipts)
            if "FROM meterproof_stream.raw_delivery_audit" in sql_text:
                return _FakeResult(
                    [
                        {
                            "audit_id": 1,
                            "execution_id": "exec-bound",
                            "read_attempt_id": "att-1",
                            "topic": "meterproof.app.events.v1",
                            "partition": 0,
                            "kafka_offset": 0,
                            "source_kind": "APP",
                            "source_event_id": "e-in",
                            "source_receipt_id": "r-in",
                            "payload_sha256": h_in,
                            "debezium_op": "c",
                            "debezium_snapshot": "false",
                            "debezium_lsn": 100,
                            "debezium_tx_id": 10,
                            "debezium_ts_ms": 1700000000000,
                            "in_scope": True,
                            "disposition": "ADMITTED",
                        },
                        {
                            "audit_id": 2,
                            "execution_id": "exec-bound",
                            "read_attempt_id": "att-2",
                            "topic": "meterproof.app.events.v1",
                            "partition": 0,
                            "kafka_offset": 0,
                            "source_kind": "APP",
                            "source_event_id": "e-in",
                            "source_receipt_id": "r-in",
                            "payload_sha256": h_in,
                            "debezium_op": "c",
                            "debezium_snapshot": "false",
                            "debezium_lsn": 100,
                            "debezium_tx_id": 10,
                            "debezium_ts_ms": 1700000000000,
                            "in_scope": True,
                            "disposition": "DUPLICATE_DELIVERY",
                        },
                        {
                            "audit_id": 3,
                            "execution_id": "exec-recovery",
                            "read_attempt_id": "att-3",
                            "topic": "meterproof.app.events.v1",
                            "partition": 0,
                            "kafka_offset": 0,
                            "source_kind": "APP",
                            "source_event_id": "e-in",
                            "source_receipt_id": "r-in",
                            "payload_sha256": h_in,
                            "debezium_op": "c",
                            "debezium_snapshot": "false",
                            "debezium_lsn": 100,
                            "debezium_tx_id": 10,
                            "debezium_ts_ms": 1700000000000,
                            "in_scope": True,
                            "disposition": "ADMITTED",
                        },
                    ]
                )
            if "FROM meterproof_stream.stream_inbox" in sql_text:
                return _FakeResult(
                    [
                        {
                            "execution_id": "exec-bound",
                            "source_kind": "APP",
                            "source_event_id": "e-in",
                            "source_receipt_id": "r-in",
                            "payload_sha256": h_in,
                            "first_topic": "meterproof.app.events.v1",
                            "first_partition": 0,
                            "first_offset": 0,
                        },
                        {
                            "execution_id": "exec-recovery",
                            "source_kind": "APP",
                            "source_event_id": "e-in",
                            "source_receipt_id": "r-in",
                            "payload_sha256": h_in,
                            "first_topic": "meterproof.app.events.v1",
                            "first_partition": 0,
                            "first_offset": 0,
                        },
                    ]
                )
            raise AssertionError(f"unexpected SQL: {sql_text}")

    monkeypatch.setattr(trace_mod.psycopg, "connect", lambda *a, **kw: _FakeConn())

    # 1) No-artifact CLI path: must exclude r-outside using app_source_cut and mark P5 proof unavailable
    cli_out = tmp_path / "cli-trace.json"
    rc = p6_trace_main(
        ["--report-version-id", "rv-1", "--tenant-id", "tenant-t1", "--out", str(cli_out)]
    )
    assert rc == 0
    cli_graph = json.loads(cli_out.read_text(encoding="utf-8"))
    assert [r["source_receipt_id"] for r in cli_graph["receipts_and_deliveries"]] == ["r-in"]
    assert cli_graph["cut_lineage"]["source"] == "app_source_cut"
    assert cli_graph["p5_proof_binding"]["status"] == "unavailable"
    assert all(
        s["execution_role"] == "unverified_same_manifest_execution"
        for s in cli_graph["stream_executions"]["sink_commit_receipts"]
    )

    # 2) Artifact-bound path: binds exec-bound via p5-verification.json & labels exec-recovery as sibling
    art = tmp_path / "artifacts"
    (art / "sealed").mkdir(parents=True)
    (art / "descriptor.json").write_text(
        json.dumps(
            {
                "source_manifest_sha256": manifest_sha,
                "descriptor_sha256": desc_sha,
            }
        ),
        encoding="utf-8",
    )
    (art / "sealed" / "snapshot.json").write_text(
        json.dumps({"source_manifest": {"receipt_ids": ["r-in"]}}), encoding="utf-8"
    )
    for ex, comp_status, run_ref in (
        ("exec-bound", "VALIDATED", "run-1"),
        ("exec-recovery", "VALIDATED", "run-recovery-sibling"),
    ):
        ex_dir = art / ex
        ex_dir.mkdir(parents=True)
        (ex_dir / "completion.json").write_text(
            json.dumps(
                {
                    "execution_id": ex,
                    "descriptor_sha256": desc_sha,
                    "canonical_digest": "9" * 64,
                    "checkpoint_id": 1,
                    "covering_checkpoint_id": 1,
                }
            ),
            encoding="utf-8",
        )
        (ex_dir / "p5-verification.json").write_text(
            json.dumps(
                {
                    "comparison_status": "EQUAL",
                    "business_verdict": "VERIFIED",
                    "proof": {
                        "status": comp_status,
                        "run_id": run_ref,
                        "manifest_sha256": manifest_sha,
                        "descriptor_sha256": desc_sha,
                        "rows_sha256": {"flink": "9" * 64, "sql": "9" * 64, "oracle": "9" * 64},
                    },
                }
            ),
            encoding="utf-8",
        )

    bound_graph = trace_mod.trace_report_version(
        "postgresql://unused", "rv-1", tenant_id="tenant-t1", artifacts_roots=[art]
    )
    assert bound_graph["p5_proof_binding"]["status"] == "bound"
    assert bound_graph["p5_proof_binding"]["bound_execution_id"] == "exec-bound"
    assert bound_graph["stream_executions"]["bound_execution_id"] == "exec-bound"
    assert bound_graph["stream_executions"]["sibling_execution_ids"] == ["exec-recovery"]
    roles_by_exec = {
        r["execution_id"]: r["execution_role"]
        for r in bound_graph["stream_executions"]["sink_commit_receipts"]
    }
    assert roles_by_exec == {
        "exec-bound": "bound_publication_execution",
        "exec-recovery": "sibling_or_recovery_execution",
    }
    deliveries = bound_graph["receipts_and_deliveries"][0]["transport_audit_deliveries"]
    assert [d["disposition"] for d in deliveries if d["execution_id"] == "exec-bound"] == [
        "ADMITTED",
        "DUPLICATE_DELIVERY",
    ]
    assert all(
        d["execution_role"] == "sibling_or_recovery_execution"
        for d in deliveries
        if d["execution_id"] == "exec-recovery"
    )


def test_exporter_omits_db_series_on_pg_failure_and_restores_nonzero_counters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tools.meterproof import p6_exporter

    state = {"healthy": True}

    class _FakeDbResult:
        def __init__(self, rows: list[dict[str, Any]]) -> None:
            self._rows = rows

        def fetchall(self) -> list[dict[str, Any]]:
            return list(self._rows)

        def fetchone(self) -> dict[str, Any] | None:
            return self._rows[0] if self._rows else None

    class _FakePgConn:
        def __enter__(self) -> Self:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, query: str, params: tuple[Any, ...] = ()) -> _FakeDbResult:
            del params
            if "v_outbox_backlog" in query:
                return _FakeDbResult([{"status": "DONE", "row_count": 12}])
            if "v_dlq_counts" in query:
                return _FakeDbResult([{"reason_code": "BAD_SCHEMA", "row_count": 3}])
            if "v_sink_activity" in query:
                return _FakeDbResult([{"sink_commit_count": 7}])
            if "v_raw_redeliveries" in query:
                return _FakeDbResult([{"disposition": "ADMITTED", "row_count": 15}])
            if "pg_replication_slots" in query:
                return _FakeDbResult(
                    [
                        {
                            "slot_name": "meterproof_outbox_slot",
                            "active": True,
                            "wal_status": "reserved",
                            "retained_bytes": 4096,
                            "flush_lag_bytes": 128,
                        }
                    ]
                )
            raise AssertionError(f"unexpected SQL: {query}")

    def _fake_connect(*args: Any, **kwargs: Any) -> _FakePgConn:
        del args, kwargs
        if not state["healthy"]:
            raise p6_exporter.psycopg.OperationalError("simulated DB outage")
        return _FakePgConn()

    monkeypatch.setattr(p6_exporter.psycopg, "connect", _fake_connect)

    # 1) Healthy baseline with non-zero counters
    ok_before = render_exporter_text(pg_dsn="postgresql://metrics:pw@127.0.0.1:54329/meterproof")
    assert "meterproof_postgres_available 1" in ok_before
    assert 'meterproof_pg_outbox_events{status="DONE"} 12' in ok_before
    assert 'meterproof_dlq_events_total{reason_code="ALL"} 3' in ok_before
    assert "meterproof_sink_commit_receipts_total 7" in ok_before

    # 2) Outage: must emit unavailable=1 / postgres_available=0 and NEVER emit zero backlog/DLQ/commits
    state["healthy"] = False
    outage = render_exporter_text(pg_dsn="postgresql://metrics:pw@127.0.0.1:54329/meterproof")
    assert "meterproof_postgres_available 0" in outage
    assert 'meterproof_source_unavailable{component="postgres",target="metrics_db"} 1' in outage
    assert "meterproof_pg_outbox_events" not in outage
    assert "meterproof_dlq_events_total" not in outage
    assert "meterproof_sink_commit_receipts_total" not in outage
    assert "meterproof_sink_redelivery_events_total" not in outage

    # 3) Restoration: exact non-zero prior counters resume
    state["healthy"] = True
    restored = render_exporter_text(pg_dsn="postgresql://metrics:pw@127.0.0.1:54329/meterproof")
    assert "meterproof_postgres_available 1" in restored
    assert 'meterproof_dlq_events_total{reason_code="ALL"} 3' in restored
    assert "meterproof_sink_commit_receipts_total 7" in restored


def test_ensure_metrics_role_refuses_unowned_or_privileged_collision_before_alter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tools.meterproof import p6_exporter

    executed: list[str] = []

    class _FakeRes:
        def __init__(self, row: Any = None, rows: list[Any] | None = None) -> None:
            self._row = row
            self._rows = rows or []

        def fetchone(self) -> Any:
            return self._row

        def fetchall(self) -> list[Any]:
            return list(self._rows)

    class _FakeTx:
        def __enter__(self) -> Self:
            return self

        def __exit__(self, *args: object) -> None:
            return None

    class _FakeAdminConn:
        def __enter__(self) -> Self:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def transaction(self) -> _FakeTx:
            return _FakeTx()

        def execute(self, query: Any, params: tuple[Any, ...] = ()) -> _FakeRes:
            del params
            q_str = query.as_string(None) if hasattr(query, "as_string") else str(query)
            executed.append(q_str)
            if "FROM pg_roles WHERE rolname" in q_str:
                return _FakeRes(
                    row=(
                        16385,  # oid
                        False,  # rolsuper
                        True,  # rolinherit
                        False,  # rolcreaterole
                        False,  # rolcreatedb
                        True,  # rolcanlogin
                        False,  # rolreplication
                        False,  # rolbypassrls
                    )
                )
            if "shobj_description" in q_str:
                return _FakeRes(row=("unowned-preexisting-comment",))
            return _FakeRes()

    monkeypatch.setattr(p6_exporter.psycopg, "connect", lambda *a, **kw: _FakeAdminConn())
    with pytest.raises(RuntimeError, match="collision"):
        p6_exporter.ensure_metrics_role(
            "postgresql://admin:pw@127.0.0.1:54329/meterproof",
            password="valid-ephemeral-password-123",
        )
    assert not any("ALTER ROLE" in stmt or "COMMENT ON ROLE" in stmt for stmt in executed)


def test_p6_load_compute_execution_offset_lag_produces_timestamped_numeric_series() -> None:
    from tools.meterproof.p6_load import compute_execution_offset_lag

    bounds = [
        {"topic": "meterproof.app.events.v1", "partition": 0, "start": 10, "end": 12},
        {"topic": "meterproof.provider.observations.v1", "partition": 0, "start": 5, "end": 6},
    ]
    broker_ends = {
        ("meterproof.app.events.v1", 0): 15,
        ("meterproof.provider.observations.v1", 0): 6,
    }
    observed = {
        ("meterproof.app.events.v1", 0): 11,
        ("meterproof.provider.observations.v1", 0): 5,
    }
    sample = compute_execution_offset_lag(
        phase="recovery_c0_pre_kill",
        execution_id="exec-1",
        bounds=bounds,
        observed_offsets=observed,
        broker_end_offsets=broker_ends,
        timestamp_utc="2026-12-06T09:00:00+00:00",
    )
    assert sample["total_cut_remaining_lag"] == 2
    assert sample["total_broker_offset_lag"] == 5
    assert len(sample["partitions"]) == 2
    assert all(isinstance(p["cut_remaining_lag"], int) for p in sample["partitions"])
    assert all(isinstance(p["broker_offset_lag"], int) for p in sample["partitions"])


def test_p6_wal_drill_admission_bounds_refuse_before_exceeding_budget() -> None:
    from tools.meterproof.p6_wal_drill import (
        WalBudgetRefusalError,
        check_operation_admission,
    )

    # 1) Switch allowance is wal_segment_size (16 MiB); 15 MiB remaining must refuse BEFORE switch
    with pytest.raises(WalBudgetRefusalError, match="remaining_wal_bytes"):
        check_operation_admission(
            operation="switch_wal",
            worst_case_wal_bytes=16 * 1024 * 1024,
            current_wal_bytes=113 * 1024 * 1024,
            max_wal_gen_bytes=128 * 1024 * 1024,
            elapsed_seconds=10.0,
            max_elapsed_seconds=120.0,
            docker_free_bytes=10 * 1024 * 1024 * 1024,
            host_free_bytes=10 * 1024 * 1024 * 1024,
            min_free_disk_bytes=2 * 1024 * 1024 * 1024,
        )

    # 2) Disk reserve check accounts for worst_case_wal_bytes
    with pytest.raises(WalBudgetRefusalError, match="docker_free_bytes"):
        check_operation_admission(
            operation="switch_wal",
            worst_case_wal_bytes=16 * 1024 * 1024,
            current_wal_bytes=0,
            max_wal_gen_bytes=128 * 1024 * 1024,
            elapsed_seconds=1.0,
            max_elapsed_seconds=120.0,
            docker_free_bytes=2 * 1024 * 1024 * 1024 + 1024,
            host_free_bytes=10 * 1024 * 1024 * 1024,
            min_free_disk_bytes=2 * 1024 * 1024 * 1024,
        )

    # 3) Time exhaustion refuses before issuing statement
    with pytest.raises(WalBudgetRefusalError, match="remaining_seconds"):
        check_operation_admission(
            operation="insert_batch",
            worst_case_wal_bytes=1024 * 1024,
            current_wal_bytes=0,
            max_wal_gen_bytes=128 * 1024 * 1024,
            elapsed_seconds=119.98,
            max_elapsed_seconds=120.0,
            docker_free_bytes=10 * 1024 * 1024 * 1024,
            host_free_bytes=10 * 1024 * 1024 * 1024,
            min_free_disk_bytes=2 * 1024 * 1024 * 1024,
        )

    # 4) Statement timeout is bounded by remaining time (3.4s left -> 3400ms, not fixed 15000ms)
    timeout_ms = check_operation_admission(
        operation="insert_batch",
        worst_case_wal_bytes=1024 * 1024,
        current_wal_bytes=10 * 1024 * 1024,
        max_wal_gen_bytes=128 * 1024 * 1024,
        elapsed_seconds=116.6,
        max_elapsed_seconds=120.0,
        docker_free_bytes=10 * 1024 * 1024 * 1024,
        host_free_bytes=10 * 1024 * 1024 * 1024,
        min_free_disk_bytes=2 * 1024 * 1024 * 1024,
    )
    assert 3000 <= timeout_ms <= 3400


def test_p6_wal_drill_fresh_cut_reconciliation_fails_on_missing_row_or_zero_messages() -> None:
    import hashlib

    from tools.meterproof.p6_wal_drill import (
        RecoveryReconciliationError,
        decode_pgoutput_inserts,
        reconcile_fresh_cut_recovery,
    )

    def _row_hash(row_id: int, data: str) -> str:
        return hashlib.sha256(f"{row_id}:{data}".encode()).hexdigest()

    # Build a minimal pgoutput v1 Relation ('R') + Insert ('I') frame for id=3, data='post-cut'
    rel_frame = (
        b"R"
        + (16384).to_bytes(4, "big")
        + b"public\x00wal_pad\x00d"
        + (2).to_bytes(2, "big")
        + b"\x00id\x00"
        + (23).to_bytes(4, "big")
        + (0).to_bytes(4, "big")
        + b"\x00data\x00"
        + (25).to_bytes(4, "big")
        + (0).to_bytes(4, "big")
    )
    ins_frame = (
        b"I"
        + (16384).to_bytes(4, "big")
        + b"N"
        + (2).to_bytes(2, "big")
        + b"t"
        + (1).to_bytes(4, "big")
        + b"3"
        + b"t"
        + (8).to_bytes(4, "big")
        + b"post-cut"
    )
    decoded = decode_pgoutput_inserts([rel_frame, ins_frame])
    assert decoded == [{"id": 3, "data_sha256": _row_hash(3, "post-cut")}]

    snapshot_rows = {
        1: _row_hash(1, "pre-loss"),
        2: _row_hash(2, "lost-interval"),
    }
    post_cut_expected = {3: _row_hash(3, "post-cut")}
    source_all = {**snapshot_rows, **post_cut_expected}

    # Positive reconciliation succeeds when snapshot + post-cut inserts equal full source
    result = reconcile_fresh_cut_recovery(
        snapshot_rows=snapshot_rows,
        post_cut_decoded_rows=decoded,
        expected_source_rows=source_all,
        expected_post_cut_rows=post_cut_expected,
    )
    assert result["recovered_total_rows"] == 3
    assert result["post_cut_arrived_count"] == 1

    # Negative control 1: zero decoded messages MUST fail
    with pytest.raises(RecoveryReconciliationError, match="zero"):
        reconcile_fresh_cut_recovery(
            snapshot_rows=snapshot_rows,
            post_cut_decoded_rows=[],
            expected_source_rows=source_all,
            expected_post_cut_rows=post_cut_expected,
        )

    # Negative control 2: missing pre-loss/lost-interval row in snapshot MUST fail
    with pytest.raises(RecoveryReconciliationError, match="missing"):
        reconcile_fresh_cut_recovery(
            snapshot_rows={1: _row_hash(1, "pre-loss")},
            post_cut_decoded_rows=decoded,
            expected_source_rows=source_all,
            expected_post_cut_rows=post_cut_expected,
        )

    # Negative control 3: missing post-cut row MUST fail
    with pytest.raises(RecoveryReconciliationError, match="post-cut"):
        reconcile_fresh_cut_recovery(
            snapshot_rows=snapshot_rows,
            post_cut_decoded_rows=decoded,
            expected_source_rows={**source_all, 4: _row_hash(4, "missing-post")},
            expected_post_cut_rows={**post_cut_expected, 4: _row_hash(4, "missing-post")},
        )


def test_exporter_emits_additive_flink_vertex_and_checkpoint_series_from_rest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tools.meterproof import p6_exporter

    def _fake_get(url: str, *, timeout: float = 2.5) -> tuple[int | None, Any]:
        del timeout
        if url.endswith("/jobs/overview"):
            return 200, {
                "jobs": [
                    {"jid": "job-1", "state": "RUNNING"},
                    {"jid": "job-2", "state": "FINISHED"},
                ]
            }
        if url.endswith("/jobs/job-1/checkpoints"):
            return 200, {
                "counts": {"completed": 4},
                "latest": {
                    "completed": {
                        "id": 4,
                        "end_to_end_duration": 12.5,
                        "state_size": 2048,
                        "persisted_data": 1024,
                        "latest_ack_timestamp": 1700000000000,
                    }
                },
            }
        if url.endswith("/jobs/job-2/checkpoints"):
            return 200, {
                "counts": {"completed": 1},
                "latest": {"completed": {"id": 1, "state_size": 512, "persisted_data": 256}},
            }
        if url.endswith("/jobs/job-1"):
            return 200, {
                "jid": "job-1",
                "state": "RUNNING",
                "vertices": [{"id": "v-source"}, {"id": "v-op"}],
            }
        if "/jobs/job-1/vertices/v-source/subtasks/metrics" in url:
            return 200, [
                {
                    "id": "subtask-0",
                    "metrics": {
                        "backPressuredTimeMsPerSecond": {"value": "400"},
                        "busyTimeMsPerSecond": {"value": "100"},
                        "idleTimeMsPerSecond": {"value": "500"},
                    },
                },
                {
                    "id": "subtask-1",
                    "metrics": {
                        "backPressuredTimeMsPerSecond": {"value": "600"},
                        "busyTimeMsPerSecond": {"value": "300"},
                        "idleTimeMsPerSecond": {"value": "100"},
                    },
                },
            ]
        if "/jobs/job-1/vertices/v-op/subtasks/metrics" in url:
            return 200, [
                {
                    "id": "subtask-0",
                    "metrics": {
                        "backPressuredTimeMsPerSecond": "0",
                        "busyTimeMsPerSecond": "1000",
                        "idleTimeMsPerSecond": "0",
                    },
                }
            ]
        if url.endswith("/jobs/job-2"):
            return 200, {"jid": "job-2", "state": "FINISHED", "vertices": []}
        raise AssertionError(f"unexpected URL: {url}")

    monkeypatch.setattr(p6_exporter, "_http_get_json", _fake_get)
    text = render_exporter_text(flink_url="http://flink.test")

    assert 'meterproof_flink_checkpoint_state_size_bytes{job_id="job-1"} 2048' in text
    assert 'meterproof_flink_checkpoint_persisted_bytes{job_id="job-1"} 1024' in text
    assert 'meterproof_flink_checkpoint_state_size_bytes{job_id="job-2"} 512' in text
    assert (
        'meterproof_flink_vertex_backpressured_ms_per_second{job_id="job-1",vertex_id="v-source"} 500'
        in text
    )
    assert (
        'meterproof_flink_vertex_busy_ms_per_second{job_id="job-1",vertex_id="v-source"} 200'
        in text
    )
    assert (
        'meterproof_flink_vertex_idle_ms_per_second{job_id="job-1",vertex_id="v-source"} 300'
        in text
    )
    assert (
        'meterproof_flink_vertex_backpressured_ms_per_second{job_id="job-1",vertex_id="v-op"} 0'
        in text
    )
    assert (
        'meterproof_flink_vertex_busy_ms_per_second{job_id="job-1",vertex_id="v-op"} 1000' in text
    )
    assert 'meterproof_flink_vertex_idle_ms_per_second{job_id="job-1",vertex_id="v-op"} 0' in text


def test_exporter_omits_new_flink_series_when_rest_unavailable_or_fields_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tools.meterproof import p6_exporter

    def _fake_get(url: str, *, timeout: float = 2.5) -> tuple[int | None, Any]:
        del timeout
        if url.endswith("/jobs/overview"):
            return 200, {"jobs": [{"jid": "job-x", "state": "RUNNING"}]}
        if url.endswith("/jobs/job-x/checkpoints"):
            return 200, {
                "counts": {"completed": 2},
                "latest": {"completed": {"id": 2, "end_to_end_duration": 9.0}},
            }
        if url.endswith("/jobs/job-x"):
            return 200, {"jid": "job-x", "vertices": [{"id": "v-1"}]}
        if "/jobs/job-x/vertices/v-1/subtasks/metrics" in url:
            return 500, None
        raise AssertionError(f"unexpected URL: {url}")

    monkeypatch.setattr(p6_exporter, "_http_get_json", _fake_get)
    text = render_exporter_text(flink_url="http://flink.test")
    assert "meterproof_flink_checkpoint_state_size_bytes" not in text
    assert "meterproof_flink_checkpoint_persisted_bytes" not in text
    assert "meterproof_flink_vertex_backpressured_ms_per_second" not in text
    assert "meterproof_flink_vertex_busy_ms_per_second" not in text
    assert "meterproof_flink_vertex_idle_ms_per_second" not in text
    assert (
        'meterproof_source_unavailable{component="flink_vertex_metrics",target="job-x:v-1"} 1'
        in text
    )


def test_exporter_omits_all_flink_series_when_flink_rest_unreachable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tools.meterproof import p6_exporter

    def _fake_get(url: str, *, timeout: float = 2.5) -> tuple[int | None, Any]:
        del url, timeout
        return None, None

    monkeypatch.setattr(p6_exporter, "_http_get_json", _fake_get)
    text = render_exporter_text(flink_url="http://flink.test")
    assert "meterproof_flink_available 0" in text
    for name in (
        "meterproof_flink_checkpoint_state_size_bytes",
        "meterproof_flink_checkpoint_persisted_bytes",
        "meterproof_flink_vertex_backpressured_ms_per_second",
        "meterproof_flink_vertex_busy_ms_per_second",
        "meterproof_flink_vertex_idle_ms_per_second",
    ):
        assert name not in text


def test_p6_runbook_verify_validates_json_assertions_and_marks_unexecuted_steps_pending(
    tmp_path: Path,
) -> None:
    from tools.meterproof.p6_runbook_verify import (
        validate_phase3_summary_assertions,
        validate_trace_assertions,
        validate_wal_drill_assertions,
    )

    # 1) Bogus/empty wal-drill-series.json MUST fail validation (not pass on file existence)
    bad_series = tmp_path / "wal-drill-series.json"
    bad_series.write_text("{}", encoding="utf-8")
    bad_summary = tmp_path / "wal-drill-summary.json"
    bad_summary.write_text("{}", encoding="utf-8")
    rc_bad, msg_bad = validate_wal_drill_assertions(bad_series, bad_summary)
    assert rc_bad != 0
    assert "missing" in msg_bad.lower() or "invalid" in msg_bad.lower()

    # 2) Valid trace JSON passes; tampered cut_payload_hash_matches=False fails
    trace_file = tmp_path / "trace.json"
    trace_file.write_text(
        json.dumps(
            {
                "cut_lineage": {
                    "source": "app_source_cut",
                    "all_receipt_hashes_match": True,
                    "snapshot_matches_cut": True,
                },
                "p5_proof_binding": {"status": "bound", "comparison_status": "EQUAL"},
                "receipts_and_deliveries": [
                    {"source_receipt_id": "r-1", "cut_payload_hash_matches": True}
                ],
            }
        ),
        encoding="utf-8",
    )
    rc_ok, _ = validate_trace_assertions(trace_file)
    assert rc_ok == 0
    trace_file.write_text(
        json.dumps(
            {
                "cut_lineage": {
                    "source": "app_source_cut",
                    "all_receipt_hashes_match": True,
                    "snapshot_matches_cut": True,
                },
                "p5_proof_binding": {"status": "bound", "comparison_status": "EQUAL"},
                "receipts_and_deliveries": [
                    {"source_receipt_id": "r-1", "cut_payload_hash_matches": False}
                ],
            }
        ),
        encoding="utf-8",
    )
    rc_tampered, _ = validate_trace_assertions(trace_file)
    assert rc_tampered != 0

    # 3) Missing phase3 summary yields PENDING (not passed)
    status_missing, _rc_m, _msg_m = validate_phase3_summary_assertions(
        tmp_path / "does-not-exist.json", alert_names=("MeterproofSlotWalPressure",)
    )
    assert status_missing == "PENDING"
