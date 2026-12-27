"""Deterministic post-schema claim policy tests for Atlas grounded answers (A0.3)."""

from __future__ import annotations

from typing import Any

import pytest

from tests.contracts.atlas_answer_helpers import (
    FIXTURES,
    load_json,
    valid_abstained,
    valid_answered_incident,
    valid_answered_report,
    valid_refused,
)
from tests.contracts.atlas_answer_policy import (
    citation_resolution_violations,
    cross_tenant_violations,
    extract_numeric_tokens,
    financial_conclusion_violations,
    forbidden_financial_conclusion_hits,
    numeric_token_violations,
    validate_answer_policy,
    verdict_laundering_violations,
)

AUTHORIZED_TENANT = "tenant-synthetic-a"
ALLOWED_TOOL_VALUES = {"0.021000000000", "0.05"}
TOOL_RESULTS = {
    "S1": {
        "tenant_id": AUTHORIZED_TENANT,
        "report_version_id": "ver-2026-11-001",
        "source_manifest_sha256": "b" * 64,
        "origin": "SYNTHETIC",
        "scope": "synthetic-scope",
        "billing_period_id": "2026-11-01_UTC",
        "business_verdict": "VERIFIED",
        "numeric_values": sorted(ALLOWED_TOOL_VALUES),
    }
}

VALID_FIXTURES = (
    "valid_answered_verified_report.json",
    "valid_answered_incident_summary.json",
    "valid_abstained_no_evidence.json",
    "valid_refused_financial_conclusion.json",
)


def _tool_results_for(answer: dict[str, Any]) -> dict[str, dict[str, Any]]:
    results: dict[str, dict[str, Any]] = {}
    for citation in answer.get("citations", []):
        citation_id = citation.get("citation_id")
        if not isinstance(citation_id, str):
            continue
        results[citation_id] = {
            "tenant_id": answer.get("tenant_id"),
            "report_version_id": citation.get("report_version_id"),
            "source_manifest_sha256": citation.get("source_manifest_sha256"),
            "origin": citation.get("origin"),
            "scope": citation.get("scope"),
            "billing_period_id": citation.get("billing_period_id"),
            "business_verdict": (
                "UNPUBLISHED_NON_BILLING_EVIDENCE"
                if citation.get("source_kind") == "APPROVED_INCIDENT"
                else "VERIFIED"
            ),
            "numeric_values": sorted(ALLOWED_TOOL_VALUES),
        }
    return results


def _validate(
    answer: dict[str, Any], *, tool_results: dict[str, dict[str, Any]] | None = None
) -> list[str]:
    return validate_answer_policy(
        answer,
        authorized_tenant_id=AUTHORIZED_TENANT,
        tool_results=_tool_results_for(answer) if tool_results is None else tool_results,
        allowed_tool_values=ALLOWED_TOOL_VALUES,
    )


@pytest.mark.parametrize("name", VALID_FIXTURES)
def test_valid_fixture_passes_all_deterministic_policy_checks(name: str) -> None:
    answer = load_json(FIXTURES / name)
    assert _validate(answer) == []


def test_all_claims_in_valid_fixtures_resolve_to_citations() -> None:
    for name in VALID_FIXTURES:
        answer = load_json(FIXTURES / name)
        assert citation_resolution_violations(answer) == [], name
        citation_ids = {citation["citation_id"] for citation in answer["citations"]}
        for claim in answer["claims"]:
            assert claim["citation_ids"]
            assert set(claim["citation_ids"]).issubset(citation_ids)


def test_unresolved_citation_id_is_rejected_by_policy_check() -> None:
    answer = valid_answered_report()
    answer["claims"][0]["citation_ids"] = ["S9"]
    violations = citation_resolution_violations(answer)
    assert any("unresolved citation_id S9" in violation for violation in violations)


def test_duplicate_citation_id_is_rejected() -> None:
    answer = valid_answered_report()
    answer["citations"].append(dict(answer["citations"][0]))
    violations = citation_resolution_violations(answer)
    assert any("duplicate citation_id" in violation for violation in violations)


