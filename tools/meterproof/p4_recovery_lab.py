"""Bounded local P4.3 recovery probe; replays genuine SYNTHETIC CDC captures."""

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
from tools.meterproof.p4_candidate_lab import ARTIFACTS, COMPOSE, DSN, command
from tools.meterproof.p4_d11_verify import request_json
from tools.meterproof.p4_setup import ensure_p4_database_setup


def save(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, indent=2), encoding="utf-8")


def poll(check, description: str, seconds: float = 60):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(2)
    raise RuntimeError("bounded timeout: " + description)


def kafka_end(topic: str, partition: int) -> int:
    lines = command(
        [
            "docker",
            "exec",
            "meterproof-kafka-1",
            "/opt/kafka/bin/kafka-get-offsets.sh",
            "--bootstrap-server",
            "kafka:9092",
            "--topic",
            topic,
            "--time",
            "latest",
        ]
    ).splitlines()
    return next(
        int(line.rsplit(":", 1)[1]) for line in lines if line.startswith(f"{topic}:{partition}:")
    )


def produce(record: dict) -> None:
    # Producer is test replay transport only; no new receipt/attempt identity is manufactured.
    key = {
        "tenant_id": record["key"]["tenant_id"],
        **{k: v for k, v in record["key"].items() if k != "tenant_id"},
    }
    content = (
        json.dumps(key, separators=(",", ":"))
        + "|"
        + json.dumps(record["value"], separators=(",", ":"))
        + "\n"
    )
    args = [
        "docker",
        "exec",
        "-i",
        "meterproof-kafka-1",
        "/opt/kafka/bin/kafka-console-producer.sh",
        "--bootstrap-server",
        "kafka:9092",
        "--topic",
        record["topic"],
        "--property",
        "parse.key=true",
        "--property",
        "key.separator=|",
    ]
    result = subprocess.run(
        args,
        input=content,
        text=True,
        capture_output=True,
        check=False,
        timeout=30,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode:
        raise RuntimeError("test Kafka producer failed")


def main() -> None:
    os.environ["METERPROOF_SINK_PG_PASSWORD"] = secrets.token_hex(24)
    os.environ["METERPROOF_CDC_PG_PASSWORD"] = secrets.token_hex(24)
    os.environ["METERPROOF_FLINK_CHECKPOINTS_DIR"] = str(ARTIFACTS / "flink-checkpoints")
    ensure_p4_database_setup(DSN)
    captures = json.loads((ARTIFACTS / "p41-golden-captures.json").read_text())
    a, b = captures["snapshot_app"], captures["snapshot_provider"]
    # Produce with the original keys; determine their real destination partition after append.
    before = {r["topic"]: {p: kafka_end(r["topic"], p) for p in (0, 1)} for r in (a, b)}
    execution = "p43-crash-" + uuid4().hex[:12]
    base = ARTIFACTS / "flink-checkpoints/inputs/p43-live-56bce6ffe6fb/sidecar.json"
    sidecar = json.loads(base.read_text())
    sidecar["execution_id"] = execution
    directory = ARTIFACTS / "flink-checkpoints/inputs" / execution
    directory.mkdir(parents=True)
    bounds = []
    # A is published before submission, B only after completed C0.
    produce(a)
    apart = next(p for p in (0, 1) if kafka_end(a["topic"], p) > before[a["topic"]][p])
    # Original Kafka key partitioning remains stable on the unchanged topic topology.
    bpart = b["partition"]
    bounds = [
        {
            "topic": a["topic"],
            "partition": apart,
            "start": before[a["topic"]][apart],
            "end": before[a["topic"]][apart] + 1,
        },
        {
            "topic": b["topic"],
            "partition": bpart,
            "start": before[b["topic"]][bpart],
            "end": before[b["topic"]][bpart] + 1,
        },
    ]
    sidecar.pop("sidecar_sha256")
    sidecar["sidecar_sha256"] = canonical_payload_sha256(sidecar)
    save(directory / "sidecar.json", sidecar)
    save(directory / "bounds.json", bounds)
    os.environ["METERPROOF_P4_HOLD_EVENT"] = b["value"]["payload"]["source_event_id"]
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

    def ready():
        try:
            return request_json("http://localhost:8081/taskmanagers").get("taskmanagers")
        except OSError:
            return None

    poll(ready, "TaskManager readiness", 90)
    command(
        [
            "docker",
            "cp",
            str(ARTIFACTS / "flink-jars/p43-business/meterproof-flink-candidate-0.1.0.jar"),
            "meterproof-flink-jobmanager-1:/tmp/p43-recovery.jar",
        ]
    )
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
            "/tmp/p43-recovery.jar",
            prefix + "/sidecar.json",
            prefix + "/bounds.json",
            "/opt/meterproof/checkpoints/candidate-evidence",
        ]
    )
    job = output.strip().split("JobID ")[-1]
    artifact = ARTIFACTS / execution
    artifact.mkdir()
    save(artifact / "bindings.json", {"execution": execution, "job": job, "bounds": bounds})
    url = "http://localhost:8081/jobs/" + job
    evidence = ARTIFACTS / "flink-checkpoints/candidate-evidence" / execution
    try:

        def c0_ready():
            completed = request_json(url + "/checkpoints").get("latest", {}).get("completed")
            if not completed:
                return None
            snap = evidence / "snapshots" / f"checkpoint-{completed['id']}.json"
            if not snap.exists():
                return None
            state = json.loads(snap.read_text())
            return completed if state["raw_count"] == 1 and not state["finalized"] else None

        c0 = poll(c0_ready, "completed C0 after A")
        save(artifact / "C0.json", c0)
        produce(b)
        poll(lambda: (evidence / "COMMIT.json").is_file(), "durable E commit barrier")
        marker = json.loads((evidence / "COMMIT.json").read_text())
        save(artifact / "E-commit-marker.json", marker)
        assert (
            marker["offset"] == bounds[1]["start"]
            and marker["event_id"] == b["value"]["payload"]["source_event_id"]
        )
        checkpoints = request_json(url + "/checkpoints")
        save(artifact / "pre-kill-checkpoints.json", checkpoints)
        completed_ids = [c["id"] for c in checkpoints["history"] if c["status"] == "COMPLETED"]
        # Healthy timer checkpoints may complete while the external producer starts.
        # Select the last COMPLETED snapshot and prove it still excludes E.
        c0 = checkpoints["latest"]["completed"]
        snapshot = json.loads((evidence / "snapshots" / f"checkpoint-{c0['id']}.json").read_text())
        assert snapshot["raw_count"] == 1 and snapshot["finalized"] is False
        assert (
            snapshot["observed_progress"].get(
                f"{marker['topic']}:{marker['partition']}", bounds[1]["start"]
            )
            == bounds[1]["start"]
        )
        save(artifact / "C0.json", c0)
        save(artifact / "C0-progress.json", snapshot)
        assert max(completed_ids) == c0["id"]
        info = json.loads(command(["docker", "inspect", "meterproof-flink-taskmanager-1"]))[0]
        save(
            artifact / "taskmanager-before.json",
            {"Id": info["Id"], "State": info["State"], "Image": info["Config"]["Image"]},
        )
        command(["docker", "kill", "--signal", "KILL", "meterproof-flink-taskmanager-1"])
        save(
            artifact / "kill-state.json",
            json.loads(command(["docker", "inspect", "meterproof-flink-taskmanager-1"]))[0][
                "State"
            ],
        )
        command(["docker", "start", "meterproof-flink-taskmanager-1"])

        def terminal():
            state = request_json(url)["state"]
            return state if state in {"FINISHED", "FAILED", "CANCELED"} else None

        state = poll(terminal, "recovered terminal execution", 90)
        for suffix in ("", "/checkpoints", "/exceptions"):
            save(artifact / (suffix.strip("/") or "job"), request_json(url + suffix))
        if state != "FINISHED":
            raise RuntimeError("recovered job " + state)
        completion = json.loads((evidence / "completion.json").read_text())
        checkpoints = request_json(url + "/checkpoints")
        assert any(
            c["id"] == completion["checkpoint_id"] and c["status"] == "COMPLETED"
            for c in checkpoints["history"]
        )
        assert completion["checkpoint_id"] >= completion["covering_checkpoint_id"] > c0["id"]
        with psycopg.connect(DSN) as db:
            audits = db.execute(
                "SELECT read_attempt_id,disposition FROM meterproof_stream.raw_delivery_audit WHERE execution_id=%s AND topic=%s AND partition=%s AND kafka_offset=%s",
                (execution, marker["topic"], marker["partition"], marker["offset"]),
            ).fetchall()
            assert len({row[0] for row in audits}) >= 2, (
                "E coordinates not re-read after C0 restore"
            )
            assert db.execute(
                "SELECT count(*) FROM meterproof_stream.stream_inbox WHERE execution_id=%s",
                (execution,),
            ).fetchone() == (2,)
            candidate_row = db.execute(
                "SELECT facts FROM meterproof_stream.stream_candidates WHERE execution_id=%s",
                (execution,),
            ).fetchone()
            if candidate_row is None:
                raise RuntimeError("candidate row missing after recovery")
            facts = candidate_row[0]
            assert (
                facts["known_provider_spend_usd"] == "0.012000000000"
                and facts["billable_units"] == 1
            )
            save(artifact / "audit.json", audits)
        print("RECOVERY ACCEPTED", execution, job)
    finally:
        status = request_json(url)["state"]
        if status not in {"FINISHED", "FAILED", "CANCELED"}:
            request_json(url + "?mode=cancel", method="PATCH")
        for container, name in [
            ("meterproof-flink-jobmanager-1", "jm"),
            ("meterproof-flink-taskmanager-1", "tm"),
        ]:
            result = subprocess.run(
                ["docker", "logs", container, "--since", "5m"],
                capture_output=True,
                text=True,
                check=False,
                timeout=20,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            (artifact / (name + ".log")).write_text(result.stdout + result.stderr)


if __name__ == "__main__":
    main()
