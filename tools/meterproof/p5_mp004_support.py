"""Support helpers for the scripted P5.4 MP-004 incident runner."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import psycopg

from core.comparator import canonical_sha256
from core.evidence.adapters.invoice_csv import CSV_COLUMNS, import_invoice_csv
from core.replay.seal_snapshot import seal_frozen
from services.durable_worker.worker import process_event_once
from services.ingestion_api.app import create_app
from services.ingestion_api.invoice_imports import persist_invoice_import
from tools.meterproof.freeze_manifest import freeze_manifest
from tools.meterproof.p4_cdc import (
    CONNECTOR_TEMPLATE,
    consume_topic_records,
    deploy_connector_config,
)
from tools.meterproof.p4_cut_registry import bootstrap
from tools.meterproof.p4_handshake import reconcile_identities, seal_descriptor, validate_topology
from tools.meterproof.p4_identities import validate_transport_and_receipt
from tools.meterproof.p4_recovery_lab import produce
from tools.meterproof.p4_setup import (
    BUSINESS_TOPICS,
    ensure_p4_database_setup,
    ensure_p4_kafka_topics,
)
from tools.meterproof.p5_prepare import live_topology, write

COMPOSE = "infra/compose/compose.yaml"


def run_step_cmd(args: list[str], *, cwd: Path, log_path: Path, timeout: int = 240) -> None:
    """Run a bounded subprocess and write combined stdout/stderr to log_path."""
    with log_path.open("w", encoding="utf-8") as handle:
        proc = subprocess.run(
            args,
            cwd=cwd,
            stdout=handle,
            stderr=subprocess.STDOUT,
            text=True,
            check=False,
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    if proc.returncode:
        raise RuntimeError(f"command {args[:4]} exited {proc.returncode}; see {log_path}")


def ensure_connect_plugins(wave_root: Path) -> Path:
    """Copy pinned Debezium SMT plugin artifact read-only into wave07b namespace."""
    src = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07/connect-plugins")
    dst = wave_root / "connect-plugins"
    if not dst.exists():
        shutil.copytree(src, dst)
    return dst


def bootstrap_clean_stack(
    *,
    root: Path,
    wave_root: Path,
    dsn: str,
    connector: str,
    slot: str,
    ledger_path: Path,
    logs_dir: Path,
) -> None:
    """Tear down any prior Meterproof stack and bring up clean CDC + schema + connector."""
    logs_dir.mkdir(parents=True, exist_ok=True)
    os.environ["METERPROOF_SINK_PG_PASSWORD"] = secrets.token_hex(24)
    os.environ["METERPROOF_CDC_PG_PASSWORD"] = secrets.token_hex(24)
    os.environ["METERPROOF_FLINK_CHECKPOINTS_DIR"] = str(wave_root / "flink-checkpoints")
    os.environ["METERPROOF_CONNECT_PLUGINS_DIR"] = str(ensure_connect_plugins(wave_root))
    os.environ["METERPROOF_P4_CUT_REGISTRY"] = str(ledger_path)
    os.environ["METERPROOF_P5_DATABASE_URL"] = dsn
    os.environ["METERPROOF_DATABASE_URL"] = dsn.replace("postgresql://", "postgresql+psycopg://", 1)
    os.environ["METERPROOF_P5_CONNECTOR"] = connector
    os.environ["METERPROOF_P5_SLOT"] = slot

    run_step_cmd(
        ["docker", "compose", "-f", COMPOSE, "--profile", "full", "down", "-v", "--remove-orphans"],
        cwd=root,
        log_path=logs_dir / "stack-down.log",
        timeout=180,
    )
    run_step_cmd(
        [
            "docker",
            "compose",
            "-f",
            COMPOSE,
            "--profile",
            "cdc",
            "up",
            "-d",
            "--wait",
            "--pull",
            "never",
        ],
        cwd=root,
        log_path=logs_dir / "stack-cdc-up.log",
        timeout=240,
    )
    run_step_cmd(
        [sys.executable, "-m", "alembic", "-c", "infra/db/alembic.ini", "upgrade", "head"],
        cwd=root,
        log_path=logs_dir / "alembic-upgrade.log",
        timeout=120,
    )
    if not ledger_path.exists():
        bootstrap(legacy_namespaces=[connector])
    ensure_p4_database_setup(dsn, connector_name=connector, slot_name=slot)
    ensure_p4_kafka_topics(COMPOSE)
    config = json.loads(CONNECTOR_TEMPLATE.read_text(encoding="utf-8"))["config"]
    config.update(
        {
            "database.user": "meterproof_cdc_reader",
            "database.password": os.environ["METERPROOF_CDC_PG_PASSWORD"],
            "database.dbname": dsn.rsplit("/", 1)[1],
            "slot.name": slot,
        }
    )
    deploy_connector_config(connector, config)


def build_ephemeral_clients(
    clients_path: Path, tenant_id: str, binding: dict[str, str]
) -> dict[str, str]:
    """Create hashed API client registry with ephemeral synthetic bearer tokens."""
    tokens = {role: secrets.token_urlsafe(24) for role in ("app", "provider")}
    entries = [
        {
            "token_sha256": hashlib.sha256(tokens[role].encode("utf-8")).hexdigest(),
            "tenant_id": tenant_id,
            "provider_binding": binding,
        }
        for role in ("app", "provider")
    ]
    clients_path.write_text(json.dumps({"clients": entries}), encoding="utf-8")
    return tokens


def post_and_drain(
    app: Any,
    token: str,
    receipt: dict[str, Any],
    *,
    expect_duplicate: bool = False,
) -> dict[str, Any]:
    """Submit a receipt to the authenticated FastAPI boundary and drain outbox once."""

    async def _send() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://meterproof.test") as cli:
            return await cli.post(
                "/v1/source-receipts",
                headers={"Authorization": f"Bearer {token}"},
                json=receipt,
            )

    import asyncio

    resp = asyncio.run(_send())
    expected_code = 200 if expect_duplicate else 201
    if resp.status_code != expected_code:
        raise RuntimeError(
            f"POST /v1/source-receipts expected {expected_code}, got {resp.status_code}: {resp.text}"
        )
    processed = process_event_once(
        tenant_id=str(receipt["tenant_id"]),
        source_kind=str(receipt["source_kind"]),
        source_event_id=str(receipt["source_event_id"]),
        worker_id="mp004-worker",
    )
    if expect_duplicate and processed:
        raise RuntimeError("duplicate delivery unexpectedly re-applied worker effect")
    if not expect_duplicate and not processed:
        raise RuntimeError("first delivery failed to apply worker effect")
    return {"status_code": resp.status_code, "worker_applied": processed}


def ingest_invoice_scope(
    *,
    dsn: str,
    tenant_id: str,
    invoice_spec: dict[str, Any],
    work_dir: Path,
) -> list[dict[str, Any]]:
    """Import synthetic invoice CSV with coverage closure and persist outbox/receipt rows."""
    csv_path = work_dir / f"{invoice_spec['invoice_import_id']}.csv"
    lines = [",".join(CSV_COLUMNS)]
    for row in invoice_spec["rows"]:
        lines.append(",".join(str(row[col]) for col in CSV_COLUMNS))
    csv_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    imported = import_invoice_csv(
        csv_path,
        tenant_id=tenant_id,
        expected_segments=tuple(invoice_spec["expected_segments"]),
        coverage_path=work_dir / f"{invoice_spec['invoice_import_id']}-coverage.json",
    )
    with psycopg.connect(dsn) as db:
        persisted = persist_invoice_import(
            db,
            tenant_id=tenant_id,
            invoice_import_id=invoice_spec["invoice_import_id"],
            billing_period_id=invoice_spec["rows"][0]["billing_period_id"],
            first_observed_at=datetime.fromisoformat(invoice_spec["import_first_observed_at"]),
            import_result=imported,
        )
    for event_id in persisted.source_event_ids:
        if not process_event_once(
            tenant_id=tenant_id,
            source_kind="INVOICE",
            source_event_id=event_id,
            worker_id="mp004-worker",
        ):
            raise RuntimeError(f"invoice worker failed for {event_id}")
    return list(imported.receipts)


def capture_and_seal(
    *,
    dsn: str,
    root: Path,
    directory: Path,
    tenant_id: str,
    case_id: str,
    billing_period: dict[str, str],
    price_policy_version: str,
    as_known_at: str,
    receipt_ids: list[str],
    jar: Path,
    connector: str,
    run_label: str,
    parent_bundle_digest: str | None = None,
    duplicate_event_id: str | None = None,
) -> dict[str, Any]:
    """Freeze manifest, seal bundle, await Debezium captures, and seal P4/P5 descriptor."""
    directory.mkdir(parents=True, exist_ok=True)
    code_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    oracle_hash = hashlib.sha256(
        json.dumps(
            {"case_id": case_id, "receipt_ids": sorted(receipt_ids)}, sort_keys=True
        ).encode()
    ).hexdigest()
    with psycopg.connect(dsn) as db:
        frozen = freeze_manifest(
            db,
            tenant_id=tenant_id,
            run_id=run_label,
            billing_period=billing_period,
            origin="SYNTHETIC",
            as_known_at=as_known_at,
            price_policy_version=price_policy_version,
            candidate_receipt_ids={case_id: sorted(receipt_ids)},
            candidate_source_exclusions={case_id: []},
            sql_git_sha=code_sha,
            oracle_fixture_sha256=oracle_hash,
            include_snapshot=True,
            parent_bundle_digest=parent_bundle_digest,
        )
    bundle_digest = seal_frozen(frozen, directory / "sealed", root)
    snapshot = json.loads((directory / "sealed/snapshot.json").read_text(encoding="utf-8"))
    manifest = frozen.manifest
    tables = snapshot["tables"]
    by_id = {r["source_receipt_id"]: r for r in tables["source_receipts"]}

    captures: list[dict[str, Any]] = []
    for kind, topic in BUSINESS_TOPICS.items():
        wanted = {rid for rid, r in by_id.items() if r["source_kind"] == kind}
        if not wanted:
            continue
        deadline = time.monotonic() + 60
        while True:
            records = [
                r
                for r in consume_topic_records(COMPOSE, topic, timeout_ms=2000)
                if r["value"]
                and r["value"].get("source_identity", {}).get("tenant_id") == tenant_id
            ]
            seen_rids = {r["value"]["payload"]["source_receipt_id"] for r in records}
            if wanted <= seen_rids:
                captures.extend(records)
                break
            if time.monotonic() > deadline:
                raise RuntimeError(
                    f"CDC delivery timeout for {tenant_id} {kind}: {wanted - seen_rids}"
                )
            time.sleep(2)

    if duplicate_event_id is not None:
        dup_src = next(
            r for r in captures if r["value"]["payload"]["source_event_id"] == duplicate_event_id
        )
        produce(dup_src)
        dup_topic = dup_src["topic"]
        deadline = time.monotonic() + 30
        while True:
            refreshed = [
                r
                for r in consume_topic_records(COMPOSE, dup_topic, timeout_ms=2000)
                if r["value"]
                and r["value"].get("source_identity", {}).get("tenant_id") == tenant_id
            ]
            if (
                sum(
                    1
                    for r in refreshed
                    if r["value"]["payload"]["source_event_id"] == duplicate_event_id
                )
                >= 2
            ):
                captures = [c for c in captures if c["topic"] != dup_topic] + refreshed
                break
            if time.monotonic() > deadline:
                raise RuntimeError("duplicate Kafka delivery not observed")
            time.sleep(1)

    expected = [
        (
            tenant_id,
            r["source_kind"],
            r["source_event_id"],
            r["source_receipt_id"],
            r["payload_sha256"],
        )
        for r in by_id.values()
    ]
    transport = []
    for cap in captures:
        valid = validate_transport_and_receipt(cap["value"])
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
                "topic": cap["topic"],
                "partition": cap["partition"],
                "offset": cap["offset"],
            }
        )
    reconciliation = reconcile_identities(expected, transport, tenant_id=tenant_id)
    write(directory / "identity-reconciliation.json", reconciliation)
    write(directory / "captures.json", captures)

    topology = live_topology(list(BUSINESS_TOPICS.values()))
    offsets = []
    for t in topology:
        for partition in t["partitions"]:
            selected = [
                c["offset"]
                for c in captures
                if c["topic"] == t["topic"] and c["partition"] == partition
            ]
            start = min(selected) if selected else t["end_offsets"][str(partition)]
            end = max(selected) + 1 if selected else start
            offsets.append(
                {"topic": t["topic"], "partition": partition, "start": start, "end": end}
            )
    admissions = {r["source_receipt_id"]: r for r in tables["source_admissions"]}
    revisions = {r["source_receipt_id"]: r for r in tables["provider_observation_revisions"]}
    outbox = {r["payload"]["source_receipt_id"]: r for r in tables["outbox_events"]}
    metadata = {
        rid: {
            "provider_id": r["provider_id"],
            "provider_account_ref": r["provider_account_ref"],
            "admitted_at": admissions[rid]["admitted_at"],
            "revision_number": revisions.get(rid, {}).get("revision_number"),
            "invoice_import_id": outbox[rid]["invoice_import_id"],
            "payload_sha256": r["payload_sha256"],
        }
        for rid, r in by_id.items()
    }
    imports = {
        imp["invoice_import_id"]: {
            **imp,
            "coverage_evidence": {
                **imp["coverage_evidence"],
                "status": imp["coverage_evidence"]["evidence_state"],
            },
            "expected_source_event_ids": sorted(
                r["source_event_id"]
                for r in tables["outbox_events"]
                if r["invoice_import_id"] == imp["invoice_import_id"]
            ),
        }
        for imp in tables["invoice_imports"]
    }
    sidecar = {
        "schema": "meterproof.p4.flink-sidecar.v1",
        "tenant_id": tenant_id,
        "origin": "SYNTHETIC",
        "billing_period": billing_period,
        "as_known_at": manifest["as_known_at"],
        "price_policy": tables["price_policies"][0],
        "candidate_receipt_ids": manifest["candidate_receipt_ids"],
        "candidate_source_exclusions": manifest["candidate_source_exclusions"],
        "external_provider_scope": manifest["external_provider_scope"],
        "receipt_metadata": metadata,
        "invoice_imports": imports,
        "source_manifest_sha256": manifest["manifest_sha256"],
    }
    descriptor = seal_descriptor(
        {
            "schema": "meterproof.p4.input.v1",
            "source_manifest_sha256": manifest["manifest_sha256"],
            "bundle_digest": bundle_digest,
            "tenant_id": tenant_id,
            "origin": "SYNTHETIC",
            "case_ids": [case_id],
            "policy_sha256": canonical_sha256(sidecar["price_policy"]),
            "flink_code_sha": code_sha,
            "jar_sha256": hashlib.sha256(jar.read_bytes()).hexdigest(),
            "metadata_sha256": canonical_sha256(sidecar),
            "postgres_snapshot": manifest["app_source_cut"]["postgres_snapshot_cut"],
            "postgres_lsn": manifest["app_source_cut"]["postgres_lsn"],
            "cdc_handoff": {
                "connector": connector,
                "identity_sha256": reconciliation["identity_sha256"],
                "capture_provenance": sorted({c["value"]["debezium"]["op"] for c in captures}),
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
    return {
        "manifest": manifest,
        "bundle_digest": bundle_digest,
        "descriptor": descriptor,
        "reconciliation": reconciliation,
        "topology": topology,
    }


def make_api_app(clients_path: Path) -> Any:
    """Create FastAPI app bound to an explicit ephemeral client registry."""
    os.environ["METERPROOF_API_CLIENTS_FILE"] = str(clients_path)
    return create_app()
