"""Offline controls for Java mutant Maven provenance and Windows git longpaths."""

from __future__ import annotations

import copy
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

import tools.meterproof.p7_bench_route_stream as route_stream
from tools.meterproof.p7_bench_routes import resolve_mutant_identity
from tools.meterproof.p7_bench_run import build_setup_conformance
from tools.meterproof.p7_bench_score import check_setup_conformance
from tools.meterproof.p7_bench_sql import materialize_p7_mutant

ROOT = Path(__file__).resolve().parents[2]
CASES = json.loads((ROOT / "docs/benchmark/labels.v2.json").read_text(encoding="utf-8"))["cases"]


def _java_provenance_fixture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[dict[str, Any], dict[str, Any], Path]:
    invocation = tmp_path / "invocation"
    source_root = invocation / "mutant" / "source"
    source_root.mkdir(parents=True)
    build_dir = invocation / "mutant" / "build"
    m2_dir = invocation / "m2-cache"
    m2_dir.mkdir()
    log_dir = invocation / "mutant"
    compose_file = tmp_path / "repo" / "infra" / "compose" / "compose.yaml"
    compose_file.parent.mkdir(parents=True)
    compose_file.write_text("services: {}\n", encoding="utf-8")

    def fake_run_logged(
        command: list[str], *, cwd: Path, log_path: Path, timeout_seconds: int
    ) -> dict[str, Any]:
        log_path.write_text("fixture build log\n", encoding="utf-8")
        if "mvn" in command:
            jar_path = build_dir / "meterproof-flink-candidate-0.1.0.jar"
            jar_path.write_bytes(b"fixture mutant jar")
        return {"native_exit": 0, "log_path": str(log_path)}

    monkeypatch.setattr(route_stream, "_run_logged", fake_run_logged)
    provenance = route_stream.build_java_mutant_jar(
        materialization={"source_root": str(source_root)},
        invocation_root=invocation,
        build_dir=build_dir,
        m2_dir=m2_dir,
        log_dir=log_dir,
        compose_file=compose_file,
        maven_image="maven:3.10-eclipse-temurin-17@sha256:" + "a" * 64,
        effective_paths={},
        deadline_monotonic=float("inf"),
    )
    jar_path = Path(provenance["jar_path"])
    healthy_jar = tmp_path / "healthy.jar"
    healthy_jar.write_bytes(b"healthy jar")
    healthy_sha = hashlib.sha256(healthy_jar.read_bytes()).hexdigest()
    binding = {
        "source_git_sha": "a" * 40,
        "source_tree_sha": "b" * 40,
        "protocol_files_digest_sha256": "c" * 64,
        "protocol_file_hashes": {"unit": "d" * 64},
    }
    case_spec = {
        "case_id": "fixture-java-provenance",
        "setup_expectations": {"expected_jar_sha256": provenance["jar_sha256"]},
    }
    setup = build_setup_conformance(
        case_spec=case_spec,
        source_binding=binding,
        jar_path=jar_path,
        healthy_jar_sha256=healthy_sha,
        protocol_hashes_matched=True,
        materialization=None,
        jar_build_provenance=provenance,
    )
    return provenance, {"setup_conformance": setup, "source_binding": binding}, jar_path


def test_build_java_mutant_jar_provenance_passes_scorer_setup_conformance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    provenance, bundle, _jar_path = _java_provenance_fixture(tmp_path, monkeypatch)
    case_spec = {
        "case_id": "fixture-java-provenance",
        "setup_expectations": {"expected_jar_sha256": provenance["jar_sha256"]},
    }
    assert check_setup_conformance(case_spec, bundle) == (True, "OK")


