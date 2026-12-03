"""Opt-in P4.2 CDC identities, dead-letter rejection, Kafka expiry, pause/resume, and probe DDL tests."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any
from uuid import uuid4

import psycopg
import pytest

from services.ingestion_api.auth import APIClient, ProviderBinding
from services.ingestion_api.contracts import canonical_payload_sha256
from services.ingestion_api.storage import ingest_receipt

ROOT = Path(__file__).resolve().parents[2]
COMPOSE_FILE = ROOT / "infra" / "compose" / "compose.yaml"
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


def _sink_dsn() -> str:
    from tools.meterproof.p4_setup import SINK_ROLE

    sink_pw = os.environ["METERPROOF_SINK_PG_PASSWORD"]
    host_part = DATABASE_URL.split("://", 1)[1].split("@", 1)[1]
    return f"postgresql://{SINK_ROLE}:{sink_pw}@{host_part}"


def test_raw_delivery_audit_duplicate_and_dead_letter_guards(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tools.meterproof.p4_identities import (
        EnvelopeValidationError,
        record_raw_delivery_audit,
    )
    from tools.meterproof.p4_setup import ensure_p4_database_setup

    cdc_pw = os.getenv("METERPROOF_CDC_PG_PASSWORD") or f"cdc_{uuid4().hex}"
    sink_pw = os.getenv("METERPROOF_SINK_PG_PASSWORD") or f"sink_{uuid4().hex}"
    monkeypatch.setenv("METERPROOF_CDC_PG_PASSWORD", cdc_pw)
    monkeypatch.setenv("METERPROOF_SINK_PG_PASSWORD", sink_pw)
    ensure_p4_database_setup(DATABASE_URL)

    tenant_id = f"p42-audit-{uuid4().hex[:10]}"
    client = APIClient(tenant_id, ProviderBinding("openrouter", "openrouter-sandbox-01"))
    logical_id = f"req-{uuid4().hex[:8]}"
    attempt_id = f"att-{uuid4().hex[:8]}"
    event_id = f"evt-{uuid4().hex[:8]}"
    receipt = {
        "schema_version": "1",
        "source_receipt_id": f"rcpt-{event_id}",
        "source_event_id": event_id,
        "origin": "SYNTHETIC",
        "source_kind": "APP",
        "tenant_id": tenant_id,
        "logical_request_id": logical_id,
        "provider_attempt_id": attempt_id,
        "provider_generation_id": None,
        "occurred_at": "2026-11-10T02:00:00Z",
        "first_observed_at": "2026-11-10T02:00:01Z",
        "outcome": "APP_OBSERVED_SUCCESS",
        "redaction_status": "SANITIZED",
    }
    ingest_receipt(receipt, client)
    digest = canonical_payload_sha256(receipt)

    with psycopg.connect(DATABASE_URL) as admin:
        attempts_before = admin.execute(
            "SELECT count(*) FROM meterproof.provider_attempts WHERE tenant_id = %s",
            (tenant_id,),
        ).fetchone()
        assert attempts_before == (1,)

    execution_id = f"exec-{uuid4().hex[:10]}"
    envelope: dict[str, Any] = {
        "envelope_schema": "meterproof.cdc.transport.v1",
        "source_identity": {
            "tenant_id": tenant_id,
            "source_kind": "APP",
            "source_event_id": event_id,
            "event_type": "source.received",
            "payload_sha256": digest,
            "invoice_import_id": None,
        },
        "debezium": {
            "op": "c",
            "snapshot": "false",
            "lsn": 12345,
            "lsn_provenance": "source.lsn",
            "tx_id": 99,
            "tx_id_provenance": "source.txId",
            "ts_ms": 1796270100000,
        },
        "payload": receipt,
        "extensible_transport_note": "ignored-with-audit",
    }

    with psycopg.connect(_sink_dsn()) as sink_conn:
        r1 = record_raw_delivery_audit(
            sink_conn,
            execution_id=execution_id,
            read_attempt_id="attempt-1",
            topic="meterproof.app.events.v1",
            partition=0,
            kafka_offset=10,
            raw_value=envelope,
            in_scope=True,
            duplicate=False,
        )
        r2 = record_raw_delivery_audit(
            sink_conn,
            execution_id=execution_id,
            read_attempt_id="attempt-2",
            topic="meterproof.app.events.v1",
            partition=0,
            kafka_offset=11,
            raw_value=envelope,
            in_scope=True,
            duplicate=True,
        )
        assert r1["disposition"] == "ADMITTED"
        assert r2["disposition"] == "DUPLICATE_DELIVERY"

        bad_receipt = dict(receipt, unexpected_field="forbid-me")
        bad_envelope = dict(
            envelope,
            source_identity=dict(
                envelope["source_identity"], payload_sha256=canonical_payload_sha256(bad_receipt)
            ),
            payload=bad_receipt,
        )
        with pytest.raises(EnvelopeValidationError):
            record_raw_delivery_audit(
                sink_conn,
                execution_id=execution_id,
                read_attempt_id="attempt-bad",
                topic="meterproof.app.events.v1",
                partition=0,
                kafka_offset=12,
                raw_value=bad_envelope,
                in_scope=True,
                duplicate=False,
            )

        audit_count = sink_conn.execute(
            "SELECT count(*) FROM meterproof_stream.raw_delivery_audit WHERE execution_id = %s",
            (execution_id,),
        ).fetchone()
        dl_count = sink_conn.execute(
            "SELECT count(*) FROM meterproof_stream.stream_dead_letters WHERE execution_id = %s",
            (execution_id,),
        ).fetchone()
        assert audit_count == (3,)
        assert dl_count == (1,)

    with psycopg.connect(DATABASE_URL) as admin:
        attempts_after = admin.execute(
            "SELECT count(*) FROM meterproof.provider_attempts WHERE tenant_id = %s",
            (tenant_id,),
        ).fetchone()
        assert attempts_after == (1,)


@pytest.mark.skipif(
    os.getenv("METERPROOF_CDC_SMOKE") != "1",
    reason="set METERPROOF_CDC_SMOKE=1 to run live Kafka/Debezium Connect tests",
)
def test_scratch_kafka_expiry_blocks_without_fallback() -> None:
    from tools.meterproof.p4_identities import (
        OffsetUnavailableError,
        run_scratch_kafka_expiry_drill,
    )

    result = run_scratch_kafka_expiry_drill(str(COMPOSE_FILE))
    assert result["refused_error"] == OffsetUnavailableError.__name__
    assert result["log_start_offset"] > result["required_start_offset"]
    out_dir = Path(
        os.getenv("METERPROOF_WAVE06_ARTIFACTS", r"D:\DATA_ENGINEER\METERPROOF\.meterproof\wave06")
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "p42-kafka-expiry.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


@pytest.mark.skipif(
    os.getenv("METERPROOF_CDC_SMOKE") != "1",
    reason="set METERPROOF_CDC_SMOKE=1 to run live Kafka/Debezium Connect tests",
)
def test_capped_downstream_pause_resume_and_wal_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tools.meterproof.p4_identities import run_capped_pause_resume_drill

    assert os.getenv("METERPROOF_CDC_PG_PASSWORD")
    assert os.getenv("METERPROOF_SINK_PG_PASSWORD")
    result = run_capped_pause_resume_drill(DATABASE_URL, str(COMPOSE_FILE))
    assert result["budget"]["max_rows"] == 10
    assert result["retained_wal_during_pause_bytes"] > 0
    assert result["lag_observed_rows"] == 10
    assert result["recovered_without_gap"] is True
    assert result["aborted"] is False
    out_dir = Path(
        os.getenv("METERPROOF_WAVE06_ARTIFACTS", r"D:\DATA_ENGINEER\METERPROOF\.meterproof\wave06")
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "p42-retention-metrics.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


@pytest.mark.skipif(
    os.getenv("METERPROOF_CDC_SMOKE") != "1",
    reason="set METERPROOF_CDC_SMOKE=1 to run live Kafka/Debezium Connect tests",
)
def test_probe_additive_ddl_transport_only_scope() -> None:
    from tools.meterproof.p4_identities import run_probe_additive_ddl_test

    result = run_probe_additive_ddl_test(DATABASE_URL, str(COMPOSE_FILE))
    assert result["scope"] == "transport_only_probe"
    assert result["pre_ddl_captured"] is True
    assert result["post_ddl_captured"] is True
    assert result["post_ddl_extra_field_present"] is True
