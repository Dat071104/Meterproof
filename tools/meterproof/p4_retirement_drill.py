"""Diagnostic v1 descriptor for the isolated raw slot-loss drill, never business acceptance."""

from __future__ import annotations

import hashlib
import re
import subprocess
from pathlib import Path
from typing import Any

import psycopg

from core.comparator import canonical_sha256
from tools.meterproof.p4_handshake import seal_descriptor
from tools.meterproof.p4_identities import capture_kafka_offset_bounds


def scratch_descriptor(
    database_url: str,
    compose_file: str | Path,
    *,
    connector: str,
    topic: str,
    stored_offsets: list[dict[str, Any]],
) -> dict[str, Any]:
    with psycopg.connect(database_url) as db:
        position = db.execute(
            "SELECT pg_current_snapshot()::text,pg_current_wal_lsn()::text"
        ).fetchone()
        if position is None:
            raise ValueError("scratch database snapshot unavailable")
        snapshot, lsn = position
    bounds = capture_kafka_offset_bounds(compose_file, [topic])
    population = {
        "database": database_url.rsplit("/", 1)[-1],
        "connector": connector,
        "snapshot": snapshot,
        "lsn": lsn,
        "stored_offsets": stored_offsets,
    }
    fingerprint = canonical_sha256(population)
    jar = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof/wave06/fix1-final-jar/final.jar")
    code = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    topic_description = subprocess.check_output(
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
        ],
        text=True,
        timeout=30,
    )
    topic_id = re.search(r"TopicId:\s*(\S+)", topic_description)
    if topic_id is None:
        raise ValueError("scratch broker topic identity unavailable")
    return seal_descriptor(
        {
            "schema": "meterproof.p4.input.v1",
            "source_manifest_sha256": fingerprint,
            "bundle_digest": fingerprint,
            "tenant_id": "scratch-transport-only",
            "origin": "SYNTHETIC",
            "case_ids": ["SCRATCH-TRANSPORT-ONLY"],
            "policy_sha256": fingerprint,
            "flink_code_sha": code,
            "jar_sha256": hashlib.sha256(jar.read_bytes()).hexdigest(),
            "metadata_sha256": fingerprint,
            "postgres_snapshot": snapshot,
            "postgres_lsn": lsn,
            "cdc_handoff": {
                "connector": connector,
                "identity_sha256": fingerprint,
                "capture_provenance": ["r"],
            },
            "offsets": [
                {"topic": t, "partition": p, "start": start, "end": end}
                for (t, p), (start, end) in sorted(bounds.items())
            ],
            "topics": [{"topic": topic, "topic_id": topic_id[1], "partitions": [0]}],
        }
    )