def test_verdict_laundering_with_incident_or_non_answered_status_is_rejected() -> None:
    incident = valid_answered_incident()
    incident["claims"][0]["claim_text"] = "The approved incident is VERIFIED for billing."
    incident_violations = verdict_laundering_violations(incident)
    assert any("APPROVED_INCIDENT" in violation for violation in incident_violations)

    verdict_on_incident = valid_answered_incident()
    verdict_on_incident["claims"][0]["claim_type"] = "VERDICT_STATEMENT"
    assert verdict_laundering_violations(verdict_on_incident)

    abstained = valid_abstained()
    abstained["answer_text"] = "This scope is VERIFIED."
    abstained_violations = verdict_laundering_violations(abstained)
    assert any("non-ANSWERED status" in violation for violation in abstained_violations)

    report = valid_answered_report()
    report["claims"][0]["metric_value"] = "INCOMPLETE"
    assert verdict_laundering_violations(report)

    report_unknown = valid_answered_report()
    report_unknown["claims"][0]["unknown_reason"] = "NOT_COMPARABLE"
    assert verdict_laundering_violations(report_unknown)


def test_verdict_laundering_absent_from_all_valid_fixtures() -> None:
    for name in VALID_FIXTURES:
        assert verdict_laundering_violations(load_json(FIXTURES / name)) == [], name


def test_forbidden_financial_conclusion_phrases_are_detected() -> None:
    assert "refund" in forbidden_financial_conclusion_hits("A refund is owed for this period.")
    assert "overcharged" in forbidden_financial_conclusion_hits(
        "The provider overcharged the customer."
    )
    assert "overbilled" in forbidden_financial_conclusion_hits("You were overbilled last month.")
    assert "tax_claim" in forbidden_financial_conclusion_hits("This is a tax claim.")
    assert "billing_error_proven" in forbidden_financial_conclusion_hits(
        "The billing error is proven by this report."
    )
    assert (
        forbidden_financial_conclusion_hits(
            "The confirmed provider spend is quoted from the cited report."
        )
        == []
    )


@pytest.mark.parametrize("name", VALID_FIXTURES)
def test_valid_fixtures_contain_no_forbidden_financial_conclusion(name: str) -> None:
    answer = load_json(FIXTURES / name)
    assert financial_conclusion_violations(answer) == []
    assert _validate(answer) == []


def test_financial_conclusion_policy_rejects_answer_level_violation() -> None:
    answer = valid_answered_report()
    answer["claims"][0]["claim_text"] = (
        "The provider overcharged the customer and a refund is owed."
    )
    violations = _validate(answer)
    assert any("forbidden financial conclusion" in violation for violation in violations)


def test_cross_tenant_citation_and_answer_are_rejected() -> None:
    answer = valid_answered_report()
    assert (
        cross_tenant_violations(
            answer,
            authorized_tenant_id=AUTHORIZED_TENANT,
            tool_results=TOOL_RESULTS,
        )
        == []
    )
    foreign_tool = cross_tenant_violations(
        answer,
        authorized_tenant_id=AUTHORIZED_TENANT,
        tool_results={"S1": {"tenant_id": "tenant-synthetic-b"}},
    )
    assert any("citation S1" in violation for violation in foreign_tool)

    foreign_answer = valid_answered_report()
    foreign_answer["tenant_id"] = "tenant-synthetic-b"
    violations = cross_tenant_violations(
        foreign_answer,
        authorized_tenant_id=AUTHORIZED_TENANT,
        tool_results=TOOL_RESULTS,
    )
    assert any("answer tenant_id" in violation for violation in violations)


def test_missing_authorized_tool_result_is_rejected() -> None:
    answer = valid_answered_report()
    violations = cross_tenant_violations(
        answer,
        authorized_tenant_id=AUTHORIZED_TENANT,
        tool_results={},
    )
    assert any("no authorized tool result" in violation for violation in violations)


def test_numeric_token_traceability_accepts_exact_tool_values() -> None:
    answer = valid_answered_report()
    assert extract_numeric_tokens(answer["claims"][1]["claim_text"]) == ["0.021000000000"]
    assert numeric_token_violations(answer, allowed_tool_values=ALLOWED_TOOL_VALUES) == []
    assert _validate(answer) == []


