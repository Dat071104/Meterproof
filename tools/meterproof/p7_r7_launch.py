"""Committed, offline-only launcher for the bounded P7.2 r7 feasibility matrix."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from tools.meterproof.p7_bench_routes import ALL_R7_CASE_GROUPS, FEASIBILITY_MAX_CASES
from tools.meterproof.p7_bench_run import (
    DEFAULT_HEALTHY_JAR,
    H16_PATH_ENV_VARS,
    H16_REQUIRED_ENV_VARS,
    ROOT,
)
from tools.meterproof.p7_r7_evidence import rehearse_evidence_contract
from tools.meterproof.p7_r7_setup import rehearse_setup_contract

_DEFAULT_PROTECTED_ROOT = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof")
PROTECTED_ROOT: Path | str | None = _DEFAULT_PROTECTED_ROOT
PROBE_ROOT: Path | str | None = Path(
    "D:/DATA_ENGINEER/METERPROOF/.meterproof/wave09/09a/p7.2/feasibility/probe-r7"
)
REPO_ROOT = ROOT
P71_UV_CACHE_SOURCE: Path | str | None = (
    _DEFAULT_PROTECTED_ROOT / "wave09/09a/p7.1/repro-work/uv-cache"
)
HEALTHY_JAR: Path | None = DEFAULT_HEALTHY_JAR
PINNED_PYTHON: Path | str | None = Path("C:/Users/ADMIN/miniconda3/python.exe")
UV_EXECUTABLE: Path | str | None = shutil.which("uv") or shutil.which("uv.exe")
P7_PORT = 54339
P7_LOCAL_DSN = "postgresql://meterproof_local:meterproof_local_only@127.0.0.1:54339/meterproof"
UV_SYNC_TIMEOUT_SECONDS = 600
UV_PROBE_TIMEOUT_SECONDS = 30
LAUNCH_ENV_NAMES = tuple(sorted({*H16_REQUIRED_ENV_VARS, "UV_OFFLINE"}))

_SENSITIVE_NAMES = {".env", "openrouter.env"}
_SENSITIVE_SUFFIXES = (".key", ".pem", ".p12", ".pfx")


class LaunchRefused(RuntimeError):
    """A plan or environment failed closed before starting the P7 runner."""


@dataclass(frozen=True)
class InvocationPlan:
    invocation_id: str
    attempt_number: int
    case_ids: tuple[str, ...]
    attempt_root: Path
    invocation_root: Path
    h16_root: Path
    uv_cache: Path
    uv_environment: Path
    runner_python: Path
    out_dir: Path
    protected_root: Path
    repo_root: Path
    healthy_jar: Path
    pinned_python: Path
    uv_executable: Path
    port: int


def _required_path(name: str, raw: Path | str | None) -> Path:
    if raw is None or not str(raw).strip():
        raise LaunchRefused(f"required {name} path is empty or unset")
    try:
        return Path(raw).expanduser().resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise LaunchRefused(f"required {name} path is unresolved: {raw}") from exc


def _is_under(path: Path, root: Path) -> bool:
    try:
        path.resolve(strict=False).relative_to(root.resolve(strict=False))
        return True
    except ValueError:
        return False


def build_invocation_plan(
    invocation_id: str, attempt_root: Path | str, *, rehearsal: bool = False
) -> InvocationPlan:
    """Resolve all invocation inputs from the committed matrix and authorized roots."""
    invocation = invocation_id.strip().casefold()
    if invocation not in ALL_R7_CASE_GROUPS:
        raise LaunchRefused(f"invocation is not in the committed r7 matrix: {invocation_id!r}")
    pair = ALL_R7_CASE_GROUPS[invocation]
    if not (1 <= len(pair) <= FEASIBILITY_MAX_CASES) or not all(
        isinstance(case_id, str) and case_id.strip() for case_id in pair
    ):
        raise LaunchRefused(f"committed r7 pair is incomplete for {invocation}")

    protected_root = _required_path("protected root", PROTECTED_ROOT)
    probe_root = _required_path("authorized probe root", PROBE_ROOT)
    repo_root = _required_path("repository root", REPO_ROOT)
    cache_source = _required_path("uv cache source", P71_UV_CACHE_SOURCE)
    healthy_jar = _required_path("healthy JAR", HEALTHY_JAR)
    pinned_python = _required_path("explicit Python 3.13.9", PINNED_PYTHON)
    uv_executable = _required_path("uv executable", UV_EXECUTABLE)

    if not protected_root.is_dir() or not probe_root.is_dir() or not repo_root.is_dir():
        raise LaunchRefused("protected, probe and repository roots must be existing directories")
    if not _is_under(probe_root, protected_root):
        raise LaunchRefused("authorized probe root is outside the protected evidence root")
    if not cache_source.is_dir():
        raise LaunchRefused(f"authorized P7.1 uv cache source is not a directory: {cache_source}")
    if not healthy_jar.is_file() or not pinned_python.is_file() or not uv_executable.is_file():
        raise LaunchRefused("healthy JAR, explicit Python and uv must resolve to existing files")

    raw_attempt = str(attempt_root).strip()
    if not raw_attempt:
        raise LaunchRefused("attempt root path is empty or unset")
    try:
        attempt = Path(raw_attempt).expanduser().resolve(strict=False)
    except (OSError, RuntimeError) as exc:
        raise LaunchRefused(f"attempt root is unresolved: {attempt_root}") from exc
    if rehearsal:
        match = re.fullmatch(r"rehearsal-(\d+)", attempt.name.casefold())
        if match is None:
            raise LaunchRefused(f"rehearsal root must be named rehearsal-<n>: {attempt}")
        attempt_number = int(match.group(1))
    else:
        attempt_match = re.fullmatch(
            rf"{re.escape(invocation)}-attempt-(\d+)", attempt.name.casefold()
        )
        if attempt_match is None:
            raise LaunchRefused(
                f"attempt root name does not match invocation {invocation}: {attempt}"
            )
        attempt_number = int(attempt_match.group(1))
    if attempt.parent != probe_root or not _is_under(attempt, probe_root):
        raise LaunchRefused(f"attempt root is outside authorized probe root: {attempt}")
    if "advisor-repro" in {part.casefold() for part in attempt.parts}:
        raise LaunchRefused("advisor-repro is read-only")

    invocation_root = attempt / invocation
    h16_root = invocation_root / "h16"
    uv_cache = h16_root / "uv-cache"
    uv_environment = h16_root / "uv-env"
    runner_python = uv_environment / "Scripts" / "python.exe"
    out_dir = invocation_root / "runner"
    derived_paths = (
        attempt,
        invocation_root,
        h16_root,
        uv_cache,
        uv_environment,
        runner_python,
        out_dir,
    )
    if any(not str(path).strip() or not _is_under(path, attempt) for path in derived_paths):
        raise LaunchRefused("a derived invocation path is empty or outside the attempt root")

    if not (1 <= P7_PORT <= 65535):
        raise LaunchRefused(f"invalid P7.2 port: {P7_PORT}")
    return InvocationPlan(
        invocation_id=invocation,
        attempt_number=attempt_number,
        case_ids=tuple(pair),
        attempt_root=attempt,
        invocation_root=invocation_root,
        h16_root=h16_root,
        uv_cache=uv_cache,
        uv_environment=uv_environment,
        runner_python=runner_python,
        out_dir=out_dir,
        protected_root=protected_root,
        repo_root=repo_root,
        healthy_jar=healthy_jar,
        pinned_python=pinned_python,
        uv_executable=uv_executable,
        port=P7_PORT,
    )


def build_h16_environment(
    plan: InvocationPlan, *, base: dict[str, str] | None = None
) -> dict[str, str]:
    """Return complete H16 exports with every writable path fresh under the invocation."""
    env = dict(os.environ if base is None else base)
    for name in (*H16_REQUIRED_ENV_VARS, "METERPROOF_API_CLIENTS_FILE", "METERPROOF_DATABASE_URL"):
        env.pop(name, None)

    h16 = plan.h16_root
    artifacts = h16 / "p5-artifacts"
    namespace = f"{plan.invocation_id}_a{plan.attempt_number}"
    env.update(
        {
            "UV_PROJECT_ENVIRONMENT": str(plan.uv_environment),
            "UV_CACHE_DIR": str(plan.uv_cache),
            "UV_OFFLINE": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
            "METERPROOF_P5_ARTIFACTS": str(artifacts),
            "METERPROOF_P5_DATABASE_URL": P7_LOCAL_DSN.replace(":54339/", f":{plan.port}/"),
            "METERPROOF_P5_CONNECTOR": f"mp_{namespace}_connector",
            "METERPROOF_P5_SLOT": f"mp_{namespace}_slot",
            "METERPROOF_P4_CUT_REGISTRY": str(h16 / "p4" / "cdc-cut-registry.sqlite3"),
            "METERPROOF_WAVE06_ARTIFACTS": str(h16 / "wave06-artifacts"),
            "METERPROOF_P6_ARTIFACT_ROOT": str(h16 / "p6-artifacts"),
            "METERPROOF_P6_REDIRECT_WRITES": "1",
            "METERPROOF_FLINK_CHECKPOINTS_DIR": str(artifacts / "flink-checkpoints"),
            "METERPROOF_POSTGRES_PORT": str(plan.port),
            "METERPROOF_CONNECT_PLUGINS_DIR": str(artifacts / "connect-plugins"),
            "METERPROOF_M2_DIR": str(h16 / "m2-cache"),
            "MYPY_CACHE_DIR": str(h16 / "mypy-cache"),
            "DBT_TARGET_PATH": str(h16 / "dbt-target"),
            "DBT_LOG_PATH": str(h16 / "dbt-logs"),
            "TMP": str(h16 / "runner-tmp"),
            "TEMP": str(h16 / "runner-temp"),
            "TMPDIR": str(h16 / "runner-tmpdir"),
        }
    )
    validate_h16_environment(plan, env)
    return env


def validate_h16_environment(plan: InvocationPlan, env: dict[str, str]) -> None:
    for name in H16_REQUIRED_ENV_VARS:
        if not env.get(name, "").strip():
            state = "empty" if name in env else "unset"
            raise LaunchRefused(f"{name} is {state}")
    if "METERPROOF_API_CLIENTS_FILE" in env:
        raise LaunchRefused("METERPROOF_API_CLIENTS_FILE must not be inherited")
    if env["PYTHONDONTWRITEBYTECODE"] != "1" or env["METERPROOF_P6_REDIRECT_WRITES"] != "1":
        raise LaunchRefused("H16 bytecode and P6 write redirection values are invalid")
    for name in H16_PATH_ENV_VARS:
        raw = env.get(name)
        if raw is None:
            continue
        if not raw.strip():
            raise LaunchRefused(f"{name} is empty")
        path = Path(raw).expanduser().resolve(strict=False)
        if not _is_under(path, plan.invocation_root):
            raise LaunchRefused(f"{name} resolves outside invocation root: {path}")
        if "advisor-repro" in {part.casefold() for part in path.parts}:
            raise LaunchRefused(f"{name} resolves into read-only advisor-repro")
    exact_paths = {
        "UV_PROJECT_ENVIRONMENT": plan.uv_environment,
        "UV_CACHE_DIR": plan.uv_cache,
    }
    for name, expected in exact_paths.items():
        observed = Path(env[name]).expanduser().resolve(strict=False)
        if os.path.normcase(str(observed)) != os.path.normcase(str(expected.resolve(strict=False))):
            raise LaunchRefused(f"{name} differs from the derived invocation path")

    if env["UV_OFFLINE"] != "1":
        raise LaunchRefused("UV_OFFLINE must be 1 for every invocation child")
    try:
        dsn = urlsplit(env["METERPROOF_P5_DATABASE_URL"])
        dsn_port = dsn.port
    except ValueError as exc:
        raise LaunchRefused("H16 local database URL is invalid") from exc
    if (dsn.hostname or "").casefold() not in {"127.0.0.1", "localhost", "::1"}:
        raise LaunchRefused("H16 database URL must point to the local P7.2 database")
    if dsn_port != plan.port or env["METERPROOF_POSTGRES_PORT"] != str(plan.port):
        raise LaunchRefused("H16 database URL and port export must match the derived port")


def build_uv_sync_argv(plan: InvocationPlan) -> list[str]:
    return [
        str(plan.uv_executable),
        "sync",
        "--locked",
        "--offline",
        "--all-groups",
        "--python",
        str(plan.pinned_python),
    ]


def validate_uv_sync_argv(plan: InvocationPlan, argv: Sequence[str]) -> None:
    expected = build_uv_sync_argv(plan)
    if "--offline" not in argv:
        raise LaunchRefused("uv sync must include --offline")
    if list(argv) != expected:
        raise LaunchRefused("uv sync must exactly match the locked offline all-groups command")


def validate_uv_runtime(
    plan: InvocationPlan,
    *,
    executable: Path | str,
    prefix: Path | str,
    version: Sequence[int],
) -> None:
    observed_executable = Path(executable).expanduser().resolve(strict=False)
    observed_prefix = Path(prefix).expanduser().resolve(strict=False)
    expected_python = plan.runner_python.resolve(strict=False)
    expected_prefix = plan.uv_environment.resolve(strict=False)
    if os.path.normcase(str(observed_executable)) != os.path.normcase(str(expected_python)):
        raise LaunchRefused("runner interpreter must be the invocation uv environment Python")
    if os.path.normcase(str(observed_prefix)) != os.path.normcase(str(expected_prefix)):
        raise LaunchRefused("runner sys.prefix must equal the invocation UV_PROJECT_ENVIRONMENT")
    if tuple(int(part) for part in version[:3]) != (3, 13, 9):
        raise LaunchRefused("invocation uv environment must report Python 3.13.9")


def build_runner_argv(plan: InvocationPlan, *, admission_only: bool = False) -> list[str]:
    argv = [
        str(plan.runner_python),
        "-B",
        "-m",
        "tools.meterproof.p7_bench_run",
        "--labels",
        str(plan.repo_root / "docs/benchmark/labels.v2.json"),
        "--out-dir",
        str(plan.out_dir),
        "--mode",
        "feasibility_probe",
        "--case-ids",
        ",".join(plan.case_ids),
        "--jar",
        str(plan.healthy_jar),
        "--protected-root",
        str(plan.protected_root),
    ]
    if admission_only:
        argv.append("--admission-only")
    return argv


def _validate_argv_pair(plan: InvocationPlan) -> tuple[list[str], list[str]]:
    live = build_runner_argv(plan)
    admission = build_runner_argv(plan, admission_only=True)
    if admission.count("--admission-only") != 1:
        raise LaunchRefused(
            "admission rehearsal argv must include exactly one --admission-only flag"
        )
    if [item for item in admission if item != "--admission-only"] != live:
        raise LaunchRefused("admission and live argv differ by more than --admission-only")
    return admission, live


def _sensitive_file(path: Path) -> bool:
    name = path.name.casefold()
    return (
        name in _SENSITIVE_NAMES
        or name.startswith(".env.")
        or path.suffix.casefold() in _SENSITIVE_SUFFIXES
    )


def _tree_manifest(root: Path) -> dict[str, Any]:
    resolved = root.resolve(strict=True)
    entries: list[tuple[str, str, int]] = []
    excluded = 0
    for path in sorted(resolved.rglob("*")):
        if path.is_symlink():
            raise LaunchRefused(f"cache contains a reparse path; refusing to follow it: {path}")
        if not path.is_file():
            continue
        if _sensitive_file(path):
            excluded += 1
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        entries.append((path.relative_to(resolved).as_posix(), digest, path.stat().st_size))
    payload = json.dumps(entries, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return {
        "root": str(resolved),
        "files": len(entries),
        "bytes": sum(entry[2] for entry in entries),
        "excluded_sensitive_paths": excluded,
        "tree_sha256": hashlib.sha256(payload).hexdigest(),
    }


def _exclusive_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def _exclusive_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(value)
        handle.flush()
        os.fsync(handle.fileno())


def _next_log_path(directory: Path, stem: str, suffix: str) -> Path:
    index = 1
    while True:
        candidate = directory / f"{stem}-{index:02d}{suffix}"
        if not candidate.exists():
            return candidate
        index += 1


def _append_journal(plan: InvocationPlan, event: dict[str, Any]) -> None:
    journal = plan.invocation_root / "launch-journal.jsonl"
    journal.parent.mkdir(parents=True, exist_ok=True)
    if journal.is_symlink():
        raise LaunchRefused("launch journal is a reparse path")
    with journal.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def _ensure_invocation_directories(plan: InvocationPlan) -> None:
    authorized_probe_root = _required_path("authorized probe root", PROBE_ROOT)
    if not plan.attempt_root.exists():
        plan.attempt_root.mkdir(parents=True, exist_ok=False)
    if plan.attempt_root.is_symlink() or not _is_under(plan.attempt_root, authorized_probe_root):
        raise LaunchRefused("attempt root changed or escaped the authorized probe root")
    if plan.invocation_root.is_symlink():
        raise LaunchRefused("invocation root is a reparse path")
    plan.invocation_root.mkdir(parents=True, exist_ok=True)
    if plan.out_dir.exists():
        raise LaunchRefused(f"runner output already exists; refusing reuse: {plan.out_dir}")


def _prepare_uv_cache(plan: InvocationPlan) -> dict[str, Any]:
    source = _required_path("uv cache source", P71_UV_CACHE_SOURCE)
    source_manifest = _tree_manifest(source)
    receipt_path = plan.h16_root / "uv-cache-copy-manifest.json"
    if plan.uv_cache.exists():
        if not plan.uv_cache.is_dir() or not receipt_path.is_file():
            raise LaunchRefused(
                "existing uv cache lacks a verifiable copy receipt; refusing overwrite"
            )
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        copied_manifest = _tree_manifest(plan.uv_cache)
        if receipt.get("source_tree_sha256") != source_manifest["tree_sha256"]:
            raise LaunchRefused("retained P7.1 uv cache changed since the first copy")
        if receipt.get("copy_tree_sha256") != copied_manifest["tree_sha256"]:
            raise LaunchRefused("invocation uv cache differs from its first-copy receipt")
        return receipt
    if receipt_path.exists():
        raise LaunchRefused("uv cache copy receipt exists while its destination is absent")

    plan.uv_cache.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, plan.uv_cache, symlinks=True)
    copied_manifest = _tree_manifest(plan.uv_cache)
    if copied_manifest["tree_sha256"] != source_manifest["tree_sha256"]:
        raise LaunchRefused("fresh uv cache copy differs from its retained P7.1 source")
    receipt = {
        "schema": "meterproof.p7.r7-uv-cache-copy.v1",
        "source": source_manifest,
        "copy": copied_manifest,
        "source_tree_sha256": source_manifest["tree_sha256"],
        "copy_tree_sha256": copied_manifest["tree_sha256"],
    }
    _exclusive_json(receipt_path, receipt)
    return receipt


def _run_uv_sync(plan: InvocationPlan, env: dict[str, str]) -> dict[str, Any]:
    argv = build_uv_sync_argv(plan)
    validate_uv_sync_argv(plan, argv)
    sync_env = dict(env)
    sync_env["UV_OFFLINE"] = "1"
    log_path = _next_log_path(plan.invocation_root, "uv-sync", ".log")
    started = datetime.now(UTC).isoformat()
    try:
        result = subprocess.run(
            argv,
            cwd=plan.repo_root,
            env=sync_env,
            capture_output=True,
            text=True,
            timeout=UV_SYNC_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        stdout = (
            exc.stdout.decode(errors="replace")
            if isinstance(exc.stdout, bytes)
            else (exc.stdout or "")
        )
        stderr = (
            exc.stderr.decode(errors="replace")
            if isinstance(exc.stderr, bytes)
            else (exc.stderr or "")
        )
        _exclusive_text(log_path, f"{stdout}\n{stderr}")
        raise LaunchRefused("offline uv sync exceeded its 10-minute ceiling") from exc
    _exclusive_text(log_path, f"[stdout]\n{result.stdout}\n[stderr]\n{result.stderr}")
    record = {
        "argv": argv,
        "native_exit": result.returncode,
        "started_at_utc": started,
        "ended_at_utc": datetime.now(UTC).isoformat(),
        "offline": "--offline" in argv and sync_env.get("UV_OFFLINE") == "1",
        "env_names": LAUNCH_ENV_NAMES,
        "log": str(log_path),
    }
    receipt_path = _next_log_path(plan.invocation_root, "uv-sync-result", ".json")
    _exclusive_json(receipt_path, record)
    _append_journal(plan, {"event": "uv_sync_completed", **record})
    if result.returncode != 0:
        raise LaunchRefused(f"locked offline uv sync exited {result.returncode}: {log_path}")
    if not record["offline"]:
        raise LaunchRefused("uv sync did not prove offline mode")
    sync_output = f"{result.stdout}\n{result.stderr}".casefold()
    if "downloading" in sync_output or "downloaded" in sync_output:
        raise LaunchRefused("uv sync output indicates a network/package download")
    return record


def _build_uv_child_environment(plan: InvocationPlan, runner_env: dict[str, str]) -> dict[str, str]:
    """Give uv tools a separate fresh temp directory from the H16 runner paths."""
    sync_temp = plan.h16_root / "uv-sync-tmp"
    if sync_temp.exists() or sync_temp.is_symlink():
        raise LaunchRefused(f"uv sync temp already exists; refusing reuse: {sync_temp}")
    try:
        sync_temp.mkdir(parents=True, exist_ok=False)
    except OSError as exc:
        raise LaunchRefused(f"cannot create fresh uv sync temp directory: {sync_temp}") from exc

    child_env = dict(runner_env)
    for name in ("TMP", "TEMP", "TMPDIR"):
        child_env[name] = str(sync_temp)
    validate_h16_environment(plan, child_env)
    return child_env


def _probe_uv_runtime(plan: InvocationPlan, env: dict[str, str]) -> dict[str, Any]:
    if not plan.runner_python.is_file():
        raise LaunchRefused(f"uv sync did not create the invocation Python: {plan.runner_python}")
    script = (
        "import json,sys; print(json.dumps({'executable':sys.executable,'prefix':sys.prefix,"
        "'version':list(sys.version_info[:3])}))"
    )
    argv = [str(plan.runner_python), "-B", "-c", script]
    result = subprocess.run(
        argv,
        cwd=plan.repo_root,
        env=env,
        capture_output=True,
        text=True,
        timeout=UV_PROBE_TIMEOUT_SECONDS,
        check=False,
    )
    log_path = _next_log_path(plan.invocation_root, "uv-python-probe", ".log")
    _exclusive_text(log_path, f"[stdout]\n{result.stdout}\n[stderr]\n{result.stderr}")
    if result.returncode != 0:
        raise LaunchRefused(f"invocation Python identity probe exited {result.returncode}")
    try:
        observed = json.loads(result.stdout)
        validate_uv_runtime(
            plan,
            executable=observed["executable"],
            prefix=observed["prefix"],
            version=observed["version"],
        )
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        if isinstance(exc, LaunchRefused):
            raise
        raise LaunchRefused("invocation Python identity probe returned invalid evidence") from exc
    evidence = {
        **observed,
        "expected_python": str(plan.runner_python),
        "expected_prefix": str(plan.uv_environment),
        "log": str(log_path),
    }
    _exclusive_json(_next_log_path(plan.invocation_root, "uv-python-identity", ".json"), evidence)
    return evidence


def prepare_uv_environment(
    plan: InvocationPlan, *, env: dict[str, str] | None = None
) -> dict[str, Any]:
    """Copy the retained cache and admit a fresh locked uv environment without network access."""
    _ensure_invocation_directories(plan)
    child_env = build_h16_environment(plan) if env is None else env
    validate_h16_environment(plan, child_env)
    cache = _prepare_uv_cache(plan)
    uv_child_env = _build_uv_child_environment(plan, child_env)
    sync = _run_uv_sync(plan, uv_child_env)
    identity = _probe_uv_runtime(plan, uv_child_env)
    return {"cache": cache, "sync": sync, "python": identity}


def _check_no_python_or_uv_process() -> None:
    if os.name != "nt":
        return
    script = r"""
