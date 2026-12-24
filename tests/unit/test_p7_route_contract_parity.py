"""Static parity controls between route declarations, evidence collector and contract."""

from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Any

from tools.meterproof import p7_bench_route_contract as contract
from tools.meterproof import p7_bench_route_evidence as evidence
from tools.meterproof import p7_bench_routes as routes

ROOT = Path(__file__).resolve().parents[2]
DECLARED_FAMILIES = {
    "p7",
    "p7_sql_mutant",
    "p7_java_mutant",
    "p7_not_comparable",
    "p44_t01",
    "p44_t04",
    "t02",
    "t06_manual_sql",
    "t07_manual_java",
    "mp004_v0",
    "mp004_timeout",
    "mp004_v0_mutant",
}


def _source(module_name: str) -> str:
    return (ROOT / "tools" / "meterproof" / module_name).read_text(encoding="utf-8")


def _primary_cases() -> list[dict[str, Any]]:
    manifest = json.loads((ROOT / "docs/benchmark/labels.v2.json").read_text(encoding="utf-8"))
    return [
        case
        for case in manifest["cases"]
        if case.get("primary_cohort_eligible") and case.get("independent_accuracy_unit")
    ]


def _is_route_family_reference(node: ast.AST) -> bool:
    if isinstance(node, ast.Name):
        return node.id == "family"
    return (
        isinstance(node, ast.Subscript)
        and isinstance(node.value, ast.Name)
        and node.value.id == "route"
        and isinstance(node.slice, ast.Constant)
        and node.slice.value == "family"
    )


def _evidence_duplicate_family_names(evidence_source: str) -> set[str]:
    tree = ast.parse(evidence_source)
    found: list[set[str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Compare) or len(node.ops) != 1:
            continue
        if not isinstance(node.ops[0], ast.In):
            continue
        left, right = node.left, node.comparators[0]
        if _is_route_family_reference(left):
            target = right
        elif _is_route_family_reference(right):
            target = left
        else:
            continue
        if isinstance(target, ast.Set):
            families = {
                str(element.value)
                for element in target.elts
                if isinstance(element, ast.Constant) and isinstance(element.value, str)
            }
            if "mp004_v0" in families:
                found.append(families)
        elif isinstance(target, ast.Name) and target.id == "DUPLICATE_DELIVERY_FAMILIES":
            declaration = getattr(evidence, target.id, None)
            if isinstance(declaration, (set, frozenset)):
                found.append({str(item) for item in declaration})
    assert len(found) == 1, f"expected one collector family declaration, got {found}"
    return found[0]


def _route_execution_produced_keys(evidence_source: str) -> set[str]:
    tree = ast.parse(evidence_source)
    keys: set[str] = set()
    found = False
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Dict):
            continue
        if not any(
            isinstance(target, ast.Name) and target.id == "route_execution"
            for target in node.targets
        ):
            continue
        found = True
        keys.update(
            str(key.value)
            for key in node.value.keys
            if isinstance(key, ast.Constant) and isinstance(key.value, str)
        )
    assert found, "route_execution evidence dict was not found in the collector"
    return keys


def _loop_uses_route_execution_get(node: ast.For, target_name: str) -> bool:
    for statement in node.body:
        for child in ast.walk(statement):
            if not isinstance(child, ast.Call) or not isinstance(child.func, ast.Attribute):
                continue
            if child.func.attr != "get" or not isinstance(child.func.value, ast.Name):
                continue
            if child.func.value.id != "route_execution" or not child.args:
                continue
            argument = child.args[0]
            if isinstance(argument, ast.Name) and argument.id == target_name:
                return True
    return False


def _contract_required_route_execution_keys(contract_source: str) -> set[str]:
    tree = ast.parse(contract_source)
    required: set[str] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "get"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "route_execution"
            and node.args
        ):
            argument = node.args[0]
            if isinstance(argument, ast.Constant) and isinstance(argument.value, str):
                required.add(argument.value)
        if isinstance(node, ast.For) and isinstance(node.target, ast.Name):
            if not _loop_uses_route_execution_get(node, node.target.id):
                continue
            if isinstance(node.iter, (ast.Tuple, ast.List, ast.Set)):
                for element in node.iter.elts:
                    if isinstance(element, ast.Constant) and isinstance(element.value, str):
                        required.add(element.value)
    return required


def _missing_required_artifacts(contract_source: str, evidence_source: str) -> set[str]:
    return _contract_required_route_execution_keys(
        contract_source
    ) - _route_execution_produced_keys(evidence_source)


def test_mp004_v0_mutant_is_declared_as_duplicate_delivery_route() -> None:
    manifest = json.loads((ROOT / "docs/benchmark/labels.v2.json").read_text(encoding="utf-8"))
    case = next(entry for entry in manifest["cases"] if entry["case_id"] == "mp004-scope-a-mutant")
    route = routes.resolve_case_route(case)
    assert route is not None
    assert route["family"] == "mp004_v0_mutant"
    assert route["duplicate_delivery"] is True


