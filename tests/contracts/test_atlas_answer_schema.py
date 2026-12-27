"""Fixture and structural contract tests for the Atlas grounded answer schema (A0.3)."""

from __future__ import annotations

import copy
from typing import Any

from jsonschema import Draft202012Validator  # type: ignore[import-untyped]

from tests.contracts.atlas_answer_helpers import (
    FIXTURES,
    assert_error_at_path,
    load_json,
    schema,
    schema_errors,
    valid_abstained,
    valid_answered_incident,
    valid_answered_report,
    valid_refused,
)

VALID_FIXTURES = (
    "valid_answered_verified_report.json",
    "valid_answered_incident_summary.json",
    "valid_abstained_no_evidence.json",
    "valid_refused_financial_conclusion.json",
)


def _report_with_claim_mutation(**changes: Any) -> dict[str, Any]:
    candidate = valid_answered_report()
    candidate["claims"][0].update(changes)
    return candidate


def _disclosure_false(flag: str) -> dict[str, Any]:
    candidate = valid_answered_report()
    candidate["disclosure"][flag] = False
    return candidate


def test_atlas_answer_schema_is_valid_draft_2020_12_with_required_identity() -> None:
    loaded = schema()
    Draft202012Validator.check_schema(loaded)
    assert loaded["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert loaded["$id"] == (
        "https://meterproof.local/contracts/jsonschema/atlas_answer.v1.schema.json"
    )
    assert loaded["properties"]["schema_version"] == {"const": "atlas_answer.v1"}


def test_every_object_schema_forbids_additional_properties() -> None:
    object_schemas: list[tuple[str, dict[str, Any]]] = []

    def walk(node: object, path: tuple[str, ...] = ()) -> None:
        if isinstance(node, dict):
            if node.get("type") == "object":
                object_schemas.append(("/".join(path), node))
            for key, value in node.items():
                walk(value, (*path, str(key)))
        elif isinstance(node, list):
            for index, item in enumerate(node):
                walk(item, (*path, str(index)))

    walk(schema())
    assert len(object_schemas) >= 7
    for path, node in object_schemas:
        assert node.get("additionalProperties") is False, path


def test_all_required_valid_fixture_files_exist_and_validate() -> None:
    present = {path.name for path in FIXTURES.glob("valid_*.json")}
    assert set(VALID_FIXTURES).issubset(present)
    for name in VALID_FIXTURES:
        assert schema_errors(load_json(FIXTURES / name)) == [], name


def test_structural_traversal_rejects_every_string_rule_negative_control() -> None:
    cases: list[tuple[str, dict[str, Any], dict[str, Any]]] = []

    missing_schema_version = valid_answered_report()
    del missing_schema_version["schema_version"]
    cases.append(("missing-schema-version", missing_schema_version, valid_answered_report()))
    cases.append(
        (
            "wrong-schema-version",
            {**valid_answered_report(), "schema_version": "answer.v1"},
            valid_answered_report(),
        )
    )
    extra_top = {**valid_answered_report(), "write_authority": True}
    cases.append(("extra-top-level-property", extra_top, valid_answered_report()))
    extra_model = valid_answered_report()
    extra_model["model"]["write_access"] = True
    cases.append(("extra-model-property", extra_model, valid_answered_report()))
    cases.append(
        (
            "invalid-status",
            {**valid_answered_report(), "status": "WRITTEN"},
            valid_answered_report(),
        )
    )
    cases.append(
        (
            "invalid-abstention-reason",
            {**valid_abstained(), "abstention_reason": "MADE_UP_REASON"},
            valid_abstained(),
        )
    )
    cases.append(
        (
            "blank-answer-text",
            {**valid_answered_report(), "answer_text": "   "},
            valid_answered_report(),
        )
    )
    cases.append(
        (
            "empty-answer-text",
            {**valid_answered_report(), "answer_text": ""},
            valid_answered_report(),
        )
    )
    cases.append(
        (
            "blank-tenant-id",
            {**valid_answered_report(), "tenant_id": "   "},
            valid_answered_report(),
        )
    )
    cases.append(
        (
            "invalid-created-at",
            {**valid_answered_report(), "created_at": "2026-13-99T99:99:99Z"},
            valid_answered_report(),
        )
    )
    cases.append(
        (
            "invalid-query-sha",
            {**valid_answered_report(), "query_sha256": "not-sha"},
            valid_answered_report(),
        )
    )
    cases.append(
        (
            "invalid-origin",
            {
                **valid_answered_report(),
                "citations": [
                    {**valid_answered_report()["citations"][0], "origin": "UNKNOWN_ORIGIN"}
                ],
            },
            valid_answered_report(),
        )
    )
    cases.append(
        (
            "blank-claim-text",
            _report_with_claim_mutation(claim_text=" "),
            valid_answered_report(),
        )
    )
    cases.append(
        (
            "blank-limitation",
            {
                **valid_answered_report(),
                "disclosure": {
                    **valid_answered_report()["disclosure"],
                    "limitations": ["   "],
                },
            },
            valid_answered_report(),
        )
    )
    cases.append(
        (
            "blank-citation-endpoint",
            {
                **valid_answered_report(),
                "citations": [{**valid_answered_report()["citations"][0], "endpoint": "  "}],
            },
            valid_answered_report(),
        )
    )
    cases.append(
        (
            "invalid-metric-value-blank",
            _report_with_claim_mutation(metric_value=" "),
            valid_answered_report(),
        )
    )

    for name, negative, accepted in cases:
        assert schema_errors(negative), name
        assert schema_errors(accepted) == [], name


