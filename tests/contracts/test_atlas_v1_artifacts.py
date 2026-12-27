"""Contract schema, negative and mutation tests for Atlas A1/A2 v1 artifacts.

Covers the additive `atlas_report_metrics.v1` and `atlas_evidence_capsule.v1`
Draft 2020-12 schemas under contracts/jsonschema/.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator  # type: ignore[import-untyped]

ROOT = Path(__file__).resolve().parents[2]
SCHEMAS = ROOT / "contracts" / "jsonschema"
FIXTURES = ROOT / "tests" / "fixtures" / "contracts" / "atlas_v1"

SHA_A = "a" * 64
SHA_B = "b" * 64
SHA_C = "c" * 64

CANONICAL_METRIC_KEYS = (
    "report.business_verdict",
    "report.comparison_status",
    "report.coverage_passed",
    "report.known_provider_spend_usd",
    "report.customer_charge_usd",
    "report.invoice_amount_usd",
    "report.spend_vs_invoice_discrepancy_usd",
    "report.coverage.unresolved_count",
    "report.coverage.exclusion_count",
    "report.coverage.receipt_count",
    "report.billable_units",
    "report.usage.request_intents",
    "report.usage.provider_attempts",
    "report.retry_rate",
    "report.unknown_rate",
    "report.unknown_count",
    "report.confirmed_provider_spend_breakdown",
    "report.unlinked_spend_usd",
)
NOT_PROJECTED_KEYS = (
    "report.billable_units",
    "report.usage.request_intents",
    "report.usage.provider_attempts",
    "report.retry_rate",
    "report.unknown_rate",
    "report.unknown_count",
    "report.confirmed_provider_spend_breakdown",
    "report.unlinked_spend_usd",
)
UNKNOWN_REASONS = (
    "NO_EVIDENCE",
    "NOT_IN_REPORT_VERSION",
    "NOT_COMPARABLE",
    "UNRESOLVED_ATTRIBUTION",
    "INCOMPLETE_COVERAGE",
    "INVOICE_ABSENT",
    "SOURCE_NOT_PROJECTED_IN_V1",
    "TOOL_ERROR",
)


def _load(path: Path) -> dict[str, Any]:
    loaded = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def schema_for(name: str) -> dict[str, Any]:
    return _load(SCHEMAS / name)


def validator_for(name: str) -> Draft202012Validator:
    return Draft202012Validator(
        schema_for(name),
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )


def errors_for(name: str, candidate: dict[str, Any]) -> list[Any]:
    return list(validator_for(name).iter_errors(candidate))


def assert_error_at_path(
    name: str,
    candidate: dict[str, Any],
    path: list[str | int],
    keyword: str | None = None,
) -> None:
    errors = errors_for(name, candidate)
    assert errors, f"expected rejection at {path}"
    matches = [
        error
        for error in errors
        if list(error.absolute_path) == path and (keyword is None or error.validator == keyword)
    ]
    assert matches, [
        (list(error.absolute_path), error.validator, error.message) for error in errors
    ]


def _metric_known(value: Any, unit: str) -> dict[str, Any]:
    return {"value": value, "state": "KNOWN", "unit": unit, "unknown_reason": None}


def _metric_unknown(unit: str, reason: str) -> dict[str, Any]:
    return {"value": None, "state": "UNKNOWN", "unit": unit, "unknown_reason": reason}


def valid_metrics_document() -> dict[str, Any]:
    metrics = {
        "report.business_verdict": _metric_known("VERIFIED", "ENUM"),
        "report.comparison_status": _metric_known("EQUAL", "ENUM"),
        "report.coverage_passed": _metric_known(True, "BOOL"),
        "report.known_provider_spend_usd": _metric_known("0.021000000000", "USD"),
        "report.customer_charge_usd": _metric_known("0.05", "USD"),
        "report.invoice_amount_usd": _metric_known("0.080000000000", "USD"),
        "report.spend_vs_invoice_discrepancy_usd": _metric_known("0.059000000000", "USD"),
        "report.coverage.unresolved_count": _metric_known(0, "COUNT"),
        "report.coverage.exclusion_count": _metric_known(0, "COUNT"),
        "report.coverage.receipt_count": _metric_known(3, "COUNT"),
    }
    for key in NOT_PROJECTED_KEYS:
        unit = {
            "report.retry_rate": "RATIO",
            "report.unknown_rate": "RATIO",
            "report.billable_units": "COUNT",
            "report.usage.request_intents": "COUNT",
            "report.usage.provider_attempts": "COUNT",
            "report.unknown_count": "COUNT",
            "report.confirmed_provider_spend_breakdown": "USD",
            "report.unlinked_spend_usd": "USD",
        }[key]
        metrics[key] = _metric_unknown(unit, "SOURCE_NOT_PROJECTED_IN_V1")
    return {
        "schema_version": "atlas_report_metrics.v1",
        "binding_key": {
            "tenant_id": "tenant-synthetic-a",
            "report_version_id": "ver-2026-11-001",
            "source_manifest_sha256": SHA_A,
            "run_id": "run-2026-11-001",
            "scope": "synthetic-scope",
            "billing_period_id": "2026-11-01_UTC",
            "origin": "SYNTHETIC",
        },
        "pointer_status": "CURRENT",
        "stale_warning": False,
        "published_eligible": True,
        "evidence_state": "COMPLETE",
        "metrics": metrics,
    }


def valid_metrics_invoice_absent() -> dict[str, Any]:
    candidate = copy.deepcopy(valid_metrics_document())
    candidate["metrics"]["report.invoice_amount_usd"] = _metric_unknown("USD", "INVOICE_ABSENT")
    candidate["metrics"]["report.spend_vs_invoice_discrepancy_usd"] = _metric_unknown(
        "USD", "INVOICE_ABSENT"
    )
    return candidate


def valid_metrics_stale() -> dict[str, Any]:
    candidate = copy.deepcopy(valid_metrics_document())
    candidate["pointer_status"] = "NOT_CURRENT_VERSION"
    candidate["stale_warning"] = True
    return candidate


def valid_evidence_capsule() -> dict[str, Any]:
    binding_key = valid_metrics_document()["binding_key"]
    tenant_id = binding_key["tenant_id"]
    report_version_id = binding_key["report_version_id"]
    manifest = binding_key["source_manifest_sha256"]
    run_id = binding_key["run_id"]
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    report_node_id = f"REPORT_VERSION:{report_version_id}"
    cut_node_id = f"COVERAGE_CUT:{report_version_id}"
    pointer_node_id = f"POINTER_LINEAGE:{report_version_id}"
    for key in CANONICAL_METRIC_KEYS:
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
            "run_id": run_id,
            "evidence_state": "COMPLETE",
            "coverage_passed": True,
        }
    )
    nodes.append(
        {
            "node_id": pointer_node_id,
            "node_type": "POINTER_LINEAGE",
            "tenant_id": tenant_id,
            "previous_report_version_id": None,
            "current_pointer_version": 1,
            "pointer_status": "CURRENT",
        }
    )
    refs = [
        {
            "source_ref": SHA_B,
            "source_kind": "REPORT_SOURCE_REF",
            "source_manifest_sha256": manifest,
            "scope": binding_key["scope"],
        },
        {
            "source_ref": f"MANIFEST:{manifest[:16]}",
            "source_kind": "MANIFEST",
            "source_manifest_sha256": manifest,
        },
    ]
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
    for index, ref in enumerate(refs):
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
        "binding_key": copy.deepcopy(binding_key),
        "pointer_status": "CURRENT",
        "evidence_state": "COMPLETE",
        "coverage_passed": True,
        "previous_report_version_id": None,
        "redaction_note": "SANITIZED_ALLOWLIST_ONLY_NO_RAW_PAYLOAD",
        "nodes": nodes,
        "edges": edges,
        "source_refs": refs,
    }


def _object_schema_paths(
    node: object, path: tuple[str, ...] = ()
) -> list[tuple[str, dict[str, Any]]]:
    found: list[tuple[str, dict[str, Any]]] = []
    if isinstance(node, dict):
        if node.get("type") == "object":
            found.append(("/".join(path), node))
        for key, value in node.items():
            found.extend(_object_schema_paths(value, (*path, str(key))))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            found.extend(_object_schema_paths(value, (*path, str(index))))
    return found


def _conditional_titles(node: object) -> list[str]:
    titles: list[str] = []
    if isinstance(node, dict):
        if "if" in node and "then" in node:
            title = node.get("title")
            assert isinstance(title, str), "every conditional rule needs a title"
            titles.append(title)
        for value in node.values():
            titles.extend(_conditional_titles(value))
    elif isinstance(node, list):
        for value in node:
            titles.extend(_conditional_titles(value))
    return titles


def _remove_conditional_rule(node: Any, title: str) -> int:
    removed = 0
    if isinstance(node, dict):
        all_of = node.get("allOf")
        if isinstance(all_of, list):
            remaining = [
                item
                for item in all_of
                if not (isinstance(item, dict) and item.get("title") == title)
            ]
            removed += len(all_of) - len(remaining)
            if remaining:
                node["allOf"] = remaining
            else:
                del node["allOf"]
        for value in node.values():
            removed += _remove_conditional_rule(value, title)
    elif isinstance(node, list):
        for value in node:
            removed += _remove_conditional_rule(value, title)
    return removed


def test_new_schemas_are_valid_draft_2020_12_with_expected_ids() -> None:
    expected = {
        "atlas_report_metrics.v1.schema.json": (
            "https://meterproof.local/contracts/jsonschema/atlas_report_metrics.v1.schema.json"
        ),
        "atlas_evidence_capsule.v1.schema.json": (
            "https://meterproof.local/contracts/jsonschema/atlas_evidence_capsule.v1.schema.json"
        ),
    }
    for name, schema_id in expected.items():
        loaded = schema_for(name)
        Draft202012Validator.check_schema(loaded)
        assert loaded["$schema"] == "https://json-schema.org/draft/2020-12/schema"
        assert loaded["$id"] == schema_id, name
        assert loaded["type"] == "object"
        assert loaded["additionalProperties"] is False


@pytest.mark.parametrize(
    "name",
    ["atlas_report_metrics.v1.schema.json", "atlas_evidence_capsule.v1.schema.json"],
)
def test_every_object_schema_forbids_additional_properties(name: str) -> None:
    paths = _object_schema_paths(schema_for(name))
    assert paths
    for path, node in paths:
        assert node.get("additionalProperties") is False, f"{name}:{path}"


def test_report_metrics_schema_requires_exact_eighteen_canonical_keys() -> None:
    loaded = schema_for("atlas_report_metrics.v1.schema.json")
    metrics_schema = loaded["properties"]["metrics"]
    assert metrics_schema["type"] == "object"
    assert metrics_schema["additionalProperties"] is False
    required = metrics_schema["required"]
    assert len(required) == 18
    assert set(required) == set(CANONICAL_METRIC_KEYS)
    assert "patternProperties" not in metrics_schema
    assert set(metrics_schema["properties"]) == set(CANONICAL_METRIC_KEYS)
    for key in NOT_PROJECTED_KEYS:
        assert key in required


def test_report_metrics_schema_binds_seven_field_binding_key_and_pointer_enums() -> None:
    loaded = schema_for("atlas_report_metrics.v1.schema.json")
    binding = loaded["$defs"]["binding_key"]
    assert binding["required"] == [
        "tenant_id",
        "report_version_id",
        "source_manifest_sha256",
        "run_id",
        "scope",
        "billing_period_id",
        "origin",
    ]
    assert loaded["properties"]["pointer_status"]["enum"] == [
        "CURRENT",
        "NOT_CURRENT_VERSION",
        "UNKNOWN_POINTER_STATUS",
    ]
    assert loaded["properties"]["stale_warning"]["type"] == "boolean"
    assert loaded["properties"]["published_eligible"] == {"type": "boolean"}
    assert loaded["properties"]["evidence_state"]["enum"] == [
        "COMPLETE",
        "INCOMPLETE",
        "UNDETERMINED",
        "PENDING",
        None,
    ]


def test_evidence_capsule_schema_has_required_identity_and_redaction_fields() -> None:
    loaded = schema_for("atlas_evidence_capsule.v1.schema.json")
    assert loaded["properties"]["schema_version"] == {"const": "atlas_evidence_capsule.v1"}
    assert set(loaded["required"]) >= {
        "schema_version",
        "binding_key",
        "pointer_status",
        "evidence_state",
        "coverage_passed",
        "redaction_note",
        "nodes",
        "edges",
        "source_refs",
    }
    assert loaded["properties"]["redaction_note"] == {
        "const": "SANITIZED_ALLOWLIST_ONLY_NO_RAW_PAYLOAD"
    }
    node_types = set(loaded["$defs"]["node"]["properties"]["node_type"]["enum"])
    assert node_types == {
        "KPI",
        "REPORT_VERSION",
        "COVERAGE_CUT",
        "SOURCE_REF",
        "POINTER_LINEAGE",
    }
    ref_props = set(loaded["$defs"]["source_ref"]["properties"])
    assert ref_props == {
        "source_ref",
        "source_kind",
        "source_manifest_sha256",
        "scope",
        "observed_at",
    }


def test_all_valid_fixture_files_exist_and_validate() -> None:
    expected = {
        "valid_report_metrics_complete.json",
        "valid_report_metrics_invoice_absent.json",
        "valid_report_metrics_stale.json",
        "valid_evidence_capsule.json",
    }
    present = {path.name for path in FIXTURES.glob("valid_*.json")}
    assert expected.issubset(present)
    for path in sorted(FIXTURES.glob("valid_*.json")):
        schema_name = (
            "atlas_evidence_capsule.v1.schema.json"
            if "capsule" in path.name
            else "atlas_report_metrics.v1.schema.json"
        )
        assert errors_for(schema_name, _load(path)) == [], path.name


def test_in_memory_valid_controls_validate() -> None:
    assert errors_for("atlas_report_metrics.v1.schema.json", valid_metrics_document()) == []
    assert errors_for("atlas_report_metrics.v1.schema.json", valid_metrics_invoice_absent()) == []
    assert errors_for("atlas_report_metrics.v1.schema.json", valid_metrics_stale()) == []
    assert errors_for("atlas_evidence_capsule.v1.schema.json", valid_evidence_capsule()) == []


def test_metrics_unknown_never_zero_and_known_requires_value() -> None:
    name = "atlas_report_metrics.v1.schema.json"

    zero_invoice = valid_metrics_invoice_absent()
    zero_invoice["metrics"]["report.invoice_amount_usd"]["value"] = "0.000000000000"
    assert errors_for(name, zero_invoice)

    missing_reason = valid_metrics_invoice_absent()
    missing_reason["metrics"]["report.invoice_amount_usd"]["unknown_reason"] = None
    assert errors_for(name, missing_reason)

    known_with_reason = valid_metrics_document()
    known_with_reason["metrics"]["report.customer_charge_usd"]["unknown_reason"] = "NO_EVIDENCE"
    assert errors_for(name, known_with_reason)

    known_null = valid_metrics_document()
    known_null["metrics"]["report.customer_charge_usd"]["value"] = None
    assert errors_for(name, known_null)

    for reason in UNKNOWN_REASONS:
        candidate = valid_metrics_invoice_absent()
        candidate["metrics"]["report.invoice_amount_usd"]["unknown_reason"] = reason
        assert errors_for(name, candidate) == [], reason

    bad_reason = valid_metrics_invoice_absent()
    bad_reason["metrics"]["report.invoice_amount_usd"]["unknown_reason"] = "MADE_UP"
    assert errors_for(name, bad_reason)


def test_metrics_unit_value_typing_and_not_projected_lock() -> None:
    name = "atlas_report_metrics.v1.schema.json"

    wrong_usd_type = valid_metrics_document()
    wrong_usd_type["metrics"]["report.customer_charge_usd"]["value"] = 0.05
    assert errors_for(name, wrong_usd_type)

    wrong_usd_pattern = valid_metrics_document()
    wrong_usd_pattern["metrics"]["report.customer_charge_usd"]["value"] = "1e-2"
    assert errors_for(name, wrong_usd_pattern)

    wrong_count = valid_metrics_document()
    wrong_count["metrics"]["report.coverage.receipt_count"]["value"] = -1
    assert errors_for(name, wrong_count)

    wrong_bool = valid_metrics_document()
    wrong_bool["metrics"]["report.coverage_passed"]["value"] = "true"
    assert errors_for(name, wrong_bool)

    wrong_enum = valid_metrics_document()
    wrong_enum["metrics"]["report.business_verdict"]["value"] = ""
    assert errors_for(name, wrong_enum)

    for key in NOT_PROJECTED_KEYS:
        claimed = valid_metrics_document()
        claimed["metrics"][key] = _metric_known("0", "USD")
        assert errors_for(name, claimed), key
        wrong_reason = valid_metrics_document()
        wrong_reason["metrics"][key]["unknown_reason"] = "NO_EVIDENCE"
        assert errors_for(name, wrong_reason), key

    wrong_unit = valid_metrics_document()
    wrong_unit["metrics"]["report.customer_charge_usd"]["unit"] = "COUNT"
    assert errors_for(name, wrong_unit)

    extra_metric = valid_metrics_document()
    extra_metric["metrics"]["report.made_up"] = _metric_known("1", "COUNT")
    assert errors_for(name, extra_metric)

    missing_metric = valid_metrics_document()
    del missing_metric["metrics"]["report.unlinked_spend_usd"]
    assert errors_for(name, missing_metric)


def test_metrics_binding_pointer_and_extra_property_negative_controls() -> None:
    name = "atlas_report_metrics.v1.schema.json"
    candidate = valid_metrics_document()
    for field in (
        "tenant_id",
        "report_version_id",
        "source_manifest_sha256",
        "run_id",
        "scope",
        "billing_period_id",
        "origin",
    ):
        missing = copy.deepcopy(candidate)
        del missing["binding_key"][field]
        assert errors_for(name, missing), field
        blank = copy.deepcopy(candidate)
        blank["binding_key"][field] = "   "
        assert errors_for(name, blank), field

    bad_sha = copy.deepcopy(candidate)
    bad_sha["binding_key"]["source_manifest_sha256"] = "A" * 64
    assert errors_for(name, bad_sha)

    bad_origin = copy.deepcopy(candidate)
    bad_origin["binding_key"]["origin"] = "PENDING"
    assert errors_for(name, bad_origin)
    for origin in ("PRODUCTION", "PILOT", "SANDBOX", "SYNTHETIC"):
        accepted = copy.deepcopy(candidate)
        accepted["binding_key"]["origin"] = origin
        assert errors_for(name, accepted) == [], origin

    stale_not_flagged = valid_metrics_stale()
    stale_not_flagged["stale_warning"] = False
    assert errors_for(name, stale_not_flagged)

    unknown_pointer = copy.deepcopy(candidate)
    unknown_pointer["pointer_status"] = "UNKNOWN_POINTER_STATUS"
    unknown_pointer["stale_warning"] = True
    assert errors_for(name, unknown_pointer) == []

    unpublished = copy.deepcopy(candidate)
    unpublished["published_eligible"] = False
    assert errors_for(name, unpublished)

    extra_top = copy.deepcopy(candidate)
    extra_top["raw_payload"] = {"secret": "x"}
    assert errors_for(name, extra_top)

    extra_metric_prop = copy.deepcopy(candidate)
    extra_metric_prop["metrics"]["report.customer_charge_usd"]["guess"] = "0.05"
    assert errors_for(name, extra_metric_prop)

    bad_state = copy.deepcopy(candidate)
    bad_state["evidence_state"] = "COMPLETE_ENOUGH"
    assert errors_for(name, bad_state)


def test_evidence_capsule_negative_raw_fields_and_tenant_refs_are_rejected() -> None:
    name = "atlas_evidence_capsule.v1.schema.json"
    base = valid_evidence_capsule()

    for raw_field in ("prompt", "completion", "api_key", "raw_payload", "invoice_line_raw"):
        injected = copy.deepcopy(base)
        injected["source_refs"][0][raw_field] = "sensitive-value"
        assert errors_for(name, injected), raw_field

        injected_node = copy.deepcopy(base)
        injected_node["nodes"][0][raw_field] = "sensitive-value"
        assert errors_for(name, injected_node), raw_field

        injected_top = copy.deepcopy(base)
        injected_top[raw_field] = "sensitive-value"
        assert errors_for(name, injected_top), raw_field

    wrong_note = copy.deepcopy(base)
    wrong_note["redaction_note"] = "raw payloads included"
    assert errors_for(name, wrong_note)

    blank_node_tenant = copy.deepcopy(base)
    blank_node_tenant["nodes"][0]["tenant_id"] = "   "
    assert errors_for(name, blank_node_tenant)

    bad_relation = copy.deepcopy(base)
    bad_relation["edges"][0]["relation"] = "FREEFORM_LINK"
    assert errors_for(name, bad_relation)

    missing_kpi_key = copy.deepcopy(base)
    kpi_node = next(node for node in missing_kpi_key["nodes"] if node["node_type"] == "KPI")
    del kpi_node["metric_key"]
    assert errors_for(name, missing_kpi_key)

    missing_cut_field = copy.deepcopy(base)
    cut_node = next(
        node for node in missing_cut_field["nodes"] if node["node_type"] == "COVERAGE_CUT"
    )
    del cut_node["run_id"]
    assert errors_for(name, missing_cut_field)

    for bad_sha in ("A" * 64, "z" * 64, "a" * 63):
        bad_binding = copy.deepcopy(base)
        bad_binding["binding_key"]["source_manifest_sha256"] = bad_sha
        assert errors_for(name, bad_binding)

    bad_pointer = copy.deepcopy(base)
    bad_pointer["pointer_status"] = "CURRENTISH"
    assert errors_for(name, bad_pointer)


@pytest.mark.parametrize(
    ("schema_name", "document_factory"),
    [
        ("atlas_report_metrics.v1.schema.json", valid_metrics_document),
        ("atlas_evidence_capsule.v1.schema.json", valid_evidence_capsule),
    ],
)
def test_every_conditional_rule_has_a_single_rule_killing_mutation(
    schema_name: str, document_factory: Any
) -> None:
    titles = _conditional_titles(schema_for(schema_name))
    assert len(titles) == len(set(titles)), titles
    assert len(titles) >= 5
    candidates = {
        "unknown-metric-requires-null-value-and-reason": _unknown_metric_mutant,
        "known-metric-requires-value-and-null-unknown-reason": _known_metric_mutant,
        "known-usd-metric-value-is-decimal-string": _usd_metric_mutant,
        "known-count-metric-value-is-non-negative-integer": _count_metric_mutant,
        "known-bool-metric-value-is-boolean": _bool_metric_mutant,
        "known-enum-metric-value-is-non-blank-string": _enum_metric_mutant,
        "non-current-pointer-requires-stale-warning": _stale_pointer_mutant,
        "kpi-node-requires-metric-key": _kpi_node_mutant,
        "report-version-node-requires-identity": _report_node_mutant,
        "coverage-cut-node-requires-lineage-fields": _cut_node_mutant,
        "source-ref-node-requires-source-ref": _source_ref_node_mutant,
        "pointer-lineage-node-requires-pointer-fields": _pointer_node_mutant,
        "verified-verdict-requires-complete-equal-passed-coverage": _verified_verdict_mutant,
        "unknown-invoice-requires-unknown-discrepancy": _unknown_invoice_mutant,
        "non-complete-evidence-requires-published-eligible-false": _not_published_mutant,
        "complete-evidence-requires-published-eligible-true": _complete_published_mutant,
    }
    for title in titles:
        candidate = candidates[title]()
        assert errors_for(schema_name, candidate), f"{title}: negative control is valid"

        mutated = copy.deepcopy(schema_for(schema_name))
        removed = _remove_conditional_rule(mutated, title)
        assert removed == 1, title
        Draft202012Validator.check_schema(mutated)
        relaxed = list(
            Draft202012Validator(
                mutated, format_checker=Draft202012Validator.FORMAT_CHECKER
            ).iter_errors(candidate)
        )
        assert relaxed == [], [
            (list(error.absolute_path), error.validator, error.message) for error in relaxed
        ]


def _unknown_metric_mutant() -> dict[str, Any]:
    candidate = valid_metrics_invoice_absent()
    candidate["metrics"]["report.invoice_amount_usd"]["unknown_reason"] = None
    return candidate


def _known_metric_mutant() -> dict[str, Any]:
    candidate = valid_metrics_document()
    candidate["metrics"]["report.customer_charge_usd"]["unknown_reason"] = "NO_EVIDENCE"
    return candidate


def _usd_metric_mutant() -> dict[str, Any]:
    candidate = valid_metrics_document()
    candidate["metrics"]["report.customer_charge_usd"]["value"] = 1
    return candidate


def _count_metric_mutant() -> dict[str, Any]:
    candidate = valid_metrics_document()
    candidate["metrics"]["report.coverage.receipt_count"]["value"] = "3"
    return candidate


def _bool_metric_mutant() -> dict[str, Any]:
    candidate = valid_metrics_document()
    candidate["metrics"]["report.business_verdict"]["value"] = "INCOMPLETE"
    candidate["metrics"]["report.coverage_passed"]["value"] = "true"
    return candidate


def _enum_metric_mutant() -> dict[str, Any]:
    candidate = valid_metrics_document()
    candidate["metrics"]["report.business_verdict"]["value"] = ""
    return candidate


def _stale_pointer_mutant() -> dict[str, Any]:
    candidate = valid_metrics_stale()
    candidate["stale_warning"] = False
    return candidate


def _kpi_node_mutant() -> dict[str, Any]:
    candidate = valid_evidence_capsule()
    kpi_node = next(node for node in candidate["nodes"] if node["node_type"] == "KPI")
    del kpi_node["metric_key"]
    return candidate


def _report_node_mutant() -> dict[str, Any]:
    candidate = valid_evidence_capsule()
    node = next(node for node in candidate["nodes"] if node["node_type"] == "REPORT_VERSION")
    node["report_version_id"] = None
    return candidate


def _cut_node_mutant() -> dict[str, Any]:
    candidate = valid_evidence_capsule()
    node = next(node for node in candidate["nodes"] if node["node_type"] == "COVERAGE_CUT")
    node["coverage_passed"] = None
    return candidate


def _source_ref_node_mutant() -> dict[str, Any]:
    candidate = valid_evidence_capsule()
    node = next(node for node in candidate["nodes"] if node["node_type"] == "SOURCE_REF")
    del node["source_ref"]
    return candidate


def _pointer_node_mutant() -> dict[str, Any]:
    candidate = valid_evidence_capsule()
    node = next(node for node in candidate["nodes"] if node["node_type"] == "POINTER_LINEAGE")
    node["pointer_status"] = None
    return candidate


def _verified_verdict_mutant() -> dict[str, Any]:
    candidate = valid_metrics_document()
    candidate["metrics"]["report.coverage_passed"]["value"] = False
    return candidate


def _unknown_invoice_mutant() -> dict[str, Any]:
    candidate = valid_metrics_invoice_absent()
    candidate["metrics"]["report.spend_vs_invoice_discrepancy_usd"] = _metric_known(
        "0.000000000000", "USD"
    )
    return candidate


def _not_published_mutant() -> dict[str, Any]:
    candidate = valid_metrics_document()
    candidate["evidence_state"] = "INCOMPLETE"
    candidate["published_eligible"] = True
    candidate["metrics"]["report.business_verdict"]["value"] = "INCOMPLETE"
    candidate["metrics"]["report.comparison_status"]["value"] = "DIFFERENT"
    candidate["metrics"]["report.coverage_passed"]["value"] = False
    return candidate


def _complete_published_mutant() -> dict[str, Any]:
    candidate = valid_metrics_document()
    candidate["published_eligible"] = False
    return candidate


def test_report_metrics_schema_rejects_shadow_keys_newlines_and_controls() -> None:
    name = "atlas_report_metrics.v1.schema.json"

    shadow = valid_metrics_document()
    shadow["metrics"]["report.customer_charge_usd\n"] = _metric_known("999.99", "USD")
    assert errors_for(name, shadow)

    newline_value = valid_metrics_document()
    newline_value["metrics"]["report.customer_charge_usd"]["value"] = "0.05\n"
    assert errors_for(name, newline_value)

    for bad_tenant in ("../evil\x00", "tenant\x07a", "tenant\x7f"):
        candidate = valid_metrics_document()
        candidate["binding_key"]["tenant_id"] = bad_tenant
        assert errors_for(name, candidate), repr(bad_tenant)


def test_report_metrics_schema_enforces_unsigned_exact_scales_and_no_negative_zero() -> None:
    name = "atlas_report_metrics.v1.schema.json"

    for key, bad in (
        ("report.customer_charge_usd", "-0.05"),
        ("report.customer_charge_usd", "-0.00"),
        ("report.known_provider_spend_usd", "-1.00"),
        ("report.invoice_amount_usd", "-0.05"),
        ("report.customer_charge_usd", "0.050000000001"),
        ("report.customer_charge_usd", "0.050"),
        ("report.known_provider_spend_usd", "0.021"),
        ("report.invoice_amount_usd", "0.08"),
    ):
        candidate = valid_metrics_document()
        candidate["metrics"][key]["value"] = bad
        assert errors_for(name, candidate), (key, bad)

    for key, good in (
        ("report.customer_charge_usd", "0.05"),
        ("report.known_provider_spend_usd", "0.021000000000"),
        ("report.invoice_amount_usd", "0.080000000000"),
    ):
        candidate = valid_metrics_document()
        candidate["metrics"][key]["value"] = good
        assert errors_for(name, candidate) == [], (key, good)

    negative_discrepancy = valid_metrics_document()
    negative_discrepancy["metrics"]["report.spend_vs_invoice_discrepancy_usd"]["value"] = (
        "-0.059000000000"
    )
    assert errors_for(name, negative_discrepancy) == []

    negative_zero = valid_metrics_document()
    negative_zero["metrics"]["report.spend_vs_invoice_discrepancy_usd"]["value"] = "-0.000000000000"
    assert errors_for(name, negative_zero)

    short_discrepancy = valid_metrics_document()
    short_discrepancy["metrics"]["report.spend_vs_invoice_discrepancy_usd"]["value"] = "0.059"
    assert errors_for(name, short_discrepancy)


def test_report_metrics_schema_semantic_conditionals() -> None:
    name = "atlas_report_metrics.v1.schema.json"
    titles = set(_conditional_titles(schema_for(name)))
    assert {
        "verified-verdict-requires-complete-equal-passed-coverage",
        "unknown-invoice-requires-unknown-discrepancy",
        "non-complete-evidence-requires-published-eligible-false",
        "complete-evidence-requires-published-eligible-true",
    } <= titles

    verified_false_coverage = valid_metrics_document()
    verified_false_coverage["metrics"]["report.coverage_passed"]["value"] = False
    assert errors_for(name, verified_false_coverage)

    verified_not_equal = valid_metrics_document()
    verified_not_equal["metrics"]["report.comparison_status"]["value"] = "DIFFERENT"
    assert errors_for(name, verified_not_equal)

    verified_incomplete = valid_metrics_document()
    verified_incomplete["evidence_state"] = "INCOMPLETE"
    verified_incomplete["published_eligible"] = False
    assert errors_for(name, verified_incomplete)

    unknown_invoice = valid_metrics_invoice_absent()
    unknown_invoice["metrics"]["report.spend_vs_invoice_discrepancy_usd"] = _metric_known(
        "0.000000000000", "USD"
    )
    assert errors_for(name, unknown_invoice)

    incomplete_published = valid_metrics_document()
    incomplete_published["evidence_state"] = "INCOMPLETE"
    incomplete_published["published_eligible"] = True
    incomplete_published["metrics"]["report.business_verdict"]["value"] = "INCOMPLETE"
    incomplete_published["metrics"]["report.comparison_status"]["value"] = "DIFFERENT"
    incomplete_published["metrics"]["report.coverage_passed"]["value"] = False
    assert errors_for(name, incomplete_published)

    complete_unpublished = valid_metrics_document()
    complete_unpublished["published_eligible"] = False
    assert errors_for(name, complete_unpublished)

    missing_coverage_state = valid_metrics_document()
    missing_coverage_state["evidence_state"] = None
    missing_coverage_state["published_eligible"] = True
    missing_coverage_state["metrics"]["report.business_verdict"]["value"] = "UNDETERMINED"
    assert errors_for(name, missing_coverage_state)


def test_evidence_capsule_schema_closes_m8_looseness() -> None:
    name = "atlas_evidence_capsule.v1.schema.json"

    long_previous = valid_evidence_capsule()
    pointer = next(
        node for node in long_previous["nodes"] if node["node_type"] == "POINTER_LINEAGE"
    )
    pointer["previous_report_version_id"] = "x" * 129
    assert errors_for(name, long_previous)

    control_previous = valid_evidence_capsule()
    pointer = next(
        node for node in control_previous["nodes"] if node["node_type"] == "POINTER_LINEAGE"
    )
    pointer["previous_report_version_id"] = "a\x00b"
    assert errors_for(name, control_previous)

    node_ref_newline = valid_evidence_capsule()
    source_node = next(
        node for node in node_ref_newline["nodes"] if node["node_type"] == "SOURCE_REF"
    )
    source_node["source_ref"] = "line\nbreak"
    assert errors_for(name, node_ref_newline)

    node_ref_long = valid_evidence_capsule()
    source_node = next(node for node in node_ref_long["nodes"] if node["node_type"] == "SOURCE_REF")
    source_node["source_ref"] = "x" * 257
    assert errors_for(name, node_ref_long)

    top_null_coverage = valid_evidence_capsule()
    top_null_coverage["coverage_passed"] = None
    assert errors_for(name, top_null_coverage)

    duplicate_node = valid_evidence_capsule()
    duplicate_node["nodes"].append(copy.deepcopy(duplicate_node["nodes"][0]))
    assert errors_for(name, duplicate_node)

    duplicate_edge = valid_evidence_capsule()
    duplicate_edge["edges"].append(copy.deepcopy(duplicate_edge["edges"][0]))
    assert errors_for(name, duplicate_edge)

    kpi_extraneous = valid_evidence_capsule()
    kpi = next(node for node in kpi_extraneous["nodes"] if node["node_type"] == "KPI")
    kpi["report_version_id"] = None
    assert errors_for(name, kpi_extraneous)

    kpi_extra_field = valid_evidence_capsule()
    kpi = next(node for node in kpi_extra_field["nodes"] if node["node_type"] == "KPI")
    kpi["source_ref"] = "forged-source-ref"
    assert errors_for(name, kpi_extra_field)
