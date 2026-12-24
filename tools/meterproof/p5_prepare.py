"""P4 same-cut lab setup: raw ingress, WAL captures and sealed neutral metadata only."""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import psycopg

from core.evidence.adapters.invoice_csv import import_invoice_csv
from core.replay.seal_snapshot import seal_frozen
from services.durable_worker.worker import process_event_once
from services.ingestion_api.auth import APIClient, ProviderBinding
from services.ingestion_api.contracts import canonical_payload_sha256
from services.ingestion_api.invoice_imports import persist_invoice_import
from services.ingestion_api.storage import ingest_receipt
from tools.meterproof.freeze_manifest import freeze_manifest
from tools.meterproof.p4_candidate_lab import COMPOSE, command
from tools.meterproof.p4_candidate_lab import DSN as DEFAULT_DSN

DSN = os.environ.get("METERPROOF_P5_DATABASE_URL", DEFAULT_DSN)
CONNECTOR = os.environ.get("METERPROOF_P5_CONNECTOR", "meterproof-wave07-connector")
SLOT = os.environ.get("METERPROOF_P5_SLOT", "meterproof_outbox_slot")

ARTIFACTS = Path(
    os.environ.get("METERPROOF_P5_ARTIFACTS", "D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07")
)
from tools.meterproof.p4_cdc import consume_topic_records
from tools.meterproof.p4_d11_verify import request_json
from tools.meterproof.p4_handshake import reconcile_identities, seal_descriptor, validate_topology
from tools.meterproof.p4_identities import (
    capture_kafka_offset_bounds,
    validate_transport_and_receipt,
)
from tools.meterproof.p4_setup import (
    BUSINESS_TOPICS,
    ensure_p4_database_setup,
    ensure_p4_kafka_topics,
)


def write(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, sort_keys=True, indent=2), encoding="utf-8")


def live_topology(topics: list[str]) -> list[dict]:
    bounds = capture_kafka_offset_bounds(COMPOSE, topics)
    out = []
    for topic in topics:
        raw = command(
            [
                "docker",
                "exec",
                "meterproof-kafka-1",
                "/opt/kafka/bin/kafka-topics.sh",
                "--bootstrap-server",
                "kafka:9092",
                "--describe",
                "--topic",
                topic,
            ]
        )
        match = re.search(r"TopicId:\s*(\S+)", raw)
        if match is None:
            raise ValueError("broker topic ID unavailable")
        partitions = sorted(p for (t, p) in bounds if t == topic)
        out.append(
            {
                "topic": topic,
                "topic_id": match[1],
                "partitions": partitions,
                "start_offsets": {str(p): bounds[(topic, p)][0] for p in partitions},
                "end_offsets": {str(p): bounds[(topic, p)][1] for p in partitions},
            }
        )
    return out


