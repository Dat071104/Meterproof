"""Rule-level contract tests for the Lite audit report v1 schema semantics."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from tests.contracts.lite_audit_report_helpers import (
    assert_error_at_path,
    base_report,
    finding,
    incomplete_partial_invoice,
    invoice_difference_uncovered_report,
    invoice_difference_without_customer_charge_report,
    mismatch_report,
    schema_errors,
    undetermined_timeout_report,
    unlinked_timeout_without_count_report,
    verified_without_invoice,
    with_finding,
)


def app_uncovered_report() -> dict[str, Any]:
    report = base_report()
    report["coverage"]["app_logs_covered"] = False
    report["totals"]["billable_units"] = None
    report["totals"]["customer_charge"] = None
    report["coverage"]["invoice_supplied"] = False
    report["coverage"]["invoice_covered"] = False
    report["coverage"]["exclusions"] = [
        "App-log export had no usable in-period rows; no invoice was supplied."
    ]
    report["totals"]["invoice_amount"] = None
    report["business_verdict"] = "INCOMPLETE"
    report["findings"] = [finding("coverage_gap", "WARNING", finding_id="F-APP-GAP")]
    report["inputs"] = [item for item in report["inputs"] if item["role"] != "invoice"]
    return report


def provider_uncovered_report() -> dict[str, Any]:
    report = base_report()
    report["coverage"]["provider_records_covered"] = False
    report["coverage"]["exclusions"] = ["Provider export had no usable in-period rows."]
    report["totals"]["known_provider_spend"] = None
    report["totals"]["unattributed_provider_spend"] = None
    report["business_verdict"] = "INCOMPLETE"
    report["findings"] = [finding("coverage_gap", "WARNING", finding_id="F-PROVIDER-GAP")]
    return report


def info_finding(category: str) -> dict[str, Any]:
    return finding(category, "INFO", finding_id="F-INFO-1")


def warning_finding(category: str, finding_id: str = "F-WARN-1") -> dict[str, Any]:
    return finding(category, "WARNING", finding_id=finding_id)


def error_finding() -> dict[str, Any]:
    return finding("invoice_difference", "ERROR", finding_id="F-INVOICE-1")


def test_money_uses_core_d5_pattern_no_negatives_and_declared_output_scales() -> None:
    all_covered = base_report()
    assert schema_errors(all_covered) == []

    for valid_amount in ("0.000000000001", "0.000000000000", "123456789012.123456789012"):
        accepted = base_report()
        accepted["totals"]["known_provider_spend"] = valid_amount
        assert schema_errors(accepted) == []

    invalid_amounts: tuple[Any, ...] = (
        "-0.05",
        "0000.05",
        "0.0000000000001",
        "0.05000000000",
        "0",
        "1e-2",
        0.05,
    )
    for invalid_amount in invalid_amounts:
        rejected = base_report()
        rejected["totals"]["known_provider_spend"] = invalid_amount
        assert_error_at_path(rejected, ["totals", "known_provider_spend"])

    accepted_charge = base_report()
    accepted_charge["totals"]["customer_charge"] = "0.00"
    assert schema_errors(accepted_charge) == []
    accepted_charge["totals"]["customer_charge"] = "999999999999.99"
    assert schema_errors(accepted_charge) == []

    invalid_charge_amounts: tuple[Any, ...] = (
        "-0.05",
        "00.05",
        "0.050",
        "0.050000000000",
        "0",
        "0.5",
        0.05,
    )
    for invalid_charge_amount in invalid_charge_amounts:
        rejected = base_report()
        rejected["totals"]["customer_charge"] = invalid_charge_amount
        assert_error_at_path(rejected, ["totals", "customer_charge"])

    missing_currency = base_report()
    del missing_currency["totals"]["currency"]
    assert_error_at_path(missing_currency, ["totals"], keyword="required")

    non_usd = base_report()
    non_usd["totals"]["currency"] = "EUR"
    assert_error_at_path(non_usd, ["totals", "currency"], keyword="const")


def test_r12_money_bad_instances_fail_and_core_twelve_digit_amount_is_accepted() -> None:
    accepted = base_report()
    accepted["totals"]["known_provider_spend"] = "0.000000000001"
    assert schema_errors(accepted) == []

    for mutate in (
        lambda report: report["totals"].update(known_provider_spend="-0.05"),
        lambda report: report["totals"].update(known_provider_spend="0000.05"),
        lambda report: report["totals"].pop("currency"),
    ):
        rejected = base_report()
        mutate(rejected)
        assert schema_errors(rejected)


def test_policy_version_and_billable_units_are_required_and_paired_with_customer_charge() -> None:
    accepted = base_report()
    assert schema_errors(accepted) == []

    missing_policy = base_report()
    del missing_policy["policy_version"]
    assert_error_at_path(missing_policy, [], keyword="required")

    blank_policy = base_report()
    blank_policy["policy_version"] = " "
    assert_error_at_path(blank_policy, ["policy_version"], keyword="pattern")

    missing_units = base_report()
    del missing_units["totals"]["billable_units"]
    assert_error_at_path(missing_units, ["totals"], keyword="required")

    for invalid in (-1, 1.5, "1"):
        rejected = base_report()
        rejected["totals"]["billable_units"] = invalid
        assert_error_at_path(rejected, ["totals", "billable_units"])

    null_pair = app_uncovered_report()
    assert schema_errors(null_pair) == []

    only_units_null = base_report()
    only_units_null["totals"]["billable_units"] = None
    assert_error_at_path(only_units_null, ["totals", "customer_charge"], keyword="type")

    only_charge_null = base_report()
    only_charge_null["totals"]["customer_charge"] = None
    assert_error_at_path(
        only_charge_null, ["totals", "customer_charge"], keyword="type", message_contains="string"
    )

    app_covered_without_billing = base_report()
    app_covered_without_billing["totals"]["billable_units"] = None
    app_covered_without_billing["totals"]["customer_charge"] = None
    assert_error_at_path(
        app_covered_without_billing,
        ["totals", "customer_charge"],
        keyword="type",
        message_contains="string",
    )
    assert_error_at_path(
        app_covered_without_billing,
        ["totals", "billable_units"],
        keyword="type",
        message_contains="integer",
    )


def test_unattributed_provider_spend_is_required_paired_and_requires_finding_when_nonzero() -> None:
    accepted = base_report()
    assert schema_errors(accepted) == []

    missing = base_report()
    del missing["totals"]["unattributed_provider_spend"]
    assert_error_at_path(missing, ["totals"], keyword="required")

    null_pair = provider_uncovered_report()
    assert schema_errors(null_pair) == []

    known_null_only = provider_uncovered_report()
    known_null_only["totals"]["unattributed_provider_spend"] = "0.000000000000"
    assert_error_at_path(known_null_only, ["totals", "unattributed_provider_spend"], keyword="type")

    unattributed_null_only = provider_uncovered_report()
    unattributed_null_only["totals"]["known_provider_spend"] = "0.000000000000"
    assert_error_at_path(
        unattributed_null_only,
        ["totals", "unattributed_provider_spend"],
        keyword="type",
        message_contains="string",
    )

    nonzero_without_finding = base_report()
    nonzero_without_finding["totals"]["unattributed_provider_spend"] = "0.003000000000"
    nonzero_without_finding["business_verdict"] = "UNDETERMINED"
    with_finding(nonzero_without_finding, warning_finding("unlinked_attempt"))
    assert_error_at_path(nonzero_without_finding, ["findings"], keyword="contains")

    nonzero_accepted = copy.deepcopy(nonzero_without_finding)
    with_finding(nonzero_accepted, warning_finding("unattributed_provider_spend"))
    assert schema_errors(nonzero_accepted) == []


def test_invoice_coverage_and_amount_rules() -> None:
    accepted_without_invoice = verified_without_invoice()
    assert schema_errors(accepted_without_invoice) == []

    covered_when_unsupplied = verified_without_invoice()
    covered_when_unsupplied["coverage"]["invoice_covered"] = True
    assert_error_at_path(covered_when_unsupplied, ["coverage", "invoice_covered"], keyword="const")

    no_exclusion = verified_without_invoice()
    no_exclusion["coverage"]["exclusions"] = []
    assert_error_at_path(no_exclusion, ["coverage", "exclusions"], keyword="minItems")

    covered_without_amount = base_report()
    covered_without_amount["totals"]["invoice_amount"] = None
    assert_error_at_path(covered_without_amount, ["totals", "invoice_amount"], keyword="type")

    uncovered_with_amount = incomplete_partial_invoice()
    uncovered_with_amount["totals"]["invoice_amount"] = "0.050000000000"
    assert_error_at_path(uncovered_with_amount, ["totals", "invoice_amount"], keyword="type")

    assert schema_errors(incomplete_partial_invoice()) == []


def test_provider_covered_and_app_covered_totals_are_required_when_covered() -> None:
    provider_missing = base_report()
    provider_missing["totals"]["known_provider_spend"] = None
    provider_missing["totals"]["unattributed_provider_spend"] = None
    assert_error_at_path(provider_missing, ["totals", "known_provider_spend"], keyword="type")

    missing_spend = base_report()
    del missing_spend["totals"]["known_provider_spend"]
    assert_error_at_path(missing_spend, ["totals"], keyword="required")

    assert schema_errors(provider_uncovered_report()) == []
    assert schema_errors(app_uncovered_report()) == []


def test_invoice_input_presence_matches_invoice_supplied_flag() -> None:
    supplied_without_input = base_report()
    supplied_without_input["inputs"] = [
        item for item in supplied_without_input["inputs"] if item["role"] != "invoice"
    ]
    assert_error_at_path(supplied_without_input, ["inputs"], keyword="minItems")

    accepted = base_report()
    assert schema_errors(accepted) == []

    unsupplied_with_input = verified_without_invoice()
    unsupplied_with_input["inputs"].append(
        {"role": "invoice", "sha256": "d" * 64, "rows_accepted": 1, "rows_excluded": 0}
    )
    assert_error_at_path(unsupplied_with_input, ["inputs"], keyword="maxItems")

    assert schema_errors(verified_without_invoice()) == []


def test_r1_verified_local_scope_allows_only_info_findings() -> None:
    accepted = base_report()
    with_finding(accepted, info_finding("duplicate_ignored"))
    assert schema_errors(accepted) == []

    for bad in (
        warning_finding("unlinked_attempt"),
        error_finding(),
        warning_finding("unlinked_timeout"),
    ):
        rejected = base_report()
        with_finding(rejected, bad)
        assert_error_at_path(rejected, ["findings", 0, "category"], keyword="enum")


def test_timeout_rule_forces_nonfinal_verdict_and_unlinked_timeout_finding() -> None:
    accepted = undetermined_timeout_report()
    assert schema_errors(accepted) == []

    for verdict in ("VERIFIED_LOCAL_SCOPE", "MISMATCH"):
        rejected = base_report()
        rejected["coverage"]["unlinked_timeouts_count"] = 1
        rejected["business_verdict"] = verdict
        if verdict == "MISMATCH":
            rejected["totals"]["invoice_amount"] = "0.060000000000"
            with_finding(rejected, error_finding())
        assert_error_at_path(rejected, ["business_verdict"], keyword="enum")

    missing_timeout_finding = base_report()
    missing_timeout_finding["coverage"]["unlinked_timeouts_count"] = 1
    missing_timeout_finding["business_verdict"] = "UNDETERMINED"
    with_finding(missing_timeout_finding, warning_finding("unlinked_attempt"))
    assert_error_at_path(missing_timeout_finding, ["findings"], keyword="contains")

    combined = base_report()
    combined["coverage"]["unlinked_timeouts_count"] = 1
    combined["totals"]["invoice_amount"] = "0.060000000000"
    combined["business_verdict"] = "UNDETERMINED"
    combined["findings"] = [
        error_finding(),
        warning_finding("unlinked_timeout", "F-TIMEOUT-1"),
    ]
    assert schema_errors(combined) == []


def test_r3_mismatch_bad_instances_fail_and_complete_invoice_difference_is_accepted() -> None:
    accepted = mismatch_report()
    assert schema_errors(accepted) == []

    zero_coverage = base_report()
    zero_coverage["coverage"].update(
        app_logs_covered=False,
        provider_records_covered=False,
        invoice_supplied=False,
        invoice_covered=False,
        exclusions=["nothing supplied"],
    )
    zero_coverage["totals"].update(
        known_provider_spend=None,
        unattributed_provider_spend=None,
        customer_charge=None,
        billable_units=None,
        invoice_amount=None,
    )
    zero_coverage["business_verdict"] = "MISMATCH"
    zero_coverage["inputs"] = [
        item for item in zero_coverage["inputs"] if item["role"] != "invoice"
    ]
    with_finding(zero_coverage, warning_finding("unlinked_attempt"))
    assert schema_errors(zero_coverage)

    timeout_zero_spend = base_report()
    timeout_zero_spend["coverage"]["unlinked_timeouts_count"] = 1
    timeout_zero_spend["totals"]["known_provider_spend"] = "0.000000000000"
    timeout_zero_spend["totals"]["invoice_amount"] = "0.060000000000"
    timeout_zero_spend["business_verdict"] = "MISMATCH"
    with_finding(timeout_zero_spend, error_finding())
    assert_error_at_path(timeout_zero_spend, ["findings"], keyword="contains")


@pytest.mark.parametrize(
    ("mutate", "path", "keyword"),
    [
        (
            lambda report: report["coverage"].update(app_logs_covered=False),
            ["business_verdict"],
            "const",
        ),
        (
            lambda report: report["coverage"].update(provider_records_covered=False),
            ["business_verdict"],
            "const",
        ),
        (
            lambda report: (
                report["coverage"].update(invoice_supplied=True, invoice_covered=False),
                report["totals"].update(invoice_amount=None),
            ),
            ["business_verdict"],
            "const",
        ),
    ],
)
def test_coverage_gap_forces_incomplete_over_undetermined(
    mutate: Any, path: list[str], keyword: str
) -> None:
    rejected = base_report()
    mutate(rejected)
    rejected["business_verdict"] = "UNDETERMINED"
    with_finding(rejected, warning_finding("unlinked_attempt"))
    assert_error_at_path(rejected, path, keyword=keyword)


def test_incomplete_requires_coverage_gap_condition_finding_and_exclusion() -> None:
    assert schema_errors(app_uncovered_report()) == []
    assert schema_errors(provider_uncovered_report()) == []
    assert schema_errors(incomplete_partial_invoice()) == []

    no_gap_condition = verified_without_invoice()
    no_gap_condition["business_verdict"] = "INCOMPLETE"
    with_finding(no_gap_condition, warning_finding("coverage_gap"))
    assert schema_errors(no_gap_condition)

    missing_gap_finding = app_uncovered_report()
    missing_gap_finding["findings"] = []
    assert_error_at_path(missing_gap_finding, ["findings"], keyword="contains")

    missing_exclusion = base_report()
    missing_exclusion["coverage"]["app_logs_covered"] = False
    missing_exclusion["business_verdict"] = "INCOMPLETE"
    with_finding(missing_exclusion, warning_finding("coverage_gap"))
    assert_error_at_path(missing_exclusion, ["coverage", "exclusions"], keyword="minItems")


@pytest.mark.parametrize(
    "mutate",
    [
        lambda report: report["coverage"].update(app_logs_covered=False),
        lambda report: report["coverage"].update(provider_records_covered=False),
        lambda report: (
            report["coverage"].update(invoice_supplied=True, invoice_covered=False),
            report["totals"].update(invoice_amount=None),
        ),
    ],
)
def test_verified_local_scope_rejects_any_coverage_gap(mutate: Any) -> None:
    rejected = base_report()
    mutate(rejected)
    assert schema_errors(rejected)
    assert_error_at_path(rejected, ["business_verdict"], keyword="const")


@pytest.mark.parametrize(
    "category",
    ["outcome_normalized", "duplicate_ignored", "unlinked_not_billed"],
)
def test_verified_local_scope_accepts_info_finding_categories(category: str) -> None:
    accepted = base_report()
    with_finding(accepted, info_finding(category))
    assert schema_errors(accepted) == []


def test_undetermined_requires_warning_other_than_coverage_gap() -> None:
    assert schema_errors(undetermined_timeout_report()) == []

    empty = base_report()
    empty["business_verdict"] = "UNDETERMINED"
    assert_error_at_path(empty, ["findings"], keyword="contains")

    info_only = base_report()
    info_only["business_verdict"] = "UNDETERMINED"
    with_finding(info_only, info_finding("duplicate_ignored"))
    assert_error_at_path(info_only, ["findings"], keyword="contains")

    coverage_gap_only = base_report()
    coverage_gap_only["business_verdict"] = "UNDETERMINED"
    with_finding(coverage_gap_only, warning_finding("coverage_gap"))
    assert_error_at_path(coverage_gap_only, ["findings"], keyword="contains")

    assert_schema = base_report()
    assert_schema["business_verdict"] = "UNDETERMINED"
    assert_schema["findings"] = [
        warning_finding("coverage_gap"),
        warning_finding("unlinked_attempt", "F-UNLINKED-1"),
    ]
    assert schema_errors(assert_schema) == []


@pytest.mark.parametrize(
    "category",
    [
        "unlinked_timeout",
        "unlinked_attempt",
        "unattributed_provider_spend",
        "conflicting_link",
        "multiple_generations",
    ],
)
def test_undetermined_accepts_each_non_coverage_warning(category: str) -> None:
    accepted = base_report()
    accepted["business_verdict"] = "UNDETERMINED"
    if category == "unlinked_timeout":
        accepted["coverage"]["unlinked_timeouts_count"] = 1
    with_finding(accepted, warning_finding(category))
    assert schema_errors(accepted) == []


def test_mismatch_requires_full_invoice_coverage_and_invoice_difference_finding() -> None:
    assert schema_errors(mismatch_report()) == []

    missing_finding = mismatch_report()
    missing_finding["findings"] = []
    assert_error_at_path(missing_finding, ["findings"], keyword="contains")

    info_only = mismatch_report()
    with_finding(info_only, info_finding("duplicate_ignored"))
    assert_error_at_path(info_only, ["findings"], keyword="contains")

    warning_extra = mismatch_report()
    warning_extra["findings"].append(warning_finding("unlinked_attempt"))
    assert_error_at_path(warning_extra, ["findings", 1, "category"], keyword="enum")

    no_invoice = verified_without_invoice()
    no_invoice["totals"]["invoice_amount"] = "0.060000000000"
    no_invoice["business_verdict"] = "MISMATCH"
    with_finding(no_invoice, error_finding())
    assert_error_at_path(no_invoice, ["coverage", "invoice_supplied"], keyword="const")

    uncovered_invoice = incomplete_partial_invoice()
    uncovered_invoice["business_verdict"] = "MISMATCH"
    uncovered_invoice["findings"] = [error_finding()]
    assert_error_at_path(uncovered_invoice, ["business_verdict"], keyword="const")

    timeout_cooccurring = copy.deepcopy(mismatch_report())
    timeout_cooccurring["coverage"]["unlinked_timeouts_count"] = 1
    assert_error_at_path(timeout_cooccurring, ["business_verdict"], keyword="enum")


def test_finding_severity_and_category_mapping_is_exact() -> None:
    assert schema_errors(mismatch_report()) == []
    assert schema_errors(undetermined_timeout_report()) == []

    error_with_warning_category = base_report()
    error_with_warning_category["business_verdict"] = "UNDETERMINED"
    error_with_warning_category["findings"] = [
        finding("unlinked_timeout", "ERROR", finding_id="F-BAD-1"),
        warning_finding("unlinked_attempt", "F-WARN-1"),
    ]
    assert_error_at_path(
        error_with_warning_category,
        ["findings", 0, "category"],
        keyword="const",
    )

    warning_with_error_category = base_report()
    warning_with_error_category["business_verdict"] = "INCOMPLETE"
    warning_with_error_category["coverage"]["app_logs_covered"] = False
    warning_with_error_category["findings"] = [
        finding("invoice_difference", "WARNING", finding_id="F-BAD-2"),
    ]
    assert_error_at_path(
        warning_with_error_category,
        ["findings", 0, "category"],
        keyword="enum",
    )

    info_with_warning_category = base_report()
    info_with_warning_category["business_verdict"] = "UNDETERMINED"
    info_with_warning_category["findings"] = [
        finding("unlinked_timeout", "INFO", finding_id="F-BAD-3"),
        warning_finding("unlinked_attempt", "F-WARN-1"),
    ]
    assert_error_at_path(
        info_with_warning_category,
        ["findings", 0, "category"],
        keyword="enum",
    )


def test_finding_shape_free_text_and_ids_are_non_blank() -> None:
    for field in ("finding_id", "summary", "suggestion"):
        rejected = mismatch_report()
        rejected["findings"][0][field] = "   "
        assert_error_at_path(rejected, ["findings", 0, field], keyword="pattern")

    blank_source = mismatch_report()
    blank_source["findings"][0]["source_ids"] = [" "]
    assert_error_at_path(blank_source, ["findings", 0, "source_ids", 0], keyword="pattern")

    for field in ("finding_id", "category", "severity", "summary", "source_ids", "suggestion"):
        rejected = mismatch_report()
        del rejected["findings"][0][field]
        assert_error_at_path(rejected, ["findings", 0], keyword="required")

    empty_sources = mismatch_report()
    empty_sources["findings"][0]["source_ids"] = []
    assert_error_at_path(empty_sources, ["findings", 0, "source_ids"], keyword="minItems")

    unknown_category = mismatch_report()
    unknown_category["findings"][0]["category"] = "format"
    assert_error_at_path(unknown_category, ["findings", 0, "category"], keyword="enum")

    unknown_severity = mismatch_report()
    unknown_severity["findings"][0]["severity"] = "FATAL"
    assert_error_at_path(unknown_severity, ["findings", 0, "severity"], keyword="enum")


def test_provenance_requires_generator_version_exact_roles_hashes_and_counts() -> None:
    accepted = base_report()
    assert schema_errors(accepted) == []

    for field in ("generator_version", "inputs"):
        missing = base_report()
        del missing[field]
        assert_error_at_path(missing, [], keyword="required")

    blank_generator = base_report()
    blank_generator["generator_version"] = " "
    assert_error_at_path(blank_generator, ["generator_version"], keyword="pattern")

    duplicate_role = base_report()
    duplicate_role["inputs"] = [
        {"role": "app_logs", "sha256": "a" * 64, "rows_accepted": 1, "rows_excluded": 0},
        {"role": "app_logs", "sha256": "b" * 64, "rows_accepted": 1, "rows_excluded": 0},
        {"role": "policy", "sha256": "c" * 64, "rows_accepted": 1, "rows_excluded": 0},
        {"role": "invoice", "sha256": "d" * 64, "rows_accepted": 1, "rows_excluded": 0},
    ]
    assert_error_at_path(duplicate_role, ["inputs"], keyword="contains")

    unknown_role = base_report()
    unknown_role["inputs"][0]["role"] = "database"
    assert_error_at_path(unknown_role, ["inputs", 0, "role"], keyword="enum")

    for digest in ("A" * 64, "a" * 63, "g" * 64):
        rejected = base_report()
        rejected["inputs"][0]["sha256"] = digest
        assert_error_at_path(rejected, ["inputs", 0, "sha256"], keyword="pattern")

    negative_count = base_report()
    negative_count["inputs"][0]["rows_accepted"] = -1
    assert_error_at_path(negative_count, ["inputs", 0, "rows_accepted"], keyword="minimum")

    float_count = base_report()
    float_count["inputs"][0]["rows_excluded"] = 1.5
    assert_error_at_path(float_count, ["inputs", 0, "rows_excluded"], keyword="type")

    path_leak = base_report()
    path_leak["inputs"][0]["path"] = "C:/exports/app.jsonl"
    assert_error_at_path(path_leak, ["inputs", 0], keyword="additionalProperties")

    timestamp = base_report()
    timestamp["generated_at"] = "2026-12-25T00:00:00Z"
    assert_error_at_path(timestamp, [], keyword="additionalProperties")

    zero_rows = app_uncovered_report()
    zero_rows["inputs"][0]["rows_accepted"] = 0
    zero_rows["inputs"][0]["rows_excluded"] = 3
    assert schema_errors(zero_rows) == []


def test_origin_enum_and_default_document_are_covered_by_schema_values() -> None:
    for origin in ("USER_LOCAL_EXPORT", "SANDBOX", "SYNTHETIC"):
        accepted = base_report()
        accepted["origin"] = origin
        assert schema_errors(accepted) == []

    rejected = base_report()
    rejected["origin"] = "PRODUCTION"
    assert_error_at_path(rejected, ["origin"], keyword="enum")


def test_period_and_free_text_strings_are_non_blank_and_dates_use_rfc3339() -> None:
    for start, end in (
        ("not-a-date", "2026-12-02T00:00:00Z"),
        ("2026-12-01T00:00:00", "2026-12-02T00:00:00Z"),
        ("2026-12-01T00:00:00Z", "2026-12-02T00:00:00"),
    ):
        rejected = base_report()
        rejected["period"]["start"] = start
        rejected["period"]["end"] = end
        assert schema_errors(rejected)

    blank_timezone = base_report()
    blank_timezone["period"]["timezone"] = " "
    assert_error_at_path(blank_timezone, ["period", "timezone"], keyword="pattern")

    blank_exclusion = base_report()
    blank_exclusion["coverage"]["exclusions"] = [" "]
    assert_error_at_path(blank_exclusion, ["coverage", "exclusions", 0], keyword="pattern")

    blank_notice = base_report()
    blank_notice["weakened_guarantees_notice"] = " "
    assert_error_at_path(blank_notice, ["weakened_guarantees_notice"], keyword="pattern")

    missing_notice = base_report()
    del missing_notice["weakened_guarantees_notice"]
    assert_error_at_path(missing_notice, [], keyword="required")


def test_g8_invoice_difference_requires_covered_invoice_and_customer_charge() -> None:
    assert schema_errors(mismatch_report()) == []
    assert schema_errors(undetermined_timeout_report()) == []

    assert_error_at_path(
        invoice_difference_uncovered_report(),
        ["coverage", "invoice_covered"],
        keyword="const",
    )
    assert_error_at_path(
        invoice_difference_without_customer_charge_report(),
        ["totals", "customer_charge"],
        keyword="type",
    )


def test_g8_unlinked_timeout_finding_requires_nonzero_timeout_count() -> None:
    assert schema_errors(undetermined_timeout_report()) == []
    assert_error_at_path(
        unlinked_timeout_without_count_report(),
        ["coverage", "unlinked_timeouts_count"],
        keyword="minimum",
    )


def test_boundary_constants_and_extra_top_level_fields_remain_closed() -> None:
    rejected = base_report()
    rejected["core_streaming_replay_executed"] = True
    assert schema_errors(rejected)

    extra = base_report()
    extra["core_publication_pointer"] = "report-pointer-1"
    assert_error_at_path(extra, [], keyword="additionalProperties")

    wrong_boundary = base_report()
    wrong_boundary["period"]["boundary"] = "[start, end]"
    assert_error_at_path(wrong_boundary, ["period", "boundary"], keyword="const")
