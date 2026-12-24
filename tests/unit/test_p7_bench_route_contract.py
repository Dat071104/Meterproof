"""Offline route evidence completeness controls for P7.2 execution bundles."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from tools.meterproof.p7_bench_route_contract import validate_route_execution_contract


def _source_receipt(path: Path, *, family: str = "p7", manual: bool = False) -> dict[str, Any]:
    checkpoints = str((path.parent / "flink-checkpoints").resolve())
    plugins = str((path.parent / "connect-plugins").resolve())
    ledger = str((path.parent / "cut-ledger.sqlite3").resolve())
    plugin_dir = Path(plugins)
    plugin_dir.mkdir(exist_ok=True)
    plugin_file = plugin_dir / "plugin.jar"
    plugin_file.write_bytes(b"pinned connector plugin")
    project_root = path.parent / "project"
    compose_file = project_root / "infra" / "compose" / "compose.yaml"
    compose_file.parent.mkdir(parents=True, exist_ok=True)
    compose_file.write_text("name: test-project\n", encoding="utf-8")
    plugin_hash = hashlib.sha256(plugin_file.read_bytes()).hexdigest()
    plugin_entries = [[plugin_file.name, plugin_hash]]
    plugin_tree_hash = hashlib.sha256(
        json.dumps(plugin_entries, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    doc: dict[str, Any] = {
        "schema": "meterproof.p7.route_preparation.v1",
        "case_id": "case-1",
        "family": family,
        "scope": "P7-SV-01",
        "population_keys": ["P7-SV-01"],
        "runtime_routing": {
            "effective_write_paths": {
                "METERPROOF_FLINK_CHECKPOINTS_DIR": checkpoints,
                "METERPROOF_CONNECT_PLUGINS_DIR": plugins,
                "METERPROOF_P4_CUT_REGISTRY": ledger,
            },
            "cut_ledger_path": ledger,
            "cut_ledger_sha256": "d" * 64,
            "connector": "test-connector",
            "slot": "test-slot",
            "database_endpoint": {
                "scheme": "postgresql",
                "host": "127.0.0.1",
                "port": 5540,
                "database": "meterproof-test",
                "postgres_port_env": "5540",
            },
            "connector_plugin_manifest": {
                "root": plugins,
                "file_count": 1,
                "excluded_secret_count": 0,
                "tree_sha256": plugin_tree_hash,
                "files": plugin_entries,
            },
            "compose_mounts": {
                "compose_path": str(compose_file),
                "compose_sha256": hashlib.sha256(compose_file.read_bytes()).hexdigest(),
                "project_directory": str(project_root),
                "mounts": [
                    {
                        "environment_variable": "METERPROOF_FLINK_CHECKPOINTS_DIR",
                        "source_resolved": checkpoints,
                        "target": "/opt/meterproof/checkpoints",
                        "reparse_resolved": True,
                    },
                    {
                        "environment_variable": "METERPROOF_CONNECT_PLUGINS_DIR",
                        "source_resolved": plugins,
                        "target": "/kafka/connect/meterproof-plugins",
                        "reparse_resolved": True,
                    },
                ],
            },
        },
    }
    if manual:
        doc["manual_gold_validation"] = {"valid": True, "row_count": 1}
    path.write_text(json.dumps(doc), encoding="utf-8")
    for name in ("b0-build.log", "b0-manifest.json", "b0-run-results.json"):
        (path.parent / name).write_text("{}\n", encoding="utf-8")
    return doc


def _base(family: str, path: Path, *, manual: bool = False) -> dict:
    _source_receipt(path, family=family, manual=manual)
    return {
        "family": family,
        "case_id": "case-1",
        "scope": "P7-SV-01",
        "invocation_root": str(path.parent.resolve()),
        "source_case_dir": str(path.parent),
        "stream_input_dir": str(path.parent),
        "attempt_dir": str(path.parent),
        "source_preparation_receipt": str(path),
        "source_preparation_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "mutant_identity": None,
        "stream_order": None,
        "duplicate_transport": None,
        "duplicate_delivery_audit": None,
        "java_build": None,
        "java_jar_sha256": None,
        "t04_watermark_evidence_path": None,
        "t04_watermark_evidence_sha256": None,
        "declared_population_keys": [],
        "b0_build_log": str(path.parent / "b0-build.log"),
        "b0_manifest": str(path.parent / "b0-manifest.json"),
        "b0_run_results": str(path.parent / "b0-run-results.json"),
    }


def test_route_contract_accepts_a_bound_fullstack_source_receipt(tmp_path: Path) -> None:
    invocation = tmp_path / "invocation"
    invocation.mkdir()
    receipt = invocation / "route-preparation.json"
    result = validate_route_execution_contract(
        route_execution=_base("p7", receipt),
        attempt_root=invocation,
        invocation_root=invocation,
        active_jar_sha256="a" * 64,
        healthy_jar_sha256="a" * 64,
    )
    assert result["valid"] is True
    assert result["errors"] == []


def test_route_contract_rejects_t01_without_duplicate_transport_and_raw_audit(
    tmp_path: Path,
) -> None:
    invocation = tmp_path / "invocation"
    invocation.mkdir()
    receipt = invocation / "route-preparation.json"
    result = validate_route_execution_contract(
        route_execution=_base("p44_t01", receipt),
        attempt_root=invocation,
        invocation_root=invocation,
        active_jar_sha256="a" * 64,
        healthy_jar_sha256="a" * 64,
    )
    assert result["valid"] is False
    assert "MISSING_T01_DUPLICATE_TRANSPORT" in result["errors"]
    assert "MISSING_DUPLICATE_DELIVERY_AUDIT" in result["errors"]


def test_route_contract_requires_duplicate_delivery_audit_for_mp004_v0_mutant(
    tmp_path: Path,
) -> None:
    invocation = tmp_path / "invocation"
    invocation.mkdir()
    receipt = invocation / "route-preparation.json"
    result = validate_route_execution_contract(
        route_execution=_base("mp004_v0_mutant", receipt),
        attempt_root=invocation,
        invocation_root=invocation,
        active_jar_sha256="a" * 64,
        healthy_jar_sha256="a" * 64,
    )
    assert result["valid"] is False
    assert "MISSING_DUPLICATE_DELIVERY_AUDIT" in result["errors"]


def test_route_contract_rejects_t04_without_watermark_artifact(tmp_path: Path) -> None:
    invocation = tmp_path / "invocation"
    invocation.mkdir()
    receipt = invocation / "route-preparation.json"
    result = validate_route_execution_contract(
        route_execution=_base("p44_t04", receipt),
        attempt_root=invocation,
        invocation_root=invocation,
        active_jar_sha256="a" * 64,
        healthy_jar_sha256="a" * 64,
    )
    assert result["valid"] is False
    assert "MISSING_T04_WATERMARK_EVIDENCE" in result["errors"]


def test_route_contract_rejects_java_mutation_without_offline_build_receipt(
    tmp_path: Path,
) -> None:
    invocation = tmp_path / "invocation"
    invocation.mkdir()
    receipt = invocation / "route-preparation.json"
    route = _base("t07_manual_java", receipt, manual=True)
    route["mutant_identity"] = {
        "catalogue_path": "tests/mutation/p5_mutants.json",
        "catalogue_sha256": "b" * 64,
        "entry_sha256": "c" * 64,
        "parent_file_sha256": "d" * 64,
        "patch_path": "tests/mutation/flink-skip-supersede.patch",
        "patch_sha256": "e" * 64,
    }
    route["declared_population_keys"] = ["P7-SV-01"]
    result = validate_route_execution_contract(
        route_execution=route,
        attempt_root=invocation,
        invocation_root=invocation,
        active_jar_sha256="f" * 64,
        healthy_jar_sha256="a" * 64,
    )
    assert result["valid"] is False
    assert "MISSING_OFFLINE_JAVA_BUILD" in result["errors"]


def test_route_contract_rejects_compose_mount_escape_after_initializer(tmp_path: Path) -> None:
    invocation = tmp_path / "invocation"
    invocation.mkdir()
    receipt = invocation / "route-preparation.json"
    route = _base("p7", receipt)
    doc = json.loads(receipt.read_text(encoding="utf-8"))
    doc["runtime_routing"]["effective_write_paths"]["METERPROOF_FLINK_CHECKPOINTS_DIR"] = str(
        tmp_path / "protected-wave07" / "checkpoints"
    )
    receipt.write_text(json.dumps(doc), encoding="utf-8")
    route["source_preparation_sha256"] = hashlib.sha256(receipt.read_bytes()).hexdigest()
    result = validate_route_execution_contract(
        route_execution=route,
        attempt_root=invocation,
        invocation_root=invocation,
        active_jar_sha256="a" * 64,
        healthy_jar_sha256="a" * 64,
    )
    assert result["valid"] is False
    assert (
        "EFFECTIVE_WRITE_PATH_OUTSIDE_INVOCATION:METERPROOF_FLINK_CHECKPOINTS_DIR"
        in result["errors"]
    )


def test_route_contract_detects_plugin_tree_change_after_source_capture(tmp_path: Path) -> None:
    invocation = tmp_path / "invocation"
    invocation.mkdir()
    receipt = invocation / "route-preparation.json"
    route = _base("p7", receipt)
    doc = json.loads(receipt.read_text(encoding="utf-8"))
    plugin_root = Path(doc["runtime_routing"]["connector_plugin_manifest"]["root"])
    (plugin_root / "plugin.jar").write_bytes(b"changed after preparation")
    result = validate_route_execution_contract(
        route_execution=route,
        attempt_root=invocation,
        invocation_root=invocation,
        active_jar_sha256="a" * 64,
        healthy_jar_sha256="a" * 64,
    )
    assert result["valid"] is False
    assert "CONNECTOR_PLUGIN_FILE_HASH_MISMATCH" in result["errors"]


def test_route_contract_rejects_database_port_mismatch_after_initializer(tmp_path: Path) -> None:
    invocation = tmp_path / "invocation"
    invocation.mkdir()
    receipt = invocation / "route-preparation.json"
    route = _base("p7", receipt)
    doc = json.loads(receipt.read_text(encoding="utf-8"))
    doc["runtime_routing"]["database_endpoint"]["port"] = 54339
    receipt.write_text(json.dumps(doc), encoding="utf-8")
    route["source_preparation_sha256"] = hashlib.sha256(receipt.read_bytes()).hexdigest()
    result = validate_route_execution_contract(
        route_execution=route,
        attempt_root=invocation,
        invocation_root=invocation,
        active_jar_sha256="a" * 64,
        healthy_jar_sha256="a" * 64,
    )
    assert result["valid"] is False
    assert "INVALID_LOCAL_DATABASE_ENDPOINT_BINDING" in result["errors"]
