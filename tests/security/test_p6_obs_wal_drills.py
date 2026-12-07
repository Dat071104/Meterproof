"""Bounded disposable WAL pressure drill and slot-invalidation refusal controls (F6/G7/SEC-13)."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from tools.meterproof.p6_wal_drill import (
    MAX_ELAPSED_SECONDS,
    MAX_WAL_GEN_BYTES,
    MIN_FREE_DISK_BYTES,
    RecoveryReconciliationError,
    WalBudgetRefusalError,
    reconcile_fresh_cut_recovery,
    run_bounded_wal_drill,
)

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.getenv("METERPROOF_DB_SMOKE") != "1", reason="local DB opt-in"),
]


def test_p6_bounded_wal_pressure_drill_and_slot_loss_refusal(tmp_path: Path) -> None:
    out_dir = Path(os.getenv("METERPROOF_WAL_DRILL_OUT_DIR", str(tmp_path / "wal_drill")))
    summary = run_bounded_wal_drill(out_dir=out_dir)

    assert summary["docker_free_bytes_preflight"] >= MIN_FREE_DISK_BYTES
    assert summary["host_free_bytes_preflight"] >= MIN_FREE_DISK_BYTES
    assert summary["statement_timeout_bounded_by_remaining_time"] is True
    assert summary["wal_segment_size_bytes"] > 0
    assert summary["actual_generated_wal_bytes"] <= MAX_WAL_GEN_BYTES
    assert summary["elapsed_seconds"] <= MAX_ELAPSED_SECONDS
    assert summary["unrelated_resources_ok"] is True
    assert summary["healthy_retained_bytes"] < 16 * 1024 * 1024
    assert summary["pressured_retained_bytes"] > 16 * 1024 * 1024
    assert summary["resolved_retained_bytes"] < 16 * 1024 * 1024
    assert summary["slot_lost_refused"] is True
    assert summary["fresh_cut_recovery"]["recovered_slot_status"] == "reserved"
    assert summary["fresh_cut_recovery"]["old_slot_still_refused"] is True
    assert summary["fresh_cut_recovery"]["population_equals_source"] is True
    assert summary["fresh_cut_recovery"]["post_cut_expected_count"] == 20
    assert summary["fresh_cut_recovery"]["post_cut_arrived_count"] == 20
    assert len(summary["fresh_cut_recovery"]["lost_interval_ids"]) == 5
    snapshot_path = Path(summary["fresh_cut_recovery"]["snapshot_path"])
    assert snapshot_path.is_file()
    snapshot_payload = json.loads(snapshot_path.read_text(encoding="utf-8"))
    assert (
        snapshot_payload["snapshot_row_count"]
        == summary["fresh_cut_recovery"]["snapshot_row_count"]
    )
    assert snapshot_payload["fresh_lsn"] == summary["fresh_cut_recovery"]["fresh_lsn"]

    # Causal missing-row & zero-message controls against the real snapshot population
    snap_map = {int(r["id"]): str(r["sha256"]) for r in snapshot_payload["rows"]}
    with pytest.raises(RecoveryReconciliationError, match="zero"):
        reconcile_fresh_cut_recovery(
            snapshot_rows=snap_map,
            post_cut_decoded_rows=[],
            expected_source_rows=snap_map,
            expected_post_cut_rows={},
        )
    snap_ids = iter(snap_map)
    dropped_id = next(snap_ids)
    kept_id = next(snap_ids)
    with pytest.raises(RecoveryReconciliationError, match="missing"):
        reconcile_fresh_cut_recovery(
            snapshot_rows={k: v for k, v in snap_map.items() if k not in (dropped_id, kept_id)},
            post_cut_decoded_rows=[{"id": kept_id, "data_sha256": snap_map[kept_id]}],
            expected_source_rows=snap_map,
            expected_post_cut_rows={kept_id: snap_map[kept_id]},
        )

    series_path = out_dir / "wal-drill-series.json"
    assert series_path.is_file()
    series = json.loads(series_path.read_text(encoding="utf-8"))
    phases = {row["phase"] for row in series}
    assert {
        "before",
        "healthy_baseline",
        "pressured",
        "resumed_resolved",
        "slot_lost",
        "fresh_cut_recovery",
        "after",
    } <= phases
    for row in series:
        assert row["docker_free_bytes"] >= MIN_FREE_DISK_BYTES
        assert row["host_free_bytes"] >= MIN_FREE_DISK_BYTES
        assert row["actual_generated_wal_bytes"] <= MAX_WAL_GEN_BYTES
        assert row["unrelated_resources_ok"] is True
        assert row["pg_current_wal_lsn"]


def test_p6_wal_drill_small_budget_refuses_before_exceeding_and_persists_series(
    tmp_path: Path,
) -> None:
    out_dir = tmp_path / "wal_refusal"
    small_wal_cap = 2 * 1024 * 1024  # 2 MiB: healthy passes, paused batches refuse before crossing
    with pytest.raises(WalBudgetRefusalError):
        run_bounded_wal_drill(
            out_dir=out_dir,
            port="54343",
            slot_name="meterproof_obs_wal_budget_refusal",
            max_wal_gen_bytes=small_wal_cap,
        )

    series_path = out_dir / "wal-drill-series.json"
    assert series_path.is_file()
    series = json.loads(series_path.read_text(encoding="utf-8"))
    assert len(series) >= 2
    assert any(str(row.get("phase", "")).startswith("refused_") for row in series)
    for row in series:
        assert row["actual_generated_wal_bytes"] <= small_wal_cap
