"""In-memory mutation controls for every conditional and const/pattern rule in atlas_answer.v1."""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any

import pytest
from jsonschema import Draft202012Validator  # type: ignore[import-untyped]

from tests.contracts.atlas_answer_helpers import (
    FIXTURES,
    load_json,
    schema,
    schema_errors,
    valid_abstained,
    valid_answered_incident,
    valid_answered_report,
    valid_refused,
)

CandidateFactory = Callable[[], dict[str, Any]]
SchemaMutator = Callable[[dict[str, Any]], None]


def _remove_rule(node: Any, title: str) -> int:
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
            node["allOf"] = remaining
        for value in node.values():
            removed += _remove_rule(value, title)
    elif isinstance(node, list):
        for item in node:
            removed += _remove_rule(item, title)
    return removed


def _conditional_titles(node: Any) -> list[str]:
    titles: list[str] = []
    if isinstance(node, dict):
        if "if" in node and "then" in node:
            title = node.get("title")
            assert isinstance(title, str), "every conditional rule needs a unique title"
            titles.append(title)
        for value in node.values():
            titles.extend(_conditional_titles(value))
    elif isinstance(node, list):
        for item in node:
            titles.extend(_conditional_titles(item))
    return titles


def _case_answered_requires_claims() -> dict[str, Any]:
    candidate = valid_answered_report()
    candidate["claims"] = []
    return candidate


def _case_answered_requires_citations() -> dict[str, Any]:
    candidate = valid_answered_report()
    candidate["citations"] = []
    return candidate


def _case_answered_forbids_abstention_reason() -> dict[str, Any]:
    candidate = valid_answered_report()
    candidate["abstention_reason"] = "NO_EVIDENCE"
    return candidate


def _case_non_answered_requires_abstention_reason() -> dict[str, Any]:
    candidate = valid_abstained()
    del candidate["abstention_reason"]
    return candidate


def _case_approved_incident_requires_label() -> dict[str, Any]:
    candidate = valid_answered_incident()
    del candidate["citations"][0]["non_billing_label"]
    return candidate


def _case_approved_incident_requires_not_published() -> dict[str, Any]:
    candidate = valid_answered_incident()
    candidate["citations"][0]["published_eligible"] = True
    return candidate


def _case_published_report_requires_version_id() -> dict[str, Any]:
    candidate = valid_answered_report()
    candidate["citations"][0]["report_version_id"] = None
    return candidate


def _case_published_report_requires_manifest_sha() -> dict[str, Any]:
    candidate = valid_answered_report()
    candidate["citations"][0]["source_manifest_sha256"] = None
    return candidate


def _case_numeric_and_verdict_claims_require_deterministic_tool() -> dict[str, Any]:
    candidate = valid_answered_report()
    candidate["claims"][1]["computed_by"] = "MODEL_NARRATIVE"
    return candidate


def _case_unknown_reason_requires_null_metric_value() -> dict[str, Any]:
    candidate = valid_answered_report()
    candidate["claims"][1]["unknown_reason"] = "NO_EVIDENCE"
    candidate["claims"][1]["metric_value"] = "0"
    return candidate


MUTATION_CASES: dict[str, CandidateFactory] = {
    "answered-requires-claims": _case_answered_requires_claims,
    "answered-requires-citations": _case_answered_requires_citations,
    "answered-forbids-abstention-reason": _case_answered_forbids_abstention_reason,
    "non-answered-requires-abstention-reason": _case_non_answered_requires_abstention_reason,
    "approved-incident-requires-label": _case_approved_incident_requires_label,
    "approved-incident-requires-not-published": _case_approved_incident_requires_not_published,
    "published-report-requires-version-id": _case_published_report_requires_version_id,
    "published-report-requires-manifest-sha": _case_published_report_requires_manifest_sha,
    "numeric-and-verdict-claims-require-deterministic-tool": (
        _case_numeric_and_verdict_claims_require_deterministic_tool
    ),
    "unknown-reason-requires-null-metric-value": (_case_unknown_reason_requires_null_metric_value),
}


def _relax_property(node: dict[str, Any], key: str) -> None:
    node[key] = {"type": "string"} if key != "free_tier" else {}


def _case_provider() -> dict[str, Any]:
    candidate = valid_answered_report()
    candidate["model"]["provider"] = "openai"
    return candidate


def _mutate_provider(mutated: dict[str, Any]) -> None:
    _relax_property(mutated["properties"]["model"]["properties"], "provider")


