"""Live Docker test for P6.4 local demo build, isolated egress, and N -> N-1 rollback."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from tools.meterproof.p6_demo_release import run_p6_demo_release

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.getenv("METERPROOF_DB_SMOKE") != "1", reason="local DB opt-in"),
]


def test_p6_local_demo_release_rollback_and_egress_isolation(tmp_path: Path) -> None:
    out_dir = Path(os.getenv("METERPROOF_P6_DEMO_OUT_DIR", str(tmp_path / "p6_demo")))
    summary = run_p6_demo_release(out_dir)
    assert summary["network_internal"] is True
    assert summary["pointer_unchanged"] is True
    assert summary["spend_usd"] == 0
    assert summary["release_n"]["/healthz"]["body"]["release_version"] == "0.1.1"
    assert summary["rollback_n_minus_1"]["/healthz"]["body"]["release_version"] == "0.1.0"
    assert summary["obs"]["prometheus_target_up"] is True
    assert summary["obs"]["prometheus_api_metric_samples"] >= 1
    assert summary["obs"]["grafana_dashboard_uid"] == "meterproof-p6-overview"
    assert summary["rollback_obs"]["prometheus_target_up"] is True
