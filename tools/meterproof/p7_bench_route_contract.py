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
    effective_paths = routing.get("effective_write_paths") or {}
    if (
        not routing.get("cut_ledger_path")
        or not routing.get("connector")
        or not routing.get("slot")
    ):
        errors.append("MISSING_EFFECTIVE_LEDGER_CONNECTOR_OR_SLOT")
    for name, raw_path in effective_paths.items():
        if not _inside(Path(str(raw_path)), invocation_root):
            errors.append(f"EFFECTIVE_WRITE_PATH_OUTSIDE_INVOCATION:{name}")
    if routing.get("cut_ledger_path") and not _inside(
        Path(str(routing["cut_ledger_path"])), invocation_root
    ):
        errors.append("CUT_LEDGER_OUTSIDE_INVOCATION_ROOT")
    compose = routing.get("compose_mounts") or {}
    if (
        not compose.get("compose_path")
        or not compose.get("project_directory")
        or not isinstance(compose.get("mounts"), list)
        or len(str(compose.get("compose_sha256") or "")) != 64
    ):
        errors.append("MISSING_RESOLVED_COMPOSE_MOUNT_RECEIPT")
    else:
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
    elif route_execution.get("java_build") is not None:
        errors.append("UNDECLARED_JAVA_BUILD_ON_NON_JAVA_ROUTE")

    return {"valid": not errors, "errors": errors}