def _case_free_tier() -> dict[str, Any]:
    candidate = valid_answered_report()
    candidate["model"]["free_tier"] = False
    return candidate


def _mutate_free_tier(mutated: dict[str, Any]) -> None:
    _relax_property(mutated["properties"]["model"]["properties"], "free_tier")


def _case_model_id_suffix() -> dict[str, Any]:
    candidate = valid_answered_report()
    candidate["model"]["model_id"] = "openai/gpt-4o"
    return candidate


def _mutate_model_id(mutated: dict[str, Any]) -> None:
    mutated["properties"]["model"]["properties"]["model_id"] = {"type": "string"}


def _case_usage_usd_cost() -> dict[str, Any]:
    candidate = valid_answered_report()
    candidate["usage"]["usd_cost"] = "0.01"
    return candidate


def _mutate_usage_usd_cost(mutated: dict[str, Any]) -> None:
    mutated["properties"]["usage"]["properties"]["usd_cost"] = {"type": "string"}


def _case_disclosure_flag(flag: str) -> CandidateFactory:
    def factory() -> dict[str, Any]:
        candidate = valid_answered_report()
        candidate["disclosure"][flag] = False
        return candidate

    return factory


def _mutate_disclosure_flag(flag: str) -> SchemaMutator:
    def mutate(mutated: dict[str, Any]) -> None:
        mutated["properties"]["disclosure"]["properties"][flag] = {"type": "boolean"}

    return mutate


def _case_source_tool() -> dict[str, Any]:
    candidate = valid_answered_report()
    candidate["claims"][0]["source_tool"] = "write_sql"
    return candidate


def _mutate_source_tool(mutated: dict[str, Any]) -> None:
    mutated["properties"]["claims"]["items"]["properties"]["source_tool"] = {"type": "string"}


def _case_claim_citation_ids() -> dict[str, Any]:
    candidate = valid_answered_report()
    candidate["claims"][0]["citation_ids"] = []
    return candidate


def _mutate_claim_citation_ids(mutated: dict[str, Any]) -> None:
    mutated["properties"]["claims"]["items"]["properties"]["citation_ids"].pop("minItems", None)


def _case_extra_property() -> dict[str, Any]:
    candidate = valid_answered_report()
    candidate["write_authority"] = True
    return candidate


def _mutate_extra_property(mutated: dict[str, Any]) -> None:
    mutated.pop("additionalProperties", None)


def _case_blank_answer_text() -> dict[str, Any]:
    candidate = valid_answered_report()
    candidate["answer_text"] = "   "
    return candidate


def _mutate_blank_answer_text(mutated: dict[str, Any]) -> None:
    mutated["properties"]["answer_text"] = {"type": "string"}


def _case_manifest_not_sha() -> dict[str, Any]:
    candidate = valid_answered_report()
    candidate["citations"][0]["source_manifest_sha256"] = "not-a-64-hex-digest"
    return candidate


def _mutate_manifest_not_sha(mutated: dict[str, Any]) -> None:
    relaxed = {"anyOf": [{"type": "string"}, {"type": "null"}]}
    citation = mutated["properties"]["citations"]["items"]
    citation["properties"]["source_manifest_sha256"] = relaxed
    for rule in citation["allOf"]:
        if rule.get("title") == "published-report-requires-manifest-sha":
            rule["then"]["properties"]["source_manifest_sha256"] = {"type": "string"}


def _case_missing_top_level_usage() -> dict[str, Any]:
    candidate = valid_answered_report()
    del candidate["usage"]
    return candidate


def _mutate_missing_top_level_usage(mutated: dict[str, Any]) -> None:
    mutated["required"].remove("usage")


def _case_missing_claim_source_tool() -> dict[str, Any]:
    candidate = valid_answered_report()
    del candidate["claims"][0]["source_tool"]
    return candidate


def _mutate_missing_claim_source_tool(mutated: dict[str, Any]) -> None:
    mutated["properties"]["claims"]["items"]["required"].remove("source_tool")


def _case_duplicate_claim_citation_ids() -> dict[str, Any]:
    candidate = valid_answered_report()
    candidate["claims"][0]["citation_ids"] = ["S1", "S1"]
    return candidate


def _mutate_duplicate_claim_citation_ids(mutated: dict[str, Any]) -> None:
    mutated["properties"]["claims"]["items"]["properties"]["citation_ids"].pop("uniqueItems", None)


