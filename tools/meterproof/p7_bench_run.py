"""Bounded P7.2 benchmark orchestrator over frozen P4/P5/P7 interfaces (L1/L8/H16/H18)."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import time
import urllib.parse
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg

from core.publication.publisher import (
    PublicationDenied,
    StalePublication,
    begin_execution,
    publish,
)
from tools.meterproof.p4_handshake import seal_descriptor
from tools.meterproof.p5_execute import run_one
from tools.meterproof.p5_mp004_support import (
    COMPOSE,
    bootstrap_clean_stack,
    build_ephemeral_clients,
    capture_and_seal,
    ingest_invoice_scope,
    make_api_app,
    post_and_drain,
    run_step_cmd,
)
from tools.meterproof.p5_prepare import write
from tools.meterproof.p5_verify import verify_execution
from tools.meterproof.p7_bench_baselines import evaluate_b0, evaluate_b1, evaluate_b2
from tools.meterproof.p7_bench_collect import (
    fetch_core_decision_readonly,
    parse_dbt_build_artifacts,
    validate_case_bundle,
    write_case_bundle,
)
from tools.meterproof.p7_bench_manifest import validate_case_manifest
from tools.meterproof.p7_bench_meterproof import evaluate_meterproof
from tools.meterproof.p7_bench_metrics import compute_benchmark_metrics
from tools.meterproof.p7_bench_score import score_case_against_gold
from tools.meterproof.p7_bench_sql import materialize_p7_mutant, replay_sql_with_dbt_build
from tools.meterproof.p7_integrity import (
    DOCKER_DISK_PROBE_IMAGE,
    check_disk_reserves,
    inspect_docker_ownership,
    sample_docker_stats,
)
from tools.meterproof.p7_reproduce import (
    LIVE_TIMEOUT_S,
    MAVEN_IMAGE,
    run_supervised_compose_interval,
)

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_LABELS_V2 = ROOT / "docs" / "benchmark" / "labels.v2.json"
DEFAULT_HEALTHY_JAR_MANIFEST = ROOT / "docs" / "evidence" / "frozen_flink_jar_identity.v1.json"
DEFAULT_M2_DIR = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof/m2")
DEFAULT_HEALTHY_JAR = Path(
    "D:/DATA_ENGINEER/METERPROOF/.meterproof/wave09/09a/p7.1/repro-work/maven-out/flink-offline/meterproof-flink-candidate-0.1.0.jar"
)
MUTANTS_PATH = ROOT / "tests" / "mutation" / "mutants.json"
P5_MUTANTS_PATH = ROOT / "tests" / "mutation" / "p5_mutants.json"

FEASIBILITY_MAX_CASES = 2
SUPPORTED_RUNNER_NAMES: frozenset[str] = frozenset(
    {
        "p7_new_fullstack",
        "p7_new_fullstack_sql_mutant",
        "p7_new_fullstack_not_comparable",
    }
)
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
)

LOCKED_PROTOCOL_RELPATHS: tuple[str, ...] = (
    "docs/benchmark/labels.v2.json",
    "tools/meterproof/p7_bench_baselines.py",
    "tools/meterproof/p7_bench_meterproof.py",
    "tools/meterproof/p7_bench_collect.py",
    "tools/meterproof/p7_bench_score.py",
    "tools/meterproof/p7_bench_metrics.py",
    "tools/meterproof/p7_bench_sql.py",
    "tools/meterproof/p7_bench_manifest.py",
    "tools/meterproof/p7_bench_run.py",
)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def verify_local_images(repo_root: Path, *, include_maven: bool = False) -> list[str]:
    """Inventory pinned compose images without reading env/key files or pulling images."""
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


def validate_h16_env(work_root: Path | None = None) -> dict[str, str]:
    """Validate H16 routing and require fresh isolated outputs under non-frozen paths."""
    missing = [var for var in H16_REQUIRED_ENV_VARS if not os.environ.get(var, "").strip()]
    if missing:
        raise ValueError(f"H16 missing required env vars: {', '.join(missing)}")
    if os.environ.get("PYTHONDONTWRITEBYTECODE") != "1":
        raise ValueError("H16 requires PYTHONDONTWRITEBYTECODE=1")
    if os.environ.get("METERPROOF_P6_REDIRECT_WRITES") != "1":
        raise ValueError("H16 requires METERPROOF_P6_REDIRECT_WRITES=1")

    art_dir = os.environ["METERPROOF_P5_ARTIFACTS"].strip()
    cut_reg = os.environ["METERPROOF_P4_CUT_REGISTRY"].strip()
    ckpt_dir = os.environ["METERPROOF_FLINK_CHECKPOINTS_DIR"].strip()
    wave06_dir = os.environ["METERPROOF_WAVE06_ARTIFACTS"].strip()
    p6_dir = os.environ["METERPROOF_P6_ARTIFACT_ROOT"].strip()
    for label, val in (
        ("METERPROOF_P5_ARTIFACTS", art_dir),
        ("METERPROOF_P4_CUT_REGISTRY", cut_reg),
        ("METERPROOF_FLINK_CHECKPOINTS_DIR", ckpt_dir),
        ("METERPROOF_WAVE06_ARTIFACTS", wave06_dir),
        ("METERPROOF_P6_ARTIFACT_ROOT", p6_dir),
    ):
        hit = _path_has_frozen_wave(val)
        if hit:
            raise ValueError(f"H16 {label} points into frozen {hit}: {val}")
        if Path(val).exists():
            raise FileExistsError(f"H16 refuses existing evidence destination {label}: {val}")

    if Path(cut_reg).exists():
        raise FileExistsError(f"H16 refuses existing cut registry: {cut_reg}")
    if work_root is not None:
        allowed_root = work_root.resolve().parent
        for label, val in (
            ("METERPROOF_P5_ARTIFACTS", art_dir),
            ("METERPROOF_P4_CUT_REGISTRY", cut_reg),
            ("METERPROOF_FLINK_CHECKPOINTS_DIR", ckpt_dir),
            ("METERPROOF_WAVE06_ARTIFACTS", wave06_dir),
            ("METERPROOF_P6_ARTIFACT_ROOT", p6_dir),
        ):
            try:
                Path(val).expanduser().resolve().relative_to(allowed_root)
            except ValueError as exc:
                raise ValueError(f"H16 {label} is outside the fresh run evidence root") from exc

    dsn = os.environ["METERPROOF_P5_DATABASE_URL"].strip()
    port_text = os.environ["METERPROOF_POSTGRES_PORT"].strip()
    if not port_text.isdecimal() or not 1 <= int(port_text) <= 65535:
        raise ValueError("H16 METERPROOF_POSTGRES_PORT must be a valid TCP port")
    try:
        parsed_port = int(urllib.parse.urlsplit(dsn).port or 0)
    except ValueError as exc:
        raise ValueError("H16 database URL has an invalid port") from exc
    if parsed_port != int(port_text):
        raise ValueError("H16 database URL port differs from METERPROOF_POSTGRES_PORT")
    os.environ["METERPROOF_DATABASE_URL"] = dsn.replace("postgresql://", "postgresql+psycopg://", 1)

    art_path = Path(art_dir).expanduser().resolve()

    return {
        "artifacts_dir": str(art_path),
        "dsn": dsn,
        "connector": os.environ["METERPROOF_P5_CONNECTOR"].strip(),
        "slot": os.environ["METERPROOF_P5_SLOT"].strip(),
        "cut_registry": str(Path(cut_reg).expanduser().resolve()),
        "wave06_artifacts": str(Path(wave06_dir).expanduser().resolve()),
        "p6_artifact_root": str(Path(p6_dir).expanduser().resolve()),
        "flink_checkpoints_dir": str(Path(ckpt_dir).expanduser().resolve()),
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
    return payload


def _load_mutant_spec(name: str, repo_root: Path) -> dict[str, Any]:
    for rel in ("tests/mutation/mutants.json", "tests/mutation/p5_mutants.json"):
        doc = json.loads((repo_root / rel).read_text(encoding="utf-8"))
        for entry in doc.get("mutants", []):
            if entry["name"] == name:
                return dict(entry)
    raise ValueError(f"Unknown mutant spec: {name!r}")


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

    m2_dir = Path(os.environ.get("METERPROOF_M2_DIR", str(DEFAULT_M2_DIR)))
    if not m2_dir.is_dir():
        raise FileNotFoundError(f"Offline m2 directory missing: {m2_dir}")
    build_dir = work_root / "clean-jar-build"
    build_dir.mkdir(parents=True, exist_ok=True)
    run_step_cmd(
        [
            "docker",
            "run",
            "--pull=never",
            "--rm",
            "--network",
            "none",
            "--memory=1g",
            "--memory-swap=1g",
            "-v",
            f"{repo_root.as_posix()}:/repo:ro",
            "-v",
            f"{m2_dir.as_posix()}:/root/.m2",
            "-v",
            f"{build_dir.as_posix()}:/build",
            "-w",
            "/repo/pipelines/flink_java",
            MAVEN_IMAGE,
            "mvn",
            "-B",
            "-o",
            "-Dflink.build.dir=/build",
            "-Dmaven.test.skip=true",
            "package",
        ],
        cwd=repo_root,
        log_path=logs_dir / "healthy-jar-build.log",
        timeout=300,
    )
    out_jar = build_dir / "meterproof-flink-candidate-0.1.0.jar"
    if not out_jar.is_file():
        raise FileNotFoundError(f"Clean JAR build succeeded without jar at {out_jar}")
    return out_jar


def _run_new_fullstack_attempt(
    *,
    case_spec: dict[str, Any],
    attempt_dir: Path,
    repo_root: Path,
    env_cfg: dict[str, str],
    healthy_jar: Path,
    source_binding: dict[str, Any],
    protocol_hashes_matched: bool,
    jar_build_provenance: dict[str, Any],
    deadline_monotonic: float,
) -> dict[str, Any]:
    """Execute one P7 synthetic case across Postgres -> FastAPI -> CDC/Kafka -> dbt -> Flink -> Core."""
    t_case_start = time.perf_counter()

    def check_deadline(step: str) -> None:
        if time.monotonic() >= deadline_monotonic:
            raise TimeoutError(f"H18 60-minute group deadline reached before {step}")

    check_deadline("case start")
    trial_in = case_spec["trial_input"]
    scope = str(trial_in["scope"])
    run_hex = secrets.token_hex(4)
    short = case_spec["case_id"][:10]
    tenant_id = f"{short}-{run_hex}"
    dsn = env_cfg["dsn"]
    wave_root = Path(env_cfg["artifacts_dir"])
    connector = env_cfg["connector"]
    slot = env_cfg["slot"]

    raw_acct = trial_in.get("provider_account_ref")
    acct_ref = f"{tenant_id}-{raw_acct}" if raw_acct else f"{tenant_id}-acct-1"
    policy_ver = f"pol-{short}-{run_hex}"
    unit_price = str(trial_in.get("unit_price_usd", "0.05"))
    period = dict(trial_in["billing_period"])

    materialization: dict[str, Any] | None = None
    mutant_name = case_spec.get("mutant_name")
    active_source_root = repo_root
    allow_mutation_tree = False
    active_jar = healthy_jar

    if mutant_name:
        os.environ["METERPROOF_MUTATION_SMOKE"] = "1"
        spec = _load_mutant_spec(str(mutant_name), repo_root)
        mat_dir = attempt_dir / "mutant-trial"
        materialization = materialize_p7_mutant(repository=repo_root, trial=mat_dir, spec=spec)
        if spec["kind"] == "sql":
            active_source_root = Path(materialization["source_root"])
            allow_mutation_tree = True
        else:
            raise NotImplementedError(
                f"Use Flink mutant rebuild path for kind={spec['kind']!r} ({mutant_name})"
            )

    case_dir = attempt_dir / "case-work"
    case_dir.mkdir(parents=True, exist_ok=False)
    clients_file = case_dir / "api-clients.json"
    tokens = build_ephemeral_clients(
        clients_file,
        tenant_id,
        {"provider_id": "openrouter", "provider_account_ref": acct_ref},
    )
    app = make_api_app(clients_file)

    with psycopg.connect(dsn) as db:
        check_deadline("price-policy insert")
        db.execute(
            "INSERT INTO meterproof.price_policies(tenant_id,price_policy_version,currency,"
            "unit_price_usd,rounding_mode,effective_from) VALUES (%s,%s,%s,%s,%s,%s) "
            "ON CONFLICT DO NOTHING",
            (
                tenant_id,
                policy_ver,
                "USD",
                unit_price,
                "ROUND_HALF_EVEN",
                period["start"],
            ),
        )
        db.commit()

    receipt_ids: list[str] = []
    for item in trial_in.get("receipts", []):
        check_deadline("receipt ingestion")
        body = dict(item["body"])
        body.setdefault("tenant_id", tenant_id)
        post_and_drain(app, tokens[item["token_role"]], body)
        receipt_ids.append(str(body["source_receipt_id"]))

    inv_spec = trial_in.get("invoice")
    if isinstance(inv_spec, dict) and inv_spec.get("rows"):
        check_deadline("invoice ingestion")
        inv_rec = ingest_invoice_scope(
            dsn=dsn, tenant_id=tenant_id, invoice_spec=inv_spec, work_dir=case_dir
        )
        receipt_ids.extend(str(r["source_receipt_id"]) for r in inv_rec)

    check_deadline("source-cut sealing")
    seal_info = capture_and_seal(
        dsn=dsn,
        root=repo_root,
        directory=case_dir,
        tenant_id=tenant_id,
        case_id=scope,
        billing_period=period,
        price_policy_version=policy_ver,
        as_known_at=str(trial_in["as_known_at"]),
        receipt_ids=receipt_ids,
        jar=active_jar,
        connector=connector,
        run_label=f"p7-{short}-{run_hex}",
    )
    manifest = seal_info["manifest"]
    manifest_run_label = str(manifest["run_id"])
    sealed_bundle_digest = str(seal_info["bundle_digest"])

    with psycopg.connect(dsn) as db:
        run_id = begin_execution(db, manifest, scope)
        db.commit()

    check_deadline("SQL/dbt build")
    sql_res = replay_sql_with_dbt_build(
        case_dir / "sealed",
        repo_root,
        dsn,
        case_dir / "sql-replay",
        source_root=active_source_root,
        run_id=run_id,
        allow_mutation_tree=allow_mutation_tree,
    )
    batch = sql_res["candidate"]
    if batch is None:
        raise RuntimeError(f"SQL replay failed to export candidate: {sql_res['meta']}")
    sql_meta = sql_res["meta"]
    sql_execution_id = bind_sql_execution_identity(
        meta=sql_meta,
        candidate=batch,
        publication_run_id=run_id,
        manifest_run_label=manifest_run_label,
        manifest_sha256=str(manifest["manifest_sha256"]),
        price_policy_version=policy_ver,
        sealed_bundle_digest=sealed_bundle_digest,
    )
    write(case_dir / "batch.json", batch)

    check_deadline("Flink execution")
    flink_exec = run_one(
        case_dir,
        batch=batch,
        jar_path=active_jar,
        artifact_root=wave_root,
        dsn=dsn,
        connector_name=connector,
        slot_name=slot,
    )

    verify_dir = case_dir
    if trial_in.get("runner") == "p7_new_fullstack_not_comparable":
        mismatch_dir = case_dir / "mismatched-descriptor"
        mismatch_dir.mkdir(parents=True, exist_ok=True)
        shutil.copytree(case_dir / "sealed", mismatch_dir / "sealed")
        shutil.copyfile(case_dir / "metadata.json", mismatch_dir / "metadata.json")
        desc = json.loads((case_dir / "descriptor.json").read_text(encoding="utf-8"))
        desc["postgres_lsn"] = "0/DEADBEEF"
        write(mismatch_dir / "descriptor.json", seal_descriptor(desc))
        verify_dir = mismatch_dir

    check_deadline("Core verification")
    with psycopg.connect(dsn) as db:
        decision = verify_execution(
            directory=verify_dir,
            run=case_dir / flink_exec["execution_id"],
            jar=active_jar,
            connection=db,
            candidate=batch,
            run_id=run_id,
            scope=scope,
            mutation_parent_root=repo_root if mutant_name else None,
        )
        db.commit()
    write(case_dir / "decision.json", decision)

    attempt_log_path = case_dir / "publication-attempt.json"
    publication_call_started_at = datetime.now(UTC).isoformat()
    attempt_binding = {
        "tenant_id": tenant_id,
        "manifest_run_label": manifest_run_label,
        "run_id": run_id,
        "scope": scope,
        "billing_period_id": str(period["billing_period_id"]),
        "origin": "SYNTHETIC",
        "manifest_sha256": str(manifest["manifest_sha256"]),
        "price_policy_version": policy_ver,
        "sealed_bundle_digest": sealed_bundle_digest,
        "sql_execution_id": sql_execution_id,
        "stream_execution_id": str(flink_exec["execution_id"]),
    }

    def _write_publication_attempt(
        outcome: str,
        error: str | None = None,
        exception_type: str | None = None,
    ) -> None:
        payload: dict[str, Any] = {
            "schema": "meterproof.p7.publication_attempt.v1",
            **attempt_binding,
            "call": "core.publication.publisher.publish",
            "call_started_at": publication_call_started_at,
            "call_completed_at": datetime.now(UTC).isoformat(),
            "result": outcome,
            "outcome": outcome,
            "recorded_at": datetime.now(UTC).isoformat(),
        }
        if error is not None:
            payload["exception"] = {"message": error, "type": exception_type or "Exception"}
        attempt_log_path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")

    pub_attempt_outcome: str
    check_deadline("publication attempt")
    with psycopg.connect(dsn) as db:
        try:
            publish(db, tenant_id=tenant_id, run_id=run_id, scope=scope)
            db.commit()
            pub_attempt_outcome = "PUBLISHED"
            _write_publication_attempt(pub_attempt_outcome)
        except StalePublication as exc:
            db.rollback()
            pub_attempt_outcome = "STALE"
            _write_publication_attempt(pub_attempt_outcome, str(exc))
        except PublicationDenied as exc:
            db.rollback()
            pub_attempt_outcome = "DENIED"
            _write_publication_attempt(pub_attempt_outcome, str(exc), type(exc).__name__)
        except Exception as exc:  # retain the actual failed call before surfacing it
            db.rollback()
            pub_attempt_outcome = "EXCEPTION"
            _write_publication_attempt(pub_attempt_outcome, str(exc), type(exc).__name__)
            raise

    check_deadline("read-only collection")
    sql_art = parse_dbt_build_artifacts(
        manifest_path=Path(sql_meta["manifest_path"]) if sql_meta.get("manifest_path") else None,
        run_results_path=(
            Path(sql_meta["run_results_path"]) if sql_meta.get("run_results_path") else None
        ),
        dbt_exit_code=sql_meta.get("dbt_exit_code"),
        dbt_command=sql_meta.get("dbt_command"),
    )
    sql_art["candidate_rows"] = list(batch.get("rows") or [])
    sql_art["execution_id"] = sql_execution_id
    sql_art["run_id"] = run_id
    sql_art["manifest_sha256"] = str(manifest["manifest_sha256"])
    sql_art["price_policy_version"] = policy_ver
    sql_art["sealed_bundle_digest"] = sealed_bundle_digest
    sql_art["candidate_digest"] = str(batch["candidate_digest"])

    exec_dir = case_dir / flink_exec["execution_id"]
    flink_cand_path = exec_dir / "sink-candidates.json"
    flink_rows = (
        json.loads(flink_cand_path.read_text(encoding="utf-8"))
        if flink_cand_path.is_file()
        else None
    )
    if not flink_rows:
        # Read finalized stream_candidates directly from read-only collector query below if needed
        flink_rows = None

    sql_meta_path = Path(sql_meta["meta_path"])
    sql_candidate_path = Path(sql_meta["candidate_path"])
    sql_meta_doc = json.loads(sql_meta_path.read_text(encoding="utf-8"))
    sql_candidate_doc = json.loads(sql_candidate_path.read_text(encoding="utf-8"))
    if sql_meta_doc != sql_meta or sql_candidate_doc != batch:
        raise RuntimeError("SQL meta/candidate artifact bytes do not match the returned execution")
    completion_path = exec_dir / "completion.json"
    verification_path = exec_dir / "p5-verification.json"
    execution_descriptor_path = case_dir / "descriptor.json"
    verification_descriptor_path = verify_dir / "descriptor.json"
    completion_doc = json.loads(completion_path.read_text(encoding="utf-8"))
    p5_verification_doc = json.loads(verification_path.read_text(encoding="utf-8"))
    execution_descriptor_doc = json.loads(execution_descriptor_path.read_text(encoding="utf-8"))
    verification_descriptor_doc = json.loads(
        verification_descriptor_path.read_text(encoding="utf-8")
    )
    if completion_doc.get("execution_id") != flink_exec["execution_id"]:
        raise RuntimeError("Flink completion artifact execution ID differs from run_one result")
    if p5_verification_doc.get("proof") != decision.get("proof"):
        raise RuntimeError("Persisted P5 proof differs from verify_execution result")

    core_dec = fetch_core_decision_readonly(
        dsn,
        tenant_id=tenant_id,
        manifest_run_label=manifest_run_label,
        run_id=run_id,
        scope=scope,
        billing_period_id=str(period["billing_period_id"]),
        origin="SYNTHETIC",
        manifest_sha256=manifest["manifest_sha256"],
        price_policy_version=policy_ver,
        sql_execution_id=sql_execution_id,
        sealed_bundle_digest=sealed_bundle_digest,
        stream_execution_id=flink_exec["execution_id"],
        publication_attempt_outcome=pub_attempt_outcome,
        publication_attempt_log_path=attempt_log_path,
    )
    if core_dec.get("binding_status") == "BOUND":
        if core_dec.get("candidate_payload") != batch.get("rows"):
            raise RuntimeError(
                "Persisted Core candidate rows differ from the SQL execution artifact"
            )
        if core_dec.get("candidate_payload_sha256") != batch.get("candidate_digest"):
            raise RuntimeError(
                "Persisted Core candidate digest differs from the SQL execution artifact"
            )
        if core_dec.get("candidate_policy_version") != policy_ver:
            raise RuntimeError("Persisted Core candidate policy differs from the sealed source cut")

    sink_commit_seq = completion_doc.get("sink_commit_seq")
    selected_sink_receipts = [
        receipt
        for receipt in core_dec.get("sink_commit_receipts", [])
        if receipt.get("commit_seq") == sink_commit_seq
    ]
    if len(selected_sink_receipts) != 1:
        raise RuntimeError(
            f"Expected one selected Flink sink receipt for commit {sink_commit_seq}, got {len(selected_sink_receipts)}"
        )
    selected_sink_receipt = selected_sink_receipts[0]
    if flink_rows is None and core_dec.get("stream_candidates"):
        flink_rows = [
            {
                "origin": r["origin"],
                "case_id": r["case_id"],
                "facts": r["facts"],
            }
            for r in core_dec["stream_candidates"]
        ]

    healthy_jar_sha = _sha256_file(healthy_jar)
    setup_conf = build_setup_conformance(
        case_spec=case_spec,
        source_binding=source_binding,
        jar_path=active_jar,
        healthy_jar_sha256=healthy_jar_sha,
        protocol_hashes_matched=protocol_hashes_matched,
        materialization=materialization,
        jar_build_provenance=jar_build_provenance,
    )

    bundle = {
        "schema": "meterproof.p7.case_bundle.v1",
        "case_id": case_spec["case_id"],
        "protocol_commit_sha": source_binding["source_git_sha"],
        "protocol_tree_sha": source_binding["source_tree_sha"],
        "source_binding": source_binding,
        "shared_case_wall_seconds": round(time.perf_counter() - t_case_start, 3),
        "binding": {
            "tenant_id": tenant_id,
            "manifest_run_label": manifest_run_label,
            "run_id": run_id,
            "scope": scope,
            "billing_period_id": str(period["billing_period_id"]),
            "origin": "SYNTHETIC",
            "manifest_sha256": str(manifest["manifest_sha256"]),
            "price_policy_version": policy_ver,
            "sealed_bundle_digest": sealed_bundle_digest,
            "sql_execution_id": sql_execution_id,
            "stream_execution_id": str(flink_exec["execution_id"]),
            "currency": "USD",
            "unit": "billable_unit",
            "namespace_prefixes": [tenant_id],
        },
        "setup_conformance": setup_conf,
        "sql_artifacts": sql_art,
        "flink_artifacts": {
            "execution_id": flink_exec["execution_id"],
            "manifest_sha256": str(manifest["manifest_sha256"]),
            "price_policy_version": policy_ver,
            "jar_sha256": _sha256_file(active_jar),
            "candidate_rows": flink_rows or [],
        },
        "execution_evidence": {
            "sql": {
                "meta": sql_meta_doc,
                "meta_sha256": _sha256_file(sql_meta_path),
                "candidate": sql_candidate_doc,
                "candidate_sha256": _sha256_file(sql_candidate_path),
            },
            "flink": {
                "execution_id": flink_exec["execution_id"],
                "manifest_sha256": str(manifest["manifest_sha256"]),
                "price_policy_version": policy_ver,
                "completion": completion_doc,
                "completion_sha256": _sha256_file(completion_path),
                "descriptor": verification_descriptor_doc,
                "descriptor_file_sha256": _sha256_file(verification_descriptor_path),
                "execution_descriptor": execution_descriptor_doc,
                "execution_descriptor_file_sha256": _sha256_file(execution_descriptor_path),
                "p5_proof": p5_verification_doc["proof"],
                "p5_proof_sha256": _sha256_file(verification_path),
                "sink_commit_receipt": selected_sink_receipt,
                "sink_commit_receipt_sha256": hashlib.sha256(
                    json.dumps(
                        selected_sink_receipt,
                        ensure_ascii=False,
                        sort_keys=True,
                        separators=(",", ":"),
                    ).encode("utf-8")
                ).hexdigest(),
            },
        },
        "core_decision": core_dec,
    }

    bundle_validation = validate_case_bundle(bundle)
    score = score_case_against_gold(case_spec, bundle)
    evaluations = {
        "B0": evaluate_b0(bundle),
        "B1": evaluate_b1(bundle),
        "B2": evaluate_b2(bundle),
        "METERPROOF": evaluate_meterproof(bundle),
    }
    result_path = attempt_dir / "evaluation-results.json"
    result_path.write_text(
        json.dumps(
            {
                "bundle_validation": bundle_validation,
                "score": score,
                "evaluations": evaluations,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    written = write_case_bundle(
        out_dir=attempt_dir,
        bundle=bundle,
        artifact_paths={
            "descriptor": verify_dir / "descriptor.json",
            "decision": case_dir / "decision.json",
            "publication_attempt": attempt_log_path,
            "sql_meta": sql_meta_path,
            "sql_candidate": sql_candidate_path,
            "flink_completion": completion_path,
            "flink_verification_descriptor": verification_descriptor_path,
            "flink_execution_descriptor": execution_descriptor_path,
            "p5_verification": verification_path,
            "evaluation_results": result_path,
        },
    )
    if not bundle_validation["valid"]:
        raise RuntimeError(f"Invalid collected bundle: {bundle_validation['errors']}")
    if (
        score.get("setup_status") != "VALID"
        or score.get("realized_sql_fact_correctness") in (None, "NOT_MEASURED")
        or score.get("realized_sql_flink_agreement") in (None, "NOT_MEASURED")
    ):
        raise RuntimeError(f"Non-measured/invalid gold score: {score}")
    invalid_arms = {
        name: result
        for name, result in evaluations.items()
        if result.get("decision") in (None, "NOT_MEASURED", "ERROR")
    }
    if invalid_arms:
        raise RuntimeError(f"Non-measured/defective evaluator outputs: {invalid_arms}")
    return {
        "case_id": case_spec["case_id"],
        "manifest_entry": case_spec,
        "bundle": bundle,
        "bundle_manifest": written,
        "bundle_validation": bundle_validation,
        "score": score,
        "evaluations": evaluations,
    }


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
) -> dict[str, Any]:
    """Run selected P7.2 cases under lock verification, retry accounting, and H18 bracketing."""
    if mode not in {"feasibility_probe", "cohort"}:
        raise ValueError(f"Unsupported mode {mode!r}")
    if out_dir.exists():
        raise FileExistsError(f"Refusing to reuse existing evidence directory {out_dir}")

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

    unsupported: dict[str, list[str]] = {}
    for spec in route_specs:
        runner_name = str((spec.get("trial_input") or {}).get("runner", ""))
        if runner_name not in SUPPORTED_RUNNER_NAMES:
            unsupported.setdefault(runner_name or "<missing>", []).append(str(spec["case_id"]))
    if unsupported:
        reason = json.dumps(
            {key: sorted(value) for key, value in sorted(unsupported.items())}, sort_keys=True
        )
        if mode == "cohort":
            raise ValueError(f"UNSUPPORTED_PRIMARY_ROUTES: {reason}")
        raise ValueError(f"UNSUPPORTED_FEASIBILITY_ROUTE: {reason}")

    if not dry_run and (bootstrap or teardown) and protected_root is None:
        raise ValueError("H17 requires --protected-root for every live P7.2 compose interval")
    resource_postflight: dict[str, Any] | None = None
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

    if mode == "feasibility_probe" and len(selected_ids) > FEASIBILITY_MAX_CASES:
        raise ValueError(
            f"L8 forbids > {FEASIBILITY_MAX_CASES} cases in FEASIBILITY_PROBE, got {len(selected_ids)}"
        )

    env_cfg = validate_h16_env(out_dir)
    selected_specs = [by_id[cid] for cid in selected_ids]

    locked_paths = [ROOT / rel for rel in LOCKED_PROTOCOL_RELPATHS]
    start_hashes = capture_locked_hashes(locked_paths)
    source_git_sha, source_tree_sha = _git_shas(ROOT)
    source_binding = build_source_binding(source_git_sha, source_tree_sha, start_hashes)

    if dry_run:
        return {
            "schema": "meterproof.p7.benchmark_run.v2",
            "mode": mode.upper(),
            "dry_run": True,
            "excluded_from_confirmatory": mode == "feasibility_probe",
            "selected_case_ids": selected_ids,
            "expected_primary_case_ids": primary_ids if mode == "cohort" else selected_ids,
            "env": env_cfg,
            "manifest_validation": manifest_validation["summary"],
            "start_protocol_hashes": start_hashes,
        }

    out_dir.mkdir(parents=True, exist_ok=False)
    logs_dir = out_dir / "stack-logs"
    logs_dir.mkdir(parents=True, exist_ok=False)
    wave_root = Path(env_cfg["artifacts_dir"])
    resource_preflight: dict[str, Any] = {}
    if protected_root is not None:
        resource_preflight["disk_before"] = check_disk_reserves(out_dir)
        resource_preflight["docker_ownership_before"] = inspect_docker_ownership()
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
        resource_preflight["local_images"] = verify_local_images(
            ROOT, include_maven=not local_jar_available
        )
        resource_preflight["shared_memory_before"] = sample_docker_stats()

    resolved_jar = _ensure_healthy_jar(
        repo_root=ROOT, work_root=out_dir, logs_dir=logs_dir, jar_path=jar_path
    )

    attempt_history: list[dict[str, Any]] = []
    records: list[dict[str, Any]] = []
    attempt_journal = out_dir / "attempt-history.jsonl"
    if attempt_journal.exists():
        raise FileExistsError(f"Refusing to reuse attempt journal {attempt_journal}")
    end_check: dict[str, Any] | None = None
    run_error: str | None = None
    run_succeeded = False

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

        def check_deadline(step: str) -> None:
            if time.monotonic() >= deadline_monotonic:
                raise TimeoutError(f"H18 60-minute group deadline reached before {step}")

        try:
            check_deadline("bootstrap")
            if bootstrap:
                bootstrap_clean_stack(
                    root=ROOT,
                    wave_root=wave_root,
                    dsn=env_cfg["dsn"],
                    connector=env_cfg["connector"],
                    slot=env_cfg["slot"],
                    ledger_path=Path(env_cfg["cut_registry"]),
                    logs_dir=logs_dir,
                )

            for spec in selected_specs:
                cid = spec["case_id"]
                runner_name = str((spec.get("trial_input") or {}).get("runner", ""))
                if runner_name not in SUPPORTED_RUNNER_NAMES:
                    raise NotImplementedError(
                        f"Runner {runner_name!r} for {cid} requires full cohort adapter"
                    )

                max_attempts = 2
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
                        f"Case {cid} exhausted {max_attempts} attempts: {last_exc}"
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
        run_summary, diff_result, resource_samples = run_supervised_compose_interval(
            work_root=out_dir,
            attempt_dir=out_dir / "integrity",
            label="p7-bench-run",
            protected_root=protected_root,
            group_timeout_s=LIVE_TIMEOUT_S,
            work_fn=_run_body,
            teardown_fn=_teardown_project,
        )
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
    else:
        run_summary = _run_body(time.monotonic() + LIVE_TIMEOUT_S, [])
        diff_result = {"status": "NOT_APPLICABLE_TEST_MODE"}

    bracket_out = {
        "schema": "meterproof.p7.bracket_summary.v1",
        "integrity_diff": diff_result,
        "run_summary_path": str(out_dir / "run_summary.json"),
        "resource_preflight": resource_preflight,
        "resource_postflight": resource_postflight,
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
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    cids = [c.strip() for c in args.case_ids.split(",") if c.strip()]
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
    )
    print(
        json.dumps(
            {
                "ok": True,
                "mode": args.mode,
                "cases": res.get("selected_case_ids", cids),
                "result_keys": list(res.keys()),
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
