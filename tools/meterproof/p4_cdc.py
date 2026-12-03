"""Debezium Connect orchestration, Kafka topic inspection, raw probe, and slot-loss drills."""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

from tools.meterproof import p4_cut_registry
from tools.meterproof.p4_offset_store import read_internal_connect_offsets
from tools.meterproof.p4_setup import (
    CDC_ROLE,
    ensure_p4_kafka_topics,
)

ROOT = Path(__file__).resolve().parents[2]
CONNECTOR_TEMPLATE = ROOT / "pipelines" / "debezium" / "outbox-connector.json"
CONNECTOR_NAME = "meterproof-outbox-connector"
_FIELD_SEP = "|MPSEP|"


class SlotLostError(RuntimeError):
    """Replication slot is missing or invalidated while Connect offsets remain."""


def _normalize_dsn(database_url: str) -> str:
    return database_url.replace("postgresql+psycopg://", "postgresql://", 1)


def _connect_url(explicit: str | None = None) -> str:
    if explicit:
        return explicit.rstrip("/")
    port = os.getenv("METERPROOF_CONNECT_PORT", "8083")
    return f"http://127.0.0.1:{port}"


def build_adr005_key(
    *,
    tenant_id: str,
    source_kind: str,
    source_event_id: str,
    payload: Mapping[str, Any],
) -> dict[str, str]:
    """Construct the canonical ADR-005 composite Kafka key for a source receipt."""
    if not tenant_id or not source_event_id:
        raise ValueError("tenant_id and source_event_id are required")
    if source_kind == "APP":
        logical_request_id = payload.get("logical_request_id")
        if not isinstance(logical_request_id, str) or not logical_request_id:
            raise ValueError("APP receipt requires non-empty logical_request_id")
        return {"tenant_id": tenant_id, "logical_request_id": logical_request_id}
    if source_kind == "PROVIDER":
        return {"tenant_id": tenant_id, "source_event_id": source_event_id}
    if source_kind == "INVOICE":
        billing_period_id = payload.get("billing_period_id")
        if not isinstance(billing_period_id, str) or not billing_period_id:
            raise ValueError("INVOICE receipt requires non-empty billing_period_id")
        return {
            "tenant_id": tenant_id,
            "billing_period_id": billing_period_id,
            "source_event_id": source_event_id,
        }
    raise ValueError(f"unsupported source_kind: {source_kind}")


def sanitize_connector_config(config: Mapping[str, Any]) -> dict[str, Any]:
    """Return a copy of connector config with password/secret fields redacted."""
    redacted: dict[str, Any] = {}
    for key, value in config.items():
        lowered = key.lower()
        if any(marker in lowered for marker in ("password", "secret", "token", "apikey")):
            redacted[key] = "<REDACTED>"
        else:
            redacted[key] = value
    return redacted


def _http_json(
    method: str,
    url: str,
    body: Mapping[str, Any] | None = None,
    *,
    timeout: float = 10.0,
) -> tuple[int, Any]:
    data = None if body is None else json.dumps(body).encode("utf-8")
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = Request(url, data=data, headers=headers, method=method)
    try:
        with urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, (json.loads(raw) if raw.strip() else None)
    except HTTPError as err:
        raw = err.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw) if raw.strip() else None
        except json.JSONDecodeError:
            parsed = raw
        return err.code, parsed


def fetch_connector_status(
    connector_name: str, *, connector_url: str | None = None
) -> dict[str, Any]:
    base = _connect_url(connector_url)
    code, payload = _http_json("GET", f"{base}/connectors/{connector_name}/status")
    if code != 200 or not isinstance(payload, dict):
        raise RuntimeError(f"connector status check failed ({code}): {payload}")
    return payload


def fetch_connector_offsets(
    connector_name: str, *, connector_url: str | None = None
) -> list[dict[str, Any]]:
    base = _connect_url(connector_url)
    code, payload = _http_json("GET", f"{base}/connectors/{connector_name}/offsets")
    if code != 200 or not isinstance(payload, dict):
        raise RuntimeError(f"connector offsets fetch failed ({code}): {payload}")
    offsets = payload.get("offsets")
    if not isinstance(offsets, list):
        raise TypeError(f"unexpected offsets payload: {payload}")
    return offsets