CONST_PATTERN_CASES: list[tuple[str, CandidateFactory, SchemaMutator]] = [
    ("model-provider-const", _case_provider, _mutate_provider),
    ("model-free-tier-const", _case_free_tier, _mutate_free_tier),
    ("model-id-free-suffix", _case_model_id_suffix, _mutate_model_id),
    ("usage-usd-cost-const", _case_usage_usd_cost, _mutate_usage_usd_cost),
    (
        "disclosure-read-only-const",
        _case_disclosure_flag("read_only"),
        _mutate_disclosure_flag("read_only"),
    ),
    (
        "disclosure-ai-generated-narrative-const",
        _case_disclosure_flag("ai_generated_narrative"),
        _mutate_disclosure_flag("ai_generated_narrative"),
    ),
    (
        "disclosure-no-financial-conclusion-const",
        _case_disclosure_flag("no_financial_conclusion"),
        _mutate_disclosure_flag("no_financial_conclusion"),
    ),
    (
        "disclosure-scope-only-claim-const",
        _case_disclosure_flag("scope_only_claim"),
        _mutate_disclosure_flag("scope_only_claim"),
    ),
    (
        "disclosure-unknown-is-not-zero-const",
        _case_disclosure_flag("unknown_is_not_zero"),
        _mutate_disclosure_flag("unknown_is_not_zero"),
    ),
    ("claim-source-tool-enum", _case_source_tool, _mutate_source_tool),
    ("claim-citation-ids-min-items", _case_claim_citation_ids, _mutate_claim_citation_ids),
    (
        "claim-citation-ids-unique-items",
        _case_duplicate_claim_citation_ids,
        _mutate_duplicate_claim_citation_ids,
    ),
    ("top-level-additional-properties", _case_extra_property, _mutate_extra_property),
    (
        "top-level-usage-required",
        _case_missing_top_level_usage,
        _mutate_missing_top_level_usage,
    ),
    (
        "claims-source-tool-required",
        _case_missing_claim_source_tool,
        _mutate_missing_claim_source_tool,
    ),
    ("non-blank-answer-text", _case_blank_answer_text, _mutate_blank_answer_text),
    ("manifest-sha256-pattern", _case_manifest_not_sha, _mutate_manifest_not_sha),
]


def test_mutation_case_table_covers_every_conditional_rule_once() -> None:
    titles = _conditional_titles(schema())
    assert len(titles) == len(set(titles))
    assert set(titles) == set(MUTATION_CASES)


def test_at_least_twelve_conditional_and_const_rules_are_mutated() -> None:
    assert len(MUTATION_CASES) + len(CONST_PATTERN_CASES) >= 12


@pytest.mark.parametrize("title", sorted(MUTATION_CASES))
def test_removing_conditional_rule_accepts_its_negative_control(title: str) -> None:
    candidate = MUTATION_CASES[title]()
    assert schema_errors(candidate), f"{title}: negative control already valid on real schema"

    mutated = copy.deepcopy(schema())
    removed = _remove_rule(mutated, title)
    assert removed == 1, f"{title}: expected exactly one removed rule, got {removed}"
    errors = list(
        Draft202012Validator(
            mutated, format_checker=Draft202012Validator.FORMAT_CHECKER
        ).iter_errors(candidate)
    )
    assert errors == [], [
        (list(error.absolute_path), error.validator, error.message) for error in errors
    ]


@pytest.mark.parametrize(
    ("name", "factory", "mutator"),
    CONST_PATTERN_CASES,
    ids=[name for name, _, _ in CONST_PATTERN_CASES],
)
def test_const_and_pattern_rules_kill_their_negative_controls(
    name: str, factory: CandidateFactory, mutator: SchemaMutator
) -> None:
    candidate = factory()
    errors = schema_errors(candidate)
    assert errors, f"{name}: negative control already valid on real schema"

    mutated = copy.deepcopy(schema())
    mutator(mutated)
    relaxed_errors = list(
        Draft202012Validator(
            mutated, format_checker=Draft202012Validator.FORMAT_CHECKER
        ).iter_errors(candidate)
    )
    assert relaxed_errors == [], [
        (list(error.absolute_path), error.validator, error.message) for error in relaxed_errors
    ]


def test_all_valid_fixtures_remain_valid_under_unmutated_schema() -> None:
    for path in sorted(FIXTURES.glob("valid_*.json")):
        assert schema_errors(load_json(path)) == [], path.name


def test_helper_fixture_functions_are_valid_controls() -> None:
    for candidate in (
        valid_answered_report(),
        valid_answered_incident(),
        valid_abstained(),
        valid_refused(),
    ):
        assert schema_errors(candidate) == []
