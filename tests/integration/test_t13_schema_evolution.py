"""Live T13 schema evolution and DLQ isolation test (opt-in local Docker stack)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from services.ingestion_api.contracts import canonical_payload_sha256
from tools.meterproof.p4_cdc import CONNECTOR_TEMPLATE, deploy_connector_config
from tools.meterproof.p4_cut_registry import bootstrap as bootstrap_cut_registry
from tools.meterproof.p4_setup import ensure_p4_database_setup, ensure_p4_kafka_topics
from tools.meterproof.schema_registry import (
    DLQ_TOPIC,
    REGISTRY_GROUP,
    SchemaRegistryClient,
    ensure_schema_registry_topics,
)

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "infra" / "compose" / "compose.yaml"
DATABASE_URL = os.getenv(
    "METERPROOF_DATABASE_URL",
    "postgresql://meterproof_local:meterproof_local_only@127.0.0.1:54329/meterproof",
).replace("postgresql+psycopg://", "postgresql://", 1)
REGISTRY_URL = os.getenv("METERPROOF_APICURIO_URL", "http://127.0.0.1:8086")
FLINK_URL = os.getenv("METERPROOF_FLINK_URL", "http://127.0.0.1:8081")
CONNECTOR_NAME = "meterproof-outbox-connector"
SLOT_NAME = "meterproof_outbox_slot"
RECEIPT_SCHEMA_PATH = ROOT / "contracts" / "jsonschema" / "source_receipt.v1.schema.json"
ENVELOPE_SCHEMA_PATH = (
    ROOT / "pipelines" / "flink_java" / "contracts" / "cdc_transport_envelope.v1.schema.json"
)
RECEIPT_ARTIFACT = "source_receipt.v1"
ENVELOPE_ARTIFACT = "cdc_transport_envelope.v1"
OUTPUT_PATH = Path(
    os.getenv(
        "METERPROOF_T13_OUTPUT",
        str(ROOT / "docs" / "benchmarks" / "assets" / "t13_schema_evolution_results.json"),
    )
)
DLQ_SEPARATOR = "__MP_T13_SEP__"

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("METERPROOF_SCHEMA_REGISTRY_SMOKE") != "1",
        reason="set METERPROOF_SCHEMA_REGISTRY_SMOKE=1 to run against the live local stack",
    ),
]


def _run(
    args: list[str],
    *,
    timeout: int = 120,
    env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=ROOT,
        env=dict(env) if env is not None else None,
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def _require_success(result: subprocess.CompletedProcess[str], label: str) -> str:
    if result.returncode != 0:
        raise AssertionError(
            f"{label} exited {result.returncode}: {result.stdout[-1000:]} {result.stderr[-1000:]}"
        )
    return result.stdout


def _docker_exec(
    container: str,
    args: list[str],
    *,
    timeout: int = 120,
    env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    prefix = ["docker", "exec"]
    if env:
        for key, value in env.items():
            prefix += ["-e", f"{key}={value}"]
    return _run([*prefix, container, *args], timeout=timeout)


def _request_json(
    method: str,
    url: str,
    *,
    timeout: float = 5.0,
) -> tuple[int, Any]:
    request = urllib.request.Request(url, method=method, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
            return int(response.status), json.loads(raw) if raw.strip() else None
    except urllib.error.HTTPError as error:
        raw = error.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw) if raw.strip() else None
        except json.JSONDecodeError:
            parsed = raw
        return int(error.code), parsed
    except (urllib.error.URLError, OSError, TimeoutError) as error:
        raise AssertionError(f"HTTP request failed: {method} {url}") from error


def _wait_for(
    predicate: Callable[[], Any],
    *,
    description: str,
    timeout: float = 90.0,
    interval: float = 1.0,
) -> Any:
    deadline = time.monotonic() + timeout
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            value = predicate()
        except Exception as error:  # noqa: BLE001 - bounded live polling retains last error
            last_error = error
        else:
            if value:
                return value
        time.sleep(interval)
    raise AssertionError(f"timed out waiting for {description}: {last_error!r}")


def _load_schema(path: Path) -> tuple[str, dict[str, Any], str]:
    text = path.read_text(encoding="utf-8")
    return text, json.loads(text), hashlib.sha256(text.encode("utf-8")).hexdigest()


def _register_governed_artifact(
    client: SchemaRegistryClient,
    artifact_id: str,
    schema_path: Path,
    *,
    compatible_mutator: Callable[[dict[str, Any]], None],
    compatible_change: str,
    expect_compatible_pass: bool = True,
    breaking_mutator: Callable[[dict[str, Any]], None] | None = None,
    breaking_change: str | None = None,
) -> dict[str, Any]:
    schema_text, schema, source_sha = _load_schema(schema_path)
    registered = client.register_artifact(artifact_id, schema_text, version="1")
    assert registered["ok"] is True, registered

    rules: dict[str, Any] = {}
    for rule_type, config in (("COMPATIBILITY", "BACKWARD"), ("VALIDITY", "FULL")):
        set_result = client.configure_rule(artifact_id, rule_type, config)
        assert set_result["ok"] is True, set_result
        readback = client.get_rule(artifact_id, rule_type)
        assert readback["ok"] is True, readback
        assert readback["config"] == config, readback
        rules[rule_type] = {
            "configured": set_result,
            "readback": readback,
        }

    compatible_schema = json.loads(json.dumps(schema))
    compatible_mutator(compatible_schema)
    compatible_text = json.dumps(compatible_schema, indent=2, sort_keys=True)
    compatible_dry_run = client.register_version(
        artifact_id, compatible_text, version="2", dry_run=True
    )
    compatible_register = client.register_version(artifact_id, compatible_text, version="2")
    expected_versions = ["1", "2"] if expect_compatible_pass else ["1"]
    if expect_compatible_pass:
        assert compatible_dry_run["ok"] is True, compatible_dry_run
        assert compatible_register["ok"] is True, compatible_register
    else:
        assert compatible_dry_run["ok"] is False, compatible_dry_run
        assert compatible_dry_run["status"] == 400, compatible_dry_run
        assert compatible_dry_run["rejection"] is not None, compatible_dry_run
        assert compatible_dry_run["rejection"]["rule_type"] == "COMPATIBILITY", compatible_dry_run
        assert compatible_register["ok"] is False, compatible_register
        assert compatible_register["status"] == 400, compatible_register
    versions_after_compatible = client.list_versions(artifact_id)
    assert versions_after_compatible["ok"] is True, versions_after_compatible
    observed_after_compatible = sorted(
        str(item.get("version")) for item in versions_after_compatible["versions"]
    )
    assert observed_after_compatible == expected_versions, versions_after_compatible
    compatible_outcome = {
        "change": compatible_change,
        "schema_sha256": hashlib.sha256(compatible_text.encode("utf-8")).hexdigest(),
        "dry_run": compatible_dry_run,
        "register": compatible_register,
        "accepted": expect_compatible_pass,
        "versions_after_attempt": {
            "count": versions_after_compatible["count"],
            "versions": versions_after_compatible["versions"],
            "latest_version": client.latest_version(artifact_id),
        },
    }

    breaking_observed: dict[str, Any] | None = None
    if breaking_mutator is not None:
        breaking_schema = json.loads(json.dumps(compatible_schema))
        breaking_mutator(breaking_schema)
        breaking_text = json.dumps(breaking_schema, indent=2, sort_keys=True)
        breaking_dry_run = client.register_version(
            artifact_id, breaking_text, version="3", dry_run=True
        )
        assert breaking_dry_run["ok"] is False, breaking_dry_run
        assert breaking_dry_run["status"] == 400, breaking_dry_run
        assert breaking_dry_run["rejection"] is not None, breaking_dry_run
        assert breaking_dry_run["rejection"]["rule_type"] == "COMPATIBILITY", breaking_dry_run
        breaking_register = client.register_version(artifact_id, breaking_text, version="3")
        assert breaking_register["ok"] is False, breaking_register
        assert breaking_register["status"] == 400, breaking_register
        versions_after = client.list_versions(artifact_id)
        assert versions_after["ok"] is True, versions_after
        observed_versions = sorted(str(item.get("version")) for item in versions_after["versions"])
        assert observed_versions == ["1", "2"], versions_after
        assert client.latest_version(artifact_id) == "2"
        breaking_observed = {
            "change": breaking_change,
            "schema_sha256": hashlib.sha256(breaking_text.encode("utf-8")).hexdigest(),
            "dry_run": breaking_dry_run,
            "register_attempt": breaking_register,
            "versions_after_rejection": {
                "count": versions_after["count"],
                "versions": versions_after["versions"],
                "latest_version": client.latest_version(artifact_id),
            },
        }

    return {
        "artifact_id": artifact_id,
        "source_path": schema_path.relative_to(ROOT).as_posix(),
        "source_sha256": source_sha,
        "registered": registered,
        "rules": rules,
        "compatible_v2": compatible_outcome,
        "breaking_v3": breaking_observed,
    }


def _add_trace_id_property(schema: dict[str, Any]) -> None:
    properties = schema["properties"]
    properties["bench_trace_id"] = {"type": ["string", "null"]}


def _break_required_field(schema: dict[str, Any]) -> None:
    properties = schema["properties"]
    properties["bench_required_break"] = {"type": "string", "minLength": 1}
    schema["required"].append("bench_required_break")


def _add_envelope_bench_note(schema: dict[str, Any]) -> None:
    identity = schema["properties"]["source_identity"]
    identity["properties"]["bench_note"] = {"type": ["string", "null"]}


def _healthy_payload(
    tenant: str,
    *,
    receipt_id: str,
    event_id: str,
    logical_request_id: str,
) -> dict[str, Any]:
    return {
        "schema_version": "1",
        "source_receipt_id": receipt_id,
        "source_event_id": event_id,
        "origin": "SYNTHETIC",
        "source_kind": "APP",
        "tenant_id": tenant,
        "logical_request_id": logical_request_id,
        "occurred_at": "2026-11-15T10:00:00Z",
        "first_observed_at": "2026-11-15T10:00:01Z",
        "outcome": "REQUEST_INTENT",
        "redaction_status": "SANITIZED",
    }


def _breaking_payload(
    tenant: str,
    *,
    receipt_id: str,
    event_id: str,
    logical_request_id: str,
) -> dict[str, Any]:
    payload = _healthy_payload(
        tenant,
        receipt_id=receipt_id,
        event_id=event_id,
        logical_request_id=logical_request_id,
    )
    payload["occurred_at"] = 1763200800
    return payload


def _insert_outbox(tenant: str, payload: Mapping[str, Any]) -> str:
    digest = canonical_payload_sha256(dict(payload))
    with psycopg.connect(DATABASE_URL) as db:
        db.execute(
            "INSERT INTO meterproof.outbox_events "
            "(tenant_id, source_kind, source_event_id, aggregate_id, event_type, payload, payload_sha256) "
            "VALUES (%s, %s, %s, %s, 'source.received', %s, %s)",
            (
                tenant,
                payload["source_kind"],
                payload["source_event_id"],
                payload["logical_request_id"],
                Jsonb(dict(payload)),
                digest,
            ),
        )
    return digest


def _inbox_rows(execution_id: str) -> list[dict[str, Any]]:
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as db:
        rows = db.execute(
            "SELECT tenant_id, source_kind, source_event_id, source_receipt_id, "
            "payload_sha256, first_topic, first_partition, first_offset, committed_at::text "
            "FROM meterproof_stream.stream_inbox WHERE execution_id=%s "
            "ORDER BY source_event_id",
            (execution_id,),
        ).fetchall()
    return list(rows)


def _raw_audit_counts(execution_id: str) -> list[dict[str, Any]]:
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as db:
        rows = db.execute(
            "SELECT disposition, count(*)::int AS count FROM meterproof_stream.raw_delivery_audit "
            "WHERE execution_id=%s GROUP BY disposition ORDER BY disposition",
            (execution_id,),
        ).fetchall()
    return list(rows)


def _flink_job(job_id: str) -> dict[str, Any]:
    status, body = _request_json("GET", f"{FLINK_URL}/jobs/{job_id}")
    if status != 200 or not isinstance(body, dict):
        raise AssertionError(f"Flink job status failed ({status}): {body}")
    return body


def _flink_checkpoints(job_id: str) -> dict[str, Any]:
    status, body = _request_json("GET", f"{FLINK_URL}/jobs/{job_id}/checkpoints")
    if status != 200 or not isinstance(body, dict):
        raise AssertionError(f"Flink checkpoints failed ({status}): {body}")
    return body


def _completed_checkpoint_ids(checkpoints: Mapping[str, Any]) -> list[int]:
    ids: set[int] = set()
    history = checkpoints.get("history")
    if isinstance(history, list):
        for row in history:
            if (
                isinstance(row, Mapping)
                and row.get("status") == "COMPLETED"
                and isinstance(row.get("id"), int | float)
            ):
                ids.add(int(row["id"]))
    latest = checkpoints.get("latest")
    if isinstance(latest, Mapping):
        completed = latest.get("completed")
        if (
            isinstance(completed, Mapping)
            and completed.get("status") == "COMPLETED"
            and isinstance(completed.get("id"), int | float)
        ):
            ids.add(int(completed["id"]))
    return sorted(ids)


def _flink_restart_count(job_id: str) -> int | None:
    status, body = _request_json("GET", f"{FLINK_URL}/jobs/{job_id}/metrics?get=numRestarts")
    if status == 200 and isinstance(body, list):
        for metric in body:
            if isinstance(metric, Mapping) and metric.get("id") == "numRestarts":
                raw_value = metric.get("value")
                if not isinstance(raw_value, str | int | float):
                    return None
                try:
                    return int(float(raw_value))
                except (TypeError, ValueError):
                    return None
    return None


def _job_snapshot(job_id: str) -> dict[str, Any]:
    job = _flink_job(job_id)
    checkpoints = _flink_checkpoints(job_id)
    return {
        "jid": job.get("jid"),
        "name": job.get("name"),
        "state": job.get("state"),
        "start-time": job.get("start-time"),
        "duration": job.get("duration"),
        "status-counts": job.get("status-counts"),
        "num_restarts": _flink_restart_count(job_id),
        "checkpoints": {
            "counts": checkpoints.get("counts"),
            "completed_ids": _completed_checkpoint_ids(checkpoints),
            "latest_completed": (
                checkpoints.get("latest", {}).get("completed")
                if isinstance(checkpoints.get("latest"), Mapping)
                else None
            ),
        },
    }


def _consume_dlq() -> list[dict[str, Any]]:
    result = _run(
        [
            "docker",
            "compose",
            "-f",
            str(COMPOSE),
            "exec",
            "-T",
            "kafka",
            "/opt/kafka/bin/kafka-console-consumer.sh",
            "--bootstrap-server",
            "kafka:9092",
            "--topic",
            DLQ_TOPIC,
            "--from-beginning",
            "--timeout-ms",
            "2000",
            "--property",
            "print.key=true",
            "--property",
            "print.value=true",
            "--property",
            f"key.separator={DLQ_SEPARATOR}",
            "--property",
            "null.literal=__MP_NULL__",
        ],
        timeout=30,
    )
    records: list[dict[str, Any]] = []
    for line in result.stdout.splitlines():
        if DLQ_SEPARATOR not in line:
            continue
        key_text, value_text = line.split(DLQ_SEPARATOR, 1)
        try:
            value = json.loads(value_text)
        except json.JSONDecodeError:
            continue
        records.append({"key": key_text, "value": value})
    return records


def _write_evidence(evidence: dict[str, Any]) -> None:
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def test_t13_schema_evolution_and_dlq_isolation() -> None:
    """Register governed schemas, evolve them, and prove live DLQ isolation in Flink."""
    registry_url = os.getenv("METERPROOF_APICURIO_URL", REGISTRY_URL)
    dsn = DATABASE_URL
    os.environ["METERPROOF_DATABASE_URL"] = dsn
    for secret in ("METERPROOF_SINK_PG_PASSWORD", "METERPROOF_CDC_PG_PASSWORD"):
        if not os.getenv(secret):
            raise AssertionError(f"{secret} must be set for the live T13 stack")
    jar_value = os.getenv("METERPROOF_T13_JAR")
    if not jar_value:
        raise AssertionError("METERPROOF_T13_JAR must point to the built Flink jar")
    jar_path = Path(jar_value)
    if not jar_path.is_file():
        raise AssertionError(f"METERPROOF_T13_JAR does not exist: {jar_path.name}")
    jar_sha = hashlib.sha256(jar_path.read_bytes()).hexdigest()

    # Phase 1: live registry governance (Apicurio v3, JSON Schema Draft 2020-12 checks).
    client = SchemaRegistryClient(registry_url, group_id=REGISTRY_GROUP)
    system_info = client.system_info()
    assert system_info.get("version") == "3.4.1", system_info
    group_result = client.ensure_group()
    assert group_result["ok"] is True, group_result
    receipt_evidence = _register_governed_artifact(
        client,
        RECEIPT_ARTIFACT,
        RECEIPT_SCHEMA_PATH,
        compatible_mutator=_add_trace_id_property,
        compatible_change="add optional nullable bench_trace_id property",
        breaking_mutator=_break_required_field,
        breaking_change="add required bench_required_break property",
    )
    envelope_evidence = _register_governed_artifact(
        client,
        ENVELOPE_ARTIFACT,
        ENVELOPE_SCHEMA_PATH,
        compatible_mutator=_add_envelope_bench_note,
        compatible_change=(
            "add named optional nullable source_identity.bench_note property to an "
            "additionalProperties=true object (Apicurio 3.4.1 BACKWARD treats the new named "
            "property constraint as a properties narrowing)"
        ),
        expect_compatible_pass=False,
    )
    registry_evidence = {
        "base_url_is_loopback": registry_url.startswith("http://127.0.0.1:"),
        "system_info": system_info,
        "group": group_result,
        "artifacts": {
            RECEIPT_ARTIFACT: receipt_evidence,
            ENVELOPE_ARTIFACT: envelope_evidence,
        },
    }

    # Phase 2: prepare live database, topics, and Debezium connector.
    alembic = _run(
        [sys.executable, "-B", "-m", "alembic", "-c", "infra/db/alembic.ini", "upgrade", "head"],
        timeout=120,
        env={
            **os.environ,
            "METERPROOF_DATABASE_URL": dsn.replace("postgresql://", "postgresql+psycopg://", 1),
        },
    )
    _require_success(alembic, "alembic upgrade head")
    ensure_p4_kafka_topics(COMPOSE)
    ensure_schema_registry_topics(COMPOSE)
    ledger_env = os.environ.get("METERPROOF_P4_CUT_REGISTRY")
    if ledger_env:
        ledger = Path(ledger_env)
        if not ledger.is_absolute():
            ledger = (ROOT / ledger).resolve()
    else:
        ledger = Path(tempfile.gettempdir()) / f"meterproof-t13-{uuid4().hex}.sqlite3"
        os.environ["METERPROOF_P4_CUT_REGISTRY"] = str(ledger)
    if not ledger.exists():
        bootstrap_cut_registry(legacy_namespaces=[CONNECTOR_NAME])
    ensure_p4_database_setup(
        dsn,
        connector_name=CONNECTOR_NAME,
        slot_name=SLOT_NAME,
    )
    connector_config: dict[str, Any] = dict(
        json.loads(CONNECTOR_TEMPLATE.read_text(encoding="utf-8"))["config"]
    )
    connector_config.update(
        {
            "database.user": "meterproof_cdc_reader",
            "database.password": os.environ["METERPROOF_CDC_PG_PASSWORD"],
            "database.dbname": dsn.rsplit("/", 1)[1],
            "slot.name": SLOT_NAME,
        }
    )
    deploy_connector_config(CONNECTOR_NAME, connector_config)

    # Phase 3: live streaming-dlq Flink job and schema evolution scenario.
    suffix = uuid4().hex[:10]
    execution = f"t13-{suffix}"
    tenant = f"t13-tenant-{suffix}"
    logical_request_id = f"{tenant}-request"
    h1_event, h2_event, h3_event = (f"{tenant}-h{i}" for i in (1, 2, 3))
    b1_event = f"{tenant}-b1"
    h1_receipt, h2_receipt, h3_receipt = (f"{tenant}-rcpt-h{i}" for i in (1, 2, 3))
    b1_receipt = f"{tenant}-rcpt-b1"
    h1_payload = _healthy_payload(
        tenant,
        receipt_id=h1_receipt,
        event_id=h1_event,
        logical_request_id=logical_request_id,
    )
    h2_payload = _healthy_payload(
        tenant,
        receipt_id=h2_receipt,
        event_id=h2_event,
        logical_request_id=logical_request_id,
    )
    h3_payload = _healthy_payload(
        tenant,
        receipt_id=h3_receipt,
        event_id=h3_event,
        logical_request_id=logical_request_id,
    )
    b1_payload = _breaking_payload(
        tenant,
        receipt_id=b1_receipt,
        event_id=b1_event,
        logical_request_id=logical_request_id,
    )

    metadata = {
        payload["source_receipt_id"]: {
            "provider_id": None,
            "provider_account_ref": None,
            "admitted_at": "2026-11-15T10:00:02Z",
            "revision_number": None,
            "invoice_import_id": None,
            "payload_sha256": canonical_payload_sha256(payload),
        }
        for payload in (h1_payload, h2_payload, h3_payload)
    }
    sidecar: dict[str, Any] = {
        "schema": "meterproof.p4.flink-sidecar.v1",
        "execution_id": execution,
        "descriptor_sha256": "a" * 64,
        "source_manifest_sha256": "b" * 64,
        "tenant_id": tenant,
        "origin": "SYNTHETIC",
        "billing_period": {
            "billing_period_id": "2026-11-01_UTC",
            "start": "2026-11-01T00:00:00Z",
            "end": "2026-12-01T00:00:00Z",
            "time_zone": "UTC",
        },
        "as_known_at": "2026-12-04T00:00:00Z",
        "price_policy": {
            "price_policy_version": "t13-v1",
            "unit_price_usd": "0.05",
            "currency": "USD",
            "rounding_mode": "ROUND_HALF_EVEN",
        },
        "candidate_receipt_ids": {"T13-CASE": sorted([h1_receipt, h2_receipt, h3_receipt])},
        "candidate_source_exclusions": {"T13-CASE": []},
        "receipt_metadata": metadata,
        "invoice_imports": {},
    }
    sidecar["sidecar_sha256"] = canonical_payload_sha256(sidecar)
    bounds: list[dict[str, Any]] = []

    container_sidecar = f"/tmp/{execution}-sidecar.json"
    container_bounds = f"/tmp/{execution}-bounds.json"
    container_jar = f"/tmp/{execution}.jar"
    container_evidence = "/opt/meterproof/checkpoints/t13-evidence"

    with tempfile.TemporaryDirectory(prefix="meterproof-t13-") as temp_dir:
        temp_path = Path(temp_dir)
        sidecar_file = temp_path / "sidecar.json"
        bounds_file = temp_path / "bounds.json"
        sidecar_file.write_text(json.dumps(sidecar, sort_keys=True), encoding="utf-8")
        bounds_file.write_text(json.dumps(bounds), encoding="utf-8")
        _require_success(
            _run(["docker", "cp", str(jar_path), f"meterproof-flink-jobmanager-1:{container_jar}"]),
            "copy jar to jobmanager",
        )
        for container in ("meterproof-flink-jobmanager-1", "meterproof-flink-taskmanager-1"):
            _require_success(
                _run(["docker", "cp", str(sidecar_file), f"{container}:{container_sidecar}"]),
                f"copy sidecar to {container}",
            )
            _require_success(
                _run(["docker", "cp", str(bounds_file), f"{container}:{container_bounds}"]),
                f"copy bounds to {container}",
            )

    submit = _docker_exec(
        "meterproof-flink-jobmanager-1",
        [
            "/opt/flink/bin/flink",
            "run",
            "-d",
            "-c",
            "io.meterproof.flink.CandidateJob",
            container_jar,
            container_sidecar,
            container_bounds,
            container_evidence,
        ],
        env={"METERPROOF_FLINK_MODE": "streaming-dlq"},
        timeout=120,
    )
    submit_output = _require_success(submit, "flink run streaming-dlq")
    match = re.search(r"JobID\s+([0-9a-f]+)", submit_output)
    if match is None:
        raise AssertionError(f"unable to parse JobID from submit output: {submit_output}")
    job_id = match.group(1)

    _wait_for(
        lambda: _flink_job(job_id).get("state") == "RUNNING",
        description="Flink job RUNNING",
        timeout=60,
    )
    _wait_for(
        lambda: _completed_checkpoint_ids(_flink_checkpoints(job_id)),
        description="first completed Flink checkpoint",
        timeout=60,
    )
    time.sleep(2.0)
    initial_job = _job_snapshot(job_id)

    # H1: healthy baseline admission.
    h1_sha = _insert_outbox(tenant, h1_payload)
    _wait_for(
        lambda: any(row["source_event_id"] == h1_event for row in _inbox_rows(execution)),
        description="H1 admitted to stream_inbox",
        timeout=90,
    )
    if _flink_job(job_id).get("state") != "RUNNING":
        raise AssertionError("Flink job stopped after H1")
    h1_snapshot = _job_snapshot(job_id)

    # Additive nullable outbox column (compatible table evolution).
    with psycopg.connect(dsn, autocommit=True) as db:
        db.execute("ALTER TABLE meterproof.outbox_events ADD COLUMN bench_note text")

    # H2: healthy admission after table evolution, same job, no loss.
    h2_sha = _insert_outbox(tenant, h2_payload)
    _wait_for(
        lambda: any(row["source_event_id"] == h2_event for row in _inbox_rows(execution)),
        description="H2 admitted to stream_inbox after ALTER TABLE",
        timeout=90,
    )
    h2_snapshot = _job_snapshot(job_id)
    assert h2_snapshot["state"] == "RUNNING", h2_snapshot
    assert h2_snapshot["jid"] == job_id, h2_snapshot
    if h2_snapshot["num_restarts"] is not None:
        assert h2_snapshot["num_restarts"] == 0, h2_snapshot

    # B1: hash-valid but schema-breaking payload must be isolated to the DLQ topic.
    b1_sha = _insert_outbox(tenant, b1_payload)
    dlq_matches = _wait_for(
        lambda: [
            record
            for record in _consume_dlq()
            if isinstance(record.get("value"), dict)
            and b1_event in str(record["value"].get("raw_record", ""))
        ],
        description="B1 schema violation in DLQ topic",
        timeout=90,
    )
    b1_record = dlq_matches[0]
    b1_value = b1_record["value"]
    assert b1_value.get("dlq_schema") == "meterproof.dlq.v1", b1_value
    assert b1_value.get("reason_code") == "INVALID_RECEIPT", b1_value
    assert b1_record["key"] == f"{tenant}|APP|{b1_event}", b1_record
    inbox_after_b1 = _inbox_rows(execution)
    assert not any(row["source_event_id"] == b1_event for row in inbox_after_b1)
    assert _flink_job(job_id).get("state") == "RUNNING"

    # H3: healthy admission after poison record; job and checkpoints stay alive.
    before_h3_checkpoints = _completed_checkpoint_ids(_flink_checkpoints(job_id))
    h3_sha = _insert_outbox(tenant, h3_payload)
    _wait_for(
        lambda: any(row["source_event_id"] == h3_event for row in _inbox_rows(execution)),
        description="H3 admitted to stream_inbox after DLQ isolation",
        timeout=90,
    )
    _wait_for(
        lambda: any(
            checkpoint_id > max(before_h3_checkpoints, default=0)
            for checkpoint_id in _completed_checkpoint_ids(_flink_checkpoints(job_id))
        ),
        description="checkpoint completing after H3",
        timeout=60,
    )
    final_snapshot = _job_snapshot(job_id)
    assert final_snapshot["state"] == "RUNNING", final_snapshot
    assert final_snapshot["jid"] == job_id, final_snapshot
    if final_snapshot["num_restarts"] is not None:
        assert final_snapshot["num_restarts"] == 0, final_snapshot

    inbox = _inbox_rows(execution)
    inbox_events = sorted(str(row["source_event_id"]) for row in inbox)
    assert inbox_events == sorted([h1_event, h2_event, h3_event]), inbox
    assert not any(event_id == b1_event for event_id in inbox_events)
    audit_counts = _raw_audit_counts(execution)
    account_map = {str(row["disposition"]): int(row["count"]) for row in audit_counts}
    assert account_map.get("ADMITTED") == 3, audit_counts
    assert all(row["payload_sha256"] in {h1_sha, h2_sha, h3_sha} for row in inbox)

    connector_status = _request_json(
        "GET", f"http://127.0.0.1:8083/connectors/{CONNECTOR_NAME}/status"
    )[1]

    evidence: dict[str, Any] = {
        "schema": "meterproof.t13.schema_evolution_results.v1",
        "origin": "SYNTHETIC",
        "code_sha": _run(["git", "rev-parse", "HEAD"]).stdout.strip(),
        "flink_jar": {
            "relative_name": jar_path.name,
            "sha256": jar_sha,
        },
        "registry": registry_evidence,
        "live": {
            "execution_id": execution,
            "tenant_id": tenant,
            "job_id": job_id,
            "submit_output_tail": submit_output.strip().splitlines()[-3:],
            "initial_job": initial_job,
            "h1": {
                "event_id": h1_event,
                "receipt_id": h1_receipt,
                "payload_sha256": h1_sha,
                "in_inbox": True,
                "job": h1_snapshot,
            },
            "table_evolution": {
                "statement": "ALTER TABLE meterproof.outbox_events ADD COLUMN bench_note text",
                "applied": True,
            },
            "h2": {
                "event_id": h2_event,
                "receipt_id": h2_receipt,
                "payload_sha256": h2_sha,
                "in_inbox": True,
                "job": h2_snapshot,
            },
            "b1": {
                "event_id": b1_event,
                "receipt_id": b1_receipt,
                "payload_sha256": b1_sha,
                "mutation": "occurred_at changed from ISO string to integer",
                "in_inbox": False,
                "dlq_record": b1_record,
            },
            "h3": {
                "event_id": h3_event,
                "receipt_id": h3_receipt,
                "payload_sha256": h3_sha,
                "in_inbox": True,
                "job": final_snapshot,
            },
            "inbox": inbox,
            "raw_delivery_audit_counts": audit_counts,
            "connector_status": connector_status,
            "final_job_state_before_cancel": final_snapshot["state"],
            "cancel_http_status": None,
        },
    }
    try:
        cancel_status, _cancel_body = _request_json(
            "PATCH", f"{FLINK_URL}/jobs/{job_id}?mode=cancel"
        )
        evidence["live"]["cancel_http_status"] = cancel_status
    finally:
        _write_evidence(evidence)
