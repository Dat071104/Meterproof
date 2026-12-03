"""P4.2 CDC transport validation, raw-delivery audit, offset bounds, and retention drills."""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any
from urllib.request import Request, urlopen
from uuid import uuid4

import jsonschema  # type: ignore[import-untyped]
import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict
from psycopg.types.json import Jsonb

from services.ingestion_api.auth import APIClient, ProviderBinding
from services.ingestion_api.contracts import canonical_payload_sha256
from services.ingestion_api.storage import ingest_receipt
from tools.meterproof.p4_cdc import (
    CONNECTOR_NAME,
    consume_topic_records,
    delete_connector_if_exists,
    deploy_connector_config,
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

ROOT = Path(__file__).resolve().parents[2]
RECEIPT_SCHEMA_PATH = ROOT / "contracts" / "jsonschema" / "source_receipt.v1.schema.json"
ENVELOPE_SCHEMA_PATH = (
    ROOT / "pipelines" / "flink_java" / "contracts" / "cdc_transport_envelope.v1.schema.json"
)
_KNOWN_ENVELOPE_KEYS = {"envelope_schema", "source_identity", "debezium", "payload"}
_FORBIDDEN_RECEIPT_TRANSPORT_KEYS = {
    "transport_delivery_id",
    "topic",
    "partition",
    "offset",
    "kafka_offset",
}


class EnvelopeValidationError(ValueError):
    """Transport envelope or frozen v1 receipt validation failed (cut must block)."""

    def __init__(self, reason_code: str, detail: str) -> None:
        super().__init__(f"{reason_code}: {detail}")
        self.reason_code = reason_code
        self.detail = detail


class OffsetUnavailableError(RuntimeError):
    """Required Kafka start offset is absent or expired; no earliest/latest fallback allowed."""


def _load_json(path: Path) -> dict[str, Any]:
    return dict(json.loads(path.read_text(encoding="utf-8")))


def _connect_url(explicit: str | None = None) -> str:
    if explicit:
        return explicit.rstrip("/")
    port = os.getenv("METERPROOF_CONNECT_PORT", "8083")
    return f"http://127.0.0.1:{port}"


def _http_post_put(method: str, url: str) -> int:
    req = Request(url, method=method)
    with urlopen(req, timeout=10.0) as resp:
        return int(resp.status)


def _classify_receipt_failure(payload: Any, err: jsonschema.ValidationError) -> str:
    if isinstance(payload, Mapping):
        if payload.get("schema_version") != "1":
            return "UNKNOWN_SCHEMA_VERSION"
        if any(k in err.message for k in ("Additional properties are not allowed", "unexpected")):
            return "UNKNOWN_RECEIPT_FIELD"
        if err.validator == "enum" and "outcome" in str(list(err.path)):
            return "INVALID_SOURCE_OUTCOME"
    return "INVALID_SOURCE_RECEIPT"


def validate_transport_and_receipt(
    record: Mapping[str, Any],
    *,
    receipt_schema: Mapping[str, Any] | None = None,
    envelope_schema: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate extensible transport envelope and strictly enforce frozen source_receipt.v1."""
    env_schema = envelope_schema or _load_json(ENVELOPE_SCHEMA_PATH)
    rcpt_schema = receipt_schema or _load_json(RECEIPT_SCHEMA_PATH)

    try:
        jsonschema.Draft202012Validator(
            env_schema, format_checker=jsonschema.FormatChecker()
        ).validate(dict(record))
    except jsonschema.ValidationError as exc:
        raise EnvelopeValidationError("INVALID_TRANSPORT_ENVELOPE", exc.message) from exc

    ignored_transport_fields = sorted(set(record.keys()) - _KNOWN_ENVELOPE_KEYS)
    payload = record["payload"]
    if not isinstance(payload, Mapping):
        raise EnvelopeValidationError("INVALID_SOURCE_RECEIPT", "payload must be an object")

    for forbidden in _FORBIDDEN_RECEIPT_TRANSPORT_KEYS:
        if forbidden in payload:
            raise EnvelopeValidationError(
                "TRANSPORT_ID_IN_RECEIPT",
                f"transport coordinate {forbidden!r} must not enter source_receipt.v1",
            )

    try:
        jsonschema.Draft202012Validator(
            rcpt_schema, format_checker=jsonschema.FormatChecker()
        ).validate(dict(payload))
    except jsonschema.ValidationError as exc:
        code = _classify_receipt_failure(payload, exc)
        raise EnvelopeValidationError(code, exc.message) from exc

    identity = record["source_identity"]
    expected_sha = canonical_payload_sha256(dict(payload))
    if identity["payload_sha256"] != expected_sha:
        raise EnvelopeValidationError(
            "PAYLOAD_SHA_MISMATCH",
            f"envelope sha {identity['payload_sha256']} != canonical {expected_sha}",
        )
    if (
        payload["tenant_id"] != identity["tenant_id"]
        or payload["source_kind"] != identity["source_kind"]
        or payload["source_event_id"] != identity["source_event_id"]
    ):
        raise EnvelopeValidationError(
            "IDENTITY_ENVELOPE_MISMATCH",
            "payload source identity differs from transport envelope source_identity",
        )

    return {
        "source_identity": dict(identity),
        "debezium": dict(record["debezium"]),
        "payload": dict(payload),
        "ignored_transport_fields": ignored_transport_fields,
    }


def record_raw_delivery_audit(
    sink_conn: psycopg.Connection[Any],
    *,
    execution_id: str,
    read_attempt_id: str,
    topic: str,
    partition: int,
    kafka_offset: int,
    raw_value: Mapping[str, Any],
    in_scope: bool,
    duplicate: bool,
    receipt_schema: Mapping[str, Any] | None = None,
    envelope_schema: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Persist raw-delivery audit; dead-letter invalid receipts and raise to block the cut."""
    identity = raw_value.get("source_identity") if isinstance(raw_value, Mapping) else None
    debezium = raw_value.get("debezium") if isinstance(raw_value, Mapping) else None
    payload = raw_value.get("payload") if isinstance(raw_value, Mapping) else None

    tenant_id = str(identity.get("tenant_id") or "") if isinstance(identity, Mapping) else ""
    source_kind = str(identity.get("source_kind") or "") if isinstance(identity, Mapping) else ""
    source_event_id = (
        str(identity.get("source_event_id") or "") if isinstance(identity, Mapping) else ""
    )
    payload_sha256 = (
        str(identity.get("payload_sha256") or "") if isinstance(identity, Mapping) else ""
    )
    source_receipt_id = (
        str(payload.get("source_receipt_id"))
        if isinstance(payload, Mapping) and payload.get("source_receipt_id")
        else None
    )
    dbz_op = (
        str(debezium.get("op")) if isinstance(debezium, Mapping) and debezium.get("op") else None
    )
    dbz_snapshot = (
        str(debezium.get("snapshot"))
        if isinstance(debezium, Mapping) and debezium.get("snapshot") is not None
        else None
    )
    dbz_lsn = debezium.get("lsn") if isinstance(debezium, Mapping) else None
    dbz_tx_id = debezium.get("tx_id") if isinstance(debezium, Mapping) else None
    dbz_ts_ms = debezium.get("ts_ms") if isinstance(debezium, Mapping) else None

    try:
        validated = validate_transport_and_receipt(
            raw_value,
            receipt_schema=receipt_schema,
            envelope_schema=envelope_schema,
        )
    except EnvelopeValidationError as exc:
        with sink_conn.transaction():
            sink_conn.execute(
                "INSERT INTO meterproof_stream.raw_delivery_audit "
                "(execution_id, read_attempt_id, topic, partition, kafka_offset, "
                "tenant_id, source_kind, source_event_id, source_receipt_id, payload_sha256, "
                "debezium_op, debezium_snapshot, debezium_lsn, debezium_tx_id, debezium_ts_ms, "
                "in_scope, disposition) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'REJECTED')",
                (
                    execution_id,
                    read_attempt_id,
                    topic,
                    partition,
                    kafka_offset,
                    tenant_id or "UNKNOWN",
                    source_kind or "UNKNOWN",
                    source_event_id or "UNKNOWN",
                    source_receipt_id,
                    payload_sha256 or ("0" * 64),
                    dbz_op,
                    dbz_snapshot,
                    dbz_lsn,
                    dbz_tx_id,
                    dbz_ts_ms,
                    in_scope,
                ),
            )
            sink_conn.execute(
                "INSERT INTO meterproof_stream.stream_dead_letters "
                "(execution_id, read_attempt_id, topic, partition, kafka_offset, "
                "tenant_id, source_kind, source_event_id, reason_code, error_detail, raw_record) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    execution_id,
                    read_attempt_id,
                    topic,
                    partition,
                    kafka_offset,
                    tenant_id or None,
                    source_kind or None,
                    source_event_id or None,
                    exc.reason_code,
                    exc.detail,
                    Jsonb(dict(raw_value)),
                ),
            )
        raise

    if not in_scope:
        disposition = "OUT_OF_SCOPE"
    elif duplicate:
        disposition = "DUPLICATE_DELIVERY"
    else:
        disposition = "ADMITTED"

    with sink_conn.transaction():
        sink_conn.execute(
            "INSERT INTO meterproof_stream.raw_delivery_audit "
            "(execution_id, read_attempt_id, topic, partition, kafka_offset, "
            "tenant_id, source_kind, source_event_id, source_receipt_id, payload_sha256, "
            "debezium_op, debezium_snapshot, debezium_lsn, debezium_tx_id, debezium_ts_ms, "
            "in_scope, disposition) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (
                execution_id,
                read_attempt_id,
                topic,
                partition,
                kafka_offset,
                tenant_id,
                source_kind,
                source_event_id,
                source_receipt_id,
                payload_sha256,
                dbz_op,
                dbz_snapshot,
                dbz_lsn,
                dbz_tx_id,
                dbz_ts_ms,
                in_scope,
                disposition,
            ),
        )
    return {
        "disposition": disposition,
        "ignored_transport_fields": validated["ignored_transport_fields"],
        "topic": topic,
        "partition": partition,
        "kafka_offset": kafka_offset,
    }


