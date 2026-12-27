"""Offline unit and causal controls for P7.2 benchmark orchestrator (L1/L8/H16)."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import subprocess
import time
from pathlib import Path
from typing import Any

import pytest

import tools.meterproof.p7_bench_run as p7_runner
from tests.unit._p7_git_test_support import require_git_metadata
from tools.meterproof.p7_bench_run import (
    FEASIBILITY_MAX_CASES,
    LIVE_TIMEOUT_S,
    bind_sql_execution_identity,
    build_setup_conformance,
    build_source_binding,
    capture_locked_hashes,
    validate_h16_env,
    verify_local_images,
    verify_locked_hashes,
)


def _set_h16_env(monkeypatch: pytest.MonkeyPatch, root: Path) -> None:
    import tempfile

    pytest_temp = root.parent / "pytest-private-temp"
    pytest_temp.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(tempfile, "tempdir", str(pytest_temp))
    paths = {
        "METERPROOF_P5_ARTIFACTS": root / "p5-artifacts",
        "METERPROOF_P4_CUT_REGISTRY": root / "cut-registry.sqlite3",
        "METERPROOF_WAVE06_ARTIFACTS": root / "wave06-artifacts",
        "METERPROOF_P6_ARTIFACT_ROOT": root / "p6-artifacts",
        "METERPROOF_FLINK_CHECKPOINTS_DIR": root / "flink-checkpoints",
        "UV_PROJECT_ENVIRONMENT": root / "uv-env",
        "UV_CACHE_DIR": root / "uv-cache",
        "METERPROOF_CONNECT_PLUGINS_DIR": root / "connect-plugins",
        "METERPROOF_M2_DIR": root / "m2",
        "MYPY_CACHE_DIR": root / "mypy-cache",
        "DBT_TARGET_PATH": root / "dbt-target",
        "DBT_LOG_PATH": root / "dbt-logs",
        "TMP": root / "tmp",
        "TEMP": root / "temp",
        "TMPDIR": root / "tmpdir",
    }
    for name, path in paths.items():
        monkeypatch.setenv(name, str(path))
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")
    monkeypatch.setenv("METERPROOF_P6_REDIRECT_WRITES", "1")
    monkeypatch.setenv(
        "METERPROOF_P5_DATABASE_URL", "postgresql://user:pass@127.0.0.1:54339/meterproof_p7"
    )
    monkeypatch.setenv("METERPROOF_POSTGRES_PORT", "54339")
    monkeypatch.setenv("METERPROOF_P5_CONNECTOR", "meterproof-wave09-connector")
    monkeypatch.setenv("METERPROOF_P5_SLOT", "meterproof_wave09_slot")


def test_h16_env_rejects_missing_or_frozen_wave_roots(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for var in (
        "METERPROOF_P5_ARTIFACTS",
        "METERPROOF_P5_DATABASE_URL",
        "METERPROOF_P5_CONNECTOR",
        "METERPROOF_P5_SLOT",
        "METERPROOF_P4_CUT_REGISTRY",
        "METERPROOF_WAVE06_ARTIFACTS",
        "METERPROOF_P6_ARTIFACT_ROOT",
        "METERPROOF_P6_REDIRECT_WRITES",
        "METERPROOF_FLINK_CHECKPOINTS_DIR",
        "METERPROOF_POSTGRES_PORT",
        "UV_PROJECT_ENVIRONMENT",
        "UV_CACHE_DIR",
        "PYTHONDONTWRITEBYTECODE",
        "METERPROOF_CONNECT_PLUGINS_DIR",
        "METERPROOF_M2_DIR",
        "MYPY_CACHE_DIR",
        "DBT_TARGET_PATH",
        "DBT_LOG_PATH",
        "TMP",
        "TEMP",
        "TMPDIR",
    ):
        monkeypatch.delenv(var, raising=False)

    with pytest.raises(ValueError, match="H16"):
        validate_h16_env(tmp_path)

    _set_h16_env(monkeypatch, tmp_path / "env-missing-route")
    monkeypatch.delenv("METERPROOF_WAVE06_ARTIFACTS")
    with pytest.raises(ValueError, match="METERPROOF_WAVE06_ARTIFACTS"):
        validate_h16_env(tmp_path)

    # Reject frozen wave07b even when all vars set
    _set_h16_env(monkeypatch, tmp_path / "env-invalid")
    monkeypatch.setenv("METERPROOF_P5_ARTIFACTS", "D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b")
    with pytest.raises(ValueError, match="wave07b"):
        validate_h16_env(tmp_path)

    # Fresh wave09 destination succeeds
    _set_h16_env(monkeypatch, tmp_path / "env-fresh")
    fresh_art = tmp_path / "env-fresh" / "p5-artifacts"
    env_cfg = validate_h16_env(tmp_path)
    assert env_cfg["artifacts_dir"] == str(fresh_art.resolve())


def test_protocol_lock_tamper_aborts_before_scoring(tmp_path: Path) -> None:
    target = tmp_path / "labels.v2.json"
    target.write_text('{"schema": "v2"}\n', encoding="utf-8")
    locked = capture_locked_hashes([target])
    assert verify_locked_hashes([target], locked)["matched"] is True

    # Mid-run tamper triggers protocol mismatch
    target.write_text('{"schema": "tampered"}\n', encoding="utf-8")
    res = verify_locked_hashes([target], locked)
    assert res["matched"] is False
    assert "labels.v2.json" in res["mismatches"][0]


def test_locked_protocol_includes_protocol_v2_and_deviations() -> None:
    from tools.meterproof.p7_bench_routes import route_lock_inventory
    from tools.meterproof.p7_bench_run import (
        DEFAULT_LABELS_V2,
        LOCKED_PROTOCOL_RELPATHS,
        ROOT,
        locked_protocol_paths,
    )

    assert DEFAULT_LABELS_V2 == ROOT / "docs" / "benchmark" / "labels.v2.json"
    assert "docs/benchmark/PROTOCOL_v2.md" in LOCKED_PROTOCOL_RELPATHS
    assert "docs/benchmark/DEVIATIONS.md" in LOCKED_PROTOCOL_RELPATHS
    relative = {
        path.relative_to(ROOT).as_posix()
        for path in locked_protocol_paths(ROOT, route_lock_inventory())
    }
    assert "docs/benchmark/PROTOCOL_v2.md" in relative
    assert "docs/benchmark/DEVIATIONS.md" in relative


@pytest.mark.parametrize(
    "relpath",
    ["docs/benchmark/PROTOCOL_v2.md", "docs/benchmark/DEVIATIONS.md"],
)
def test_locked_protocol_v2_docs_drift_and_missing_controls(tmp_path: Path, relpath: str) -> None:
    from tools.meterproof.p7_bench_run import LOCKED_PROTOCOL_RELPATHS, ROOT

    assert relpath in LOCKED_PROTOCOL_RELPATHS
    source = ROOT / relpath
    assert source.is_file()

    target = tmp_path / Path(relpath).name
    target.write_bytes(source.read_bytes())
    locked = capture_locked_hashes([target])
    assert verify_locked_hashes([target], locked)["matched"] is True

    target.write_bytes(source.read_bytes() + b"\nDRIFT\n")
    drift = verify_locked_hashes([target], locked)
    assert drift["matched"] is False
    assert "!=" in drift["mismatches"][0]

    target.unlink()
    missing = verify_locked_hashes([target], locked)
    assert missing["matched"] is False
    assert any("MISSING" in mismatch for mismatch in missing["mismatches"])


def test_m7_sql_execution_identity_keeps_freeze_publication_and_sql_ids_distinct() -> None:
    meta = {
        "execution_id": "b0_123456789abc_1234567890abcdef",
        "run_id": "execution_0123456789abcdef",
        "manifest_run_label": "p7-sv-01-s-4180d95b",
        "manifest_sha256": "a" * 64,
        "price_policy_version": "pol-sv-01",
        "bundle_digest": "b" * 64,
    }
    candidate = dict(meta)
    assert (
        bind_sql_execution_identity(
            meta=meta,
            candidate=candidate,
            publication_run_id="execution_0123456789abcdef",
            manifest_run_label="p7-sv-01-s-4180d95b",
            manifest_sha256="a" * 64,
            price_policy_version="pol-sv-01",
            sealed_bundle_digest="b" * 64,
        )
        == meta["execution_id"]
    )

    # The r6 defect was the publication run echoed as sql_execution_id.
    mislabeled = {**meta, "execution_id": "execution_0123456789abcdef"}
    with pytest.raises(RuntimeError, match="distinct SQL b0 execution ID"):
        bind_sql_execution_identity(
            meta=mislabeled,
            candidate=mislabeled,
            publication_run_id="execution_0123456789abcdef",
            manifest_run_label="p7-sv-01-s-4180d95b",
            manifest_sha256="a" * 64,
            price_policy_version="pol-sv-01",
            sealed_bundle_digest="b" * 64,
        )


def test_local_image_preflight_refuses_missing_pinned_image_without_pull(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    compose = tmp_path / "infra" / "compose" / "compose.yaml"
    compose.parent.mkdir(parents=True)
    compose.write_text(
        "services:\n  db:\n    image: example/postgres@sha256:" + "a" * 64 + "\n",
        encoding="utf-8",
    )
    calls: list[list[str]] = []

    def fake_run(args: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(args)
        if "example/postgres@sha256:" in " ".join(args):
            return subprocess.CompletedProcess(args, 1, "", "missing")
        return subprocess.CompletedProcess(args, 0, "sha256:local", "")

    monkeypatch.setattr("tools.meterproof.p7_bench_run.subprocess.run", fake_run)
    with pytest.raises(FileNotFoundError, match="pulls are disabled"):
        verify_local_images(tmp_path)
    assert calls
    assert all(call[1:3] == ["image", "inspect"] for call in calls)


def test_feasibility_probe_cap_and_setup_conformance(tmp_path: Path) -> None:
    assert FEASIBILITY_MAX_CASES == 2

    jar = tmp_path / "healthy.jar"
    jar.write_bytes(b"healthy-jar-bytes")
    jar_sha = hashlib.sha256(jar.read_bytes()).hexdigest()

    case_spec: dict[str, Any] = {
        "case_id": "p7-sv-01-single-success",
        "mutant_name": None,
        "expected_patch_sha256": None,
        "setup_expectations": {"requires_healthy_jar": True, "expected_jar_sha256": jar_sha},
    }
    setup = build_setup_conformance(
        case_spec=case_spec,
        source_binding=build_source_binding("a" * 40, "b" * 40, {"labels.v2.json": "d" * 64}),
        jar_path=jar,
        healthy_jar_sha256=jar_sha,
        protocol_hashes_matched=True,
        materialization=None,
        jar_build_provenance={
            "kind": "frozen-reference",
            "reference_manifest": "tests/fixture-jar.json",
            "reference_manifest_sha256": "d" * 64,
        },
    )
    assert setup["valid"] is True
    assert setup["jar_sha256"] == jar_sha
    assert setup["materialized"] is False

    # Missing materialization on mutant case sets valid=False
    mutant_spec: dict[str, Any] = {
        "case_id": "p7-mnv-02-sql-closed-end-covered",
        "mutant_name": "sql-closed-end",
        "expected_patch_sha256": "c" * 64,
        "setup_expectations": {"requires_healthy_jar": True, "expected_jar_sha256": jar_sha},
    }
    bad_setup = build_setup_conformance(
        case_spec=mutant_spec,
        source_binding=build_source_binding("a" * 40, "b" * 40, {"labels.v2.json": "d" * 64}),
        jar_path=jar,
        healthy_jar_sha256=jar_sha,
        protocol_hashes_matched=True,
        materialization=None,
        jar_build_provenance={
            "kind": "frozen-reference",
            "reference_manifest": "tests/fixture-jar.json",
            "reference_manifest_sha256": "d" * 64,
        },
    )
    assert bad_setup["valid"] is False
    assert "MATERIALIZATION" in bad_setup["reason"]


def test_setup_conformance_binds_explicit_mutant_catalogue_parent_and_patch(tmp_path: Path) -> None:
    jar = tmp_path / "mutant.jar"
    jar.write_bytes(b"mutant jar")
    identity = {
        "catalogue_path": "tests/mutation/p5_mutants.json",
        "catalogue_sha256": "1" * 64,
        "entry_sha256": "2" * 64,
        "parent_file_sha256": "3" * 64,
        "patch_path": "tests/mutation/flink-skip-supersede.patch",
        "patch_sha256": "4" * 64,
        "patch_lf_sha256": "5" * 64,
        "executed_tree_sha256": "6" * 64,
        "executed_file_sha256": "7" * 64,
    }
    result = build_setup_conformance(
        case_spec={"case_id": "t07-flink-skip-supersede", "mutant_name": "flink-skip-supersede"},
        source_binding=build_source_binding("a" * 40, "b" * 40, {"route.py": "c" * 64}),
        jar_path=jar,
        healthy_jar_sha256="8" * 64,
        protocol_hashes_matched=True,
        materialization=identity,
        jar_build_provenance={"kind": "java-mutant-offline"},
    )
    assert result["valid"] is True
    assert result["mutant_identity"] == {
        key: identity[key]
        for key in (
            "catalogue_path",
            "catalogue_sha256",
            "entry_sha256",
            "parent_file_sha256",
            "patch_path",
            "patch_sha256",
            "patch_lf_sha256",
        )
    }


def test_run_benchmark_retains_single_failed_attempt_and_enforces_l8_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    require_git_metadata()
    import tools.meterproof.p7_bench_run as mod

    _set_h16_env(monkeypatch, tmp_path / "env")

    jar = tmp_path / "healthy.jar"
    jar.write_bytes(b"healthy")

    # Reject > 2 cases in feasibility_probe mode (L8)
    with pytest.raises(ValueError, match="FEASIBILITY_PROBE"):
        mod.run_benchmark(
            labels_path=Path("docs/benchmark/labels.v2.json"),
            out_dir=tmp_path / "out-cap",
            mode="feasibility_probe",
            case_ids=[
                "p7-sv-01-single-success",
                "p7-sv-02-zero-cost-free",
                "p7-mnv-02-sql-closed-end-covered",
            ],
            jar_path=jar,
            bootstrap=False,
            teardown=False,
        )

    calls = {"n": 0}

    def fake_attempt(**_kwargs: Any) -> dict[str, Any]:
        calls["n"] += 1
        raise RuntimeError("deterministic orchestration failure")

    monkeypatch.setattr(mod, "_run_new_fullstack_attempt", fake_attempt)
    out = tmp_path / "probe-out"
    with pytest.raises(RuntimeError, match="exhausted 1 attempt"):
        mod.run_benchmark(
            labels_path=Path("docs/benchmark/labels.v2.json"),
            out_dir=out,
            mode="feasibility_probe",
            case_ids=["p7-sv-01-single-success"],
            jar_path=jar,
            bootstrap=False,
            teardown=False,
        )
    assert calls["n"] == 1
    attempt_root = out / "cases" / "p7-sv-01-single-success" / "attempts"
    assert (attempt_root / "attempt-1" / "failure.log").is_file()
    assert not (attempt_root / "attempt-2").exists()
    partial = json.loads((out / "run_summary.partial.json").read_text(encoding="utf-8"))
    assert len(partial["attempt_history"]) == 1
    assert partial["attempt_history"][0]["status"] == "FAILED"


def test_full_primary_dry_run_registers_all_cases_in_exact_manifest_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    require_git_metadata()
    import tools.meterproof.p7_bench_run as mod

    _set_h16_env(monkeypatch, tmp_path / "env")
    labels = json.loads(Path("docs/benchmark/labels.v2.json").read_text(encoding="utf-8"))
    primary_ids = [
        case["case_id"]
        for case in labels["cases"]
        if case.get("primary_cohort_eligible") and case.get("independent_accuracy_unit")
    ]
    result = mod.run_benchmark(
        labels_path=Path("docs/benchmark/labels.v2.json"),
        out_dir=tmp_path / "cohort-preflight",
        mode="cohort",
        case_ids=primary_ids,
        bootstrap=False,
        teardown=False,
        dry_run=True,
    )
    assert result["route_preflight"]["registration_only"] is True
    assert result["route_preflight"]["unsupported"] == []
    assert result["selected_case_ids"] == primary_ids


def test_runner_refuses_existing_evidence_directory_without_overwrite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import tools.meterproof.p7_bench_run as mod

    _set_h16_env(monkeypatch, tmp_path / "env")
    jar = tmp_path / "healthy.jar"
    jar.write_bytes(b"healthy")
    out = tmp_path / "probe-existing"
    out.mkdir()
    sentinel = out / "keep.log"
    sentinel.write_text("retained evidence", encoding="utf-8")

    def forbidden_attempt(**_kwargs: Any) -> dict[str, Any]:
        raise AssertionError("existing evidence directory reached the case runner")

    monkeypatch.setattr(mod, "_run_new_fullstack_attempt", forbidden_attempt)
    with pytest.raises(FileExistsError, match="Refusing to reuse"):
        mod.run_benchmark(
            labels_path=Path("docs/benchmark/labels.v2.json"),
            out_dir=out,
            mode="feasibility_probe",
            case_ids=["p7-sv-01-single-success"],
            jar_path=jar,
            bootstrap=False,
            teardown=False,
        )
    assert sentinel.read_text(encoding="utf-8") == "retained evidence"


def test_cohort_preflight_registers_all_routes_without_bootstrap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    require_git_metadata()
    import tools.meterproof.p7_bench_run as mod

    _set_h16_env(monkeypatch, tmp_path / "env")
    jar = tmp_path / "healthy.jar"
    jar.write_bytes(b"healthy")
    labels = json.loads(Path("docs/benchmark/labels.v2.json").read_text(encoding="utf-8"))
    primary_ids = [
        case["case_id"]
        for case in labels["cases"]
        if case.get("primary_cohort_eligible") and case.get("independent_accuracy_unit")
    ]
    bootstrap_called = False

    def fake_bootstrap(**_kwargs: Any) -> None:
        nonlocal bootstrap_called
        bootstrap_called = True

    monkeypatch.setattr(mod, "bootstrap_clean_stack", fake_bootstrap)
    result = mod.run_benchmark(
        labels_path=Path("docs/benchmark/labels.v2.json"),
        out_dir=tmp_path / "cohort-out",
        mode="cohort",
        case_ids=primary_ids,
        jar_path=jar,
        bootstrap=True,
        teardown=False,
        dry_run=True,
    )
    assert bootstrap_called is False
    assert result["route_preflight"]["unsupported"] == []
    assert result["route_preflight"]["primary_count"] == 29


def test_live_group_uses_p2_supervisor_with_deadline_and_resource_samples(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    require_git_metadata()
    import tools.meterproof.p7_bench_run as mod

    protected = tmp_path / ".meterproof"
    out = protected / "wave09" / "probe"
    _set_h16_env(monkeypatch, out.parent / "h16")
    jar = tmp_path / "healthy.jar"
    jar.write_bytes(b"healthy")
    manifest = json.loads(Path("docs/benchmark/labels.v2.json").read_text(encoding="utf-8"))
    spec = next(c for c in manifest["cases"] if c["case_id"] == "p7-sv-01-single-success")
    monkeypatch.setattr(
        mod,
        "_run_new_fullstack_attempt",
        lambda **_kwargs: {
            "case_id": spec["case_id"],
            "manifest_entry": spec,
            "bundle": {"binding": {"origin": "SYNTHETIC", "shared_case_wall_seconds": 1.0}},
            "score": {
                "setup_status": "VALID",
                "realized_sql_fact_correctness": "CORRECT",
                "realized_sql_flink_agreement": "AGREE",
                "predicted_vs_realized_match": True,
            },
            "evaluations": {
                "B0": {"decision": "ACCEPT", "eval_wall_ms": 0.1},
                "B1": {"decision": "ACCEPT", "eval_wall_ms": 0.1},
                "B2": {"decision": "ACCEPT", "eval_wall_ms": 0.1},
                "METERPROOF": {
                    "decision": "ACCEPT",
                    "publication_outcome": "PUBLISHED",
                    "defect_detected": False,
                    "localized_tuples": [],
                    "core_db_lookup_ms": 0.1,
                    "eval_wall_ms": 0.1,
                },
            },
        },
    )
    monkeypatch.setattr(
        mod,
        "check_disk_reserves",
        lambda _root: {"host_free_bytes": 4_000_000_000, "docker_free_bytes": 4_000_000_000},
    )
    empty_ownership = {
        "meterproof_containers": [],
        "meterproof_volumes": [],
        "dataforge_containers": [{"name": "dataforge-postgres", "status": "healthy"}],
    }
    monkeypatch.setattr(mod, "inspect_docker_ownership", lambda: empty_ownership)
    monkeypatch.setattr(mod, "verify_local_images", lambda *_args, **_kwargs: ["pinned-image"])
    monkeypatch.setattr(
        mod,
        "sample_docker_stats",
        lambda: {"containers": [], "aggregate_memory_bytes": 0, "oom_killed_any": False},
    )
    calls: list[dict[str, Any]] = []

    def fake_supervisor(
        **kwargs: Any,
    ) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
        calls.append(kwargs)
        samples = [{"aggregate_memory_bytes": 123, "oom_killed_any": False}]
        result = kwargs["work_fn"](time.monotonic() + 60, samples)
        kwargs["teardown_fn"]()
        return result, {"integrity_match": True, "diff_count": 0}, samples

    monkeypatch.setattr(mod, "run_supervised_compose_interval", fake_supervisor)
    monkeypatch.setattr(
        mod,
        "admit_locked_runtime",
        lambda **_kwargs: {"admitted": True, "python_patch": "3.13.9"},
    )
    summary = mod.run_benchmark(
        labels_path=Path("docs/benchmark/labels.v2.json"),
        out_dir=out,
        mode="feasibility_probe",
        case_ids=["p7-sv-01-single-success"],
        jar_path=jar,
        bootstrap=False,
        teardown=False,
        protected_root=protected,
    )
    assert len(calls) == 1
    assert calls[0]["group_timeout_s"] == LIVE_TIMEOUT_S
    assert calls[0]["protected_root"] == protected
    assert summary["selected_case_ids"] == ["p7-sv-01-single-success"]
    assert (
        json.loads((out / "resource-samples.json").read_text(encoding="utf-8"))[0][
            "aggregate_memory_bytes"
        ]
        == 123
    )


def _admission_protected_fixture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Any, Path, Path, Path, list[str]]:
    import tools.meterproof.p7_bench_run as mod

    protected = tmp_path / ".meterproof"
    out = protected / "wave09" / "09a" / "p7.2" / "cohort" / "runner"
    _set_h16_env(monkeypatch, out.parent / "h16")
    healthy_jar = tmp_path / "healthy.jar"
    healthy_jar.write_bytes(b"frozen-healthy-jar")
    manifest = tmp_path / "frozen_flink_jar_identity.v1.json"
    manifest.write_text(
        json.dumps({"sha256": hashlib.sha256(healthy_jar.read_bytes()).hexdigest()}),
        encoding="utf-8",
    )
    monkeypatch.setattr(mod, "DEFAULT_PROTECTED_ROOT", protected)
    monkeypatch.setattr(mod, "DEFAULT_HEALTHY_JAR", healthy_jar)
    monkeypatch.setattr(mod, "DEFAULT_HEALTHY_JAR_MANIFEST", manifest)
    monkeypatch.setattr(
        mod,
        "admit_locked_runtime",
        lambda **_kwargs: {"admitted": True, "python_patch": "3.13.9"},
    )
    labels = json.loads(Path("docs/benchmark/labels.v2.json").read_text(encoding="utf-8"))
    primary_ids = [
        case["case_id"]
        for case in labels["cases"]
        if case.get("primary_cohort_eligible") and case.get("independent_accuracy_unit")
    ]
    return mod, protected, out, healthy_jar, primary_ids


def test_cohort_admission_unlock_allows_clean_cohort_with_14400_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    require_git_metadata()
    mod, protected, out, healthy_jar, primary_ids = _admission_protected_fixture(
        tmp_path, monkeypatch
    )
    assert len(primary_ids) == 29
    assert mod.COHORT_LIVE_TIMEOUT_S == 14400

    receipt = mod.run_benchmark(
        labels_path=Path("docs/benchmark/labels.v2.json"),
        out_dir=out,
        mode="cohort",
        case_ids=primary_ids,
        jar_path=healthy_jar,
        bootstrap=True,
        teardown=True,
        protected_root=protected,
        admission_only=True,
    )

    assert receipt["mode"] == "COHORT"
    assert receipt["r7_admission"] == {
        "mode": "CONFIRMATORY_COHORT",
        "admitted": True,
        "selected_case_count": 29,
        "timeout_seconds": 14400,
    }


@pytest.mark.parametrize(
    ("bootstrap", "teardown"),
    [(False, True), (True, False), (False, False)],
)
def test_cohort_admission_fails_closed_without_bootstrap_and_teardown(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    bootstrap: bool,
    teardown: bool,
) -> None:
    mod, protected, out, healthy_jar, primary_ids = _admission_protected_fixture(
        tmp_path, monkeypatch
    )

    with pytest.raises(ValueError, match="COHORT_ADMISSION"):
        mod.run_benchmark(
            labels_path=Path("docs/benchmark/labels.v2.json"),
            out_dir=out,
            mode="cohort",
            case_ids=primary_ids,
            jar_path=healthy_jar,
            bootstrap=bootstrap,
            teardown=teardown,
            protected_root=protected,
            admission_only=True,
        )


def test_feasibility_probe_unknown_invocation_still_rejected_by_r7_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod, protected, _out, healthy_jar, _primary_ids = _admission_protected_fixture(
        tmp_path, monkeypatch
    )
    unknown_out = protected / "wave09" / "09a" / "p7.2" / "feasibility" / "not-r7" / "runner"
    _set_h16_env(monkeypatch, unknown_out.parent / "h16")

    with pytest.raises(ValueError, match="committed r7 matrix"):
        mod.run_benchmark(
            labels_path=Path("docs/benchmark/labels.v2.json"),
            out_dir=unknown_out,
            mode="feasibility_probe",
            case_ids=["p7-sv-01-single-success"],
            jar_path=healthy_jar,
            bootstrap=True,
            teardown=True,
            protected_root=protected,
            admission_only=True,
        )


@pytest.mark.parametrize(
    ("mode", "expected_timeout", "expected_fragment"),
    [("feasibility_probe", 3600, "60-minute"), ("cohort", 14400, "4-hour")],
)
def test_group_timeout_and_deadline_message_follow_active_mode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    expected_timeout: int,
    expected_fragment: str,
) -> None:
    require_git_metadata()
    import tools.meterproof.p7_bench_run as mod

    protected = tmp_path / ".meterproof"
    out = protected / "wave09" / "timeout" / mode / "runner"
    _set_h16_env(monkeypatch, out.parent / "h16")
    jar = tmp_path / "healthy.jar"
    jar.write_bytes(b"healthy")
    labels = json.loads(Path("docs/benchmark/labels.v2.json").read_text(encoding="utf-8"))
    primary_ids = [
        case["case_id"]
        for case in labels["cases"]
        if case.get("primary_cohort_eligible") and case.get("independent_accuracy_unit")
    ]
    case_ids = primary_ids if mode == "cohort" else ["p7-sv-01-single-success"]
    monkeypatch.setattr(
        mod,
        "check_disk_reserves",
        lambda _root: {"host_free_bytes": 4_000_000_000, "docker_free_bytes": 4_000_000_000},
    )
    monkeypatch.setattr(
        mod,
        "inspect_docker_ownership",
        lambda: {
            "meterproof_containers": [],
            "meterproof_volumes": [],
            "dataforge_containers": [{"name": "dataforge-postgres", "status": "healthy"}],
        },
    )
    monkeypatch.setattr(mod, "verify_local_images", lambda *_args, **_kwargs: ["pinned-image"])
    monkeypatch.setattr(
        mod,
        "sample_docker_stats",
        lambda: {"containers": [], "aggregate_memory_bytes": 0, "oom_killed_any": False},
    )
    monkeypatch.setattr(
        mod,
        "admit_locked_runtime",
        lambda **_kwargs: {"admitted": True, "python_patch": "3.13.9"},
    )
    captured: dict[str, Any] = {}

    def fake_supervisor(
        **kwargs: Any,
    ) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
        captured.update(kwargs)
        kwargs["work_fn"](time.monotonic() - 1.0, [])
        raise AssertionError("expired deadline must abort before bootstrap")

    monkeypatch.setattr(mod, "run_supervised_compose_interval", fake_supervisor)

    with pytest.raises(TimeoutError, match=f"H18 .*{expected_timeout}.*bootstrap") as failure:
        mod.run_benchmark(
            labels_path=Path("docs/benchmark/labels.v2.json"),
            out_dir=out,
            mode=mode,
            case_ids=case_ids,
            jar_path=jar,
            bootstrap=True,
            teardown=True,
            protected_root=protected,
        )

    assert captured["group_timeout_s"] == expected_timeout
    assert expected_fragment in str(failure.value)
    assert "deadline" in str(failure.value)


def _locked_runtime_fixture(tmp_path: Path) -> dict[str, Any]:
    prefix = tmp_path / "uv-env"
    executable = prefix / "Scripts" / "python.exe"
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b"test interpreter marker")
    versions = {name: "1.2.3" for name in p7_runner.P7_RUNTIME_DISTRIBUTION_SOURCES}
    lock_text = "\n\n".join(
        f'[[package]]\nname = "{name}"\nversion = "{version}"' for name, version in versions.items()
    )
    lock_path = tmp_path / "uv.lock"
    lock_path.write_text(lock_text, encoding="utf-8")

    def distribution_version(name: str) -> str:
        if name not in versions:
            raise importlib.metadata.PackageNotFoundError(name)
        return versions[name]

    return {
        "runner_names": ("p7_new_fullstack", "p7_new_fullstack_sql_mutant"),
        "environ": {"UV_PROJECT_ENVIRONMENT": str(prefix)},
        "executable": str(executable),
        "prefix": str(prefix),
        "version_info": (3, 13, 9),
        "lock_path": lock_path,
        "distribution_version": distribution_version,
        "versions": versions,
    }


def test_locked_runtime_admission_rejects_base_interpreter_prefix(tmp_path: Path) -> None:
    inputs = _locked_runtime_fixture(tmp_path)
    inputs["prefix"] = str(tmp_path / "miniconda-base")

    with pytest.raises(p7_runner.RuntimeEnvironmentNotAdmitted) as failure:
        p7_runner.admit_locked_runtime(
            **{key: value for key, value in inputs.items() if key != "versions"}
        )

    assert "UV_PREFIX_MISMATCH" in failure.value.evidence["failure_codes"]
    assert failure.value.evidence["sys_executable"] == inputs["executable"]
    assert (
        failure.value.evidence["uv_project_environment"]
        == inputs["environ"]["UV_PROJECT_ENVIRONMENT"]
    )


def test_locked_runtime_admission_rejects_missing_dbt_core_metadata(tmp_path: Path) -> None:
    inputs = _locked_runtime_fixture(tmp_path)
    inputs["versions"].pop("dbt-core")

    with pytest.raises(p7_runner.RuntimeEnvironmentNotAdmitted) as failure:
        p7_runner.admit_locked_runtime(
            **{key: value for key, value in inputs.items() if key != "versions"}
        )

    checked = {item["name"]: item for item in failure.value.evidence["checked_distributions"]}
    assert "DISTRIBUTION_NOT_INSTALLED" in failure.value.evidence["failure_codes"]
    assert checked["dbt-core"]["observed_version"] is None


def test_locked_runtime_admission_rejects_distribution_version_drift(tmp_path: Path) -> None:
    inputs = _locked_runtime_fixture(tmp_path)
    inputs["versions"]["psycopg"] = "9.9.9"

    with pytest.raises(p7_runner.RuntimeEnvironmentNotAdmitted) as failure:
        p7_runner.admit_locked_runtime(
            **{key: value for key, value in inputs.items() if key != "versions"}
        )

    assert "DISTRIBUTION_VERSION_MISMATCH" in failure.value.evidence["failure_codes"]


def test_locked_runtime_admission_rejects_python_patch_drift(tmp_path: Path) -> None:
    inputs = _locked_runtime_fixture(tmp_path)
    inputs["version_info"] = (3, 13, 10)

    with pytest.raises(p7_runner.RuntimeEnvironmentNotAdmitted) as failure:
        p7_runner.admit_locked_runtime(
            **{key: value for key, value in inputs.items() if key != "versions"}
        )

    assert "PYTHON_PATCH_MISMATCH" in failure.value.evidence["failure_codes"]


def test_locked_runtime_admission_accepts_exact_uv_environment(tmp_path: Path) -> None:
    inputs = _locked_runtime_fixture(tmp_path)

    receipt = p7_runner.admit_locked_runtime(
        **{key: value for key, value in inputs.items() if key != "versions"}
    )

    assert receipt["admitted"] is True
    assert receipt["python_patch"] == "3.13.9"
    assert {item["name"] for item in receipt["checked_distributions"]} == set(
        p7_runner.P7_RUNTIME_DISTRIBUTION_SOURCES
    )


def test_live_run_refuses_environment_before_c4_or_docker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    protected = tmp_path / ".meterproof"
    out = protected / "wave09" / "invocation" / "runner"
    _set_h16_env(monkeypatch, out.parent / "h16")
    monkeypatch.setattr(p7_runner.sys, "prefix", str(tmp_path / "base-interpreter"))
    calls: list[str] = []
    for name in (
        "check_disk_reserves",
        "inspect_docker_ownership",
        "verify_local_images",
        "sample_docker_stats",
        "run_supervised_compose_interval",
    ):
        monkeypatch.setattr(
            p7_runner,
            name,
            lambda *args, _name=name, **kwargs: calls.append(_name),
        )

    with pytest.raises(p7_runner.RuntimeEnvironmentNotAdmitted, match="ENVIRONMENT_NOT_ADMITTED"):
        p7_runner.run_benchmark(
            labels_path=Path("docs/benchmark/labels.v2.json"),
            out_dir=out,
            mode="feasibility_probe",
            case_ids=["p7-sv-01-single-success", "p7-mnv-02-sql-closed-end-covered"],
            bootstrap=True,
            teardown=True,
            protected_root=protected,
        )

    assert calls == []
    evidence = json.loads((out / "runtime-environment-admission.json").read_text(encoding="utf-8"))
    assert evidence["admitted"] is False
    assert "UV_PREFIX_MISMATCH" in evidence["failure_codes"]


def test_cli_returns_nonzero_environment_not_admitted_before_c4_or_docker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    protected = tmp_path / ".meterproof"
    out = protected / "wave09" / "invocation" / "runner"
    _set_h16_env(monkeypatch, out.parent / "h16")
    monkeypatch.setattr(p7_runner.sys, "prefix", str(tmp_path / "base-interpreter"))
    monkeypatch.setattr(
        p7_runner.sys,
        "argv",
        [
            "p7_bench_run",
            "--out-dir",
            str(out),
            "--mode",
            "feasibility_probe",
            "--case-ids",
            "p7-sv-01-single-success,p7-mnv-02-sql-closed-end-covered",
            "--protected-root",
            str(protected),
        ],
    )

    exit_code = p7_runner.main()

    captured = capsys.readouterr()
    assert exit_code != 0
    assert "ENVIRONMENT_NOT_ADMITTED" in captured.out
    evidence = json.loads((out / "runtime-environment-admission.json").read_text(encoding="utf-8"))
    assert evidence["admitted"] is False


def test_h16_accepts_invocation_owned_seeded_uv_cache_and_active_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_h16_env(monkeypatch, tmp_path / "h16")
    prefix = Path(str(tmp_path / "h16" / "uv-env"))
    prefix.mkdir(parents=True)
    cache = Path(str(tmp_path / "h16" / "uv-cache"))
    cache.mkdir(parents=True)
    (cache / "seed-receipt.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(p7_runner.sys, "prefix", str(prefix))

    env_cfg = validate_h16_env(tmp_path)

    assert env_cfg["uv_project_environment"] == str(prefix.resolve())
    assert env_cfg["uv_cache_dir"] == str(cache.resolve())
