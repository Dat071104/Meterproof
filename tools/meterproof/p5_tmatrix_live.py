"""Live CDC/Kafka/Flink/SQL/Oracle runners for T01, T02, T03 (+ R3 causal control), T04, T10."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import psycopg

from core.comparator import canonical_sha256
from core.evidence.adapters.invoice_csv import import_invoice_csv
from core.publication.publisher import begin_execution, publish
from core.replay.isolated import replay_bundle
from core.replay.sealed_bundle import verify_bundle
from services.durable_worker.worker import process_event_once
from services.ingestion_api.auth import APIClient, ProviderBinding
from services.ingestion_api.invoice_imports import persist_invoice_import
from services.ingestion_api.storage import ingest_receipt
from tools.meterproof.p4_cdc import consume_topic_records
from tools.meterproof.p4_cut_registry import bootstrap
from tools.meterproof.p4_handshake import seal_descriptor
from tools.meterproof.p4_recovery_lab import produce
from tools.meterproof.p4_sink_mutant_lab import disable_effect_idempotency
from tools.meterproof.p4_t04_verify import verify as verify_t04
from tools.meterproof.p5_execute import run_one
from tools.meterproof.p5_mp004_support import (
    bootstrap_clean_stack,
    capture_and_seal,
    run_step_cmd,
)
from tools.meterproof.p5_prepare import prepare, write
from tools.meterproof.p5_verify import verify_execution

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = "infra/compose/compose.yaml"
MAVEN_IMAGE = (
    "maven:3.10-eclipse-temurin-17"
    "@sha256:0362bf77ae7b21e3e0a0f4b211e85eb973e2cf9a680b2d36210e580336bb2255"
)


def init_wave07b_env(
    *,
    wave_root: Path,
    dsn: str,
    connector: str,
    slot: str,
    logs_dir: Path,
    clean_stack: bool,
) -> Path:
    """Configure isolated wave07b environment and optionally bootstrap a clean stack."""
    wave_root.mkdir(parents=True, exist_ok=True)
    ledger_path = wave_root / "cut-ledger.sqlite3"
    os.environ["METERPROOF_P5_ARTIFACTS"] = str(wave_root)
    os.environ["METERPROOF_P4_CUT_REGISTRY"] = str(ledger_path)
    os.environ["METERPROOF_P5_DATABASE_URL"] = dsn
    os.environ["METERPROOF_DATABASE_URL"] = dsn.replace("postgresql://", "postgresql+psycopg://", 1)
    os.environ["METERPROOF_P5_CONNECTOR"] = connector
    os.environ["METERPROOF_P5_SLOT"] = slot
    os.environ["METERPROOF_P44_TEMPORAL"] = "1"
    os.environ["METERPROOF_MUTATION_SMOKE"] = "1"
    if clean_stack:
        bootstrap_clean_stack(
            root=ROOT,
            wave_root=wave_root,
            dsn=dsn,
            connector=connector,
            slot=slot,
            ledger_path=ledger_path,
            logs_dir=logs_dir,
        )
    else:
        os.environ.setdefault("METERPROOF_SINK_PG_PASSWORD", secrets.token_hex(24))
        os.environ.setdefault("METERPROOF_CDC_PG_PASSWORD", secrets.token_hex(24))
        os.environ["METERPROOF_FLINK_CHECKPOINTS_DIR"] = str(wave_root / "flink-checkpoints")
        os.environ["METERPROOF_CONNECT_PLUGINS_DIR"] = str(wave_root / "connect-plugins")
        if not ledger_path.exists():
            bootstrap(legacy_namespaces=[connector])
    return ledger_path


def _ensure_scope(
    scope_dir: Path | None,
    *,
    jar_path: Path,
    wave_root: Path,
    dsn: str,
    connector: str,
    slot: str,
) -> Path:
    if scope_dir is not None and (scope_dir / "descriptor.json").is_file():
        return scope_dir
    return prepare(
        jar_path=jar_path,
        artifact_root=wave_root,
        dsn=dsn,
        connector_name=connector,
        slot_name=slot,
    )


def _verify_live_run(
    *,
    scope: Path,
    execution_id: str,
    batch: dict[str, Any],
    jar_path: Path,
    dsn: str,
    case_id: str = "P44-SAME-CUT",
) -> dict[str, Any]:
    manifest = json.loads((scope / "sealed/snapshot.json").read_text(encoding="utf-8"))[
        "source_manifest"
    ]
    with psycopg.connect(dsn) as db:
        run_id = begin_execution(db, manifest, case_id)
        cand = dict(batch, run_id=run_id)
        decision = verify_execution(
            directory=scope,
            run=scope / execution_id,
            jar=jar_path,
            connection=db,
            candidate=cand,
            run_id=run_id,
            scope=case_id,
        )
    return {"run_id": run_id, "decision": decision}


def run_t01(
    *,
    output_dir: Path,
    wave_root: Path,
    jar_path: Path,
    dsn: str,
    connector: str,
    slot: str,
    scope_dir: Path | None = None,
) -> dict[str, Any]:
    """T01: Live Kafka redelivery with raw duplicate retained and one canonical effect."""
    output_dir.mkdir(parents=True, exist_ok=True)
    scope = _ensure_scope(
        scope_dir, jar_path=jar_path, wave_root=wave_root, dsn=dsn, connector=connector, slot=slot
    )
    dup = output_dir / "duplicate-boundary"
    if dup.exists():
        shutil.rmtree(dup)
    dup.mkdir(parents=True)
    (dup / "sealed").mkdir()
    for name, data in verify_bundle(scope / "sealed").items():
        (dup / "sealed" / name).write_bytes(data)
    for name in ("metadata.json", "topology.json"):
        shutil.copyfile(scope / name, dup / name)

    batch = replay_bundle(dup / "sealed", ROOT, dsn, dup / "sql-replay")
    write(dup / "batch.json", batch)

    captures = json.loads((scope / "captures.json").read_text(encoding="utf-8"))
    rec_prov = next(x for x in captures if x["value"]["payload"]["source_kind"] == "PROVIDER")
    produce(rec_prov)
    tenant = rec_prov["value"]["source_identity"]["tenant_id"]
    deadline = time.monotonic() + 30
    while True:
        all_records = consume_topic_records(COMPOSE, rec_prov["topic"], timeout_ms=2000)
        matched = [
            x
            for x in all_records
            if x["value"] and x["value"].get("source_identity", {}).get("tenant_id") == tenant
        ]
        if len(matched) > sum(1 for x in captures if x["topic"] == rec_prov["topic"]):
            break
        if time.monotonic() > deadline:
            raise RuntimeError("T01 duplicate Kafka record not observed")
        time.sleep(1)

    expanded = [x for x in captures if x["topic"] != rec_prov["topic"]] + matched
    write(dup / "captures.json", expanded)
    descriptor = json.loads((scope / "descriptor.json").read_text(encoding="utf-8"))
    for pos in descriptor["offsets"]:
        vals = [
            x["offset"]
            for x in expanded
            if x["topic"] == pos["topic"] and x["partition"] == pos["partition"]
        ]
        if vals:
            pos["start"], pos["end"] = min(vals), max(vals) + 1
    write(dup / "descriptor.json", seal_descriptor(descriptor))

    res = run_one(
        dup,
        batch=batch,
        jar_path=jar_path,
        artifact_root=wave_root,
        dsn=dsn,
        connector_name=connector,
        slot_name=slot,
    )
    verified = _verify_live_run(
        scope=dup, execution_id=res["execution_id"], batch=batch, jar_path=jar_path, dsn=dsn
    )
    with psycopg.connect(dsn) as db:
        audit = db.execute(
            "SELECT disposition, count(*) FROM meterproof_stream.raw_delivery_audit "
            "WHERE execution_id=%s GROUP BY disposition ORDER BY disposition",
            (res["execution_id"],),
        ).fetchall()
        effect_count = db.execute(
            "SELECT count(*) FROM meterproof_stream.stream_candidates WHERE execution_id=%s",
            (res["execution_id"],),
        ).fetchone()
    dec = verified["decision"]
    expected_verdict = (
        "UNDETERMINED"
        if dec["coverage"]["source_exclusions"] or dec["coverage"]["unresolved_items"]
        else "VERIFIED"
    )
    assert res["comparison"] == ("EQUAL", [])
    assert dec["comparison_status"] == "EQUAL" and dec["business_verdict"] == expected_verdict
    assert any(d == "DUPLICATE_DELIVERY" and c >= 1 for d, c in audit), audit
    assert effect_count == (1,), effect_count
    summary = {
        "row": "T01",
        "scope_dir": str(dup),
        "execution_id": res["execution_id"],
        "job_id": res["job_id"],
        "digest": res["digest"],
        "raw_delivery_audit": [list(r) for r in audit],
        "stream_candidate_count": effect_count[0],
        "comparison_status": dec["comparison_status"],
        "business_verdict": dec["business_verdict"],
        "manifest_sha256": dec["coverage"]["manifest_sha256"],
        "descriptor_sha256": dec["proof"]["descriptor_sha256"],
    }
    write(output_dir / "T01-result.json", summary)
    return summary


def run_t02(
    *,
    output_dir: Path,
    wave_root: Path,
    jar_path: Path,
    dsn: str,
    connector: str,
    slot: str,
) -> dict[str, Any]:
    """T02: Three-way same-cut runner: two billed generations/costs, one logical charge."""
    output_dir.mkdir(parents=True, exist_ok=True)
    label = "t02-" + uuid4().hex[:10]
    work = output_dir / label
    work.mkdir(parents=True)
    client = APIClient(label, ProviderBinding("openrouter", label + "-account"))
    logical_id = label + "-req"
    receipts = [
        {
            "schema_version": "1",
            "source_receipt_id": label + "-intent",
            "source_event_id": label + "-evt-intent",
            "origin": "SYNTHETIC",
            "source_kind": "APP",
            "tenant_id": label,
            "logical_request_id": logical_id,
            "occurred_at": "2026-11-15T10:00:00Z",
            "first_observed_at": "2026-11-15T10:00:01Z",
            "outcome": "REQUEST_INTENT",
            "redaction_status": "SANITIZED",
        },
        {
            "schema_version": "1",
            "source_receipt_id": label + "-app-1",
            "source_event_id": label + "-evt-app-1",
            "origin": "SYNTHETIC",
            "source_kind": "APP",
            "tenant_id": label,
            "logical_request_id": logical_id,
            "provider_attempt_id": label + "-att-1",
            "provider_generation_id": label + "-gen-1",
            "occurred_at": "2026-11-15T10:00:02Z",
            "first_observed_at": "2026-11-15T10:00:03Z",
            "outcome": "APP_OBSERVED_SUCCESS",
            "redaction_status": "SANITIZED",
        },
        {
            "schema_version": "1",
            "source_receipt_id": label + "-prov-1",
            "source_event_id": label + "-evt-prov-1",
            "origin": "SYNTHETIC",
            "source_kind": "PROVIDER",
            "tenant_id": label,
            "logical_request_id": logical_id,
            "provider_attempt_id": label + "-att-1",
            "provider_generation_id": label + "-gen-1",
            "occurred_at": "2026-11-15T10:00:04Z",
            "first_observed_at": "2026-11-15T10:00:05Z",
            "outcome": "PROVIDER_CONFIRMED_BILLED",
            "known_provider_cost_usd": "0.012000000000",
            "provider_amount_evidence_id": label + "-amt-1",
            "redaction_status": "SANITIZED",
        },
        {
            "schema_version": "1",
            "source_receipt_id": label + "-app-2",
            "source_event_id": label + "-evt-app-2",
            "origin": "SYNTHETIC",
            "source_kind": "APP",
            "tenant_id": label,
            "logical_request_id": logical_id,
            "provider_attempt_id": label + "-att-2",
            "provider_generation_id": label + "-gen-2",
            "occurred_at": "2026-11-15T10:00:06Z",
            "first_observed_at": "2026-11-15T10:00:07Z",
            "outcome": "APP_OBSERVED_SUCCESS",
            "redaction_status": "SANITIZED",
        },
        {
            "schema_version": "1",
            "source_receipt_id": label + "-prov-2",
            "source_event_id": label + "-evt-prov-2",
            "origin": "SYNTHETIC",
            "source_kind": "PROVIDER",
            "tenant_id": label,
            "logical_request_id": logical_id,
            "provider_attempt_id": label + "-att-2",
            "provider_generation_id": label + "-gen-2",
            "occurred_at": "2026-11-15T10:00:08Z",
            "first_observed_at": "2026-11-15T10:00:09Z",
            "outcome": "PROVIDER_CONFIRMED_BILLED",
            "known_provider_cost_usd": "0.008000000000",
            "provider_amount_evidence_id": label + "-amt-2",
            "redaction_status": "SANITIZED",
        },
    ]
    for body in receipts:
        ingest_receipt(body, client)
        process_event_once(
            tenant_id=label,
            source_kind=str(body["source_kind"]),
            source_event_id=str(body["source_event_id"]),
            worker_id="p5-t02",
        )
    csv_path = work / "invoice.csv"
    csv_path.write_text(
        "invoice_line_id,segment_id,billing_period_id,source_reference,invoice_amount_usd,occurred_at,first_observed_at\n"
        f"{label}-line,t02-seg-1,2026-11-01_UTC,{label}-ref,0.05,2026-11-15T10:00:10Z,2026-11-15T10:00:11Z\n",
        encoding="utf-8",
    )
    imported = import_invoice_csv(
        csv_path,
        tenant_id=label,
        expected_segments=("t02-seg-1",),
        coverage_path=work / "invoice-coverage.json",
    )
    with psycopg.connect(dsn) as db:
        persist_invoice_import(
            db,
            tenant_id=label,
            invoice_import_id=label + "-imp",
            billing_period_id="2026-11-01_UTC",
            first_observed_at=datetime(2026, 11, 15, 10, 0, 11, tzinfo=UTC),
            import_result=imported,
        )
        db.execute(
            "INSERT INTO meterproof.price_policies(tenant_id,price_policy_version,currency,"
            "unit_price_usd,rounding_mode,effective_from) VALUES (%s,'t02-v1','USD',0.05,'ROUND_HALF_EVEN','2026-11-01T00:00:00Z')",
            (label,),
        )
    for r in imported.receipts:
        process_event_once(
            tenant_id=label,
            source_kind="INVOICE",
            source_event_id=str(r["source_event_id"]),
            worker_id="p5-t02",
        )
    all_ids = [str(r["source_receipt_id"]) for r in [*receipts, *imported.receipts]]
    period = {
        "billing_period_id": "2026-11-01_UTC",
        "start": "2026-11-01T00:00:00Z",
        "end": "2026-12-01T00:00:00Z",
        "time_zone": "UTC",
    }
    cut = capture_and_seal(
        dsn=dsn,
        root=ROOT,
        directory=work,
        tenant_id=label,
        case_id="T02-TWO-ATTEMPTS",
        billing_period=period,
        price_policy_version="t02-v1",
        as_known_at="2026-12-01T00:00:00Z",
        receipt_ids=all_ids,
        jar=jar_path,
        connector=connector,
        run_label=label,
    )
    with psycopg.connect(dsn) as db:
        run_id = begin_execution(db, cut["manifest"], "T02-TWO-ATTEMPTS")
    batch = replay_bundle(work / "sealed", ROOT, dsn, work / "sql-replay", run_id=run_id)
    write(work / "batch.json", batch)
    flink_res = run_one(
        work,
        batch=batch,
        jar_path=jar_path,
        artifact_root=wave_root,
        dsn=dsn,
        connector_name=connector,
        slot_name=slot,
    )
    with psycopg.connect(dsn) as db:
        dec = verify_execution(
            directory=work,
            run=work / flink_res["execution_id"],
            jar=jar_path,
            connection=db,
            candidate=batch,
            run_id=run_id,
            scope="T02-TWO-ATTEMPTS",
        )
        rep = publish(db, tenant_id=label, run_id=run_id, scope="T02-TWO-ATTEMPTS")
    facts = dec["oracle_rows"][0]["facts"]
    assert dec["comparison_status"] == "EQUAL" and dec["business_verdict"] == "VERIFIED"
    assert facts["known_provider_spend_usd"] == "0.020000000000"
    assert facts["billable_units"] == 1
    assert facts["customer_charge_usd"] == "0.05"
    assert sorted(facts["provider_generation_ids_counted"]) == sorted(
        [label + "-gen-1", label + "-gen-2"]
    )
    summary = {
        "row": "T02",
        "directory": str(work),
        "run_id": run_id,
        "execution_id": flink_res["execution_id"],
        "report_version_id": rep["report_version_id"],
        "facts": facts,
        "comparison_status": dec["comparison_status"],
        "business_verdict": dec["business_verdict"],
        "manifest_sha256": cut["manifest"]["manifest_sha256"],
        "bundle_digest": cut["bundle_digest"],
        "descriptor_sha256": cut["descriptor"]["descriptor_sha256"],
    }
    write(output_dir / "T02-result.json", summary)
    return summary


def _invoke_causal_mutant_run(
    *,
    scope: Path,
    crash: bool,
    jar_path: Path,
    wave_root: Path,
    dsn: str,
    connector: str,
    slot: str,
    log_path: Path,
) -> subprocess.CompletedProcess[str]:
    """Run tools.meterproof.p5_execute.run_one with export-only ::attempt:: normalization."""
    adapter = (
        "import json, psycopg\n"
        "from pathlib import Path\n"
        "from psycopg.rows import dict_row\n"
        "from tools.meterproof.p5_execute import run_one\n"
        "_real=psycopg.connect\n"
        "class Cursor:\n"
        " def __init__(self,v): self.v=v\n"
        " def fetchall(self):\n"
        "  rows=self.v.fetchall()\n"
        "  for r in rows:\n"
        "   if isinstance(r,dict) and 'case_id' in r: r['case_id']=r['case_id'].split('::attempt::')[0]\n"
        "  return rows\n"
        " def __getattr__(self,n): return getattr(self.v,n)\n"
        "class Conn:\n"
        " def __init__(self,v): self.v=v\n"
        " def __enter__(self): self.v.__enter__(); return self\n"
        " def __exit__(self,*a): return self.v.__exit__(*a)\n"
        " def execute(self,*a,**kw): return Cursor(self.v.execute(*a,**kw))\n"
        " def __getattr__(self,n): return getattr(self.v,n)\n"
        "def connect(*a,**kw):\n"
        " v=_real(*a,**kw)\n"
        " return Conn(v) if kw.get('row_factory') is dict_row else v\n"
        "psycopg.connect=connect\n"
        f"p=Path({scope.as_posix()!r})\n"
        f"run_one(p, batch=json.loads((p/'batch.json').read_text()), crash={crash!r}, "
        f"jar_path=Path({jar_path.as_posix()!r}), artifact_root=Path({wave_root.as_posix()!r}), "
        f"dsn={dsn!r}, connector_name={connector!r}, slot_name={slot!r})\n"
    )
    with log_path.open("w", encoding="utf-8") as handle:
        return subprocess.run(
            [sys.executable, "-c", adapter],
            cwd=ROOT,
            stdout=handle,
            stderr=subprocess.STDOUT,
            text=True,
            check=False,
            timeout=360,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )


def _inspect_causal_effects(scope: Path, dsn: str) -> dict[str, Any]:
    runs = list(scope.glob("p44-run-*"))
    if len(runs) != 1:
        raise RuntimeError(f"expected 1 execution in {scope}, got {len(runs)}")
    run = runs[0]
    with psycopg.connect(dsn) as db:
        rows = db.execute(
            "SELECT case_id,origin,facts,candidate_sha256 FROM meterproof_stream.stream_candidates "
            "WHERE execution_id=%s ORDER BY case_id",
            (run.name,),
        ).fetchall()
    normalized = []
    for case_id, origin, facts, digest in rows:
        if canonical_sha256(facts) != digest:
            raise RuntimeError("causal mutant corrupted row fact hash")
        normalized.append(
            {"case_id": case_id.split("::attempt::")[0], "origin": origin, "facts": facts}
        )
    summary = {
        "execution_id": run.name,
        "persisted_row_count": len(rows),
        "normalized_business_keys": sorted({r["case_id"] for r in normalized}),
        "valid_row_hashes": True,
        "crash_reached": (run / "kill-state.json").is_file(),
    }
    write(scope / "independent-effects.json", summary)
    return summary


def run_t03(
    *,
    output_dir: Path,
    wave_root: Path,
    jar_path: Path,
    dsn: str,
    connector: str,
    slot: str,
    scope_dir: Path | None = None,
) -> dict[str, Any]:
    """T03: Real SIGKILL crash after E commit / before C0 + R3 external Java causal control."""
    output_dir.mkdir(parents=True, exist_ok=True)
    scope = _ensure_scope(
        scope_dir, jar_path=jar_path, wave_root=wave_root, dsn=dsn, connector=connector, slot=slot
    )
    batch = (
        json.loads((scope / "batch.json").read_text(encoding="utf-8"))
        if (scope / "batch.json").is_file()
        else replay_bundle(scope / "sealed", ROOT, dsn, scope / "sql-replay")
    )
    write(scope / "batch.json", batch)

    t0 = time.monotonic()
    res = run_one(
        scope,
        batch=batch,
        crash=True,
        jar_path=jar_path,
        artifact_root=wave_root,
        dsn=dsn,
        connector_name=connector,
        slot_name=slot,
    )
    duration_s = round(time.monotonic() - t0, 3)
    verified = _verify_live_run(
        scope=scope, execution_id=res["execution_id"], batch=batch, jar_path=jar_path, dsn=dsn
    )
    run_path = scope / res["execution_id"]
    assert (run_path / "E-commit.json").is_file()
    assert (run_path / "C0-progress.json").is_file()
    assert (run_path / "kill-state.json").is_file()
    rereads = json.loads((run_path / "reread-audit.json").read_text(encoding="utf-8"))
    assert len({r["read_attempt_id"] for r in rereads}) >= 2
    assert verified["decision"]["comparison_status"] == "EQUAL"

    # R3 Causal Control: build disabled-idempotency variant ONLY in external copy
    ctrl_dir = output_dir / "t03-causal-control"
    if ctrl_dir.exists():
        shutil.rmtree(ctrl_dir)
    ext_src = ctrl_dir / "source"
    ext_src.mkdir(parents=True)
    for folder in ("pipelines/flink_java", "contracts/jsonschema"):
        shutil.copytree(
            ROOT / folder,
            ext_src / folder,
            ignore=shutil.ignore_patterns("target", "logs", "__pycache__"),
        )
    sink_java = (
        ext_src / "pipelines/flink_java/src/main/java/io/meterproof/flink/JdbcCandidateSink.java"
    )
    sink_java.write_text(
        disable_effect_idempotency(sink_java.read_text(encoding="utf-8")), encoding="utf-8"
    )
    run_step_cmd(
        [
            "docker",
            "compose",
            "-f",
            COMPOSE,
            "--profile",
            "full",
            "stop",
            "flink-taskmanager",
            "flink-jobmanager",
            "connect",
            "kafka",
        ],
        cwd=ROOT,
        log_path=ctrl_dir / "stop-heavy.log",
        timeout=180,
    )
    build_dir = ctrl_dir / "build"
    build_dir.mkdir()
    run_step_cmd(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "--memory=1g",
            "--memory-swap=1g",
            "-v",
            f"{ext_src}:/repo:ro",
            "-v",
            "D:/DATA_ENGINEER/METERPROOF/.meterproof/m2:/root/.m2",
            "-v",
            f"{build_dir}:/build",
            "-w",
            "/repo/pipelines/flink_java",
            MAVEN_IMAGE,
            "mvn",
            "-B",
            "-o",
            "-Dflink.build.dir=/build",
            "-Dmaven.test.skip=true",
            "package",
        ],
        cwd=ROOT,
        log_path=ctrl_dir / "maven-build.log",
        timeout=240,
    )
    mutant_jar = build_dir / "meterproof-flink-candidate-0.1.0.jar"
    mutant_jar_sha = hashlib.sha256(mutant_jar.read_bytes()).hexdigest()
    assert mutant_jar_sha != hashlib.sha256(jar_path.read_bytes()).hexdigest()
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
        cwd=ROOT,
        log_path=ctrl_dir / "resume-cdc.log",
        timeout=240,
    )

    causal_branches = {}
    for mode, crash in (("no-crash", False), ("crash", True)):
        bdir = ctrl_dir / mode
        bdir.mkdir()
        shutil.copytree(scope / "sealed", bdir / "sealed")
        for name in ("metadata.json", "captures.json", "batch.json", "topology.json"):
            shutil.copyfile(scope / name, bdir / name)
        desc = json.loads((scope / "descriptor.json").read_text(encoding="utf-8"))
        desc["jar_sha256"] = mutant_jar_sha
        write(bdir / "descriptor.json", seal_descriptor(desc))
        proc = _invoke_causal_mutant_run(
            scope=bdir,
            crash=crash,
            jar_path=mutant_jar,
            wave_root=wave_root,
            dsn=dsn,
            connector=connector,
            slot=slot,
            log_path=bdir / "run.log",
        )
        effects = _inspect_causal_effects(bdir, dsn)
        expected_cases = len(desc["case_ids"])
        if not crash:
            assert proc.returncode == 0 and effects["persisted_row_count"] == expected_cases
        else:
            assert proc.returncode != 0
            assert effects["crash_reached"] is True
            assert effects["persisted_row_count"] > expected_cases
            assert len(effects["normalized_business_keys"]) == expected_cases
        causal_branches[mode] = {"exit_code": proc.returncode, "effects": effects}

    summary = {
        "row": "T03",
        "scope_dir": str(scope),
        "healthy": {
            "execution_id": res["execution_id"],
            "job_id": res["job_id"],
            "digest": res["digest"],
            "duration_seconds": duration_s,
            "reread_attempts": len({r["read_attempt_id"] for r in rereads}),
            "comparison_status": verified["decision"]["comparison_status"],
            "business_verdict": verified["decision"]["business_verdict"],
        },
        "causal_control": {
            "mutant_jar_sha256": mutant_jar_sha,
            "branches": causal_branches,
        },
    }
    write(output_dir / "T03-result.json", summary)
    return summary


def run_t04(
    *,
    output_dir: Path,
    wave_root: Path,
    jar_path: Path,
    dsn: str,
    connector: str,
    slot: str,
    scope_dir: Path | None = None,
) -> dict[str, Any]:
    """T04: Both real event orders with finite within-5s and beyond-5s watermarks."""
    output_dir.mkdir(parents=True, exist_ok=True)
    scope = _ensure_scope(
        scope_dir, jar_path=jar_path, wave_root=wave_root, dsn=dsn, connector=connector, slot=slot
    )
    batch = (
        json.loads((scope / "batch.json").read_text(encoding="utf-8"))
        if (scope / "batch.json").is_file()
        else replay_bundle(scope / "sealed", ROOT, dsn, scope / "sql-replay")
    )
    write(scope / "batch.json", batch)
    orders = [
        (
            "app-first",
            "meterproof.app.events.v1,meterproof.provider.observations.v1,meterproof.invoice.observations.v1",
        ),
        (
            "provider-first",
            "meterproof.provider.observations.v1,meterproof.app.events.v1,meterproof.invoice.observations.v1",
        ),
    ]
    results = {}
    for label, order in orders:
        res = run_one(
            scope,
            batch=batch,
            order=order,
            jar_path=jar_path,
            artifact_root=wave_root,
            dsn=dsn,
            connector_name=connector,
            slot_name=slot,
        )
        obs = verify_t04(
            wave_root / "flink-checkpoints/candidate-evidence" / res["execution_id"] / "event-time"
        )
        assert any(
            0 <= x["occurred_at_ms"] - x["watermark_before_ms"] < 5000
            for x in obs["within_five_second_frontier"]
        )
        assert obs["beyond_observed_watermark"]
        verified = _verify_live_run(
            scope=scope, execution_id=res["execution_id"], batch=batch, jar_path=jar_path, dsn=dsn
        )
        assert verified["decision"]["comparison_status"] == "EQUAL"
        results[label] = {
            "execution_id": res["execution_id"],
            "job_id": res["job_id"],
            "digest": res["digest"],
            "watermarks": {k: len(v) for k, v in obs.items()},
            "comparison_status": verified["decision"]["comparison_status"],
            "business_verdict": verified["decision"]["business_verdict"],
        }
    assert len({v["digest"] for v in results.values()}) == 1
    summary = {"row": "T04", "scope_dir": str(scope), "orders": results}
    write(output_dir / "T04-result.json", summary)
    return summary


def run_t10(
    *,
    output_dir: Path,
    wave_root: Path,
    jar_path: Path,
    dsn: str,
    connector: str,
    slot: str,
    scope_dir: Path | None = None,
) -> dict[str, Any]:
    """T10 (R3): >=3 fresh SQL replay_bundle runs AND >=3 fresh Flink runs on same sealed cut."""
    output_dir.mkdir(parents=True, exist_ok=True)
    scope = _ensure_scope(
        scope_dir, jar_path=jar_path, wave_root=wave_root, dsn=dsn, connector=connector, slot=slot
    )
    batches = []
    for idx in range(1, 4):
        b = replay_bundle(scope / "sealed", ROOT, dsn, output_dir / f"sql-repeat-{idx}")
        batches.append(
            {
                "repeat": idx,
                "execution_id": b["execution_id"],
                "candidate_digest": b["candidate_digest"],
                "rows": b["rows"],
            }
        )
    assert len({b["execution_id"] for b in batches}) == 3
    assert len({b["candidate_digest"] for b in batches}) == 1

    write(scope / "batch.json", replay_bundle(scope / "sealed", ROOT, dsn, output_dir / "sql-base"))
    base_batch = json.loads((scope / "batch.json").read_text(encoding="utf-8"))
    streams = []
    for idx in range(1, 4):
        res = run_one(
            scope,
            batch=base_batch,
            jar_path=jar_path,
            artifact_root=wave_root,
            dsn=dsn,
            connector_name=connector,
            slot_name=slot,
        )
        streams.append(
            {
                "repeat": idx,
                "execution_id": res["execution_id"],
                "job_id": res["job_id"],
                "digest": res["digest"],
            }
        )
    assert len({s["execution_id"] for s in streams}) == 3
    assert len({s["job_id"] for s in streams}) == 3
    assert len({s["digest"] for s in streams}) == 1
    assert batches[0]["candidate_digest"] == streams[0]["digest"]

    verified = _verify_live_run(
        scope=scope,
        execution_id=streams[-1]["execution_id"],
        batch=base_batch,
        jar_path=jar_path,
        dsn=dsn,
    )
    assert verified["decision"]["comparison_status"] == "EQUAL"
    summary = {
        "row": "T10",
        "scope_dir": str(scope),
        "batch_executions": [{k: v for k, v in b.items() if k != "rows"} for b in batches],
        "stream_executions": streams,
        "canonical_digest": streams[0]["digest"],
        "comparison_status": verified["decision"]["comparison_status"],
        "business_verdict": verified["decision"]["business_verdict"],
    }
    write(output_dir / "T10-result.json", summary)
    return summary
