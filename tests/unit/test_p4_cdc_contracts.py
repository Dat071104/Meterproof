"""Unit/contract checks for P4.1 Compose resource pins and Debezium outbox configuration."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
COMPOSE_PATH = ROOT / "infra" / "compose" / "compose.yaml"
CONNECTOR_TEMPLATE_PATH = ROOT / "pipelines" / "debezium" / "outbox-connector.json"


def _load_compose_text() -> str:
    return COMPOSE_PATH.read_text(encoding="utf-8")


def test_compose_has_d2_resource_caps_and_explicit_topics() -> None:
    text = _load_compose_text()
    for expected_snippet in (
        "mem_limit: 512m",
        "mem_limit: 1024m",
        "mem_limit: 1280m",
        "mem_limit: 1640m",
        "-Xms256m -Xmx512m",
        "-Xms256m -Xmx640m",
        "jobmanager.memory.process.size: 768m",
        "taskmanager.memory.process.size: 1280m",
        "parallelism.default: 1",
        'KAFKA_AUTO_CREATE_TOPICS_ENABLE: "false"',
    ):
        assert expected_snippet in text, f"missing expected compose setting: {expected_snippet}"


def test_outbox_connector_template_matches_d4_and_adr005() -> None:
    assert CONNECTOR_TEMPLATE_PATH.is_file(), "missing Debezium connector template"
    raw = json.loads(CONNECTOR_TEMPLATE_PATH.read_text(encoding="utf-8"))
    config: dict[str, Any] = raw["config"]

    assert config["connector.class"] == "io.debezium.connector.postgresql.PostgresConnector"
    assert config["plugin.name"] == "pgoutput"
    assert config["publication.autocreate.mode"] == "disabled"
    assert config["publication.name"] == "meterproof_outbox_pub"
    assert config["slot.name"] == "meterproof_outbox_slot"
    assert config["snapshot.mode"] == "initial"
    assert config["table.include.list"] == "meterproof.outbox_events"
    assert int(config["heartbeat.interval.ms"]) > 0

    assert config["key.converter"] == "org.apache.kafka.connect.json.JsonConverter"
    assert config["key.converter.schemas.enable"] == "false"
    assert config["value.converter"] == "org.apache.kafka.connect.json.JsonConverter"
    assert config["value.converter.schemas.enable"] == "false"

    transforms = [item.strip() for item in config["transforms"].split(",")]
    assert transforms == ["outbox_pre", "outbox", "outbox_post"]
    assert config["transforms.outbox_pre.type"] == "io.meterproof.connect.OutboxPreRouterSmt"
    assert config["transforms.outbox.type"] == "io.debezium.transforms.outbox.EventRouter"
    assert config["transforms.outbox_post.type"] == "io.meterproof.connect.OutboxPostRouterSmt"

    assert config["transforms.outbox.table.field.event.id"] == "source_event_id"
    assert config["transforms.outbox.route.by.field"] == "source_kind"
    assert config["transforms.outbox.table.field.event.payload"] == "payload"
    assert config["transforms.outbox.table.field.event.type"] == "event_type"
    assert config["transforms.outbox.table.expand.json.payload"] == "false"

    serialized = json.dumps(raw)
    assert "confluent" not in serialized.lower()
    assert "schema.registry" not in serialized.lower()
    assert config["database.password"] == "${METERPROOF_CDC_PG_PASSWORD}"


def test_p4_setup_and_cdc_helpers_redact_secrets_and_validate_keys() -> None:
    from tools.meterproof.p4_cdc import build_adr005_key, sanitize_connector_config

    app_key = build_adr005_key(
        tenant_id="t1",
        source_kind="APP",
        source_event_id="evt-1",
        payload={"logical_request_id": "req-1"},
    )
    assert app_key == {"tenant_id": "t1", "logical_request_id": "req-1"}

    prov_key = build_adr005_key(
        tenant_id="t1",
        source_kind="PROVIDER",
        source_event_id="evt-2",
        payload={"logical_request_id": None},
    )
    assert prov_key == {"tenant_id": "t1", "source_event_id": "evt-2"}

    inv_key = build_adr005_key(
        tenant_id="t1",
        source_kind="INVOICE",
        source_event_id="evt-3",
        payload={"logical_request_id": None, "billing_period_id": "2026-11-01_UTC"},
    )
    assert inv_key == {
        "tenant_id": "t1",
        "billing_period_id": "2026-11-01_UTC",
        "source_event_id": "evt-3",
    }

    with pytest.raises(ValueError, match="unsupported source_kind"):
        build_adr005_key(
            tenant_id="t1",
            source_kind="OTHER",
            source_event_id="evt-x",
            payload={},
        )

    sanitized = sanitize_connector_config(
        {"database.user": "mp_cdc", "database.password": "secret-pw-123"}
    )
    assert sanitized["database.user"] == "mp_cdc"
    assert sanitized["database.password"] == "<REDACTED>"
