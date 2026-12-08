"""P7.1 clean-clone reproduction supervisor (ONLINE_BOOTSTRAP, OFFLINE_TIER_A, TIER_B, TIER_C)."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import time
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from tools.meterproof.p7_integrity import (
    check_disk_reserves,
    inspect_docker_ownership,
    sample_docker_stats,
)

ROOT = Path(__file__).resolve().parents[2]
MAVEN_IMAGE = "maven:3.10-eclipse-temurin-17@sha256:0362bf77ae7b21e3e0a0f4b211e85eb973e2cf9a680b2d36210e580336bb2255"

REQUIRED_LOCAL_IMAGES: tuple[str, ...] = (
    "postgres:18.7@sha256:eb63372c1e05c755f55fa30cbd07aecc443676fc6c0fa90b9002d01537841e1a",
    "apache/kafka:4.3.2@sha256:852a0d49fc4e656b022e7f23785411802c9a088c78a7c5e39f33969de9c227a7",
    "quay.io/debezium/connect:3.7.1.Final@sha256:1589366704e1e016bad42b15fbdb364ba48780c61d0094197ca8632cb1271539",
    "flink:2.2.1-java17@sha256:55ccb2ad4b98362c3f3503c5a6d7cd00b92eb25e38815ddaf0be5903ade54ffe",
    MAVEN_IMAGE,
    "postgres:18@sha256:64c8b0d31e4ab6ea665e8426ea406a94bf52de3c05b3a4a8bf713704eefa9328",
    "python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7",
    "zricethezav/gitleaks:v8.30.1@sha256:c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f",
    "prom/prometheus:v3.2.1@sha256:6927e0919a144aa7616fd0137d4816816d42f6b816de3af269ab065250859a62",
    "grafana/grafana:11.5.2@sha256:8b37a2f028f164ce7b9889e1765b9d6ee23fec80f871d156fbf436d6198d32b7",
)

BUILD_TIMEOUT_S = 600  # 10-minute ceiling per download/build command (H18)
LIVE_TIMEOUT_S = 3600  # 60-minute ceiling per live group (H18)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _run_cmd(
    args: list[str],
    *,
    cwd: Path,
    env: dict[str, str] | None = None,
    log_path: Path,
    timeout: int = BUILD_TIMEOUT_S,
    check: bool = True,
) -> dict[str, Any]:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()
    proc = subprocess.run(
        args,
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    elapsed = round(time.monotonic() - t0, 3)
    log_path.write_text(
        f"$ {' '.join(args)}\n[cwd={cwd}]\n[exit={proc.returncode}] [wall_s={elapsed}]\n"
        f"{proc.stdout}\n{proc.stderr}\n",
        encoding="utf-8",
    )
    if check and proc.returncode != 0:
        raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(args)}; see {log_path}")
    return {
        "command": args,
        "exit_code": proc.returncode,
        "wall_seconds": elapsed,
        "log": str(log_path),
    }


def build_isolated_env(
    *,
    wave_root: Path,
    uv_cache_dir: Path,
    uv_env_dir: Path,
    mypy_cache_dir: Path,
    base_env: dict[str, str] | None = None,
) -> dict[str, str]:
    """Export all H16 isolation variables to fresh wave09 destinations."""
    env = dict(base_env if base_env is not None else os.environ)
    env.update(
        {
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
            "UV_PYTHON_DOWNLOADS": "never",
            "UV_CACHE_DIR": str(uv_cache_dir),
            "UV_PROJECT_ENVIRONMENT": str(uv_env_dir),
            "MYPY_CACHE_DIR": str(mypy_cache_dir),
            "METERPROOF_P5_ARTIFACTS": str(wave_root / "p5-artifacts"),
            "METERPROOF_P4_CUT_REGISTRY": str(wave_root / "cut-ledger.sqlite3"),
            "METERPROOF_WAVE06_ARTIFACTS": str(wave_root / "wave06-runtime"),
            "METERPROOF_P6_ARTIFACT_ROOT": str(wave_root / "p6-artifacts"),
            "METERPROOF_P6_REDIRECT_WRITES": "1",
            "METERPROOF_WORKSPACE_ROOT": str(wave_root),
            "DBT_TARGET_PATH": str(wave_root / "dbt-target"),
            "DBT_LOG_PATH": str(wave_root / "dbt-logs"),
            "METERPROOF_TEST_TMP": str(wave_root / "test-tmp"),
            "METERPROOF_TEST_LOG_DIR": str(wave_root / "test-logs"),
        }
    )
    return env


def inventory_local_images(
    required: tuple[str, ...] = REQUIRED_LOCAL_IMAGES,
) -> list[dict[str, Any]]:
    """Verify all required Docker images exist locally without pulling (H11)."""
    records: list[dict[str, Any]] = []
    missing: list[str] = []
    for ref in required:
        proc = subprocess.run(
            ["docker", "image", "inspect", "--format", "{{.Id}}\t{{json .RepoDigests}}", ref],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode != 0:
            missing.append(ref)
        else:
            img_id, repo_digests_raw = proc.stdout.strip().split("\t", 1)
            records.append(
                {
                    "ref": ref,
                    "id": img_id,
                    "repo_digests": json.loads(repo_digests_raw),
                }
            )
    if missing:
        raise RuntimeError(f"Missing required local Docker images (pull forbidden): {missing}")
    return records


def install_smt_plugin(smt_jar_path: Path, mp004_wave_root: Path) -> Path:
    """Install clean-built Connect SMT JAR in wave09 plugin dir before MP-004 bootstrap (H12)."""
    if not smt_jar_path.is_file():
        raise FileNotFoundError(f"Clean-built SMT JAR missing: {smt_jar_path}")
    plugins_dir = mp004_wave_root / "connect-plugins"
    target_dir = plugins_dir / "meterproof-outbox-smt"
    target_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(smt_jar_path, target_dir / smt_jar_path.name)
    return plugins_dir


def compare_jar_artifacts(clean_jar: Path, reference_jar: Path) -> dict[str, Any]:
    """Compare clean-built JAR against reference JAR down to ZIP entries and class/resource bytes (H13)."""
    clean_sha = _sha256_file(clean_jar)
    ref_sha = _sha256_file(reference_jar)

    def _entry_map(jar: Path) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        with zipfile.ZipFile(jar, "r") as zf:
            for zi in zf.infolist():
                payload = zf.read(zi.filename)
                out[zi.filename] = {
                    "sha256": hashlib.sha256(payload).hexdigest(),
                    "size": len(payload),
                    "crc": zi.CRC,
                    "date_time": list(zi.date_time),
                }
        return out

    clean_entries = _entry_map(clean_jar)
    ref_entries = _entry_map(reference_jar)
    added = sorted(set(clean_entries) - set(ref_entries))
    removed = sorted(set(ref_entries) - set(clean_entries))

    payload_diffs: list[str] = []
    class_or_resource_diffs: list[str] = []
    zip_header_diffs: list[str] = []
    for name in sorted(set(clean_entries) & set(ref_entries)):
        ce = clean_entries[name]
        re_ = ref_entries[name]
        if ce["sha256"] != re_["sha256"]:
            payload_diffs.append(name)
            if not name.startswith("META-INF/maven/") and name != "META-INF/MANIFEST.MF":
                class_or_resource_diffs.append(name)
        elif ce["date_time"] != re_["date_time"] or ce["crc"] != re_["crc"]:
            zip_header_diffs.append(name)

    if clean_sha == ref_sha:
        status = "BIT_REPRODUCIBLE"
    elif not added and not removed and not class_or_resource_diffs:
        status = "NOT_BIT_REPRODUCIBLE"
    else:
        status = "UNEXPLAINED"

    return {
        "status": status,
        "clean_jar_sha256": clean_sha,
        "reference_jar_sha256": ref_sha,
        "entry_count_clean": len(clean_entries),
        "entry_count_reference": len(ref_entries),
        "added_entries": added,
        "removed_entries": removed,
        "payload_diffs": payload_diffs,
        "class_or_resource_diffs": class_or_resource_diffs,
        "zip_header_diffs": zip_header_diffs,
    }


def verify_mp004_against_capsule(
    summary: dict[str, Any],
    *,
    facts_doc: dict[str, Any],
    diff_doc: dict[str, Any],
) -> dict[str, Any]:
    """Compare clean-built MP-004 business facts/digests/assertions with committed capsule (H13)."""
    sa = summary["scope_a_covered"]
    sb = summary["scope_b_timeout"]
    checks: list[tuple[str, Any, Any]] = [
        ("v0_facts", sa["v0"]["business_facts"], facts_doc["scope_a_v0"]["business_facts"]),
        ("v0_digest", sa["v0"]["business_digest"], facts_doc["scope_a_v0"]["business_digest"]),
        (
            "v0_report_view",
            sa["v0"]["report_business_view"],
            facts_doc["scope_a_v0"]["report_business_view"],
        ),
        (
            "v0_report_digest",
            sa["v0"]["report_business_digest"],
            facts_doc["scope_a_v0"]["report_business_digest"],
        ),
        (
            "v0_comparison_status",
            sa["v0"]["comparison_status"],
            facts_doc["scope_a_v0"]["comparison_status"],
        ),
        (
            "v0_business_verdict",
            sa["v0"]["business_verdict"],
            facts_doc["scope_a_v0"]["business_verdict"],
        ),
        (
            "mutant_keys",
            sa["mutant"]["affected_business_keys"],
            facts_doc["scope_a_mutant"]["affected_business_keys"],
        ),
        (
            "mutant_diff_digest",
            sa["mutant"]["diff_business_digest"],
            facts_doc["scope_a_mutant"]["diff_business_digest"],
        ),
        (
            "mutant_comparison_status",
            sa["mutant"]["comparison_status"],
            facts_doc["scope_a_mutant"]["comparison_status"],
        ),
        (
            "mutant_business_verdict",
            sa["mutant"]["business_verdict"],
            facts_doc["scope_a_mutant"]["business_verdict"],
        ),
        (
            "mutant_publication_blocked",
            sa["mutant"]["publication_blocked"],
            facts_doc["scope_a_mutant"]["publication_blocked"],
        ),
        ("mutant_status", sa["mutant"]["status"], facts_doc["scope_a_mutant"]["status"]),
        ("v1_facts", sa["v1"]["business_facts"], facts_doc["scope_a_v1"]["business_facts"]),
        ("v1_digest", sa["v1"]["business_digest"], facts_doc["scope_a_v1"]["business_digest"]),
        (
            "v1_report_view",
            sa["v1"]["report_business_view"],
            facts_doc["scope_a_v1"]["report_business_view"],
        ),
        (
            "v1_report_digest",
            sa["v1"]["report_business_digest"],
            facts_doc["scope_a_v1"]["report_business_digest"],
        ),
        ("v1_stale_republish_refused", sa["v1"]["stale_republish_refused"], True),
        ("v1_v0_bytes_unchanged", sa["v1"]["v0_bytes_unchanged"], True),
        (
            "v1_final_report_count",
            sa["v1"]["final_report_count"],
            facts_doc["scope_a_v1"]["final_report_count"],
        ),
        (
            "v1_final_pointer_version",
            sa["v1"]["final_pointer_version"],
            facts_doc["scope_a_v1"]["final_pointer_version"],
        ),
        ("timeout_facts", sb["business_facts"], facts_doc["scope_b_timeout"]["business_facts"]),
        ("timeout_digest", sb["business_digest"], facts_doc["scope_b_timeout"]["business_digest"]),
        (
            "timeout_comparison_status",
            sb["comparison_status"],
            facts_doc["scope_b_timeout"]["comparison_status"],
        ),
        (
            "timeout_business_verdict",
            sb["business_verdict"],
            facts_doc["scope_b_timeout"]["business_verdict"],
        ),
        (
            "timeout_published_eligible",
            sb["published_eligible"],
            facts_doc["scope_b_timeout"]["published_eligible"],
        ),
        (
            "timeout_publication_blocked",
            sb["publication_blocked"],
            facts_doc["scope_b_timeout"]["publication_blocked"],
        ),
    ]
    if "diff" in sa["mutant"] and "business_diff_sha256" in diff_doc.get("diff", {}):
        checks.append(
            (
                "mutant_capsule_diff_sha256",
                sa["mutant"]["diff"]["business_diff_sha256"],
                diff_doc["diff"]["business_diff_sha256"],
            )
        )
    mismatches = [
        f"{name}: got={got!r} expected={exp!r}" for name, got, exp in checks if got != exp
    ]
    return {
        "equal": len(mismatches) == 0,
        "checked_count": len(checks),
        "checked_fields": [name for name, _, _ in checks],
        "mismatches": mismatches,
    }


def _resolve_clone_shas(clone_root: Path) -> tuple[str, str]:
    """Return (full_sha, 7-char short_sha) for the checked-out clean clone."""
    full_sha = subprocess.check_output(
        ["git", "rev-parse", "HEAD"],
        cwd=clone_root,
        text=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ).strip()
    short_sha = subprocess.check_output(
        ["git", "rev-parse", "--short=7", "HEAD"],
        cwd=clone_root,
        text=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ).strip()
    return full_sha, short_sha


def _prepare_tier_dir(
    work_root: Path,
    tier_name: str,
    short_sha: str,
    summary_filename: str,
) -> tuple[Path, Path]:
    """Create per-SHA tier directory and fail closed if its summary already exists."""
    tier_dir = work_root / tier_name / short_sha
    summary_path = tier_dir / summary_filename
    if summary_path.exists():
        raise FileExistsError(
            f"Refusing to overwrite existing {tier_name} summary at {summary_path}"
        )
    tier_dir.mkdir(parents=True, exist_ok=True)
    return tier_dir, summary_path


def run_online_bootstrap(
    *,
    clone_root: Path,
    work_root: Path,
    python_exe: Path,
) -> dict[str, Any]:
    """Execute ONLINE_BOOTSTRAP: inventory images, uv sync, docker build verify-api, Maven online+offline."""
    full_sha, short_sha = _resolve_clone_shas(clone_root)
    boot_dir, summary_path = _prepare_tier_dir(
        work_root, "online-bootstrap", short_sha, "bootstrap-summary.json"
    )
    disk = check_disk_reserves(work_root)
    images = inventory_local_images()

    ownership = inspect_docker_ownership()
    if ownership["meterproof_containers"]:
        raise RuntimeError(
            f"Refusing Maven bootstrap while meterproof containers exist: {ownership['meterproof_containers']}"
        )

    uv_cache = work_root / "uv-cache"
    uv_env = work_root / "uv-env"
    mypy_cache = work_root / "mypy-cache"
    m2_dir = work_root / "m2"
    maven_out = work_root / "maven-out" / short_sha
    m2_dir.mkdir(parents=True, exist_ok=True)
    maven_out.mkdir(parents=True, exist_ok=True)

    env = build_isolated_env(
        wave_root=work_root,
        uv_cache_dir=uv_cache,
        uv_env_dir=uv_env,
        mypy_cache_dir=mypy_cache,
    )

    steps: list[dict[str, Any]] = []
    steps.append(
        _run_cmd(
            [
                "uv",
                "sync",
                "--locked",
                "--all-groups",
                "--python",
                str(python_exe),
                "--no-python-downloads",
            ],
            cwd=clone_root,
            env=env,
            log_path=boot_dir / "uv-sync-online.log",
            timeout=BUILD_TIMEOUT_S,
        )
    )

    # Build verification_api images with --pull=false (H11 advisor adjustment)
    built_images: dict[str, Any] = {}
    for ver in ("0.1.0", "0.1.1"):
        tag = f"meterproof/verify-api:{ver}"
        steps.append(
            _run_cmd(
                [
                    "docker",
                    "build",
                    "--pull=false",
                    "-f",
                    "infra/compose/Dockerfile.verify_api",
                    "--build-arg",
                    f"METERPROOF_SERVICE_VERSION={ver}",
                    "-t",
                    tag,
                    ".",
                ],
                cwd=clone_root,
                env=env,
                log_path=boot_dir / f"docker-build-verify-api-{ver}.log",
                timeout=BUILD_TIMEOUT_S,
            )
        )
        insp = subprocess.run(
            ["docker", "image", "inspect", "--format", "{{.Id}}", tag],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        freeze_res = _run_cmd(
            ["docker", "run", "--rm", "--network", "none", tag, "pip", "freeze"],
            cwd=clone_root,
            log_path=boot_dir / f"verify-api-{ver}-pip-freeze.log",
            timeout=60,
        )
        built_images[tag] = {"id": insp, "pip_freeze_log": freeze_res["log"]}

    # Maven Central online resolve + offline rebuild proof (H12)
    def _mvn_docker(
        subpath: str,
        mvn_args: list[str],
        *,
        offline_net: bool,
        log_name: str,
    ) -> dict[str, Any]:
        cmd = [
            "docker",
            "run",
            "--rm",
            "--memory=1g",
            "--memory-swap=1g",
        ]
        if offline_net:
            cmd.extend(["--network", "none"])
        cmd.extend(
            [
                "-v",
                f"{clone_root}:/workspace:ro",
                "-v",
                f"{m2_dir}:/root/.m2",
                "-v",
                f"{maven_out}:/output",
                "-w",
                f"/workspace/{subpath}",
                MAVEN_IMAGE,
                "mvn",
                "-B",
                *mvn_args,
            ]
        )
        return _run_cmd(cmd, cwd=clone_root, log_path=boot_dir / log_name, timeout=BUILD_TIMEOUT_S)

    steps.append(
        _mvn_docker(
            "pipelines/debezium/smt",
            ["test", "package", "dependency:tree", "-Dsmt.build.dir=/output/smt"],
            offline_net=False,
            log_name="mvn-smt-online.log",
        )
    )
    steps.append(
        _mvn_docker(
            "pipelines/flink_java",
            ["test", "package", "dependency:tree", "-Dflink.build.dir=/output/flink"],
            offline_net=False,
            log_name="mvn-flink-online.log",
        )
    )
    # Offline rebuild proof from the newly populated m2 cache
    steps.append(
        _mvn_docker(
            "pipelines/debezium/smt",
            ["-o", "test", "package", "-Dsmt.build.dir=/output/smt-offline"],
            offline_net=True,
            log_name="mvn-smt-offline-rebuild.log",
        )
    )
    steps.append(
        _mvn_docker(
            "pipelines/flink_java",
            ["-o", "test", "package", "-Dflink.build.dir=/output/flink-offline"],
            offline_net=True,
            log_name="mvn-flink-offline-rebuild.log",
        )
    )

    smt_jar = maven_out / "smt" / "meterproof-outbox-smt-0.1.0.jar"
    flink_jar = maven_out / "flink" / "meterproof-flink-candidate-0.1.0.jar"
    smt_offline_jar = maven_out / "smt-offline" / "meterproof-outbox-smt-0.1.0.jar"
    flink_offline_jar = maven_out / "flink-offline" / "meterproof-flink-candidate-0.1.0.jar"

    summary = {
        "schema": "meterproof.p7.online_bootstrap.v1",
        "executed_at": datetime.now(UTC).isoformat(),
        "clone_sha": full_sha,
        "short_sha": short_sha,
        "python_exe": str(python_exe),
        "disk_reserves": disk,
        "local_images": images,
        "built_verify_api_images": built_images,
        "artifacts": {
            "smt_jar": str(smt_jar),
            "smt_jar_sha256": _sha256_file(smt_jar),
            "smt_offline_jar_sha256": _sha256_file(smt_offline_jar),
            "flink_jar": str(flink_jar),
            "flink_jar_sha256": _sha256_file(flink_jar),
            "flink_offline_jar_sha256": _sha256_file(flink_offline_jar),
        },
        "steps": steps,
    }
    summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8")
    return summary


def run_offline_tier_a(
    *,
    clone_root: Path,
    work_root: Path,
    python_exe: Path,
    external_root: Path | None = None,
) -> dict[str, Any]:
    """Execute OFFLINE_TIER_A strictly --offline using the wave09 uv cache/env (H11)."""
    full_sha, short_sha = _resolve_clone_shas(clone_root)
    ta_dir, summary_path = _prepare_tier_dir(work_root, "tier-a", short_sha, "tier-a-summary.json")
    env = build_isolated_env(
        wave_root=work_root,
        uv_cache_dir=work_root / "uv-cache",
        uv_env_dir=work_root / "uv-env",
        mypy_cache_dir=work_root / "mypy-cache",
    )

    steps: list[dict[str, Any]] = []
    steps.append(
        _run_cmd(
            [
                "uv",
                "sync",
                "--locked",
                "--all-groups",
                "--offline",
                "--no-python-downloads",
                "--python",
                str(python_exe),
            ],
            cwd=clone_root,
            env=env,
            log_path=ta_dir / "01-uv-sync-offline.log",
        )
    )
    cmds: list[tuple[str, list[str]]] = [
        (
            "02-ruff-check.log",
            [
                "uv",
                "run",
                "--locked",
                "--offline",
                "ruff",
                "check",
                "infra",
                "core",
                "services",
                "tools",
                "tests",
                "independent_oracle",
                "pipelines",
            ],
        ),
        (
            "03-ruff-format.log",
            [
                "uv",
                "run",
                "--locked",
                "--offline",
                "ruff",
                "format",
                "--check",
                "infra",
                "core",
                "services",
                "tools",
                "tests",
                "independent_oracle",
                "pipelines",
            ],
        ),
        (
            "04-mypy.log",
            [
                "uv",
                "run",
                "--locked",
                "--offline",
                "mypy",
                "--cache-dir",
                str(work_root / "mypy-cache"),
                "infra",
                "core",
                "services",
                "tools",
                "tests",
            ],
        ),
        (
            "05-pytest-offline.log",
            ["uv", "run", "--locked", "--offline", "pytest", "tests/contracts", "tests/unit", "-q"],
        ),
        (
            "06-validate-overlay.log",
            [
                "uv",
                "run",
                "--locked",
                "--offline",
                "python",
                "-B",
                "tools/meterproof/validate_overlay.py",
                "--target",
                ".",
            ],
        ),
        (
            "07-check-adr-scores.log",
            [
                "uv",
                "run",
                "--locked",
                "--offline",
                "python",
                "-B",
                "tools/meterproof/check_adr_scores.py",
                "--root",
                ".",
            ],
        ),
        (
            "08-check-repo-hygiene.log",
            [
                "uv",
                "run",
                "--locked",
                "--offline",
                "python",
                "-B",
                "ai-agent-workspace-pack/_agent_ops/tools/check_repo_hygiene.py",
                "--root",
                ".",
            ],
        ),
    ]
    if external_root is not None and external_root.is_dir():
        cmds.append(
            (
                "09-validate-evidence-index.log",
                [
                    "uv",
                    "run",
                    "--locked",
                    "--offline",
                    "python",
                    "-B",
                    "tools/meterproof/p7_evidence_index.py",
                    "validate",
                    "--index-ref",
                    "HEAD",
                    "--external-root",
                    str(external_root),
                ],
            )
        )
    for log_name, cmd in cmds:
        steps.append(_run_cmd(cmd, cwd=clone_root, env=env, log_path=ta_dir / log_name))

    summary = {
        "schema": "meterproof.p7.tier_a.v1",
        "executed_at": datetime.now(UTC).isoformat(),
        "clone_sha": full_sha,
        "short_sha": short_sha,
        "total_wall_seconds": round(sum(s["wall_seconds"] for s in steps), 3),
        "steps": steps,
    }
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def run_tier_b(
    *,
    clone_root: Path,
    work_root: Path,
) -> dict[str, Any]:
    """Execute TIER_B local demo from clean clone without rebuilding images (H11 + D3e schema inventory)."""
    full_sha, short_sha = _resolve_clone_shas(clone_root)
    tb_dir, summary_path = _prepare_tier_dir(work_root, "tier-b", short_sha, "tier-b-summary.json")
    disk = check_disk_reserves(work_root)

    ownership_before = inspect_docker_ownership()
    if ownership_before["meterproof_containers"]:
        raise RuntimeError(
            f"Refusing Tier B while meterproof containers exist: {ownership_before['meterproof_containers']}"
        )

    uv_py = work_root / "uv-env" / "Scripts" / "python.exe"
    if not uv_py.is_file():
        uv_py = work_root / "uv-env" / "bin" / "python"

    env = build_isolated_env(
        wave_root=work_root,
        uv_cache_dir=work_root / "uv-cache",
        uv_env_dir=work_root / "uv-env",
        mypy_cache_dir=work_root / "mypy-cache",
    )

    demo_compose = clone_root / "infra" / "compose" / "compose.p6-demo.yaml"
    admin_pw = f"demo-admin-{secrets.token_hex(8)}"
    read_pw = f"demo-read-{secrets.token_hex(12)}"
    grafana_pw = f"demo-graf-{secrets.token_urlsafe(10)}"
    read_token = secrets.token_urlsafe(24)
    clients_file = tb_dir / "demo_verify_clients.json"
    seed_override = tb_dir / "compose.p7-demo-seed.yaml"
    demo_project = f"meterproof_p7_demo_{uuid4().hex[:8]}"
    seed_pg_port = "54339"
    host_admin_dsn = f"postgresql://meterproof_local:{admin_pw}@127.0.0.1:{seed_pg_port}/meterproof"
    in_net_read_dsn = f"postgresql://meterproof_read:{read_pw}@demo-postgres:5432/meterproof"

    seed_override.write_text(
        "networks:\n"
        "  demo_seed_bridge:\n"
        "    driver: bridge\n"
        "services:\n"
        "  demo-postgres:\n"
        "    networks:\n"
        "      - demo_internal\n"
        "      - demo_seed_bridge\n"
        "    ports:\n"
        f'      - "127.0.0.1:{seed_pg_port}:5432"\n',
        encoding="utf-8",
    )
    clients_file.write_text(json.dumps({"clients": []}), encoding="utf-8")

    compose_env = {
        **env,
        "METERPROOF_DEMO_ADMIN_PASSWORD": admin_pw,
        "METERPROOF_DEMO_READ_DATABASE_URL": in_net_read_dsn,
        "METERPROOF_DEMO_CLIENTS_FILE": str(clients_file),
        "METERPROOF_VERIFY_IMAGE_TAG": "0.1.1",
        "METERPROOF_VERIFY_SERVICE_VERSION": "0.1.1",
        "METERPROOF_GRAFANA_ADMIN_USER": "meterproof_local",
        "METERPROOF_GRAFANA_ADMIN_PASSWORD": grafana_pw,
        "METERPROOF_DEMO_METRICS_HOST": "0.0.0.0",
        "METERPROOF_DEMO_METRICS_PORT": "9101",
    }

    t0 = time.monotonic()
    docker_stats_sample: dict[str, Any] = {}
    try:
        _run_cmd(
            [
                "docker",
                "compose",
                "-p",
                demo_project,
                "-f",
                str(demo_compose),
                "-f",
                str(seed_override),
                "up",
                "-d",
                "--wait",
                "--pull",
                "never",
                "demo-postgres",
            ],
            cwd=clone_root,
            env=compose_env,
            log_path=tb_dir / "01-pg-up.log",
        )
        _run_cmd(
            [str(uv_py), "-B", "-m", "alembic", "-c", "infra/db/alembic.ini", "upgrade", "head"],
            cwd=clone_root,
            env={
                **compose_env,
                "METERPROOF_DATABASE_URL": host_admin_dsn.replace(
                    "postgresql://", "postgresql+psycopg://", 1
                ),
            },
            log_path=tb_dir / "02-alembic.log",
        )
        # Extract schema inventory from the freshly migrated DB (D3e)
        inv_path = tb_dir / "schema-inventory.v1.json"
        inv_md = tb_dir / "schema-inventory.md"
        _run_cmd(
            [
                str(uv_py),
                "-B",
                "-m",
                "tools.meterproof.p7_schema_inventory",
                "extract",
                "--dsn",
                host_admin_dsn,
                "--out",
                str(inv_path),
                "--out-md",
                str(inv_md),
            ],
            cwd=clone_root,
            env=compose_env,
            log_path=tb_dir / "03-schema-inventory.log",
        )

        # Seed two SQL/dbt versions + provision meterproof_read + write clients JSON in clone env
        seed_script = (
            "import json, pathlib; "
            "from tools.meterproof.p6_demo_release import _wait_pg, _seed_two_sql_dbt_versions; "
            "from tools.meterproof.p6_read_model import provision_ephemeral_read_login; "
            f"_wait_pg({host_admin_dsn!r}); "
            f"seeded = _seed_two_sql_dbt_versions(admin_dsn={host_admin_dsn!r}, artifacts=pathlib.Path({str(tb_dir / 'seed-artifacts')!r}), read_token={read_token!r}); "
            f"provision_ephemeral_read_login({host_admin_dsn!r}, password={read_pw!r}); "
            f"pathlib.Path({str(clients_file)!r}).write_text(json.dumps({{'clients': [{{'token_sha256': seeded['read_token_sha256'], 'tenant_id': seeded['tenant_id'], 'scope': 'read'}}]}}), encoding='utf-8'); "
            f"pathlib.Path({str(tb_dir / 'seeded.json')!r}).write_text(json.dumps(seeded, indent=2), encoding='utf-8')"
        )
        _run_cmd(
            [str(uv_py), "-B", "-c", seed_script],
            cwd=clone_root,
            env=compose_env,
            log_path=tb_dir / "04-seed-sql-dbt.log",
            timeout=LIVE_TIMEOUT_S,
        )
        seeded = json.loads((tb_dir / "seeded.json").read_text(encoding="utf-8"))

        # Detach temporary seed bridge, then start isolated verify-api + obs on demo_internal
        _run_cmd(
            ["docker", "compose", "-p", demo_project, "-f", str(demo_compose), "down"],
            cwd=clone_root,
            env=compose_env,
            log_path=tb_dir / "05-seed-detach.log",
        )
        compose_env["METERPROOF_PUBLIC_DEMO_TENANT"] = seeded["tenant_id"]
        _run_cmd(
            [
                "docker",
                "compose",
                "-p",
                demo_project,
                "-f",
                str(demo_compose),
                "--profile",
                "obs",
                "up",
                "-d",
                "--wait",
                "--pull",
                "never",
            ],
            cwd=clone_root,
            env=compose_env,
            log_path=tb_dir / "06-demo-up-n.log",
        )
        docker_stats_sample = sample_docker_stats()
        verify_cname = f"{demo_project}-verify-api-1"
        v1_id = seeded["v1"]["published"]["report_version_id"]
        v2_id = seeded["v2"]["published"]["report_version_id"]

        probe_script = (
            "import json, pathlib; "
            "from tools.meterproof.p6_demo_release import _in_container_probe, _in_container_obs_probe; "
            f"n = _in_container_probe({verify_cname!r}, expected_release='0.1.1', bearer_token={read_token!r}, v1_id={v1_id!r}, v2_id={v2_id!r}, tenant_id={seeded['tenant_id']!r}, demo_read_dsn={in_net_read_dsn!r}); "
            f"obs = _in_container_obs_probe({verify_cname!r}, grafana_user='meterproof_local', grafana_password={grafana_pw!r}); "
            f"pathlib.Path({str(tb_dir / 'probe-n.json')!r}).write_text(json.dumps({{'n': n, 'obs': obs}}, indent=2), encoding='utf-8')"
        )
        _run_cmd(
            [str(uv_py), "-B", "-c", probe_script],
            cwd=clone_root,
            env=compose_env,
            log_path=tb_dir / "07-probe-n.log",
        )

        # Rollback 0.1.1 -> 0.1.0 with --pull never
        rb_env = {
            **compose_env,
            "METERPROOF_VERIFY_IMAGE_TAG": "0.1.0",
            "METERPROOF_VERIFY_SERVICE_VERSION": "0.1.0",
        }
        _run_cmd(
            [
                "docker",
                "compose",
                "-p",
                demo_project,
                "-f",
                str(demo_compose),
                "up",
                "-d",
                "--no-deps",
                "--force-recreate",
                "--pull",
                "never",
                "--wait",
                "verify-api",
            ],
            cwd=clone_root,
            env=rb_env,
            log_path=tb_dir / "08-rollback-up.log",
        )
        rb_script = (
            "import json, pathlib; "
            "from tools.meterproof.p6_demo_release import _in_container_probe; "
            f"rb = _in_container_probe({verify_cname!r}, expected_release='0.1.0', bearer_token={read_token!r}, v1_id={v1_id!r}, v2_id={v2_id!r}, tenant_id={seeded['tenant_id']!r}, demo_read_dsn={in_net_read_dsn!r}); "
            f"pathlib.Path({str(tb_dir / 'probe-n-minus-1.json')!r}).write_text(json.dumps(rb, indent=2), encoding='utf-8')"
        )
        _run_cmd(
            [str(uv_py), "-B", "-c", rb_script],
            cwd=clone_root,
            env=rb_env,
            log_path=tb_dir / "09-probe-rollback.log",
        )
    finally:
        _run_cmd(
            [
                "docker",
                "compose",
                "-p",
                demo_project,
                "-f",
                str(demo_compose),
                "--profile",
                "obs",
                "down",
                "-v",
                "--remove-orphans",
            ],
            cwd=clone_root,
            env=compose_env,
            log_path=tb_dir / "10-teardown.log",
            check=False,
        )

    ownership_after = inspect_docker_ownership()
    if ownership_after["meterproof_containers"] or ownership_after["meterproof_volumes"]:
        raise RuntimeError(f"Leftover meterproof Docker resources after Tier B: {ownership_after}")
    if docker_stats_sample.get("oom_killed_any"):
        raise RuntimeError(f"OOMKilled container observed in Tier B: {docker_stats_sample}")

    summary = {
        "schema": "meterproof.p7.tier_b.v1",
        "clone_sha": full_sha,
        "short_sha": short_sha,
        "demo_project": demo_project,
        "wall_seconds": round(time.monotonic() - t0, 3),
        "disk_reserves": disk,
        "docker_stats": docker_stats_sample,
        "ownership_after": ownership_after,
        "schema_inventory_path": str(tb_dir / "schema-inventory.v1.json"),
    }
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def run_tier_c(
    *,
    clone_root: Path,
    work_root: Path,
    smt_jar: Path,
    flink_jar: Path,
    frozen_reference_jar: Path | None = None,
) -> dict[str, Any]:
    """Execute TIER_C MP-004 failure demo using clean-built SMT & Flink JAR (H12/H13)."""
    full_sha, short_sha = _resolve_clone_shas(clone_root)
    tc_dir, summary_path = _prepare_tier_dir(work_root, "tier-c", short_sha, "tier-c-summary.json")
    mp_wave_root = tc_dir / "mp004-wave"
    mp_out_dir = tc_dir / "mp004-out"
    mp_wave_root.mkdir(parents=True, exist_ok=True)
    disk = check_disk_reserves(work_root)

    ownership_before = inspect_docker_ownership()
    if ownership_before["meterproof_containers"]:
        raise RuntimeError(
            f"Refusing Tier C while meterproof containers exist: {ownership_before['meterproof_containers']}"
        )

    jar_comparison: dict[str, Any] | None = None
    if frozen_reference_jar is not None and frozen_reference_jar.is_file():
        jar_comparison = compare_jar_artifacts(flink_jar, frozen_reference_jar)
        (tc_dir / "jar-comparison.json").write_text(
            json.dumps(jar_comparison, indent=2, sort_keys=True), encoding="utf-8"
        )
        if jar_comparison["status"] == "UNEXPLAINED":
            raise RuntimeError(
                f"UNEXPLAINED Flink JAR difference vs frozen reference: {jar_comparison}"
            )

    # Install clean-built SMT plugin BEFORE p5_mp004 bootstrap so ensure_connect_plugins never copies wave07
    install_smt_plugin(smt_jar, mp_wave_root)

    uv_py = work_root / "uv-env" / "Scripts" / "python.exe"
    if not uv_py.is_file():
        uv_py = work_root / "uv-env" / "bin" / "python"

    env = build_isolated_env(
        wave_root=mp_wave_root,
        uv_cache_dir=work_root / "uv-cache",
        uv_env_dir=work_root / "uv-env",
        mypy_cache_dir=work_root / "mypy-cache",
    )

    t0 = time.monotonic()
    docker_stats_sample: dict[str, Any] = {}
    try:
        res = _run_cmd(
            [
                str(uv_py),
                "-B",
                "-m",
                "tools.meterproof.p5_mp004",
                "--output-dir",
                str(mp_out_dir),
                "--wave-root",
                str(mp_wave_root),
                "--jar",
                str(flink_jar),
                "--connector",
                "meterproof-p7-repro-connector",
                "--slot",
                "meterproof_p7_repro_slot",
            ],
            cwd=clone_root,
            env=env,
            log_path=tc_dir / "mp004-run.log",
            timeout=LIVE_TIMEOUT_S,
        )
        docker_stats_sample = sample_docker_stats()
    finally:
        _run_cmd(
            [
                "docker",
                "compose",
                "-f",
                "infra/compose/compose.yaml",
                "--profile",
                "full",
                "down",
                "-v",
                "--remove-orphans",
            ],
            cwd=clone_root,
            env=env,
            log_path=tc_dir / "mp004-teardown.log",
            check=False,
            timeout=240,
        )

    ownership_after = inspect_docker_ownership()
    if ownership_after["meterproof_containers"] or ownership_after["meterproof_volumes"]:
        raise RuntimeError(f"Leftover meterproof Docker resources after Tier C: {ownership_after}")
    if docker_stats_sample.get("oom_killed_any"):
        raise RuntimeError(f"OOMKilled container observed in Tier C: {docker_stats_sample}")

    mp_summary = json.loads((mp_out_dir / "mp004-summary.json").read_text(encoding="utf-8"))
    facts_doc = json.loads(
        (clone_root / "docs/gates/G5/MP-004/facts_and_digests.json").read_text(encoding="utf-8")
    )
    diff_doc = json.loads(
        (clone_root / "docs/gates/G5/MP-004/diff_and_slice.json").read_text(encoding="utf-8")
    )
    capsule_cmp = verify_mp004_against_capsule(mp_summary, facts_doc=facts_doc, diff_doc=diff_doc)
    if not capsule_cmp["equal"]:
        raise RuntimeError(f"Clean-clone MP-004 capsule mismatch: {capsule_cmp['mismatches']}")

    summary = {
        "schema": "meterproof.p7.tier_c.v1",
        "clone_sha": full_sha,
        "short_sha": short_sha,
        "wall_seconds": round(time.monotonic() - t0, 3),
        "run_step": res,
        "disk_reserves": disk,
        "docker_stats": docker_stats_sample,
        "ownership_after": ownership_after,
        "jar_comparison": jar_comparison,
        "capsule_comparison": capsule_cmp,
    }
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    ob = sub.add_parser("online-bootstrap", help="Run ONLINE_BOOTSTRAP on clean clone")
    ob.add_argument("--clone-root", type=Path, required=True)
    ob.add_argument("--work-root", type=Path, required=True)
    ob.add_argument("--python", type=Path, required=True)

    ta = sub.add_parser("tier-a", help="Run OFFLINE_TIER_A on clean clone")
    ta.add_argument("--clone-root", type=Path, required=True)
    ta.add_argument("--work-root", type=Path, required=True)
    ta.add_argument("--python", type=Path, required=True)
    ta.add_argument("--external-root", type=Path)

    tb = sub.add_parser("tier-b", help="Run TIER_B local demo on clean clone")
    tb.add_argument("--clone-root", type=Path, required=True)
    tb.add_argument("--work-root", type=Path, required=True)

    tc = sub.add_parser("tier-c", help="Run TIER_C MP-004 failure demo on clean clone")
    tc.add_argument("--clone-root", type=Path, required=True)
    tc.add_argument("--work-root", type=Path, required=True)
    tc.add_argument("--smt-jar", type=Path, required=True)
    tc.add_argument("--flink-jar", type=Path, required=True)
    tc.add_argument("--frozen-reference-jar", type=Path)

    args = parser.parse_args(argv)
    if args.cmd == "online-bootstrap":
        print(
            json.dumps(
                run_online_bootstrap(
                    clone_root=args.clone_root, work_root=args.work_root, python_exe=args.python
                ),
                indent=2,
            )
        )
        return 0
    if args.cmd == "tier-a":
        print(
            json.dumps(
                run_offline_tier_a(
                    clone_root=args.clone_root,
                    work_root=args.work_root,
                    python_exe=args.python,
                    external_root=args.external_root,
                ),
                indent=2,
            )
        )
        return 0
    if args.cmd == "tier-b":
        print(
            json.dumps(run_tier_b(clone_root=args.clone_root, work_root=args.work_root), indent=2)
        )
        return 0
    if args.cmd == "tier-c":
        print(
            json.dumps(
                run_tier_c(
                    clone_root=args.clone_root,
                    work_root=args.work_root,
                    smt_jar=args.smt_jar,
                    flink_jar=args.flink_jar,
                    frozen_reference_jar=args.frozen_reference_jar,
                ),
                indent=2,
            )
        )
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
