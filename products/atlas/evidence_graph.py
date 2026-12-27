"""Drill-down evidence capsule builder and integrity verifier (Atlas A1.3)."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator  # type: ignore[import-untyped]

from products.atlas.mart import (
    CANONICAL_REPORT_METRIC_KEYS,
    MartPayloadError,
    build_report_metrics,
)
from products.atlas.security import contains_secret_pattern

REDACTION_NOTE = "SANITIZED_ALLOWLIST_ONLY_NO_RAW_PAYLOAD"
_SCHEMA_RELPATH = Path("contracts") / "jsonschema" / "atlas_evidence_capsule.v1.schema.json"
_FORBIDDEN_RAW_KEYS = frozenset(
    {
        "prompt",
        "prompts",
        "completion",
        "completions",
        "api_key",
        "raw_payload",
        "raw_payloads",
        "invoice_line_raw",
        "source_receipts_raw",
        "system_prompt",
        "user_prompt",
        "messages",
    }
)
_SAFE_SOURCE_REF_RE = re.compile(r"^[^\x00-\x1f\x7f\r\n]{1,200}$")
_SCHEMA_CACHE: dict[str, Any] | None = None


class EvidenceIntegrityError(ValueError):
    """The evidence capsule failed schema, lineage, tenant, or raw-field checks."""


def _load_schema() -> dict[str, Any]:
    global _SCHEMA_CACHE
    if _SCHEMA_CACHE is None:
        repo_root = Path(__file__).resolve().parents[2]
        loaded = json.loads((repo_root / _SCHEMA_RELPATH).read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            raise EvidenceIntegrityError("evidence capsule schema is not a JSON object")
        _SCHEMA_CACHE = loaded
    return _SCHEMA_CACHE


def _validate_schema(capsule: Mapping[str, Any]) -> None:
    validator = Draft202012Validator(
        _load_schema(),
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )
    errors = sorted(
        validator.iter_errors(dict(capsule)),
        key=lambda error: list(error.absolute_path),
    )
    if errors:
        first = errors[0]
        path = "/".join(str(part) for part in first.absolute_path) or "<root>"
        raise EvidenceIntegrityError(
            f"evidence capsule schema violation at {path} ({first.validator})"
        )


def _find_forbidden_raw_keys(node: Any, path: str = "<root>") -> str | None:
    if isinstance(node, Mapping):
        for key, value in node.items():
            if isinstance(key, str) and key.lower() in _FORBIDDEN_RAW_KEYS:
                return f"{path}.{key}"
            found = _find_forbidden_raw_keys(value, f"{path}.{key}")
            if found is not None:
                return found
    elif isinstance(node, list):
        for index, value in enumerate(node):
            found = _find_forbidden_raw_keys(value, f"{path}[{index}]")
            if found is not None:
                return found
    return None


def _sanitized_source_refs(
    detail_payload: Mapping[str, Any], binding: Mapping[str, str]
) -> list[dict[str, Any]]:
    report = detail_payload.get("report")
    refs_raw = report.get("source_refs") if isinstance(report, Mapping) else None
    cleaned: list[str] = []
    seen: set[str] = set()
    if isinstance(refs_raw, list):
        for item in refs_raw:
            if not isinstance(item, str):
                continue
            if _SAFE_SOURCE_REF_RE.fullmatch(item) is None:
                continue
            if contains_secret_pattern(item) is not None:
                continue
            if item not in seen:
                seen.add(item)
                cleaned.append(item)
    if cleaned:
        return [
            {
                "source_ref": ref,
                "source_kind": "REPORT_SOURCE_REF",
                "source_manifest_sha256": binding["source_manifest_sha256"],
                "scope": binding["scope"],
            }
            for ref in cleaned
        ]
    manifest = binding["source_manifest_sha256"]
    return [
        {
            "source_ref": f"MANIFEST:{manifest[:16]}",
            "source_kind": "MANIFEST",
            "source_manifest_sha256": manifest,
        }
    ]


def build_evidence_capsule(
    detail_payload: Mapping[str, Any],
    coverage_payload: Mapping[str, Any] | None,
    *,
    tenant_id: str,
    current_report_version_id: str | None,
) -> dict[str, Any]:
    """Build a deterministic schema-valid atlas_evidence_capsule.v1 document."""
    metrics_doc = build_report_metrics(
        detail_payload,
        coverage_payload,
        tenant_id=tenant_id,
        current_report_version_id=current_report_version_id,
    )
    binding = metrics_doc["binding_key"]
    report_version_id = binding["report_version_id"]
    manifest = binding["source_manifest_sha256"]
    coverage_metric = metrics_doc["metrics"]["report.coverage_passed"]
    if coverage_metric["state"] != "KNOWN" or not isinstance(coverage_metric["value"], bool):
        raise MartPayloadError("coverage_passed is unknown; cannot build evidence capsule")
    coverage_passed = coverage_metric["value"]
    evidence_state = metrics_doc["evidence_state"]
    if not isinstance(evidence_state, str):
        evidence_state = "UNKNOWN"
    pointer_status = metrics_doc["pointer_status"]
    report_node_id = f"REPORT_VERSION:{report_version_id}"
    cut_node_id = f"COVERAGE_CUT:{report_version_id}"
    pointer_node_id = f"POINTER_LINEAGE:{report_version_id}"

    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    for key in CANONICAL_REPORT_METRIC_KEYS:
        kpi_node_id = f"KPI:{key}"
        nodes.append(
            {
                "node_id": kpi_node_id,
                "node_type": "KPI",
                "tenant_id": tenant_id,
                "metric_key": key,
            }
        )
        edges.append(
            {
                "from_node_id": kpi_node_id,
                "to_node_id": report_node_id,
                "relation": "KPI_TO_REPORT_VERSION",
            }
        )

    nodes.append(
        {
            "node_id": report_node_id,
            "node_type": "REPORT_VERSION",
            "tenant_id": tenant_id,
            "report_version_id": report_version_id,
            "source_manifest_sha256": manifest,
        }
    )
    nodes.append(
        {
            "node_id": cut_node_id,
            "node_type": "COVERAGE_CUT",
            "tenant_id": tenant_id,
            "source_manifest_sha256": manifest,
            "run_id": binding["run_id"],
            "evidence_state": evidence_state,
            "coverage_passed": coverage_passed,
        }
    )

    previous_version = detail_payload.get("previous_report_version_id")
    if not isinstance(previous_version, str) or not previous_version.strip():
        previous_version = None
    current_pointer_version = detail_payload.get("current_pointer_version")
    if (
        isinstance(current_pointer_version, bool)
        or not isinstance(current_pointer_version, int)
        or current_pointer_version < 0
    ):
        current_pointer_version = None
    nodes.append(
        {
            "node_id": pointer_node_id,
            "node_type": "POINTER_LINEAGE",
            "tenant_id": tenant_id,
            "previous_report_version_id": previous_version,
            "current_pointer_version": current_pointer_version,
            "pointer_status": pointer_status,
        }
    )
    edges.append(
        {
            "from_node_id": report_node_id,
            "to_node_id": cut_node_id,
            "relation": "REPORT_VERSION_TO_COVERAGE_CUT",
        }
    )
    edges.append(
        {
            "from_node_id": report_node_id,
            "to_node_id": pointer_node_id,
            "relation": "REPORT_VERSION_TO_POINTER_LINEAGE",
        }
    )

    source_refs = _sanitized_source_refs(detail_payload, binding)
    for index, ref in enumerate(source_refs):
        node_id = f"SOURCE_REF:{index}"
        nodes.append(
            {
                "node_id": node_id,
                "node_type": "SOURCE_REF",
                "tenant_id": tenant_id,
                "source_ref": ref["source_ref"],
                "source_kind": ref["source_kind"],
            }
        )
        edges.append(
            {
                "from_node_id": cut_node_id,
                "to_node_id": node_id,
                "relation": "COVERAGE_CUT_TO_SOURCE_REF",
            }
        )

    return {
        "schema_version": "atlas_evidence_capsule.v1",
        "binding_key": binding,
        "pointer_status": pointer_status,
        "evidence_state": evidence_state,
        "coverage_passed": coverage_passed,
        "previous_report_version_id": previous_version,
        "redaction_note": REDACTION_NOTE,
        "nodes": nodes,
        "edges": edges,
        "source_refs": source_refs,
    }


_EXPECTED_RELATIONS: dict[str, tuple[str, str]] = {
    "KPI_TO_REPORT_VERSION": ("KPI", "REPORT_VERSION"),
    "REPORT_VERSION_TO_COVERAGE_CUT": ("REPORT_VERSION", "COVERAGE_CUT"),
    "COVERAGE_CUT_TO_SOURCE_REF": ("COVERAGE_CUT", "SOURCE_REF"),
    "REPORT_VERSION_TO_POINTER_LINEAGE": ("REPORT_VERSION", "POINTER_LINEAGE"),
}


def verify_evidence_capsule_integrity(
    capsule: Mapping[str, Any], *, expected_tenant_id: str
) -> bool:
    """Fail closed on schema, tenant, graph reference, lineage, or raw-field violations."""
    if not isinstance(capsule, Mapping):
        raise EvidenceIntegrityError("evidence capsule must be a mapping")
    forbidden = _find_forbidden_raw_keys(capsule)
    if forbidden is not None:
        raise EvidenceIntegrityError(f"forbidden raw payload field present at {forbidden}")
    _validate_schema(capsule)

    binding = capsule["binding_key"]
    if binding["tenant_id"] != expected_tenant_id:
        raise EvidenceIntegrityError("evidence capsule binding tenant mismatch")

    nodes = capsule["nodes"]
    node_by_id: dict[str, Mapping[str, Any]] = {}
    for node in nodes:
        node_id = node["node_id"]
        if node_id in node_by_id:
            raise EvidenceIntegrityError(f"duplicate evidence node id {node_id}")
        if node["tenant_id"] != expected_tenant_id:
            raise EvidenceIntegrityError(f"evidence node {node_id} crosses tenant boundary")
        node_by_id[node_id] = node

    seen_edges: set[tuple[str, str, str]] = set()
    connected: set[str] = set()
    for edge in capsule["edges"]:
        from_id = edge["from_node_id"]
        to_id = edge["to_node_id"]
        relation = edge["relation"]
        if from_id not in node_by_id or to_id not in node_by_id:
            raise EvidenceIntegrityError(f"dangling evidence edge {from_id!r} -> {to_id!r}")
        edge_key = (from_id, to_id, relation)
        if edge_key in seen_edges:
            raise EvidenceIntegrityError(f"duplicate evidence edge {edge_key}")
        seen_edges.add(edge_key)
        expected_from, expected_to = _EXPECTED_RELATIONS[relation]
        if (
            node_by_id[from_id]["node_type"] != expected_from
            or node_by_id[to_id]["node_type"] != expected_to
        ):
            raise EvidenceIntegrityError(
                f"edge relation {relation} has invalid node types "
                f"{node_by_id[from_id]['node_type']} -> {node_by_id[to_id]['node_type']}"
            )
        connected.add(from_id)
        connected.add(to_id)

    dead = sorted(set(node_by_id) - connected)
    if dead:
        raise EvidenceIntegrityError(f"dead evidence node(s): {', '.join(dead)}")

    def nodes_of_type(node_type: str) -> list[Mapping[str, Any]]:
        return [node for node in nodes if node["node_type"] == node_type]

    report_nodes = nodes_of_type("REPORT_VERSION")
    cut_nodes = nodes_of_type("COVERAGE_CUT")
    pointer_nodes = nodes_of_type("POINTER_LINEAGE")
    if len(report_nodes) != 1 or len(cut_nodes) != 1 or len(pointer_nodes) != 1:
        raise EvidenceIntegrityError("capsule requires exactly one report/cut/pointer node")
    report_node = report_nodes[0]
    cut_node = cut_nodes[0]
    pointer_node = pointer_nodes[0]
    if (
        report_node.get("report_version_id") != binding["report_version_id"]
        or report_node.get("source_manifest_sha256") != binding["source_manifest_sha256"]
    ):
        raise EvidenceIntegrityError("report version node does not match binding key")
    if (
        cut_node.get("source_manifest_sha256") != binding["source_manifest_sha256"]
        or cut_node.get("run_id") != binding["run_id"]
        or cut_node.get("evidence_state") != capsule["evidence_state"]
        or cut_node.get("coverage_passed") != capsule["coverage_passed"]
    ):
        raise EvidenceIntegrityError("coverage cut node does not match capsule identity")
    if pointer_node.get("pointer_status") != capsule["pointer_status"]:
        raise EvidenceIntegrityError("pointer lineage node does not match pointer_status")
    if pointer_node.get("previous_report_version_id") != capsule.get("previous_report_version_id"):
        raise EvidenceIntegrityError("pointer lineage previous_report_version_id mismatch")
    if capsule.get("previous_report_version_id") == binding["report_version_id"]:
        raise EvidenceIntegrityError("pointer lineage cannot reference its own report version")

    for ref in capsule["source_refs"]:
        if (
            "source_manifest_sha256" in ref
            and ref["source_manifest_sha256"] != binding["source_manifest_sha256"]
        ):
            raise EvidenceIntegrityError("source_ref manifest does not match binding key")
        if "scope" in ref and ref["scope"] != binding["scope"]:
            raise EvidenceIntegrityError("source_ref scope does not match binding key")
        if contains_secret_pattern(str(ref.get("source_ref", ""))) is not None:
            raise EvidenceIntegrityError("source_ref contains secret-like pattern")

    kpi_nodes = nodes_of_type("KPI")
    kpi_keys = [node.get("metric_key") for node in kpi_nodes]
    if sorted(str(key) for key in kpi_keys) != sorted(CANONICAL_REPORT_METRIC_KEYS):
        raise EvidenceIntegrityError("KPI nodes must cover every canonical report metric key")

    capsule_refs = {(ref["source_ref"], ref["source_kind"]) for ref in capsule["source_refs"]}
    node_refs = {
        (node.get("source_ref"), node.get("source_kind")) for node in nodes_of_type("SOURCE_REF")
    }
    if node_refs != capsule_refs:
        raise EvidenceIntegrityError("source ref nodes do not match sanitized source_refs")
    for node in nodes_of_type("SOURCE_REF"):
        source_ref = node.get("source_ref")
        if isinstance(source_ref, str) and contains_secret_pattern(source_ref) is not None:
            raise EvidenceIntegrityError("source_ref contains secret-like pattern")
    return True
