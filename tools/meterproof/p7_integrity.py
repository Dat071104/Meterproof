"""C4 historical-wave integrity supervisor and Docker resource/ownership checks (H17/H18)."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

PROTECTED_WAVES: tuple[str, ...] = ("wave06", "wave07", "wave07b", "wave08")
LEDGER_REL = Path("wave06/cdc-cut-registry.sqlite3")
DEFAULT_EXTERNAL_ROOT = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof")
MIN_FREE_DISK_BYTES = 2 * 1024 * 1024 * 1024  # 2 GiB reserve (H18)
DOCKER_DISK_PROBE_IMAGE = (
    "python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7"
)
_SECRET_SUFFIXES: tuple[str, ...] = (".key", ".pem", ".p12", ".pfx")


class IntegrityError(RuntimeError):
    """Raised when a protected root/file is missing, unreadable, or modified (C4)."""


def is_excluded_secret_path(path: Path) -> bool:
    """Return True if path is a secret/key file that must never be opened or content-hashed."""
    name_cf = path.name.casefold()
    if name_cf == "openrouter.env":
        return True
    if name_cf.endswith(_SECRET_SUFFIXES):
        return True
    return (name_cf == ".env" or name_cf.startswith(".env.")) and not name_cf.endswith(".example")


def _hash_non_secret_file(path: Path) -> dict[str, Any]:
    try:
        lstat = os.lstat(path)
    except OSError as exc:
        raise IntegrityError(f"Unable to stat protected file {path}: {exc}") from exc

    reparse_tag = int(getattr(lstat, "st_reparse_tag", 0) or 0)
    if reparse_tag != 0:
        return {
            "kind": "reparse_link",
            "reparse_tag": hex(reparse_tag),
            "bytes": lstat.st_size,
            "mtime_ns": lstat.st_mtime_ns,
        }

    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            while chunk := handle.read(1024 * 1024):
                digest.update(chunk)
        stat_res = path.stat()
    except OSError as exc:
        raise IntegrityError(f"Unable to read protected file {path}: {exc}") from exc
    return {"sha256": digest.hexdigest(), "bytes": stat_res.st_size}


def _scan_dir(base: Path) -> tuple[list[Path], list[Path]]:
    """Fast os.scandir walk returning (non_secret_files, excluded_secret_files)."""
    normal: list[Path] = []
    secrets: list[Path] = []
    stack = [base]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    p = Path(entry.path)
                    if entry.is_dir(follow_symlinks=False):
                        stack.append(p)
                    elif entry.is_file(follow_symlinks=False):
                        if is_excluded_secret_path(p):
                            secrets.append(p)
                        else:
                            normal.append(p)
                    else:
                        raise IntegrityError(
                            f"Unsupported symlink/special entry in protected tree: {p}"
                        )
        except OSError as exc:
            raise IntegrityError(f"Unable to scan protected directory {current}: {exc}") from exc
    normal.sort()
    secrets.sort()
    return normal, secrets


def capture_protected_manifest(
    external_root: Path = DEFAULT_EXTERNAL_ROOT,
    out_path: Path | None = None,
) -> dict[str, Any]:
    """Capture per-file SHA-256 manifest for wave06..wave08 + ledger, excluding secrets without reading."""
    if not external_root.is_dir():
        raise IntegrityError(f"Protected external root missing: {external_root}")

    ledger = external_root / LEDGER_REL
    if not ledger.is_file():
        raise IntegrityError(f"Protected cut-retirement ledger missing: {ledger}")

    excluded_secrets: list[str] = []
    # Also note top-level secret files (e.g., openrouter.env) without reading them
    try:
        with os.scandir(external_root) as top_entries:
            for entry in top_entries:
                p = Path(entry.path)
                if entry.is_file(follow_symlinks=False) and is_excluded_secret_path(p):
                    excluded_secrets.append(p.relative_to(external_root).as_posix())
    except OSError as exc:
        raise IntegrityError(f"Unable to scan external root {external_root}: {exc}") from exc

    roots_data: dict[str, Any] = {}
    with ThreadPoolExecutor(max_workers=24) as pool:
        for wave_name in PROTECTED_WAVES:
            wave_dir = external_root / wave_name
            if not wave_dir.is_dir():
                raise IntegrityError(f"Protected wave directory missing: {wave_dir}")
            normal_files, wave_secrets = _scan_dir(wave_dir)
            excluded_secrets.extend(p.relative_to(external_root).as_posix() for p in wave_secrets)
            hashed = list(pool.map(_hash_non_secret_file, normal_files))
            files_map = {
                path.relative_to(wave_dir).as_posix(): info
                for path, info in zip(normal_files, hashed, strict=True)
            }
            roots_data[wave_name] = {"file_count": len(files_map), "files": files_map}

    excluded_secrets = sorted(set(excluded_secrets))
    manifest: dict[str, Any] = {
        "schema": "meterproof.c4_integrity_manifest.v1",
        "captured_at": datetime.now(UTC).isoformat(),
        "external_root": "<EVIDENCE_ROOT>",
        "protected_waves": list(PROTECTED_WAVES),
        "cdc_cut_registry_sha256": _hash_non_secret_file(ledger),
        "excluded_secret_count": len(excluded_secrets),
        "excluded_secret_paths": excluded_secrets,
        "integrity_scope": (
            "Covers all regular files (SHA-256) and OS/WSL reparse symlinks (lstat tag/mtime/bytes) "
            "under wave06, wave07, wave07b, wave08 and wave06/cdc-cut-registry.sqlite3; "
            "secret/key files (openrouter.env, *.key, *.pem, *.p12, *.pfx, .env*) are excluded without reading "
            "and listed by relative path and count only."
        ),
        "roots": roots_data,
    }
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    return manifest


def compare_integrity_manifests(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """Compare before/after C4 manifests for additions, deletions, modifications, or ledger changes."""
    diffs: list[str] = []
    if before["cdc_cut_registry_sha256"] != after["cdc_cut_registry_sha256"]:
        diffs.append("cdc_cut_registry_sha256 changed")
    if before.get("excluded_secret_paths") != after.get("excluded_secret_paths"):
        diffs.append(
            f"excluded_secret_paths changed: {before.get('excluded_secret_paths')} -> {after.get('excluded_secret_paths')}"
        )
    for wave_name in PROTECTED_WAVES:
        b_files = before["roots"][wave_name]["files"]
        a_files = after["roots"][wave_name]["files"]
        for key in sorted(set(a_files) - set(b_files)):
            diffs.append(f"{wave_name}: added {key}")
        for key in sorted(set(b_files) - set(a_files)):
            diffs.append(f"{wave_name}: removed {key}")
        for key in sorted(set(b_files) & set(a_files)):
            if b_files[key] != a_files[key]:
                diffs.append(f"{wave_name}: modified {key}")
    return {
        "schema": "meterproof.c4_integrity_diff.v1",
        "integrity_match": len(diffs) == 0,
        "diff_count": len(diffs),
        "diffs": diffs,
        "excluded_secret_count_before": before.get("excluded_secret_count", 0),
        "excluded_secret_count_after": after.get("excluded_secret_count", 0),
        "excluded_secret_paths": after.get("excluded_secret_paths", []),
        "integrity_scope": after.get("integrity_scope", ""),
    }


def _parse_df_avail_bytes(stdout: str) -> int:
    for line in stdout.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 4 and parts[3].isdigit():
            return int(parts[3])
    raise RuntimeError(f"Unable to parse df -B1 output: {stdout!r}")


def check_disk_reserves(
    evidence_root: Path,
    *,
    min_free_bytes: int = MIN_FREE_DISK_BYTES,
    probe_docker: bool = True,
) -> dict[str, Any]:
    """Verify >= 2 GiB free on evidence drive and Docker storage (H18)."""
    evidence_root.mkdir(parents=True, exist_ok=True)
    host_free = shutil.disk_usage(evidence_root).free
    docker_free: int | None = None
    if probe_docker:
        proc = subprocess.run(
            [
                "docker",
                "run",
                "--pull=never",
                "--rm",
                "--network",
                "none",
                DOCKER_DISK_PROBE_IMAGE,
                "df",
                "-B1",
                "/",
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode != 0:
            raise RuntimeError(f"Docker disk probe failed ({proc.returncode}): {proc.stderr}")
        docker_free = _parse_df_avail_bytes(proc.stdout)

    if host_free < min_free_bytes:
        raise IntegrityError(
            f"Host evidence disk reserve breached: free={host_free} < {min_free_bytes}"
        )
    if docker_free is not None and docker_free < min_free_bytes:
        raise IntegrityError(
            f"Docker storage reserve breached: free={docker_free} < {min_free_bytes}"
        )
    return {
        "host_free_bytes": host_free,
        "docker_free_bytes": docker_free,
        "min_free_bytes": min_free_bytes,
    }


def inspect_docker_ownership() -> dict[str, Any]:
    """Inspect Docker containers and volumes to verify project cleanup and dataforge-* safety."""
    ps_proc = subprocess.run(
        [
            "docker",
            "ps",
            "-a",
            "--format",
            '{{.Names}}\t{{.Label "com.docker.compose.project"}}\t{{.Status}}',
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if ps_proc.returncode != 0:
        raise RuntimeError(f"docker ps failed: {ps_proc.stderr}")

    vol_proc = subprocess.run(
        [
            "docker",
            "volume",
            "ls",
            "--format",
            '{{.Name}}\t{{.Label "com.docker.compose.project"}}',
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if vol_proc.returncode != 0:
        raise RuntimeError(f"docker volume ls failed: {vol_proc.stderr}")

    meterproof_containers: list[dict[str, str]] = []
    dataforge_containers: list[dict[str, str]] = []
    for line in ps_proc.stdout.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        name = parts[0] if len(parts) > 0 else ""
        project = parts[1] if len(parts) > 1 else ""
        status = parts[2] if len(parts) > 2 else ""
        rec = {"name": name, "project": project, "status": status}
        if "meterproof" in name.lower() or "meterproof" in project.lower():
            meterproof_containers.append(rec)
        if name.lower().startswith("dataforge"):
            dataforge_containers.append(rec)

    meterproof_volumes: list[dict[str, str]] = []
    for line in vol_proc.stdout.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        name = parts[0] if len(parts) > 0 else ""
        project = parts[1] if len(parts) > 1 else ""
        if "meterproof" in name.lower() or "meterproof" in project.lower():
            meterproof_volumes.append({"name": name, "project": project})

    return {
        "meterproof_containers": meterproof_containers,
        "meterproof_volumes": meterproof_volumes,
        "dataforge_containers": dataforge_containers,
    }


_DAEMON_DOWN_STDERR_MARKERS: tuple[str, ...] = (
    "cannot connect to the docker daemon",
    "daemon is not running",
    "permission denied",
)
_TRANSIENT_VANISH_STDERR_MARKERS: tuple[str, ...] = (
    "no such container",
    "no such object",
    "is not running",
)


def _is_transient_container_vanish_error(stderr: str) -> bool:
    """Return True only for ephemeral container disappearance errors during sampling."""
    lowered = stderr.lower()
    if any(marker in lowered for marker in _DAEMON_DOWN_STDERR_MARKERS):
        return False
    if any(line.strip().lower() == "eof" for line in stderr.splitlines() if line.strip()):
        return True
    return any(marker in lowered for marker in _TRANSIENT_VANISH_STDERR_MARKERS)


def _sample_docker_stats_once(*, can_retry: bool) -> dict[str, Any] | None:
    """Take one Docker resource sample; return None only for retryable vanished-container races."""
    ps = subprocess.run(
        ["docker", "ps", "-q"],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if ps.returncode != 0:
        raise RuntimeError(f"docker ps resource sample failed ({ps.returncode}): {ps.stderr}")
    ids = [cid.strip() for cid in ps.stdout.splitlines() if cid.strip()]
    if not ids:
        return {"containers": [], "aggregate_memory_bytes": 0, "oom_killed_any": False}

    stats_proc = subprocess.run(
        [
            "docker",
            "stats",
            "--no-stream",
            "--format",
            "{{.Name}}\t{{.MemUsage}}\t{{.CPUPerc}}",
            *ids,
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    insp_proc = subprocess.run(
        [
            "docker",
            "inspect",
            "--format",
            "{{.Name}}\t{{.State.OOMKilled}}\t{{.RestartCount}}",
            *ids,
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if stats_proc.returncode != 0:
        if can_retry and _is_transient_container_vanish_error(stats_proc.stderr):
            return None
        raise RuntimeError(
            f"docker stats resource sample failed ({stats_proc.returncode}): {stats_proc.stderr}"
        )
    if insp_proc.returncode != 0:
        if can_retry and _is_transient_container_vanish_error(insp_proc.stderr):
            return None
        raise RuntimeError(
            f"docker inspect resource sample failed ({insp_proc.returncode}): {insp_proc.stderr}"
        )
    oom_map: dict[str, dict[str, Any]] = {}
    for line in insp_proc.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) == 3:
            oom_map[parts[0].lstrip("/")] = {
                "oom_killed": parts[1].strip().lower() == "true",
                "restart_count": int(parts[2].strip()),
            }

    containers: list[dict[str, Any]] = []
    aggregate_memory_bytes = 0
    oom_any = False
    for line in stats_proc.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) == 3:
            cname = parts[0].strip()
            oom_info = oom_map.get(cname, {"oom_killed": False, "restart_count": 0})
            if oom_info["oom_killed"]:
                oom_any = True
            usage_text = parts[1].split("/", 1)[0].strip()
            if usage_text == "--":
                if can_retry:
                    return None
                raise RuntimeError(
                    f"docker stats reported placeholder memory usage {usage_text!r} "
                    "after retries exhausted"
                )
            match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*([KMGT]i?B|B)", usage_text)
            if match is None:
                raise RuntimeError(f"Unable to parse Docker memory usage {usage_text!r}")
            value = float(match.group(1))
            unit = match.group(2)
            scale = {
                "B": 1,
                "KB": 1000,
                "MB": 1000**2,
                "GB": 1000**3,
                "TB": 1000**4,
                "KiB": 1024,
                "MiB": 1024**2,
                "GiB": 1024**3,
                "TiB": 1024**4,
            }[unit]
            memory_bytes = int(value * scale)
            aggregate_memory_bytes += memory_bytes
            containers.append(
                {
                    "name": cname,
                    "mem_usage": parts[1].strip(),
                    "memory_bytes": memory_bytes,
                    "cpu_perc": parts[2].strip(),
                    **oom_info,
                }
            )
    return {
        "containers": containers,
        "aggregate_memory_bytes": aggregate_memory_bytes,
        "oom_killed_any": oom_any,
    }


def sample_docker_stats(*, max_attempts: int = 3, retry_delay_s: float = 0.5) -> dict[str, Any]:
    """Sample shared-allocation memory and OOMKilled status for every active container (H18).

    Retries only the TOCTOU race where an ephemeral container (e.g., a `--rm` Maven build
    container) exits between `docker ps -q` and `docker stats`/`docker inspect`. Docker
    daemon, permission, and other non-transient failures still fail closed on attempt 1.
    """
    if max_attempts < 1:
        raise ValueError(f"max_attempts must be >= 1, got {max_attempts}")
    if retry_delay_s < 0.0:
        raise ValueError(f"retry_delay_s must be >= 0.0, got {retry_delay_s}")
    for attempt in range(1, max_attempts + 1):
        sample = _sample_docker_stats_once(can_retry=attempt < max_attempts)
        if sample is not None:
            if attempt > 1:
                sample["transient_retry_count"] = attempt - 1
            return sample
        if retry_delay_s > 0:
            time.sleep(retry_delay_s)
    raise RuntimeError("docker stats resource sample retries exhausted")


def run_with_integrity_bracket[T](
    *,
    external_root: Path,
    out_dir: Path,
    label: str,
    work_fn: Callable[[], T],
    teardown_fn: Callable[[], None] | None = None,
) -> tuple[T, dict[str, Any]]:
    """Run work_fn inside a strict C4 before/finally-teardown/after manifest bracket (H17)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    before_path = out_dir / f"{label}-before-c4.json"
    after_path = out_dir / f"{label}-after-c4.json"
    diff_path = out_dir / f"{label}-c4-diff.json"

    before = capture_protected_manifest(external_root, before_path)
    work_exc: BaseException | None = None
    cleanup_errors: list[str] = []
    diff_result: dict[str, Any] | None = None
    result: Any = None

    try:
        result = work_fn()
    except BaseException as exc:  # noqa: BLE001 - capture any failure before mandatory C4 teardown/after-manifest
        work_exc = exc
    finally:
        if teardown_fn is not None:
            try:
                teardown_fn()
            except BaseException as exc:  # noqa: BLE001 - record teardown failure without masking after-manifest capture
                cleanup_errors.append(f"teardown_error: {exc}")
        try:
            after = capture_protected_manifest(external_root, after_path)
            diff_result = compare_integrity_manifests(before, after)
            if cleanup_errors:
                diff_result["cleanup_errors"] = cleanup_errors
            diff_path.write_text(
                json.dumps(diff_result, indent=2, sort_keys=True), encoding="utf-8"
            )
        except BaseException as exc:  # noqa: BLE001 - persist C4 diagnostic if capture itself fails
            cleanup_errors.append(f"after_manifest_error: {exc}")
            (out_dir / f"{label}-c4-error.txt").write_text(
                "\n".join(cleanup_errors), encoding="utf-8"
            )

    if work_exc is not None:
        if cleanup_errors:
            raise RuntimeError(
                f"Work failed ({work_exc}) AND cleanup/after-manifest failed ({cleanup_errors})"
            ) from work_exc
        raise work_exc
    if cleanup_errors:
        raise IntegrityError(f"Cleanup/after-manifest errors: {cleanup_errors}")
    assert diff_result is not None
    if not diff_result["integrity_match"]:
        raise IntegrityError(f"C4 integrity diff detected: {diff_result['diffs'][:10]}")
    return result, diff_result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    cap = sub.add_parser("capture", help="Capture C4 protected manifest")
    cap.add_argument("--external-root", type=Path, default=DEFAULT_EXTERNAL_ROOT)
    cap.add_argument("--out", type=Path, required=True)

    cmp_p = sub.add_parser("compare", help="Compare two C4 manifests")
    cmp_p.add_argument("--before", type=Path, required=True)
    cmp_p.add_argument("--after", type=Path, required=True)
    cmp_p.add_argument("--out", type=Path)

    chk = sub.add_parser("check-resources", help="Check disk reserves and Docker ownership")
    chk.add_argument("--evidence-root", type=Path, required=True)
    chk.add_argument("--no-docker-disk", action="store_true")

    args = parser.parse_args(argv)
    if args.cmd == "capture":
        m = capture_protected_manifest(args.external_root, args.out)
        counts = {k: v["file_count"] for k, v in m["roots"].items()}
        print(
            json.dumps(
                {
                    "counts": counts,
                    "ledger_sha256": m["cdc_cut_registry_sha256"]["sha256"],
                    "excluded_secret_count": m["excluded_secret_count"],
                }
            )
        )
        return 0
    if args.cmd == "compare":
        before = json.loads(args.before.read_text(encoding="utf-8"))
        after = json.loads(args.after.read_text(encoding="utf-8"))
        diff = compare_integrity_manifests(before, after)
        if args.out is not None:
            args.out.write_text(json.dumps(diff, indent=2, sort_keys=True), encoding="utf-8")
        print(
            json.dumps(
                {"integrity_match": diff["integrity_match"], "diff_count": diff["diff_count"]}
            )
        )
        return 0 if diff["integrity_match"] else 1
    if args.cmd == "check-resources":
        disk = check_disk_reserves(args.evidence_root, probe_docker=not args.no_docker_disk)
        own = inspect_docker_ownership()
        print(json.dumps({"disk": disk, "ownership": own}, indent=2))
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
