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
from tools.meterproof.p6_exporter import (
    METRICS_ROLE,
    METRICS_ROLE_COMMENT,
    MetricsRoleCollisionError,
    drop_metrics_role,
    ensure_metrics_role,
    render_exporter_text,
)
from tools.meterproof.p6_read_model import provision_ephemeral_read_login
from tools.meterproof.p6_trace import main as p6_trace_main

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.getenv("METERPROOF_DB_SMOKE") != "1", reason="local DB opt-in"),
]


@pytest.fixture(scope="module", autouse=True)
def _cleanup_metrics_role_after_module():
    yield
    drop_metrics_role(DATABASE_URL)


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


def _snapshot_metrics_role_state(admin: psycopg.Connection) -> dict[str, object]:
    row = admin.execute("SELECT oid FROM pg_roles WHERE rolname=%s", (METRICS_ROLE,)).fetchone()
    assert row is not None
    role_oid = row[0]
    comment_row = admin.execute(
        "SELECT shobj_description(%s, 'pg_authid')",
        (role_oid,),
    ).fetchone()
    memberships = sorted(
        (str(r[0]), str(r[1]))
        for r in admin.execute(
            "SELECT r.rolname, m_role.rolname "
            "FROM pg_auth_members m "
            "JOIN pg_roles r ON r.oid = m.roleid "
            "JOIN pg_roles m_role ON m_role.oid = m.member "
            "WHERE m.member = %s OR m.roleid = %s",
            (role_oid, role_oid),
        ).fetchall()
    )
    grants = sorted(
        (str(r[0]),)
        for r in admin.execute(
            "SELECT 'db:' || d.datname || ':' || a.privilege_type "
            "FROM pg_database d, aclexplode(d.datacl) a "
            "WHERE d.datacl IS NOT NULL AND a.grantee = %s "
            "UNION ALL "
            "SELECT 'schema:' || n.nspname || ':' || a.privilege_type "
            "FROM pg_namespace n, aclexplode(n.nspacl) a "
            "WHERE n.nspacl IS NOT NULL AND a.grantee = %s "
            "UNION ALL "
            "SELECT 'rel:' || n.nspname || '.' || c.relname || ':' || a.privilege_type "
            "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace, "
            "aclexplode(c.relacl) a "
            "WHERE c.relacl IS NOT NULL AND a.grantee = %s",
            (role_oid, role_oid, role_oid),
        ).fetchall()
    )
    return {
        "comment": comment_row[0] if comment_row else None,
        "memberships": memberships,
        "grants": grants,
    }


def _metrics_conninfo(password: str) -> str:
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    parts = conninfo_to_dict(DATABASE_URL.replace("postgresql+psycopg://", "postgresql://", 1))
    parts["user"] = METRICS_ROLE
    parts["password"] = password
    return make_conninfo("", **{k: str(v) for k, v in parts.items() if v is not None})


