"""Opt-in E2E verification for the P5.4 MP-004 incident runner."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from tools.meterproof.p5_mp004 import DEFAULT_JAR, DEFAULT_WAVE_ROOT, run_mp004_incident

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(
        os.getenv("METERPROOF_MP004_SMOKE") != "1",
        reason="set METERPROOF_MP004_SMOKE=1 to run full clean-stack MP-004 E2E",
    ),
]


def test_mp004_end_to_end_reproducible_incident() -> None:
    out_dir = Path(os.getenv("METERPROOF_MP004_OUTPUT", str(DEFAULT_WAVE_ROOT / "mp004-e2e")))
    jar_path = Path(os.getenv("METERPROOF_P5_JAR", str(DEFAULT_JAR)))
    summary = run_mp004_incident(
        output_dir=out_dir,
        wave_root=DEFAULT_WAVE_ROOT,
        jar_path=jar_path,
        bootstrap_stack=os.getenv("METERPROOF_MP004_NO_BOOTSTRAP") != "1",
    )
    sa = summary["scope_a_covered"]
    sb = summary["scope_b_timeout"]
    assert sa["v0"]["business_verdict"] == "VERIFIED"
    assert sa["mutant"]["status"] == "KILLED"
    assert sa["mutant"]["publication_blocked"] is True
    assert sa["v1"]["business_verdict"] == "VERIFIED"
    assert sa["v1"]["stale_republish_refused"] is True
    assert sa["v1"]["v0_bytes_unchanged"] is True
    assert sb["business_verdict"] == "UNDETERMINED"
    assert sb["publication_blocked"] is True
