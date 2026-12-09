"""Route-family artifact completeness checks used before P7.2 bundle scoring."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

_MUTANT_FAMILIES = {
    "p7_sql_mutant",
    "p7_java_mutant",
    "t06_manual_sql",
    "t07_manual_java",
    "mp004_v0_mutant",
}
_JAVA_FAMILIES = {"p7_java_mutant", "t07_manual_java"}
_DUPLICATE_FAMILIES = {"p44_t01", "mp004_v0", "mp004_v0_mutant"}


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        return False
    return True


def validate_route_execution_contract(
    *,
    route_execution: dict[str, Any],
    attempt_root: Path,
    invocation_root: Path,
    active_jar_sha256: str,
    healthy_jar_sha256: str,
) -> dict[str, Any]:
    """Reject incomplete family-specific setup evidence before score/evaluator calls."""
    errors: list[str] = []
    family = str(route_execution.get("family") or "")
    source_path = Path(str(route_execution.get("source_preparation_receipt") or ""))
    if not source_path.is_file() or not _inside(source_path, attempt_root):
        errors.append("MISSING_OR_OUT_OF_ROOT_SOURCE_PREPARATION_RECEIPT")
        source_doc: dict[str, Any] = {}
    else:
        if _sha256_file(source_path) != route_execution.get("source_preparation_sha256"):
            errors.append("SOURCE_PREPARATION_RECEIPT_HASH_MISMATCH")
        try:
            loaded = json.loads(source_path.read_text(encoding="utf-8"))
            source_doc = loaded if isinstance(loaded, dict) else {}
        except (OSError, json.JSONDecodeError):
            source_doc = {}
            errors.append("INVALID_SOURCE_PREPARATION_RECEIPT")
    if source_doc.get("family") != family or source_doc.get("scope") != route_execution.get(
        "scope"
    ):
        errors.append("SOURCE_PREPARATION_ROUTE_BINDING_MISMATCH")

    routing = source_doc.get("runtime_routing") or {}
    receipt_invocation = Path(str(route_execution.get("invocation_root") or ""))
    if receipt_invocation.resolve(strict=False) != invocation_root.resolve(strict=False):
        errors.append("ROUTE_INVOCATION_ROOT_BINDING_MISMATCH")
    for key in ("source_case_dir", "stream_input_dir", "attempt_dir"):
        value = route_execution.get(key)
        if not value or not _inside(Path(str(value)), invocation_root):
            errors.append(f"ROUTE_OUTPUT_PATH_OUTSIDE_INVOCATION_ROOT:{key}")
    effective_paths = routing.get("effective_write_paths") or {}
    if (
        not routing.get("cut_ledger_path")
        or not routing.get("connector")
        or not routing.get("slot")
    ):
        errors.append("MISSING_EFFECTIVE_LEDGER_CONNECTOR_OR_SLOT")
    database = routing.get("database_endpoint") or {}
    if (
        database.get("scheme") != "postgresql"
        or str(database.get("host") or "").casefold() not in {"localhost", "127.0.0.1", "::1"}
        or not isinstance(database.get("port"), int)
        or str(database.get("port")) != str(database.get("postgres_port_env"))
        or not database.get("database")
    ):
        errors.append("INVALID_LOCAL_DATABASE_ENDPOINT_BINDING")
    for name, raw_path in effective_paths.items():
        if not _inside(Path(str(raw_path)), invocation_root):
            errors.append(f"EFFECTIVE_WRITE_PATH_OUTSIDE_INVOCATION:{name}")
    if routing.get("cut_ledger_path") and not _inside(
        Path(str(routing["cut_ledger_path"])), invocation_root
    ):
        errors.append("CUT_LEDGER_OUTSIDE_INVOCATION_ROOT")
    if len(str(routing.get("cut_ledger_sha256") or "")) != 64:
        errors.append("MISSING_CUT_LEDGER_HASH_RECEIPT")
    plugin = routing.get("connector_plugin_manifest") or {}
    plugin_root = Path(str(plugin.get("root") or ""))
    if (
        not _inside(plugin_root, invocation_root)
        or plugin_root != Path(str(effective_paths.get("METERPROOF_CONNECT_PLUGINS_DIR") or ""))
        or int(plugin.get("file_count", 0)) < 1
        or len(str(plugin.get("tree_sha256") or "")) != 64
    ):
        errors.append("MISSING_OR_OUT_OF_ROOT_CONNECTOR_PLUGIN_RECEIPT")
    else:
        plugin_entries = plugin.get("files")
        if not isinstance(plugin_entries, list):
            errors.append("INVALID_CONNECTOR_PLUGIN_FILE_MANIFEST")
        else:
            observed_entries: list[tuple[str, str]] = []
            for entry in plugin_entries:
                if not isinstance(entry, list) or len(entry) != 2:
                    errors.append("INVALID_CONNECTOR_PLUGIN_FILE_ENTRY")
                    continue
                rel, expected_hash = map(str, entry)
                plugin_file = (plugin_root / rel).resolve(strict=False)
                if not _inside(plugin_file, plugin_root) or not plugin_file.is_file():
                    errors.append("CONNECTOR_PLUGIN_FILE_OUTSIDE_OR_MISSING")
                    continue
                actual_hash = _sha256_file(plugin_file)
                observed_entries.append((rel, actual_hash))
                if actual_hash != expected_hash:
                    errors.append("CONNECTOR_PLUGIN_FILE_HASH_MISMATCH")
            payload = json.dumps(
                observed_entries,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
            if hashlib.sha256(payload).hexdigest() != plugin.get("tree_sha256"):
                errors.append("CONNECTOR_PLUGIN_TREE_HASH_MISMATCH")
    compose = routing.get("compose_mounts") or {}
    compose_path = Path(str(compose.get("compose_path") or ""))
    project_directory = Path(str(compose.get("project_directory") or ""))
    if (
        not compose_path.is_file()
        or not _inside(compose_path, project_directory)
        or not isinstance(compose.get("mounts"), list)
        or len(str(compose.get("compose_sha256") or "")) != 64
    ):
        errors.append("MISSING_RESOLVED_COMPOSE_MOUNT_RECEIPT")
    else:
        if _sha256_file(compose_path) != compose.get("compose_sha256"):
            errors.append("COMPOSE_FILE_HASH_MISMATCH")
        for mount in compose["mounts"]:
            if mount.get("kind") == "static_bind" and mount.get("mode") != "ro":
                errors.append("UNSCOPED_WRITABLE_STATIC_COMPOSE_MOUNT")
            if mount.get("kind") == "environment_bind":
                source = Path(str(mount.get("source_resolved") or ""))
                if not _inside(source, invocation_root):
                    errors.append("COMPOSE_ENV_BIND_OUTSIDE_INVOCATION_ROOT")
        for env_name, target in (
            ("METERPROOF_CONNECT_PLUGINS_DIR", "/kafka/connect/meterproof-plugins"),
            ("METERPROOF_FLINK_CHECKPOINTS_DIR", "/opt/meterproof/checkpoints"),
        ):
            candidates = [
                mount
                for mount in compose["mounts"]
                if mount.get("environment_variable") == env_name and mount.get("target") == target
            ]
            if not candidates:
                errors.append(f"MISSING_RESOLVED_COMPOSE_MOUNT:{env_name}")
            elif any(
                mount.get("source_resolved") != effective_paths.get(env_name)
                or mount.get("reparse_resolved") is not True
                for mount in candidates
            ):
                errors.append(f"COMPOSE_MOUNT_H16_BINDING_MISMATCH:{env_name}")

    if family in {"t06_manual_sql", "t07_manual_java"}:
        declared = set(map(str, route_execution.get("declared_population_keys") or []))
        observed = set(map(str, source_doc.get("population_keys") or []))
        manual_gold = source_doc.get("manual_gold_validation") or {}
        if not declared or declared != observed:
            errors.append("MANUAL_POPULATION_DOES_NOT_MATCH_LABEL_PROJECTION")
        if manual_gold.get("valid") is not True or manual_gold.get("row_count") != len(declared):
            errors.append("MANUAL_ORACLE_GOLD_RECONCILIATION_MISSING_OR_INCOMPLETE")

    if family in _MUTANT_FAMILIES:
        identity = route_execution.get("mutant_identity")
        required = (
            "catalogue_path",
            "catalogue_sha256",
            "name",
            "kind",
            "target",
            "entry_sha256",
            "parent_file_sha256",
            "patch_path",
            "patch_sha256",
        )
        if not isinstance(identity, dict) or any(not identity.get(key) for key in required):
            errors.append("MUTANT_CATALOGUE_PARENT_PATCH_BINDING_INCOMPLETE")

    if family in _DUPLICATE_FAMILIES:
        audit = route_execution.get("duplicate_delivery_audit") or []
        if not any(
            row.get("disposition") == "DUPLICATE_DELIVERY" and int(row.get("count", 0)) >= 1
            for row in audit
        ):
            errors.append("MISSING_DUPLICATE_DELIVERY_AUDIT")
    if family == "p44_t01":
        duplicate = route_execution.get("duplicate_transport") or {}
        if not duplicate.get("duplicate_event_id") or int(
            duplicate.get("observed_topic_records", 0)
        ) <= int(duplicate.get("original_topic_records", 0)):
            errors.append("MISSING_T01_DUPLICATE_TRANSPORT")

    if family == "p44_t04":
        watermark_path = Path(str(route_execution.get("t04_watermark_evidence_path") or ""))
        if not watermark_path.is_file() or not _inside(watermark_path, attempt_root):
            errors.append("MISSING_T04_WATERMARK_EVIDENCE")
        else:
            if _sha256_file(watermark_path) != route_execution.get("t04_watermark_evidence_sha256"):
                errors.append("T04_WATERMARK_EVIDENCE_HASH_MISMATCH")
            try:
                watermark = json.loads(watermark_path.read_text(encoding="utf-8"))
                if not watermark.get("within_five_second_frontier") or not watermark.get(
                    "beyond_observed_watermark"
                ):
                    errors.append("T04_FINITE_WATERMARK_ASSERTIONS_INCOMPLETE")
            except (OSError, json.JSONDecodeError, AttributeError):
                errors.append("INVALID_T04_WATERMARK_EVIDENCE")

    if family in _JAVA_FAMILIES:
        build = route_execution.get("java_build")
        if not isinstance(build, dict):
            errors.append("MISSING_OFFLINE_JAVA_BUILD")
        else:
            command = list(build.get("command") or [])
            network_index = command.index("--network") if "--network" in command else -1
            if (
                build.get("native_exit") != 0
                or build.get("stop_native_exit") != 0
                or build.get("resume_native_exit") != 0
                or build.get("network_disabled") is not True
                or build.get("package_downloads_disabled") is not True
                or "@sha256:" not in str(build.get("image") or "")
                or "--pull=never" not in command
                or "-o" not in command
                or network_index < 0
                or command[network_index + 1] != "none"
            ):
                errors.append("JAVA_BUILD_NOT_PROVEN_OFFLINE_AND_RESOURCE_BOUNDED")
            for key in ("build_log", "stop_log", "resume_log", "cache_seed_receipt"):
                path = Path(str(build.get(key) or ""))
                root = invocation_root if key == "cache_seed_receipt" else attempt_root
                if not path.is_file() or not _inside(path, root):
                    errors.append(f"MISSING_OR_OUT_OF_ROOT_JAVA_EVIDENCE:{key}")
            m2_dir = Path(str(build.get("m2_dir") or ""))
            if not _inside(m2_dir, invocation_root):
                errors.append("JAVA_MAVEN_CACHE_OUTSIDE_INVOCATION_ROOT")
            cache_receipt_path = Path(str(build.get("cache_seed_receipt") or ""))
            if cache_receipt_path.is_file():
                try:
                    cache_receipt = json.loads(cache_receipt_path.read_text(encoding="utf-8"))
                    if (
                        cache_receipt.get("destination") != str(m2_dir.resolve())
                        or cache_receipt.get("tree_sha256")
                        != build.get("cache_tree_sha256_at_seed")
                        or cache_receipt.get("offline_only") is not True
                    ):
                        errors.append("JAVA_MAVEN_CACHE_SEED_BINDING_MISMATCH")
                except (OSError, json.JSONDecodeError):
                    errors.append("INVALID_JAVA_MAVEN_CACHE_SEED_RECEIPT")
            if route_execution.get("java_jar_sha256") != active_jar_sha256:
                errors.append("JAVA_MUTANT_JAR_HASH_BINDING_MISMATCH")
            if active_jar_sha256 == healthy_jar_sha256:
                errors.append("JAVA_MUTANT_JAR_EQUALS_HEALTHY_JAR")
            java_jar = Path(str(build.get("jar_path") or ""))
            if not java_jar.is_file() or not _inside(java_jar, invocation_root):
                errors.append("JAVA_MUTANT_JAR_OUTSIDE_INVOCATION_ROOT")
            elif _sha256_file(java_jar) != route_execution.get("java_jar_sha256"):
                errors.append("JAVA_MUTANT_JAR_FILE_HASH_MISMATCH")
    elif route_execution.get("java_build") is not None:
        errors.append("UNDECLARED_JAVA_BUILD_ON_NON_JAVA_ROUTE")

    for key in ("b0_build_log", "b0_manifest", "b0_run_results"):
        value = route_execution.get(key)
        if not value or not _inside(Path(str(value)), invocation_root):
            errors.append(f"DBT_ARTIFACT_OUTSIDE_INVOCATION_ROOT:{key}")
        elif not Path(str(value)).is_file():
            errors.append(f"MISSING_DBT_ARTIFACT:{key}")

    return {"valid": not errors, "errors": errors}
