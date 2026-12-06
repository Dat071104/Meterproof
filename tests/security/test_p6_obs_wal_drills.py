"""Bounded disposable WAL pressure drill and slot-invalidation refusal controls (F6/G7/SEC-13)."""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

import psycopg
import pytest

from tools.meterproof.p4_cdc import SlotLostError, check_cdc_resume

ROOT = Path(__file__).resolve().parents[2]
DRILL_COMPOSE = ROOT / "infra" / "compose" / "compose.p6-drill.yaml"
ALERT_THRESHOLD_BYTES = 16 * 1024 * 1024  # 16 MiB (< 32MB temporary slot limit)
MAX_WAL_GEN_BYTES = 128 * 1024 * 1024  # 128 MiB hard bound (G7)
MAX_ELAPSED_SECONDS = 120.0  # 120s hard bound (G7)
MIN_FREE_DISK_BYTES = 2 * 1024 * 1024 * 1024  # 2 GiB reserve (G7)

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.getenv("METERPROOF_DB_SMOKE") != "1", reason="local DB opt-in"),
]


def _wait_pg(dsn: str, timeout: float = 45.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with psycopg.connect(dsn, connect_timeout=2) as conn:
                conn.execute("SELECT 1")
            return
        except psycopg.Error:
            time.sleep(1.0)
    raise TimeoutError("disposable drill-postgres did not become ready")


def _slot_stats(conn: psycopg.Connection, slot_name: str) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT slot_name, active, wal_status, "
        "restart_lsn::text, confirmed_flush_lsn::text, "
        "CASE WHEN restart_lsn IS NULL THEN NULL "
        "ELSE pg_wal_lsn_diff(pg_current_wal_lsn(), restart_lsn)::bigint END AS retained_bytes "
        "FROM pg_replication_slots WHERE slot_name = %s",
        (slot_name,),
    ).fetchone()
    if row is None:
        return None
    return {
        "slot_name": row[0],
        "active": bool(row[1]),
        "wal_status": row[2],
        "restart_lsn": row[3],
        "confirmed_flush_lsn": row[4],
        "retained_bytes": row[5],
    }


def test_p6_bounded_wal_pressure_drill_and_slot_loss_refusal() -> None:
    free_bytes = shutil.disk_usage(ROOT).free
    assert free_bytes >= MIN_FREE_DISK_BYTES, f"insufficient free space: {free_bytes}"

    project = f"meterproof_p6_wal_{uuid4().hex[:8]}"
    port = "54340"
    env = {
        **os.environ,
        "METERPROOF_DRILL_POSTGRES_PORT": port,
        "METERPROOF_DRILL_MAX_SLOT_WAL_KEEP_SIZE": "32MB",
    }
    dsn = f"postgresql://meterproof_local:meterproof_local_only@127.0.0.1:{port}/meterproof"
    slot_name = "meterproof_p6_wal_drill_slot"

    try:
        up = subprocess.run(
            ["docker", "compose", "-p", project, "-f", str(DRILL_COMPOSE), "up", "-d", "--wait"],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        assert up.returncode == 0, up.stderr
        _wait_pg(dsn)

        with psycopg.connect(dsn, autocommit=True) as conn:
            wal_keep = conn.execute("SHOW max_slot_wal_keep_size").fetchone()
            assert wal_keep == ("32MB",), wal_keep
            conn.execute(
                "CREATE TABLE IF NOT EXISTS wal_drill_pad (id serial primary key, payload text)"
            )
            conn.execute("SELECT pg_create_logical_replication_slot(%s, 'pgoutput')", (slot_name,))
            conn.execute("CREATE PUBLICATION wal_drill_pub FOR TABLE wal_drill_pad")

            # Negative control: healthy consumer advancing slot keeps retained WAL below alert threshold
            for _ in range(3):
                conn.execute(
                    "INSERT INTO wal_drill_pad(payload) SELECT repeat('h', 512) FROM generate_series(1, 500)"
                )
                conn.execute(
                    "SELECT count(*) FROM pg_logical_slot_get_binary_changes(%s, NULL, NULL, 'proto_version', '1', 'publication_names', 'wal_drill_pub')",
                    (slot_name,),
                )
            conn.execute("CHECKPOINT")
            healthy = _slot_stats(conn, slot_name)
            assert healthy is not None
            assert healthy["retained_bytes"] is not None
            assert int(healthy["retained_bytes"]) < ALERT_THRESHOLD_BYTES

            # Fault injection: paused consumer -> bounded <= 1 MiB batches until > 16 MiB (cap 128 MiB / 120s)
            t0 = time.monotonic()
            generated_estimate = 0
            while True:
                assert shutil.disk_usage(ROOT).free >= MIN_FREE_DISK_BYTES
                assert time.monotonic() - t0 <= MAX_ELAPSED_SECONDS, "WAL drill exceeded 120s cap"
                assert generated_estimate <= MAX_WAL_GEN_BYTES, "WAL drill exceeded 128 MiB cap"
                # ~700 KiB WAL per batch (<= 1 MiB batch cap)
                conn.execute(
                    "INSERT INTO wal_drill_pad(payload) SELECT repeat('w', 900) FROM generate_series(1, 700)"
                )
                generated_estimate += 700 * 1024
                stats = _slot_stats(conn, slot_name)
                assert stats is not None and stats["retained_bytes"] is not None
                if int(stats["retained_bytes"]) > ALERT_THRESHOLD_BYTES:
                    break

            pressured = _slot_stats(conn, slot_name)
            assert pressured is not None
            assert int(pressured["retained_bytes"]) > ALERT_THRESHOLD_BYTES

            # Resumed catch-up & resolution: consume changes + CHECKPOINT drops retained WAL below threshold
            conn.execute(
                "SELECT count(*) FROM pg_logical_slot_get_binary_changes(%s, NULL, NULL, 'proto_version', '1', 'publication_names', 'wal_drill_pub')",
                (slot_name,),
            )
            conn.execute("CHECKPOINT")
            resolved = _slot_stats(conn, slot_name)
            assert resolved is not None and resolved["retained_bytes"] is not None
            assert int(resolved["retained_bytes"]) < ALERT_THRESHOLD_BYTES

            # Slot invalidation sub-drill within the same 128 MiB / 120s cap:
            # Push > 32MB while paused + CHECKPOINT to trigger wal_status = 'lost'
            while True:
                assert shutil.disk_usage(ROOT).free >= MIN_FREE_DISK_BYTES
                assert time.monotonic() - t0 <= MAX_ELAPSED_SECONDS
                assert generated_estimate <= MAX_WAL_GEN_BYTES
                conn.execute(
                    "INSERT INTO wal_drill_pad(payload) SELECT repeat('x', 900) FROM generate_series(1, 900)"
                )
                generated_estimate += 900 * 1024
                conn.execute("SELECT pg_switch_wal()")
                conn.execute("CHECKPOINT")
                inv = _slot_stats(conn, slot_name)
                assert inv is not None
                if inv["wal_status"] == "lost":
                    break

            with pytest.raises(SlotLostError):
                check_cdc_resume(
                    dsn,
                    slot_name=slot_name,
                    stored_offsets=[{"offset": {"lsn": "0/1000000"}}],
                )
    finally:
        subprocess.run(
            [
                "docker",
                "compose",
                "-p",
                project,
                "-f",
                str(DRILL_COMPOSE),
                "down",
                "-v",
                "--remove-orphans",
            ],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
