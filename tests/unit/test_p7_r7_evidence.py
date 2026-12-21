"""Offline evidence-contract rehearsal controls; no database, Docker or runner."""

from __future__ import annotations

from pathlib import Path

import pytest

from tools.meterproof import p7_bench_route_evidence as evidence
from tools.meterproof.p7_bench_routes import R7_CASE_PAIRS
from tools.meterproof.p7_bench_run import DEFAULT_HEALTHY_JAR, ROOT
from tools.meterproof.p7_r7_evidence import rehearse_evidence_contract


@pytest.mark.parametrize("group", list(R7_CASE_PAIRS))
def test_all_pair_evidence_contracts_rehearse_offline(group: str, tmp_path: Path) -> None:
    receipt = rehearse_evidence_contract(
        repo_root=ROOT,
        case_ids=R7_CASE_PAIRS[group],
        scratch_dir=tmp_path / "e",
        healthy_jar=DEFAULT_HEALTHY_JAR,
    )
    assert receipt["valid"] is True
    assert receipt["scope"] == "offline_evidence_contract_only"
    assert receipt["case_executed"] is False
    assert receipt["runner_c4_executed"] is False
    assert receipt["docker_executed"] is False
    assert receipt["database_queried"] is False
    assert receipt["network_used"] is False
    assert [case["case_id"] for case in receipt["cases"]] == list(R7_CASE_PAIRS[group])
    duplicate_ids = {
        "t01-duplicate-redelivery",
        "mp004-scope-a-v0",
        "mp004-scope-a-mutant",
    }
    for case in receipt["cases"]:
        assert case["contract_validation"] == {"valid": True, "errors": []}
        assert case["duplicate_delivery_audit_required"] is (case["case_id"] in duplicate_ids), (
            case["case_id"]
        )


def test_negative_control_collector_family_drift_fails_evidence_rehearsal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        evidence,
        "DUPLICATE_DELIVERY_FAMILIES",
        frozenset({"p44_t01", "mp004_v0"}),
    )
    with pytest.raises(ValueError, match="MISSING_DUPLICATE_DELIVERY_AUDIT"):
        rehearse_evidence_contract(
            repo_root=ROOT,
            case_ids=R7_CASE_PAIRS["r7d"],
            scratch_dir=tmp_path / "e",
            healthy_jar=DEFAULT_HEALTHY_JAR,
        )