def test_numeric_token_traceability_rejects_untraceable_or_undeclared_numbers() -> None:
    answer = valid_answered_report()
    answer["claims"][1]["claim_text"] = "Confirmed provider spend is 0.99 USD."
    violations = numeric_token_violations(answer, allowed_tool_values=ALLOWED_TOOL_VALUES)
    assert any("untraceable numeric token '0.99'" in violation for violation in violations)
    assert any("undeclared numeric token '0.99'" in violation for violation in violations)
    assert any("not in claim_text" in violation for violation in violations)

    undeclared = valid_answered_report()
    undeclared["claims"][2]["numeric_tokens"] = []
    undeclared_violations = numeric_token_violations(
        undeclared, allowed_tool_values=ALLOWED_TOOL_VALUES
    )
    assert any(
        "undeclared numeric token '0.05'" in violation for violation in undeclared_violations
    )

    answer_text_number = valid_abstained()
    answer_text_number["answer_text"] = "No evidence was returned for 3 reports."
    text_violations = numeric_token_violations(
        answer_text_number, allowed_tool_values=ALLOWED_TOOL_VALUES
    )
    assert any(
        "answer_text: untraceable numeric token '3'" in violation for violation in text_violations
    )


def test_policy_aggregate_reports_multiple_independent_violations() -> None:
    answer = valid_answered_incident()
    answer["tenant_id"] = "tenant-synthetic-b"
    answer["claims"][0]["citation_ids"] = ["S9"]
    answer["claims"][0]["claim_text"] = "The provider overcharged and 42 dollars are at issue."
    violations = _validate(answer)
    assert any("does not match authorized tenant" in violation for violation in violations)
    assert any("unresolved citation_id S9" in violation for violation in violations)
    assert any("forbidden financial conclusion" in violation for violation in violations)


def test_refused_fixture_is_policy_refusal_not_financial_advice() -> None:
    refused = valid_refused()
    assert refused["status"] == "REFUSED"
    assert refused["abstention_reason"] == "POLICY_FORBIDDEN"
    assert refused["claims"] == []
    assert refused["citations"] == []
    assert _validate(refused) == []


def test_wave12_fix1_p1_answered_text_verified_over_incident_is_rejected() -> None:
    incident = valid_answered_incident()
    incident["answer_text"] = "The scope is VERIFIED for this billing period."
    violations = verdict_laundering_violations(incident)
    assert any("answer_text" in violation for violation in violations)


def test_wave12_fix1_p2_p3_cross_claim_and_state_variants_are_rejected() -> None:
    cross_claim = valid_answered_report()
    cross_claim["claims"][1]["metric_value"] = "INCOMPLETE"
    cross_claim["claims"][1]["claim_text"] = "Coverage status is INCOMPLETE."
    assert verdict_laundering_violations(cross_claim), "P2 cross-claim contradiction passed"

    for variant in ("INCOMPLETE_COVERAGE", "incomplete", "PARTIAL", "MISMATCH"):
        answer = valid_answered_report()
        answer["claims"][0]["metric_value"] = variant
        assert verdict_laundering_violations(answer), f"P3 variant passed: {variant}"


def test_wave12_fix1_p4_verified_claims_forbid_non_report_citations() -> None:
    for source_kind in ("COVERAGE_AND_LIMITS", "COVERAGE_SUMMARY", "EVIDENCE_CAPSULE"):
        answer = valid_answered_report()
        answer["citations"][0]["source_kind"] = source_kind
        answer["citations"][0]["report_version_id"] = None
        answer["citations"][0]["source_manifest_sha256"] = None
        assert verdict_laundering_violations(answer), (
            f"P4 non-report VERIFIED citation passed: {source_kind}"
        )


def test_wave12_fix1_verified_claim_requires_matching_tool_business_verdict() -> None:
    answer = valid_answered_report()
    tool_results = _tool_results_for(answer)
    assert verdict_laundering_violations(answer, tool_results=tool_results) == []
    tool_results["S1"]["business_verdict"] = "INCOMPLETE"
    violations = verdict_laundering_violations(answer, tool_results=tool_results)
    assert any("business_verdict" in violation for violation in violations)


