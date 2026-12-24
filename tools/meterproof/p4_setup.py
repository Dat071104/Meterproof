"""Provision least-privilege PostgreSQL CDC/sink roles, slot, publication, and Kafka topics."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

CDC_ROLE = "meterproof_cdc_reader"
SINK_ROLE = "meterproof_stream_sink"
OUTBOX_PUBLICATION = "meterproof_outbox_pub"
OUTBOX_SLOT = "meterproof_outbox_slot"

BUSINESS_TOPICS: dict[str, str] = {
    "APP": "meterproof.app.events.v1",
    "PROVIDER": "meterproof.provider.observations.v1",
    "INVOICE": "meterproof.invoice.observations.v1",
}
HEARTBEAT_TOPIC = "__debezium-heartbeat.meterproof_cdc"
DEFAULT_TOPIC_PARTITIONS = 2
DEFAULT_RETENTION_MS = 604_800_000  # 7 days: exceeds any test/recovery horizon


def _normalize_dsn(database_url: str) -> str:
    return database_url.replace("postgresql+psycopg://", "postgresql://", 1)


def _require_secret(env_var: str, explicit: str | None) -> str:
    value = explicit if explicit is not None else os.getenv(env_var)
    if not value:
        raise ValueError(f"{env_var} must be set via environment")
    return value


def _upsert_role(
    connection: psycopg.Connection[Any],
    *,
    role_name: str,
    password: str,
    replication: bool,
    comment: str,
) -> None:
    exists = connection.execute(
        "SELECT 1 FROM pg_roles WHERE rolname = %s",
        (role_name,),
    ).fetchone()
    rep_clause = "REPLICATION" if replication else "NOREPLICATION"
    if exists is None:
        connection.execute(
            sql.SQL(
                f"CREATE ROLE {{}} LOGIN PASSWORD {{}} "
                f"NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT {rep_clause}"
            ).format(sql.Identifier(role_name), sql.Literal(password))
        )
    else:
        connection.execute(
            sql.SQL(
                f"ALTER ROLE {{}} WITH LOGIN PASSWORD {{}} "
                f"NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT {rep_clause}"
            ).format(sql.Identifier(role_name), sql.Literal(password))
        )
    connection.execute(
        sql.SQL("COMMENT ON ROLE {} IS {}").format(
            sql.Identifier(role_name),
            sql.Literal(comment),
        )
    )


def ensure_p4_database_setup(
    database_url: str,
    *,
    cdc_password: str | None = None,
    sink_password: str | None = None,
    slot_name: str = OUTBOX_SLOT,
    publication_name: str = OUTBOX_PUBLICATION,
    connector_name: str = "meterproof-outbox-connector",
    connector_url: str | None = None,
    create_cdc_slot: bool = True,
    cut_binding: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Create/update least-privilege P4 roles, pgoutput publication, and fixed slot."""
    cdc_pw = _require_secret("METERPROOF_CDC_PG_PASSWORD", cdc_password)
    sink_pw = _require_secret("METERPROOF_SINK_PG_PASSWORD", sink_password)
    dsn = _normalize_dsn(database_url)
    dbname = str(conninfo_to_dict(dsn).get("dbname") or "meterproof")

    if create_cdc_slot:
        from tools.meterproof.p4_cut_registry import assert_current

        assert_current(connector_name, cut_binding)
        with psycopg.connect(dsn) as preflight:
            existing_slot = preflight.execute(
                "SELECT 1 FROM pg_replication_slots WHERE slot_name=%s", (slot_name,)
            ).fetchone()
        if existing_slot is None:
            from tools.meterproof.p4_cdc import guard_connector_resume

            guard_connector_resume(
                dsn,
                slot_name=slot_name,
                connector_name=connector_name,
                connector_url=connector_url,
                cut_binding=cut_binding,
            )

    with psycopg.connect(dsn) as admin, admin.transaction():
        _upsert_role(
            admin,
            role_name=CDC_ROLE,
            password=cdc_pw,
            replication=True,
            comment=(
                "REPLICATION is an elevated local-lab capability required by pgoutput "
                "logical replication, not table-level WAL authorization."
            ),
        )
        _upsert_role(
            admin,
            role_name=SINK_ROLE,
            password=sink_pw,
            replication=False,
            comment="Isolated meterproof_stream JDBC sink writer with zero Core table grants.",
        )

        admin.execute("REVOKE ALL ON SCHEMA meterproof FROM PUBLIC")
        admin.execute("REVOKE ALL ON SCHEMA meterproof_stream FROM PUBLIC")
        admin.execute("REVOKE ALL ON ALL TABLES IN SCHEMA meterproof FROM PUBLIC")
        admin.execute("REVOKE ALL ON ALL TABLES IN SCHEMA meterproof_stream FROM PUBLIC")

        for role_name in (CDC_ROLE, SINK_ROLE):
            admin.execute(
                sql.SQL("REVOKE ALL ON SCHEMA meterproof FROM {}").format(sql.Identifier(role_name))
            )
            admin.execute(
                sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA meterproof FROM {}").format(
                    sql.Identifier(role_name)
                )
            )
            admin.execute(
                sql.SQL("REVOKE ALL ON SCHEMA meterproof_stream FROM {}").format(
                    sql.Identifier(role_name)
                )
            )
            admin.execute(
                sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA meterproof_stream FROM {}").format(
                    sql.Identifier(role_name)
                )
            )
            admin.execute(
                sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                    sql.Identifier(dbname),
                    sql.Identifier(role_name),
                )
            )

        admin.execute(
            sql.SQL("GRANT USAGE ON SCHEMA meterproof TO {}").format(sql.Identifier(CDC_ROLE))
        )
        admin.execute(
            sql.SQL("GRANT SELECT ON TABLE meterproof.outbox_events TO {}").format(
                sql.Identifier(CDC_ROLE)
            )
        )

        admin.execute(
            sql.SQL("GRANT USAGE ON SCHEMA meterproof_stream TO {}").format(
                sql.Identifier(SINK_ROLE)
            )
        )
        admin.execute(
            sql.SQL(
                "GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA meterproof_stream TO {}"
            ).format(sql.Identifier(SINK_ROLE))
        )
        admin.execute(
            sql.SQL(
                "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA meterproof_stream TO {}"
            ).format(sql.Identifier(SINK_ROLE))
        )

        pub_exists = admin.execute(
            "SELECT 1 FROM pg_publication WHERE pubname = %s",
            (publication_name,),
        ).fetchone()
        if pub_exists is None:
            admin.execute(
                sql.SQL("CREATE PUBLICATION {} FOR TABLE meterproof.outbox_events").format(
                    sql.Identifier(publication_name)
                )
            )

    if not create_cdc_slot:
        return {
            "database": dbname,
            "cdc_role": CDC_ROLE,
            "sink_role": SINK_ROLE,
            "slot_provisioned": False,
        }

    with psycopg.connect(dsn, autocommit=True) as admin_slot:
        slot_exists = admin_slot.execute(
            "SELECT 1 FROM pg_replication_slots WHERE slot_name = %s",
            (slot_name,),
        ).fetchone()
        if slot_exists is None:
            from tools.meterproof.p4_cdc import guard_connector_resume

            guard_connector_resume(
                dsn,
                slot_name=slot_name,
                connector_name=connector_name,
                connector_url=connector_url,
                cut_binding=cut_binding,
            )
            admin_slot.execute(
                "SELECT pg_create_logical_replication_slot(%s, 'pgoutput')",
                (slot_name,),
            )

    return {
        "database": dbname,
        "cdc_role": CDC_ROLE,
        "sink_role": SINK_ROLE,
        "publication_name": publication_name,
        "slot_name": slot_name,
    }


