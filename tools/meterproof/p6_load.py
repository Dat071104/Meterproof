"""Reproducible SYNTHETIC P6.2 load, latency, and >=3 T03 recovery measurement runner (F9/G17)."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import os
import platform
import random
import secrets
import shutil
import subprocess
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import psycopg

from core.comparator import canonical_sha256
from core.publication.publisher import begin_execution, publish
from core.replay.isolated import replay_bundle
from services.durable_worker.worker import process_event_once
from services.ingestion_api.app import create_app as create_ingestion_app
from services.ingestion_api.invoice_imports import persist_invoice_import
from services.verification_api.app import create_app as create_verification_app
from tools.meterproof.p4_candidate_lab import COMPOSE
from tools.meterproof.p4_candidate_lab import DSN as DEFAULT_DSN
from tools.meterproof.p4_cdc import fetch_connector_status
from tools.meterproof.p4_d11_verify import request_json
from tools.meterproof.p4_identities import capture_kafka_offset_bounds
from tools.meterproof.p4_setup import BUSINESS_TOPICS
from tools.meterproof.p5_execute import run_one
from tools.meterproof.p5_mp004_support import capture_and_seal
from tools.meterproof.p5_prepare import write
from tools.meterproof.p5_verify import verify_execution
from tools.meterproof.p6_exporter import (
    parse_kafka_consumer_group_output,
    parse_kafka_offsets_output,
)
from tools.meterproof.p6_read_model import (
    provision_ephemeral_read_login,
    set_public_demo_tenant,
    upsert_published_scope_summary,
)

ROOT = Path(__file__).resolve().parents[2]
MIN_PERCENTILE_SAMPLE_SIZE = 20


def compute_percentile(sorted_values: Sequence[float], q: float) -> float:
    """Linear-interpolation percentile (NIST/Hyndman type 7) for sorted_values."""
    if not sorted_values:
        raise ValueError("empty population")
    if len(sorted_values) == 1:
        return float(sorted_values[0])
    pos = (len(sorted_values) - 1) * q
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return float(sorted_values[lo])
    frac = pos - lo
    return float(sorted_values[lo] * (1.0 - frac) + sorted_values[hi] * frac)


def summarize_population(
    values_ms: Sequence[float],
    *,
    member_ids: Sequence[str],
    error_count: int = 0,
    censored_count: int = 0,
    denominator: str,
    clock_basis: str,
) -> dict[str, Any]:
    """Summarize latency population while enforcing the F9/G17 n>=20 percentile guard."""
    n = len(values_ms)
    sorted_vals = sorted(float(v) for v in values_ms)
    base: dict[str, Any] = {
        "origin": "SYNTHETIC",
        "denominator": denominator,
        "clock_basis": clock_basis,
        "sample_count": n,
        "success_count": n,
        "error_count": int(error_count),
        "censored_count": int(censored_count),
        "member_ids": list(member_ids),
        "raw_values_ms": [round(v, 3) for v in values_ms],
        "min_ms": round(sorted_vals[0], 3) if sorted_vals else None,
        "max_ms": round(sorted_vals[-1], 3) if sorted_vals else None,
        "estimator": "linear_interpolation_type7"
        if n >= MIN_PERCENTILE_SAMPLE_SIZE
        else "NOT_APPLICABLE",
    }
    if n >= MIN_PERCENTILE_SAMPLE_SIZE:
        base["p50_ms"] = round(compute_percentile(sorted_vals, 0.50), 3)
        base["p95_ms"] = round(compute_percentile(sorted_vals, 0.95), 3)
    else:
        reason = f"NOT_MEASURED (sample_count={n} < {MIN_PERCENTILE_SAMPLE_SIZE})"
        base["p50_ms"] = reason
        base["p95_ms"] = reason
    return base


def collect_hardware_and_image_labels() -> dict[str, Any]:
    """Capture host hardware, OS, Docker allocation, and running Meterproof image digests."""
    docker_info_raw = subprocess.run(
        ["docker", "info", "--format", "{{json .}}"],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    docker_alloc: dict[str, Any] = {}
    if docker_info_raw.returncode == 0 and docker_info_raw.stdout.strip():
        try:
            info = json.loads(docker_info_raw.stdout)
            docker_alloc = {
                "ncpu": info.get("NCPU"),
                "mem_total_bytes": info.get("MemTotal"),
                "server_version": info.get("ServerVersion"),
            }
        except json.JSONDecodeError:
            docker_alloc = {}

    ps_raw = subprocess.run(
        [
            "docker",
            "ps",
            "--filter",
            "label=com.docker.compose.project=meterproof",
            "--format",
            "{{.Names}}\t{{.Image}}",
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    images: dict[str, str] = {}
    if ps_raw.returncode == 0:
        for line in ps_raw.stdout.splitlines():
            if "\t" not in line:
                continue
            cname, cimage = line.split("\t", 1)
            insp = subprocess.run(
                ["docker", "image", "inspect", cimage, "--format", "{{json .RepoDigests}}"],
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            images[cname] = insp.stdout.strip() if insp.returncode == 0 else cimage

    cpu_model = platform.processor() or "unknown"
    ram_bytes: int | None = None
    if os.name == "nt":
        ps_mem = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                (
                    "(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory; "
                    "(Get-CimInstance Win32_Processor | Select-Object -First 1 -ExpandProperty Name)"
                ),
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        lines = [ln.strip() for ln in ps_mem.stdout.splitlines() if ln.strip()]
        if lines and lines[0].isdigit():
            ram_bytes = int(lines[0])
        if len(lines) > 1:
            cpu_model = lines[1]

    return {
        "os": platform.platform(),
        "python": platform.python_version(),
        "hardware": {
            "cpu_model": cpu_model,
            "logical_cores": os.cpu_count(),
            "host_ram_bytes": ram_bytes,
            "docker_allocation": docker_alloc,
        },
        "image_digests": images,
    }


def _sample_consumer_lag_once(kafka_container: str, group: str) -> list[dict[str, Any]]:
    proc = subprocess.run(
        [
            "docker",
            "exec",
            kafka_container,
            "/opt/kafka/bin/kafka-consumer-groups.sh",
            "--bootstrap-server",
            "kafka:9092",
            "--describe",
            "--group",
            group,
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if proc.returncode != 0:
        return []
    return parse_kafka_consumer_group_output(proc.stdout)


def _fetch_kafka_end_offsets(kafka_container: str) -> dict[tuple[str, int], int]:
    proc = subprocess.run(
        [
            "docker",
            "exec",
            kafka_container,
            "/opt/kafka/bin/kafka-get-offsets.sh",
            "--bootstrap-server",
            "kafka:9092",
            "--time",
            "latest",
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if proc.returncode != 0:
        return {}
    return {(topic, part): off for topic, part, off in parse_kafka_offsets_output(proc.stdout)}


def compute_execution_offset_lag(
    *,
    phase: str,
    execution_id: str,
    bounds: Sequence[dict[str, Any]],
    observed_offsets: dict[tuple[str, int], int],
    broker_end_offsets: dict[tuple[str, int], int],
    timestamp_utc: str | None = None,
) -> dict[str, Any]:
    """Compute bounded execution lag from partition [start, end) bounds and broker end offsets."""
    ts = timestamp_utc or datetime.now(tz=UTC).isoformat()
    partitions: list[dict[str, Any]] = []
    total_cut_lag = 0
    total_broker_lag = 0
    for bound in bounds:
        topic = str(bound["topic"])
        part = int(bound["partition"])
        start_off = int(bound["start"])
        end_off = int(bound["end"])
        committed = int(observed_offsets.get((topic, part), start_off))
        broker_end = int(broker_end_offsets.get((topic, part), end_off))
        cut_lag = max(0, end_off - committed)
        broker_lag = max(0, broker_end - committed)
        total_cut_lag += cut_lag
        total_broker_lag += broker_lag
        partitions.append(
            {
                "topic": topic,
                "partition": part,
                "cut_start_offset": start_off,
                "cut_end_offset": end_off,
                "committed_offset": committed,
                "broker_end_offset": broker_end,
                "cut_remaining_lag": cut_lag,
                "broker_offset_lag": broker_lag,
            }
        )
    return {
        "timestamp_utc": ts,
        "phase": phase,
        "execution_id": execution_id,
        "lag_basis": (
            "bounded_execution_offset_lag "
            "(CandidateJob uses explicit partition assign() without a Kafka consumer group)"
        ),
        "total_cut_remaining_lag": total_cut_lag,
        "total_broker_offset_lag": total_broker_lag,
        "partitions": partitions,
    }


def _ingest_via_app(
    app: Any,
    token: str,
    receipt: dict[str, Any],
) -> tuple[int, float]:
    async def _send() -> tuple[int, float]:
        t0 = time.monotonic()
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://meterproof.local"
        ) as cli:
            resp = await cli.post(
                "/v1/source-receipts",
                headers={"Authorization": f"Bearer {token}"},
                json=receipt,
            )
        elapsed_ms = (time.monotonic() - t0) * 1000.0
        return resp.status_code, elapsed_ms

    return asyncio.run(_send())


def _get_via_verify_app(
    app: Any,
    path: str,
    *,
    headers: dict[str, str] | None = None,
) -> tuple[int, float]:
    async def _send() -> tuple[int, float]:
        t0 = time.monotonic()
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://meterproof.local"
        ) as cli:
            resp = await cli.get(path, headers=headers)
        elapsed_ms = (time.monotonic() - t0) * 1000.0
        return resp.status_code, elapsed_ms

    return asyncio.run(_send())


def _run_seeded_e2e_and_recovery(
    *,
    run_root: Path,
    wave_root: Path,
    jar_path: Path,
    dsn: str,
    connector: str,
    slot: str,
    seed: int,
    api_count: int,
    recovery_trials: int,
    e2e_trials: int,
    rate_per_sec: float,
) -> dict[str, Any]:
    rng = random.Random(seed)
    run_root.mkdir(parents=True, exist_ok=True)
    os.environ["METERPROOF_P5_ARTIFACTS"] = str(wave_root)
    os.environ["METERPROOF_P5_DATABASE_URL"] = dsn
    os.environ["METERPROOF_DATABASE_URL"] = dsn.replace("postgresql://", "postgresql+psycopg://", 1)
    os.environ["METERPROOF_P5_CONNECTOR"] = connector
    os.environ["METERPROOF_P5_SLOT"] = slot
    os.environ["METERPROOF_FLINK_CHECKPOINTS_DIR"] = str(wave_root / "flink-checkpoints")
    os.environ["METERPROOF_CONNECT_PLUGINS_DIR"] = str(wave_root / "connect-plugins")

    started_utc = datetime.now(tz=UTC).isoformat()
    started_mono = time.monotonic()

    # 1. Ingestion API latency population (n >= 20, real DB persistence)
    tenant = f"p6-load-{seed}-{uuid4().hex[:8]}"
    ingest_token = secrets.token_urlsafe(24)
    ingest_clients = run_root / "ingest-clients.json"
    ingest_clients.write_text(
        json.dumps(
            {
                "clients": [
                    {
                        "token_sha256": hashlib.sha256(ingest_token.encode()).hexdigest(),
                        "tenant_id": tenant,
                        "provider_binding": {
                            "provider_id": "openrouter",
                            "provider_account_ref": "p6-load-account",
                        },
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    os.environ["METERPROOF_API_CLIENTS_FILE"] = str(ingest_clients)
    os.environ["METERPROOF_INGESTION_RATE_LIMIT_REQUESTS"] = "1000"
    ingest_app = create_ingestion_app()

    ingest_latencies_ms: list[float] = []
    ingest_ids: list[str] = []
    ingest_errors = 0
    interval_s = (1.0 / rate_per_sec) if rate_per_sec > 0 else 0.0
    for idx in range(api_count):
        req_id = f"{tenant}-req-{idx:03d}-{rng.randint(1000, 9999)}"
        rcpt = {
            "schema_version": "1",
            "source_receipt_id": f"{tenant}-rcpt-{idx:03d}",
            "source_event_id": f"{tenant}-evt-{idx:03d}",
            "origin": "SYNTHETIC",
            "source_kind": "APP",
            "tenant_id": tenant,
            "logical_request_id": req_id,
            "outcome": "REQUEST_INTENT",
            "occurred_at": "2026-11-15T10:00:00Z",
            "first_observed_at": "2026-11-15T10:00:01Z",
            "redaction_status": "SANITIZED",
        }
        status_code, elapsed_ms = _ingest_via_app(ingest_app, ingest_token, rcpt)
        if status_code in (200, 201):
            ingest_latencies_ms.append(elapsed_ms)
            ingest_ids.append(rcpt["source_receipt_id"])
        else:
            ingest_errors += 1
        if interval_s > 0 and idx + 1 < api_count:
            time.sleep(interval_s)

    # 2. End-to-end receipt->candidate trials (measured from observed ingestion ACK to finalized candidate)
    e2e_latencies_ms: list[float] = []
    e2e_ids: list[str] = []
    e2e_details: list[dict[str, Any]] = []
    lag_samples: list[dict[str, Any]] = []
    checkpoint_durations_ms: list[float] = []
    scope_for_recovery: Path | None = None
    last_published_version: dict[str, Any] | None = None
    last_batch: dict[str, Any] | None = None

    for trial_idx in range(e2e_trials):
        t_label = f"p6e2e-{seed}-{trial_idx}-{uuid4().hex[:6]}"
        t_dir = run_root / f"e2e-{trial_idx}"
        t_dir.mkdir(parents=True, exist_ok=True)
        t_token = secrets.token_urlsafe(24)
        t_clients = t_dir / "clients.json"
        t_clients.write_text(
            json.dumps(
                {
                    "clients": [
                        {
                            "token_sha256": hashlib.sha256(t_token.encode()).hexdigest(),
                            "tenant_id": t_label,
                            "provider_binding": {
                                "provider_id": "openrouter",
                                "provider_account_ref": "p6-e2e-account",
                            },
                        }
                    ]
                }
            ),
            encoding="utf-8",
        )
        os.environ["METERPROOF_API_CLIENTS_FILE"] = str(t_clients)
        t_app = create_ingestion_app()
        with psycopg.connect(dsn) as db:
            db.execute(
                "INSERT INTO meterproof.price_policies(tenant_id,price_policy_version,currency,"
                "unit_price_usd,rounding_mode,effective_from) VALUES (%s,'p6-v1','USD',0.05,'ROUND_HALF_EVEN','2026-11-01T00:00:00Z') ON CONFLICT DO NOTHING",
                (t_label,),
            )

        app_rcpt = {
            "schema_version": "1",
            "source_receipt_id": t_label + "-app-r",
            "source_event_id": t_label + "-app-e",
            "origin": "SYNTHETIC",
            "source_kind": "APP",
            "tenant_id": t_label,
            "logical_request_id": t_label + "-req",
            "provider_attempt_id": t_label + "-att",
            "occurred_at": "2026-11-15T10:00:00Z",
            "first_observed_at": "2026-11-15T10:00:01Z",
            "outcome": "APP_OBSERVED_SUCCESS",
            "redaction_status": "SANITIZED",
        }
        prov_rcpt = {
            "schema_version": "1",
            "source_receipt_id": t_label + "-prov-r",
            "source_event_id": t_label + "-prov-e",
            "origin": "SYNTHETIC",
            "source_kind": "PROVIDER",
            "tenant_id": t_label,
            "logical_request_id": t_label + "-req",
            "provider_attempt_id": t_label + "-att",
            "provider_generation_id": t_label + "-gen",
            "occurred_at": "2026-11-15T10:00:02Z",
            "first_observed_at": "2026-11-15T10:00:03Z",
            "outcome": "PROVIDER_CONFIRMED_BILLED",
            "known_provider_cost_usd": "0.012000000000",
            "provider_amount_evidence_id": t_label + "-amt",
            "redaction_status": "SANITIZED",
        }

        from core.evidence.adapters.invoice_csv import import_invoice_csv

        csv_p = t_dir / "invoice.csv"
        csv_p.write_text(
            "invoice_line_id,segment_id,billing_period_id,source_reference,invoice_amount_usd,occurred_at,first_observed_at\n"
            f"{t_label}-line,p6-seg-1,2026-11-01_UTC,{t_label}-ref,0.05,2026-11-15T10:00:04Z,2026-11-15T10:00:05Z\n",
            encoding="utf-8",
        )
        inv_res = import_invoice_csv(
            csv_p,
            tenant_id=t_label,
            expected_segments=("p6-seg-1",),
            coverage_path=t_dir / "invoice-cov.json",
        )

        # Capture topic bounds just before ingestion ACK
        before_bounds = capture_kafka_offset_bounds(COMPOSE, list(BUSINESS_TOPICS.values()))
        # Observed durable ingestion commit/ACK timestamp starts here (never fixture occurred_at!)
        t_ack_mono = time.monotonic()
        t_ack_utc = datetime.now(tz=UTC).isoformat()

        for body in (app_rcpt, prov_rcpt):
            sc, _ = _ingest_via_app(t_app, t_token, body)
            assert sc in (200, 201)
            process_event_once(
                tenant_id=t_label,
                source_kind=str(body["source_kind"]),
                source_event_id=str(body["source_event_id"]),
                worker_id="p6-load",
            )
        with psycopg.connect(dsn) as db:
            persist_invoice_import(
                db,
                tenant_id=t_label,
                invoice_import_id=t_label + "-imp",
                billing_period_id="2026-11-01_UTC",
                first_observed_at=datetime(2026, 11, 15, 10, 0, 5, tzinfo=UTC),
                import_result=inv_res,
            )
        for ir in inv_res.receipts:
            process_event_once(
                tenant_id=t_label,
                source_kind="INVOICE",
                source_event_id=str(ir["source_event_id"]),
                worker_id="p6-load",
            )

        # Seal manifest + descriptor using real WAL/LSN/offsets
        period = {
            "billing_period_id": "2026-11-01_UTC",
            "start": "2026-11-01T00:00:00Z",
            "end": "2026-12-01T00:00:00Z",
            "time_zone": "UTC",
        }
        all_receipt_ids = [
            str(app_rcpt["source_receipt_id"]),
            str(prov_rcpt["source_receipt_id"]),
            *(str(r["source_receipt_id"]) for r in inv_res.receipts),
        ]
        cut = capture_and_seal(
            dsn=dsn,
            root=ROOT,
            directory=t_dir,
            tenant_id=t_label,
            case_id="P6-LOAD",
            billing_period=period,
            price_policy_version="p6-v1",
            as_known_at="2026-12-01T00:00:00Z",
            receipt_ids=all_receipt_ids,
            jar=jar_path,
            connector=connector,
            run_label=t_label,
        )

        with psycopg.connect(dsn) as db:
            run_id = begin_execution(db, cut["manifest"], "P6-LOAD")
        batch = replay_bundle(t_dir / "sealed", ROOT, dsn, t_dir / "sql-replay", run_id=run_id)
        write(t_dir / "batch.json", batch)

        desc_bounds = json.loads((t_dir / "descriptor.json").read_text(encoding="utf-8"))["offsets"]
        lag_samples.append(
            {
                "trial": trial_idx,
                "connector_status": fetch_connector_status(connector),
                **compute_execution_offset_lag(
                    phase="load_pre_flink",
                    execution_id=f"pending-e2e-{trial_idx}",
                    bounds=desc_bounds,
                    observed_offsets={
                        (str(b["topic"]), int(b["partition"])): int(b["start"]) for b in desc_bounds
                    },
                    broker_end_offsets=_fetch_kafka_end_offsets("meterproof-kafka-1"),
                ),
            }
        )

        flink_res = run_one(
            t_dir,
            batch=batch,
            crash=False,
            jar_path=jar_path,
            artifact_root=wave_root,
            dsn=dsn,
            connector_name=connector,
            slot_name=slot,
        )
        # Poll resolution / finalization stop clock at persisted finalized stream candidate
        with psycopg.connect(dsn) as db:
            fin_row = db.execute(
                "SELECT finalized FROM meterproof_stream.stream_candidates "
                "WHERE execution_id=%s AND finalized = true",
                (flink_res["execution_id"],),
            ).fetchone()
            assert fin_row is not None
        t_candidate_mono = time.monotonic()
        t_candidate_utc = datetime.now(tz=UTC).isoformat()
        e2e_ms = (t_candidate_mono - t_ack_mono) * 1000.0
        e2e_latencies_ms.append(e2e_ms)
        e2e_ids.append(flink_res["execution_id"])

        cp_doc = json.loads(
            (t_dir / flink_res["execution_id"] / "checkpoints.json").read_text(encoding="utf-8")
        )
        for cp in cp_doc.get("history", []):
            if cp.get("status") == "COMPLETED" and isinstance(
                cp.get("end_to_end_duration"), int | float
            ):
                checkpoint_durations_ms.append(float(cp["end_to_end_duration"]))

        with psycopg.connect(dsn) as db:
            dec = verify_execution(
                directory=t_dir,
                run=t_dir / flink_res["execution_id"],
                jar=jar_path,
                connection=db,
                candidate=batch,
                run_id=run_id,
                scope="P6-LOAD",
            )
            assert dec["comparison_status"] == "EQUAL" and dec["business_verdict"] == "VERIFIED"
            rep = publish(db, tenant_id=t_label, run_id=run_id, scope="P6-LOAD")
        upsert_published_scope_summary(
            dsn,
            tenant_id=t_label,
            report_version_id=rep["report_version_id"],
            run_id=run_id,
            scope="P6-LOAD",
            billing_period_id=rep["billing_period_id"],
            origin="SYNTHETIC",
            source_manifest_sha256=rep["source_manifest_sha256"],
            receipt_count=len(all_receipt_ids),
        )
        last_published_version = {
            "tenant_id": t_label,
            "report_version_id": rep["report_version_id"],
            "run_id": run_id,
            "scope": "P6-LOAD",
            "billing_period_id": rep["billing_period_id"],
        }
        last_batch = batch
        scope_for_recovery = t_dir
        e2e_details.append(
            {
                "trial": trial_idx,
                "execution_id": flink_res["execution_id"],
                "report_version_id": rep["report_version_id"],
                "ack_utc": t_ack_utc,
                "candidate_finalized_utc": t_candidate_utc,
                "latency_ms": round(e2e_ms, 3),
                "before_bounds": {f"{k[0]}:{k[1]}": v for k, v in before_bounds.items()},
            }
        )
        comp_doc = json.loads(
            (t_dir / flink_res["execution_id"] / "completion.json").read_text(encoding="utf-8")
        )
        comp_endpoints = comp_doc.get("endpoints") or desc_bounds
        lag_samples.append(
            {
                "trial": trial_idx,
                "connector_status": fetch_connector_status(connector),
                **compute_execution_offset_lag(
                    phase="load_post_completion",
                    execution_id=flink_res["execution_id"],
                    bounds=comp_endpoints,
                    observed_offsets={
                        (str(b["topic"]), int(b["partition"])): int(b["end"])
                        for b in comp_endpoints
                    },
                    broker_end_offsets=_fetch_kafka_end_offsets("meterproof-kafka-1"),
                    timestamp_utc=t_candidate_utc,
                ),
            }
        )

    assert (
        scope_for_recovery is not None
        and last_batch is not None
        and last_published_version is not None
    )

    # 3. >= 3 independent T03-style TaskManager kill recovery trials (setup excluded per G17)
    recovery_records: list[dict[str, Any]] = []
    recovery_durations_ms: list[float] = []
    for rec_idx in range(recovery_trials):
        manifest = json.loads(
            (scope_for_recovery / "sealed" / "snapshot.json").read_text(encoding="utf-8")
        )["source_manifest"]
        descriptor = json.loads(
            (scope_for_recovery / "descriptor.json").read_text(encoding="utf-8")
        )
        metadata = json.loads((scope_for_recovery / "metadata.json").read_text(encoding="utf-8"))
        captures = json.loads((scope_for_recovery / "captures.json").read_text(encoding="utf-8"))
        held = next(r for r in captures if r["value"]["payload"]["source_kind"] == "PROVIDER")
        os.environ["METERPROOF_P4_HOLD_EVENT"] = held["value"]["payload"]["source_event_id"]
        os.environ["METERPROOF_P4_CONSUME_ORDER"] = ""
        os.environ["METERPROOF_P4_TERMINAL_FAULT"] = ""
        execution = "p6rec-" + uuid4().hex[:10]
        inputs = wave_root / "flink-checkpoints/inputs" / execution
        inputs.mkdir(parents=True, exist_ok=True)
        sidecar = {
            **metadata,
            "execution_id": execution,
            "descriptor_sha256": descriptor["descriptor_sha256"],
        }
        sidecar["sidecar_sha256"] = canonical_sha256(sidecar)
        write(inputs / "sidecar.json", sidecar)
        write(inputs / "bounds.json", descriptor["offsets"])

        # Setup phase (excluded from recovery time per G17)
        setup_t0 = time.monotonic()
        subprocess.run(
            [
                "docker",
                "compose",
                "-f",
                COMPOSE,
                "--profile",
                "stream",
                "up",
                "-d",
                "--wait",
                "flink-jobmanager",
                "flink-taskmanager",
            ],
            cwd=ROOT,
            check=True,
            capture_output=True,
            timeout=180,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        tm_deadline = time.monotonic() + 90
        while time.monotonic() < tm_deadline:
            try:
                if request_json("http://localhost:8081/taskmanagers").get("taskmanagers"):
                    break
            except OSError:
                pass
            time.sleep(1)
        subprocess.run(
            ["docker", "cp", str(jar_path), "meterproof-flink-jobmanager-1:/tmp/p6rec.jar"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        prefix = "/opt/meterproof/checkpoints/inputs/" + execution
        submit = subprocess.run(
            [
                "docker",
                "exec",
                "meterproof-flink-jobmanager-1",
                "/opt/flink/bin/flink",
                "run",
                "-d",
                "-c",
                "io.meterproof.flink.CandidateJob",
                "/tmp/p6rec.jar",
                prefix + "/sidecar.json",
                prefix + "/bounds.json",
                "/opt/meterproof/checkpoints/candidate-evidence",
            ],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
            timeout=60,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        job_id = submit.stdout.strip().split("JobID ")[-1]
        evidence = wave_root / "flink-checkpoints/candidate-evidence" / execution
        url = "http://localhost:8081/jobs/" + job_id
        c_deadline = time.monotonic() + 45
        c0: dict[str, Any] | None = None
        snap_path: Path | None = None
        while time.monotonic() < c_deadline:
            if (evidence / "COMMIT.json").is_file():
                before_cp = request_json(url + "/checkpoints")
                cand_c0 = (before_cp.get("latest") or {}).get("completed")
                if isinstance(cand_c0, dict) and cand_c0.get("id") is not None:
                    candidate_snap = evidence / "snapshots" / f"checkpoint-{cand_c0['id']}.json"
                    if candidate_snap.is_file():
                        c0 = cand_c0
                        snap_path = candidate_snap
                        break
            time.sleep(0.5)
        if c0 is None or snap_path is None:
            request_json(url + "?mode=cancel", method="PATCH")
            raise RuntimeError(f"recovery trial {rec_idx}: COMMIT.json or C0 snapshot missing")
        marker = json.loads((evidence / "COMMIT.json").read_text(encoding="utf-8"))
        c0_snap = json.loads(snap_path.read_text(encoding="utf-8"))
        assert (
            c0_snap["observed_progress"].get(
                f"{marker['topic']}:{marker['partition']}", marker["offset"]
            )
            <= marker["offset"]
        )
        assert c0_snap["finalized"] is False
        c0_observed = {
            (tp.rsplit(":", 1)[0], int(tp.rsplit(":", 1)[1])): int(off)
            for tp, off in (c0_snap.get("observed_progress") or {}).items()
            if ":" in tp
        }
        lag_samples.append(
            {
                "trial": rec_idx,
                "connector_status": fetch_connector_status(connector),
                **compute_execution_offset_lag(
                    phase="recovery_c0_pre_kill",
                    execution_id=execution,
                    bounds=descriptor["offsets"],
                    observed_offsets=c0_observed,
                    broker_end_offsets=_fetch_kafka_end_offsets("meterproof-kafka-1"),
                ),
            }
        )
        setup_ms = (time.monotonic() - setup_t0) * 1000.0

        # Recovery interval starts immediately before TaskManager SIGKILL (G17)
        rec_start_utc = datetime.now(tz=UTC).isoformat()
        rec_start_mono = time.monotonic()
        subprocess.run(
            ["docker", "kill", "--signal", "KILL", "meterproof-flink-taskmanager-1"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        subprocess.run(
            ["docker", "start", "meterproof-flink-taskmanager-1"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        term_deadline = time.monotonic() + 90
        while time.monotonic() < term_deadline:
            st = request_json(url)
            if st["state"] in {"FINISHED", "FAILED", "CANCELED"}:
                break
            time.sleep(0.5)
        else:
            request_json(url + "?mode=cancel", method="PATCH")
            raise RuntimeError(f"recovery trial {rec_idx}: terminal timeout")
        assert st["state"] == "FINISHED"
        completion = json.loads((evidence / "completion.json").read_text(encoding="utf-8"))
        assert completion["covering_checkpoint_id"] > c0["id"]

        run_dir = scope_for_recovery / execution
        run_dir.mkdir(parents=True, exist_ok=True)
        write(run_dir / "completion.json", completion)
        write(run_dir / "job.json", st)
        write(run_dir / "checkpoints.json", request_json(url + "/checkpoints"))

        with psycopg.connect(dsn) as db:
            rereads = db.execute(
                "SELECT read_attempt_id FROM meterproof_stream.raw_delivery_audit "
                "WHERE execution_id=%s AND topic=%s AND partition=%s AND kafka_offset=%s",
                (execution, marker["topic"], marker["partition"], marker["offset"]),
            ).fetchall()
            assert len({r[0] for r in rereads}) >= 2
            run_id = begin_execution(db, manifest, "P6-LOAD")
            cand = dict(last_batch, run_id=run_id)
            dec = verify_execution(
                directory=scope_for_recovery,
                run=run_dir,
                jar=jar_path,
                connection=db,
                candidate=cand,
                run_id=run_id,
                scope="P6-LOAD",
            )
            assert dec["comparison_status"] == "EQUAL"

        # Recovery ends only after completed covering checkpoint + persisted sink digest + validated same-cut output
        rec_end_mono = time.monotonic()
        rec_end_utc = datetime.now(tz=UTC).isoformat()
        rec_endpoints = completion.get("endpoints") or descriptor["offsets"]
        lag_samples.append(
            {
                "trial": rec_idx,
                "connector_status": fetch_connector_status(connector),
                **compute_execution_offset_lag(
                    phase="recovery_post_completion",
                    execution_id=execution,
                    bounds=rec_endpoints,
                    observed_offsets={
                        (str(b["topic"]), int(b["partition"])): int(b["end"]) for b in rec_endpoints
                    },
                    broker_end_offsets=_fetch_kafka_end_offsets("meterproof-kafka-1"),
                    timestamp_utc=rec_end_utc,
                ),
            }
        )
        rec_ms = (rec_end_mono - rec_start_mono) * 1000.0
        recovery_durations_ms.append(rec_ms)
        recovery_records.append(
            {
                "trial": rec_idx,
                "execution_id": execution,
                "job_id": job_id,
                "c0_checkpoint_id": c0["id"],
                "covering_checkpoint_id": completion["covering_checkpoint_id"],
                "completed_checkpoint_id": completion["checkpoint_id"],
                "setup_excluded_ms": round(setup_ms, 3),
                "recovery_start_utc": rec_start_utc,
                "recovery_end_utc": rec_end_utc,
                "recovery_duration_ms": round(rec_ms, 3),
                "definition": "start=immediately before TaskManager SIGKILL post-E-commit/pre-C0; end=covering checkpoint COMPLETED + persisted sink digest match + validated same-cut EQUAL",
            }
        )
        cp_after = json.loads((run_dir / "checkpoints.json").read_text(encoding="utf-8"))
        for cp in cp_after.get("history", []):
            if cp.get("status") == "COMPLETED" and isinstance(
                cp.get("end_to_end_duration"), int | float
            ):
                checkpoint_durations_ms.append(float(cp["end_to_end_duration"]))

    # 4. Verification API latency population (n >= 20, real meterproof_read PostgreSQL queries)
    read_dsn = provision_ephemeral_read_login(dsn, password=f"p6-read-{secrets.token_urlsafe(16)}")
    os.environ["METERPROOF_VERIFICATION_DATABASE_URL"] = read_dsn
    demo_tenant = last_published_version["tenant_id"]
    set_public_demo_tenant(dsn, tenant_id=demo_tenant, public_demo=True)
    os.environ["METERPROOF_PUBLIC_DEMO_TENANT"] = demo_tenant
    verify_token = secrets.token_urlsafe(24)
    verify_clients = run_root / "verify-clients.json"
    verify_clients.write_text(
        json.dumps(
            {
                "clients": [
                    {
                        "token_sha256": hashlib.sha256(verify_token.encode()).hexdigest(),
                        "tenant_id": demo_tenant,
                        "scope": "read",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    os.environ["METERPROOF_VERIFICATION_API_CLIENTS_FILE"] = str(verify_clients)
    os.environ["METERPROOF_VERIFICATION_RATE_LIMIT_REQUESTS"] = "1000"
    verify_app = create_verification_app()

    verify_latencies_ms: list[float] = []
    verify_ids: list[str] = []
    verify_errors = 0
    rep_id = last_published_version["report_version_id"]
    for idx in range(api_count):
        req_path = "/v1/reports" if idx % 2 == 0 else f"/v1/reports/{rep_id}"
        sc, elapsed_ms = _get_via_verify_app(
            verify_app,
            req_path,
            headers={"Authorization": f"Bearer {verify_token}"},
        )
        if sc == 200:
            verify_latencies_ms.append(elapsed_ms)
            verify_ids.append(f"verify-{idx:03d}")
        else:
            verify_errors += 1

    # Exercise one controlled StalePublication counter check without modifying DB history
    ended_utc = datetime.now(tz=UTC).isoformat()
    total_wall_s = round(time.monotonic() - started_mono, 3)

    env_labels = collect_hardware_and_image_labels()
    report = {
        "schema_version": "meterproof.p6_load.v1",
        "origin": "SYNTHETIC",
        "seed": seed,
        "requested_api_count": api_count,
        "requested_rate_per_sec": rate_per_sec,
        "requested_e2e_trials": e2e_trials,
        "requested_recovery_trials": recovery_trials,
        "time_interval": {
            "start_utc": started_utc,
            "end_utc": ended_utc,
            "duration_seconds": total_wall_s,
        },
        "uptime_claim": "NONE (no uptime or availability claim of any kind)",
        "external_comparison": "NONE",
        "environment": env_labels,
        "reference_report": last_published_version,
        "populations": {
            "ingestion_api_latency": summarize_population(
                ingest_latencies_ms,
                member_ids=ingest_ids,
                error_count=ingest_errors,
                denominator=f"n={len(ingest_latencies_ms)} durable HTTP 201 ingestion commits",
                clock_basis="time.monotonic() per ASGI request against live Docker PostgreSQL",
            ),
            "receipt_to_candidate_latency": summarize_population(
                e2e_latencies_ms,
                member_ids=e2e_ids,
                denominator=f"n={len(e2e_latencies_ms)} sealed CDC->Flink->sink candidate executions",
                clock_basis="time.monotonic() from HTTP ingestion ACK to persisted finalized stream_candidates row (0.5s polling resolution)",
            ),
            "verification_api_latency": summarize_population(
                verify_latencies_ms,
                member_ids=verify_ids,
                error_count=verify_errors,
                denominator=f"n={len(verify_latencies_ms)} authenticated GET /v1/reports* queries as meterproof_read",
                clock_basis="time.monotonic() per ASGI request against live Docker PostgreSQL RLS views",
            ),
            "taskmanager_recovery_time": summarize_population(
                recovery_durations_ms,
                member_ids=[r["execution_id"] for r in recovery_records],
                denominator=f"n={len(recovery_records)} independent T03-style TaskManager SIGKILL recovery trials",
                clock_basis="time.monotonic() from pre-SIGKILL post-E-commit/pre-C0 to completed covering checkpoint + persisted sink digest + same-cut EQUAL (0.5s polling)",
            ),
            "flink_checkpoint_durations": summarize_population(
                checkpoint_durations_ms,
                member_ids=[f"cp-{i}" for i in range(len(checkpoint_durations_ms))],
                denominator=f"n={len(checkpoint_durations_ms)} completed Flink checkpoints across e2e and recovery trials",
                clock_basis="Flink REST /jobs/<jid>/checkpoints end_to_end_duration (ms)",
            ),
        },
        "e2e_trials": e2e_details,
        "recovery_trials": recovery_records,
        "consumer_lag_definition": (
            "bounded_execution_offset_lag: per-partition cut_remaining_lag = max(0, cut_end - committed) "
            "and broker_offset_lag = max(0, broker_end - committed) sampled at load and recovery phases"
        ),
        "consumer_lag_summary": {
            "observation_count": len(lag_samples),
            "phases": [s["phase"] for s in lag_samples],
            "min_cut_remaining_lag": min(s["total_cut_remaining_lag"] for s in lag_samples)
            if lag_samples
            else None,
            "max_cut_remaining_lag": max(s["total_cut_remaining_lag"] for s in lag_samples)
            if lag_samples
            else None,
            "min_broker_offset_lag": min(s["total_broker_offset_lag"] for s in lag_samples)
            if lag_samples
            else None,
            "max_broker_offset_lag": max(s["total_broker_offset_lag"] for s in lag_samples)
            if lag_samples
            else None,
        },
        "consumer_lag_series": lag_samples,
    }
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Reproducible SYNTHETIC P6.2 load and recovery runner."
    )
    parser.add_argument("--seed", type=int, default=20261206)
    parser.add_argument("--api-count", type=int, default=24)
    parser.add_argument("--rate", type=float, default=50.0)
    parser.add_argument("--e2e-trials", type=int, default=3)
    parser.add_argument("--recovery-trials", type=int, default=3)
    parser.add_argument("--dsn", default=os.getenv("METERPROOF_DATABASE_URL", DEFAULT_DSN))
    parser.add_argument(
        "--connector", default=os.getenv("METERPROOF_P5_CONNECTOR", "meterproof-outbox-connector")
    )
    parser.add_argument("--slot", default=os.getenv("METERPROOF_P5_SLOT", "meterproof_outbox_slot"))
    parser.add_argument(
        "--wave-root",
        type=Path,
        default=Path(
            os.getenv(
                "METERPROOF_P6_ARTIFACT_ROOT",
                "D:/DATA_ENGINEER/METERPROOF/.meterproof/wave08/wave08b",
            )
        ),
    )
    parser.add_argument(
        "--jar",
        type=Path,
        default=Path(
            "D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b/java-postcut-after/meterproof-flink-candidate-0.1.0.jar"
        ),
    )
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)

    run_root = args.wave_root / f"p6-load-{args.seed}"
    if run_root.exists():
        shutil.rmtree(run_root)
    report = _run_seeded_e2e_and_recovery(
        run_root=run_root,
        wave_root=args.wave_root,
        jar_path=args.jar,
        dsn=args.dsn,
        connector=args.connector,
        slot=args.slot,
        seed=args.seed,
        api_count=args.api_count,
        recovery_trials=args.recovery_trials,
        e2e_trials=args.e2e_trials,
        rate_per_sec=args.rate,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
    print(f"P6_LOAD_COMPLETE out={args.out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
