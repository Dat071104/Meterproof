"""Offline evidence-collection contract rehearsal; no database, Docker, runner or network."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from tools.meterproof import p7_bench_route_evidence as evidence
from tools.meterproof import p7_bench_routes as routes
from tools.meterproof import p7_bench_score
from tools.meterproof.p7_bench_route_contract import validate_route_execution_contract
from tools.meterproof.p7_bench_route_stream import (
    build_java_maven_command,
    build_maven_image_provenance,
)
from tools.meterproof.p7_bench_run import (
    _git_shas,
    build_setup_conformance,
    build_source_binding,
    capture_locked_hashes,
    locked_protocol_paths,
    verify_locked_hashes,
)
from tools.meterproof.p7_bench_sql import bind_mutant_identity, materialize_p7_mutant

_FROZEN_REFERENCE_MANIFEST = "docs/evidence/frozen_flink_jar_identity.v1.json"


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_json(path: Path, value: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    return path


def _write_text(path: Path, value: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding="utf-8")
    return path


def _build_case_evidence(
    *,
    repo_root: Path,
    case: dict[str, Any],
    fixture_root: Path,
    healthy_jar_path: Path,
    healthy_sha: str,
    source_binding: dict[str, Any],
    protocol_hashes_matched: bool,
) -> dict[str, Any]:
    case_id = str(case["case_id"])
    route = routes.resolve_case_route(case)
    if route is None:
        raise ValueError(f"{case_id}: route is not registered")
    family = str(route["family"])
    scope = str(route["scope_keys"][0]) if route.get("scope_keys") else f"fixture-{family}"
    fixture_root.mkdir(parents=True, exist_ok=False)
    attempt_dir = fixture_root / "attempt"
    case_dir = fixture_root / "case"
    stream_dir = fixture_root / "stream"
    for directory in (attempt_dir, case_dir, stream_dir):
        directory.mkdir(parents=True, exist_ok=False)

    b0_dir = fixture_root / "b0"
    b0_dir.mkdir(parents=True, exist_ok=False)
    b0_build_log = _write_text(b0_dir / "dbt-build.log", "fixture dbt build\n")
    b0_manifest = _write_json(b0_dir / "manifest.json", {"nodes": {}})
    b0_run_results = _write_json(b0_dir / "run_results.json", {"results": []})

    artifacts = fixture_root / "artifacts"
    checkpoints = artifacts / "flink-checkpoints"
    plugins = artifacts / "connect-plugins"
    checkpoints.mkdir(parents=True, exist_ok=False)
    plugins.mkdir(parents=True, exist_ok=False)
    plugin_file = plugins / "plugin.jar"
    plugin_file.write_bytes(b"fixture connector plugin")
    plugin_hash = _sha256_file(plugin_file)
    plugin_entries = [[plugin_file.name, plugin_hash]]
    plugin_tree_hash = hashlib.sha256(
        json.dumps(plugin_entries, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    ledger = _write_text(fixture_root / "cut-ledger.sqlite3", "fixture cut ledger\n")
    effective_paths = {
        "METERPROOF_FLINK_CHECKPOINTS_DIR": str(checkpoints.resolve()),
        "METERPROOF_CONNECT_PLUGINS_DIR": str(plugins.resolve()),
        "METERPROOF_P4_CUT_REGISTRY": str(ledger.resolve()),
    }

    project_dir = fixture_root / "project"
    project_dir.mkdir(parents=True, exist_ok=False)
    compose_path = _write_text(project_dir / "compose.yaml", "name: fixture-project\n")
    runtime_routing = {
        "effective_write_paths": effective_paths,
        "cut_ledger_path": effective_paths["METERPROOF_P4_CUT_REGISTRY"],
        "cut_ledger_sha256": _sha256_file(ledger),
        "connector": f"fixture-{family}-connector",
        "slot": f"fixture-{family}-slot",
        "database_endpoint": {
            "scheme": "postgresql",
            "host": "127.0.0.1",
            "port": 54339,
            "database": "meterproof",
            "postgres_port_env": "54339",
        },
        "connector_plugin_manifest": {
            "root": str(plugins.resolve()),
            "file_count": len(plugin_entries),
            "excluded_secret_count": 0,
            "tree_sha256": plugin_tree_hash,
            "files": plugin_entries,
        },
        "compose_mounts": {
            "compose_path": str(compose_path),
            "compose_sha256": _sha256_file(compose_path),
            "project_directory": str(project_dir),
            "mounts": [
                {
                    "service": "flink-jobmanager",
                    "kind": "environment_bind",
                    "environment_variable": "METERPROOF_FLINK_CHECKPOINTS_DIR",
                    "source_resolved": effective_paths["METERPROOF_FLINK_CHECKPOINTS_DIR"],
                    "target": "/opt/meterproof/checkpoints",
                    "mode": "rw",
                    "reparse_resolved": True,
                },
                {
                    "service": "connect",
                    "kind": "environment_bind",
                    "environment_variable": "METERPROOF_CONNECT_PLUGINS_DIR",
                    "source_resolved": effective_paths["METERPROOF_CONNECT_PLUGINS_DIR"],
                    "target": "/kafka/connect/meterproof-plugins",
                    "mode": "rw",
                    "reparse_resolved": True,
                },
            ],
        },
    }
    population_keys = [str(item) for item in route.get("batch_population_keys") or []]
    if family in routes.MANUAL_FAMILIES and not population_keys:
        population_keys = [scope]
    rehearsal_route = {**route, "batch_population_keys": population_keys}
    source_doc: dict[str, Any] = {
        "schema": "meterproof.p7.route_preparation.v1",
        "case_id": case_id,
        "family": family,
        "scope": scope,
        "population_keys": population_keys,
        "runtime_routing": runtime_routing,
    }
    if family in routes.MANUAL_FAMILIES:
        source_doc["manual_gold_validation"] = {
            "valid": True,
            "row_count": len(population_keys),
        }
    route_receipt_path = _write_json(attempt_dir / "route-preparation.json", source_doc)

    mutant_identity = None
    materialization: dict[str, Any] | None = None
    if route.get("mutant_name"):
        mutant_identity = routes.resolve_mutant_identity(case, repo_root=repo_root)
        materialization = materialize_p7_mutant(
            repository=repo_root,
            trial=fixture_root / "mutant-trial",
            spec=mutant_identity["entry"],
        )
        bind_mutant_identity(materialization, mutant_identity)

    frozen_reference_provenance = {
        "kind": "frozen-reference",
        "reference_manifest": _FROZEN_REFERENCE_MANIFEST,
        "reference_manifest_sha256": _sha256_file(repo_root / _FROZEN_REFERENCE_MANIFEST),
    }
    maven_provenance: dict[str, Any] | None = None
    java_jar_path: Path | None = None
    active_jar_sha = healthy_sha
    if family in routes.JAVA_FAMILIES:
        m2_dir = fixture_root / "m2-cache"
        m2_dir.mkdir(parents=True, exist_ok=False)
        java_logs = attempt_dir / "java-logs"
        build_log = _write_text(java_logs / "build.log", "fixture offline build\n")
        stop_log = _write_text(java_logs / "stop.log", "fixture services stop\n")
        resume_log = _write_text(java_logs / "resume.log", "fixture services resume\n")
        cache_tree_sha = "c" * 64
        cache_seed_receipt = _write_json(
            fixture_root / "maven-cache-seed.json",
            {
                "destination": str(m2_dir.resolve()),
                "tree_sha256": cache_tree_sha,
                "offline_only": True,
            },
        )
        java_jar_path = fixture_root / "mutant.jar"
        java_jar_path.write_bytes(b"fixture mutant jar")
        active_jar_sha = _sha256_file(java_jar_path)
        image = "maven@sha256:" + "1" * 64
        assert materialization is not None
        command = build_java_maven_command(
            source_root=Path(str(materialization["source_root"])),
            build_dir=fixture_root / "mutant-build",
            m2_dir=m2_dir,
            image=image,
        )
        maven_provenance = build_maven_image_provenance(
            jar_path=java_jar_path,
            jar_sha256=active_jar_sha,
            image=image,
            build_command=command,
            native_exit=0,
            stop_native_exit=0,
            resume_native_exit=0,
            stop_wall_seconds=0.0,
            build_wall_seconds=0.0,
            resume_wall_seconds=0.0,
            stop_log=stop_log,
            build_log=build_log,
            resume_log=resume_log,
            m2_dir=m2_dir.resolve(),
            network_disabled=True,
            package_downloads_disabled=True,
        )
        maven_provenance["cache_seed_receipt"] = str(cache_seed_receipt)
        maven_provenance["cache_tree_sha256_at_seed"] = cache_tree_sha

    t04_watermark_path: Path | None = None
    if family in routes.T04_WATERMARK_FAMILIES:
        t04_watermark_path = _write_json(
            attempt_dir / "t04-watermark-evidence.json",
            {
                "within_five_second_frontier": True,
                "beyond_observed_watermark": True,
            },
        )

    duplicate_delivery_audit: list[dict[str, Any]] | None = None
    if evidence.requires_duplicate_delivery_audit(family):
        duplicate_delivery_audit = evidence.format_duplicate_delivery_audit(
            [("DUPLICATE_DELIVERY", 1)]
        )
    stream_transport: dict[str, Any] | None = None
    if family in routes.T01_DUPLICATE_TRANSPORT_FAMILIES:
        stream_transport = {
            "duplicate_event_id": "fixture-duplicate-event",
            "original_topic_records": 1,
            "observed_topic_records": 2,
        }

    route_execution = evidence.build_route_execution_evidence(
        route=rehearsal_route,
        case_id=case_id,
        scope=scope,
        invocation_root=fixture_root,
        case_dir=case_dir,
        stream_dir=stream_dir,
        attempt_dir=attempt_dir,
        sql_meta={
            "dbt_build_log": str(b0_build_log),
            "manifest_path": str(b0_manifest),
            "run_results_path": str(b0_run_results),
        },
        route_receipt_path=route_receipt_path,
        mutant_identity=mutant_identity,
        stream_order=route.get("stream_order"),
        stream_transport=stream_transport,
        duplicate_delivery_audit=duplicate_delivery_audit,
        maven_provenance=maven_provenance,
        active_jar_sha=active_jar_sha,
        java_jar_path=java_jar_path,
        t04_watermark_path=t04_watermark_path,
        sha256_file=_sha256_file,
    )
    contract_validation = validate_route_execution_contract(
        route_execution=route_execution,
        attempt_root=attempt_dir,
        invocation_root=fixture_root,
        active_jar_sha256=active_jar_sha,
        healthy_jar_sha256=healthy_sha,
    )
    if not contract_validation["valid"]:
        raise ValueError(
            f"{case_id}: evidence contract rehearsal failed: {contract_validation['errors']}"
        )
    active_jar_path = java_jar_path or healthy_jar_path
    setup_conformance = build_setup_conformance(
        case_spec=case,
        source_binding=source_binding,
        jar_path=active_jar_path,
        healthy_jar_sha256=healthy_sha,
        protocol_hashes_matched=protocol_hashes_matched,
        materialization=materialization,
        jar_build_provenance=maven_provenance or frozen_reference_provenance,
    )
    conformance_ok, conformance_reason = p7_bench_score.check_setup_conformance(
        case,
        {"source_binding": source_binding, "setup_conformance": setup_conformance},
    )
    if not conformance_ok:
        raise ValueError(f"{case_id}: setup conformance rehearsal failed: {conformance_reason}")
    return {
        "case_id": case_id,
        "family": family,
        "contract_validation": contract_validation,
        "setup_conformance_check": {"valid": True, "reason": conformance_reason},
        "duplicate_delivery_audit_required": evidence.requires_duplicate_delivery_audit(family),
    }


def rehearse_evidence_contract(
    *, repo_root: Path, case_ids: tuple[str, ...], scratch_dir: Path, healthy_jar: Path
) -> dict[str, Any]:
    """Exercise collector evidence assembly and contract validation on offline fixtures."""
    if scratch_dir.resolve().is_relative_to(repo_root.resolve()):
        raise ValueError("evidence rehearsal requires fresh external scratch")
    labels_path = repo_root / "docs/benchmark/labels.v2.json"
    labels_bytes = labels_path.read_bytes()
    cases = json.loads(labels_bytes)["cases"]
    healthy_bytes = healthy_jar.read_bytes()
    healthy_sha = hashlib.sha256(healthy_bytes).hexdigest()
    locked_paths = locked_protocol_paths(repo_root, routes.route_lock_inventory())
    start_hashes = capture_locked_hashes(locked_paths)
    source_git_sha, source_tree_sha = _git_shas(repo_root)
    source_binding = build_source_binding(source_git_sha, source_tree_sha, start_hashes)
    protocol_hashes_matched = verify_locked_hashes(locked_paths, start_hashes)["matched"]
    scratch_dir.mkdir(parents=True, exist_ok=False)
    receipts: list[dict[str, Any]] = []
    for index, case_id in enumerate(case_ids):
        matches = [case for case in cases if case["case_id"] == case_id]
        if len(matches) != 1:
            raise ValueError(f"{case_id}: expected exactly one label case")
        receipts.append(
            _build_case_evidence(
                repo_root=repo_root,
                case=matches[0],
                fixture_root=scratch_dir / f"c{index}",
                healthy_jar_path=healthy_jar,
                healthy_sha=healthy_sha,
                source_binding=source_binding,
                protocol_hashes_matched=protocol_hashes_matched,
            )
        )
    return {
        "schema": "meterproof.p7.offline_evidence_contract.v1",
        "valid": True,
        "scope": "offline_evidence_contract_only",
        "labels_sha256": hashlib.sha256(labels_bytes).hexdigest(),
        "healthy_jar_sha256": healthy_sha,
        "cases": receipts,
        "deferred_checks": [
            "live Maven execution and real mutant JAR build/difference",
            "real Flink run and mutant JAR behavior",
            "live source setup and sealed source-cut contents",
            "database raw-delivery audit query and Core decision binding",
            "live case execution, scoring and publication",
        ],
        "case_executed": False,
        "runner_c4_executed": False,
        "docker_executed": False,
        "database_queried": False,
        "network_used": False,
    }