def retained_offsets(
    connector_name: str, *, connector_url: str | None = None
) -> list[dict[str, Any]]:
    """REST404 requires an internal offset-store scan; errors never mean fresh."""
    try:
        code, payload = _http_json(
            "GET", f"{_connect_url(connector_url)}/connectors/{connector_name}/offsets"
        )
    except OSError as error:
        raise SlotLostError(
            "cannot establish retained offsets; refusing initialization/resume"
        ) from error
    if code == 404:
        try:
            return read_internal_connect_offsets(connector_name)
        except RuntimeError as error:
            raise SlotLostError(
                "connector configuration absent but retained namespace unproven"
            ) from error
    if code != 200 or not isinstance(payload, dict) or not isinstance(payload.get("offsets"), list):
        raise SlotLostError("cannot establish retained offsets; refusing initialization/resume")
    return payload["offsets"]


def guard_connector_resume(
    database_url: str,
    *,
    slot_name: str,
    connector_name: str,
    connector_url: str | None = None,
    cut_binding: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    p4_cut_registry.assert_current(connector_name, cut_binding)
    offsets = retained_offsets(connector_name, connector_url=connector_url)
    if offsets:
        check_cdc_resume(database_url, slot_name=slot_name, stored_offsets=offsets)
    return offsets


def initialize_fresh_cdc_cut(
    database_url: str,
    *,
    connector_name: str,
    slot_name: str,
    new_cut_id: str,
    retired_connector_name: str,
    old_cut_id: str,
    old_descriptor_sha256: str,
    connector_url: str | None = None,
) -> dict[str, Any]:
    """Retire old evidence durably before any destructive recovery side effect."""
    generation = p4_cut_registry.retire(
        retired_connector=retired_connector_name,
        connector=connector_name,
        old_cut=old_cut_id,
        old_descriptor=old_descriptor_sha256,
        new_cut=new_cut_id,
    )
    delete_connector_if_exists(connector_name, connector_url=connector_url, clear_offsets=True)
    if retained_offsets(connector_name, connector_url=connector_url):
        raise SlotLostError(
            "retained internal offsets remain; cannot initialize fresh slot under old namespace"
        )
    with psycopg.connect(_normalize_dsn(database_url), autocommit=True) as connection:
        slot = connection.execute(
            "SELECT active FROM pg_replication_slots WHERE slot_name=%s", (slot_name,)
        ).fetchone()
        if slot is not None:
            raise SlotLostError(
                "fresh initialization requires a separately decommissioned/missing slot"
            )
        connection.execute("SELECT pg_create_logical_replication_slot(%s,'pgoutput')", (slot_name,))
    return {
        "new_cut_id": new_cut_id,
        "old_cut_invalidated": p4_cut_registry.complete_recovery(generation),
        "recovery_generation": generation,
        "retired_descriptor_sha256": old_descriptor_sha256,
        "fresh_snapshot_required": True,
        "connector_name": connector_name,
        "slot_name": slot_name,
        "offset_namespace_verified_empty": True,
    }


def _wait_connector_running(
    connector_name: str, *, connector_url: str | None = None, timeout_seconds: float = 30.0
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_seconds
    last_status: Any = None
    while time.monotonic() < deadline:
        try:
            status = fetch_connector_status(connector_name, connector_url=connector_url)
            last_status = status
            tasks = status.get("tasks") or []
            if (
                status.get("connector", {}).get("state") == "RUNNING"
                and tasks
                and all(task.get("state") == "RUNNING" for task in tasks)
            ):
                return status
        except (RuntimeError, URLError, OSError):
            pass
        time.sleep(0.5)
    raise TimeoutError(f"connector {connector_name} did not reach RUNNING: {last_status}")


def deploy_connector_config(
    connector_name: str,
    config: Mapping[str, Any],
    *,
    connector_url: str | None = None,
    timeout_seconds: float = 30.0,
    cut_binding: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    if config.get("connector.class") == "io.debezium.connector.postgresql.PostgresConnector":
        from psycopg.conninfo import make_conninfo

        admin_url = os.getenv(
            "METERPROOF_DATABASE_URL",
            "postgresql://meterproof_local:meterproof_local_only@127.0.0.1:54329/meterproof",
        )
        params = conninfo_to_dict(_normalize_dsn(admin_url))
        params["dbname"] = str(config["database.dbname"])
        guard_connector_resume(
            make_conninfo(
                **{key: str(value) for key, value in params.items() if value is not None}
            ),
            cut_binding=cut_binding,
            slot_name=str(config["slot.name"]),
            connector_name=connector_name,
            connector_url=connector_url,
        )
    base = _connect_url(connector_url)
    code, resp = _http_json("PUT", f"{base}/connectors/{connector_name}/config", config)
    if code not in (200, 201):
        raise RuntimeError(f"failed deploying connector {connector_name} ({code}): {resp}")
    return _wait_connector_running(
        connector_name, connector_url=base, timeout_seconds=timeout_seconds
    )


def deploy_outbox_connector(
    *,
    cdc_user: str = CDC_ROLE,
    cdc_password: str | None = None,
    dbname: str | None = None,
    connector_url: str | None = None,
) -> dict[str, Any]:
    password = cdc_password or os.getenv("METERPROOF_CDC_PG_PASSWORD")
    if not password:
        raise ValueError("METERPROOF_CDC_PG_PASSWORD is required")
    selected_db = dbname or os.getenv("METERPROOF_POSTGRES_DB", "meterproof")
    raw = json.loads(CONNECTOR_TEMPLATE.read_text(encoding="utf-8"))
    config: dict[str, Any] = dict(raw["config"])
    config["database.user"] = cdc_user
    config["database.password"] = password
    config["database.dbname"] = selected_db
    return deploy_connector_config(raw["name"], config, connector_url=connector_url)


def delete_connector_if_exists(
    connector_name: str,
    *,
    connector_url: str | None = None,
    clear_offsets: bool = False,
) -> None:
    base = _connect_url(connector_url)
    code, _ = _http_json("GET", f"{base}/connectors/{connector_name}")
    if code == 404:
        return
    if clear_offsets:
        _http_json("PUT", f"{base}/connectors/{connector_name}/stop")
        deadline = time.monotonic() + 15.0
        while time.monotonic() < deadline:
            st_code, st = _http_json("GET", f"{base}/connectors/{connector_name}/status")
            if st_code == 404:
                return
            if isinstance(st, dict) and st.get("connector", {}).get("state") == "STOPPED":
                tasks = st.get("tasks") or []
                if all(t.get("state") == "STOPPED" for t in tasks):
                    break
            time.sleep(0.3)
        del_code, del_resp = _http_json("DELETE", f"{base}/connectors/{connector_name}/offsets")
        if del_code not in (200, 204, 404):
            raise RuntimeError(
                f"failed clearing offsets for {connector_name} ({del_code}): {del_resp}"
            )
    _http_json("DELETE", f"{base}/connectors/{connector_name}")
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        check_code, _ = _http_json("GET", f"{base}/connectors/{connector_name}")
        if check_code == 404:
            break
        time.sleep(0.2)


def consume_topic_records(
    compose_file: str | Path,
    topic: str,
    *,
    timeout_ms: int = 2500,
) -> list[dict[str, Any]]:
    """Consume all currently available records from a Kafka topic from offset 0."""
    result = subprocess.run(
        [
            "docker",
            "compose",
            "-f",
            str(compose_file),
            "exec",
            "-T",
            "kafka",
            "/opt/kafka/bin/kafka-console-consumer.sh",
            "--bootstrap-server",
            "kafka:9092",
            "--topic",
            topic,
            "--from-beginning",
            "--timeout-ms",
            str(timeout_ms),
            "--property",
            "print.partition=true",
            "--property",
            "print.offset=true",
            "--property",
            "print.key=true",
            "--property",
            "print.value=true",
            "--property",
            f"key.separator={_FIELD_SEP}",
            "--property",
            "null.literal=__MP_NULL__",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    records: list[dict[str, Any]] = []
    for raw_line in result.stdout.splitlines():
        line = raw_line.strip()
        if not line or _FIELD_SEP not in line:
            continue
        parts = line.split(_FIELD_SEP)
        if len(parts) != 4:
            continue
        part_text, offset_text, key_text, value_text = parts
        partition = int(part_text.split(":", 1)[1])
        offset = int(offset_text.split(":", 1)[1])
        key_obj = None if key_text == "__MP_NULL__" else json.loads(key_text)
        tombstone = value_text == "__MP_NULL__"
        value_obj = None if tombstone else json.loads(value_text)
        records.append(
            {
                "topic": topic,
                "partition": partition,
                "offset": offset,
                "key": key_obj,
                "value": value_obj,
                "tombstone": tombstone,
            }
        )
    records.sort(key=lambda item: (item["partition"], item["offset"]))
    return records


def wait_for_topic_records(
    compose_file: str | Path,
    topic: str,
    predicate: Callable[[dict[str, Any]], bool],
    *,
    timeout_seconds: float = 30.0,
) -> list[dict[str, Any]]:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        records = consume_topic_records(compose_file, topic, timeout_ms=2000)
        matched = [rec for rec in records if predicate(rec)]
        if matched:
            return matched
        time.sleep(0.5)
    raise TimeoutError(f"timed out waiting for expected record on {topic}")


def check_cdc_resume(
    database_url: str,
    *,
    slot_name: str,
    stored_offsets: list[dict[str, Any]],
) -> dict[str, Any]:
    """Refuse connector resume if stored Connect offsets exist while the PG slot is lost."""
    if not stored_offsets:
        raise SlotLostError("no stored Connect offsets found for resume verification")
    dsn = _normalize_dsn(database_url)
    with psycopg.connect(dsn) as conn:
        slot = conn.execute(
            "SELECT slot_name, active, wal_status, restart_lsn::text, confirmed_flush_lsn::text "
            "FROM pg_replication_slots WHERE slot_name = %s",
            (slot_name,),
        ).fetchone()
    if slot is None:
        raise SlotLostError(
            f"replication slot {slot_name!r} is missing while stored Connect offsets remain; "
            "refusing silent initial re-snapshot"
        )
    if slot[2] == "lost":
        raise SlotLostError(
            f"replication slot {slot_name!r} has wal_status='lost'; refusing resume"
        )

    def lsn_number(value: Any) -> int:
        if isinstance(value, int):
            return value
        text = str(value)
        if "/" in text:
            high, low = text.split("/", 1)
            return (int(high, 16) << 32) + int(low, 16)
        return int(text)

    positions = [
        lsn_number(value)
        for item in stored_offsets
        for key, value in item.get("offset", {}).items()
        if key in {"lsn", "lsn_commit", "lsn_proc"} and value is not None
    ]
    if not positions or slot[3] is None or slot[4] is None:
        raise SlotLostError(
            "stored/slot WAL coordinates unavailable; fresh snapshot and new cut required"
        )
    stored = max(positions)
    if lsn_number(slot[3]) > stored or lsn_number(slot[4]) > stored:
        raise SlotLostError(
            "slot starts/acknowledges beyond retained Connect offset; old cut invalid, fresh snapshot required"
        )
    return {
        "slot_name": slot[0],
        "active": slot[1],
        "wal_status": slot[2],
        "restart_lsn": slot[3],
        "confirmed_flush_lsn": slot[4],
        "offset_count": len(stored_offsets),
    }


def _delete_kafka_topic(compose_file: str | Path, topic: str) -> None:
    subprocess.run(
        [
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
            "--delete",
            "--if-exists",
            "--topic",
            topic,
        ],
        capture_output=True,
        check=False,
    )


def run_isolated_raw_probe(
    database_url: str,
    compose_file: str | Path,
    *,
    connector_url: str | None = None,
) -> list[dict[str, Any]]:
    """Exercise real INSERT/UPDATE/DELETE/tombstone on a disposable non-Core probe table."""
    dsn = _normalize_dsn(database_url)
    dbname = str(conninfo_to_dict(dsn).get("dbname") or "meterproof")
    probe_schema = "meterproof_raw_probe"
    probe_role = "meterproof_raw_probe_role"
    probe_pw = secrets.token_urlsafe(24)
    probe_pub = "meterproof_raw_probe_pub"
    probe_slot = "meterproof_raw_probe_slot"
    probe_connector = "meterproof-raw-probe"
    probe_prefix = "meterproof_probe"
    probe_topic = f"{probe_prefix}.{probe_schema}.probe_events"

    base = _connect_url(connector_url)
    delete_connector_if_exists(probe_connector, connector_url=base, clear_offsets=True)
    _delete_kafka_topic(compose_file, probe_topic)

    with psycopg.connect(dsn) as admin, admin.transaction():
        admin.execute(
            sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(probe_schema))
        )
        admin.execute(sql.SQL("DROP PUBLICATION IF EXISTS {}").format(sql.Identifier(probe_pub)))
        slot_row = admin.execute(
            "SELECT active, active_pid FROM pg_replication_slots WHERE slot_name = %s",
            (probe_slot,),
        ).fetchone()
        if slot_row is not None:
            if slot_row[0] and slot_row[1] is not None:
                admin.execute("SELECT pg_terminate_backend(%s)", (slot_row[1],))
            admin.execute("SELECT pg_drop_replication_slot(%s)", (probe_slot,))
        role_exists = admin.execute(
            "SELECT 1 FROM pg_roles WHERE rolname = %s", (probe_role,)
        ).fetchone()
        if role_exists is None:
            admin.execute(
                sql.SQL(
                    "CREATE ROLE {} LOGIN PASSWORD {} "
                    "NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT REPLICATION"
                ).format(sql.Identifier(probe_role), sql.Literal(probe_pw))
            )
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(probe_schema)))
        admin.execute(
            sql.SQL(
                "CREATE TABLE {}.probe_events (id text PRIMARY KEY, note text NOT NULL)"
            ).format(sql.Identifier(probe_schema))
        )
        admin.execute(
            sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                sql.Identifier(dbname), sql.Identifier(probe_role)
            )
        )
        admin.execute(
            sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(
                sql.Identifier(probe_schema), sql.Identifier(probe_role)
            )
        )
        admin.execute(
            sql.SQL("GRANT SELECT ON TABLE {}.probe_events TO {}").format(
                sql.Identifier(probe_schema), sql.Identifier(probe_role)
            )
        )
        admin.execute(
            sql.SQL("CREATE PUBLICATION {} FOR TABLE {}.probe_events").format(
                sql.Identifier(probe_pub), sql.Identifier(probe_schema)
            )
        )
    with psycopg.connect(dsn, autocommit=True) as slot_conn:
        slot_conn.execute(
            "SELECT pg_create_logical_replication_slot(%s, 'pgoutput')", (probe_slot,)
        )

    ensure_p4_kafka_topics(compose_file, topics=[probe_topic], partitions=1)
    try:
        deploy_connector_config(
            probe_connector,
            {
                "connector.class": "io.debezium.connector.postgresql.PostgresConnector",
                "tasks.max": "1",
                "database.hostname": "postgres",
                "database.port": "5432",
                "database.user": probe_role,
                "database.password": probe_pw,
                "database.dbname": dbname,
                "topic.prefix": probe_prefix,
                "plugin.name": "pgoutput",
                "publication.name": probe_pub,
                "publication.autocreate.mode": "disabled",
                "slot.name": probe_slot,
                "snapshot.mode": "initial",
                "table.include.list": f"{probe_schema}.probe_events",
                "tombstones.on.delete": "true",
                "key.converter": "org.apache.kafka.connect.json.JsonConverter",
                "key.converter.schemas.enable": "false",
                "value.converter": "org.apache.kafka.connect.json.JsonConverter",
                "value.converter.schemas.enable": "false",
            },
            connector_url=base,
        )
        with psycopg.connect(dsn) as admin:
            with admin.transaction():
                admin.execute(
                    sql.SQL("INSERT INTO {}.probe_events (id, note) VALUES ('p1', 'v1')").format(
                        sql.Identifier(probe_schema)
                    )
                )
            with admin.transaction():
                admin.execute(
                    sql.SQL("UPDATE {}.probe_events SET note = 'v2' WHERE id = 'p1'").format(
                        sql.Identifier(probe_schema)
                    )
                )
            with admin.transaction():
                admin.execute(
                    sql.SQL("DELETE FROM {}.probe_events WHERE id = 'p1'").format(
                        sql.Identifier(probe_schema)
                    )
                )
        matched = wait_for_topic_records(
            compose_file,
            probe_topic,
            lambda rec: rec["tombstone"],
            timeout_seconds=30.0,
        )
        assert matched
        all_events = consume_topic_records(compose_file, probe_topic, timeout_ms=2500)
        parsed: list[dict[str, Any]] = []
        for rec in all_events:
            if rec["tombstone"]:
                parsed.append({"op": None, "tombstone": True, "key": rec["key"]})
            else:
                parsed.append(
                    {
                        "op": rec["value"].get("op"),
                        "tombstone": False,
                        "key": rec["key"],
                    }
                )
        return parsed
    finally:
        delete_connector_if_exists(probe_connector, connector_url=base, clear_offsets=True)
        _delete_kafka_topic(compose_file, probe_topic)
        with psycopg.connect(dsn) as admin, admin.transaction():
            slot_row = admin.execute(
                "SELECT active, active_pid FROM pg_replication_slots WHERE slot_name = %s",
                (probe_slot,),
            ).fetchone()
            if slot_row is not None:
                if slot_row[0] and slot_row[1] is not None:
                    admin.execute("SELECT pg_terminate_backend(%s)", (slot_row[1],))
                admin.execute("SELECT pg_drop_replication_slot(%s)", (probe_slot,))
            admin.execute(
                sql.SQL("DROP PUBLICATION IF EXISTS {}").format(sql.Identifier(probe_pub))
            )
            admin.execute(
                sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(probe_schema))
            )
            admin.execute(
                sql.SQL("REVOKE ALL ON DATABASE {} FROM {}").format(
                    sql.Identifier(dbname), sql.Identifier(probe_role)
                )
            )
            admin.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(probe_role)))