def test_materialize_p7_mutant_invokes_git_with_core_longpaths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = next(
        item for item in CASES if item["case_id"] == "p7-sd-01-flink-skip-supersede-covered"
    )
    identity = resolve_mutant_identity(case, repo_root=ROOT)
    original = subprocess.run
    commands: list[list[str]] = []

    def capture(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        commands.append(list(argv))
        return original(argv, **kwargs)

    monkeypatch.setattr(subprocess, "run", capture)
    materialized = materialize_p7_mutant(
        repository=ROOT, trial=tmp_path / "trial", spec=identity["entry"]
    )
    assert len(commands) == 2
    for argv in commands:
        assert argv[:4] == ["git", "-c", "core.longpaths=true", "apply"]
    assert materialized["patch_sha256"] == identity["patch_sha256"]


def test_extract_image_digest_sha256_accepts_tagged_image_and_lowercases() -> None:
    digest = "abcdef0123456789" * 4
    image = f"maven:3.10-eclipse-temurin-17@sha256:{digest.upper()}"
    assert route_stream.extract_image_digest_sha256(image) == digest


@pytest.mark.parametrize(
    "image",
    [
        "",
        "maven:3.10-eclipse-temurin-17",
        "maven@sha256:",
        "maven@sha256:" + "a" * 63,
        "maven@sha256:" + "a" * 65,
        "maven@sha256:" + "g" * 64,
        "maven@sha256:" + "a" * 64 + "@sha256:" + "b" * 64,
    ],
)
def test_extract_image_digest_sha256_fails_closed_on_invalid_or_missing_digest(
    image: str,
) -> None:
    with pytest.raises(ValueError, match="MAVEN_IMAGE_DIGEST_MISSING_OR_INVALID"):
        route_stream.extract_image_digest_sha256(image)


def test_compute_build_command_sha256_uses_canonical_json() -> None:
    command = ["docker", "run", "--pull=never", "mvn", "-B", "-o", "package"]
    expected = hashlib.sha256(
        json.dumps(command, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    assert route_stream.compute_build_command_sha256(command) == expected
    assert route_stream.compute_build_command_sha256(tuple(command)) == expected
    assert route_stream.compute_build_command_sha256([*command, "extra"]) != expected


def test_shared_provenance_reports_kind_digest_command_and_all_existing_keys(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    provenance, _bundle, jar_path = _java_provenance_fixture(tmp_path, monkeypatch)
    assert provenance["kind"] == "maven-image"
    assert provenance["image_digest_sha256"] == "a" * 64
    assert provenance["build_command_sha256"] == route_stream.compute_build_command_sha256(
        provenance["command"]
    )
    assert provenance["jar_sha256"] == hashlib.sha256(jar_path.read_bytes()).hexdigest()
    assert {
        "jar_path",
        "jar_sha256",
        "image",
        "command",
        "native_exit",
        "stop_native_exit",
        "resume_native_exit",
        "stop_wall_seconds",
        "build_wall_seconds",
        "resume_wall_seconds",
        "stop_log",
        "build_log",
        "resume_log",
        "m2_dir",
        "network_disabled",
        "package_downloads_disabled",
    } <= set(provenance)


@pytest.mark.parametrize(
    ("mutation", "expected_reason"),
    [
        ("jar_sha256", "JAR_BUILD_PROVENANCE_MISMATCH"),
        ("omit_kind", "MISSING_JAR_BUILD_PROVENANCE"),
        ("image_digest_sha256", "MISSING_MAVEN_BUILD_PROVENANCE"),
        ("build_command_sha256", "MISSING_MAVEN_BUILD_PROVENANCE"),
    ],
)
def test_negative_control_corrupted_maven_provenance_still_fails_scorer(
    mutation: str, expected_reason: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    provenance, bundle, _jar_path = _java_provenance_fixture(tmp_path, monkeypatch)
    case_spec = {
        "case_id": "fixture-java-provenance",
        "setup_expectations": {"expected_jar_sha256": provenance["jar_sha256"]},
    }
    corrupted = copy.deepcopy(bundle)
    jar_provenance = corrupted["setup_conformance"]["jar_build_provenance"]
    if mutation == "jar_sha256":
        jar_provenance["jar_sha256"] = "0" * 64
    elif mutation == "omit_kind":
        jar_provenance.pop("kind")
    elif mutation == "image_digest_sha256":
        jar_provenance["image_digest_sha256"] = "not-a-64-hex-digest"
    else:
        jar_provenance["build_command_sha256"] = "0" * 63
    assert check_setup_conformance(case_spec, corrupted) == (False, expected_reason)