def test_collector_and_contract_share_duplicate_delivery_families() -> None:
    contract_families = contract.DUPLICATE_DELIVERY_FAMILIES
    collector_families = _evidence_duplicate_family_names(_source("p7_bench_route_evidence.py"))
    assert contract_families == {"p44_t01", "mp004_v0", "mp004_v0_mutant"}
    assert "mp004_v0_mutant" in collector_families
    assert collector_families == contract_families


def test_family_lists_have_one_shared_source_of_truth() -> None:
    assert routes.DUPLICATE_DELIVERY_FAMILIES == {
        "p44_t01",
        "mp004_v0",
        "mp004_v0_mutant",
    }
    assert contract.DUPLICATE_DELIVERY_FAMILIES is routes.DUPLICATE_DELIVERY_FAMILIES
    assert evidence.DUPLICATE_DELIVERY_FAMILIES is routes.DUPLICATE_DELIVERY_FAMILIES
    assert contract.MUTANT_FAMILIES is routes.MUTANT_FAMILIES
    assert contract.JAVA_FAMILIES is routes.JAVA_FAMILIES
    assert contract.MANUAL_FAMILIES is routes.MANUAL_FAMILIES


def test_every_declared_route_family_declares_consistent_family_flags() -> None:
    by_family: dict[str, dict[str, Any]] = {}
    for case in _primary_cases():
        route = routes.resolve_case_route(case)
        assert route is not None
        by_family.setdefault(route["family"], route)
    assert set(by_family) == DECLARED_FAMILIES
    for family, route in by_family.items():
        assert bool(route["mutant_name"]) == (family in routes.MUTANT_FAMILIES), family
        assert route["duplicate_delivery"] == (family in routes.DUPLICATE_DELIVERY_FAMILIES), family
        assert route["requires_t04_watermark_evidence"] == (
            family in routes.T04_WATERMARK_FAMILIES
        ), family
        assert (route["manual_price"] is not None) == (family in routes.MANUAL_FAMILIES), family
    assert routes.ROUTE_FAMILIES == DECLARED_FAMILIES
    assert routes.MUTANT_FAMILIES <= routes.ROUTE_FAMILIES
    assert routes.JAVA_FAMILIES <= routes.ROUTE_FAMILIES
    assert routes.MANUAL_FAMILIES <= routes.ROUTE_FAMILIES
    assert routes.DUPLICATE_DELIVERY_FAMILIES <= routes.ROUTE_FAMILIES
    assert routes.T04_WATERMARK_FAMILIES <= routes.ROUTE_FAMILIES
    assert routes.T01_DUPLICATE_TRANSPORT_FAMILIES <= routes.ROUTE_FAMILIES


def test_contract_required_execution_evidence_is_produced_by_collector_for_all_families() -> None:
    contract_source = _source("p7_bench_route_contract.py")
    evidence_source = _source("p7_bench_route_evidence.py")
    required = _contract_required_route_execution_keys(contract_source)
    produced = _route_execution_produced_keys(evidence_source)
    assert {
        "source_preparation_receipt",
        "source_preparation_sha256",
        "invocation_root",
        "source_case_dir",
        "stream_input_dir",
        "attempt_dir",
        "b0_build_log",
        "b0_manifest",
        "b0_run_results",
        "mutant_identity",
        "duplicate_delivery_audit",
        "duplicate_transport",
        "t04_watermark_evidence_path",
        "t04_watermark_evidence_sha256",
        "java_build",
        "java_jar_sha256",
    } <= required
    missing = required - produced
    assert missing == set()


def test_negative_control_omitted_required_artifact_fails_parity() -> None:
    contract_source = _source("p7_bench_route_contract.py")
    evidence_source = _source("p7_bench_route_evidence.py")

    class DropExecutionKey(ast.NodeTransformer):
        def visit_Assign(self, node: ast.Assign) -> ast.AST:
            self.generic_visit(node)
            if not isinstance(node.value, ast.Dict):
                return node
            if not any(
                isinstance(target, ast.Name) and target.id == "route_execution"
                for target in node.targets
            ):
                return node
            pairs = [
                (key, value)
                for key, value in zip(node.value.keys, node.value.values, strict=True)
                if not (isinstance(key, ast.Constant) and key.value == "duplicate_delivery_audit")
            ]
            node.value = ast.Dict(
                keys=[key for key, _ in pairs], values=[value for _, value in pairs]
            )
            return node

    mutated_tree = DropExecutionKey().visit(ast.parse(evidence_source))
    ast.fix_missing_locations(mutated_tree)
    missing = _missing_required_artifacts(contract_source, ast.unparse(mutated_tree))
    assert "duplicate_delivery_audit" in missing
