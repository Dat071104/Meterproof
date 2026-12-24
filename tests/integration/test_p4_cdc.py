"""Opt-in P4.1 Debezium snapshot+WAL, privileges, raw probe, and slot-loss tests."""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.types.json import Jsonb

from services.durable_worker.worker import process_event_once
from services.ingestion_api.auth import APIClient, ProviderBinding
from services.ingestion_api.contracts import canonical_payload_sha256
from services.ingestion_api.storage import ingest_receipt

ROOT = Path(__file__).resolve().parents[2]
COMPOSE_FILE = ROOT / "infra" / "compose" / "compose.yaml"
DB_DIR = ROOT / "infra" / "db"
DATABASE_URL = os.getenv(
    "METERPROOF_DATABASE_URL",
    "postgresql://meterproof_local:meterproof_local_only@127.0.0.1:54329/meterproof",
).replace("postgresql+psycopg://", "postgresql://", 1)

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("METERPROOF_DB_SMOKE") != "1",
        reason="set METERPROOF_DB_SMOKE=1 to run against the local Compose database",
    ),
]


def _seed_outbox_row(connection: psycopg.Connection[Any], tenant_id: str, event_id: str) -> str:
    payload = {
        "schema_version": "1",
        "source_receipt_id": f"rcpt-{event_id}",
        "source_event_id": event_id,
        "origin": "SYNTHETIC",
        "source_kind": "APP",
        "tenant_id": tenant_id,
        "logical_request_id": f"req-{event_id}",
        "provider_attempt_id": f"att-{event_id}",
        "occurred_at": "2026-11-10T00:00:00Z",
        "first_observed_at": "2026-11-10T00:00:01Z",
        "outcome": "APP_OBSERVED_SUCCESS",
        "redaction_status": "SANITIZED",
    }
    digest = canonical_payload_sha256(payload)
    connection.execute(
        "INSERT INTO meterproof.outbox_events "
        "(tenant_id, source_kind, source_event_id, aggregate_id, event_type, payload, payload_sha256) "
        "VALUES (%s, 'APP', %s, %s, 'source.received', %s, %s)",
        (tenant_id, event_id, payload["logical_request_id"], Jsonb(payload), digest),
    )
    return digest


def test_0009_outbox_immutability_and_worker_bookkeeping(monkeypatch: pytest.MonkeyPatch) -> None:
    tenant_id = f"p41-outbox-{uuid4().hex[:12]}"
    event_id = f"evt-{uuid4().hex[:12]}"
    with psycopg.connect(DATABASE_URL) as connection:
        _seed_outbox_row(connection, tenant_id, event_id)

        with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState), connection.transaction():
            connection.execute(
                "DELETE FROM meterproof.outbox_events WHERE tenant_id = %s AND source_event_id = %s",
                (tenant_id, event_id),
            )

        for column, value in (
            ("tenant_id", "other-tenant"),
            ("source_kind", "PROVIDER"),
            ("source_event_id", f"other-{event_id}"),
            ("aggregate_id", "other-agg"),
            ("invoice_import_id", None),
            ("event_type", "other.event"),
            ("payload", Jsonb({"tampered": True})),
            ("payload_sha256", "b" * 64),
            ("created_at", "2026-11-10T00:00:00Z"),
        ):
            # Also verify non-null invoice_import_id transition is blocked alongside created_at.
            test_val = "imp-tampered" if column == "invoice_import_id" else value
            with (
                pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState),
                connection.transaction(),
            ):
                connection.execute(
                    sql.SQL(
                        "UPDATE meterproof.outbox_events SET {} = %s "
                        "WHERE tenant_id = %s AND source_event_id = %s"
                    ).format(sql.Identifier(column)),
                    (test_val, tenant_id, event_id),
                )

        # Bookkeeping columns used by services/durable_worker/worker.py remain updatable.
        with connection.transaction():
            connection.execute(
                "UPDATE meterproof.outbox_events "
                "SET status = 'LEASED', attempt_count = 1, error_class = 'TransientTest', "
                "available_at = now() - interval '1 second', processed_at = NULL "
                "WHERE tenant_id = %s AND source_kind = 'APP' AND source_event_id = %s",
                (tenant_id, event_id),
            )
            connection.execute(
                "UPDATE meterproof.outbox_events "
                "SET status = 'PENDING', error_class = NULL "
                "WHERE tenant_id = %s AND source_kind = 'APP' AND source_event_id = %s",
                (tenant_id, event_id),
            )

    monkeypatch.setenv("METERPROOF_DATABASE_URL", DATABASE_URL)
    assert process_event_once(
        tenant_id=tenant_id,
        source_kind="APP",
        source_event_id=event_id,
        worker_id="p41-bookkeeping-worker",
    )