def test_unformatted_string_schemas_are_non_blank_everywhere() -> None:
    def walk(node: object, path: tuple[str, ...] = ()) -> list[str]:
        failures: list[str] = []
        if isinstance(node, dict):
            kind = node.get("type")
            if (
                (kind == "string" or kind == ["string", "null"])
                and not any(key in node for key in ("enum", "const", "pattern", "format"))
                and node.get("minLength") != 1
            ):
                failures.append("/".join(path))
            for key, value in node.items():
                failures.extend(walk(value, (*path, str(key))))
        elif isinstance(node, list):
            for index, item in enumerate(node):
                failures.extend(walk(item, (*path, str(index))))
        return failures

    # The schema uses $ref to non_blank_string (minLength 1 + non-whitespace pattern)
    # and the shared defs themselves must carry minLength 1.
    loaded = schema()
    assert loaded["$defs"]["non_blank_string"]["minLength"] == 1
    assert loaded["$defs"]["nullable_non_blank_string"]["minLength"] == 1
    assert loaded["$defs"]["date_time_string"]["minLength"] == 1
    assert walk(loaded) == []


def test_every_conditional_and_const_negative_is_rejected_with_closest_accepted() -> None:
    cases: list[tuple[str, dict[str, Any], list[str | int], str, dict[str, Any]]] = []

    no_claims = valid_answered_report()
    no_claims["claims"] = []
    cases.append(
        ("answered-requires-claims", no_claims, ["claims"], "minItems", valid_answered_report())
    )

    no_citations = valid_answered_report()
    no_citations["citations"] = []
    cases.append(
        (
            "answered-requires-citations",
            no_citations,
            ["citations"],
            "minItems",
            valid_answered_report(),
        )
    )

    cases.append(
        (
            "answered-forbids-abstention-reason",
            {**valid_answered_report(), "abstention_reason": "NO_EVIDENCE"},
            ["abstention_reason"],
            "type",
            valid_answered_report(),
        )
    )

    missing_reason = valid_abstained()
    del missing_reason["abstention_reason"]
    cases.append(
        (
            "non-answered-requires-abstention-reason",
            missing_reason,
            [],
            "required",
            valid_abstained(),
        )
    )

    null_reason = valid_abstained()
    null_reason["abstention_reason"] = None
    cases.append(
        (
            "non-answered-rejects-null-reason",
            null_reason,
            ["abstention_reason"],
            "enum",
            valid_abstained(),
        )
    )

    incident_missing_label = valid_answered_incident()
    del incident_missing_label["citations"][0]["non_billing_label"]
    cases.append(
        (
            "approved-incident-requires-label",
            incident_missing_label,
            ["citations", 0],
            "required",
            valid_answered_incident(),
        )
    )

    incident_wrong_label = valid_answered_incident()
    incident_wrong_label["citations"][0]["non_billing_label"] = "PUBLISHED"
    cases.append(
        (
            "approved-incident-label-const",
            incident_wrong_label,
            ["citations", 0, "non_billing_label"],
            "const",
            valid_answered_incident(),
        )
    )

    incident_published = valid_answered_incident()
    incident_published["citations"][0]["published_eligible"] = True
    cases.append(
        (
            "approved-incident-not-published",
            incident_published,
            ["citations", 0, "published_eligible"],
            "const",
            valid_answered_incident(),
        )
    )

    report_missing_version = valid_answered_report()
    report_missing_version["citations"][0]["report_version_id"] = None
    cases.append(
        (
            "published-report-requires-version-id",
            report_missing_version,
            ["citations", 0, "report_version_id"],
            "type",
            valid_answered_report(),
        )
    )

    report_missing_manifest = valid_answered_report()
    report_missing_manifest["citations"][0]["source_manifest_sha256"] = None
    cases.append(
        (
            "published-report-requires-manifest-sha",
            report_missing_manifest,
            ["citations", 0, "source_manifest_sha256"],
            "type",
            valid_answered_report(),
        )
    )

    bad_manifest = valid_answered_report()
    bad_manifest["citations"][0]["source_manifest_sha256"] = "not-a-64-hex-digest"
    cases.append(
        (
            "published-report-manifest-sha-pattern",
            bad_manifest,
            ["citations", 0, "source_manifest_sha256"],
            "pattern",
            valid_answered_report(),
        )
    )

    bad_provider = valid_answered_report()
    bad_provider["model"]["provider"] = "openai"
    cases.append(
        (
            "model-provider-const",
            bad_provider,
            ["model", "provider"],
            "const",
            valid_answered_report(),
        )
    )

    non_free = valid_answered_report()
    non_free["model"]["free_tier"] = False
    cases.append(
        (
            "model-free-tier-const",
            non_free,
            ["model", "free_tier"],
            "const",
            valid_answered_report(),
        )
    )

    paid_model = valid_answered_report()
    paid_model["model"]["model_id"] = "openai/gpt-4o"
    cases.append(
        (
            "model-id-free-suffix",
            paid_model,
            ["model", "model_id"],
            "pattern",
            valid_answered_report(),
        )
    )

    nonzero_cost = valid_answered_report()
    nonzero_cost["usage"]["usd_cost"] = "0.01"
    cases.append(
        (
            "usage-usd-cost-const",
            nonzero_cost,
            ["usage", "usd_cost"],
            "const",
            valid_answered_report(),
        )
    )

    for flag in (
        "read_only",
        "ai_generated_narrative",
        "no_financial_conclusion",
        "scope_only_claim",
        "unknown_is_not_zero",
    ):
        cases.append(
            (
                f"disclosure-{flag}-const",
                _disclosure_false(flag),
                ["disclosure", flag],
                "const",
                valid_answered_report(),
            )
        )

    cases.append(
        (
            "claim-source-tool-enum",
            _report_with_claim_mutation(source_tool="write_sql"),
            ["claims", 0, "source_tool"],
            "enum",
            valid_answered_report(),
        )
    )

    cases.append(
        (
            "claim-citation-ids-min-items",
            _report_with_claim_mutation(citation_ids=[]),
            ["claims", 0, "citation_ids"],
            "minItems",
            valid_answered_report(),
        )
    )

    cases.append(
        (
            "claim-unknown-reason-enum",
            _report_with_claim_mutation(unknown_reason="MADE_UP_REASON"),
            ["claims", 0, "unknown_reason"],
            "enum",
            valid_answered_report(),
        )
    )

    for name, negative, path, keyword, accepted in cases:
        assert_error_at_path(negative, path, keyword)
        assert schema_errors(accepted) == [], name


