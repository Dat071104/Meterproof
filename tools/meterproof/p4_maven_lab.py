"""Pinned local Maven/JDBC lab runner; credentials remain process environment only."""

from __future__ import annotations

import argparse
import os
import secrets
import subprocess
from pathlib import Path

from tools.meterproof.p4_setup import ensure_p4_database_setup

IMAGE = "maven:3.10-eclipse-temurin-17@sha256:0362bf77ae7b21e3e0a0f4b211e85eb973e2cf9a680b2d36210e580336bb2255"
ARTIFACTS = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof/wave06")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--label", required=True)
    parser.add_argument("--test")
    args = parser.parse_args()
    if not args.label.replace("-", "").isalnum():
        raise ValueError("alphanumeric label required")
    os.environ["METERPROOF_SINK_PG_PASSWORD"] = secrets.token_hex(24)
    os.environ["METERPROOF_CDC_PG_PASSWORD"] = secrets.token_hex(24)
    os.environ["METERPROOF_SINK_PG_USER"] = "meterproof_stream_sink"
    os.environ["METERPROOF_SINK_JDBC_URL"] = "jdbc:postgresql://postgres:5432/meterproof"
    os.environ["METERPROOF_JDBC_SMOKE"] = "1"
    ensure_p4_database_setup(
        "postgresql://meterproof_local:meterproof_local_only@127.0.0.1:54329/meterproof",
        create_cdc_slot=False,
    )
    subprocess.run(
        ["docker", "stop", "meterproof-flink-taskmanager-1", "meterproof-flink-jobmanager-1"],
        check=True,
        capture_output=True,
        timeout=60,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    command = [
        "docker",
        "run",
        "--rm",
        "--memory=1g",
        "--memory-swap=1g",
        "--network",
        "meterproof_default",
    ]
    for name in (
        "METERPROOF_SINK_PG_PASSWORD",
        "METERPROOF_SINK_PG_USER",
        "METERPROOF_SINK_JDBC_URL",
        "METERPROOF_JDBC_SMOKE",
    ):
        command += ["-e", name]
    command += [
        "-v",
        str(Path.cwd()) + ":/workspace:ro",
        "-v",
        "D:/DATA_ENGINEER/METERPROOF/.meterproof/m2:/root/.m2",
        "-v",
        str(ARTIFACTS / "flink-jars") + ":/output",
        "-w",
        "/workspace/pipelines/flink_java",
        IMAGE,
        "mvn",
        "-B",
        "-o",
        "test",
        "package",
        "-Dflink.build.dir=/output/p43-business",
    ]
    if args.test:
        command.append("-Dtest=" + args.test)
    with (ARTIFACTS / (args.label + ".log")).open("w", encoding="utf-8") as log:
        result = subprocess.run(
            command,
            stdout=log,
            stderr=subprocess.STDOUT,
            check=False,
            timeout=180,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    (ARTIFACTS / (args.label + ".exit")).write_text(str(result.returncode))
    print(f"{args.label}: process exit {result.returncode}")
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