def test_p6_metrics_role_refuses_unowned_collision_and_inherited_writer_and_rolls_back() -> None:
    from psycopg import sql

    pw1 = f"p6-m1-{secrets.token_urlsafe(16)}"
    pw2 = f"p6-m2-{secrets.token_urlsafe(16)}"
    writer_probe_role = "p6_writer_probe"

    # Ensure clean baseline first, then simulate collisions and verify rollback/refusal
    with psycopg.connect(DATABASE_URL, autocommit=True) as admin:
        admin.execute(
            sql.SQL("DROP OWNED BY {} CASCADE").format(sql.Identifier(METRICS_ROLE))
            if admin.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (METRICS_ROLE,)).fetchone()
            else "SELECT 1"
        )
        admin.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(METRICS_ROLE)))
        admin.execute(
            sql.SQL("DROP OWNED BY {} CASCADE").format(sql.Identifier(writer_probe_role))
            if admin.execute(
                "SELECT 1 FROM pg_roles WHERE rolname=%s", (writer_probe_role,)
            ).fetchone()
            else "SELECT 1"
        )
        admin.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(writer_probe_role)))

        # 1) Unowned role collision (no managed provenance comment)
        admin.execute(
            sql.SQL(
                "CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT"
            ).format(sql.Identifier(METRICS_ROLE), sql.Literal(pw1))
        )
        admin.execute(
            sql.SQL("COMMENT ON ROLE {} IS 'external-unowned-owner'").format(
                sql.Identifier(METRICS_ROLE)
            )
        )
        with pytest.raises(MetricsRoleCollisionError, match="unowned or unmarked"):
            ensure_metrics_role(DATABASE_URL, password=pw2)
        comment_after = admin.execute(
            "SELECT shobj_description(oid, 'pg_authid') FROM pg_roles WHERE rolname=%s",
            (METRICS_ROLE,),
        ).fetchone()
        assert comment_after == ("external-unowned-owner",)

        # 2) Managed comment but unexpected direct table grant
        admin.execute(
            sql.SQL("COMMENT ON ROLE {} IS {}").format(
                sql.Identifier(METRICS_ROLE), sql.Literal(METRICS_ROLE_COMMENT)
            )
        )
        admin.execute(
            sql.SQL("GRANT SELECT ON meterproof.source_receipts TO {}").format(
                sql.Identifier(METRICS_ROLE)
            )
        )
        with pytest.raises(MetricsRoleCollisionError, match="unexpected pre-existing privileges"):
            ensure_metrics_role(DATABASE_URL, password=pw2)

        # 3) Real writer-role membership collision: credentials, comment, memberships & grants stay unchanged
        admin.execute(
            sql.SQL("REVOKE ALL PRIVILEGES ON meterproof.source_receipts FROM {}").format(
                sql.Identifier(METRICS_ROLE)
            )
        )
        admin.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(writer_probe_role)))
        admin.execute(
            sql.SQL("GRANT INSERT ON meterproof.source_receipts TO {}").format(
                sql.Identifier(writer_probe_role)
            )
        )
        admin.execute(
            sql.SQL("GRANT {} TO {}").format(
                sql.Identifier(writer_probe_role), sql.Identifier(METRICS_ROLE)
            )
        )
        admin.execute(
            sql.SQL("GRANT CONNECT ON DATABASE meterproof TO {}").format(
                sql.Identifier(METRICS_ROLE)
            )
        )
        before_state = _snapshot_metrics_role_state(admin)
        with psycopg.connect(_metrics_conninfo(pw1)) as pre_conn:
            assert pre_conn.execute("SELECT 1").fetchone() == (1,)

        try:
            with pytest.raises(MetricsRoleCollisionError, match="unexpected role membership"):
                ensure_metrics_role(DATABASE_URL, password=pw2)
            after_state = _snapshot_metrics_role_state(admin)
            assert after_state == before_state
            with psycopg.connect(_metrics_conninfo(pw1)) as post_conn:
                assert post_conn.execute("SELECT 1").fetchone() == (1,)
            with pytest.raises(psycopg.OperationalError):
                psycopg.connect(_metrics_conninfo(pw2)).close()
        finally:
            admin.execute(
                sql.SQL("REVOKE {} FROM {}").format(
                    sql.Identifier(writer_probe_role), sql.Identifier(METRICS_ROLE)
                )
            )
            admin.execute(
                sql.SQL("REVOKE ALL PRIVILEGES ON meterproof.source_receipts FROM {}").format(
                    sql.Identifier(writer_probe_role)
                )
            )
            admin.execute(
                sql.SQL("REVOKE CONNECT ON DATABASE meterproof FROM {}").format(
                    sql.Identifier(METRICS_ROLE)
                )
            )
            admin.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(writer_probe_role)))
            admin.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(METRICS_ROLE)))

    dsn1 = ensure_metrics_role(DATABASE_URL, password=pw1)
    with psycopg.connect(dsn1) as c1:
        c1.execute("SELECT status, row_count FROM meterproof_obs.v_outbox_backlog").fetchall()

    # Valid managed reuse rotates password and rejects old password
    dsn2 = ensure_metrics_role(DATABASE_URL, password=pw2)
    with psycopg.connect(dsn2) as c2:
        c2.execute("SELECT status, row_count FROM meterproof_obs.v_outbox_backlog").fetchall()
    with pytest.raises(psycopg.OperationalError):
        psycopg.connect(dsn1).close()


def test_p6_exporter_live_pg_outage_omits_zeros_and_restores_nonzero_counters() -> None:
    pw = f"p6-outage-{secrets.token_urlsafe(16)}"
    metrics_dsn = ensure_metrics_role(DATABASE_URL, password=pw)
    exec_id = f"outage-exec-{uuid4().hex[:8]}"
    with psycopg.connect(DATABASE_URL) as db, db.transaction():
        db.execute(
            "INSERT INTO meterproof_stream.stream_dead_letters "
            "(execution_id, read_attempt_id, topic, partition, kafka_offset, reason_code, error_detail, raw_record) "
            "VALUES (%s, 'att-1', 'meterproof.app.events.v1', 0, 0, 'F05_OUTAGE_TEST', 'test', '{}'::jsonb)",
            (exec_id,),
        )

    before_text = render_exporter_text(pg_dsn=metrics_dsn)
    assert "meterproof_postgres_available 1" in before_text
    assert 'meterproof_dlq_events_total{reason_code="F05_OUTAGE_TEST"}' in before_text

    outage_text = render_exporter_text(
        pg_dsn="postgresql://meterproof_metrics:wrong@127.0.0.1:59997/meterproof?connect_timeout=1"
    )
    assert "meterproof_postgres_available 0" in outage_text
    assert (
        'meterproof_source_unavailable{component="postgres",target="metrics_db"} 1' in outage_text
    )
    assert "meterproof_pg_outbox_events" not in outage_text
    assert "meterproof_dlq_events_total" not in outage_text
    assert "meterproof_sink_commit_receipts_total" not in outage_text

    restored_text = render_exporter_text(pg_dsn=metrics_dsn)
    assert "meterproof_postgres_available 1" in restored_text
    assert 'meterproof_dlq_events_total{reason_code="F05_OUTAGE_TEST"}' in restored_text