def test_p4_setup_provisions_least_privilege_roles_and_denies_core_writes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tools.meterproof.p4_setup import (
        CDC_ROLE,
        OUTBOX_PUBLICATION,
        SINK_ROLE,
        ensure_p4_database_setup,
    )

    cdc_pw = f"cdc_pw_{uuid4().hex}"
    sink_pw = f"sink_pw_{uuid4().hex}"
    monkeypatch.setenv("METERPROOF_CDC_PG_PASSWORD", cdc_pw)
    monkeypatch.setenv("METERPROOF_SINK_PG_PASSWORD", sink_pw)

    ensure_p4_database_setup(DATABASE_URL)

    with psycopg.connect(DATABASE_URL) as admin:
        role_rows = admin.execute(
            "SELECT rolname, rolsuper, rolcreatedb, rolcreaterole, rolinherit, rolreplication "
            "FROM pg_roles WHERE rolname = ANY(%s) ORDER BY rolname",
            ([CDC_ROLE, SINK_ROLE],),
        ).fetchall()
        assert role_rows == [
            (CDC_ROLE, False, False, False, False, True),
            (SINK_ROLE, False, False, False, False, False),
        ]
        pub_tables = admin.execute(
            "SELECT schemaname, tablename FROM pg_publication_tables WHERE pubname = %s",
            (OUTBOX_PUBLICATION,),
        ).fetchall()
        assert pub_tables == [("meterproof", "outbox_events")]

    base = DATABASE_URL.split("://", 1)[1].split("@", 1)[1]
    cdc_dsn = f"postgresql://{CDC_ROLE}:{cdc_pw}@{base}"
    sink_dsn = f"postgresql://{SINK_ROLE}:{sink_pw}@{base}"

    with psycopg.connect(cdc_dsn) as cdc_conn:
        cdc_conn.execute("SELECT count(*) FROM meterproof.outbox_events").fetchone()
        for denied_sql in (
            "SELECT count(*) FROM meterproof.source_receipts",
            "SELECT count(*) FROM meterproof.verification_decisions",
            "SELECT count(*) FROM meterproof.report_versions",
            "SELECT count(*) FROM meterproof.report_pointers",
            "SELECT count(*) FROM meterproof_stream.stream_inbox",
            "DELETE FROM meterproof.outbox_events WHERE false",
            "INSERT INTO meterproof.source_receipts DEFAULT VALUES",
            "INSERT INTO meterproof.verification_decisions DEFAULT VALUES",
            "INSERT INTO meterproof.report_versions DEFAULT VALUES",
            "UPDATE meterproof.report_pointers SET pointer_version = pointer_version WHERE false",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege), cdc_conn.transaction():
                cdc_conn.execute(denied_sql)

    with psycopg.connect(sink_dsn) as sink_conn:
        sink_conn.execute("SELECT count(*) FROM meterproof_stream.stream_inbox").fetchone()
        sink_conn.execute("SELECT count(*) FROM meterproof_stream.stream_candidates").fetchone()
        sink_conn.execute("SELECT count(*) FROM meterproof_stream.sink_commit_receipts").fetchone()
        for denied_sql in (
            "SELECT count(*) FROM meterproof.source_receipts",
            "SELECT count(*) FROM meterproof.outbox_events",
            "SELECT count(*) FROM meterproof.verification_decisions",
            "SELECT count(*) FROM meterproof.report_versions",
            "SELECT count(*) FROM meterproof.report_pointers",
            "INSERT INTO meterproof.source_receipts DEFAULT VALUES",
            "INSERT INTO meterproof.verification_decisions DEFAULT VALUES",
            "INSERT INTO meterproof.report_versions DEFAULT VALUES",
            "UPDATE meterproof.report_pointers SET pointer_version = pointer_version WHERE false",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege), sink_conn.transaction():
                sink_conn.execute(denied_sql)


