"""Offline evidence-contract rehearsal controls; no database, Docker or runner."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.unit._p7_git_test_support import require_git_metadata
from tests.unit._p7_r7_test_support import resolve_test_healthy_jar
from tools.meterproof import p7_bench_route_evidence as evidence
from tools.meterproof.p7_bench_routes import ALL_R7_CASE_GROUPS, R7_CASE_PAIRS
from tools.meterproof.p7_bench_run import ROOT
from tools.meterproof.p7_r7_evidence import rehearse_evidence_contract


@pytest.mark.parametrize("group", list(ALL_R7_CASE_GROUPS))
def test_all_pair_evidence_contracts_rehearse_offline(
    group: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    require_git_metadata()
    jar = resolve_test_healthy_jar(tmp_path, monkeypatch)
    receipt = rehearse_evidence_contract(
        repo_root=ROOT,
        case_ids=ALL_R7_CASE_GROUPS[group],
        scratch_dir=tmp_path / "e",
        healthy_jar=jar,
    )
    assert receipt["valid"] is True
    assert receipt["scope"] == "offline_evidence_contract_only"
    assert receipt["case_executed"] is False
    assert receipt["runner_c4_executed"] is False
    assert receipt["docker_executed"] is False
    assert receipt["database_queried"] is False
    assert receipt["network_used"] is False
    assert [case["case_id"] for case in receipt["cases"]] == list(ALL_R7_CASE_GROUPS[group])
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


def test_r7x1b_pair_evidence_contract_rehearses_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    require_git_metadata()
    jar = resolve_test_healthy_jar(tmp_path, monkeypatch)
    expected = ("p7-ma-02-unlinked-provider-spend", "t06-sql-wrong-revision-key")
    assert ALL_R7_CASE_GROUPS["r7x1b"] == expected
    receipt = rehearse_evidence_contract(
        repo_root=ROOT,
        case_ids=ALL_R7_CASE_GROUPS["r7x1b"],
        scratch_dir=tmp_path / "e",
        healthy_jar=jar,
    )
    assert receipt["valid"] is True
    assert receipt["scope"] == "offline_evidence_contract_only"
    assert receipt["case_executed"] is False
    assert receipt["runner_c4_executed"] is False
    assert receipt["docker_executed"] is False
    assert receipt["database_queried"] is False
    assert receipt["network_used"] is False
    assert [case["case_id"] for case in receipt["cases"]] == list(expected)
    for case in receipt["cases"]:
        assert case["contract_validation"] == {"valid": True, "errors": []}
        assert case["setup_conformance_check"] == {"valid": True, "reason": "OK"}
        assert case["duplicate_delivery_audit_required"] is False


def test_negative_control_collector_family_drift_fails_evidence_rehearsal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    require_git_metadata()
    jar = resolve_test_healthy_jar(tmp_path, monkeypatch)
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
            healthy_jar=jar,
        )


@pytest.mark.parametrize("group", ["r7a", "r7e"])
def test_rehearsal_calls_scorer_setup_conformance_for_every_case(
    group: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    require_git_metadata()
    from tools.meterproof import p7_bench_score

    calls: list[str] = []
    original = p7_bench_score.check_setup_conformance

    def spy(case_spec: dict, bundle: dict) -> tuple[bool, str]:
        calls.append(str(case_spec["case_id"]))
        return original(case_spec, bundle)

    monkeypatch.setattr(p7_bench_score, "check_setup_conformance", spy)
    jar = resolve_test_healthy_jar(tmp_path, monkeypatch)
    receipt = rehearse_evidence_contract(
        repo_root=ROOT,
        case_ids=R7_CASE_PAIRS[group],
        scratch_dir=tmp_path / "e",
        healthy_jar=jar,
    )
    assert calls == list(R7_CASE_PAIRS[group])
    for case in receipt["cases"]:
        assert case["setup_conformance_check"] == {"valid": True, "reason": "OK"}


@pytest.mark.parametrize(
    ("group", "mutation", "expected_reason"),
    [
        ("r7a", "omit_kind", "MISSING_JAR_BUILD_PROVENANCE"),
        ("r7e", "omit_kind", "MISSING_JAR_BUILD_PROVENANCE"),
        ("r7e", "image_digest", "MISSING_MAVEN_BUILD_PROVENANCE"),
        ("r7e", "mutant_equals_healthy", "MUTANT_JAR_NOT_REBUILT"),
    ],
)
def test_rehearsal_fails_closed_when_scorer_setup_conformance_rejects(
    group: str,
    mutation: str,
    expected_reason: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    require_git_metadata()
    from tools.meterproof import p7_bench_score

    original = p7_bench_score.check_setup_conformance

    def corrupt(case_spec: dict, bundle: dict) -> tuple[bool, str]:
        setup = bundle["setup_conformance"]
        jar_provenance = setup["jar_build_provenance"]
        if mutation == "omit_kind":
            jar_provenance.pop("kind", None)
        elif mutation == "image_digest":
            jar_provenance["image_digest_sha256"] = "not-a-64-hex-digest"
        else:
            setup["jar_sha256"] = setup["healthy_jar_sha256"]
            jar_provenance["jar_sha256"] = setup["healthy_jar_sha256"]
        return original(case_spec, bundle)

    monkeypatch.setattr(p7_bench_score, "check_setup_conformance", corrupt)
    jar = resolve_test_healthy_jar(tmp_path, monkeypatch)
    with pytest.raises(
        ValueError,
        match=f"setup conformance rehearsal failed: {expected_reason}",
    ):
        rehearse_evidence_contract(
            repo_root=ROOT,
            case_ids=R7_CASE_PAIRS[group],
            scratch_dir=tmp_path / "e",
            healthy_jar=jar,
        )
