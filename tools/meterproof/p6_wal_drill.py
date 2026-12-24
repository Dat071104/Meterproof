"""Bounded disposable WAL pressure drill, Docker disk/LSN accounting, and fresh-cut recovery (G7/F03)."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import psycopg
from psycopg import sql

from tools.meterproof.p4_cdc import SlotLostError
from tools.meterproof.p6_wal_budget import DiskReservation
from tools.meterproof.p6_wal_deadline import connect_deadline, remaining_seconds

ROOT = Path(__file__).resolve().parents[2]
DRILL_COMPOSE = ROOT / "infra" / "compose" / "compose.p6-drill.yaml"
DRILL_POSTGRES_IMAGE = (
    "postgres:18.7@sha256:eb63372c1e05c755f55fa30cbd07aecc443676fc6c0fa90b9002d01537841e1a"
)
ALERT_THRESHOLD_BYTES = 16 * 1024 * 1024  # 16 MiB (< 32MB temporary slot limit)
MAX_WAL_GEN_BYTES = 128 * 1024 * 1024  # 128 MiB hard bound (G7)
DRILL_BATCH_ROWS = 225
MAX_DRILL_ROWS = 100_000
MAX_BATCH_WAL_BYTES = 1024 * 1024  # <= 1 MiB per injection batch (G7)
MAX_CHECKPOINT_WAL_BYTES = 256 * 1024  # empirical reservation, NOT an enforced worst-case bound
MAX_ELAPSED_SECONDS = 120.0  # 120s hard bound (G7)
MIN_FREE_DISK_BYTES = 2 * 1024 * 1024 * 1024  # 2 GiB reserve (G7)
STATEMENT_TIMEOUT_MS = 15000
MIN_OP_TIME_HEADROOM_SECONDS = 0.05


class WalBudgetRefusalError(RuntimeError):
    """Raised when pre-operation admission refuses work that would exceed WAL, time, or disk budgets."""


class RecoveryReconciliationError(RuntimeError):
    """Raised when fresh-cut snapshot/slot recovery is incomplete or receives zero post-cut rows."""


def _row_digest(row_id: int, data: str) -> str:
    return hashlib.sha256(f"{row_id}:{data}".encode()).hexdigest()


def _read_cstring(buf: bytes, pos: int) -> tuple[str, int]:
    end = buf.index(0, pos)
    return buf[pos:end].decode("utf-8"), end + 1


def decode_pgoutput_inserts(frames: Sequence[bytes]) -> list[dict[str, Any]]:
    """Decode pgoutput v1 binary Relation ('R') + Insert ('I') frames for wal_pad rows."""
    relations: dict[int, tuple[str, list[str]]] = {}
    inserts: list[dict[str, Any]] = []
    for raw in frames:
        if not raw:
            continue
        msg_type = chr(raw[0])
        if msg_type == "R":
            rel_id = int.from_bytes(raw[1:5], "big", signed=False)
            _ns, pos = _read_cstring(raw, 5)
            rel_name, pos = _read_cstring(raw, pos)
            pos += 1  # replica identity
            ncols = int.from_bytes(raw[pos : pos + 2], "big", signed=False)
            pos += 2
            cols: list[str] = []
            for _ in range(ncols):
                pos += 1  # flags
                col_name, pos = _read_cstring(raw, pos)
                pos += 8  # type oid + type mod
                cols.append(col_name)
            relations[rel_id] = (rel_name, cols)
        elif msg_type == "I":
            rel_id = int.from_bytes(raw[1:5], "big", signed=False)
            if raw[5:6] != b"N":
                continue
            pos = 6
            ncols = int.from_bytes(raw[pos : pos + 2], "big", signed=False)
            pos += 2
            rel_name, cols = relations.get(rel_id, ("wal_pad", [f"c{i}" for i in range(ncols)]))
            values: dict[str, str | None] = {}
            for idx in range(ncols):
                kind = chr(raw[pos])
                pos += 1
                col_name = cols[idx] if idx < len(cols) else f"c{idx}"
                if kind in ("n", "u"):
                    values[col_name] = None
                elif kind == "t":
                    length = int.from_bytes(raw[pos : pos + 4], "big", signed=False)
                    pos += 4
                    values[col_name] = raw[pos : pos + length].decode("utf-8")
                    pos += length
                elif kind == "b":
                    length = int.from_bytes(raw[pos : pos + 4], "big", signed=False)
                    pos += 4
                    values[col_name] = raw[pos : pos + length].hex()
                    pos += length
            if rel_name in ("wal_pad", "") and "id" in values and "data" in values:
                row_id_str = values["id"]
                row_data = values["data"]
                if row_id_str is not None and row_data is not None:
                    row_id = int(row_id_str)
                    inserts.append({"id": row_id, "data_sha256": _row_digest(row_id, row_data)})
    return inserts


def reconcile_fresh_cut_recovery(
    *,
    snapshot_rows: dict[int, str],
    post_cut_decoded_rows: Sequence[dict[str, Any]],
    expected_source_rows: dict[int, str],
    expected_post_cut_rows: dict[int, str],
) -> dict[str, Any]:
    """Verify exported-snapshot + post-cut slot inserts equal the full source population."""
    if not post_cut_decoded_rows:
        raise RecoveryReconciliationError(
            "fresh-cut recovery received zero decoded post-cut messages"
        )
    post_cut_map = {int(r["id"]): str(r["data_sha256"]) for r in post_cut_decoded_rows}
    missing_post = sorted(set(expected_post_cut_rows) - set(post_cut_map))
    if missing_post:
        raise RecoveryReconciliationError(
            f"missing post-cut rows from fresh slot: {missing_post[:10]}"
        )
    mismatched_post = sorted(
        k for k, v in expected_post_cut_rows.items() if post_cut_map.get(k) != v
    )
    if mismatched_post:
        raise RecoveryReconciliationError(
            f"mismatched post-cut row hashes from fresh slot: {mismatched_post[:10]}"
        )
    recovered = {**snapshot_rows, **post_cut_map}
    missing_src = sorted(set(expected_source_rows) - set(recovered))
    if missing_src:
        raise RecoveryReconciliationError(
            f"recovered population missing source rows: {missing_src[:10]}"
        )
    extra_src = sorted(set(recovered) - set(expected_source_rows))
    if extra_src:
        raise RecoveryReconciliationError(
            f"recovered population has unexpected extra rows: {extra_src[:10]}"
        )
    mismatched_src = sorted(k for k, v in expected_source_rows.items() if recovered.get(k) != v)
    if mismatched_src:
        raise RecoveryReconciliationError(
            f"recovered population hash mismatch: {mismatched_src[:10]}"
        )
    pop_hash = hashlib.sha256(
        "\n".join(f"{k}:{recovered[k]}" for k in sorted(recovered)).encode("utf-8")
    ).hexdigest()
    return {
        "snapshot_row_count": len(snapshot_rows),
        "post_cut_arrived_count": len(post_cut_map),
        "recovered_total_rows": len(recovered),
        "recovered_population_sha256": pop_hash,
    }


def fpw_insert_wal_bound(
    *, rows: int, payload_bytes: int, block_size: int, fpw_generations: int = 3
) -> int:
    """Bound this isolated append-only serial/PK fixture, including FPW generations.

    Heap tuples reserve 128 bytes beyond payload and 128 bytes per page. A
    <=100k-row ascending int PK needs at most 3 B-tree levels; reserve 16 pages
    for boundary leaves, parent changes and splits, plus 5 sequence/FSM/VM pages.
    Default to three full images per touched page for the observed overlapping
    checkpoint case. The isolated drill may reserve two only after verifying
    automatic checkpoints/vacuum are disabled. Record overhead is 256 bytes per
    row plus 64 KiB per transaction. This is not a bound for an arbitrary DB.
    """
    if rows <= 0 or payload_bytes < 0 or block_size <= 128 or fpw_generations < 2:
        raise ValueError("invalid controlled insert dimensions")
    heap_pages = (rows * (payload_bytes + 128) + block_size - 129) // (block_size - 128)
    touched_pages = heap_pages + 16 + 5
    return touched_pages * block_size * fpw_generations + rows * (payload_bytes + 256) + 64 * 1024


def reserve_insert_batch(
    *,
    rows: int,
    payload_bytes: int,
    block_size: int,
    max_batch_wal_bytes: int,
    isolated_checkpoint_schedule: bool = False,
) -> int:
    reservation = fpw_insert_wal_bound(
        rows=rows,
        payload_bytes=payload_bytes,
        block_size=block_size,
        fpw_generations=2 if isolated_checkpoint_schedule else 3,
    )
    if reservation > max_batch_wal_bytes:
        raise WalBudgetRefusalError(
            f"refusing insert BEFORE execution: FPW reservation={reservation} "
            f"> per-batch cap={max_batch_wal_bytes}"
        )
    return reservation


def _database_disk_free_bytes(conn: psycopg.Connection[Any]) -> int:
    # Server-local df avoids starting two Docker CLI processes per admission/
    # sample. The TEMP table produces no WAL; every measurement is still fresh.
    conn.execute("DELETE FROM pg_temp.wal_drill_disk_free")
    conn.execute(
        "COPY pg_temp.wal_drill_disk_free FROM PROGRAM "
        "'df -B1 --output=avail /var/lib/postgresql | tail -n 1'"
    )
    row = conn.execute("SELECT available FROM pg_temp.wal_drill_disk_free").fetchone()
    assert row is not None
    return int(row[0])


def check_operation_admission(
    *,
    operation: str,
    worst_case_wal_bytes: int,
    current_wal_bytes: int,
    max_wal_gen_bytes: int,
    elapsed_seconds: float,
    max_elapsed_seconds: float,
    docker_free_bytes: int,
    host_free_bytes: int,
    min_free_disk_bytes: int,
    max_statement_timeout_ms: int = STATEMENT_TIMEOUT_MS,
    min_time_headroom_s: float = MIN_OP_TIME_HEADROOM_SECONDS,
) -> int:
    """Verify remaining WAL, time, and disk headroom before an operation; return bounded timeout ms."""
    remaining_wal = max_wal_gen_bytes - current_wal_bytes
    if worst_case_wal_bytes > remaining_wal:
        raise WalBudgetRefusalError(
            f"refusing {operation}: worst_case_wal_bytes={worst_case_wal_bytes} > "
            f"remaining_wal_bytes={remaining_wal} (current={current_wal_bytes}, max={max_wal_gen_bytes})"
        )
    remaining_seconds = max_elapsed_seconds - elapsed_seconds
    if remaining_seconds <= min_time_headroom_s:
        raise WalBudgetRefusalError(
            f"refusing {operation}: remaining_seconds={remaining_seconds:.3f} <= "
            f"min_time_headroom_s={min_time_headroom_s}"
        )
    if docker_free_bytes - worst_case_wal_bytes < min_free_disk_bytes:
        raise WalBudgetRefusalError(
            f"refusing {operation}: docker_free_bytes={docker_free_bytes} minus "
            f"worst_case_wal_bytes={worst_case_wal_bytes} < reserve={min_free_disk_bytes}"
        )
    if host_free_bytes - worst_case_wal_bytes < min_free_disk_bytes:
        raise WalBudgetRefusalError(
            f"refusing {operation}: host_free_bytes={host_free_bytes} minus "
            f"worst_case_wal_bytes={worst_case_wal_bytes} < reserve={min_free_disk_bytes}"
        )
    return max(1, min(max_statement_timeout_ms, int(remaining_seconds * 1000)))


def _docker_cmd(
    args: list[str], *, timeout: float = 60, deadline: float | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout if deadline is None else min(timeout, remaining_seconds(deadline)),
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def _parse_df_avail_bytes(stdout: str) -> int:
    for line in stdout.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 4 and parts[3].isdigit():
            return int(parts[3])
    raise RuntimeError(f"unable to parse df -B1 output: {stdout!r}")


def docker_disk_free_bytes(*, container_name: str | None = None) -> int:
    """Measure available bytes on Docker's Linux storage disk (not just host checkout)."""
    if container_name is not None:
        proc = _docker_cmd(
            ["docker", "exec", container_name, "df", "-B1", "/var/lib/postgresql"], timeout=15
        )
    else:
        proc = _docker_cmd(
            ["docker", "run", "--rm", "--entrypoint", "df", DRILL_POSTGRES_IMAGE, "-B1", "/"],
            timeout=30,
        )
    if proc.returncode != 0:
        raise RuntimeError(f"Docker disk check failed ({proc.returncode}): {proc.stderr}")
    return _parse_df_avail_bytes(proc.stdout)


