"""Failing-first controls for P7's no-write pre-C4 admission rehearsal."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from tests.unit._p7_git_test_support import require_git_metadata
from tools.meterproof import p7_bench_run as runner
from tools.meterproof.p7_bench_routes import R7_CASE_PAIRS


@pytest.fixture
def admission_case(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> dict[str, Any]:
    protected_root = tmp_path / ".meterproof"
    invocation_root = protected_root / "wave09/09a/p7.2/feasibility/probe-r7/r7a-attempt-5/r7a"
    h16 = invocation_root / "h16"
    uv_environment = h16 / "uv-env"
    uv_cache = h16 / "uv-cache"
    uv_environment.mkdir(parents=True)
    uv_cache.mkdir()
    out_dir = invocation_root / "runner"
    healthy_jar = tmp_path / "healthy.jar"
    healthy_jar.write_bytes(b"frozen healthy jar fixture")
    jar_manifest = tmp_path / "healthy-jar.json"
    jar_manifest.write_text(
        json.dumps({"sha256": hashlib.sha256(healthy_jar.read_bytes()).hexdigest()}),
        encoding="utf-8",
    )
    monkeypatch.setattr(runner, "DEFAULT_PROTECTED_ROOT", protected_root, raising=False)
    monkeypatch.setattr(runner, "DEFAULT_HEALTHY_JAR", healthy_jar)
    monkeypatch.setattr(runner, "DEFAULT_HEALTHY_JAR_MANIFEST", jar_manifest)

    env = {
        "UV_PROJECT_ENVIRONMENT": str(uv_environment),
        "UV_CACHE_DIR": str(uv_cache),
        "PYTHONDONTWRITEBYTECODE": "1",
        "METERPROOF_P5_ARTIFACTS": str(h16 / "p5-artifacts"),
        "METERPROOF_P5_DATABASE_URL": (
            "postgresql://meterproof_local:meterproof_local_only@127.0.0.1:54339/meterproof"
        ),
        "METERPROOF_P5_CONNECTOR": "mp_r7a_a5_connector",
        "METERPROOF_P5_SLOT": "mp_r7a_a5_slot",
        "METERPROOF_P4_CUT_REGISTRY": str(h16 / "p4/cdc-cut-registry.sqlite3"),
        "METERPROOF_WAVE06_ARTIFACTS": str(h16 / "wave06-artifacts"),
        "METERPROOF_P6_ARTIFACT_ROOT": str(h16 / "p6-artifacts"),
        "METERPROOF_P6_REDIRECT_WRITES": "1",
        "METERPROOF_FLINK_CHECKPOINTS_DIR": str(h16 / "p5-artifacts/flink-checkpoints"),
        "METERPROOF_POSTGRES_PORT": "54339",
        "METERPROOF_CONNECT_PLUGINS_DIR": str(h16 / "p5-artifacts/connect-plugins"),
        "METERPROOF_M2_DIR": str(h16 / "m2-cache"),
        "MYPY_CACHE_DIR": str(h16 / "mypy-cache"),
        "DBT_TARGET_PATH": str(h16 / "dbt-target"),
        "DBT_LOG_PATH": str(h16 / "dbt-logs"),
        "TMP": str(h16 / "runner-tmp"),
        "TEMP": str(h16 / "runner-temp"),
        "TMPDIR": str(h16 / "runner-tmpdir"),
    }
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("METERPROOF_API_CLIENTS_FILE", raising=False)
    monkeypatch.delenv("METERPROOF_DATABASE_URL", raising=False)

    return {
        "labels_path": runner.DEFAULT_LABELS_V2,
        "out_dir": out_dir,
        "mode": "feasibility_probe",
        "case_ids": list(R7_CASE_PAIRS["r7a"]),
        "jar_path": healthy_jar,
        "bootstrap": True,
        "teardown": True,
        "protected_root": protected_root,
        "dry_run": False,
        "admission_only": True,
        "invocation_root": invocation_root,
        "h16": h16,
        "jar_manifest": jar_manifest,
    }


def _admit_runtime(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        runner,
        "admit_locked_runtime",
        lambda **_kwargs: {"admitted": True, "python_patch": "3.13.9"},
    )


def _run_admission(case: dict[str, Any]) -> dict[str, Any]:
    helper_keys = {"invocation_root", "h16", "jar_manifest"}
    return runner.run_benchmark(
        **{key: value for key, value in case.items() if key not in helper_keys}
    )


def _tree_entries(root: Path) -> set[str]:
    return {path.relative_to(root).as_posix() for path in root.rglob("*")}


def test_admission_only_passes_live_gates_and_keeps_out_dir_absent(
    admission_case: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    require_git_metadata()
    _admit_runtime(monkeypatch)
    locked_hash_calls: list[int] = []
    before_entries = _tree_entries(admission_case["invocation_root"])

    def forbidden_live_gate(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("admission-only reached a C4, Docker or case gate")

    for name in (
        "check_disk_reserves",
        "inspect_docker_ownership",
        "sample_docker_stats",
        "verify_local_images",
        "bootstrap_clean_stack",
        "run_supervised_compose_interval",
        "_run_new_fullstack_attempt",
    ):
        monkeypatch.setattr(runner, name, forbidden_live_gate)
    from tools.meterproof import p7_integrity

    monkeypatch.setattr(p7_integrity, "capture_protected_manifest", forbidden_live_gate)

    def capture_hashes(paths: list[Path]) -> dict[str, str]:
        locked_hash_calls.append(len(paths))
        return {"runner-source": "a" * 64}

    monkeypatch.setattr(runner, "capture_locked_hashes", capture_hashes)

    result = _run_admission(admission_case)

    assert result["admission_only"] is True
    assert result["selected_case_ids"] == admission_case["case_ids"]
    assert result["start_protocol_hashes"] == {"runner-source": "a" * 64}
    assert locked_hash_calls and locked_hash_calls[0] > 0
    assert result["r7_admission"]["invocation_id"] == "r7a"
    assert not admission_case["out_dir"].exists()
    assert not (admission_case["h16"] / "runner-tmp").exists()
    assert _tree_entries(admission_case["invocation_root"]) == before_entries


def test_missing_protected_root_refuses_without_out_dir(
    admission_case: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    _admit_runtime(monkeypatch)
    admission_case["protected_root"] = None

    with pytest.raises(ValueError, match="H17 requires --protected-root"):
        _run_admission(admission_case)

    assert not admission_case["out_dir"].exists()


def test_k1_refusal_prints_evidence_without_evidence_path_or_files(
    admission_case: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    evidence = {
        "failure_codes": ["UV_PREFIX_MISMATCH"],
        "failure_details": ["sys.prefix differs from the admitted uv environment"],
        "sys_prefix": "base",
    }
    before_entries = _tree_entries(admission_case["invocation_root"])

    def refuse_runtime(**_kwargs: object) -> dict[str, Any]:
        raise runner.RuntimeEnvironmentNotAdmitted(evidence)

    monkeypatch.setattr(runner, "admit_locked_runtime", refuse_runtime)
    argv = [
        "--labels",
        str(admission_case["labels_path"]),
        "--out-dir",
        str(admission_case["out_dir"]),
        "--mode",
        "feasibility_probe",
        "--case-ids",
        ",".join(admission_case["case_ids"]),
        "--jar",
        str(admission_case["jar_path"]),
        "--protected-root",
        str(admission_case["protected_root"]),
        "--admission-only",
    ]

    native = runner.main(argv)
    output = json.loads(capsys.readouterr().out)

    assert native == 2
    assert output["evidence"] == evidence
    assert "evidence_path" not in output
    assert not admission_case["out_dir"].exists()
    assert _tree_entries(admission_case["invocation_root"]) == before_entries


def test_h16_path_refusal_keeps_out_dir_absent(
    admission_case: dict[str, Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _admit_runtime(monkeypatch)
    monkeypatch.setenv("METERPROOF_P5_ARTIFACTS", str(tmp_path / "outside"))

    with pytest.raises(ValueError, match="outside the fresh invocation root"):
        _run_admission(admission_case)

    assert not admission_case["out_dir"].exists()


def test_manifest_route_refusal_keeps_out_dir_absent(
    admission_case: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    _admit_runtime(monkeypatch)
    admission_case["case_ids"] = ["unknown-case"]

    with pytest.raises(ValueError, match="unknown case_id"):
        _run_admission(admission_case)

    assert not admission_case["out_dir"].exists()


def test_r7_matrix_refusal_keeps_out_dir_absent(
    admission_case: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    _admit_runtime(monkeypatch)
    admission_case["case_ids"] = ["t01-duplicate-redelivery", "t04-app-first"]

    with pytest.raises(ValueError, match="E4 case selection differs"):
        _run_admission(admission_case)

    assert not admission_case["out_dir"].exists()


def test_healthy_jar_identity_refusal_keeps_out_dir_absent(
    admission_case: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    _admit_runtime(monkeypatch)
    admission_case["jar_path"].write_bytes(b"different bytes")

    with pytest.raises(ValueError, match="differs from its frozen identity manifest"):
        _run_admission(admission_case)

    assert not admission_case["out_dir"].exists()


def test_admission_only_cli_success_reports_mode_and_no_output_directory(
    admission_case: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    require_git_metadata()
    _admit_runtime(monkeypatch)
    argv = [
        "--labels",
        str(admission_case["labels_path"]),
        "--out-dir",
        str(admission_case["out_dir"]),
        "--mode",
        "feasibility_probe",
        "--case-ids",
        ",".join(admission_case["case_ids"]),
        "--jar",
        str(admission_case["jar_path"]),
        "--protected-root",
        str(admission_case["protected_root"]),
        "--admission-only",
    ]

    native = runner.main(argv)
    output = json.loads(capsys.readouterr().out)

    assert native == 0
    assert output["ok"] is True
    assert output["admission_only"] is True
    assert not admission_case["out_dir"].exists()