def test_wave12_fix1_schema_hardening_negative_and_closest_accepted_controls() -> None:
    # F1: usage (and its usd_cost = "0.00" guard) is mandatory for every answer.
    omit_usage = valid_answered_report()
    del omit_usage["usage"]
    assert_error_at_path(omit_usage, [], "required", "'usage' is a required property")
    assert schema_errors(valid_answered_report()) == []

    # F2: every claim must name one of the four read-only source tools.
    omit_source_tool = valid_answered_report()
    del omit_source_tool["claims"][0]["source_tool"]
    assert_error_at_path(
        omit_source_tool, ["claims", 0], "required", "'source_tool' is a required property"
    )
    assert schema_errors(valid_answered_report()) == []

    # F2: numeric and verdict claims must originate from a deterministic tool.
    narrative_metric = valid_answered_report()
    narrative_metric["claims"][1]["computed_by"] = "MODEL_NARRATIVE"
    assert_error_at_path(narrative_metric, ["claims", 1, "computed_by"], "const")
    narrative_verdict = valid_answered_report()
    narrative_verdict["claims"][0]["computed_by"] = "MODEL_NARRATIVE"
    assert_error_at_path(narrative_verdict, ["claims", 0, "computed_by"], "const")
    assert schema_errors(valid_answered_report()) == []

    # F3: model_id must be a strict provider/model:free slug and newline-free.
    for bad_model_id in (
        ":free",
        "   :free",
        "openai/gpt-4o\n:free",
        "openai/gpt-4o:free\n",
        "gpt-4o:free",
        "openai/gpt-4o",
    ):
        bad_model = valid_answered_report()
        bad_model["model"]["model_id"] = bad_model_id
        assert_error_at_path(bad_model, ["model", "model_id"])
    assert schema_errors(valid_answered_report()) == []

    # F3: trailing newline must never satisfy a 64-hex digest or ID pattern.
    trailing_query_sha = valid_answered_report()
    trailing_query_sha["query_sha256"] = "a" * 64 + "\n"
    assert_error_at_path(trailing_query_sha, ["query_sha256"])

    trailing_cache_key = valid_answered_report()
    trailing_cache_key["cache"]["cache_key"] = "c" * 64 + "\n"
    assert_error_at_path(trailing_cache_key, ["cache", "cache_key"])

    trailing_manifest = valid_answered_report()
    trailing_manifest["citations"][0]["source_manifest_sha256"] = "b" * 64 + "\n"
    assert_error_at_path(trailing_manifest, ["citations", 0, "source_manifest_sha256"])

    trailing_claim_id = valid_answered_report()
    trailing_claim_id["claims"][0]["claim_id"] = "C1\n"
    assert_error_at_path(trailing_claim_id, ["claims", 0, "claim_id"])

    trailing_citation_id = valid_answered_report()
    trailing_citation_id["citations"][0]["citation_id"] = "S1\n"
    assert_error_at_path(trailing_citation_id, ["citations", 0, "citation_id"])

    # F4: duplicate citation_ids and unknown-with-nonzero-metric values fail closed.
    duplicate_citations = valid_answered_report()
    duplicate_citations["claims"][0]["citation_ids"] = ["S1", "S1"]
    assert_error_at_path(duplicate_citations, ["claims", 0, "citation_ids"], "uniqueItems")

    nonzero_unknown = valid_answered_report()
    nonzero_unknown["claims"][1]["unknown_reason"] = "NO_EVIDENCE"
    nonzero_unknown["claims"][1]["metric_value"] = "0"
    assert_error_at_path(nonzero_unknown, ["claims", 1, "metric_value"], "type")
    null_unknown = valid_answered_report()
    null_unknown["claims"][1]["unknown_reason"] = "NO_EVIDENCE"
    null_unknown["claims"][1]["metric_value"] = None
    assert schema_errors(null_unknown) == []

    # F4: COVERAGE_SUMMARY and EVIDENCE_CAPSULE require non-null version + manifest.
    for source_kind in ("COVERAGE_SUMMARY", "EVIDENCE_CAPSULE"):
        missing_version = valid_answered_report()
        missing_version["citations"][0]["source_kind"] = source_kind
        missing_version["citations"][0]["report_version_id"] = None
        assert_error_at_path(missing_version, ["citations", 0, "report_version_id"], "type")
        missing_manifest = valid_answered_report()
        missing_manifest["citations"][0]["source_kind"] = source_kind
        missing_manifest["citations"][0]["source_manifest_sha256"] = None
        assert_error_at_path(missing_manifest, ["citations", 0, "source_manifest_sha256"], "type")
        accepted = valid_answered_report()
        accepted["citations"][0]["source_kind"] = source_kind
        assert schema_errors(accepted) == []

    coverage_limits = valid_answered_report()
    coverage_limits["citations"][0]["source_kind"] = "COVERAGE_AND_LIMITS"
    coverage_limits["citations"][0]["report_version_id"] = None
    coverage_limits["citations"][0]["source_manifest_sha256"] = None
    assert schema_errors(coverage_limits) == []


def test_valid_fixture_controls_are_schema_valid_and_isolated() -> None:
    for candidate in (
        valid_answered_report(),
        valid_answered_incident(),
        valid_abstained(),
        valid_refused(),
    ):
        assert schema_errors(candidate) == []
        assert schema_errors(copy.deepcopy(candidate)) == []