def snapshot_unrelated_resources(*, deadline: float | None = None) -> dict[str, str]:
    """Capture status of non-meterproof Docker containers (such as dataforge-postgres)."""
    proc = _docker_cmd(
        ["docker", "ps", "-a", "--format", "{{.Names}}\t{{.ID}}\t{{.State}}\t{{.Status}}"],
        timeout=15,
        deadline=deadline,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"docker ps failed ({proc.returncode}): {proc.stderr}")
    snap: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        name, cid, state = parts[0], parts[1], parts[2]
        if "meterproof" in name.lower():
            continue
        snap[name] = f"{cid}:{state}"
    return snap


def wait_pg_ready(dsn: str, *, deadline: float) -> None:
    with connect_deadline(dsn, deadline=deadline) as conn:
        conn.execute("SELECT 1")


def slot_stats(conn: psycopg.Connection[Any], slot_name: str) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT slot_name, active, wal_status, "
        "restart_lsn::text, confirmed_flush_lsn::text, "
        "CASE WHEN restart_lsn IS NULL THEN NULL "
        "ELSE pg_wal_lsn_diff(pg_current_wal_lsn(), restart_lsn)::bigint END AS retained_bytes, "
        "pg_current_wal_lsn()::text AS current_lsn "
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
        "retained_bytes": int(row[5]) if row[5] is not None else None,
        "current_lsn": row[6],
    }