def ensure_p4_kafka_topics(
    compose_file: str | Path,
    *,
    topics: Sequence[str] | None = None,
    partitions: int = DEFAULT_TOPIC_PARTITIONS,
    retention_ms: int = DEFAULT_RETENTION_MS,
    retention_bytes: int | None = None,
) -> list[str]:
    """Pre-create non-compacted business topics with explicit partitions and retention."""
    selected = list(topics) if topics is not None else [*BUSINESS_TOPICS.values(), HEARTBEAT_TOPIC]
    for topic in selected:
        topic_partitions = 1 if topic == HEARTBEAT_TOPIC else partitions
        command = [
            "docker",
            "compose",
            "-f",
            str(compose_file),
            "exec",
            "-T",
            "kafka",
            "/opt/kafka/bin/kafka-topics.sh",
            "--bootstrap-server",
            "kafka:9092",
            "--create",
            "--if-not-exists",
            "--topic",
            topic,
            "--partitions",
            str(topic_partitions),
            "--replication-factor",
            "1",
            "--config",
            "cleanup.policy=delete",
            "--config",
            f"retention.ms={retention_ms}",
        ]
        if retention_bytes is not None:
            command += ["--config", f"retention.bytes={retention_bytes}"]
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise RuntimeError(
                f"failed creating topic {topic}: {result.stdout.strip()} {result.stderr.strip()}"
            )
    return selected