def run_scratch_slot_loss_drill(
    database_url: str,
    compose_file: str | Path,
    *,
    connector_url: str | None = None,
) -> dict[str, Any]:
    """Prove slot deletion with retained offsets refuses resume until an explicit fresh snapshot."""
    dsn = _normalize_dsn(database_url)
    parsed = conninfo_to_dict(dsn)
    admin_user = str(parsed.get("user") or "meterproof_local")
    admin_pw = str(parsed.get("password") or "meterproof_local_only")
    base_url = dsn.rsplit("/", 1)[0]
    scratch_db = "meterproof_scratch_slot_loss"
    scratch_dsn = f"{base_url}/{scratch_db}"
    scratch_pub = "meterproof_scratch_pub"
    scratch_slot_1 = "meterproof_scratch_slot_1"
    scratch_slot_2 = "meterproof_scratch_slot_2"
    scratch_connector = "meterproof-scratch-slot-loss-" + secrets.token_hex(4)
    fresh_connector = scratch_connector + "-fresh"
    scratch_prefix = "meterproof_scratch"
    scratch_topic = f"{scratch_prefix}.public.scratch_outbox"
    base_connect = _connect_url(connector_url)

    delete_connector_if_exists(scratch_connector, connector_url=base_connect, clear_offsets=True)
    _delete_kafka_topic(compose_file, scratch_topic)
    with psycopg.connect(f"{base_url}/postgres", autocommit=True) as pg_admin:
        for slot_name in (scratch_slot_1, scratch_slot_2):
            row = pg_admin.execute(
                "SELECT active, active_pid FROM pg_replication_slots WHERE slot_name = %s",
                (slot_name,),
            ).fetchone()
            if row is not None:
                if row[0] and row[1] is not None:
                    pg_admin.execute("SELECT pg_terminate_backend(%s, 5000)", (row[1],))
                pg_admin.execute("SELECT pg_drop_replication_slot(%s)", (slot_name,))
        pg_admin.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(scratch_db))
        )
        pg_admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(scratch_db)))

    ensure_p4_kafka_topics(compose_file, topics=[scratch_topic], partitions=1)
    try:
        with psycopg.connect(scratch_dsn) as sconn, sconn.transaction():
            sconn.execute(
                "CREATE TABLE public.scratch_outbox (id text PRIMARY KEY, note text NOT NULL)"
            )
            sconn.execute(
                sql.SQL("CREATE PUBLICATION {} FOR TABLE public.scratch_outbox").format(
                    sql.Identifier(scratch_pub)
                )
            )
            sconn.execute("INSERT INTO public.scratch_outbox (id, note) VALUES ('s1', 'initial')")
        with psycopg.connect(scratch_dsn, autocommit=True) as sconn_slot:
            sconn_slot.execute(
                "SELECT pg_create_logical_replication_slot(%s, 'pgoutput')", (scratch_slot_1,)
            )

        base_cfg = {
            "connector.class": "io.debezium.connector.postgresql.PostgresConnector",
            "tasks.max": "1",
            "database.hostname": "postgres",
            "database.port": "5432",
            "database.user": admin_user,
            "database.password": admin_pw,
            "database.dbname": scratch_db,
            "topic.prefix": scratch_prefix,
            "plugin.name": "pgoutput",
            "publication.name": scratch_pub,
            "publication.autocreate.mode": "disabled",
            "slot.name": scratch_slot_1,
            "snapshot.mode": "initial",
            "table.include.list": "public.scratch_outbox",
            "key.converter": "org.apache.kafka.connect.json.JsonConverter",
            "key.converter.schemas.enable": "false",
            "value.converter": "org.apache.kafka.connect.json.JsonConverter",
            "value.converter.schemas.enable": "false",
        }
        deploy_connector_config(scratch_connector, base_cfg, connector_url=base_connect)
        wait_for_topic_records(
            compose_file,
            scratch_topic,
            lambda r: not r["tombstone"] and (r["value"].get("after") or {}).get("id") == "s1",
        )
        # Wait briefly for Connect offset flush (2s interval).
        offsets: list[dict[str, Any]] = []
        deadline = time.monotonic() + 15.0
        while time.monotonic() < deadline:
            offsets = fetch_connector_offsets(scratch_connector, connector_url=base_connect)
            if offsets:
                break
            time.sleep(0.5)
        assert offsets, "expected stored Connect offsets before stopping connector"
        from tools.meterproof.p4_handshake import (
            CutBlocked,
            seal_recovery_descriptor,
            verify_descriptor,
        )
        from tools.meterproof.p4_retirement_drill import scratch_descriptor

        old_descriptor = scratch_descriptor(
            scratch_dsn,
            compose_file,
            connector=scratch_connector,
            topic=scratch_topic,
            stored_offsets=offsets,
        )
        verify_descriptor(old_descriptor)

        # Stop connector first, then drop the disposable scratch slot while keeping stored offsets.
        code, _ = _http_json("PUT", f"{base_connect}/connectors/{scratch_connector}/stop")
        assert code in (202, 204)
        stop_deadline = time.monotonic() + 15.0
        while time.monotonic() < stop_deadline:
            st = fetch_connector_status(scratch_connector, connector_url=base_connect)
            if st.get("connector", {}).get("state") == "STOPPED":
                break
            time.sleep(0.3)

        with psycopg.connect(scratch_dsn, autocommit=True) as sconn:
            row = sconn.execute(
                "SELECT active, active_pid FROM pg_replication_slots WHERE slot_name = %s",
                (scratch_slot_1,),
            ).fetchone()
            if row is not None and row[0] and row[1] is not None:
                sconn.execute("SELECT pg_terminate_backend(%s, 5000)", (row[1],))
            sconn.execute("SELECT pg_drop_replication_slot(%s)", (scratch_slot_1,))

        # Preserve internal offsets but remove configuration, reproducing REST404.
        delete_connector_if_exists(
            scratch_connector, connector_url=base_connect, clear_offsets=False
        )
        assert retained_offsets(scratch_connector, connector_url=base_connect), (
            "deleted config must not hide internal offsets"
        )
        refused_error = None
        from tools.meterproof.p4_setup import ensure_p4_database_setup

        try:
            ensure_p4_database_setup(
                scratch_dsn,
                cdc_password=admin_pw,
                sink_password=admin_pw,
                slot_name=scratch_slot_1,
                publication_name=scratch_pub,
                connector_name=scratch_connector,
                connector_url=base_connect,
            )
        except SlotLostError:
            setup_refused = True
        else:
            raise AssertionError("public setup recreated the lost scratch slot")
        try:
            deploy_connector_config(scratch_connector, base_cfg, connector_url=base_connect)
        except SlotLostError as exc:
            refused_error = type(exc).__name__

        # Explicit fresh snapshot invalidates the old descriptor; never silently resume it.
        fresh = initialize_fresh_cdc_cut(
            scratch_dsn,
            connector_name=fresh_connector,
            slot_name=scratch_slot_2,
            new_cut_id="fresh-" + secrets.token_hex(8),
            retired_connector_name=scratch_connector,
            old_cut_id=old_descriptor["source_manifest_sha256"],
            old_descriptor_sha256=old_descriptor["descriptor_sha256"],
            connector_url=base_connect,
        )
        try:
            verify_descriptor(old_descriptor)
        except CutBlocked:
            retired_preflight_refused = True
        else:
            raise AssertionError("retired descriptor still passes comparison preflight")
        for entry_point in ("setup", "deploy"):
            try:
                if entry_point == "setup":
                    ensure_p4_database_setup(
                        scratch_dsn,
                        cdc_password=admin_pw,
                        sink_password=admin_pw,
                        connector_name=scratch_connector,
                        cut_binding=old_descriptor,
                    )
                else:
                    deploy_connector_config(
                        scratch_connector,
                        base_cfg,
                        connector_url=base_connect,
                        cut_binding=old_descriptor,
                    )
            except p4_cut_registry.RetiredCutError:
                pass
            else:
                raise AssertionError("retired binding accepted by public " + entry_point)
        new_descriptor = scratch_descriptor(
            scratch_dsn,
            compose_file,
            connector=fresh_connector,
            topic=scratch_topic,
            stored_offsets=[],
        )
        new_descriptor = seal_recovery_descriptor(
            new_descriptor,
            generation=fresh["recovery_generation"],
            new_cut_id=fresh["new_cut_id"],
        )
        verify_descriptor(new_descriptor)
        recovered_cfg = dict(base_cfg, **{"slot.name": scratch_slot_2})
        deploy_connector_config(
            fresh_connector, recovered_cfg, connector_url=base_connect, cut_binding=new_descriptor
        )
        with psycopg.connect(scratch_dsn) as sconn, sconn.transaction():
            sconn.execute("INSERT INTO public.scratch_outbox (id, note) VALUES ('s2', 'fresh-wal')")
        wait_for_topic_records(
            compose_file,
            scratch_topic,
            lambda r: not r["tombstone"] and (r["value"].get("after") or {}).get("id") == "s2",
        )
        return {
            "refused_error": refused_error,
            "public_setup_refused": setup_refused,
            "old_cut_invalidated": fresh["old_cut_invalidated"],
            "retired_preflight_refused": retired_preflight_refused,
            "retired_setup_and_deploy_refused": True,
            "recovery_generation": fresh["recovery_generation"],
            "old_descriptor": old_descriptor,
            "new_descriptor": new_descriptor,
            "new_generation_preflight_accepted": True,
            "fresh_recovery_verified": True,
            "stored_offset_count": len(offsets),
        }
    finally:
        delete_connector_if_exists(fresh_connector, connector_url=base_connect, clear_offsets=True)
        delete_connector_if_exists(
            scratch_connector, connector_url=base_connect, clear_offsets=True
        )
        _delete_kafka_topic(compose_file, scratch_topic)
        with psycopg.connect(f"{base_url}/postgres", autocommit=True) as pg_admin:
            for slot_name in (scratch_slot_1, scratch_slot_2):
                row = pg_admin.execute(
                    "SELECT active, active_pid FROM pg_replication_slots WHERE slot_name = %s",
                    (slot_name,),
                ).fetchone()
                if row is not None:
                    if row[0] and row[1] is not None:
                        pg_admin.execute("SELECT pg_terminate_backend(%s, 5000)", (row[1],))
                    pg_admin.execute("SELECT pg_drop_replication_slot(%s)", (slot_name,))
            pg_admin.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                    sql.Identifier(scratch_db)
                )
            )
