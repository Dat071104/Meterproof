"""Read Connect's retained offset namespace when connector configuration is absent.

REST404 proves only absent configuration. Scan the internal compacted offset
topic through captured broker endpoints; a partial/unavailable scan is an error.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any


def read_internal_connect_offsets(connector_name: str) -> list[dict[str, Any]]:
    from tools.meterproof.p4_cdc import consume_topic_records
    from tools.meterproof.p4_identities import capture_kafka_offset_bounds

    compose = Path(__file__).resolve().parents[2] / "infra/compose/compose.yaml"
    topic = "meterproof_connect_offsets"
    try:
        bounds = capture_kafka_offset_bounds(compose, [topic])
        if not bounds:
            raise ValueError("Connect offset topic topology unavailable")
        records = (
            consume_topic_records(compose, topic, timeout_ms=5000)
            if any(end > start for start, end in bounds.values())
            else []
        )
        progress: dict[tuple[str, int], int] = {}
        latest: dict[str, dict[str, Any] | None] = {}
        for row in records:
            coordinate = (row["topic"], row["partition"])
            progress[coordinate] = max(progress.get(coordinate, -1), row["offset"] + 1)
            key = row["key"]
            if not isinstance(key, list) or len(key) != 2 or not isinstance(key[0], str):
                raise ValueError("unknown Connect offset key encoding; cannot prove namespace")
            if key[0] != connector_name:
                continue
            stable = json.dumps(key, sort_keys=True, separators=(",", ":"))
            if row["tombstone"]:
                latest[stable] = None
            else:
                if not isinstance(key[1], dict) or not isinstance(row["value"], dict):
                    raise ValueError("malformed Connect offset namespace")
                latest[stable] = {"partition": key[1], "offset": row["value"]}
        for coordinate, (start, end) in bounds.items():
            if end > start and progress.get(coordinate, -1) < end:
                raise ValueError(
                    "incomplete Connect offset-topic scan; cannot prove fresh namespace"
                )
        return [row for row in latest.values() if row is not None]
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError) as error:
        raise RuntimeError("cannot prove retained Connect offset namespace") from error
