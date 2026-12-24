"""Materialize handwritten raw cases without supplying expected facts to an engine."""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import time
from pathlib import Path
from uuid import uuid4

import psycopg

from core.comparator import canonical_sha256
from core.replay.seal_snapshot import seal_frozen
from services.durable_worker.worker import process_event_once
from services.ingestion_api.auth import APIClient, ProviderBinding
from services.ingestion_api.storage import ingest_receipt
from tools.meterproof.freeze_manifest import freeze_manifest
from tools.meterproof.p4_candidate_lab import COMPOSE, command
from tools.meterproof.p4_candidate_lab import DSN as DEFAULT_DSN

DSN = os.environ.get("METERPROOF_P5_DATABASE_URL", DEFAULT_DSN)
CONNECTOR = os.environ.get("METERPROOF_P5_CONNECTOR", "meterproof-wave07-connector")
SLOT = os.environ.get("METERPROOF_P5_SLOT", "meterproof_outbox_slot")
from tools.meterproof.p4_cdc import (
    CONNECTOR_TEMPLATE,
    consume_topic_records,
    deploy_connector_config,
)
from tools.meterproof.p4_d11_verify import request_json
from tools.meterproof.p4_handshake import reconcile_identities, seal_descriptor
from tools.meterproof.p4_identities import validate_transport_and_receipt
from tools.meterproof.p4_setup import (
    BUSINESS_TOPICS,
    ensure_p4_database_setup,
    ensure_p4_kafka_topics,
)
from tools.meterproof.p4_wave_lab import live_topology, write

ROOT = Path(
    os.environ.get("METERPROOF_P5_ARTIFACTS", "D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07")
)


def namespace_cases(cases: list[dict], namespace: str) -> list[dict]:
    """One-to-one identity renaming only, applied equally to inputs and answers."""
    fields = {
        "source_receipt_id",
        "source_event_id",
        "logical_request_id",
        "provider_attempt_id",
        "provider_generation_id",
        "provider_amount_evidence_id",
    }
    identities = {
        r["body"][key]
        for case in cases
        for r in case["receipts"]
        for key in fields
        if r["body"].get(key)
    }
    identities.add("manual-account")
    pattern = re.compile("|".join(re.escape(s) for s in sorted(identities, key=len, reverse=True)))
    return json.loads(pattern.sub(lambda m: namespace + "-" + m.group(), json.dumps(cases)))


def prepare_manual(
    *,
    reference: Path,
    price: str,
    jar: Path,
    artifact_root: Path | None = None,
    dsn: str | None = None,
    connector_name: str | None = None,
    slot_name: str | None = None,
) -> tuple[Path, list[dict]]:
    root = artifact_root or Path(os.environ.get("METERPROOF_P5_ARTIFACTS", str(ROOT)))
    db_dsn = dsn or os.environ.get("METERPROOF_P5_DATABASE_URL", DSN)
    connector = connector_name or os.environ.get("METERPROOF_P5_CONNECTOR", CONNECTOR)
    slot = slot_name or os.environ.get("METERPROOF_P5_SLOT", SLOT)
    specification = json.loads(reference.read_text())
    label = "manual-" + uuid4().hex[:10]
    cases = namespace_cases(
        [c for c in specification["cases"] if c["unit_price_usd"] == price], label
    )
    directory = root / label
    directory.mkdir()
    os.environ["METERPROOF_SINK_PG_PASSWORD"] = secrets.token_hex(24)
    os.environ["METERPROOF_CDC_PG_PASSWORD"] = secrets.token_hex(24)
    os.environ["METERPROOF_CONNECT_PLUGINS_DIR"] = str(root / "connect-plugins")
    os.environ["METERPROOF_FLINK_CHECKPOINTS_DIR"] = str(root / "flink-checkpoints")
    command(["docker", "compose", "-f", COMPOSE, "--profile", "cdc", "up", "-d", "connect"])
    deadline = time.monotonic() + 90
    while True:
        try:
            request_json("http://localhost:8083/connector-plugins")
            break
        except OSError:
            if time.monotonic() > deadline:
                raise
            time.sleep(2)
    ensure_p4_database_setup(db_dsn, connector_name=connector, slot_name=slot)
    ensure_p4_kafka_topics(COMPOSE)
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
    client = APIClient(label, ProviderBinding("openrouter", label + "-manual-account"))
    memberships: dict[str, list[str]] = {}
    for case in cases:
        memberships[case["case_id"]] = []
        for raw in case["receipts"]:
            body = dict(raw["body"], tenant_id=label)
            ingest_receipt(body, client)
            process_event_once(
                tenant_id=label,
                source_kind=body["source_kind"],
                source_event_id=body["source_event_id"],
                worker_id="p5-manual",
            )
            memberships[case["case_id"]].append(body["source_receipt_id"])
    with psycopg.connect(db_dsn) as db:
        db.execute(
            "INSERT INTO meterproof.price_policies VALUES (%s,'p5-manual-v1','USD',%s,'ROUND_HALF_EVEN','2026-11-01T00:00:00Z')",
            (label, price),
        )
        db.commit()  # The freezer must establish repeatable-read before its first query.
        frozen = freeze_manifest(
            db,
            tenant_id=label,
            run_id=label,
            billing_period=specification["billing_period"],
            origin="SYNTHETIC",
            as_known_at=specification["as_known_at"],
            price_policy_version="p5-manual-v1",
            candidate_receipt_ids=memberships,
            candidate_source_exclusions={c: [] for c in memberships},
            sql_git_sha=command(["git", "rev-parse", "HEAD"]).strip(),
            oracle_fixture_sha256=hashlib.sha256(reference.read_bytes()).hexdigest(),
            include_snapshot=True,
        )
    bundle = seal_frozen(frozen, directory / "sealed", Path.cwd())
    snapshot = json.loads((directory / "sealed/snapshot.json").read_text())
    _seal_transport(directory, snapshot, bundle, jar, connector_name=connector)
    expected = [
        {"case_id": c["case_id"], "origin": "SYNTHETIC", "facts": c["expected_facts"]}
        for c in cases
    ]
    write(directory / "manual-expected.json", expected)
    return directory, expected


