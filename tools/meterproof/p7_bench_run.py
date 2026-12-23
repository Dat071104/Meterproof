"""Bounded P7.2 benchmark orchestrator over frozen P4/P5/P7 interfaces (L1/L8/H16/H18)."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import re
import subprocess
import sys
import time
import tomllib
import urllib.parse
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_LABELS_V2 = ROOT / "docs" / "benchmark" / "labels.v2.json"
DEFAULT_HEALTHY_JAR_MANIFEST = ROOT / "docs" / "evidence" / "frozen_flink_jar_identity.v1.json"
DEFAULT_PROTECTED_ROOT = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof")
DEFAULT_HEALTHY_JAR = Path(
    "D:/DATA_ENGINEER/METERPROOF/.meterproof/wave09/09a/p7.1/repro-work/maven-out/flink-offline/meterproof-flink-candidate-0.1.0.jar"
)
COMPOSE = "infra/compose/compose.yaml"
LIVE_TIMEOUT_S = 3600
COHORT_LIVE_TIMEOUT_S = 14400
MAVEN_IMAGE = (
    "maven:3.10-eclipse-temurin-17"
    "@sha256:0362bf77ae7b21e3e0a0f4b211e85eb973e2cf9a680b2d36210e580336bb2255"
)

FEASIBILITY_MAX_CASES = 2
SUPPORTED_RUNNER_NAMES: frozenset[str] = frozenset(
    {
        "p7_new_fullstack",
        "p7_new_fullstack_sql_mutant",
        "p7_new_fullstack_flink_mutant",
        "p7_new_fullstack_not_comparable",
        "p5_tmatrix",
        "p5_tmatrix_with_b0_build",
        "p5_mp004",
        "p5_mp004_with_b0_build",
    }
)
PINNED_PYTHON_PATCH: tuple[int, int, int] = (3, 13, 9)

# Direct runtime distributions imported or queried by the P7/P4/P5 route closure.
# dbt-core is queried by p5_mutation_adapter.py:91 and core/replay/{isolated.py:78,
# seal_snapshot.py:32}; dbt-postgres is selected by the dbt CLI path in
# p5_mutation_adapter.py:251-255 and pyproject.toml:26-27. psycopg is imported by
# p7_bench_sql.py:20 and the P4/P5 route modules. psycopg-binary is the declared
# binary extra in pyproject.toml:23; psycopg2-binary is dbt-postgres's locked
# dependency in uv.lock:268-276. The remaining direct imports are alembic
# (p5_mp004_support.py:119), SQLAlchemy (infra/db/env.py:9), FastAPI
# (services/ingestion_api/app.py:14), httpx (p5_mp004_support.py:17), jsonschema
# (p5_mutation_adapter.py:21), and Starlette (core/observability/metrics.py:177).
P7_RUNTIME_DISTRIBUTION_SOURCES: dict[str, tuple[str, ...]] = {
    "alembic": ("tools/meterproof/p5_mp004_support.py:119", "infra/db/env.py:8"),
    "dbt-core": (
        "tools/meterproof/p5_mutation_adapter.py:91",
        "core/replay/isolated.py:78",
        "core/replay/seal_snapshot.py:32",
    ),
    "dbt-postgres": (
        "tools/meterproof/p5_mutation_adapter.py:251-255",
        "pyproject.toml:26-27",
    ),
    "fastapi": ("services/ingestion_api/app.py:14",),
    "httpx": ("tools/meterproof/p5_mp004_support.py:17",),
    "jsonschema": ("tools/meterproof/p5_mutation_adapter.py:21", "tools/meterproof/p5_proof.py:12"),
    "psycopg": ("tools/meterproof/p7_bench_sql.py:20", "tools/meterproof/p4_candidate_lab.py:13"),
    "psycopg-binary": ("pyproject.toml:23", "uv.lock:772"),
    "psycopg2-binary": ("uv.lock:268-276",),
    "sqlalchemy": ("infra/db/env.py:9",),
    "starlette": ("core/observability/metrics.py:177",),
}
P7_RUNTIME_DISTRIBUTIONS_BY_RUNNER: dict[str, tuple[str, ...]] = {
    runner: tuple(P7_RUNTIME_DISTRIBUTION_SOURCES) for runner in SUPPORTED_RUNNER_NAMES
}
FROZEN_WAVE_SEGMENTS: tuple[str, ...] = ("wave06", "wave07", "wave07b", "wave08")
H16_REQUIRED_ENV_VARS: tuple[str, ...] = (
    "UV_PROJECT_ENVIRONMENT",
    "UV_CACHE_DIR",
    "PYTHONDONTWRITEBYTECODE",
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
    "METERPROOF_CONNECT_PLUGINS_DIR",
    "METERPROOF_M2_DIR",
    "MYPY_CACHE_DIR",
    "DBT_TARGET_PATH",
    "DBT_LOG_PATH",
    "TMP",
    "TEMP",
    "TMPDIR",
)

H16_PATH_ENV_VARS: tuple[str, ...] = (
    "UV_PROJECT_ENVIRONMENT",
    "UV_CACHE_DIR",
    "METERPROOF_P5_ARTIFACTS",
    "METERPROOF_P4_CUT_REGISTRY",
    "METERPROOF_WAVE06_ARTIFACTS",
    "METERPROOF_P6_ARTIFACT_ROOT",
    "METERPROOF_FLINK_CHECKPOINTS_DIR",
    "METERPROOF_CONNECT_PLUGINS_DIR",
    "METERPROOF_M2_DIR",
    "METERPROOF_API_CLIENTS_FILE",
    "MYPY_CACHE_DIR",
    "DBT_TARGET_PATH",
    "DBT_LOG_PATH",
    "TMP",
    "TEMP",
    "TMPDIR",
)

LOCKED_PROTOCOL_RELPATHS: tuple[str, ...] = (
    "docs/benchmark/PROTOCOL.md",
    "docs/benchmark/PROTOCOL_v2.md",
    "docs/benchmark/DEVIATIONS.md",
    "docs/benchmark/P7.2_ROUTE_CAPABILITY_TABLE.md",
    "docs/benchmark/P7.2_R7_COVERAGE_MATRIX.md",
    "docs/benchmark/labels.v2.json",
    "docs/evidence/frozen_flink_jar_identity.v1.json",
    "tools/meterproof/p7_bench_baselines.py",
    "tools/meterproof/p7_bench_meterproof.py",
    "tools/meterproof/p7_bench_collect.py",
    "tools/meterproof/p7_bench_score.py",
    "tools/meterproof/p7_bench_metrics.py",
    "tools/meterproof/p7_bench_sql.py",
    "tools/meterproof/p7_bench_manifest.py",
    "tools/meterproof/p7_bench_run.py",
    "tools/meterproof/p7_bench_routes.py",
    "tools/meterproof/p7_bench_route_inputs.py",
    "tools/meterproof/p7_bench_route_setup.py",
    "tools/meterproof/p7_bench_route_stream.py",
    "tools/meterproof/p7_bench_route_exec.py",
    "tools/meterproof/p7_bench_route_evidence.py",
    "tools/meterproof/p7_bench_route_contract.py",
    "tools/meterproof/p5_manual.py",
    "tools/meterproof/p5_prepare.py",
    "tools/meterproof/p5_tmatrix_live.py",
    "tools/meterproof/p5_mp004_support.py",
    "tools/meterproof/p5_execute.py",
    "tools/meterproof/p5_verify.py",
    "tools/meterproof/p4_cdc.py",
    "tools/meterproof/p4_t04_verify.py",
    "tools/meterproof/p4_handshake.py",
    "tools/meterproof/p4_setup.py",
    "tools/meterproof/p4_wave_lab.py",
    "tools/meterproof/p4_candidate_lab.py",
    "tools/meterproof/p4_identities.py",
    "tools/meterproof/freeze_manifest.py",
    "tools/meterproof/p7_reproduce.py",
    "tools/meterproof/p7_integrity.py",
    "core/publication/publisher.py",
    "core/replay/sealed_bundle.py",
    "core/replay/seal_snapshot.py",
    "services/durable_worker/worker.py",
    "services/ingestion_api/auth.py",
    "services/ingestion_api/storage.py",
    "services/ingestion_api/invoice_imports.py",
    "core/evidence/adapters/invoice_csv.py",
    "tests/fault/p5_manual_reference.json",
    "tests/fixtures/p5_mp004/mp004_incident.json",
    "tests/mutation/mutants.json",
    "tests/mutation/p5_mutants.json",
    "tests/mutation/sql-bill-attempt.patch",
    "tests/mutation/sql-round-half-up.patch",
    "tests/mutation/sql-closed-end.patch",
    "tests/mutation/sql-wrong-revision-key.patch",
    "tests/mutation/mp004-sql-pricing.patch",
    "tests/mutation/flink-skip-supersede.patch",
    "tests/mutation/flink-reverse-anchor.patch",
    "tests/mutation/flink-drop-late-admitted.patch",
    "pipelines/dbt/models/facts/fct_billable_units.sql",
    "pipelines/dbt/models/facts/fct_customer_charge.sql",
    "pipelines/dbt/models/staging/stg_source_receipts.sql",
)


def locked_protocol_paths(repo_root: Path, route_paths: tuple[str, ...] = ()) -> list[Path]:
    """Include route code plus every source/model file its frozen runtimes can execute."""
    relative: set[str] = set(LOCKED_PROTOCOL_RELPATHS) | set(route_paths)
    dynamic_roots = (
        "contracts/jsonschema",
        "infra/db",
        "independent_oracle",
        "pipelines/dbt",
        "pipelines/flink_java",
        "contracts/jsonschema",
        "core/comparator",
        "core/replay",
        "core/publication",
        "services/ingestion_api",
        "services/durable_worker",
    )
    extensions = {
        ".ini",
        ".py",
        ".sql",
        ".java",
        ".xml",
        ".yaml",
        ".yml",
        ".json",
        ".jsonschema",
    }
    excluded_names = {".user.yml", ".env", "openrouter.env"}
    excluded_tokens = ("secret", "credential", "password", "token", "api_key")
    for root_rel in dynamic_roots:
        root = repo_root / root_rel
        if not root.is_dir():
            raise FileNotFoundError(f"Missing route dependency root {root}")
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            parts = {part.casefold() for part in path.relative_to(root).parts}
            name = path.name.casefold()
            if any(part in {"target", "logs", "__pycache__", ".mypy_cache"} for part in parts):
                continue
            if name in excluded_names or any(token in name for token in excluded_tokens):
                continue
            if path.suffix.casefold() in extensions:
                relative.add(path.relative_to(repo_root).as_posix())

    meterproof_tools = repo_root / "tools" / "meterproof"
    for path in meterproof_tools.iterdir():
        if path.is_file() and path.suffix == ".py" and path.name.startswith(("p4_", "p5_")):
            relative.add(path.relative_to(repo_root).as_posix())
    for rel in ("infra/compose/compose.yaml", "pyproject.toml", "uv.lock"):
        if not (repo_root / rel).is_file():
            raise FileNotFoundError(f"Missing locked route dependency {repo_root / rel}")
        relative.add(rel)
    return [repo_root / rel for rel in sorted(relative)]


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


class RuntimeEnvironmentNotAdmitted(RuntimeError):
    """Raised before C4/Compose when the runner is outside its locked uv environment."""

    def __init__(self, evidence: dict[str, Any]) -> None:
        self.evidence = evidence
        failures = "; ".join(str(item) for item in evidence["failure_details"])
        super().__init__(f"ENVIRONMENT_NOT_ADMITTED: {failures}")


def _canonical_distribution_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).casefold()


def admit_locked_runtime(
    *,
    runner_names: Sequence[str],
    environ: Mapping[str, str] | None = None,
    executable: str | Path | None = None,
    prefix: str | Path | None = None,
    version_info: Sequence[int] | None = None,
    lock_path: Path | None = None,
    distribution_version: Callable[[str], str] | None = None,
) -> dict[str, Any]:
    """Require the exact Python patch, active uv prefix and locked route distributions."""
    active_env = os.environ if environ is None else environ
    active_executable = Path(sys.executable if executable is None else executable)
    active_prefix = Path(sys.prefix if prefix is None else prefix)
    active_version = sys.version_info if version_info is None else version_info
    active_lock = ROOT / "uv.lock" if lock_path is None else lock_path
    get_distribution_version = (
        importlib.metadata.version if distribution_version is None else distribution_version
    )
    selected_runners = sorted({str(name) for name in runner_names})
    failure_codes: list[str] = []
    failure_details: list[str] = []
    checked_distributions: list[dict[str, Any]] = []

    unknown_runners = sorted(set(selected_runners) - SUPPORTED_RUNNER_NAMES)
    if not selected_runners or unknown_runners:
        failure_codes.append("UNSUPPORTED_RUNNER_SET")
        failure_details.append(
            f"unsupported or empty runner set: {unknown_runners or selected_runners}"
        )

    expected_prefix_text = str(active_env.get("UV_PROJECT_ENVIRONMENT", "")).strip()
    expected_prefix: Path | None = None
    if not expected_prefix_text:
        failure_codes.append("UV_PROJECT_ENVIRONMENT_MISSING")
        failure_details.append("UV_PROJECT_ENVIRONMENT is not exported")
    else:
        expected_prefix = Path(expected_prefix_text).expanduser().resolve(strict=False)
        observed_prefix = active_prefix.expanduser().resolve(strict=False)
        if os.path.normcase(str(observed_prefix)) != os.path.normcase(str(expected_prefix)):
            failure_codes.append("UV_PREFIX_MISMATCH")
            failure_details.append(
                f"sys.prefix resolves to {observed_prefix}, expected UV_PROJECT_ENVIRONMENT {expected_prefix}"
            )

    try:
        python_patch = ".".join(str(int(part)) for part in active_version[:3])
    except (TypeError, ValueError, IndexError):
        python_patch = "INVALID"
    expected_python_patch = ".".join(str(part) for part in PINNED_PYTHON_PATCH)
    if python_patch != expected_python_patch:
        failure_codes.append("PYTHON_PATCH_MISMATCH")
        failure_details.append(
            f"Python patch is {python_patch}; expected explicit patch {expected_python_patch}"
        )

    locked_versions: dict[str, set[str]] = {}
    lock_error: str | None = None
    try:
        lock_doc = tomllib.loads(active_lock.read_text(encoding="utf-8"))
        for package in lock_doc.get("package", []):
            name = package.get("name")
            version = package.get("version")
            if isinstance(name, str) and isinstance(version, str):
                locked_versions.setdefault(_canonical_distribution_name(name), set()).add(version)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        lock_error = f"{type(exc).__name__}: {exc}"
        failure_codes.append("LOCK_READ_FAILED")
        failure_details.append(f"unable to read uv.lock: {lock_error}")

    required_names = sorted(
        {
            distribution
            for runner in selected_runners
            for distribution in P7_RUNTIME_DISTRIBUTIONS_BY_RUNNER.get(runner, ())
        }
    )
    for name in required_names:
        versions = locked_versions.get(_canonical_distribution_name(name), set())
        expected_version = next(iter(versions)) if len(versions) == 1 else None
        observed_version: str | None
        try:
            observed_version = get_distribution_version(name)
        except importlib.metadata.PackageNotFoundError:
            observed_version = None
        except Exception as exc:  # noqa: BLE001 - preserve a refusal receipt for metadata failures
            observed_version = None
            failure_codes.append("DISTRIBUTION_METADATA_ERROR")
            failure_details.append(f"{name}: metadata lookup failed ({type(exc).__name__}: {exc})")

        if expected_version is None:
            failure_codes.append("LOCKED_DISTRIBUTION_MISSING_OR_AMBIGUOUS")
            failure_details.append(f"{name}: uv.lock has no single exact version")
        elif observed_version is None:
            failure_codes.append("DISTRIBUTION_NOT_INSTALLED")
            failure_details.append(f"{name}: no installed package metadata")
        elif observed_version != expected_version:
            failure_codes.append("DISTRIBUTION_VERSION_MISMATCH")
            failure_details.append(
                f"{name}: installed {observed_version}, locked {expected_version}"
            )
        checked_distributions.append(
            {
                "name": name,
                "expected_version": expected_version,
                "observed_version": observed_version,
                "source_refs": list(P7_RUNTIME_DISTRIBUTION_SOURCES.get(name, ())),
            }
        )

    evidence = {
        "schema": "meterproof.p7.runtime_environment_admission.v1",
        "admitted": not failure_codes,
        "checked_at": datetime.now(UTC).isoformat(),
        "sys_executable": str(active_executable),
        "sys_prefix": str(active_prefix.resolve(strict=False)),
        "uv_project_environment": str(expected_prefix) if expected_prefix else None,
        "python_patch": python_patch,
        "expected_python_patch": expected_python_patch,
        "runner_names": selected_runners,
        "uv_lock_path": str(active_lock),
        "uv_lock_sha256": _sha256_file(active_lock) if lock_error is None else None,
        "checked_distributions": checked_distributions,
        "failure_codes": list(dict.fromkeys(failure_codes)),
        "failure_details": failure_details,
    }
    if failure_codes:
        raise RuntimeEnvironmentNotAdmitted(evidence)
    return evidence


def bootstrap_clean_stack(**kwargs: Any) -> Any:
    """Load the frozen bootstrap only after H16 path validation."""
    from tools.meterproof.p5_mp004_support import bootstrap_clean_stack as bootstrap

    return bootstrap(**kwargs)


def check_disk_reserves(*args: Any, **kwargs: Any) -> Any:
    from tools.meterproof.p7_integrity import check_disk_reserves as check

    return check(*args, **kwargs)


def inspect_docker_ownership(*args: Any, **kwargs: Any) -> Any:
    from tools.meterproof.p7_integrity import inspect_docker_ownership as inspect

    return inspect(*args, **kwargs)


def sample_docker_stats(*args: Any, **kwargs: Any) -> Any:
    from tools.meterproof.p7_integrity import sample_docker_stats as sample

    return sample(*args, **kwargs)


def run_supervised_compose_interval(**kwargs: Any) -> Any:
    from tools.meterproof.p7_reproduce import run_supervised_compose_interval as supervise

    return supervise(**kwargs)


def verify_local_images(repo_root: Path, *, include_maven: bool = False) -> list[str]:
    """Inventory pinned compose images without reading env/key files or pulling images."""
    from tools.meterproof.p7_integrity import DOCKER_DISK_PROBE_IMAGE

    compose_path = repo_root / COMPOSE
    compose_text = compose_path.read_text(encoding="utf-8")
    images = sorted(set(re.findall(r"^\s*image:\s*([^\s#]+)", compose_text, re.MULTILINE)))
    unpinned = [image for image in images if "@sha256:" not in image]
    if unpinned:
        raise ValueError(f"P7.2 compose contains unpinned image references: {unpinned}")
    images.append(DOCKER_DISK_PROBE_IMAGE)
    if include_maven:
        images.append(MAVEN_IMAGE)
    missing: list[str] = []
    for image in sorted(set(images)):
        proc = subprocess.run(
            ["docker", "image", "inspect", image, "--format", "{{.Id}}"],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode != 0:
            missing.append(image)
    if missing:
        raise FileNotFoundError(
            f"Pinned local Docker images missing; pulls are disabled: {missing}"
        )
    return sorted(set(images))


def _path_has_frozen_wave(raw_path: str) -> str | None:
    for frozen in FROZEN_WAVE_SEGMENTS:
        frozen_root = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof") / frozen
        try:
            Path(raw_path).resolve().relative_to(frozen_root.resolve())
            return frozen
        except ValueError:
            continue
    return None


def validate_h16_env(work_root: Path | None = None) -> dict[str, Any]:
    """Validate every writable environment path before any P4/P5/P7 import or setup call."""
    missing = [var for var in H16_REQUIRED_ENV_VARS if not os.environ.get(var, "").strip()]
    if missing:
        raise ValueError(f"H16 missing required env vars: {', '.join(missing)}")
    if os.environ.get("PYTHONDONTWRITEBYTECODE") != "1":
        raise ValueError("H16 requires PYTHONDONTWRITEBYTECODE=1")
    if os.environ.get("METERPROOF_P6_REDIRECT_WRITES") != "1":
        raise ValueError("H16 requires METERPROOF_P6_REDIRECT_WRITES=1")

    allowed_root = work_root.resolve().parent if work_root is not None else None
    normalized_paths: dict[str, Path] = {}
    for name in H16_PATH_ENV_VARS:
        if name not in H16_REQUIRED_ENV_VARS and not os.environ.get(name, "").strip():
            continue
        raw = os.environ[name].strip()
        path = Path(raw).expanduser().resolve(strict=False)
        if allowed_root is not None:
            try:
                path.relative_to(allowed_root)
            except ValueError as exc:
                raise ValueError(
                    f"H16 {name} resolves outside the fresh invocation root: {path}"
                ) from exc
        frozen = _path_has_frozen_wave(str(path))
        if frozen:
            raise ValueError(f"H16 {name} points into frozen {frozen}: {path}")
        parts = [part.casefold() for part in path.parts]
        if any(
            parts[index] == ".meterproof" and parts[index + 1] == "m2"
            for index in range(len(parts) - 1)
        ):
            raise ValueError(f"H16 {name} points into the read-only shared Maven cache: {path}")
        if "advisor-repro" in parts:
            raise ValueError(f"H16 {name} points into the read-only advisor-repro evidence root")
        if path.exists():
            if name in {"TMP", "TEMP", "TMPDIR"}:
                if not path.is_dir() or any(path.iterdir()):
                    raise FileExistsError(
                        f"H16 refuses non-empty temporary destination {name}: {path}"
                    )
            elif name == "UV_PROJECT_ENVIRONMENT":
                if not path.is_dir():
                    raise FileNotFoundError(
                        f"H16 active UV_PROJECT_ENVIRONMENT directory is missing: {path}"
                    )
            elif name == "UV_CACHE_DIR":
                if not path.is_dir():
                    raise FileExistsError(f"H16 seeded UV_CACHE_DIR is not a directory: {path}")
            else:
                raise FileExistsError(f"H16 refuses existing destination {name}: {path}")
        normalized_paths[name] = path

    dsn = os.environ["METERPROOF_P5_DATABASE_URL"].strip()
    port_text = os.environ["METERPROOF_POSTGRES_PORT"].strip()
    if not port_text.isdecimal() or not 1 <= int(port_text) <= 65535:
        raise ValueError("H16 METERPROOF_POSTGRES_PORT must be a valid TCP port")
    try:
        parsed_port = int(urllib.parse.urlsplit(dsn).port or 0)
    except ValueError as exc:
        raise ValueError("H16 database URL has an invalid port") from exc
    parsed_dsn = urllib.parse.urlsplit(dsn)
    if (parsed_dsn.hostname or "").casefold() not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("H16 database URL must point to the local P7.2 compose database")
    if parsed_port != int(port_text):
        raise ValueError("H16 database URL port differs from METERPROOF_POSTGRES_PORT")
    os.environ["METERPROOF_DATABASE_URL"] = dsn.replace("postgresql://", "postgresql+psycopg://", 1)

    return {
        "artifacts_dir": str(normalized_paths["METERPROOF_P5_ARTIFACTS"]),
        "dsn": dsn,
        "connector": os.environ["METERPROOF_P5_CONNECTOR"].strip(),
        "slot": os.environ["METERPROOF_P5_SLOT"].strip(),
        "database_host": str(parsed_dsn.hostname),
        "database_port": parsed_port,
        "database_name": parsed_dsn.path.lstrip("/"),
        "uv_project_environment": str(normalized_paths["UV_PROJECT_ENVIRONMENT"]),
        "uv_cache_dir": str(normalized_paths["UV_CACHE_DIR"]),
        "postgres_port_env": int(port_text),
        "cut_registry": str(normalized_paths["METERPROOF_P4_CUT_REGISTRY"]),
        "wave06_artifacts": str(normalized_paths["METERPROOF_WAVE06_ARTIFACTS"]),
        "p6_artifact_root": str(normalized_paths["METERPROOF_P6_ARTIFACT_ROOT"]),
        "flink_checkpoints_dir": str(normalized_paths["METERPROOF_FLINK_CHECKPOINTS_DIR"]),
        "invocation_root": str(allowed_root or Path.cwd().resolve()),
        "effective_write_paths": {name: str(path) for name, path in normalized_paths.items()},
    }


def _locked_path_key(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return path.name


def capture_locked_hashes(paths: list[Path]) -> dict[str, str]:
    """Snapshot SHA-256 hashes for protocol & evaluator files at session start (L1)."""
    return {_locked_path_key(path): _sha256_file(path) for path in paths}


def build_source_binding(
    source_git_sha: str,
    source_tree_sha: str,
    protocol_file_hashes: dict[str, str],
) -> dict[str, Any]:
    """Bind commit/tree identity to the exact worktree bytes used by this run (M5/H10)."""
    canonical_hashes = dict(sorted(protocol_file_hashes.items()))
    worktree_sha = hashlib.sha256(
        json.dumps(canonical_hashes, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return {
        "source_git_sha": source_git_sha,
        "source_tree_sha": source_tree_sha,
        "protocol_files_digest_sha256": worktree_sha,
        "protocol_file_hashes": canonical_hashes,
    }


def bind_sql_execution_identity(
    *,
    meta: dict[str, Any],
    candidate: dict[str, Any],
    publication_run_id: str,
    manifest_run_label: str,
    manifest_sha256: str,
    price_policy_version: str,
    sealed_bundle_digest: str,
) -> str:
    """Require the actual b0 execution artifact to bind to its separate publication run (M7)."""
    execution_id = str(meta.get("execution_id") or "")
    expected = {
        "execution_id": execution_id,
        "run_id": publication_run_id,
        "manifest_run_label": manifest_run_label,
        "manifest_sha256": manifest_sha256,
        "price_policy_version": price_policy_version,
        "bundle_digest": sealed_bundle_digest,
    }
    mismatches: list[str] = []
    if not execution_id.startswith("b0_") or execution_id == publication_run_id:
        mismatches.append("execution_id must be the distinct SQL b0 execution ID")
    for field, value in expected.items():
        if meta.get(field) != value:
            mismatches.append(f"meta.{field}={meta.get(field)!r}, expected {value!r}")
        if candidate.get(field) != value:
            mismatches.append(f"candidate.{field}={candidate.get(field)!r}, expected {value!r}")
    if mismatches:
        raise RuntimeError("SQL execution identity binding failed: " + "; ".join(mismatches))
    return execution_id


def verify_locked_hashes(paths: list[Path], expected: dict[str, str]) -> dict[str, Any]:
    """Verify locked protocol & evaluator files match start-of-session SHA-256 digests."""
    mismatches: list[str] = []
    current: dict[str, str] = {}
    for p in paths:
        if not p.is_file():
            mismatches.append(f"{p.name}:MISSING")
            continue
        key = _locked_path_key(p)
        sha = _sha256_file(p)
        current[key] = sha
        if expected.get(key) != sha:
            mismatches.append(f"{key}:{sha}!={expected.get(key)}")
    return {"matched": len(mismatches) == 0, "mismatches": mismatches, "current": current}


def build_setup_conformance(
    *,
    case_spec: dict[str, Any],
    source_binding: dict[str, Any],
    jar_path: Path,
    healthy_jar_sha256: str,
    protocol_hashes_matched: bool,
    materialization: dict[str, Any] | None,
    jar_build_provenance: dict[str, Any],
) -> dict[str, Any]:
    """Build explicit setup_conformance object checked by p7_bench_score (M5)."""
    if not jar_path.is_file():
        return {"valid": False, "reason": f"MISSING_JAR:{jar_path}"}
    jar_sha = _sha256_file(jar_path)
    mutant_name = case_spec.get("mutant_name")
    if mutant_name and materialization is None:
        return {"valid": False, "reason": f"MISSING_MATERIALIZATION:{mutant_name}"}

    payload: dict[str, Any] = {
        "valid": True,
        "reason": "OK",
        "source_git_sha": source_binding["source_git_sha"],
        "source_tree_sha": source_binding["source_tree_sha"],
        "protocol_files_digest_sha256": source_binding["protocol_files_digest_sha256"],
        "protocol_file_hashes": source_binding["protocol_file_hashes"],
        "jar_sha256": jar_sha,
        "healthy_jar_sha256": healthy_jar_sha256,
        "protocol_hashes_matched": protocol_hashes_matched,
        "jar_build_provenance": {
            **jar_build_provenance,
            "jar_sha256": jar_sha,
        },
        "materialized": materialization is not None,
    }
    if materialization is not None:
        payload["patch_sha256"] = materialization["patch_sha256"]
        payload["patch_lf_sha256"] = materialization["patch_lf_sha256"]
        payload["executed_tree_sha256"] = materialization["executed_tree_sha256"]
        payload["executed_file_sha256"] = materialization["executed_file_sha256"]
        payload["mutant_identity"] = {
            key: materialization[key]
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
    return payload


def _git_shas(repo_root: Path) -> tuple[str, str]:
    git_sha = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=repo_root, text=True
    ).strip()
    tree_sha = subprocess.check_output(
        ["git", "rev-parse", "HEAD^{tree}"], cwd=repo_root, text=True
    ).strip()
    return git_sha, tree_sha


def _ensure_healthy_jar(
    *,
    repo_root: Path,
    work_root: Path,
    logs_dir: Path,
    jar_path: Path | None,
) -> Path:
    """Resolve or build clean offline JAR from cached Maven repository (never pulls/downloads)."""
    if jar_path and jar_path.is_file():
        return jar_path
    if DEFAULT_HEALTHY_JAR.is_file():
        return DEFAULT_HEALTHY_JAR
    from tools.meterproof.p7_bench_route_stream import (
        _run_logged,
        build_java_maven_command,
        seed_invocation_maven_cache,
    )
    from tools.meterproof.p7_bench_routes import (
        current_environment_write_paths,
        validate_invocation_paths,
    )

    invocation_root = work_root.resolve().parent
    m2_dir = Path(os.environ["METERPROOF_M2_DIR"]).expanduser().resolve()
    validate_invocation_paths(
        allowed_root=invocation_root,
        paths={
            **current_environment_write_paths(),
            "healthy_build": work_root / "clean-jar-build",
            "METERPROOF_M2_DIR": m2_dir,
        },
        allow_existing_owned=True,
    )
    cache_receipt = seed_invocation_maven_cache(
        invocation_root=invocation_root,
        source_cache=Path("D:/DATA_ENGINEER/METERPROOF/.meterproof/wave09/09a/p7.1/repro-work/m2"),
        destination=m2_dir,
    )
    build_dir = work_root / "clean-jar-build"
    build_dir.mkdir(parents=True, exist_ok=False)
    validate_invocation_paths(
        allowed_root=invocation_root,
        paths={
            **current_environment_write_paths(),
            "healthy_build": build_dir,
            "METERPROOF_M2_DIR": m2_dir,
            "healthy_build_logs": logs_dir,
        },
        allow_existing_owned=True,
    )
    command = build_java_maven_command(
        source_root=repo_root,
        build_dir=build_dir,
        m2_dir=m2_dir,
        image=MAVEN_IMAGE,
    )
    build = _run_logged(
        command,
        cwd=repo_root,
        log_path=logs_dir / "healthy-jar-build.log",
        timeout_seconds=600,
    )
    out_jar = build_dir / "meterproof-flink-candidate-0.1.0.jar"
    if not out_jar.is_file():
        raise FileNotFoundError(f"Clean JAR build succeeded without jar at {out_jar}")
    if build["native_exit"] != 0 or not cache_receipt["offline_only"]:
        raise RuntimeError("Healthy JAR build was not proven offline")
    return out_jar


def _run_new_fullstack_attempt(
    *,
    case_spec: dict[str, Any],
    attempt_dir: Path,
    repo_root: Path,
    env_cfg: dict[str, Any],
    healthy_jar: Path,
    source_binding: dict[str, Any],
    protocol_hashes_matched: bool,
    jar_build_provenance: dict[str, Any],
    deadline_monotonic: float,
) -> dict[str, Any]:
    """Dispatch one registered case to its route-owned setup and common execution path."""
    from tools.meterproof.p7_bench_route_exec import run_route_attempt

    return run_route_attempt(
        case_spec=case_spec,
        attempt_dir=attempt_dir,
        repo_root=repo_root,
        env_cfg=env_cfg,
        healthy_jar=healthy_jar,
        source_binding=source_binding,
        protocol_hashes_matched=protocol_hashes_matched,
        jar_build_provenance=jar_build_provenance,
        deadline_monotonic=deadline_monotonic,
        build_setup_conformance=build_setup_conformance,
        sha256_file=_sha256_file,
        bind_sql_execution_identity=bind_sql_execution_identity,
    )


def run_benchmark(
    *,
    labels_path: Path,
    out_dir: Path,
    mode: str,
    case_ids: list[str] | None = None,
    jar_path: Path | None = None,
    bootstrap: bool = True,
    teardown: bool = True,
    protected_root: Path | None = None,
    dry_run: bool = False,
    admission_only: bool = False,
) -> dict[str, Any]:
    """Run selected P7.2 cases under lock verification, retry accounting, and H18 bracketing."""
    if mode not in {"feasibility_probe", "cohort"}:
        raise ValueError(f"Unsupported mode {mode!r}")
    if dry_run and admission_only:
        raise ValueError("--dry-run and --admission-only are mutually exclusive")
    if out_dir.exists():
        raise FileExistsError(f"Refusing to reuse existing evidence directory {out_dir}")
    invocation_started_monotonic = time.monotonic()
    invocation_started_at = datetime.now(UTC).isoformat()

    if not dry_run and (bootstrap or teardown) and protected_root is None:
        raise ValueError("H17 requires --protected-root for every live P7.2 compose interval")
    if protected_root is not None:
        evidence_root = (protected_root.resolve() / "wave09").resolve()
        try:
            out_dir.resolve().relative_to(evidence_root)
        except ValueError as exc:
            raise ValueError(
                "P7.2 output must stay under the protected .meterproof/wave09 root"
            ) from exc
        if "advisor-repro" in {part.casefold() for part in out_dir.resolve().parts}:
            raise ValueError("The advisor-repro evidence directory is read-only")

    # Admit the actual Python process before P4/P5 imports, Docker inspection or C4.
    runtime_environment_admission: dict[str, Any] | None = None
    if not dry_run and protected_root is not None:
        try:
            admission_manifest = json.loads(labels_path.read_text(encoding="utf-8"))
            admission_cases = admission_manifest.get("cases", [])
            if mode == "cohort" and not case_ids:
                admission_case_ids = [
                    str(case.get("case_id"))
                    for case in admission_cases
                    if case.get("primary_cohort_eligible") and case.get("independent_accuracy_unit")
                ]
            else:
                admission_case_ids = list(case_ids or [])
            admission_case_set = set(admission_case_ids)
            admission_runner_names = sorted(
                {
                    str(case.get("runner"))
                    for case in admission_cases
                    if str(case.get("case_id")) in admission_case_set
                    and isinstance(case.get("runner"), str)
                }
            )
            if not admission_runner_names:
                admission_runner_names = sorted(SUPPORTED_RUNNER_NAMES)
            runtime_environment_admission = admit_locked_runtime(
                runner_names=admission_runner_names
            )
        except RuntimeEnvironmentNotAdmitted as exc:
            if not admission_only:
                out_dir.mkdir(parents=True, exist_ok=False)
                receipt_path = out_dir / "runtime-environment-admission.json"
                receipt_path.write_text(
                    json.dumps(exc.evidence, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8",
                )
            raise

    # Validate every nested write path before importing any P4/P5 execution module.
    env_cfg = validate_h16_env(out_dir)

    from tools.meterproof.p7_bench_manifest import validate_case_manifest
    from tools.meterproof.p7_bench_metrics import compute_benchmark_metrics
    from tools.meterproof.p7_bench_routes import (
        JAVA_FAMILIES,
        current_environment_write_paths,
        feasibility_attempt_limit,
        preflight_primary_routes,
        resolve_compose_mounts,
        route_lock_inventory,
        validate_invocation_paths,
        validate_r7_invocation,
    )

    def routing_snapshot() -> dict[str, Any]:
        resolved = validate_invocation_paths(
            allowed_root=Path(env_cfg["invocation_root"]),
            paths=current_environment_write_paths(),
            allow_existing_owned=True,
        )
        return {
            "effective_write_paths": resolved,
            "cut_ledger_path": resolved.get("METERPROOF_P4_CUT_REGISTRY"),
            "connector": env_cfg["connector"],
            "slot": env_cfg["slot"],
            "database_endpoint": {
                "scheme": "postgresql",
                "host": env_cfg["database_host"],
                "port": env_cfg["database_port"],
                "database": env_cfg["database_name"],
                "postgres_port_env": env_cfg["postgres_port_env"],
            },
            "project_directory": str(ROOT.resolve()),
            "compose_mounts": resolve_compose_mounts(ROOT),
        }

    manifest_doc = json.loads(labels_path.read_text(encoding="utf-8"))
    manifest_validation = validate_case_manifest(manifest_doc, repo_root=ROOT)
    if not manifest_validation["valid"]:
        raise ValueError(f"Invalid P7.2 case manifest: {manifest_validation['errors']}")
    all_cases = manifest_doc.get("cases")
    if not isinstance(all_cases, list) or not all_cases:
        raise ValueError("P7.2 labels manifest has no cases")
    by_id = {c["case_id"]: c for c in all_cases}
    primary_ids = [
        str(c["case_id"])
        for c in all_cases
        if c.get("primary_cohort_eligible") and c.get("independent_accuracy_unit")
    ]
    selected_ids = list(case_ids or [])
    if len(selected_ids) != len(set(selected_ids)):
        raise ValueError("P7.2 case_ids contains duplicates")
    if mode == "cohort":
        if not selected_ids:
            selected_ids = primary_ids
        if selected_ids != primary_ids:
            raise ValueError(
                "COHORT_SELECTION_MISMATCH: cohort mode requires the complete primary case order"
            )
        route_specs = [by_id[cid] for cid in primary_ids]
    else:
        if not selected_ids:
            raise ValueError("FEASIBILITY_PROBE requires explicit case_ids")
        if len(selected_ids) > FEASIBILITY_MAX_CASES:
            raise ValueError(
                f"L8 forbids > {FEASIBILITY_MAX_CASES} cases in FEASIBILITY_PROBE, got {len(selected_ids)}"
            )
        route_specs = [by_id[cid] for cid in selected_ids if cid in by_id]
        if len(route_specs) != len(selected_ids):
            raise ValueError("FEASIBILITY_PROBE contains unknown case_id")

    route_preflight = preflight_primary_routes(route_specs)
    if not route_preflight["valid"]:
        reason = json.dumps(route_preflight["unsupported"], sort_keys=True)
        category = (
            "UNSUPPORTED_PRIMARY_ROUTES" if mode == "cohort" else "UNSUPPORTED_FEASIBILITY_ROUTE"
        )
        raise ValueError(f"{category}: {reason}")
    unregistered_runners = sorted(
        {str(route["runner"]) for route in route_preflight["routes"]} - SUPPORTED_RUNNER_NAMES
    )
    if unregistered_runners:
        raise ValueError(f"UNSUPPORTED_PRIMARY_RUNNER_NAMES: {unregistered_runners}")
    expected_primary_count = int(manifest_validation["summary"]["primary_independent_total"])
    if mode == "cohort" and route_preflight["primary_count"] != expected_primary_count:
        raise ValueError(
            f"UNSUPPORTED_PRIMARY_ROUTES: expected exact {expected_primary_count}-case "
            f"registration, got {route_preflight['primary_count']}"
        )

    active_timeout_s = COHORT_LIVE_TIMEOUT_S if mode == "cohort" else LIVE_TIMEOUT_S
    r7_admission: dict[str, Any] | None = None
    real_protected_root = DEFAULT_PROTECTED_ROOT.resolve()
    if (
        not dry_run
        and protected_root is not None
        and protected_root.resolve() == real_protected_root
    ):
        if mode == "feasibility_probe":
            r7_admission = validate_r7_invocation(
                invocation_root=out_dir.resolve().parent,
                out_dir=out_dir,
                mode=mode,
                selected_case_ids=selected_ids,
                bootstrap=bootstrap,
                teardown=teardown,
            )
        elif mode == "cohort":
            if not bootstrap or not teardown:
                raise ValueError("COHORT_ADMISSION requires bootstrap=True and teardown=True")
            if selected_ids != primary_ids:
                raise ValueError("COHORT_ADMISSION requires the complete primary case order")
            r7_admission = {
                "mode": "CONFIRMATORY_COHORT",
                "admitted": True,
                "selected_case_count": len(selected_ids),
                "timeout_seconds": COHORT_LIVE_TIMEOUT_S,
            }
        else:
            raise ValueError(f"Unsupported mode {mode!r}")

    resource_postflight: dict[str, Any] | None = None
    live_jar: Path | None = None
    if not dry_run and protected_root is not None:
        if jar_path is None:
            raise ValueError("H16 live runs require an explicit --jar path")
        live_jar = jar_path.expanduser().resolve(strict=True)
        if not live_jar.is_file():
            raise FileNotFoundError(f"H16 explicit JAR is not a file: {live_jar}")
        if "advisor-repro" in {part.casefold() for part in live_jar.parts}:
            raise ValueError("The advisor-repro evidence directory is read-only")
        real_protected_root = DEFAULT_PROTECTED_ROOT.resolve()
        if protected_root.resolve() == real_protected_root:
            if live_jar != DEFAULT_HEALTHY_JAR.resolve():
                raise ValueError("WAVE-09A1 requires the explicit frozen P7.1 healthy JAR")
            manifest = json.loads(DEFAULT_HEALTHY_JAR_MANIFEST.read_text(encoding="utf-8"))
            if _sha256_file(live_jar) != manifest.get("sha256"):
                raise ValueError(
                    "The explicit healthy JAR differs from its frozen identity manifest"
                )
    if mode == "feasibility_probe" and len(selected_ids) > FEASIBILITY_MAX_CASES:
        raise ValueError(
            f"L8 forbids > {FEASIBILITY_MAX_CASES} cases in FEASIBILITY_PROBE, got {len(selected_ids)}"
        )

    selected_specs = [by_id[cid] for cid in selected_ids]

    locked_paths = locked_protocol_paths(ROOT, route_lock_inventory())
    start_hashes = capture_locked_hashes(locked_paths)
    source_git_sha, source_tree_sha = _git_shas(ROOT)
    source_binding = build_source_binding(source_git_sha, source_tree_sha, start_hashes)

    if admission_only:
        if out_dir.exists():
            raise FileExistsError(
                f"--admission-only unexpectedly found runner output directory {out_dir}"
            )
        return {
            "schema": "meterproof.p7.benchmark_admission.v1",
            "mode": mode.upper(),
            "admission_only": True,
            "excluded_from_confirmatory": mode == "feasibility_probe",
            "selected_case_ids": selected_ids,
            "expected_primary_case_ids": primary_ids if mode == "cohort" else selected_ids,
            "manifest_validation": manifest_validation["summary"],
            "route_preflight": route_preflight,
            "r7_admission": r7_admission,
            "runtime_environment_admission": runtime_environment_admission,
            "healthy_jar": {
                "path": str(live_jar) if live_jar is not None else None,
                "sha256": _sha256_file(live_jar) if live_jar is not None else None,
                "reference_manifest": str(DEFAULT_HEALTHY_JAR_MANIFEST),
            },
            "start_protocol_hashes": start_hashes,
            "source_binding": source_binding,
            "routing_preflight": routing_snapshot(),
            "runner_out_dir_absent": True,
        }

    if dry_run:
        return {
            "schema": "meterproof.p7.benchmark_run.v2",
            "mode": mode.upper(),
            "dry_run": True,
            "excluded_from_confirmatory": mode == "feasibility_probe",
            "selected_case_ids": selected_ids,
            "expected_primary_case_ids": primary_ids if mode == "cohort" else selected_ids,
            "env": {
                **{key: value for key, value in env_cfg.items() if key != "dsn"},
                "dsn": "<redacted local DSN>",
            },
            "manifest_validation": manifest_validation["summary"],
            "start_protocol_hashes": start_hashes,
            "route_preflight": route_preflight,
            "routing_preflight": routing_snapshot(),
            "runtime_environment_admission": None,
        }

    for temp_name in ("TMP", "TEMP", "TMPDIR"):
        temp_path = Path(os.environ[temp_name])
        if temp_path.exists() and any(temp_path.iterdir()):
            raise FileExistsError(
                f"H16 {temp_name} stopped being empty after preflight: {temp_path}"
            )
        temp_path.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=False)
    if runtime_environment_admission is not None:
        (out_dir / "runtime-environment-admission.json").write_text(
            json.dumps(runtime_environment_admission, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    logs_dir = out_dir / "stack-logs"
    logs_dir.mkdir(parents=True, exist_ok=False)
    wave_root = Path(env_cfg["artifacts_dir"])
    resource_preflight: dict[str, Any] = {}
    resource_preflight["route_preflight"] = route_preflight
    resource_preflight["routing_preflight"] = routing_snapshot()
    resource_preflight["runtime_environment_admission"] = runtime_environment_admission
    resource_preflight["r7_admission"] = r7_admission
    resource_preflight["setup_steps"] = []
    if live_jar is not None:
        resource_preflight["healthy_jar"] = {
            "path": str(live_jar),
            "sha256": _sha256_file(live_jar),
            "reference_manifest": str(DEFAULT_HEALTHY_JAR_MANIFEST),
        }
    if protected_root is not None:
        step_started = time.monotonic()
        resource_preflight["disk_before"] = check_disk_reserves(out_dir)
        resource_preflight["setup_steps"].append(
            {
                "step": "disk-reserve-preflight",
                "wall_seconds": round(time.monotonic() - step_started, 3),
            }
        )
        step_started = time.monotonic()
        resource_preflight["docker_ownership_before"] = inspect_docker_ownership()
        resource_preflight["setup_steps"].append(
            {
                "step": "docker-ownership-preflight",
                "wall_seconds": round(time.monotonic() - step_started, 3),
            }
        )
        if (
            resource_preflight["docker_ownership_before"]["meterproof_containers"]
            or resource_preflight["docker_ownership_before"]["meterproof_volumes"]
        ):
            raise RuntimeError(
                "Refusing P7.2 run while Meterproof containers or volumes already exist"
            )
        local_jar_available = bool(
            (jar_path and jar_path.is_file()) or DEFAULT_HEALTHY_JAR.is_file()
        )
        needs_java_build = any(
            item["family"] in JAVA_FAMILIES for item in route_preflight["routes"]
        )
        step_started = time.monotonic()
        resource_preflight["local_images"] = verify_local_images(
            ROOT, include_maven=(not local_jar_available or needs_java_build)
        )
        resource_preflight["setup_steps"].append(
            {
                "step": "local-pinned-image-preflight",
                "wall_seconds": round(time.monotonic() - step_started, 3),
            }
        )
        step_started = time.monotonic()
        resource_preflight["shared_memory_before"] = sample_docker_stats()
        resource_preflight["setup_steps"].append(
            {
                "step": "pre-run-memory-sample",
                "wall_seconds": round(time.monotonic() - step_started, 3),
            }
        )

    healthy_jar_started = time.monotonic()
    resolved_jar = _ensure_healthy_jar(
        repo_root=ROOT, work_root=out_dir, logs_dir=logs_dir, jar_path=jar_path
    )
    resource_preflight["setup_steps"].append(
        {
            "step": "healthy-jar-resolution",
            "wall_seconds": round(time.monotonic() - healthy_jar_started, 3),
        }
    )

    attempt_history: list[dict[str, Any]] = []
    records: list[dict[str, Any]] = []
    attempt_journal = out_dir / "attempt-history.jsonl"
    if attempt_journal.exists():
        raise FileExistsError(f"Refusing to reuse attempt journal {attempt_journal}")
    end_check: dict[str, Any] | None = None
    run_error: str | None = None
    run_succeeded = False
    shared_setup_steps: list[dict[str, Any]] = []

    def _record_attempt(entry: dict[str, Any]) -> None:
        attempt_history.append(entry)
        with attempt_journal.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())

    def _run_body(
        deadline_monotonic: float, resource_samples: list[dict[str, Any]]
    ) -> dict[str, Any]:
        nonlocal end_check, run_error, run_succeeded

        deadline_scope = (
            f"{COHORT_LIVE_TIMEOUT_S}-second (4-hour H18 checkpoint)"
            if mode == "cohort"
            else f"{LIVE_TIMEOUT_S}-second (60-minute)"
        )

        def check_deadline(step: str) -> None:
            if time.monotonic() >= deadline_monotonic:
                raise TimeoutError(f"H18 {deadline_scope} group deadline reached before {step}")

        try:
            check_deadline("bootstrap")
            if bootstrap:
                bootstrap_started = time.monotonic()
                bootstrap_clean_stack(
                    root=ROOT,
                    wave_root=wave_root,
                    dsn=env_cfg["dsn"],
                    connector=env_cfg["connector"],
                    slot=env_cfg["slot"],
                    ledger_path=Path(env_cfg["cut_registry"]),
                    logs_dir=logs_dir,
                )
                shared_setup_steps.append(
                    {
                        "step": "clean-stack-bootstrap",
                        "wall_seconds": round(time.monotonic() - bootstrap_started, 3),
                    }
                )
            from tools.meterproof.p7_bench_routes import (
                current_environment_write_paths,
                validate_invocation_paths,
            )

            validate_invocation_paths(
                allowed_root=Path(env_cfg["invocation_root"]),
                paths={
                    **current_environment_write_paths(),
                    "runner_output": out_dir,
                    "stack_logs": logs_dir,
                },
                allow_existing_owned=True,
            )
            resource_preflight["routing_after_bootstrap"] = routing_snapshot()

            for spec in selected_specs:
                cid = spec["case_id"]
                max_attempts = feasibility_attempt_limit(mode)
                last_exc: Exception | None = None
                for attempt_idx in range(1, max_attempts + 1):
                    check_deadline(f"{cid} attempt {attempt_idx}")
                    lock_check = verify_locked_hashes(locked_paths, start_hashes)
                    if not lock_check["matched"]:
                        raise RuntimeError(
                            f"Protocol/evaluator bytes changed before {cid}: {lock_check['mismatches']}"
                        )
                    attempt_dir = out_dir / "cases" / cid / "attempts" / f"attempt-{attempt_idx}"
                    attempt_dir.mkdir(parents=True, exist_ok=False)
                    attempt_start = attempt_dir / "attempt-start.json"
                    if attempt_start.exists():
                        raise FileExistsError(
                            f"Refusing to overwrite attempt metadata {attempt_start}"
                        )
                    attempt_start.write_text(
                        json.dumps(
                            {
                                "schema": "meterproof.p7.attempt_start.v1",
                                "case_id": cid,
                                "attempt": attempt_idx,
                                "pid": os.getpid(),
                                "started_at": datetime.now(UTC).isoformat(),
                                "source_binding": source_binding,
                            },
                            indent=2,
                            sort_keys=True,
                        )
                        + "\n",
                        encoding="utf-8",
                    )
                    t0 = time.monotonic()
                    try:
                        rec = _run_new_fullstack_attempt(
                            case_spec=spec,
                            attempt_dir=attempt_dir,
                            repo_root=ROOT,
                            env_cfg=env_cfg,
                            healthy_jar=resolved_jar,
                            source_binding=source_binding,
                            protocol_hashes_matched=lock_check["matched"],
                            jar_build_provenance={
                                "kind": "frozen-reference",
                                "reference_manifest": "docs/evidence/frozen_flink_jar_identity.v1.json",
                                "reference_manifest_sha256": _sha256_file(
                                    DEFAULT_HEALTHY_JAR_MANIFEST
                                ),
                            },
                            deadline_monotonic=deadline_monotonic,
                        )
                        _record_attempt(
                            {
                                "case_id": cid,
                                "attempt": attempt_idx,
                                "status": "PASSED",
                                "wall_seconds": round(time.monotonic() - t0, 3),
                                "attempt_dir": str(attempt_dir),
                            }
                        )
                        records.append(rec)
                        last_exc = None
                        break
                    except Exception as exc:  # noqa: BLE001 - retain failed attempt and retry once
                        last_exc = exc
                        failure_path = attempt_dir / "failure.log"
                        if failure_path.exists():
                            raise FileExistsError(
                                f"Refusing to overwrite failed-attempt log {failure_path}"
                            )
                        failure_path.write_text(f"{type(exc).__name__}: {exc}\n", encoding="utf-8")
                        _record_attempt(
                            {
                                "case_id": cid,
                                "attempt": attempt_idx,
                                "status": "FAILED",
                                "error": f"{type(exc).__name__}: {exc}",
                                "wall_seconds": round(time.monotonic() - t0, 3),
                                "attempt_dir": str(attempt_dir),
                            }
                        )
                if last_exc is not None:
                    raise RuntimeError(
                        f"Case {cid} exhausted {max_attempts} attempt(s): {last_exc}"
                    ) from last_exc

            check_deadline("protocol end check")
            end_check = verify_locked_hashes(locked_paths, start_hashes)
            if not end_check["matched"]:
                raise RuntimeError(f"Protocol lock violated mid-run: {end_check['mismatches']}")

            metrics = compute_benchmark_metrics(
                records,
                expected_primary_case_ids=selected_ids,
                allow_incomplete_cohort=False,
            )
            run_summary = {
                "schema": "meterproof.p7.benchmark_run.v2",
                "mode": "FEASIBILITY_PROBE"
                if mode == "feasibility_probe"
                else "CONFIRMATORY_COHORT",
                "excluded_from_confirmatory": mode == "feasibility_probe",
                "source_git_sha": source_git_sha,
                "source_tree_sha": source_tree_sha,
                "source_binding": source_binding,
                "protocol_lock_verified": end_check["matched"],
                "manifest_validation": manifest_validation["summary"],
                "route_preflight": route_preflight,
                "r7_admission": r7_admission,
                "runtime_environment_admission": runtime_environment_admission,
                "runner_invocation_count": 1,
                "case_execution_count": len(attempt_history),
                "case_attempt_limit": feasibility_attempt_limit(mode),
                "shared_setup_steps": [*resource_preflight["setup_steps"], *shared_setup_steps],
                "runner_work_wall_seconds": round(
                    time.monotonic() - invocation_started_monotonic, 3
                ),
                "selected_case_ids": selected_ids,
                "expected_primary_case_ids": primary_ids if mode == "cohort" else selected_ids,
                "attempt_history": attempt_history,
                "resource_preflight": resource_preflight,
                "resource_samples": list(resource_samples),
                "records": records,
                "metrics": metrics,
            }
            summary_path = out_dir / "run_summary.json"
            if summary_path.exists():
                raise FileExistsError(f"Refusing to overwrite run summary {summary_path}")
            summary_path.write_text(
                json.dumps(run_summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
            run_succeeded = True
            return run_summary
        except BaseException as exc:
            run_error = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            if end_check is None:
                try:
                    end_check = verify_locked_hashes(locked_paths, start_hashes)
                except BaseException as exc:  # noqa: BLE001 - preserve diagnostic with attempt history
                    end_check = {"matched": False, "error": f"{type(exc).__name__}: {exc}"}
            if not run_succeeded:
                partial_path = out_dir / "run_summary.partial.json"
                if partial_path.exists():
                    raise FileExistsError(
                        f"Refusing to overwrite partial run summary {partial_path}"
                    )
                partial_path.write_text(
                    json.dumps(
                        {
                            "schema": "meterproof.p7.benchmark_run.partial.v1",
                            "mode": mode.upper(),
                            "selected_case_ids": selected_ids,
                            "source_binding": source_binding,
                            "protocol_end_check": end_check,
                            "attempt_history": attempt_history,
                            "resource_preflight": resource_preflight,
                            "runtime_environment_admission": runtime_environment_admission,
                            "shared_setup_steps": [
                                *resource_preflight["setup_steps"],
                                *shared_setup_steps,
                            ],
                            "resource_samples": list(resource_samples),
                            "error": run_error,
                        },
                        indent=2,
                        sort_keys=True,
                    )
                    + "\n",
                    encoding="utf-8",
                )

    def _teardown_project() -> None:
        if teardown:
            proc = subprocess.run(
                [
                    "docker",
                    "compose",
                    "-f",
                    COMPOSE,
                    "--profile",
                    "full",
                    "down",
                    "-v",
                    "--remove-orphans",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if proc.returncode != 0:
                raise RuntimeError(
                    f"Project-only Docker teardown failed ({proc.returncode}): {proc.stderr}"
                )

    if protected_root is not None:
        supervised_started = time.monotonic()
        run_summary, diff_result, resource_samples = run_supervised_compose_interval(
            work_root=out_dir,
            attempt_dir=out_dir / "integrity",
            label="p7-bench-run",
            protected_root=protected_root,
            group_timeout_s=active_timeout_s,
            work_fn=_run_body,
            teardown_fn=_teardown_project,
        )
        supervised_wall_seconds = round(time.monotonic() - supervised_started, 3)
        resource_samples_path = out_dir / "resource-samples.json"
        if resource_samples_path.exists():
            raise FileExistsError(f"Refusing to overwrite resource samples {resource_samples_path}")
        resource_samples_path.write_text(
            json.dumps(resource_samples, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        resource_postflight = {
            "disk_after": check_disk_reserves(out_dir),
            "docker_ownership_after": inspect_docker_ownership(),
            "shared_memory_after": sample_docker_stats(),
        }
        resource_postflight_path = out_dir / "resource-postflight.json"
        if resource_postflight_path.exists():
            raise FileExistsError(
                f"Refusing to overwrite resource postflight {resource_postflight_path}"
            )
        resource_postflight_path.write_text(
            json.dumps(resource_postflight, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        if (
            resource_postflight["docker_ownership_after"]["meterproof_containers"]
            or resource_postflight["docker_ownership_after"]["meterproof_volumes"]
        ):
            raise RuntimeError("Project teardown left Meterproof containers or volumes")
        invocation_timing_path = out_dir / "invocation-timing.json"
        if invocation_timing_path.exists():
            raise FileExistsError(
                f"Refusing to overwrite invocation timing {invocation_timing_path}"
            )
        invocation_timing_path.write_text(
            json.dumps(
                {
                    "schema": "meterproof.p7.invocation_timing.v1",
                    "invocation_started_at": invocation_started_at,
                    "invocation_wall_seconds": round(
                        time.monotonic() - invocation_started_monotonic, 3
                    ),
                    "supervised_interval_wall_seconds": supervised_wall_seconds,
                    "shared_setup_steps": [*resource_preflight["setup_steps"], *shared_setup_steps],
                    "case_attempt_history": run_summary["attempt_history"],
                    "integrity_diff": diff_result,
                    "resource_samples": resource_samples,
                    "resource_postflight": resource_postflight,
                },
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    else:
        run_summary = _run_body(time.monotonic() + active_timeout_s, [])
        diff_result = {"status": "NOT_APPLICABLE_TEST_MODE"}

    bracket_out = {
        "schema": "meterproof.p7.bracket_summary.v1",
        "integrity_diff": diff_result,
        "run_summary_path": str(out_dir / "run_summary.json"),
        "resource_preflight": resource_preflight,
        "resource_postflight": resource_postflight,
        "r7_admission": r7_admission,
    }
    bracket_path = out_dir / "bracket_summary.json"
    if bracket_path.exists():
        raise FileExistsError(f"Refusing to overwrite bracket summary {bracket_path}")
    bracket_path.write_text(
        json.dumps(bracket_out, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return run_summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--labels", type=Path, default=DEFAULT_LABELS_V2)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument(
        "--mode", choices=("feasibility_probe", "cohort"), default="feasibility_probe"
    )
    parser.add_argument(
        "--case-ids",
        default="",
        help="Comma-separated case IDs; cohort defaults to all primary cases",
    )
    parser.add_argument("--jar", type=Path, default=None)
    parser.add_argument("--protected-root", type=Path, default=None)
    parser.add_argument("--no-bootstrap", action="store_true")
    parser.add_argument("--no-teardown", action="store_true")
    run_mode = parser.add_mutually_exclusive_group()
    run_mode.add_argument("--dry-run", action="store_true")
    run_mode.add_argument("--admission-only", action="store_true")
    args = parser.parse_args(argv)

    cids = [c.strip() for c in args.case_ids.split(",") if c.strip()]
    try:
        res = run_benchmark(
            labels_path=args.labels,
            out_dir=args.out_dir,
            mode=args.mode,
            case_ids=cids,
            jar_path=args.jar,
            bootstrap=not args.no_bootstrap,
            teardown=not args.no_teardown,
            protected_root=args.protected_root,
            dry_run=args.dry_run,
            admission_only=args.admission_only,
        )
    except RuntimeEnvironmentNotAdmitted as exc:
        refusal = {"ok": False, "error": str(exc)}
        if args.admission_only:
            refusal["evidence"] = exc.evidence
        else:
            refusal["evidence_path"] = str(args.out_dir / "runtime-environment-admission.json")
        print(json.dumps(refusal, sort_keys=True))
        return 2
    print(
        json.dumps(
            {
                "ok": True,
                "mode": args.mode,
                "cases": res.get("selected_case_ids", cids),
                "result_keys": list(res.keys()),
                "admission_only": args.admission_only,
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
