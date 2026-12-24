"""Opt-in real P4 bounded CDC/Flink/SQL integration, never a mock acceptance."""

from __future__ import annotations

import json
import os

import pytest

from tools.meterproof.p4_compare_lab import run_one
from tools.meterproof.p4_wave_lab import main as prepare_cut

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        any(
            os.getenv(name) != "1"
            for name in ("METERPROOF_DB_SMOKE", "METERPROOF_CDC_SMOKE", "METERPROOF_STREAM_SMOKE")
        ),
        reason="set DB/CDC/STREAM_SMOKE=1 for local pinned real stream suite",
    ),
]


def test_real_cdc_flink_same_cut_and_three_fresh_executions():
    directory = prepare_cut()
    results = [run_one(directory)]
    batch = json.loads((directory / "batch.json").read_text())
    results.extend(run_one(directory, batch=batch) for _ in range(2))
    assert len({result["digest"] for result in results}) == 1
    assert all(result["comparison"] == ("EQUAL", []) for result in results)