def _seal_transport(
    directory: Path, snapshot: dict, bundle: str, jar: Path, *, connector_name: str | None = None
) -> None:
    connector = connector_name or os.environ.get("METERPROOF_P5_CONNECTOR", CONNECTOR)
    source = snapshot["source_manifest"]
    tables = snapshot["tables"]
    wanted = {r["source_receipt_id"]: r for r in tables["source_receipts"]}
    captures = []
    for kind, topic in BUSINESS_TOPICS.items():
        required = {rid for rid, r in wanted.items() if r["source_kind"] == kind}
        if not required:
            continue
        deadline = time.monotonic() + 45
        while True:
            selected = [
                r
                for r in consume_topic_records(COMPOSE, topic, timeout_ms=2000)
                if r["value"]
                and r["value"].get("source_identity", {}).get("tenant_id") == source["tenant_id"]
            ]
            if required <= {r["value"]["payload"]["source_receipt_id"] for r in selected}:
                captures.extend(selected)
                break
            if time.monotonic() > deadline:
                raise RuntimeError("manual source delivery incomplete: " + kind)
            time.sleep(2)
    deliveries = []
    for capture in captures:
        value = validate_transport_and_receipt(capture["value"])
        body = value["payload"]
        deliveries.append(
            {
                "identity": (
                    body["tenant_id"],
                    body["source_kind"],
                    body["source_event_id"],
                    body["source_receipt_id"],
                    value["source_identity"]["payload_sha256"],
                ),
                "topic": capture["topic"],
                "partition": capture["partition"],
                "offset": capture["offset"],
            }
        )
    expected = [
        (
            r["tenant_id"],
            r["source_kind"],
            r["source_event_id"],
            r["source_receipt_id"],
            r["payload_sha256"],
        )
        for r in wanted.values()
    ]
    reconciliation = reconcile_identities(expected, deliveries, tenant_id=source["tenant_id"])
    topology = live_topology(list(BUSINESS_TOPICS.values()))
    offsets = []
    for topic_info in topology:
        for partition in topic_info["partitions"]:
            positions = [
                r["offset"]
                for r in captures
                if r["topic"] == topic_info["topic"] and r["partition"] == partition
            ]
            start = min(positions) if positions else topic_info["end_offsets"][str(partition)]
            offsets.append(
                {
                    "topic": topic_info["topic"],
                    "partition": partition,
                    "start": start,
                    "end": max(positions) + 1 if positions else start,
                }
            )
    admissions = {r["source_receipt_id"]: r for r in tables["source_admissions"]}
    revisions = {r["source_receipt_id"]: r for r in tables["provider_observation_revisions"]}
    metadata = {
        rid: {
            "provider_id": r["provider_id"],
            "provider_account_ref": r["provider_account_ref"],
            "admitted_at": admissions[rid]["admitted_at"],
            "revision_number": revisions.get(rid, {}).get("revision_number"),
            "invoice_import_id": None,
            "payload_sha256": r["payload_sha256"],
        }
        for rid, r in wanted.items()
    }
    sidecar = {
        "schema": "meterproof.p4.flink-sidecar.v1",
        "tenant_id": source["tenant_id"],
        "origin": "SYNTHETIC",
        "billing_period": source["billing_period"],
        "as_known_at": source["as_known_at"],
        "price_policy": tables["price_policies"][0],
        "candidate_receipt_ids": source["candidate_receipt_ids"],
        "candidate_source_exclusions": source["candidate_source_exclusions"],
        "external_provider_scope": source["external_provider_scope"],
        "receipt_metadata": metadata,
        "invoice_imports": {},
        "source_manifest_sha256": source["manifest_sha256"],
    }
    descriptor = seal_descriptor(
        {
            "schema": "meterproof.p4.input.v1",
            "source_manifest_sha256": source["manifest_sha256"],
            "bundle_digest": bundle,
            "tenant_id": source["tenant_id"],
            "origin": "SYNTHETIC",
            "case_ids": sorted(source["candidate_receipt_ids"]),
            "policy_sha256": canonical_sha256(sidecar["price_policy"]),
            "flink_code_sha": command(["git", "rev-parse", "HEAD"]).strip(),
            "jar_sha256": hashlib.sha256(jar.read_bytes()).hexdigest(),
            "metadata_sha256": canonical_sha256(sidecar),
            "postgres_snapshot": source["app_source_cut"]["postgres_snapshot_cut"],
            "postgres_lsn": source["app_source_cut"]["postgres_lsn"],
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
    artifacts: dict[str, object] = {
        "descriptor": descriptor,
        "metadata": sidecar,
        "captures": captures,
        "topology": topology,
    }
    for name, artifact in artifacts.items():
        write(directory / (name + ".json"), artifact)
