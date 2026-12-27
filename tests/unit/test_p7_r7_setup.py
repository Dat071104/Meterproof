"""Real offline patch application for every r7 pair, without launching a runner."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from tests.unit._p7_git_test_support import require_git_metadata
from tests.unit._p7_r7_test_support import resolve_test_healthy_jar
from tools.meterproof.p7_bench_routes import ALL_R7_CASE_GROUPS, R7_CASE_PAIRS
from tools.meterproof.p7_bench_run import ROOT
from tools.meterproof.p7_r7_evidence import rehearse_evidence_contract
from tools.meterproof.p7_r7_setup import rehearse_setup_contract


@pytest.mark.parametrize("group", list(ALL_R7_CASE_GROUPS))
def test_all_pair_identities_and_patch_application_offline(
    group: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = subprocess.run
    commands: list[list[str]] = []
    jar = resolve_test_healthy_jar(tmp_path, monkeypatch)

    def git_only(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess:
        assert argv[0:4] == ["git", "-c", "core.longpaths=true", "apply"]
        commands.append(argv)
        return original(argv, **kwargs)

    monkeypatch.setattr(subprocess, "run", git_only)
    receipt = rehearse_setup_contract(
        repo_root=ROOT,
        case_ids=ALL_R7_CASE_GROUPS[group],
        scratch_dir=tmp_path / "s",
        healthy_jar=jar,
    )
    assert receipt["valid"] is True
    assert receipt["scope"] == "offline_setup_identity_only"
    assert receipt["case_executed"] is False
    assert receipt["runner_c4_executed"] is False
    assert receipt["docker_executed"] is False
    assert [c["case_id"] for c in receipt["cases"]] == list(ALL_R7_CASE_GROUPS[group])
    mutants = [c for c in receipt["cases"] if c["mutant_identity"]]
    assert len(commands) == 2 * len(mutants)
    for case in mutants:
        assert case["scorer_patch_check"] == "OK"
        identity = case["mutant_identity"]
        setup = case["setup_conformance"]
        assert setup["patch_sha256"] == identity["entry"]["patch_sha256"]
        assert setup["patch_lf_sha256"] == identity["patch_lf_sha256"]
        assert (Path(setup["source_root"]) / identity["target"]).is_file()


def test_r7x1b_pair_identities_and_patch_application_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = subprocess.run
    commands: list[list[str]] = []
    jar = resolve_test_healthy_jar(tmp_path, monkeypatch)

    def git_only(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess:
        assert argv[0:4] == ["git", "-c", "core.longpaths=true", "apply"]
        commands.append(argv)
        return original(argv, **kwargs)

    monkeypatch.setattr(subprocess, "run", git_only)
    expected = ("p7-ma-02-unlinked-provider-spend", "t06-sql-wrong-revision-key")
    assert ALL_R7_CASE_GROUPS["r7x1b"] == expected
    receipt = rehearse_setup_contract(
        repo_root=ROOT,
        case_ids=ALL_R7_CASE_GROUPS["r7x1b"],
        scratch_dir=tmp_path / "s",
        healthy_jar=jar,
    )
    assert receipt["valid"] is True
    assert receipt["scope"] == "offline_setup_identity_only"
    assert receipt["case_executed"] is False
    assert receipt["runner_c4_executed"] is False
    assert receipt["docker_executed"] is False
    assert [c["case_id"] for c in receipt["cases"]] == list(expected)
    mutants = [c for c in receipt["cases"] if c["mutant_identity"]]
    assert [c["case_id"] for c in mutants] == ["t06-sql-wrong-revision-key"]
    assert len(commands) == 2 * len(mutants)
    identity = mutants[0]["mutant_identity"]
    assert identity["name"] == "sql-wrong-revision-key"
    assert mutants[0]["scorer_patch_check"] == "OK"
    setup = mutants[0]["setup_conformance"]
    assert setup["patch_sha256"] == identity["entry"]["patch_sha256"]
    assert setup["patch_lf_sha256"] == identity["patch_lf_sha256"]
    assert (Path(setup["source_root"]) / identity["target"]).is_file()
    assert receipt["cases"][0]["mutant_identity"] is None
    assert receipt["cases"][0]["scorer_patch_check"] == "OK"


def test_wrong_healthy_reference_refuses_before_scratch(tmp_path: Path) -> None:
    jar = tmp_path / "wrong.jar"
    jar.write_bytes(b"wrong")
    with pytest.raises(ValueError, match="HEALTHY_JAR_REFERENCE_MISMATCH"):
        rehearse_setup_contract(
            repo_root=ROOT,
            case_ids=R7_CASE_PAIRS["r7a"],
            scratch_dir=tmp_path / "s",
            healthy_jar=jar,
        )
    assert not (tmp_path / "s").exists()


def test_ci_placeholder_healthy_jar_passes_rehearsals_and_rejects_wrong_jar(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    require_git_metadata()
    jar = resolve_test_healthy_jar(tmp_path, monkeypatch, force_placeholder=True)
    assert jar.name == "_ci_frozen_healthy_reference.jar"

    setup_receipt = rehearse_setup_contract(
        repo_root=ROOT,
        case_ids=R7_CASE_PAIRS["r7a"],
        scratch_dir=tmp_path / "s",
        healthy_jar=jar,
    )
    assert setup_receipt["valid"] is True

    evidence_receipt = rehearse_evidence_contract(
        repo_root=ROOT,
        case_ids=R7_CASE_PAIRS["r7e"],
        scratch_dir=tmp_path / "e",
        healthy_jar=jar,
    )
    assert evidence_receipt["valid"] is True

    non_java_evidence_receipt = rehearse_evidence_contract(
        repo_root=ROOT,
        case_ids=R7_CASE_PAIRS["r7a"],
        scratch_dir=tmp_path / "e-non-java",
        healthy_jar=jar,
    )
    assert non_java_evidence_receipt["valid"] is True

    wrong = tmp_path / "wrong.jar"
    wrong.write_bytes(b"wrong")
    with pytest.raises(ValueError, match="HEALTHY_JAR_REFERENCE_MISMATCH"):
        rehearse_setup_contract(
            repo_root=ROOT,
            case_ids=R7_CASE_PAIRS["r7a"],
            scratch_dir=tmp_path / "s-wrong",
            healthy_jar=wrong,
        )
    assert not (tmp_path / "s-wrong").exists()


@pytest.mark.parametrize("field", ["expected_patch_sha256", "expected_patch_lf_sha256"])
def test_real_scorer_patch_checks_reject_wrong_label_identity(tmp_path: Path, field: str) -> None:
    from tools.meterproof.p7_bench_routes import resolve_mutant_identity
    from tools.meterproof.p7_bench_score import check_patch_conformance
    from tools.meterproof.p7_bench_sql import materialize_p7_mutant

    cases = json.loads((ROOT / "docs/benchmark/labels.v2.json").read_text())["cases"]
    case = next(c for c in cases if c["case_id"] == R7_CASE_PAIRS["r7a"][1])
    identity = resolve_mutant_identity(case, repo_root=ROOT)
    setup = materialize_p7_mutant(repository=ROOT, trial=tmp_path / "s", spec=identity["entry"])
    setup["materialized"] = True
    ok, reason = check_patch_conformance({**case, field: "0" * 64}, setup)
    assert not ok and "SHA_MISMATCH" in reason