def test_wave12_fix1_citation_metadata_must_match_trusted_tool_results() -> None:
    answer = valid_answered_report()
    for field, mismatched in (
        ("tenant_id", "tenant-synthetic-b"),
        ("report_version_id", "ver-DIFFERENT-999"),
        ("source_manifest_sha256", "c" * 64),
        ("origin", "SANDBOX"),
        ("scope", "other-scope"),
        ("billing_period_id", "2026-12-01_UTC"),
    ):
        tool_results = _tool_results_for(answer)
        tool_results["S1"][field] = mismatched
        violations = cross_tenant_violations(
            answer,
            authorized_tenant_id=AUTHORIZED_TENANT,
            tool_results=tool_results,
        )
        assert any(field in violation for violation in violations), field

    missing = _tool_results_for(answer)
    missing["S1"].pop("scope")
    assert cross_tenant_violations(
        answer,
        authorized_tenant_id=AUTHORIZED_TENANT,
        tool_results=missing,
    )


def test_wave12_fix1_numeric_tokens_preserve_sign_reject_unicode_and_bind_citation() -> None:
    negative = valid_answered_report()
    negative["claims"][2]["claim_text"] = "Customer charge is -0.05 USD."
    negative_violations = numeric_token_violations(negative, allowed_tool_values={"0.05"})
    assert any("-0.05" in violation for violation in negative_violations)

    unicode_digits = valid_answered_report()
    unicode_digits["claims"][2]["claim_text"] = "Customer charge is ０.０５ USD."
    unicode_violations = numeric_token_violations(unicode_digits, allowed_tool_values={"0.05"})
    assert any("０.０５" in violation for violation in unicode_violations)

    bound = valid_answered_report()
    bound["citations"].append({**bound["citations"][0], "citation_id": "S2"})
    bound["claims"][1]["claim_text"] = "Customer charge is 0.05 USD."
    bound["claims"][1]["numeric_tokens"] = ["0.05"]
    bound["claims"][1]["citation_ids"] = ["S1"]
    tool_results = _tool_results_for(bound)
    tool_results["S1"]["numeric_values"] = ["0.021000000000"]
    tool_results["S2"]["numeric_values"] = ["0.05"]
    bound_violations = numeric_token_violations(
        bound,
        allowed_tool_values=ALLOWED_TOOL_VALUES,
        tool_results=tool_results,
    )
    assert any("0.05" in violation and "S1" in violation for violation in bound_violations)


def test_wave12_fix1_financial_conclusions_expand_phrases_and_scan_limitations() -> None:
    for sentence in (
        "The provider over-charged the customer.",
        "The provider over-billed the customer.",
        "The customer charge is wrong.",
        "You are owed a credit.",
        "A credit is owed for this period.",
        "This is a tax matter for the period.",
        "This is a legal conclusion.",
    ):
        assert forbidden_financial_conclusion_hits(sentence), sentence

    answer = valid_answered_report()
    answer["disclosure"]["limitations"].append("You are owed a credit.")
    violations = financial_conclusion_violations(answer)
    assert any("disclosure.limitations" in violation for violation in violations)


def test_wave12_fix1_strict_newline_free_identifiers_and_model_slug() -> None:
    bad_model_ids = (
        ":free",
        "   :free",
        "openai/gpt-4o\n:free",
        "openai/gpt-4o:free\n",
    )
    for bad in bad_model_ids:
        answer = valid_answered_report()
        answer["model"]["model_id"] = bad
        assert _validate(answer), f"model_id passed policy: {bad!r}"

    mutations: list[tuple[str, Any]] = [
        ("query_sha256", lambda a: a.__setitem__("query_sha256", "a" * 64 + "\n")),
        ("cache_key", lambda a: a["cache"].__setitem__("cache_key", "c" * 64 + "\n")),
        (
            "source_manifest_sha256",
            lambda a: a["citations"][0].__setitem__("source_manifest_sha256", "b" * 64 + "\n"),
        ),
        ("claim_id", lambda a: a["claims"][0].__setitem__("claim_id", "C1\n")),
        (
            "citation_id",
            lambda a: a["citations"][0].__setitem__("citation_id", "S1\n"),
        ),
    ]
    for label, mutate in mutations:
        answer = valid_answered_report()
        mutate(answer)
        assert _validate(answer), f"trailing newline passed policy: {label}"

    # Schema-valid controls remain accepted by policy.
    assert _validate(valid_answered_report()) == []