def run_bounded_wal_drill(
    *,
    out_dir: Path,
    port: str = "54340",
    slot_name: str = "meterproof_obs_wal_slot",
    run_alembic: bool = False,
    max_wal_gen_bytes: int = MAX_WAL_GEN_BYTES,
    max_batch_wal_bytes: int = MAX_BATCH_WAL_BYTES,
    max_elapsed_seconds: float = MAX_ELAPSED_SECONDS,
    min_free_disk_bytes: int = MIN_FREE_DISK_BYTES,
    max_statement_timeout_ms: int = STATEMENT_TIMEOUT_MS,
    on_setup_dsn: Callable[..., None] | None = None,
    on_healthy_baseline: Callable[..., None] | None = None,
    on_pressured: Callable[..., None] | None = None,
    on_resolved: Callable[..., None] | None = None,
) -> dict[str, Any]:
    """Measure setup through final recovery on ONE clock; exclude Compose up/down.

    All synchronous callbacks receive the same absolute monotonic deadline.
    Independent asynchronous exporter observation never blocks this caller.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    project = f"meterproof_p6_wal_{uuid4().hex[:8]}"
    env = {
        **os.environ,
        "METERPROOF_DRILL_POSTGRES_PORT": port,
        "METERPROOF_DRILL_MAX_SLOT_WAL_KEEP_SIZE": "32MB",
    }
    dsn = f"postgresql://meterproof_local:meterproof_local_only@127.0.0.1:{port}/meterproof"
    series: list[dict[str, Any]] = []

    started = False
    run_id = uuid4().hex
    try:
        docker_free_pre = docker_disk_free_bytes()
        host_free_pre = shutil.disk_usage(out_dir).free
        if docker_free_pre < min_free_disk_bytes:
            raise WalBudgetRefusalError(f"insufficient Docker disk free space: {docker_free_pre}")
        if host_free_pre < min_free_disk_bytes:
            raise WalBudgetRefusalError(f"insufficient host disk free space: {host_free_pre}")
        unrelated_before = snapshot_unrelated_resources()

        started = True
        up = subprocess.run(
            [
                "docker",
                "compose",
                "-p",
                project,
                "-f",
                str(DRILL_COMPOSE),
                "up",
                "-d",
                "--wait",
                "--pull",
                "never",
            ],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if up.returncode != 0:
            raise RuntimeError(f"drill-postgres up failed: {up.stderr}")
        t0 = time.monotonic()
        deadline = t0 + max_elapsed_seconds
        phase_times: dict[str, float] = {}
        phase_started = t0

        def finish_phase(name: str) -> None:
            nonlocal phase_started
            now = time.monotonic()
            phase_times[name] = round(now - phase_started, 6)
            phase_started = now

        wait_pg_ready(dsn, deadline=deadline)
        # Bound the fixture's writers before migrations create analyzable tables.
        # These settings apply ONLY to this UUID-named disposable PostgreSQL.
        with connect_deadline(dsn, deadline=deadline) as setup_conn:
            setup_conn.execute("ALTER SYSTEM SET autovacuum = 'off'")
            setup_conn.execute("ALTER SYSTEM SET checkpoint_timeout = '1h'")
            setup_conn.execute("ALTER SYSTEM SET max_wal_size = '1GB'")
            setup_conn.execute("SELECT pg_reload_conf()")

        if run_alembic:
            import sys

            alembic_proc = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    "-m",
                    "alembic",
                    "-c",
                    "infra/db/alembic.ini",
                    "upgrade",
                    "head",
                ],
                cwd=ROOT,
                env={
                    **env,
                    "METERPROOF_DATABASE_URL": dsn.replace(
                        "postgresql://", "postgresql+psycopg://", 1
                    ),
                },
                capture_output=True,
                text=True,
                check=False,
                timeout=remaining_seconds(deadline),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if alembic_proc.returncode != 0:
                raise RuntimeError(f"alembic upgrade failed: {alembic_proc.stderr}")

        if on_setup_dsn is not None:
            on_setup_dsn(dsn, slot_name, deadline=deadline)
            remaining_seconds(deadline)

        with connect_deadline(dsn, deadline=deadline) as conn:
            initial_timeout_ms = min(
                max_statement_timeout_ms, max(1, int(max_elapsed_seconds * 1000))
            )
            conn.execute(f"SET statement_timeout = '{initial_timeout_ms}'")
            pg_settings = [
                list(row)
                for row in conn.execute(
                    "SELECT name, setting, unit FROM pg_settings "
                    "WHERE name IN ('max_slot_wal_keep_size', 'wal_level', 'wal_segment_size', "
                    "'block_size', 'full_page_writes', 'autovacuum', 'checkpoint_timeout', 'max_wal_size') "
                    "ORDER BY name"
                ).fetchall()
            ]
            seg_row = conn.execute(
                "SELECT pg_size_bytes(current_setting('wal_segment_size'))::bigint"
            ).fetchone()
            assert seg_row is not None
            wal_segment_size = int(seg_row[0])
            settings = {str(row[0]): str(row[1]) for row in pg_settings}
            assert settings["autovacuum"] == "off"
            assert settings["checkpoint_timeout"] == "3600"
            assert settings["full_page_writes"] == "on"
            block_size = int(settings["block_size"])
            batch_reservation = reserve_insert_batch(
                rows=DRILL_BATCH_ROWS,
                payload_bytes=650,
                block_size=block_size,
                max_batch_wal_bytes=max_batch_wal_bytes,
                isolated_checkpoint_schedule=True,
            )
            inserted_rows = 0
            conn.execute("CREATE TEMP TABLE wal_drill_disk_free (available bigint)")
            wal_keep = conn.execute("SHOW max_slot_wal_keep_size").fetchone()
            assert wal_keep == ("32MB",), wal_keep
            conn.execute("CREATE TABLE IF NOT EXISTS wal_pad (id serial primary key, data text)")
            conn.execute("CREATE PUBLICATION wal_pad_pub FOR TABLE wal_pad")
            conn.execute("SELECT pg_create_logical_replication_slot(%s, 'pgoutput')", (slot_name,))
            initial_row = conn.execute("SELECT pg_current_wal_lsn()::text").fetchone()
            assert initial_row is not None
            initial_lsn = str(initial_row[0])
            prev_lsn = initial_lsn
            last_timeout_ms = initial_timeout_ms
            disk_budget = DiskReservation(docker_free=docker_free_pre, host_free=host_free_pre)

            def _admit_op(
                operation: str,
                worst_case_wal_bytes: int,
                *,
                target_slot: str = slot_name,
            ) -> int:
                nonlocal last_timeout_ms
                # The preceding fresh sample is also this admission's resource
                # baseline. Charge ALL intervening reservations; never reuse the
                # same free margin for multiple operations. Each paused DML is
                # followed by a fresh disk/container sample (k=1).
                docker_free, host_free = disk_budget.available()
                unrelated_ok = True  # checked at the preceding fresh sample
                cur_row = conn.execute(
                    "SELECT pg_current_wal_lsn()::text, "
                    "pg_wal_lsn_diff(pg_current_wal_lsn(), %s)::bigint",
                    (initial_lsn,),
                ).fetchone()
                assert cur_row is not None
                cur_lsn = str(cur_row[0])
                total_wal = int(cur_row[1])
                elapsed = time.monotonic() - t0
                try:
                    bounded_ms = check_operation_admission(
                        operation=operation,
                        worst_case_wal_bytes=worst_case_wal_bytes,
                        current_wal_bytes=total_wal,
                        max_wal_gen_bytes=max_wal_gen_bytes,
                        elapsed_seconds=elapsed,
                        max_elapsed_seconds=max_elapsed_seconds,
                        docker_free_bytes=docker_free,
                        host_free_bytes=host_free,
                        min_free_disk_bytes=min_free_disk_bytes,
                        max_statement_timeout_ms=max_statement_timeout_ms,
                    )
                except WalBudgetRefusalError as exc:
                    stats = slot_stats(conn, target_slot)
                    series.append(
                        {
                            "phase": f"refused_{operation}",
                            "timestamp_utc": datetime.now(tz=UTC).isoformat(),
                            "elapsed_seconds": round(elapsed, 3),
                            "docker_free_bytes": docker_free,
                            "host_free_bytes": host_free,
                            "pg_current_wal_lsn": cur_lsn,
                            "actual_generated_wal_bytes": total_wal,
                            "batch_wal_delta_bytes": 0,
                            "worst_case_wal_bytes": worst_case_wal_bytes,
                            "refusal_reason": str(exc),
                            "slot_name": target_slot,
                            "slot_active": None if stats is None else stats["active"],
                            "wal_status": None if stats is None else stats["wal_status"],
                            "restart_lsn": None if stats is None else stats["restart_lsn"],
                            "confirmed_flush_lsn": (
                                None if stats is None else stats["confirmed_flush_lsn"]
                            ),
                            "retained_bytes": None if stats is None else stats["retained_bytes"],
                            "unrelated_resources_ok": unrelated_ok,
                        }
                    )
                    raise
                last_timeout_ms = bounded_ms
                disk_budget.charge(worst_case_wal_bytes)
                conn.execute(f"SET statement_timeout = '{bounded_ms}'")
                return bounded_ms

            def _record_state(phase: str, *, target_slot: str = slot_name) -> dict[str, Any]:
                nonlocal prev_lsn
                docker_free = _database_disk_free_bytes(conn)
                host_free = shutil.disk_usage(out_dir).free
                disk_budget.refresh(docker_free=docker_free, host_free=host_free)
                unrelated_now = snapshot_unrelated_resources(deadline=deadline)
                unrelated_ok = unrelated_now == unrelated_before
                cur_row = conn.execute(
                    "SELECT pg_current_wal_lsn()::text, "
                    "pg_wal_lsn_diff(pg_current_wal_lsn(), %s)::bigint, "
                    "pg_wal_lsn_diff(pg_current_wal_lsn(), %s)::bigint",
                    (initial_lsn, prev_lsn),
                ).fetchone()
                assert cur_row is not None
                cur_lsn = str(cur_row[0])
                total_wal = int(cur_row[1])
                delta_wal = int(cur_row[2])
                prev_lsn = cur_lsn
                stats = slot_stats(conn, target_slot)
                elapsed = round(time.monotonic() - t0, 3)
                entry = {
                    "run_id": run_id,
                    "phase": phase,
                    "timestamp_utc": datetime.now(tz=UTC).isoformat(),
                    "elapsed_seconds": elapsed,
                    "statement_timeout_ms": last_timeout_ms,
                    "docker_free_bytes": docker_free,
                    "host_free_bytes": host_free,
                    "pg_current_wal_lsn": cur_lsn,
                    "actual_generated_wal_bytes": total_wal,
                    "batch_wal_delta_bytes": delta_wal,
                    "slot_name": target_slot,
                    "slot_active": None if stats is None else stats["active"],
                    "wal_status": None if stats is None else stats["wal_status"],
                    "restart_lsn": None if stats is None else stats["restart_lsn"],
                    "confirmed_flush_lsn": None if stats is None else stats["confirmed_flush_lsn"],
                    "retained_bytes": None if stats is None else stats["retained_bytes"],
                    "unrelated_resources_ok": unrelated_ok,
                }
                series.append(entry)
                assert docker_free >= min_free_disk_bytes, f"Docker disk reserve breached: {entry}"
                assert host_free >= min_free_disk_bytes, f"Host disk reserve breached: {entry}"
                assert unrelated_ok, f"Unrelated container change detected: {unrelated_now}"
                assert elapsed <= max_elapsed_seconds, (
                    f"WAL drill exceeded {max_elapsed_seconds}s: {entry}"
                )
                assert total_wal <= max_wal_gen_bytes, (
                    f"WAL drill exceeded {max_wal_gen_bytes} bytes: {entry}"
                )
                return entry

            def _admit_batch(operation: str, rows: int, payload_bytes: int) -> None:
                nonlocal inserted_rows
                if inserted_rows + rows > MAX_DRILL_ROWS:
                    raise WalBudgetRefusalError("refusing insert: controlled B-tree row limit")
                reservation = reserve_insert_batch(
                    rows=rows,
                    payload_bytes=payload_bytes,
                    block_size=block_size,
                    max_batch_wal_bytes=max_batch_wal_bytes,
                    isolated_checkpoint_schedule=True,
                )
                _admit_op(operation, reservation)
                inserted_rows += rows

            _record_state("before")
            finish_phase("setup")

            # 1) Negative control: healthy consumer advancing slot stays below 16 MiB
            for _ in range(3):
                _admit_batch("healthy_insert_batch", DRILL_BATCH_ROWS, 500)
                conn.execute(
                    "INSERT INTO wal_pad(data) SELECT repeat('h', 500) FROM generate_series(1, %s)",
                    (DRILL_BATCH_ROWS,),
                )
                _admit_op("healthy_slot_consume", MAX_CHECKPOINT_WAL_BYTES)
                conn.execute(
                    "SELECT count(*) FROM pg_logical_slot_get_binary_changes(%s, NULL, NULL, 'proto_version', '1', 'publication_names', 'wal_pad_pub')",
                    (slot_name,),
                )
            _admit_op("healthy_checkpoint", MAX_CHECKPOINT_WAL_BYTES)
            conn.execute("CHECKPOINT")
            healthy_entry = _record_state("healthy_baseline")
            assert healthy_entry["retained_bytes"] is not None
            assert healthy_entry["retained_bytes"] < ALERT_THRESHOLD_BYTES
            if on_healthy_baseline is not None:
                on_healthy_baseline(deadline=deadline)
                remaining_seconds(deadline)
            finish_phase("healthy_baseline_and_observation")

            # 2) Fault injection: paused consumer -> <= 1 MiB actual WAL batches until > 16 MiB
            batch_idx = 0
            while True:
                batch_idx += 1
                _admit_batch(f"paused_insert_batch_{batch_idx}", DRILL_BATCH_ROWS, 650)
                conn.execute(
                    "INSERT INTO wal_pad(data) SELECT repeat('w', 650) FROM generate_series(1, %s)",
                    (DRILL_BATCH_ROWS,),
                )
                step = _record_state(f"paused_batch_{batch_idx}")
                assert step["batch_wal_delta_bytes"] <= max_batch_wal_bytes, (
                    f"batch exceeded 1 MiB actual WAL: {step}"
                )
                if (
                    step["retained_bytes"] is not None
                    and step["retained_bytes"] > ALERT_THRESHOLD_BYTES
                ):
                    break
            pressured_entry = _record_state("pressured")
            assert pressured_entry["retained_bytes"] is not None
            assert pressured_entry["retained_bytes"] > ALERT_THRESHOLD_BYTES
            if on_pressured is not None:
                on_pressured(deadline=deadline)
                remaining_seconds(deadline)
            finish_phase("paused_pressure_and_firing")

            # 3) Resumed catch-up & resolution: consume + keepalive tx + consume + CHECKPOINT
            #    so PostgreSQL advances restart_lsn past old WAL segments below 16 MiB.
            _admit_op("catchup_consume_1", MAX_CHECKPOINT_WAL_BYTES)
            conn.execute(
                "SELECT count(*) FROM pg_logical_slot_get_binary_changes(%s, NULL, NULL, 'proto_version', '1', 'publication_names', 'wal_pad_pub')",
                (slot_name,),
            )
            _admit_batch("catchup_keepalive_insert", 1, 32)
            conn.execute("INSERT INTO wal_pad(data) VALUES ('catchup-marker')")
            _admit_op("catchup_consume_2", MAX_CHECKPOINT_WAL_BYTES)
            conn.execute(
                "SELECT count(*) FROM pg_logical_slot_get_binary_changes(%s, NULL, NULL, 'proto_version', '1', 'publication_names', 'wal_pad_pub')",
                (slot_name,),
            )
            _admit_op("catchup_checkpoint", MAX_CHECKPOINT_WAL_BYTES)
            conn.execute("CHECKPOINT")
            resolved_entry = _record_state("resumed_resolved")
            assert resolved_entry["retained_bytes"] is not None
            assert resolved_entry["retained_bytes"] < ALERT_THRESHOLD_BYTES
            if on_resolved is not None:
                on_resolved(deadline=deadline)
                remaining_seconds(deadline)
            finish_phase("catchup_and_resolution")

            # 4) Slot invalidation within 128 MiB / 120s (each switch budgeted up to wal_segment_size)
            inv_idx = 0
            while True:
                inv_idx += 1
                _admit_batch(f"invalidation_insert_{inv_idx}", DRILL_BATCH_ROWS, 650)
                conn.execute(
                    "INSERT INTO wal_pad(data) SELECT repeat('x', 650) FROM generate_series(1, %s)",
                    (DRILL_BATCH_ROWS,),
                )
                inv_insert_step = _record_state(f"invalidation_insert_{inv_idx}")
                assert inv_insert_step["batch_wal_delta_bytes"] <= max_batch_wal_bytes, (
                    f"invalidation insert batch exceeded 1 MiB actual WAL: {inv_insert_step}"
                )
                _admit_op(f"invalidation_switch_{inv_idx}", wal_segment_size)
                conn.execute("SELECT pg_switch_wal()")
                inv_switch_step = _record_state(f"invalidation_switch_{inv_idx}")
                assert inv_switch_step["batch_wal_delta_bytes"] <= wal_segment_size, (
                    f"WAL switch exceeded wal_segment_size ({wal_segment_size}): {inv_switch_step}"
                )
                _admit_op(f"invalidation_checkpoint_{inv_idx}", MAX_CHECKPOINT_WAL_BYTES)
                conn.execute("CHECKPOINT")
                inv_entry = _record_state(f"invalidation_checkpoint_{inv_idx}")
                if inv_entry["wal_status"] == "lost":
                    break
            slot_lost_entry = _record_state("slot_lost")
            assert slot_lost_entry["wal_status"] == "lost"
            finish_phase("slot_invalidation")

            def _check_drill_resume(target: str, offset_lsn: str) -> None:
                _admit_op("resume_check", MAX_CHECKPOINT_WAL_BYTES, target_slot=target)
                stats = slot_stats(conn, target)
                if stats is None or stats["wal_status"] == "lost":
                    raise SlotLostError("missing/lost slot; refusing silent initial re-snapshot")

                def lsn_number(value: str) -> int:
                    high, low = value.split("/")
                    return (int(high, 16) << 32) + int(low, 16)

                if any(
                    stats[key] is None or lsn_number(stats[key]) > lsn_number(offset_lsn)
                    for key in ("restart_lsn", "confirmed_flush_lsn")
                ):
                    raise SlotLostError("old cut invalid; fresh snapshot required")

            slot_lost_refused = False
            try:
                _check_drill_resume(slot_name, "0/1000000")
            except SlotLostError:
                slot_lost_refused = True
            assert slot_lost_refused

            # 5) Explicit fresh exported-snapshot + cut recovery on a distinct new slot (old slot stays refused)
            _admit_batch("lost_interval_insert", 5, 32)
            lost_interval_rows = conn.execute(
                "INSERT INTO wal_pad(data) SELECT 'lost-interval-' || g::text "
                "FROM generate_series(1, 5) AS g RETURNING id, data"
            ).fetchall()
            lost_interval_ids = [int(r[0]) for r in lost_interval_rows]

            fresh_slot = f"{slot_name}_fresh"
            _admit_op("fresh_slot_create", MAX_CHECKPOINT_WAL_BYTES)
            with connect_deadline(dsn, deadline=deadline, replication="database") as repl_conn:
                slot_row = repl_conn.execute(
                    f"CREATE_REPLICATION_SLOT \"{fresh_slot}\" LOGICAL pgoutput (SNAPSHOT 'export')"
                ).fetchone()
                assert slot_row is not None
                fresh_lsn = str(slot_row[1])
                fresh_snapshot_id = str(slot_row[2])
                _admit_op("fresh_snapshot_read", MAX_CHECKPOINT_WAL_BYTES)
                with connect_deadline(dsn, deadline=deadline) as snap_conn:
                    snap_conn.execute("BEGIN ISOLATION LEVEL REPEATABLE READ")
                    snap_conn.execute(
                        sql.SQL("SET TRANSACTION SNAPSHOT {}").format(
                            sql.Literal(fresh_snapshot_id)
                        )
                    )
                    snap_db_rows = snap_conn.execute(
                        "SELECT id, data FROM wal_pad ORDER BY id"
                    ).fetchall()
                    snap_conn.execute("COMMIT")

            snapshot_rows = {int(r[0]): _row_digest(int(r[0]), str(r[1])) for r in snap_db_rows}
            assert all(lid in snapshot_rows for lid in lost_interval_ids)
            snapshot_population_sha256 = hashlib.sha256(
                "\n".join(f"{k}:{snapshot_rows[k]}" for k in sorted(snapshot_rows)).encode("utf-8")
            ).hexdigest()
            snapshot_artifact = out_dir / "wal-drill-snapshot.json"
            snapshot_artifact.write_text(
                json.dumps(
                    {
                        "retired_slot": slot_name,
                        "recovered_slot": fresh_slot,
                        "fresh_snapshot": fresh_snapshot_id,
                        "fresh_lsn": fresh_lsn,
                        "lost_interval_ids": lost_interval_ids,
                        "snapshot_row_count": len(snapshot_rows),
                        "snapshot_population_sha256": snapshot_population_sha256,
                        "rows": [
                            {"id": k, "sha256": snapshot_rows[k]} for k in sorted(snapshot_rows)
                        ],
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )

            _admit_batch("fresh_cut_insert", 20, 320)
            post_cut_db_rows = conn.execute(
                "INSERT INTO wal_pad(data) SELECT repeat('r', 300) || '-' || g::text "
                "FROM generate_series(1, 20) AS g RETURNING id, data"
            ).fetchall()
            post_cut_expected = {
                int(r[0]): _row_digest(int(r[0]), str(r[1])) for r in post_cut_db_rows
            }

            _admit_op("fresh_cut_consume", MAX_CHECKPOINT_WAL_BYTES, target_slot=fresh_slot)
            change_rows = conn.execute(
                "SELECT lsn::text, xid::text, data FROM pg_logical_slot_get_binary_changes(%s, NULL, NULL, 'proto_version', '1', 'publication_names', 'wal_pad_pub')",
                (fresh_slot,),
            ).fetchall()
            decoded_inserts = decode_pgoutput_inserts([bytes(r[2]) for r in change_rows])
            source_all_rows = {
                int(r[0]): _row_digest(int(r[0]), str(r[1]))
                for r in conn.execute("SELECT id, data FROM wal_pad ORDER BY id").fetchall()
            }
            reconciliation = reconcile_fresh_cut_recovery(
                snapshot_rows=snapshot_rows,
                post_cut_decoded_rows=decoded_inserts,
                expected_source_rows=source_all_rows,
                expected_post_cut_rows=post_cut_expected,
            )

            fresh_entry = _record_state("fresh_cut_recovery", target_slot=fresh_slot)
            assert fresh_entry["wal_status"] == "reserved"
            _check_drill_resume(fresh_slot, fresh_entry["pg_current_wal_lsn"])

            old_still_refused = False
            try:
                _check_drill_resume(slot_name, "0/1000000")
            except SlotLostError:
                old_still_refused = True
            assert old_still_refused

            after_entry = _record_state("after", target_slot=fresh_slot)
            finish_phase("fresh_cut_recovery")

            summary = {
                "run_id": run_id,
                "initial_lsn": initial_lsn,
                "terminal_lsn": after_entry["pg_current_wal_lsn"],
                "min_free_disk_bytes": min_free_disk_bytes,
                "checkpoint_wal_reservation_bytes": MAX_CHECKPOINT_WAL_BYTES,
                "checkpoint_wal_bound_status": "PENDING_EMPIRICAL_RESERVATION",
                "docker_free_bytes_preflight": docker_free_pre,
                "host_free_bytes_preflight": host_free_pre,
                "statement_timeout_ms": max_statement_timeout_ms,
                "statement_timeout_bounded_by_remaining_time": True,
                "max_wal_gen_bytes": max_wal_gen_bytes,
                "max_batch_wal_bytes": max_batch_wal_bytes,
                "batch_rows": DRILL_BATCH_ROWS,
                "fpw_batch_reservation_bytes": batch_reservation,
                "fpw_generations_reserved": 2,
                "controlled_fixture_row_limit": MAX_DRILL_ROWS,
                "wal_segment_size_bytes": wal_segment_size,
                "switch_allowance_bytes": wal_segment_size,
                "max_elapsed_seconds": max_elapsed_seconds,
                "measured_interval": "post_compose_up_setup_through_final_recovery_observation",
                "excluded_interval": "compose_startup_and_teardown",
                "actual_generated_wal_bytes": after_entry["actual_generated_wal_bytes"],
                "elapsed_seconds": after_entry["elapsed_seconds"],
                "phase_wall_times_seconds": phase_times,
                "completion_headroom_seconds": round(deadline - phase_started, 6),
                "disk_sample_batch_interval": 1,
                "disk_admission_basis": "fresh_previous_sample_minus_all_intervening_reservations",
                "pg_settings": pg_settings,
                "healthy_retained_bytes": healthy_entry["retained_bytes"],
                "pressured_retained_bytes": pressured_entry["retained_bytes"],
                "resolved_retained_bytes": resolved_entry["retained_bytes"],
                "slot_lost_refused": slot_lost_refused,
                "unrelated_resources_ok": all(r["unrelated_resources_ok"] for r in series),
                "fresh_cut_recovery": {
                    "retired_slot": slot_name,
                    "recovered_slot": fresh_slot,
                    "fresh_snapshot": fresh_snapshot_id,
                    "fresh_lsn": fresh_lsn,
                    "lost_interval_ids": lost_interval_ids,
                    "snapshot_row_count": reconciliation["snapshot_row_count"],
                    "snapshot_population_sha256": snapshot_population_sha256,
                    "post_cut_expected_count": len(post_cut_expected),
                    "post_cut_arrived_count": reconciliation["post_cut_arrived_count"],
                    "recovered_total_rows": reconciliation["recovered_total_rows"],
                    "recovered_population_sha256": reconciliation["recovered_population_sha256"],
                    "population_equals_source": True,
                    "snapshot_path": str(snapshot_artifact),
                    "recovered_slot_status": fresh_entry["wal_status"],
                    "recovered_slot_retained_bytes": fresh_entry["retained_bytes"],
                    "old_slot_still_refused": old_still_refused,
                },
                "series_path": str(out_dir / "wal-drill-series.json"),
            }
            (out_dir / "wal-drill-summary.json").write_text(
                json.dumps(summary, indent=2), encoding="utf-8"
            )
            return summary
    except BaseException as exc:
        series.append(
            {
                **(series[-1] if series else {}),
                "run_id": run_id,
                "phase": "refused_or_failed",
                "error_type": type(exc).__name__,
                "reason": str(exc),
            }
        )
        raise
    finally:
        (out_dir / "wal-drill-series.json").write_text(
            json.dumps(series, indent=2), encoding="utf-8"
        )
        if started:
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
