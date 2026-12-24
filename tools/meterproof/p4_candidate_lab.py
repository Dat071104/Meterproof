"""Local opt-in P4.3 raw-input compatibility run; not a P4.4 same-cut certificate."""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import time
from pathlib import Path
from uuid import uuid4

import psycopg

from services.ingestion_api.contracts import canonical_payload_sha256
from tools.meterproof.p4_d11_verify import request_json
from tools.meterproof.p4_setup import ensure_p4_database_setup

ARTIFACTS = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof/wave06")
DSN = "postgresql://meterproof_local:meterproof_local_only@127.0.0.1:54329/meterproof"
COMPOSE = "infra/compose/compose.yaml"


def command(args: list[str]) -> str:
    result = subprocess.run(
        args,
        check=False,
        capture_output=True,
        text=True,
        timeout=120,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode:
        raise RuntimeError(f"{args[0]} exit {result.returncode}: {result.stderr[-3000:]}")
    return result.stdout


def main() -> None:
    os.environ["METERPROOF_SINK_PG_PASSWORD"] = secrets.token_hex(24)
    os.environ["METERPROOF_CDC_PG_PASSWORD"] = secrets.token_hex(24)
    os.environ["METERPROOF_FLINK_CHECKPOINTS_DIR"] = str(ARTIFACTS / "flink-checkpoints")
    ensure_p4_database_setup(DSN)
    captures = json.loads((ARTIFACTS / "p41-golden-captures.json").read_text())
    rows = [captures["snapshot_app"], captures["snapshot_provider"]]
    tenant = rows[0]["value"]["payload"]["tenant_id"]
    execution = "p43-live-" + uuid4().hex[:12]
    sidecar = {
        "schema": "meterproof.p4.flink-sidecar.v1",
        "execution_id": execution,
        "descriptor_sha256": canonical_payload_sha256({"raw_capture": rows}),
        "source_manifest_sha256": canonical_payload_sha256({"lab_only": rows}),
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
            "price_policy_version": "demo-v1",
            "unit_price_usd": "0.05",
            "currency": "USD",
            "rounding_mode": "ROUND_HALF_EVEN",
        },
        "candidate_receipt_ids": {
            "P43-LAB": [r["value"]["payload"]["source_receipt_id"] for r in rows]
        },
        "candidate_source_exclusions": {"P43-LAB": []},
        "receipt_metadata": {},
        "invoice_imports": {},
    }
    from core.replay.seal_snapshot import seal_frozen

    reuse = os.environ.get("METERPROOF_P43_REUSE_EXECUTION")
    if reuse:
        if not reuse.startswith("p43-live-") or not reuse.replace("-", "").isalnum():
            raise ValueError("invalid lab execution reference")
        base = ARTIFACTS / "flink-checkpoints" / "inputs" / reuse / "sidecar.json"
        from core.replay.sealed_bundle import verify_bundle

        verify_bundle(ARTIFACTS / "p43-sealed" / reuse)
        sidecar = json.loads(base.read_text())
        digest = sidecar.pop("sidecar_sha256")
        if canonical_payload_sha256(sidecar) != digest:
            raise ValueError("reused sidecar integrity differs")
        sidecar["execution_id"] = execution
    else:
        from tools.meterproof.freeze_manifest import freeze_manifest

        # Explicit SYNTHETIC demo-v1 lab policy; append only, never infer or replace a policy.
        with psycopg.connect(DSN) as setup:
            setup.execute(
                "INSERT INTO meterproof.price_policies(tenant_id,price_policy_version,currency,unit_price_usd,rounding_mode,effective_from) VALUES (%s,'demo-v1','USD',0.05,'ROUND_HALF_EVEN','2026-11-01T00:00:00Z') ON CONFLICT DO NOTHING",
                (tenant,),
            )
        from services.durable_worker.worker import process_event_once

        for capture in rows:
            payload = capture["value"]["payload"]
            process_event_once(
                tenant_id=tenant,
                source_kind=payload["source_kind"],
                source_event_id=payload["source_event_id"],
                worker_id="p43-sealed-lab",
            )
        code_sha = command(["git", "rev-parse", "HEAD"]).strip()
        with psycopg.connect(DSN) as db:
            frozen = freeze_manifest(
                db,
                tenant_id=tenant,
                run_id=execution,
                billing_period=sidecar["billing_period"],
                origin="SYNTHETIC",
                as_known_at=sidecar["as_known_at"],
                price_policy_version="demo-v1",
                candidate_receipt_ids=sidecar["candidate_receipt_ids"],
                candidate_source_exclusions=sidecar["candidate_source_exclusions"],
                sql_git_sha=code_sha,
                oracle_fixture_sha256=canonical_payload_sha256({"synthetic_raw_captures": rows}),
                include_snapshot=True,
            )
        sealed = ARTIFACTS / "p43-sealed" / execution
        bundle_digest = seal_frozen(frozen, sealed, Path.cwd())
        snapshot = json.loads((sealed / "snapshot.json").read_text())
        tables = snapshot["tables"]
        if len(tables["price_policies"]) != 1:
            raise ValueError("exact raw price policy required")
        sidecar["price_policy"] = tables["price_policies"][0]
        admissions = {r["source_receipt_id"]: r for r in tables["source_admissions"]}
        revisions = {r["source_receipt_id"]: r for r in tables["provider_observation_revisions"]}
        receipts = {r["source_receipt_id"]: r for r in tables["source_receipts"]}
        for capture in rows:
            receipt_id = capture["value"]["payload"]["source_receipt_id"]
            raw = receipts[receipt_id]
            revision = revisions.get(receipt_id, {})
            sidecar["receipt_metadata"][receipt_id] = {
                "provider_id": raw["provider_id"],
                "provider_account_ref": raw["provider_account_ref"],
                "admitted_at": admissions[receipt_id]["admitted_at"],
                "revision_number": revision.get("revision_number"),
                "invoice_import_id": None,
                "payload_sha256": raw["payload_sha256"],
            }
        sidecar["source_manifest_sha256"] = frozen.manifest["manifest_sha256"]
        # P4.3 lab binding is versioned separately from the unchanged P2 manifest/bundle.
        sidecar["descriptor_sha256"] = canonical_payload_sha256(
            {
                "schema": "meterproof.p43.lab-input.v1",
                "bundle_digest": bundle_digest,
                "source_manifest_sha256": frozen.manifest["manifest_sha256"],
                "raw_captures": rows,
            }
        )
    sidecar["sidecar_sha256"] = canonical_payload_sha256(sidecar)
    bounds = [
        {
            "topic": r["topic"],
            "partition": r["partition"],
            "start": r["offset"],
            "end": r["offset"] + 1,
        }
        for r in rows
    ]
    directory = ARTIFACTS / "flink-checkpoints" / "inputs" / execution
    directory.mkdir(parents=True)
    (directory / "sidecar.json").write_text(json.dumps(sidecar), encoding="utf8")
    (directory / "bounds.json").write_text(json.dumps(bounds), encoding="utf8")
    command(
        [
            "docker",
            "compose",
            "-f",
            COMPOSE,
            "--profile",
            "stream",
            "up",
            "-d",
            "flink-jobmanager",
            "flink-taskmanager",
        ]
    )
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        try:
            if request_json("http://localhost:8081/taskmanagers").get("taskmanagers"):
                break
        except OSError:
            pass
        time.sleep(2)
    else:
        raise RuntimeError("Flink readiness timeout")
    jar = ARTIFACTS / "flink-jars/p43-business/meterproof-flink-candidate-0.1.0.jar"
    command(["docker", "cp", str(jar), "meterproof-flink-jobmanager-1:/tmp/p43-candidate.jar"])
    prefix = "/opt/meterproof/checkpoints/inputs/" + execution
    output = command(
        [
            "docker",
            "exec",
            "meterproof-flink-jobmanager-1",
            "/opt/flink/bin/flink",
            "run",
            "-d",
            "-c",
            "io.meterproof.flink.CandidateJob",
            "/tmp/p43-candidate.jar",
            prefix + "/sidecar.json",
            prefix + "/bounds.json",
            "/opt/meterproof/checkpoints/candidate-evidence",
        ]
    )
    (ARTIFACTS / (execution + "-submit.log")).write_text(output)
    job = output.strip().split("JobID ")[-1]
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        status = request_json("http://localhost:8081/jobs/" + job)
        if status["state"] in {"FINISHED", "FAILED", "CANCELED"}:
            break
        time.sleep(2)
    else:
        request_json("http://localhost:8081/jobs/" + job + "?mode=cancel", method="PATCH")
        raise RuntimeError("job timeout; cancelled")
    for suffix in ["", "/checkpoints", "/exceptions"]:
        value = request_json("http://localhost:8081/jobs/" + job + suffix)
        (ARTIFACTS / (execution + "-" + (suffix.strip("/") or "job") + ".json")).write_text(
            json.dumps(value, indent=2)
        )
    print(json.dumps({"execution_id": execution, "job_id": job, "state": status["state"]}))
    if status["state"] != "FINISHED":
        raise RuntimeError("live candidate job failed; inspect saved exceptions")
    completion = json.loads(
        (
            ARTIFACTS / "flink-checkpoints/candidate-evidence" / execution / "completion.json"
        ).read_text()
    )
    checkpoints = json.loads((ARTIFACTS / (execution + "-checkpoints.json")).read_text())
    assert completion["checkpoint_id"] >= completion["covering_checkpoint_id"] > 0
    assert any(
        c.get("id") == completion["checkpoint_id"] and c.get("status") == "COMPLETED"
        for c in checkpoints["history"]
    )
    assert completion["job_id"] == job and completion["execution_id"] == execution
    with psycopg.connect(DSN) as db:
        sink = db.execute(
            "SELECT case_count,canonical_digest FROM meterproof_stream.sink_commit_receipts WHERE execution_id=%s AND commit_seq=%s",
            (execution, completion["sink_commit_seq"]),
        ).fetchone()
        assert sink == (1, completion["canonical_digest"])
        assert db.execute(
            "SELECT count(*) FROM meterproof_stream.stream_inbox WHERE execution_id=%s",
            (execution,),
        ).fetchone() == (2,)
    print("P43 bounded lifecycle/JDBC probe accepted (not full P4.3 acceptance)")


if __name__ == "__main__":
    main()