$ErrorActionPreference = 'Stop'
try {
    $runnerProcesses = @(
        Get-CimInstance Win32_Process | Where-Object {
            $_.Name -match '^(python|pythonw|uv)(\.exe)?$' -and
            $_.CommandLine -match '(?i)(tools\.meterproof\.p7_bench_run|p7_bench_run\.py)'
        } | ForEach-Object {
            [pscustomobject]@{ pid = $_.ProcessId; started = $_.CreationDate }
        }
    )
    [pscustomobject]@{ processes = $runnerProcesses } | ConvertTo-Json -Compress -Depth 4
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 2
}
"""
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    if result.returncode != 0:
        raise LaunchRefused(
            "cannot verify P7 runner PID/command inventory; refusing duplicate launch"
        )
    try:
        inventory = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise LaunchRefused("P7 runner process inventory returned invalid JSON") from exc
    if not isinstance(inventory, dict) or not isinstance(inventory.get("processes"), list):
        raise LaunchRefused("P7 runner process inventory did not return a process list")
    processes = inventory["processes"]
    if processes:
        details = [
            f"PID {row.get('pid', 'unknown')} start={row.get('started', 'unknown')}"
            for row in processes
            if isinstance(row, dict)
        ]
        raise LaunchRefused(
            "surviving P7 runner process detected; inspect PID, command, start, logs and Docker ownership: "
            + ", ".join(details)
        )


def _check_port(plan: InvocationPlan) -> None:
    for address, family in (("127.0.0.1", socket.AF_INET), ("::1", socket.AF_INET6)):
        try:
            with socket.socket(family, socket.SOCK_STREAM) as probe:
                if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                    probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                probe.bind((address, plan.port))
        except OSError as exc:
            raise LaunchRefused(
                f"P7.2 port {plan.port} cannot be exclusively bound on {address}; "
                "it may be excluded or occupied"
            ) from exc


def _next_runner_log(plan: InvocationPlan, stem: str) -> Path:
    return _next_log_path(plan.invocation_root, stem, ".log")


def _run_runner_process(
    plan: InvocationPlan,
    *,
    argv: list[str],
    env: dict[str, str],
    phase: str,
) -> dict[str, Any]:
    stdout_path = _next_runner_log(plan, f"{phase}-stdout")
    stderr_path = _next_runner_log(plan, f"{phase}-stderr")
    started = datetime.now(UTC).isoformat()
    started_monotonic = time.monotonic()
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    with (
        stdout_path.open("x", encoding="utf-8", newline="\n") as stdout_file,
        stderr_path.open("x", encoding="utf-8", newline="\n") as stderr_file,
    ):
        process = subprocess.Popen(
            argv,
            cwd=plan.repo_root,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=stdout_file,
            stderr=stderr_file,
            text=True,
            creationflags=creationflags,
        )
        _append_journal(
            plan,
            {
                "event": f"{phase}_started",
                "pid": process.pid,
                "argv": argv,
                "env_names": LAUNCH_ENV_NAMES,
                "stdout": str(stdout_path),
                "stderr": str(stderr_path),
                "started_at_utc": started,
            },
        )
        while process.poll() is None:
            time.sleep(1)
        native_exit = process.wait()
    completed = {
        "event": f"{phase}_completed",
        "pid": process.pid,
        "native_exit": native_exit,
        "wall_seconds": round(time.monotonic() - started_monotonic, 3),
        "started_at_utc": started,
        "ended_at_utc": datetime.now(UTC).isoformat(),
        "argv": argv,
        "env_names": LAUNCH_ENV_NAMES,
        "stdout": str(stdout_path),
        "stderr": str(stderr_path),
    }
    _append_journal(plan, completed)
    return {**completed, "stdout_text": stdout_path.read_text(encoding="utf-8")}


def _verify_admission_success(plan: InvocationPlan, result: dict[str, Any]) -> None:
    if result["native_exit"] != 0:
        raise LaunchRefused(
            f"--admission-only rehearsal exited {result['native_exit']}; no live launch was made"
        )
    if plan.out_dir.exists():
        raise LaunchRefused("--admission-only created the runner output directory")
    try:
        payload = json.loads(result["stdout_text"])
    except json.JSONDecodeError as exc:
        raise LaunchRefused("--admission-only did not return its JSON admission receipt") from exc
    if payload.get("ok") is not True or payload.get("admission_only") is not True:
        raise LaunchRefused("--admission-only JSON did not prove every pre-C4 gate passed")


def launch_invocation(
    invocation_id: str, attempt_root: Path | str, *, rehearse: bool = False
) -> int:
    """Prepare and admit an invocation; only non-rehearsal mode may start its live runner."""
    plan = build_invocation_plan(invocation_id, attempt_root, rehearsal=rehearse)
    env = build_h16_environment(plan)
    _ensure_invocation_directories(plan)
    admission_argv, live_argv = _validate_argv_pair(plan)
    _append_journal(
        plan,
        {
            "event": "launch_plan_created",
            "invocation_id": plan.invocation_id,
            "case_ids": list(plan.case_ids),
            "paths": {
                "attempt_root": str(plan.attempt_root),
                "invocation_root": str(plan.invocation_root),
                "h16_root": str(plan.h16_root),
                "uv_cache": str(plan.uv_cache),
                "uv_environment": str(plan.uv_environment),
                "runner_python": str(plan.runner_python),
                "runner_out_dir": str(plan.out_dir),
                "protected_root": str(plan.protected_root),
                "repository_root": str(plan.repo_root),
                "healthy_jar": str(plan.healthy_jar),
                "pinned_python": str(plan.pinned_python),
                "uv_executable": str(plan.uv_executable),
                "uv_cache_source": str(_required_path("uv cache source", P71_UV_CACHE_SOURCE)),
            },
            "admission_argv": admission_argv,
            "live_argv": live_argv,
            "argv_delta": ["--admission-only"],
            "env_names": list(LAUNCH_ENV_NAMES),
        },
    )
    _check_no_python_or_uv_process()
    _check_port(plan)
    k2_started_at = datetime.now(UTC).isoformat()
    k2_started_monotonic = time.monotonic()
    preparation = prepare_uv_environment(plan, env=env)
    k2_ended_at = datetime.now(UTC).isoformat()
    k2_wall_seconds = round(time.monotonic() - k2_started_monotonic, 3)
    if plan.out_dir.exists():
        raise LaunchRefused(f"runner output appeared before admission: {plan.out_dir}")

    admission_result = _run_runner_process(plan, argv=admission_argv, env=env, phase="admission")
    _verify_admission_success(plan, admission_result)
    _append_journal(
        plan,
        {
            "event": "admission_passed",
            "invocation_id": plan.invocation_id,
            "case_ids": list(plan.case_ids),
            "attempt_root": str(plan.attempt_root),
            "preparation": preparation,
            "k2_started_at_utc": k2_started_at,
            "k2_ended_at_utc": k2_ended_at,
            "k2_wall_seconds": k2_wall_seconds,
            "admission_argv": admission_argv,
            "live_argv": live_argv,
            "argv_delta": ["--admission-only"],
            "env_names": LAUNCH_ENV_NAMES,
            "runner_out_dir_absent": True,
        },
    )

    _check_no_python_or_uv_process()
    _check_port(plan)
    if plan.out_dir.exists():
        raise LaunchRefused(f"runner output appeared after rehearsal: {plan.out_dir}")
    if rehearse:
        try:
            setup_receipt = rehearse_setup_contract(
                repo_root=plan.repo_root,
                case_ids=plan.case_ids,
                scratch_dir=plan.invocation_root / "setup-scratch",
                healthy_jar=plan.healthy_jar,
            )
        except (ValueError, OSError) as exc:
            _append_journal(plan, {"event": "setup_contract_failed", "reason": str(exc)})
            raise LaunchRefused(f"offline setup-contract rehearsal failed: {exc}") from exc
        setup_path = plan.invocation_root / "setup-contract.json"
        _exclusive_json(setup_path, setup_receipt)
        try:
            evidence_receipt = rehearse_evidence_contract(
                repo_root=plan.repo_root,
                case_ids=plan.case_ids,
                scratch_dir=plan.invocation_root / "evidence-scratch",
                healthy_jar=plan.healthy_jar,
            )
        except (ValueError, OSError) as exc:
            _append_journal(plan, {"event": "evidence_contract_failed", "reason": str(exc)})
            raise LaunchRefused(f"offline evidence-contract rehearsal failed: {exc}") from exc
        evidence_path = plan.invocation_root / "evidence-contract.json"
        _exclusive_json(evidence_path, evidence_receipt)
        rehearsal_event = {
            "event": "rehearsal_passed",
            "invocation_id": plan.invocation_id,
            "case_ids": list(plan.case_ids),
            "attempt_root": str(plan.attempt_root),
            "invocation_root": str(plan.invocation_root),
            "preparation": preparation,
            "k2_started_at_utc": k2_started_at,
            "k2_ended_at_utc": k2_ended_at,
            "k2_wall_seconds": k2_wall_seconds,
            "admission_argv": admission_argv,
            "live_argv": live_argv,
            "argv_delta": ["--admission-only"],
            "runner_out_dir_absent": True,
            "setup_contract": str(setup_path),
            "setup_contract_sha256": hashlib.sha256(setup_path.read_bytes()).hexdigest(),
            "evidence_contract": str(evidence_path),
            "evidence_contract_sha256": hashlib.sha256(evidence_path.read_bytes()).hexdigest(),
        }
        _append_journal(plan, rehearsal_event)
        print(f"REHEARSAL_PASSED invocation={plan.invocation_id} k2_wall_seconds={k2_wall_seconds}")
        return 0
    live_result = _run_runner_process(plan, argv=live_argv, env=env, phase="live")
    _exclusive_json(
        _next_log_path(plan.invocation_root, "runner-native-result", ".json"),
        {key: value for key, value in live_result.items() if key not in {"event", "stdout_text"}},
    )
    return int(live_result["native_exit"])


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("invocation_id")
    parser.add_argument("attempt_root", type=Path)
    parser.add_argument(
        "--rehearse",
        action="store_true",
        help="run prelaunch, admission and offline setup identity gates without a live runner",
    )
    args = parser.parse_args(argv)
    try:
        return launch_invocation(args.invocation_id, args.attempt_root, rehearse=args.rehearse)
    except LaunchRefused as exc:
        print(f"LAUNCH_REFUSED: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
