"""In-memory mutation control for every conditional rule in the Lite report schema."""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any

import pytest
from jsonschema import Draft202012Validator  # type: ignore[import-untyped]

from tests.contracts.lite_audit_report_helpers import (
    base_report,
    finding,
    incomplete_partial_invoice,
    invoice_difference_uncovered_report,
    invoice_difference_without_customer_charge_report,
    mismatch_report,
    schema,
    schema_errors,
    undetermined_timeout_report,
    unlinked_timeout_without_count_report,
    verified_without_invoice,
)

ReportFactory = Callable[[], dict[str, Any]]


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


def _case_invoice_not_supplied_forces_not_covered() -> dict[str, Any]:
    report = verified_without_invoice()
    report["coverage"]["invoice_covered"] = True
    report["totals"]["invoice_amount"] = "0.050000000000"
    return report


def _case_invoice_not_supplied_requires_exclusion() -> dict[str, Any]:
    report = verified_without_invoice()
    report["coverage"]["exclusions"] = []
    return report


def _case_invoice_covered_requires_amount() -> dict[str, Any]:
    report = base_report()
    report["totals"]["invoice_amount"] = None
    return report


def _case_invoice_uncovered_requires_null_amount() -> dict[str, Any]:
    report = verified_without_invoice()
    report["totals"]["invoice_amount"] = "0.050000000000"
    return report


def _case_provider_covered_requires_known_spend() -> dict[str, Any]:
    report = base_report()
    report["totals"]["known_provider_spend"] = None
    report["totals"]["unattributed_provider_spend"] = None
    return report


def _case_app_covered_requires_billable_and_charge() -> dict[str, Any]:
    report = base_report()
    report["totals"]["billable_units"] = None
    report["totals"]["customer_charge"] = None
    return report


def _case_billable_units_and_customer_charge_paired() -> dict[str, Any]:
    report = base_report()
    report["coverage"]["app_logs_covered"] = False
    report["coverage"]["invoice_supplied"] = False
    report["coverage"]["invoice_covered"] = False
    report["coverage"]["exclusions"] = ["App-log rows are partial; no invoice was supplied."]
    report["totals"]["billable_units"] = None
    report["totals"]["customer_charge"] = "0.05"
    report["totals"]["invoice_amount"] = None
    report["business_verdict"] = "INCOMPLETE"
    report["findings"] = [finding("coverage_gap", "WARNING", finding_id="F-GAP-1")]
    report["inputs"] = [item for item in report["inputs"] if item["role"] != "invoice"]
    return report


def _case_known_and_unattributed_spend_paired() -> dict[str, Any]:
    report = base_report()
    report["coverage"]["provider_records_covered"] = False
    report["coverage"]["exclusions"] = ["Provider export rows are partial."]
    report["totals"]["known_provider_spend"] = None
    report["totals"]["unattributed_provider_spend"] = "0.000000000000"
    report["business_verdict"] = "INCOMPLETE"
    report["findings"] = [finding("coverage_gap", "WARNING", finding_id="F-GAP-1")]
    return report


def _case_unlinked_timeout_forces_nonfinal_and_finding() -> dict[str, Any]:
    report = base_report()
    report["coverage"]["unlinked_timeouts_count"] = 1
    return report


def _case_coverage_gap_forces_incomplete() -> dict[str, Any]:
    report = base_report()
    report["coverage"]["app_logs_covered"] = False
    report["business_verdict"] = "UNDETERMINED"
    report["findings"] = [finding("unlinked_attempt", "WARNING", finding_id="F-1")]
    return report


def _case_incomplete_requires_coverage_gap_condition() -> dict[str, Any]:
    report = verified_without_invoice()
    report["business_verdict"] = "INCOMPLETE"
    report["findings"] = [finding("coverage_gap", "WARNING", finding_id="F-GAP-1")]
    return report


def _case_incomplete_requires_coverage_gap_finding() -> dict[str, Any]:
    report = base_report()
    report["coverage"]["app_logs_covered"] = False
    report["coverage"]["invoice_supplied"] = False
    report["coverage"]["invoice_covered"] = False
    report["coverage"]["exclusions"] = ["App-log rows are partial; no invoice was supplied."]
    report["totals"]["billable_units"] = None
    report["totals"]["customer_charge"] = None
    report["totals"]["invoice_amount"] = None
    report["business_verdict"] = "INCOMPLETE"
    report["findings"] = []
    report["inputs"] = [item for item in report["inputs"] if item["role"] != "invoice"]
    return report


def _case_incomplete_requires_exclusion() -> dict[str, Any]:
    report = base_report()
    report["coverage"]["app_logs_covered"] = False
    report["business_verdict"] = "INCOMPLETE"
    report["findings"] = [finding("coverage_gap", "WARNING", finding_id="F-GAP-1")]
    return report


def _case_verified_allows_only_info_findings() -> dict[str, Any]:
    report = base_report()
    report["findings"] = [finding("unlinked_attempt", "WARNING", finding_id="F-WARN-1")]
    return report


def _case_undetermined_requires_warning_other_than_gap() -> dict[str, Any]:
    report = base_report()
    report["business_verdict"] = "UNDETERMINED"
    return report


def _case_mismatch_requires_invoice_difference() -> dict[str, Any]:
    report = mismatch_report()
    report["findings"] = []
    return report


def _case_invoice_supplied_requires_invoice_input() -> dict[str, Any]:
    report = base_report()
    report["inputs"] = [item for item in report["inputs"] if item["role"] != "invoice"]
    return report


