"""Bounded disposable WAL pressure drill, Docker disk/LSN accounting, and fresh-cut recovery (G7/F03)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import psycopg

from tools.meterproof.p4_cdc import SlotLostError, check_cdc_resume

ROOT = Path(__file__).resolve().parents[2]
DRILL_COMPOSE = ROOT / "infra" / "compose" / "compose.p6-drill.yaml"
DRILL_POSTGRES_IMAGE = (
    "postgres:18.7@sha256:eb63372c1e05c755f55fa30cbd07aecc443676fc6c0fa90b9002d01537841e1a"
)
ALERT_THRESHOLD_BYTES = 16 * 1024 * 1024  # 16 MiB (< 32MB temporary slot limit)
MAX_WAL_GEN_BYTES = 128 * 1024 * 1024  # 128 MiB hard bound (G7)
MAX_BATCH_WAL_BYTES = 1024 * 1024  # <= 1 MiB per injection batch (G7)
MAX_CHECKPOINT_WAL_BYTES = 256 * 1024  # conservative worst-case WAL reserve for checkpoint/query
MAX_ELAPSED_SECONDS = 120.0  # 120s hard bound (G7)
MIN_FREE_DISK_BYTES = 2 * 1024 * 1024 * 1024  # 2 GiB reserve (G7)
STATEMENT_TIMEOUT_MS = 15000
MIN_OP_TIME_HEADROOM_SECONDS = 0.05


class WalBudgetRefusalError(RuntimeError):
    """Raised when pre-operation admission refuses work that would exceed WAL, time, or disk budgets."""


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


def _docker_cmd(args: list[str], *, timeout: int = 60) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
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


def snapshot_unrelated_resources() -> dict[str, str]:
    """Capture status of non-meterproof Docker containers (such as dataforge-postgres)."""
    proc = _docker_cmd(
        ["docker", "ps", "-a", "--format", "{{.Names}}\t{{.ID}}\t{{.State}}\t{{.Status}}"],
        timeout=15,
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


def wait_pg_ready(dsn: str, timeout: float = 45.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with psycopg.connect(dsn, connect_timeout=2) as conn:
                conn.execute("SELECT 1")
            return
        except psycopg.Error:
            time.sleep(1.0)
    raise TimeoutError("disposable drill-postgres did not become ready")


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
    on_setup_dsn: Callable[[str, str], None] | None = None,
    on_healthy_baseline: Callable[[], None] | None = None,
    on_pressured: Callable[[], None] | None = None,
    on_resolved: Callable[[], None] | None = None,
) -> dict[str, Any]:
    """Execute G7-bounded disposable WAL pressure drill with Docker disk, LSN, and fresh-cut recovery."""
    out_dir.mkdir(parents=True, exist_ok=True)
    docker_free_pre = docker_disk_free_bytes()
    host_free_pre = shutil.disk_usage(out_dir).free
    if docker_free_pre < min_free_disk_bytes:
        raise WalBudgetRefusalError(f"insufficient Docker disk free space: {docker_free_pre}")
    if host_free_pre < min_free_disk_bytes:
        raise WalBudgetRefusalError(f"insufficient host disk free space: {host_free_pre}")
    unrelated_before = snapshot_unrelated_resources()

    project = f"meterproof_p6_wal_{uuid4().hex[:8]}"
    env = {
        **os.environ,
        "METERPROOF_DRILL_POSTGRES_PORT": port,
        "METERPROOF_DRILL_MAX_SLOT_WAL_KEEP_SIZE": "32MB",
    }
    dsn = f"postgresql://meterproof_local:meterproof_local_only@127.0.0.1:{port}/meterproof"
    series: list[dict[str, Any]] = []
    container_name = f"{project}-drill-postgres-1"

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
        if up.returncode != 0:
            raise RuntimeError(f"drill-postgres up failed: {up.stderr}")
        wait_pg_ready(dsn)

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
                timeout=120,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if alembic_proc.returncode != 0:
                raise RuntimeError(f"alembic upgrade failed: {alembic_proc.stderr}")

        if on_setup_dsn is not None:
            on_setup_dsn(dsn, slot_name)

        with psycopg.connect(dsn, autocommit=True) as conn:
            initial_timeout_ms = min(max_statement_timeout_ms, max(1, int(max_elapsed_seconds * 1000)))
            conn.execute(f"SET statement_timeout = '{initial_timeout_ms}'")
            pg_settings = [
                list(row)
                for row in conn.execute(
                    "SELECT name, setting, unit FROM pg_settings "
                    "WHERE name IN ('max_slot_wal_keep_size', 'wal_level', 'wal_segment_size') "
                    "ORDER BY name"
                ).fetchall()
            ]
            seg_row = conn.execute(
                "SELECT pg_size_bytes(current_setting('wal_segment_size'))::bigint"
            ).fetchone()
            assert seg_row is not None
            wal_segment_size = int(seg_row[0])
            wal_keep = conn.execute("SHOW max_slot_wal_keep_size").fetchone()
            assert wal_keep == ("32MB",), wal_keep
            conn.execute("CREATE TABLE IF NOT EXISTS wal_pad (id serial primary key, data text)")
            conn.execute("CREATE PUBLICATION wal_pad_pub FOR TABLE wal_pad")
            conn.execute("SELECT pg_create_logical_replication_slot(%s, 'pgoutput')", (slot_name,))
            initial_row = conn.execute("SELECT pg_current_wal_lsn()::text").fetchone()
            assert initial_row is not None
            initial_lsn = str(initial_row[0])
            prev_lsn = initial_lsn
            t0 = time.monotonic()
            last_timeout_ms = initial_timeout_ms

            def _admit_op(
                operation: str,
                worst_case_wal_bytes: int,
                *,
                target_slot: str = slot_name,
            ) -> int:
                nonlocal last_timeout_ms
                docker_free = docker_disk_free_bytes(container_name=container_name)
                host_free = shutil.disk_usage(out_dir).free
                unrelated_now = snapshot_unrelated_resources()
                unrelated_ok = unrelated_now == unrelated_before
                if not unrelated_ok:
                    raise WalBudgetRefusalError(
                        f"refusing {operation}: unrelated container change detected: {unrelated_now}"
                    )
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
                conn.execute(f"SET statement_timeout = '{bounded_ms}'")
                return bounded_ms

            def _record_state(phase: str, *, target_slot: str = slot_name) -> dict[str, Any]:
                nonlocal prev_lsn
                docker_free = docker_disk_free_bytes(container_name=container_name)
                host_free = shutil.disk_usage(out_dir).free
                unrelated_now = snapshot_unrelated_resources()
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
                assert elapsed <= max_elapsed_seconds, f"WAL drill exceeded {max_elapsed_seconds}s: {entry}"
                assert total_wal <= max_wal_gen_bytes, f"WAL drill exceeded {max_wal_gen_bytes} bytes: {entry}"
                return entry

            _record_state("before")

            # 1) Negative control: healthy consumer advancing slot stays below 16 MiB
            for _ in range(3):
                _admit_op("healthy_insert_batch", max_batch_wal_bytes)
                conn.execute(
                    "INSERT INTO wal_pad(data) SELECT repeat('h', 500) FROM generate_series(1, 300)"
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
                on_healthy_baseline()

            # 2) Fault injection: paused consumer -> <= 1 MiB actual WAL batches until > 16 MiB
            batch_idx = 0
            while True:
                batch_idx += 1
                _admit_op(f"paused_insert_batch_{batch_idx}", max_batch_wal_bytes)
                conn.execute(
                    "INSERT INTO wal_pad(data) SELECT repeat('w', 650) FROM generate_series(1, 450)"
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
                on_pressured()

            # 3) Resumed catch-up & resolution: consume + keepalive tx + consume + CHECKPOINT
            #    so PostgreSQL advances restart_lsn past old WAL segments below 16 MiB.
            _admit_op("catchup_consume_1", MAX_CHECKPOINT_WAL_BYTES)
            conn.execute(
                "SELECT count(*) FROM pg_logical_slot_get_binary_changes(%s, NULL, NULL, 'proto_version', '1', 'publication_names', 'wal_pad_pub')",
                (slot_name,),
            )
            _admit_op("catchup_keepalive_insert", max_batch_wal_bytes)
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
                on_resolved()

            # 4) Slot invalidation within 128 MiB / 120s (each switch budgeted up to wal_segment_size)
            inv_idx = 0
            while True:
                inv_idx += 1
                _admit_op(f"invalidation_insert_{inv_idx}", max_batch_wal_bytes)
                conn.execute(
                    "INSERT INTO wal_pad(data) SELECT repeat('x', 650) FROM generate_series(1, 450)"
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

            slot_lost_refused = False
            try:
                check_cdc_resume(
                    dsn,
                    slot_name=slot_name,
                    stored_offsets=[{"offset": {"lsn": "0/1000000"}}],
                )
            except SlotLostError:
                slot_lost_refused = True
            assert slot_lost_refused

            # 5) Explicit fresh snapshot / cut recovery on a distinct new slot (old slot stays refused)
            fresh_slot = f"{slot_name}_fresh"
            snap_row = conn.execute(
                "SELECT txid_current_snapshot()::text, pg_current_wal_lsn()::text"
            ).fetchone()
            assert snap_row is not None
            fresh_snapshot_id, fresh_lsn = str(snap_row[0]), str(snap_row[1])
            conn.execute("SELECT pg_create_logical_replication_slot(%s, 'pgoutput')", (fresh_slot,))
            _admit_op("fresh_cut_insert", max_batch_wal_bytes, target_slot=fresh_slot)
            conn.execute(
                "INSERT INTO wal_pad(data) SELECT repeat('r', 300) FROM generate_series(1, 20)"
            )
            _admit_op("fresh_cut_consume", MAX_CHECKPOINT_WAL_BYTES, target_slot=fresh_slot)
            consumed = conn.execute(
                "SELECT count(*) FROM pg_logical_slot_get_binary_changes(%s, NULL, NULL, 'proto_version', '1', 'publication_names', 'wal_pad_pub')",
                (fresh_slot,),
            ).fetchone()
            fresh_entry = _record_state("fresh_cut_recovery", target_slot=fresh_slot)
            assert fresh_entry["wal_status"] == "reserved"
            assert consumed is not None and int(consumed[0]) >= 0
            check_cdc_resume(
                dsn,
                slot_name=fresh_slot,
                stored_offsets=[{"offset": {"lsn": fresh_entry["pg_current_wal_lsn"]}}],
            )

            old_still_refused = False
            try:
                check_cdc_resume(
                    dsn,
                    slot_name=slot_name,
                    stored_offsets=[{"offset": {"lsn": "0/1000000"}}],
                )
            except SlotLostError:
                old_still_refused = True
            assert old_still_refused

            after_entry = _record_state("after", target_slot=fresh_slot)

            summary = {
                "docker_free_bytes_preflight": docker_free_pre,
                "host_free_bytes_preflight": host_free_pre,
                "statement_timeout_ms": max_statement_timeout_ms,
                "statement_timeout_bounded_by_remaining_time": True,
                "max_wal_gen_bytes": max_wal_gen_bytes,
                "max_batch_wal_bytes": max_batch_wal_bytes,
                "wal_segment_size_bytes": wal_segment_size,
                "switch_allowance_bytes": wal_segment_size,
                "max_elapsed_seconds": max_elapsed_seconds,
                "actual_generated_wal_bytes": after_entry["actual_generated_wal_bytes"],
                "elapsed_seconds": after_entry["elapsed_seconds"],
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
    finally:
        (out_dir / "wal-drill-series.json").write_text(
            json.dumps(series, indent=2), encoding="utf-8"
        )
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