def prepare(
    *,
    jar_path: Path | None = None,
    artifact_root: Path | None = None,
    dsn: str | None = None,
    connector_name: str | None = None,
    slot_name: str | None = None,
) -> Path:
    root = artifact_root or Path(os.environ.get("METERPROOF_P5_ARTIFACTS", str(ARTIFACTS)))
    db_dsn = dsn or os.environ.get("METERPROOF_P5_DATABASE_URL", DSN)
    connector = connector_name or os.environ.get("METERPROOF_P5_CONNECTOR", CONNECTOR)
    slot = slot_name or os.environ.get("METERPROOF_P5_SLOT", SLOT)
    os.environ["METERPROOF_SINK_PG_PASSWORD"] = secrets.token_hex(24)
    os.environ["METERPROOF_CDC_PG_PASSWORD"] = secrets.token_hex(24)
    os.environ["METERPROOF_FLINK_CHECKPOINTS_DIR"] = str(root / "flink-checkpoints")
    os.environ["METERPROOF_CONNECT_PLUGINS_DIR"] = str(root / "connect-plugins")
    command(["docker", "compose", "-f", COMPOSE, "--profile", "cdc", "up", "-d", "connect"])
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        try:
            request_json("http://localhost:8083/connector-plugins")
            break
        except OSError:
            time.sleep(2)
    else:
        raise RuntimeError("Connect readiness timeout")
    ensure_p4_database_setup(db_dsn, connector_name=connector, slot_name=slot)
    # The standalone P5 runner cannot rely on preceding P4 integration fixtures.
    ensure_p4_kafka_topics(COMPOSE)
    from tools.meterproof.p4_cdc import CONNECTOR_TEMPLATE, deploy_connector_config

    config = json.loads(CONNECTOR_TEMPLATE.read_text())["config"]
    config.update(
        {
            "database.user": "meterproof_cdc_reader",
            "database.password": os.environ["METERPROOF_CDC_PG_PASSWORD"],
            "database.dbname": db_dsn.rsplit("/", 1)[1],
            "slot.name": slot,
        }
    )
    deploy_connector_config(connector, config)
    label = "p44-" + uuid4().hex[:10]
    directory = root / label
    directory.mkdir()
    tenant = label
    client = APIClient(tenant, ProviderBinding("openrouter", label + "-account"))
    base = {
        "schema_version": "1",
        "origin": "SYNTHETIC",
        "tenant_id": tenant,
        "logical_request_id": label + "-request",
        "provider_attempt_id": label + "-attempt",
        "occurred_at": "2026-11-15T10:00:00Z",
        "first_observed_at": "2026-11-15T10:00:01Z",
        "redaction_status": "SANITIZED",
    }
    app = {
        **base,
        "source_kind": "APP",
        "source_event_id": label + "-app",
        "source_receipt_id": label + "-app-receipt",
        "outcome": "APP_OBSERVED_SUCCESS",
    }
    provider = {
        **base,
        "source_kind": "PROVIDER",
        "source_event_id": label + "-provider",
        "source_receipt_id": label + "-provider-receipt",
        "provider_generation_id": label + "-generation",
        "occurred_at": "2026-11-15T10:00:02Z",
        "first_observed_at": "2026-11-15T10:00:03Z",
        "outcome": "PROVIDER_CONFIRMED_BILLED",
        "known_provider_cost_usd": "0.012000000000",
        "provider_amount_evidence_id": label + "-amount",
    }
    temporal = os.getenv("METERPROOF_P44_TEMPORAL") == "1"
    raw_receipts = [app, provider]
    if temporal:
        revision = {
            **provider,
            "source_event_id": label + "-provider-revision2",
            "source_receipt_id": label + "-provider-revision2-receipt",
            "known_provider_cost_usd": "0.015000000000",
            "provider_amount_evidence_id": label + "-amount-revision2",
        }
        october = {
            **app,
            "source_event_id": label + "-oct-app",
            "source_receipt_id": label + "-oct-app-receipt",
            "logical_request_id": label + "-oct-request",
            "provider_attempt_id": label + "-oct-attempt",
            "occurred_at": "2026-10-31T23:59:59Z",
            "first_observed_at": "2026-11-15T10:00:25Z",
        }
        cross = {
            **provider,
            "source_event_id": label + "-cross-provider",
            "source_receipt_id": label + "-cross-provider-receipt",
            "logical_request_id": label + "-oct-request",
            "provider_attempt_id": label + "-oct-attempt",
            "provider_generation_id": label + "-oct-generation",
            "known_provider_cost_usd": "0.990000000000",
            "occurred_at": "2026-11-15T10:00:05Z",
            "first_observed_at": "2026-11-15T10:00:26Z",
        }
        boundary = {
            **app,
            "source_event_id": label + "-end-boundary",
            "source_receipt_id": label + "-end-boundary-receipt",
            "logical_request_id": label + "-boundary-request",
            "provider_attempt_id": label + "-boundary-attempt",
            "occurred_at": "2026-12-01T00:00:00Z",
            "first_observed_at": "2026-12-01T00:00:01Z",
        }
        postcut = {
            **app,
            "source_event_id": label + "-after-cut",
            "source_receipt_id": label + "-after-cut-receipt",
            "logical_request_id": label + "-after-cut-request",
            "provider_attempt_id": label + "-after-cut-attempt",
            "first_observed_at": "2026-12-05T00:00:00Z",
        }
        raw_receipts.extend([revision, october, cross, boundary, postcut])
    for receipt in raw_receipts:
        ingest_receipt(receipt, client)
    csv = directory / "invoice.csv"
    csv.write_text(
        "invoice_line_id,segment_id,billing_period_id,source_reference,invoice_amount_usd,occurred_at,first_observed_at\n"
        + f"{label},segment-1,2026-11-01_UTC,{label}-row,0.05,2026-11-15T10:00:04Z,2026-11-15T10:00:05Z\n",
        encoding="utf-8",
    )
    imported = import_invoice_csv(
        csv,
        tenant_id=tenant,
        expected_segments=("segment-1",),
        coverage_path=directory / "invoice-coverage.json",
    )
    with psycopg.connect(db_dsn) as db:
        persist_invoice_import(
            db,
            tenant_id=tenant,
            invoice_import_id=label + "-import",
            billing_period_id="2026-11-01_UTC",
            first_observed_at=datetime(2026, 11, 15, 10, 0, 5, tzinfo=UTC),
            import_result=imported,
        )
        db.execute(
            "INSERT INTO meterproof.price_policies(tenant_id,price_policy_version,currency,unit_price_usd,rounding_mode,effective_from) VALUES (%s,'demo-v1','USD',0.05,'ROUND_HALF_EVEN','2026-11-01T00:00:00Z')",
            (tenant,),
        )
    receipts = [*raw_receipts, *imported.receipts]
    for receipt in receipts:
        process_event_once(
            tenant_id=tenant,
            source_kind=receipt["source_kind"],
            source_event_id=receipt["source_event_id"],
            worker_id="p44-lab",
        )
    period = {
        "billing_period_id": "2026-11-01_UTC",
        "start": "2026-11-01T00:00:00Z",
        "end": "2026-12-01T00:00:00Z",
        "time_zone": "UTC",
    }
    code = command(["git", "rev-parse", "HEAD"]).strip()
    with psycopg.connect(db_dsn) as db:
        frozen = freeze_manifest(
            db,
            tenant_id=tenant,
            run_id=label,
            billing_period=period,
            origin="SYNTHETIC",
            as_known_at="2026-12-04T00:00:00Z",
            price_policy_version="demo-v1",
            candidate_receipt_ids={"P44-SAME-CUT": [r["source_receipt_id"] for r in receipts]},
            candidate_source_exclusions={"P44-SAME-CUT": []},
            sql_git_sha=code,
            oracle_fixture_sha256=canonical_payload_sha256(
                {
                    "hand_expectation": {
                        "units": 1,
                        "charge": "0.05",
                        "known_spend": "0.012",
                        "invoice": "0.05",
                    }
                }
            ),
            include_snapshot=True,
        )
    digest = seal_frozen(frozen, directory / "sealed", Path.cwd())
    snapshot = json.loads((directory / "sealed/snapshot.json").read_text())
    tables = snapshot["tables"]
    manifest = frozen.manifest
    captures = []
    for topic in BUSINESS_TOPICS.values():
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            all_records = consume_topic_records(COMPOSE, topic, timeout_ms=2000)
            found = [
                r
                for r in all_records
                if r["value"] and r["value"].get("source_identity", {}).get("tenant_id") == tenant
            ]
            if found:
                break
            time.sleep(2)
        else:
            raise RuntimeError("WAL delivery missing " + topic)
        captures.extend(found)
    by_id = {r["source_receipt_id"]: r for r in tables["source_receipts"]}
    expected = [
        (
            tenant,
            r["source_kind"],
            r["source_event_id"],
            r["source_receipt_id"],
            r["payload_sha256"],
        )
        for r in by_id.values()
    ]
    transport = []
    for r in captures:
        valid = validate_transport_and_receipt(r["value"])
        p = valid["payload"]
        transport.append(
            {
                "identity": (
                    p["tenant_id"],
                    p["source_kind"],
                    p["source_event_id"],
                    p["source_receipt_id"],
                    valid["source_identity"]["payload_sha256"],
                ),
                "topic": r["topic"],
                "partition": r["partition"],
                "offset": r["offset"],
            }
        )
    reconciliation = reconcile_identities(expected, transport, tenant_id=tenant)
    write(directory / "identity-reconciliation.json", reconciliation)
    write(directory / "captures.json", captures)
    topics = list(BUSINESS_TOPICS.values())
    topology = live_topology(topics)
    offsets = []
    for t in topology:
        for partition in t["partitions"]:
            selected = [
                r["offset"]
                for r in captures
                if r["topic"] == t["topic"] and r["partition"] == partition
            ]
            start = min(selected) if selected else t["end_offsets"][str(partition)]
            end = max(selected) + 1 if selected else start
            offsets.append(
                {"topic": t["topic"], "partition": partition, "start": start, "end": end}
            )
    metadata = {}
    admissions = {r["source_receipt_id"]: r for r in tables["source_admissions"]}
    revisions = {r["source_receipt_id"]: r for r in tables["provider_observation_revisions"]}
    outbox = {r["payload"]["source_receipt_id"]: r for r in tables["outbox_events"]}
    for rid, r in by_id.items():
        metadata[rid] = {
            "provider_id": r["provider_id"],
            "provider_account_ref": r["provider_account_ref"],
            "admitted_at": admissions[rid]["admitted_at"],
            "revision_number": revisions.get(rid, {}).get("revision_number"),
            "invoice_import_id": outbox[rid]["invoice_import_id"],
            "payload_sha256": r["payload_sha256"],
        }
    imports = {}
    for imp in tables["invoice_imports"]:
        coverage = imp["coverage_evidence"]
        imports[imp["invoice_import_id"]] = {
            **imp,
            "coverage_evidence": {**coverage, "status": coverage["evidence_state"]},
            "expected_source_event_ids": sorted(
                r["source_event_id"]
                for r in tables["outbox_events"]
                if r["invoice_import_id"] == imp["invoice_import_id"]
            ),
        }
    sidecar = {
        "schema": "meterproof.p4.flink-sidecar.v1",
        "tenant_id": tenant,
        "origin": "SYNTHETIC",
        "billing_period": period,
        "as_known_at": manifest["as_known_at"],
        "price_policy": tables["price_policies"][0],
        "candidate_receipt_ids": manifest["candidate_receipt_ids"],
        "candidate_source_exclusions": manifest["candidate_source_exclusions"],
        "external_provider_scope": manifest["external_provider_scope"],
        "receipt_metadata": metadata,
        "invoice_imports": imports,
        "source_manifest_sha256": manifest["manifest_sha256"],
    }
    jar = jar_path or root / "flink-jars/p43-business/meterproof-flink-candidate-0.1.0.jar"
    descriptor = seal_descriptor(
        {
            "schema": "meterproof.p4.input.v1",
            "source_manifest_sha256": manifest["manifest_sha256"],
            "bundle_digest": digest,
            "tenant_id": tenant,
            "origin": "SYNTHETIC",
            "case_ids": ["P44-SAME-CUT"],
            "policy_sha256": canonical_payload_sha256(sidecar["price_policy"]),
            "flink_code_sha": code,
            "jar_sha256": hashlib.sha256(jar.read_bytes()).hexdigest(),
            "metadata_sha256": canonical_payload_sha256(sidecar),
            "postgres_snapshot": manifest["app_source_cut"]["postgres_snapshot_cut"],
            "postgres_lsn": manifest["app_source_cut"]["postgres_lsn"],
            "cdc_handoff": {
                "connector": connector,
                "identity_sha256": reconciliation["identity_sha256"],
                "capture_provenance": sorted({r["value"]["debezium"]["op"] for r in captures}),
            },
            "offsets": offsets,
            "topics": [
                {k: v for k, v in t.items() if k not in {"start_offsets", "end_offsets"}}
                for t in topology
            ],
        }
    )
    validate_topology(descriptor, topology)
    write(directory / "descriptor.json", descriptor)
    write(directory / "metadata.json", sidecar)
    write(directory / "topology.json", topology)
    print("P44 PREPARED", str(directory), flush=True)
    return directory


if __name__ == "__main__":
    prepare()