def _case_invoice_not_supplied_forbids_invoice_input() -> dict[str, Any]:
    report = verified_without_invoice()
    report["inputs"].append(
        {"role": "invoice", "sha256": "d" * 64, "rows_accepted": 1, "rows_excluded": 0}
    )
    return report


def _case_nonzero_unattributed_requires_finding() -> dict[str, Any]:
    report = base_report()
    report["totals"]["unattributed_provider_spend"] = "0.003000000000"
    report["business_verdict"] = "UNDETERMINED"
    report["findings"] = [finding("unlinked_attempt", "WARNING", finding_id="F-WARN-1")]
    return report


def _case_error_finding_requires_invoice_difference() -> dict[str, Any]:
    report = base_report()
    report["business_verdict"] = "UNDETERMINED"
    report["findings"] = [
        finding("unlinked_attempt", "ERROR", finding_id="F-BAD-1"),
        finding("unlinked_attempt", "WARNING", finding_id="F-WARN-1"),
    ]
    return report


def _case_warning_finding_requires_warning_category() -> dict[str, Any]:
    report = mismatch_report()
    report["findings"][0]["severity"] = "WARNING"
    return report


def _case_info_finding_requires_info_category() -> dict[str, Any]:
    report = base_report()
    report["business_verdict"] = "UNDETERMINED"
    report["findings"] = [
        finding("unlinked_attempt", "INFO", finding_id="F-BAD-1"),
        finding("unlinked_attempt", "WARNING", finding_id="F-WARN-1"),
    ]
    return report


def _case_invoice_difference_requires_covered_invoice() -> dict[str, Any]:
    return invoice_difference_uncovered_report()


def _case_invoice_difference_requires_customer_charge() -> dict[str, Any]:
    return invoice_difference_without_customer_charge_report()


def _case_unlinked_timeout_finding_requires_timeout_count() -> dict[str, Any]:
    return unlinked_timeout_without_count_report()


MUTATION_CASES: dict[str, ReportFactory] = {
    "invoice-not-supplied-forces-not-covered": _case_invoice_not_supplied_forces_not_covered,
    "invoice-not-supplied-requires-exclusion": _case_invoice_not_supplied_requires_exclusion,
    "invoice-covered-requires-amount": _case_invoice_covered_requires_amount,
    "invoice-uncovered-requires-null-amount": _case_invoice_uncovered_requires_null_amount,
    "provider-covered-requires-known-spend": _case_provider_covered_requires_known_spend,
    "app-covered-requires-billable-and-charge": _case_app_covered_requires_billable_and_charge,
    "billable-units-and-customer-charge-paired": _case_billable_units_and_customer_charge_paired,
    "known-and-unattributed-spend-paired": _case_known_and_unattributed_spend_paired,
    "unlinked-timeout-forces-nonfinal-and-finding": (
        _case_unlinked_timeout_forces_nonfinal_and_finding
    ),
    "coverage-gap-forces-incomplete": _case_coverage_gap_forces_incomplete,
    "incomplete-requires-coverage-gap-condition": (
        _case_incomplete_requires_coverage_gap_condition
    ),
    "incomplete-requires-coverage-gap-finding": _case_incomplete_requires_coverage_gap_finding,
    "incomplete-requires-exclusion": _case_incomplete_requires_exclusion,
    "verified-allows-only-info-findings": _case_verified_allows_only_info_findings,
    "undetermined-requires-warning-other-than-coverage-gap": (
        _case_undetermined_requires_warning_other_than_gap
    ),
    "mismatch-requires-covered-invoice-and-invoice-difference-finding": (
        _case_mismatch_requires_invoice_difference
    ),
    "invoice-supplied-requires-invoice-input": _case_invoice_supplied_requires_invoice_input,
    "invoice-not-supplied-forbids-invoice-input": (
        _case_invoice_not_supplied_forbids_invoice_input
    ),
    "nonzero-unattributed-spend-requires-finding-and-nonfinal-verdict": (
        _case_nonzero_unattributed_requires_finding
    ),
    "error-finding-requires-invoice-difference": (_case_error_finding_requires_invoice_difference),
    "warning-finding-requires-warning-category": (_case_warning_finding_requires_warning_category),
    "info-finding-requires-info-category": _case_info_finding_requires_info_category,
    "invoice-difference-requires-covered-invoice": (
        _case_invoice_difference_requires_covered_invoice
    ),
    "invoice-difference-requires-customer-charge": (
        _case_invoice_difference_requires_customer_charge
    ),
    "unlinked-timeout-finding-requires-timeout-count": (
        _case_unlinked_timeout_finding_requires_timeout_count
    ),
}


def test_mutation_case_table_covers_every_conditional_rule_once() -> None:
    titles = _conditional_titles(schema())
    assert len(titles) == len(set(titles))
    assert set(titles) == set(MUTATION_CASES)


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


def test_worked_example_fixtures_remain_valid_under_unmutated_schema() -> None:
    from tests.contracts.lite_audit_report_helpers import FIXTURES, load_json

    for path in sorted(FIXTURES.glob("valid_*.json")):
        assert schema_errors(load_json(path)) == [], path.name


def test_helper_fixture_functions_are_valid_controls() -> None:
    for candidate in (
        incomplete_partial_invoice(),
        mismatch_report(),
        undetermined_timeout_report(),
        verified_without_invoice(),
    ):
        assert schema_errors(candidate) == []