def test_p6_trace_live_db_excludes_outside_cut_and_no_artifact_cli(
    api_harness,
    tmp_path: Path,
) -> None:
    tenant_a, _v1, v2 = _seed_two_versions_for_tenant(api_harness, tmp_path / "seed_cut")
    # Insert an extra receipt for tenant_a with first_observed_at BEFORE published_at, outside sealed cut
    extra = api_harness.receipt(origin="SYNTHETIC")
    extra["tenant_id"] = tenant_a
    extra["occurred_at"] = "2026-11-01T00:00:00Z"
    extra["first_observed_at"] = "2026-11-01T00:00:01Z"
    resp = api_harness.post("app", extra)
    assert resp.status_code == 201

    out_file = tmp_path / "live-no-art-trace.json"
    rc = p6_trace_main(
        [
            "--report-version-id",
            v2["report_version_id"],
            "--tenant-id",
            tenant_a,
            "--dsn",
            DATABASE_URL,
            "--out",
            str(out_file),
        ]
    )
    assert rc == 0
    trace = json.loads(out_file.read_text(encoding="utf-8"))
    traced_ids = {r["source_receipt_id"] for r in trace["receipts_and_deliveries"]}
    assert extra["source_receipt_id"] not in traced_ids
    assert trace["cut_lineage"]["source"] == "app_source_cut"
    assert trace["p5_proof_binding"]["status"] == "unavailable"


def test_p6_credential_rotation_rejects_old_tokens_and_passwords(
    api_harness,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    tenant_a, _v1, _v2 = _seed_two_versions_for_tenant(api_harness, tmp_path / "rot_seed")
    old_read_pw = f"r-old-{secrets.token_urlsafe(14)}"
    new_read_pw = f"r-new-{secrets.token_urlsafe(14)}"
    old_read_dsn = provision_ephemeral_read_login(DATABASE_URL, password=old_read_pw)

    old_v_tok = secrets.token_urlsafe(24)
    new_v_tok = secrets.token_urlsafe(24)
    old_i_tok = secrets.token_urlsafe(24)
    new_i_tok = secrets.token_urlsafe(24)
    v_reg = tmp_path / "v-clients.json"
    i_reg = tmp_path / "i-clients.json"
    v_reg.write_text(
        json.dumps(
            {
                "clients": [
                    {
                        "token_sha256": hashlib.sha256(old_v_tok.encode()).hexdigest(),
                        "tenant_id": tenant_a,
                        "scope": "read",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    i_reg.write_text(
        json.dumps(
            {
                "clients": [
                    {
                        "token_sha256": hashlib.sha256(old_i_tok.encode()).hexdigest(),
                        "tenant_id": tenant_a,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("METERPROOF_PUBLIC_DEMO_TENANT", "")
    monkeypatch.setenv("METERPROOF_VERIFICATION_DATABASE_URL", old_read_dsn)
    monkeypatch.setenv("METERPROOF_VERIFICATION_API_CLIENTS_FILE", str(v_reg))
    monkeypatch.setenv("METERPROOF_API_CLIENTS_FILE", str(i_reg))

    # Rotate DB password and API registries
    new_read_dsn = provision_ephemeral_read_login(DATABASE_URL, password=new_read_pw)
    monkeypatch.setenv("METERPROOF_VERIFICATION_DATABASE_URL", new_read_dsn)
    v_reg.write_text(
        json.dumps(
            {
                "clients": [
                    {
                        "token_sha256": hashlib.sha256(new_v_tok.encode()).hexdigest(),
                        "tenant_id": tenant_a,
                        "scope": "read",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    i_reg.write_text(
        json.dumps(
            {
                "clients": [
                    {
                        "token_sha256": hashlib.sha256(new_i_tok.encode()).hexdigest(),
                        "tenant_id": tenant_a,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(psycopg.OperationalError):
        psycopg.connect(old_read_dsn).close()

    v_app = create_verification_app()
    i_app = create_ingestion_app()

    async def _check() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=v_app), base_url="http://verify.local"
        ) as vcli:
            assert (await vcli.get("/readyz")).status_code == 200
            assert (
                await vcli.get("/v1/reports", headers={"Authorization": f"Bearer {old_v_tok}"})
            ).status_code == 401
            assert (
                await vcli.get("/v1/reports", headers={"Authorization": f"Bearer {new_v_tok}"})
            ).status_code == 200
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=i_app), base_url="http://ingest.local"
        ) as icli:
            assert (await icli.get("/healthz")).status_code == 200
            assert (await icli.get("/readyz")).status_code == 404
            rcpt = api_harness.receipt(origin="SYNTHETIC")
            rcpt["tenant_id"] = tenant_a
            assert (
                await icli.post(
                    "/v1/source-receipts",
                    headers={"Authorization": f"Bearer {old_i_tok}"},
                    json=rcpt,
                )
            ).status_code == 401
            assert (
                await icli.post(
                    "/v1/source-receipts",
                    headers={"Authorization": f"Bearer {new_i_tok}"},
                    json=rcpt,
                )
            ).status_code == 201

    asyncio.run(_check())
