"""Independent intermediate WAL-evidence validation controls (FIX3 N2)."""

import json
from pathlib import Path

import pytest

from tools.meterproof.p6_runbook_verify import validate_wal_drill_assertions


def healthy_pair(tmp_path: Path) -> tuple[Path, Path]:
    phases = [
        "before",
        "paused_batch_1",
        "healthy_baseline",
        "pressured",
        "resumed_resolved",
        "slot_lost",
        "fresh_cut_recovery",
        "after",
    ]
    series_path = tmp_path / "wal-drill-series.json"
    summary_path = tmp_path / "wal-drill-summary.json"
    rows = [
        {
            "run_id": "same-run",
            "phase": p,
            "elapsed_seconds": i,
            "actual_generated_wal_bytes": i * 100,
            "batch_wal_delta_bytes": 100 if i else 0,
            "pg_current_wal_lsn": f"0/{i * 100:X}",
            "docker_free_bytes": 4 * 1024**3,
            "host_free_bytes": 4 * 1024**3,
            "unrelated_resources_ok": True,
            "retained_bytes": (20 * 1024**2 if p == "pressured" else 0),
        }
        for i, p in enumerate(phases)
    ]
    summary = {
        "run_id": "same-run",
        "series_path": str(series_path),
        "initial_lsn": "0/0",
        "terminal_lsn": "0/2BC",
        "actual_generated_wal_bytes": 700,
        "elapsed_seconds": 7,
        "max_wal_gen_bytes": 128 * 1024**2,
        "max_elapsed_seconds": 120,
        "max_batch_wal_bytes": 1024**2,
        "min_free_disk_bytes": 2 * 1024**3,
        "wal_segment_size_bytes": 16 * 1024**2,
        "switch_allowance_bytes": 16 * 1024**2,
        "healthy_retained_bytes": 0,
        "pressured_retained_bytes": 20 * 1024**2,
        "resolved_retained_bytes": 0,
        "slot_lost_refused": True,
        "unrelated_resources_ok": True,
        "fresh_cut_recovery": {
            "population_equals_source": True,
            "post_cut_expected_count": 20,
            "post_cut_arrived_count": 20,
            "old_slot_still_refused": True,
        },
    }
    series_path.write_text(json.dumps(rows), encoding="utf-8")
    summary_path.write_text(json.dumps(summary), encoding="utf-8")
    return series_path, summary_path


@pytest.mark.parametrize(
    "patch",
    [
        {
            "actual_generated_wal_bytes": 134217729,
            "elapsed_seconds": 121,
            "docker_free_bytes": 0,
            "batch_wal_delta_bytes": 2097152,
        },
        {"actual_generated_wal_bytes": 134217729},
        {"elapsed_seconds": 121},
        {"docker_free_bytes": 0},
        {"host_free_bytes": 0},
        {"phase": "paused_batch_1", "batch_wal_delta_bytes": 2097152},
        {"phase": "invalidation_switch_1", "batch_wal_delta_bytes": 16777217},
        {"run_id": "other-run"},
        {"elapsed_seconds": float("nan")},
        {"unrelated_resources_ok": False},
        {"pg_current_wal_lsn": "0/999"},
    ],
)
def test_healthy_summary_cannot_hide_breached_series(tmp_path: Path, patch: dict) -> None:
    series, summary = healthy_pair(tmp_path)
    rows = json.loads(series.read_text())
    rows[1].update(patch)
    series.write_text(json.dumps(rows))
    assert validate_wal_drill_assertions(series, summary)[0] != 0


def test_terminal_summary_and_identity_must_match(tmp_path: Path) -> None:
    series, summary = healthy_pair(tmp_path)
    payload = json.loads(summary.read_text())
    payload["actual_generated_wal_bytes"] = 500
    summary.write_text(json.dumps(payload))
    assert validate_wal_drill_assertions(series, summary)[0] != 0


def test_healthy_wal_series_passes(tmp_path: Path) -> None:
    assert validate_wal_drill_assertions(*healthy_pair(tmp_path))[0] == 0
