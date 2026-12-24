"""Execute one sealed P4 descriptor and compare actual SQL/JDBC exports after preflight."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import time
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row

from core.comparator import canonical_sha256
from core.replay.isolated import replay_bundle
from core.replay.sealed_bundle import verify_bundle
from tools.meterproof.p4_candidate_lab import COMPOSE, command
from tools.meterproof.p4_candidate_lab import DSN as DEFAULT_DSN

DSN = os.environ.get("METERPROOF_P5_DATABASE_URL", DEFAULT_DSN)
CONNECTOR = os.environ.get("METERPROOF_P5_CONNECTOR", "meterproof-wave07-connector")
SLOT = os.environ.get("METERPROOF_P5_SLOT", "meterproof_outbox_slot")

ARTIFACTS = Path(
    os.environ.get("METERPROOF_P5_ARTIFACTS", "D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07")
)
from tools.meterproof.p4_d11_verify import request_json
from tools.meterproof.p4_handshake import (
    reconcile_identities,
    validate_topology,
    verify_descriptor,
)
from tools.meterproof.p4_setup import ensure_p4_database_setup
from tools.meterproof.p4_wave_lab import live_topology, write
from tools.meterproof.p5_proof import compare_p5_completed


def run_one(
    directory: Path,
    *,
    batch: dict | None = None,
    crash: bool = False,
    order: str = "",
    terminal_fault: str = "",
    jar_path: Path | None = None,
    artifact_root: Path | None = None,
    dsn: str | None = None,
    connector_name: str | None = None,
    slot_name: str | None = None,
) -> dict:
    root = artifact_root or Path(os.environ.get("METERPROOF_P5_ARTIFACTS", str(ARTIFACTS)))
    db_dsn = dsn or os.environ.get("METERPROOF_P5_DATABASE_URL", DSN)
    connector = connector_name or os.environ.get("METERPROOF_P5_CONNECTOR", CONNECTOR)
    slot = slot_name or os.environ.get("METERPROOF_P5_SLOT", SLOT)
    descriptor = json.loads((directory / "descriptor.json").read_text())
    verify_descriptor(descriptor)
    verified = verify_bundle(directory / "sealed")
    bundle = json.loads(verified["bundle.json"])
    if bundle["bundle_digest"] != descriptor["bundle_digest"]:
        raise ValueError("sealed bundle binding differs")
    snapshot = json.loads(verified["snapshot.json"])
    source = snapshot["source_manifest"]
    if source["manifest_sha256"] != descriptor["source_manifest_sha256"]:
        raise ValueError("sealed manifest differs")
    if (
        source["app_source_cut"]["postgres_snapshot_cut"] != descriptor["postgres_snapshot"]
        or source["app_source_cut"]["postgres_lsn"] != descriptor["postgres_lsn"]
    ):
        raise ValueError("snapshot/LSN binding differs")
    captures = json.loads((directory / "captures.json").read_text())
    from tools.meterproof.p4_identities import validate_transport_and_receipt

    expected = [
        (
            r["tenant_id"],
            r["source_kind"],
            r["source_event_id"],
            r["source_receipt_id"],
            r["payload_sha256"],
        )
        for r in snapshot["tables"]["source_receipts"]
    ]
    deliveries = []
    for capture in captures:
        valid = validate_transport_and_receipt(capture["value"])
        payload = valid["payload"]
        vector = next(
            (
                v
                for v in descriptor["offsets"]
                if v["topic"] == capture["topic"] and v["partition"] == capture["partition"]
            ),
            None,
        )
        if vector is None or not vector["start"] <= capture["offset"] < vector["end"]:
            raise ValueError("capture outside declared vector")
        deliveries.append(
            {
                "identity": (
                    payload["tenant_id"],
                    payload["source_kind"],
                    payload["source_event_id"],
                    payload["source_receipt_id"],
                    valid["source_identity"]["payload_sha256"],
                ),
                "topic": capture["topic"],
                "partition": capture["partition"],
                "offset": capture["offset"],
            }
        )
    reconciled = reconcile_identities(expected, deliveries, tenant_id=descriptor["tenant_id"])
    if reconciled["identity_sha256"] != descriptor["cdc_handoff"]["identity_sha256"]:
        raise ValueError("CDC handoff identity binding differs")
    metadata = json.loads((directory / "metadata.json").read_text())
    if canonical_sha256(metadata["price_policy"]) != descriptor["policy_sha256"]:
        raise ValueError("policy binding differs")
    if (
        metadata["candidate_receipt_ids"] != source["candidate_receipt_ids"]
        or metadata["candidate_source_exclusions"] != source["candidate_source_exclusions"]
        or metadata.get("external_provider_scope") != source["external_provider_scope"]
    ):
        raise ValueError("case/exclusion scope differs from sealed manifest")
    if (
        metadata["as_known_at"] != source["as_known_at"]
        or metadata["billing_period"] != source["billing_period"]
    ):
        raise ValueError("knowledge/period scope differs")
    if metadata["price_policy"] != snapshot["tables"]["price_policies"][0]:
        raise ValueError("raw policy differs from sealed snapshot")
    admissions = {r["source_receipt_id"]: r for r in snapshot["tables"]["source_admissions"]}
    revisions = {
        r["source_receipt_id"]: r for r in snapshot["tables"]["provider_observation_revisions"]
    }
    events = {r["payload"]["source_receipt_id"]: r for r in snapshot["tables"]["outbox_events"]}
    receipt_ids = {r["source_receipt_id"] for r in snapshot["tables"]["source_receipts"]}
    if set(metadata["receipt_metadata"]) != receipt_ids:
        raise ValueError("raw metadata population differs")
    for r in snapshot["tables"]["source_receipts"]:
        rid = r["source_receipt_id"]
        m = metadata["receipt_metadata"][rid]
        expected_meta = {
            "provider_id": r["provider_id"],
            "provider_account_ref": r["provider_account_ref"],
            "admitted_at": admissions[rid]["admitted_at"],
            "revision_number": revisions.get(rid, {}).get("revision_number"),
            "invoice_import_id": events[rid]["invoice_import_id"],
            "payload_sha256": r["payload_sha256"],
        }
        if m != expected_meta:
            raise ValueError("raw receipt metadata differs from sealed source")
    imports = {r["invoice_import_id"]: r for r in snapshot["tables"]["invoice_imports"]}
    if set(metadata["invoice_imports"]) != set(imports):
        raise ValueError("invoice import scope differs")
    for iid, raw_import in imports.items():
        current = metadata["invoice_imports"][iid]
        event_ids = sorted(
            r["source_event_id"]
            for r in snapshot["tables"]["outbox_events"]
            if r["invoice_import_id"] == iid
        )
        if (
            current["export_sha256"] != raw_import["export_sha256"]
            or current["expected_source_event_ids"] != event_ids
        ):
            raise ValueError("whole-import source closure differs")
        if (
            raw_import["coverage_evidence"]["evidence_state"] != "COMPLETE"
            or current["coverage_evidence"]["status"] != "COMPLETE"
        ):
            raise ValueError("invoice coverage not closed")
    if canonical_sha256(metadata) != descriptor["metadata_sha256"]:
        raise ValueError("raw metadata binding differs")
    jar = jar_path or root / "flink-jars/p43-business/meterproof-flink-candidate-0.1.0.jar"
    if hashlib.sha256(jar.read_bytes()).hexdigest() != descriptor["jar_sha256"]:
        raise ValueError("JAR binding differs before execution")
    topology = live_topology([r["topic"] for r in descriptor["topics"]])
    validate_topology(descriptor, topology)
    if batch is None:
        batch = replay_bundle(directory / "sealed", Path.cwd(), db_dsn, directory / "sql-replay")
        write(directory / "batch.json", batch)
    os.environ["METERPROOF_SINK_PG_PASSWORD"] = secrets.token_hex(24)
    os.environ["METERPROOF_CDC_PG_PASSWORD"] = secrets.token_hex(24)
    os.environ["METERPROOF_FLINK_CHECKPOINTS_DIR"] = str(root / "flink-checkpoints")
    captures = json.loads((directory / "captures.json").read_text())
    held = next((r for r in captures if r["value"]["payload"]["source_kind"] == "PROVIDER"), None)
    if crash and held is None:
        raise ValueError("the provider commit-barrier drill requires a provider event")
    os.environ["METERPROOF_P4_HOLD_EVENT"] = (
        held["value"]["payload"]["source_event_id"] if crash and held else ""
    )
    os.environ["METERPROOF_P4_CONSUME_ORDER"] = order
    os.environ["METERPROOF_P4_TERMINAL_FAULT"] = terminal_fault
    ensure_p4_database_setup(db_dsn, connector_name=connector, slot_name=slot)
    execution = "p44-run-" + uuid4().hex[:12]
    inputs = root / "flink-checkpoints/inputs" / execution
    inputs.mkdir(parents=True)
    sidecar = {
        **metadata,
        "execution_id": execution,
        "descriptor_sha256": descriptor["descriptor_sha256"],
    }
    sidecar["sidecar_sha256"] = canonical_sha256(sidecar)
    write(inputs / "sidecar.json", sidecar)
    write(inputs / "bounds.json", descriptor["offsets"])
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
        raise RuntimeError("TaskManager readiness timeout")
    command(["docker", "cp", str(jar), "meterproof-flink-jobmanager-1:/tmp/p44.jar"])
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
            "/tmp/p44.jar",
            prefix + "/sidecar.json",
            prefix + "/bounds.json",
            "/opt/meterproof/checkpoints/candidate-evidence",
        ]
    )
    job = output.strip().split("JobID ")[-1]
    run = directory / execution
    run.mkdir()
    (run / "submit.log").write_text(output)
    url = "http://localhost:8081/jobs/" + job
    if crash:
        evidence = root / "flink-checkpoints/candidate-evidence" / execution
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            if (evidence / "COMMIT.json").is_file():
                break
            time.sleep(1)
        else:
            request_json(url + "?mode=cancel", method="PATCH")
            raise RuntimeError("test E commit barrier missing")
        marker = json.loads((evidence / "COMMIT.json").read_text())
        write(run / "E-commit.json", marker)
        before = request_json(url + "/checkpoints")
        write(run / "pre-kill-checkpoints.json", before)
        c0 = before["latest"]["completed"]
        snapshot = json.loads((evidence / "snapshots" / f"checkpoint-{c0['id']}.json").read_text())
        write(run / "C0.json", c0)
        write(run / "C0-progress.json", snapshot)
        require_progress = snapshot["observed_progress"].get(
            f"{marker['topic']}:{marker['partition']}", marker["offset"]
        )
        if require_progress > marker["offset"] or snapshot["finalized"]:
            request_json(url + "?mode=cancel", method="PATCH")
            raise RuntimeError("C0 covers distinguished E; invalid crash window")
        info = json.loads(command(["docker", "inspect", "meterproof-flink-taskmanager-1"]))[0]
        write(
            run / "taskmanager.json",
            {"Id": info["Id"], "State": info["State"], "Image": info["Config"]["Image"]},
        )
        command(["docker", "kill", "--signal", "KILL", "meterproof-flink-taskmanager-1"])
        write(
            run / "kill-state.json",
            json.loads(command(["docker", "inspect", "meterproof-flink-taskmanager-1"]))[0][
                "State"
            ],
        )
        command(["docker", "start", "meterproof-flink-taskmanager-1"])
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        status = request_json(url)
        if status["state"] in {"FINISHED", "FAILED", "CANCELED"}:
            break
        time.sleep(2)
    else:
        request_json(url + "?mode=cancel", method="PATCH")
        raise RuntimeError("execution timeout; cancelled")
    for container, label in (
        ("meterproof-flink-jobmanager-1", "jobmanager"),
        ("meterproof-flink-taskmanager-1", "taskmanager"),
    ):
        import subprocess

        logs = subprocess.run(
            ["docker", "logs", container, "--since", "5m"],
            capture_output=True,
            text=True,
            check=False,
            timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        (run / (label + ".log")).write_text(logs.stdout + logs.stderr)
    for suffix in ("", "/checkpoints", "/exceptions"):
        write(run / ((suffix.strip("/") or "job") + ".json"), request_json(url + suffix))
    if status["state"] != "FINISHED":
        raise RuntimeError("candidate failed; see " + str(run / "exceptions.json"))
    completion = json.loads(
        (root / "flink-checkpoints/candidate-evidence" / execution / "completion.json").read_text()
    )
    write(run / "completion.json", completion)
    with psycopg.connect(db_dsn, row_factory=dict_row) as db:
        sink = db.execute(
            "SELECT * FROM meterproof_stream.sink_commit_receipts WHERE execution_id=%s AND commit_seq=%s",
            (execution, completion["sink_commit_seq"]),
        ).fetchone()
        if sink is None:
            raise ValueError("sink receipt missing")
        sink = {k: v for k, v in sink.items() if k != "committed_at"}
        actual = db.execute(
            "SELECT case_id,origin,facts FROM meterproof_stream.stream_candidates WHERE execution_id=%s ORDER BY case_id",
            (execution,),
        ).fetchall()
        if canonical_sha256(actual) != sink["canonical_digest"]:
            raise ValueError("persisted sink export digest differs")
        if crash:
            rereads = db.execute(
                "SELECT read_attempt_id,disposition FROM meterproof_stream.raw_delivery_audit WHERE execution_id=%s AND topic=%s AND partition=%s AND kafka_offset=%s",
                (execution, marker["topic"], marker["partition"], marker["offset"]),
            ).fetchall()
            if len({r["read_attempt_id"] for r in rereads}) < 2:
                raise ValueError("distinguished E not re-read after checkpoint recovery")
            write(run / "reread-audit.json", rereads)
            write(run / "restored-checkpoints.json", request_json(url + "/checkpoints"))
        write(run / "sink.json", sink)
        write(run / "sink-candidates.json", actual)
    result = compare_p5_completed(
        descriptor, batch, completion, status, request_json(url + "/checkpoints"), sink
    )
    write(
        run / "comparison.json",
        {
            "comparison_status": result[0],
            "differing_keys": result[1],
            "descriptor_sha256": descriptor["descriptor_sha256"],
        },
    )
    print("P44 COMPARISON", execution, result, flush=True)
    return {
        "execution_id": execution,
        "job_id": job,
        "comparison": result,
        "digest": completion["canonical_digest"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--crash", action="store_true")
    parser.add_argument("--order", default="")
    args = parser.parse_args()
    if not 1 <= args.runs <= 3:
        raise ValueError("bounded runs1..3 only")
    results = []
    batch = None
    for _ in range(args.runs):
        results.append(run_one(args.directory, batch=batch, crash=args.crash, order=args.order))
        batch = json.loads((args.directory / "batch.json").read_text())
    if len({r["digest"] for r in results}) != 1:
        raise ValueError("fresh execution digests differ")
    write(args.directory / "run-summary.json", results)


if __name__ == "__main__":
    main()
