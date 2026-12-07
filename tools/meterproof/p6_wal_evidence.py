"""Validate every observation in a WAL drill, independently of its healthy summary."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from tools.meterproof.p6_wal_drill import (
    MAX_BATCH_WAL_BYTES,
    MAX_ELAPSED_SECONDS,
    MAX_WAL_GEN_BYTES,
    MIN_FREE_DISK_BYTES,
)


def _number(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"expected finite numeric observation, got {value!r}")
    return float(value)


def _lsn(value: str) -> int:
    high, low = value.split("/")
    return (int(high, 16) << 32) + int(low, 16)


def validate_series(series: list[Any], summary: dict[str, Any], series_path: Path) -> None:
    """Raise on breaches, malformed samples, mixed runs or summary/series disagreement."""
    wal_cap = _number(summary["max_wal_gen_bytes"])
    time_cap = _number(summary["max_elapsed_seconds"])
    dml_cap = _number(summary["max_batch_wal_bytes"])
    reserve = _number(summary["min_free_disk_bytes"])
    switch_cap = _number(summary["wal_segment_size_bytes"])
    if not (
        0 < wal_cap <= MAX_WAL_GEN_BYTES
        and 0 < time_cap <= MAX_ELAPSED_SECONDS
        and 0 < dml_cap <= MAX_BATCH_WAL_BYTES
        and reserve >= MIN_FREE_DISK_BYTES
        and switch_cap > 0
        and summary["switch_allowance_bytes"] == switch_cap
    ):
        raise ValueError("invalid WAL/time/DML/disk/switch policy")
    run_id = summary["run_id"]
    if (
        not isinstance(run_id, str)
        or not run_id
        or Path(summary["series_path"]).resolve() != series_path.resolve()
    ):
        raise ValueError("summary/series run or path identity missing/mismatched")
    if series[0]["phase"] != "before" or series[-1]["phase"] != "after":
        raise ValueError("series must start before and terminate after")
    initial_lsn = _lsn(summary["initial_lsn"])
    previous_wal = previous_elapsed = 0.0
    for i, row in enumerate(series):
        if not isinstance(row, dict) or row["run_id"] != run_id:
            raise ValueError(f"sample {i}: mixed run identity")
        wal = _number(row["actual_generated_wal_bytes"])
        elapsed = _number(row["elapsed_seconds"])
        delta = _number(row["batch_wal_delta_bytes"])
        if not (previous_wal <= wal <= wal_cap and previous_elapsed <= elapsed <= time_cap):
            raise ValueError(f"sample {i}: cumulative WAL/time breach or regression")
        if any(_number(row[k]) < reserve for k in ("docker_free_bytes", "host_free_bytes")):
            raise ValueError(f"sample {i}: disk reserve breach")
        if row["unrelated_resources_ok"] is not True:
            raise ValueError(f"sample {i}: unrelated resource changed")
        if delta != wal - previous_wal or _lsn(row["pg_current_wal_lsn"]) - initial_lsn != wal:
            raise ValueError(f"sample {i}: inconsistent LSN/WAL accounting")
        phase = row["phase"]
        if phase.startswith(("paused_batch_", "invalidation_insert_")) and delta > dml_cap:
            raise ValueError(f"sample {i}: DML bound breached")
        if phase.startswith("invalidation_switch_") and delta > switch_cap:
            raise ValueError(f"sample {i}: switch bound breached")
        previous_wal, previous_elapsed = wal, elapsed
    terminal = series[-1]
    for key in ("actual_generated_wal_bytes", "elapsed_seconds"):
        if summary[key] != terminal[key]:
            raise ValueError(f"summary/terminal {key} mismatch")
    if summary["terminal_lsn"] != terminal["pg_current_wal_lsn"]:
        raise ValueError("summary/terminal LSN mismatch")
    for phase, key in (
        ("healthy_baseline", "healthy_retained_bytes"),
        ("pressured", "pressured_retained_bytes"),
        ("resumed_resolved", "resolved_retained_bytes"),
    ):
        samples = [row for row in series if row["phase"] == phase]
        if len(samples) != 1 or samples[0]["retained_bytes"] != summary[key]:
            raise ValueError(f"summary/series {phase} mismatch")
