"""Live PostgreSQL integration tests for P6.2 least-privilege metrics role, p6_trace, and JSON logs."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import secrets
from io import StringIO
from pathlib import Path
from uuid import uuid4

import httpx
import psycopg
import pytest
from conftest import DATABASE_URL
from test_p6_verification_api import _seed_two_versions_for_tenant

from core.observability.logging import JsonLogFormatter, contains_sensitive_log_content
from core.observability.trace import TraceNotFoundError, trace_report_version
from services.ingestion_api.app import create_app as create_ingestion_app
from services.verification_api.app import create_app as create_verification_app
from tools.meterproof.p6_exporter import ensure_metrics_role, render_exporter_text

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.getenv("METERPROOF_DB_SMOKE") != "1", reason="local DB opt-in"),
]


def test_p6_metrics_role_least_privilege_and_exporter_read() -> None:
    pw = f"p6-metrics-{secrets.token_urlsafe(16)}"
    metrics_dsn = ensure_metrics_role(DATABASE_URL, password=pw)

    with psycopg.connect(metrics_dsn) as mconn:
        mconn.execute("SELECT status, row_count FROM meterproof_obs.v_outbox_backlog").fetchall()
        mconn.execute("SELECT reason_code, row_count FROM meterproof_obs.v_dlq_counts").fetchall()
        mconn.execute("SELECT sink_commit_count FROM meterproof_obs.v_sink_activity").fetchone()
        mconn.execute(
            "SELECT disposition, row_count FROM meterproof_obs.v_raw_redeliveries"
        ).fetchall()
        mconn.execute("SELECT slot_name, wal_status FROM pg_replication_slots").fetchall()

        for denied in (
            "SELECT count(*) FROM meterproof.source_receipts",
            "SELECT count(*) FROM meterproof.outbox_events",
            "SELECT count(*) FROM meterproof_stream.stream_dead_letters",
            "SELECT count(*) FROM meterproof_read_model.v_published_reports",
            "INSERT INTO meterproof_read_model.tenant_demo_settings(tenant_id) VALUES ('evil')",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege), mconn.transaction():
                mconn.execute(denied)

    text = render_exporter_text(pg_dsn=metrics_dsn)
    assert "meterproof_pg_outbox_events" in text
    assert "meterproof_sink_jdbc_internal_retries_applicable 0" in text
    assert "meterproof_report_version_conflicts_total" in text


def test_p6_trace_join_graph_unavailable_snapshot_lsn_and_redelivery(
    api_harness,
    tmp_path: Path,
) -> None:
    tenant_a, _v1, v2 = _seed_two_versions_for_tenant(api_harness, tmp_path / "seed")
    manifest_sha = v2["source_manifest_sha256"]
    run_id = None
    with psycopg.connect(DATABASE_URL) as db:
        row = db.execute(
            "SELECT run_id FROM meterproof.report_versions WHERE tenant_id=%s AND report_version_id=%s",
            (tenant_a, v2["report_version_id"]),
        ).fetchone()
        assert row is not None
        run_id = str(row[0])
        rcpt_row = db.execute(
            "SELECT source_kind, source_event_id, source_receipt_id, payload_sha256 "
            "FROM meterproof.source_receipts WHERE tenant_id=%s LIMIT 1",
            (tenant_a,),
        ).fetchone()
        assert rcpt_row is not None
        skind, seid, srid, psha = rcpt_row

        exec_id = f"trace-exec-{uuid4().hex[:8]}"
        desc_sha = "a" * 64
        cand_sha = "b" * 64
        db.execute(
            "INSERT INTO meterproof_stream.sink_commit_receipts "
            "(execution_id, tenant_id, descriptor_sha256, source_manifest_sha256, case_count, "
            "canonical_digest, last_committed_offset_vector, finalized_watermark_ms, "
            "covering_checkpoint_id, completed_checkpoint_id, flink_job_id) "
            "VALUES (%s, %s, %s, %s, 1, %s, '[]'::jsonb, 9223372036854775807, 4, 5, 'job-trace-1')",
            (exec_id, tenant_a, desc_sha, manifest_sha, cand_sha),
        )
        db.execute(
            "INSERT INTO meterproof_stream.stream_inbox "
            "(execution_id, tenant_id, source_kind, source_event_id, source_receipt_id, "
            "payload_sha256, first_topic, first_partition, first_offset) "
            "VALUES (%s, %s, %s, %s, %s, %s, 'meterproof.outbox.APP', 0, 10)",
            (exec_id, tenant_a, skind, seid, srid, psha),
        )
        # 1) Initial snapshot record with NULL debezium_lsn -> must report "unavailable" (G9)
        db.execute(
            "INSERT INTO meterproof_stream.raw_delivery_audit "
            "(execution_id, read_attempt_id, topic, partition, kafka_offset, tenant_id, "
            "source_kind, source_event_id, source_receipt_id, payload_sha256, debezium_op, "
            "debezium_snapshot, debezium_lsn, debezium_tx_id, debezium_ts_ms, in_scope, disposition) "
            "VALUES (%s, 'attempt-1', 'meterproof.outbox.APP', 0, 10, %s, %s, %s, %s, %s, "
            "'r', 'true', NULL, NULL, 1700000000000, true, 'ADMITTED')",
            (exec_id, tenant_a, skind, seid, srid, psha),
        )
        # 2) Redelivery WAL record with committed LSN -> preserved as second audit link
        db.execute(
            "INSERT INTO meterproof_stream.raw_delivery_audit "
            "(execution_id, read_attempt_id, topic, partition, kafka_offset, tenant_id, "
            "source_kind, source_event_id, source_receipt_id, payload_sha256, debezium_op, "
            "debezium_snapshot, debezium_lsn, debezium_tx_id, debezium_ts_ms, in_scope, disposition) "
            "VALUES (%s, 'attempt-2', 'meterproof.outbox.APP', 0, 11, %s, %s, %s, %s, %s, "
            "'c', 'false', 9876543, 42, 1700000001000, true, 'DUPLICATE_DELIVERY')",
            (exec_id, tenant_a, skind, seid, srid, psha),
        )

    graph = trace_report_version(DATABASE_URL, v2["report_version_id"], tenant_id=tenant_a)
    assert graph["report_version"]["run_id"] == run_id
    assert len(graph["pointer_movements"]) >= 1
    assert graph["stream_executions"]["sink_commit_receipts"][0]["execution_id"] == exec_id

    matched = [r for r in graph["receipts_and_deliveries"] if r["source_event_id"] == seid]
    assert len(matched) == 1
    deliveries = matched[0]["transport_audit_deliveries"]
    assert len(deliveries) == 2
    assert deliveries[0]["debezium_lsn"] == "unavailable"
    assert deliveries[0]["debezium_lsn_status"] == "unavailable"
    assert deliveries[0]["debezium_tx_id"] == "unavailable"
    assert deliveries[1]["debezium_lsn"] == "9876543"
    assert deliveries[1]["debezium_lsn_status"] == "committed_wal"
    assert deliveries[1]["disposition"] == "DUPLICATE_DELIVERY"

    with pytest.raises(TraceNotFoundError):
        trace_report_version(DATABASE_URL, "nonexistent-report-version-id", tenant_id=tenant_a)


def test_p6_json_logging_live_apis_no_secrets_or_prompts(
    api_harness,
    p6_read_dsn: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    del p6_read_dsn
    stream = StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonLogFormatter(service="meterproof_api"))

    for mod_name in ("services.verification_api.app", "services.ingestion_api.app"):
        lg = logging.getLogger(mod_name)
        lg.handlers = [handler]
        lg.setLevel(logging.INFO)
        lg.propagate = False

    monkeypatch.setenv("METERPROOF_PUBLIC_DEMO_TENANT", "")
    v_reg = tmp_path / "v-clients.json"
    v_tok = secrets.token_urlsafe(24)
    v_reg.write_text(
        json.dumps(
            {
                "clients": [
                    {
                        "token_sha256": hashlib.sha256(v_tok.encode()).hexdigest(),
                        "tenant_id": api_harness.tenant_id,
                        "scope": "read",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("METERPROOF_VERIFICATION_API_CLIENTS_FILE", str(v_reg))
    v_app = create_verification_app()
    i_app = create_ingestion_app()

    async def _run() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=v_app), base_url="http://verify.local"
        ) as vcli:
            await vcli.get("/v1/reports", headers={"Authorization": f"Bearer {v_tok}"})
            await vcli.get(
                "/v1/reports", headers={"Authorization": "Bearer sk-or-v1-badtoken999999"}
            )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=i_app), base_url="http://ingest.local"
        ) as icli:
            rcpt = api_harness.receipt(origin="SYNTHETIC")
            await icli.post(
                "/v1/source-receipts",
                headers={"Authorization": f"Bearer {api_harness.tokens['app']}"},
                json=rcpt,
            )

    asyncio.run(_run())
    lines = [ln for ln in stream.getvalue().splitlines() if ln.strip()]
    assert len(lines) >= 3
    for line in lines:
        assert contains_sensitive_log_content(line) == []
        assert v_tok not in line
        assert api_harness.tokens["app"] not in line