def _kafka_offsets_for_time(
    compose_file: str | Path, topics: Sequence[str], time_flag: str
) -> dict[tuple[str, int], int]:
    bounds: dict[tuple[str, int], int] = {}
    for topic in topics:
        proc = subprocess.run(
            [
                "docker",
                "compose",
                "-f",
                str(compose_file),
                "exec",
                "-T",
                "kafka",
                "/opt/kafka/bin/kafka-get-offsets.sh",
                "--bootstrap-server",
                "kafka:9092",
                "--topic",
                topic,
                "--time",
                time_flag,
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"kafka-get-offsets failed for {topic}: {proc.stdout} {proc.stderr}")
        for line in proc.stdout.splitlines():
            line = line.strip()
            if not line or ":" not in line:
                continue
            t_name, part_str, off_str = line.split(":", 2)
            bounds[(t_name, int(part_str))] = int(off_str)
    return bounds


def capture_kafka_offset_bounds(
    compose_file: str | Path, topics: Sequence[str]
) -> dict[tuple[str, int], tuple[int, int]]:
    """Return {(topic, partition): (log_start_offset, end_offset)} from live Kafka."""
    starts = _kafka_offsets_for_time(compose_file, topics, "-2")
    ends = _kafka_offsets_for_time(compose_file, topics, "-1")
    all_keys = sorted(set(starts) | set(ends))
    return {key: (starts[key], ends[key]) for key in all_keys}


def validate_start_offsets_available(
    *,
    required_starts: Sequence[Mapping[str, Any]],
    live_bounds: Mapping[tuple[str, int], tuple[int, int]],
) -> None:
    """Block immediately if any required start offset is missing or below live log-start-offset."""
    for entry in required_starts:
        topic = str(entry["topic"])
        partition = int(entry["partition"])
        required_offset = int(entry["offset"])
        if (topic, partition) not in live_bounds:
            raise OffsetUnavailableError(
                f"topic partition {topic}:{partition} is missing from broker metadata"
            )
        log_start, log_end = live_bounds[(topic, partition)]
        if required_offset < log_start:
            raise OffsetUnavailableError(
                f"required start offset {topic}:{partition}@{required_offset} is expired "
                f"(live log_start_offset={log_start}); no earliest/latest fallback"
            )
        if required_offset > log_end:
            raise OffsetUnavailableError(
                f"required start offset {topic}:{partition}@{required_offset} exceeds "
                f"live log_end_offset={log_end} (topic truncation/recreation)"
            )


def _kafka_topic_log_bytes(compose_file: str | Path, topic: str) -> int:
    proc = subprocess.run(
        [
            "docker",
            "compose",
            "-f",
            str(compose_file),
            "exec",
            "-T",
            "kafka",
            "/opt/kafka/bin/kafka-log-dirs.sh",
            "--bootstrap-server",
            "kafka:9092",
            "--describe",
            "--topic-list",
            topic,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"kafka-log-dirs failed: {proc.stdout} {proc.stderr}")
    total = 0
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        parsed = json.loads(line)
        for broker in parsed.get("brokers", []):
            for log_dir in broker.get("logDirs", []):
                for part in log_dir.get("partitions", []):
                    total += int(part.get("size", 0))
    return total


def run_scratch_kafka_expiry_drill(compose_file: str | Path) -> dict[str, Any]:
    """Prove expired required start offset BLOCKS with no earliest/latest fallback."""
    topic = f"meterproof_scratch_expiry_{uuid4().hex[:8]}"
    ensure_p4_kafka_topics(compose_file, topics=[topic], partitions=1, retention_ms=60_000)
    try:
        lines = "\n".join(f"msg-{i}" for i in range(6)) + "\n"
        prod = subprocess.run(
            [
                "docker",
                "compose",
                "-f",
                str(compose_file),
                "exec",
                "-T",
                "kafka",
                "/opt/kafka/bin/kafka-console-producer.sh",
                "--bootstrap-server",
                "kafka:9092",
                "--topic",
                topic,
            ],
            input=lines,
            capture_output=True,
            text=True,
            check=False,
        )
        if prod.returncode != 0:
            raise RuntimeError(f"scratch producer failed: {prod.stdout} {prod.stderr}")

        delete_spec = json.dumps(
            {"partitions": [{"topic": topic, "partition": 0, "offset": 4}], "version": 1}
        )
        del_proc = subprocess.run(
            [
                "docker",
                "compose",
                "-f",
                str(compose_file),
                "exec",
                "-T",
                "kafka",
                "sh",
                "-ec",
                (
                    "cat > /tmp/mp-del.json && /opt/kafka/bin/kafka-delete-records.sh "
                    "--bootstrap-server kafka:9092 --offset-json-file /tmp/mp-del.json "
                    "&& rm -f /tmp/mp-del.json"
                ),
            ],
            input=delete_spec,
            capture_output=True,
            text=True,
            check=False,
        )
        if del_proc.returncode != 0:
            raise RuntimeError(f"kafka-delete-records failed: {del_proc.stdout} {del_proc.stderr}")

        bounds = capture_kafka_offset_bounds(compose_file, [topic])
        log_start, log_end = bounds[(topic, 0)]
        refused_error: str | None = None
        try:
            validate_start_offsets_available(
                required_starts=[{"topic": topic, "partition": 0, "offset": 0}],
                live_bounds=bounds,
            )
        except OffsetUnavailableError as exc:
            refused_error = type(exc).__name__

        return {
            "topic": topic,
            "required_start_offset": 0,
            "log_start_offset": log_start,
            "log_end_offset": log_end,
            "refused_error": refused_error,
        }
    finally:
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


def run_capped_pause_resume_drill(
    database_url: str,
    compose_file: str | Path,
    *,
    connector_url: str | None = None,
) -> dict[str, Any]:
    """Pause connector under fixed write/time/WAL budget, observe lag+WAL growth, then resume without gap."""
    max_rows = 10
    budget: dict[str, int | float] = {
        "max_rows": max_rows,
        "max_pause_seconds": 25.0,
        "abort_wal_bytes": 64 * 1024 * 1024,
        "abort_kafka_bytes": 64 * 1024 * 1024,
    }
    ensure_p4_database_setup(database_url)
    ensure_p4_kafka_topics(compose_file)
    deploy_outbox_connector(cdc_user=CDC_ROLE)

    dsn = database_url.replace("postgresql+psycopg://", "postgresql://", 1)
    base_connect = _connect_url(connector_url)
    app_topic = BUSINESS_TOPICS["APP"]
    tenant_id = f"p42-pause-{uuid4().hex[:10]}"
    client = APIClient(tenant_id, ProviderBinding("openrouter", "openrouter-sandbox-01"))

    # Anchor a baseline event so confirmed_flush_lsn is current before pausing.
    anchor_evt = f"pause-anchor-{uuid4().hex[:8]}"
    ingest_receipt(
        {
            "schema_version": "1",
            "source_receipt_id": f"rcpt-{anchor_evt}",
            "source_event_id": anchor_evt,
            "origin": "SYNTHETIC",
            "source_kind": "APP",
            "tenant_id": tenant_id,
            "logical_request_id": f"req-{uuid4().hex[:8]}",
            "provider_attempt_id": f"att-{anchor_evt}",
            "occurred_at": "2026-11-10T03:00:00Z",
            "first_observed_at": "2026-11-10T03:00:01Z",
            "outcome": "APP_OBSERVED_SUCCESS",
            "redaction_status": "SANITIZED",
        },
        client,
    )
    wait_for_topic_records(
        compose_file,
        app_topic,
        lambda r: (
            r["value"] is not None
            and r["value"]["source_identity"]["source_event_id"] == anchor_evt
        ),
    )
    assert _http_post_put("PUT", f"{base_connect}/connectors/{CONNECTOR_NAME}/pause") in (202, 204)
    deadline = time.monotonic() + 15.0
    while time.monotonic() < deadline:
        st = fetch_connector_status(CONNECTOR_NAME, connector_url=base_connect)
        if st.get("connector", {}).get("state") == "PAUSED":
            break
        time.sleep(0.3)
    time.sleep(1.0)
    bounds_before = capture_kafka_offset_bounds(compose_file, [app_topic])
    kafka_bytes_before = _kafka_topic_log_bytes(compose_file, app_topic)

    pause_started = time.monotonic()
    sent_event_ids: list[str] = []
    aborted = False
    try:
        for idx in range(max_rows):
            evt_id = f"pause-evt-{idx:02d}-{uuid4().hex[:6]}"
            ingest_receipt(
                {
                    "schema_version": "1",
                    "source_receipt_id": f"rcpt-{evt_id}",
                    "source_event_id": evt_id,
                    "origin": "SYNTHETIC",
                    "source_kind": "APP",
                    "tenant_id": tenant_id,
                    "logical_request_id": f"req-{tenant_id}-{idx:02d}",
                    "provider_attempt_id": f"att-{evt_id}",
                    "occurred_at": "2026-11-10T03:01:00Z",
                    "first_observed_at": "2026-11-10T03:01:01Z",
                    "outcome": "APP_OBSERVED_SUCCESS",
                    "redaction_status": "SANITIZED",
                },
                client,
            )
            sent_event_ids.append(evt_id)

        with psycopg.connect(dsn) as conn:
            wal_row = conn.execute(
                "SELECT pg_wal_lsn_diff(pg_current_wal_lsn(), confirmed_flush_lsn)::bigint, "
                "wal_status FROM pg_replication_slots WHERE slot_name = %s",
                (OUTBOX_SLOT,),
            ).fetchone()
        assert wal_row is not None
        retained_wal_during_pause = int(wal_row[0])
        bounds_paused = capture_kafka_offset_bounds(compose_file, [app_topic])
        if retained_wal_during_pause > int(budget["abort_wal_bytes"]) or (
            time.monotonic() - pause_started
        ) > float(budget["max_pause_seconds"]):
            aborted = True
        assert bounds_paused == bounds_before
    finally:
        _http_post_put("PUT", f"{base_connect}/connectors/{CONNECTOR_NAME}/resume")

    deadline_resume = time.monotonic() + 20.0
    while time.monotonic() < deadline_resume:
        st = fetch_connector_status(CONNECTOR_NAME, connector_url=base_connect)
        if st.get("connector", {}).get("state") == "RUNNING":
            break
        time.sleep(0.3)

    last_evt = sent_event_ids[-1]
    wait_for_topic_records(
        compose_file,
        app_topic,
        lambda r: (
            r["value"] is not None and r["value"]["source_identity"]["source_event_id"] == last_evt
        ),
        timeout_seconds=30.0,
    )
    delivered = [
        r["value"]["source_identity"]["source_event_id"]
        for r in consume_topic_records(compose_file, app_topic)
        if r["value"] is not None and r["value"]["source_identity"]["tenant_id"] == tenant_id
    ]
    recovered_without_gap = set(sent_event_ids).issubset(set(delivered))
    bounds_after = capture_kafka_offset_bounds(compose_file, [app_topic])
    kafka_bytes_after = _kafka_topic_log_bytes(compose_file, app_topic)
    with psycopg.connect(dsn) as conn:
        wal_after_row = conn.execute(
            "SELECT pg_wal_lsn_diff(pg_current_wal_lsn(), confirmed_flush_lsn)::bigint "
            "FROM pg_replication_slots WHERE slot_name = %s",
            (OUTBOX_SLOT,),
        ).fetchone()
    retained_wal_after = int(wal_after_row[0]) if wal_after_row is not None else -1

    return {
        "budget": budget,
        "aborted": aborted,
        "lag_observed_rows": len(sent_event_ids),
        "retained_wal_during_pause_bytes": retained_wal_during_pause,
        "retained_wal_after_resume_bytes": retained_wal_after,
        "kafka_end_offsets_before": {f"{k[0]}:{k[1]}": v[1] for k, v in bounds_before.items()},
        "kafka_end_offsets_after": {f"{k[0]}:{k[1]}": v[1] for k, v in bounds_after.items()},
        "kafka_log_bytes_before": kafka_bytes_before,
        "kafka_log_bytes_after": kafka_bytes_after,
        "recovered_without_gap": recovered_without_gap,
    }


def run_probe_additive_ddl_test(
    database_url: str,
    compose_file: str | Path,
    *,
    connector_url: str | None = None,
) -> dict[str, Any]:
    """Test additive nullable DDL on an isolated probe table (transport-only scope)."""
    dsn = database_url.replace("postgresql+psycopg://", "postgresql://", 1)
    dbname = str(conninfo_to_dict(dsn).get("dbname") or "meterproof")
    probe_schema = "meterproof_ddl_probe"
    probe_role = "meterproof_ddl_probe_role"
    probe_pw = secrets.token_urlsafe(24)
    probe_pub = "meterproof_ddl_probe_pub"
    probe_slot = "meterproof_ddl_probe_slot"
    probe_connector = "meterproof-ddl-probe"
    probe_prefix = "meterproof_ddl_probe"
    probe_topic = f"{probe_prefix}.{probe_schema}.probe_events"
    base = _connect_url(connector_url)

    delete_connector_if_exists(probe_connector, connector_url=base, clear_offsets=True)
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
                "key.converter": "org.apache.kafka.connect.json.JsonConverter",
                "key.converter.schemas.enable": "false",
                "value.converter": "org.apache.kafka.connect.json.JsonConverter",
                "value.converter.schemas.enable": "false",
            },
            connector_url=base,
        )
        with psycopg.connect(dsn) as admin, admin.transaction():
            admin.execute(
                sql.SQL(
                    "INSERT INTO {}.probe_events (id, note) VALUES ('d1', 'before-ddl')"
                ).format(sql.Identifier(probe_schema))
            )
        pre_records = wait_for_topic_records(
            compose_file,
            probe_topic,
            lambda r: not r["tombstone"] and (r["value"].get("after") or {}).get("id") == "d1",
        )
        with psycopg.connect(dsn) as admin, admin.transaction():
            admin.execute(
                sql.SQL("ALTER TABLE {}.probe_events ADD COLUMN extra_note text NULL").format(
                    sql.Identifier(probe_schema)
                )
            )
            admin.execute(
                sql.SQL(
                    "INSERT INTO {}.probe_events (id, note, extra_note) "
                    "VALUES ('d2', 'after-ddl', 'added')"
                ).format(sql.Identifier(probe_schema))
            )
        post_records = wait_for_topic_records(
            compose_file,
            probe_topic,
            lambda r: not r["tombstone"] and (r["value"].get("after") or {}).get("id") == "d2",
        )
        after_payload = post_records[-1]["value"]["after"]
        return {
            "scope": "transport_only_probe",
            "pre_ddl_captured": bool(pre_records),
            "post_ddl_captured": bool(post_records),
            "post_ddl_extra_field_present": after_payload.get("extra_note") == "added",
        }
    finally:
        delete_connector_if_exists(probe_connector, connector_url=base, clear_offsets=True)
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
                probe_topic,
            ],
            capture_output=True,
            check=False,
        )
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