@pytest.mark.skipif(
    os.getenv("METERPROOF_CDC_SMOKE") != "1",
    reason="set METERPROOF_CDC_SMOKE=1 to run live Kafka/Debezium Connect tests",
)
def test_debezium_snapshot_wal_keys_bookkeeping_filter_and_restart_resume(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tools.meterproof.p4_cdc import (
        CONNECTOR_NAME,
        consume_topic_records,
        delete_connector_if_exists,
        deploy_outbox_connector,
        fetch_connector_status,
        wait_for_topic_records,
    )
    from tools.meterproof.p4_setup import (
        BUSINESS_TOPICS,
        CDC_ROLE,
        OUTBOX_SLOT,
        ensure_p4_database_setup,
        ensure_p4_kafka_topics,
    )

    cdc_pw = os.environ["METERPROOF_CDC_PG_PASSWORD"]
    sink_pw = os.environ["METERPROOF_SINK_PG_PASSWORD"]
    monkeypatch.setenv("METERPROOF_CDC_PG_PASSWORD", cdc_pw)
    monkeypatch.setenv("METERPROOF_SINK_PG_PASSWORD", sink_pw)

    delete_connector_if_exists(CONNECTOR_NAME, clear_offsets=True)
    ensure_p4_database_setup(DATABASE_URL)
    ensure_p4_kafka_topics(str(COMPOSE_FILE))

    tenant_id = f"p41-live-{uuid4().hex[:10]}"
    client = APIClient(tenant_id, ProviderBinding("openrouter", "openrouter-sandbox-01"))
    logical_id = f"req-{uuid4().hex[:10]}"
    attempt_id = f"att-{uuid4().hex[:10]}"
    generation_id = f"gen-{uuid4().hex[:10]}"

    snap_app_evt = f"snap-app-{uuid4().hex[:8]}"
    snap_prov_evt = f"snap-prov-{uuid4().hex[:8]}"
    snap_inv_evt = f"snap-inv-{uuid4().hex[:8]}"
    inv_import_id = f"imp-{uuid4().hex[:8]}"

    snap_app_receipt = {
        "schema_version": "1",
        "source_receipt_id": f"rcpt-{snap_app_evt}",
        "source_event_id": snap_app_evt,
        "origin": "SYNTHETIC",
        "source_kind": "APP",
        "tenant_id": tenant_id,
        "logical_request_id": logical_id,
        "provider_attempt_id": attempt_id,
        "provider_generation_id": None,
        "occurred_at": "2026-11-10T01:00:00Z",
        "first_observed_at": "2026-11-10T01:00:01Z",
        "outcome": "APP_OBSERVED_SUCCESS",
        "redaction_status": "SANITIZED",
    }
    snap_prov_receipt = {
        "schema_version": "1",
        "source_receipt_id": f"rcpt-{snap_prov_evt}",
        "source_event_id": snap_prov_evt,
        "origin": "SYNTHETIC",
        "source_kind": "PROVIDER",
        "tenant_id": tenant_id,
        "logical_request_id": logical_id,
        "provider_attempt_id": attempt_id,
        "provider_generation_id": generation_id,
        "occurred_at": "2026-11-10T01:00:02Z",
        "first_observed_at": "2026-11-10T01:00:03Z",
        "outcome": "PROVIDER_CONFIRMED_BILLED",
        "known_provider_cost_usd": "0.012000000000",
        "provider_amount_evidence_id": f"ev-{snap_prov_evt}",
        "redaction_status": "SANITIZED",
    }
    snap_inv_receipt = {
        "schema_version": "1",
        "source_receipt_id": f"rcpt-{snap_inv_evt}",
        "source_event_id": snap_inv_evt,
        "origin": "SYNTHETIC",
        "source_kind": "INVOICE",
        "tenant_id": tenant_id,
        "logical_request_id": None,
        "provider_attempt_id": None,
        "provider_generation_id": None,
        "known_provider_cost_usd": None,
        "provider_amount_evidence_id": None,
        "occurred_at": "2026-11-10T01:00:04Z",
        "first_observed_at": "2026-11-10T01:00:05Z",
        "outcome": "INVOICE_OBSERVED",
        "billing_period_id": "2026-11-01_UTC",
        "source_reference": f"inv-line-{snap_inv_evt}",
        "invoice_amount_usd": "0.050000000000",
        "redaction_status": "SANITIZED",
    }

    ingest_receipt(snap_app_receipt, client)
    ingest_receipt(snap_prov_receipt, client)
    with psycopg.connect(DATABASE_URL) as admin, admin.transaction():
        admin.execute(
            "INSERT INTO meterproof.invoice_imports "
            "(tenant_id, invoice_import_id, billing_period_id, origin, export_sha256, first_observed_at) "
            "VALUES (%s, %s, '2026-11-01_UTC', 'SYNTHETIC', %s, '2026-11-10T01:00:05Z')",
            (tenant_id, inv_import_id, "c" * 64),
        )
        admin.execute(
            "INSERT INTO meterproof.outbox_events "
            "(tenant_id, source_kind, source_event_id, aggregate_id, invoice_import_id, "
            "event_type, payload, payload_sha256) "
            "VALUES (%s, 'INVOICE', %s, %s, %s, 'source.received', %s, %s)",
            (
                tenant_id,
                snap_inv_evt,
                inv_import_id,
                inv_import_id,
                Jsonb(snap_inv_receipt),
                canonical_payload_sha256(snap_inv_receipt),
            ),
        )

    deploy_outbox_connector(cdc_user=CDC_ROLE, cdc_password=cdc_pw)
    status = fetch_connector_status(CONNECTOR_NAME)
    assert status["connector"]["state"] == "RUNNING"
    assert status["tasks"][0]["state"] == "RUNNING"

    snap_app_records = wait_for_topic_records(
        str(COMPOSE_FILE),
        BUSINESS_TOPICS["APP"],
        lambda r: r["value"]["source_identity"]["source_event_id"] == snap_app_evt,
    )
    snap_prov_records = wait_for_topic_records(
        str(COMPOSE_FILE),
        BUSINESS_TOPICS["PROVIDER"],
        lambda r: r["value"]["source_identity"]["source_event_id"] == snap_prov_evt,
    )
    snap_inv_records = wait_for_topic_records(
        str(COMPOSE_FILE),
        BUSINESS_TOPICS["INVOICE"],
        lambda r: r["value"]["source_identity"]["source_event_id"] == snap_inv_evt,
    )

    rec_app = snap_app_records[-1]
    rec_prov = snap_prov_records[-1]
    rec_inv = snap_inv_records[-1]

    assert rec_app["key"] == {"tenant_id": tenant_id, "logical_request_id": logical_id}
    assert rec_prov["key"] == {"tenant_id": tenant_id, "source_event_id": snap_prov_evt}
    assert rec_inv["key"] == {
        "tenant_id": tenant_id,
        "billing_period_id": "2026-11-01_UTC",
        "source_event_id": snap_inv_evt,
    }
    assert "provider_generation_id" in rec_app["value"]["payload"]
    assert rec_app["value"]["payload"]["provider_generation_id"] is None
    assert rec_inv["value"]["payload"]["logical_request_id"] is None
    assert rec_app["value"]["source_identity"]["event_type"] == "source.received"
    assert rec_app["value"]["debezium"]["op"] == "r"
    assert rec_app["value"]["debezium"]["snapshot"] in {
        "true",
        "first",
        "first_in_data_collection",
        "last",
        "last_in_data_collection",
    }
    if rec_app["value"]["debezium"]["tx_id"] is None:
        assert rec_app["value"]["debezium"]["tx_id_provenance"] == "unavailable_in_snapshot"
    else:
        assert isinstance(rec_app["value"]["debezium"]["tx_id"], int)
        assert rec_app["value"]["debezium"]["tx_id_provenance"] == "source.txId"
    if rec_app["value"]["debezium"]["lsn"] is None:
        assert rec_app["value"]["debezium"]["lsn_provenance"] == "unavailable_in_snapshot"
    else:
        assert isinstance(rec_app["value"]["debezium"]["lsn"], int)
        assert rec_app["value"]["debezium"]["lsn_provenance"] == "source.lsn"

    # Worker bookkeeping UPDATE must be filtered before the router (0 new business messages).
    before_counts = {
        kind: len(
            [
                r
                for r in consume_topic_records(str(COMPOSE_FILE), topic)
                if r["value"] is not None
                and r["value"]["source_identity"]["tenant_id"] == tenant_id
            ]
        )
        for kind, topic in BUSINESS_TOPICS.items()
    }
    monkeypatch.setenv("METERPROOF_DATABASE_URL", DATABASE_URL)
    assert process_event_once(
        tenant_id=tenant_id,
        source_kind="APP",
        source_event_id=snap_app_evt,
        worker_id="p41-filter-check",
    )
    time.sleep(3)
    after_bookkeeping_counts = {
        kind: len(
            [
                r
                for r in consume_topic_records(str(COMPOSE_FILE), topic)
                if r["value"] is not None
                and r["value"]["source_identity"]["tenant_id"] == tenant_id
            ]
        )
        for kind, topic in BUSINESS_TOPICS.items()
    }
    assert after_bookkeeping_counts == before_counts

    # Live WAL INSERTs (op='c', non-null lsn and tx_id).
    wal_app_evt = f"wal-app-{uuid4().hex[:8]}"
    wal_app_receipt = dict(
        snap_app_receipt,
        source_receipt_id=f"rcpt-{wal_app_evt}",
        source_event_id=wal_app_evt,
        outcome="APP_OBSERVED_FAILURE",
    )
    ingest_receipt(wal_app_receipt, client)
    wal_records = wait_for_topic_records(
        str(COMPOSE_FILE),
        BUSINESS_TOPICS["APP"],
        lambda r: r["value"]["source_identity"]["source_event_id"] == wal_app_evt,
    )
    rec_wal = wal_records[-1]
    assert rec_wal["value"]["debezium"]["op"] == "c"
    assert rec_wal["value"]["debezium"]["snapshot"] == "false"
    assert isinstance(rec_wal["value"]["debezium"]["lsn"], int)
    assert isinstance(rec_wal["value"]["debezium"]["tx_id"], int)

    # Kill Connect mid-stream, write a new WAL event while Connect is down, restart and verify resume.
    subprocess.run(
        ["docker", "compose", "-f", str(COMPOSE_FILE), "--profile", "cdc", "kill", "connect"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    mid_down_evt = f"wal-down-{uuid4().hex[:8]}"
    mid_down_receipt = dict(
        snap_app_receipt,
        source_receipt_id=f"rcpt-{mid_down_evt}",
        source_event_id=mid_down_evt,
        outcome="UNKNOWN_PROVIDER_OUTCOME",
        provider_attempt_id=f"att-{mid_down_evt}",
    )
    ingest_receipt(mid_down_receipt, client)

    subprocess.run(
        [
            "docker",
            "compose",
            "-f",
            str(COMPOSE_FILE),
            "--profile",
            "cdc",
            "up",
            "-d",
            "--wait",
            "connect",
        ],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    resumed_records = wait_for_topic_records(
        str(COMPOSE_FILE),
        BUSINESS_TOPICS["APP"],
        lambda r: r["value"]["source_identity"]["source_event_id"] == mid_down_evt,
        timeout_seconds=60,
    )
    rec_resumed = resumed_records[-1]
    assert rec_resumed["value"]["debezium"]["op"] == "c"
    assert rec_resumed["value"]["debezium"]["snapshot"] == "false"

    # Verify slot exists and remained active without re-snapshotting tenant's initial event.
    all_tenant_app = [
        r
        for r in consume_topic_records(str(COMPOSE_FILE), BUSINESS_TOPICS["APP"])
        if r["value"] is not None and r["value"]["source_identity"]["tenant_id"] == tenant_id
    ]
    assert [r["value"]["source_identity"]["source_event_id"] for r in all_tenant_app].count(
        snap_app_evt
    ) == 1
    with psycopg.connect(DATABASE_URL) as admin:
        slot = admin.execute(
            "SELECT active, confirmed_flush_lsn::text FROM pg_replication_slots WHERE slot_name = %s",
            (OUTBOX_SLOT,),
        ).fetchone()
    assert slot is not None and slot[0] is True and slot[1] is not None

    golden_dir = Path(
        os.getenv("METERPROOF_WAVE06_ARTIFACTS", r"D:\DATA_ENGINEER\METERPROOF\.meterproof\wave06")
    )
    golden_dir.mkdir(parents=True, exist_ok=True)
    (golden_dir / "p41-golden-captures.json").write_text(
        json.dumps(
            {
                "snapshot_app": rec_app,
                "snapshot_provider": rec_prov,
                "snapshot_invoice_no_logical": rec_inv,
                "wal_insert_app": rec_wal,
                "wal_post_kill_resume_app": rec_resumed,
                "slot_confirmed_flush_lsn": slot[1],
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )


@pytest.mark.skipif(
    os.getenv("METERPROOF_CDC_SMOKE") != "1",
    reason="set METERPROOF_CDC_SMOKE=1 to run live Kafka/Debezium Connect tests",
)
def test_isolated_raw_probe_insert_update_delete_tombstone() -> None:
    from tools.meterproof.p4_cdc import run_isolated_raw_probe

    events = run_isolated_raw_probe(DATABASE_URL, str(COMPOSE_FILE))
    ops = [e["op"] for e in events if not e["tombstone"]]
    assert "c" in ops
    assert "u" in ops
    assert "d" in ops
    assert any(e["tombstone"] for e in events)


@pytest.mark.skipif(
    os.getenv("METERPROOF_CDC_SMOKE") != "1",
    reason="set METERPROOF_CDC_SMOKE=1 to run live Kafka/Debezium Connect tests",
)
def test_scratch_slot_loss_refuses_resume_and_recovers_with_fresh_cut() -> None:
    from tools.meterproof.p4_cdc import SlotLostError, run_scratch_slot_loss_drill

    result = run_scratch_slot_loss_drill(
        DATABASE_URL,
        str(COMPOSE_FILE),
        scratch_connector=os.environ["METERPROOF_P4_SCRATCH_CONNECTOR"],
    )
    assert result["refused_error"] == SlotLostError.__name__
    assert result["fresh_recovery_verified"] is True

    assert result["retired_preflight_refused"] is True
    assert result["retired_setup_and_deploy_refused"] is True
    assert result["new_generation_preflight_accepted"] is True
    target = os.getenv("METERPROOF_WAVE06_ARTIFACTS")
    if target:
        Path(target, "fix2-retirement-live.json").write_text(json.dumps(result, indent=2))
