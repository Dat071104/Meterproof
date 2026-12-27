"""Decision-table, verdict-precedence and exit-4 tests for Lite L1.2."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from products.lite.adapters import AuditError
from products.lite.engine import audit_files
from tests.lite.support import (
    INVOICE_HEADER,
    app_row,
    invoice_row,
    policy,
    provider_header,
    provider_row,
    write_csv,
    write_json,
    write_jsonl,
)


def _run(
    tmp_path: Path,
    *,
    apps: list[dict[str, Any]],
    providers: list[dict[str, Any]],
    invoices: list[dict[str, Any]] | None = None,
    policy_overrides: dict[str, Any] | None = None,
    partial: tuple[str, ...] = (),
) -> tuple[dict[str, Any], int]:
    app_path = write_jsonl(tmp_path, "app.jsonl", apps)
    provider_path = write_csv(tmp_path, "provider.csv", provider_header(), providers)
    policy_path = write_json(tmp_path, "policy.json", policy(**(policy_overrides or {})))
    invoice_path = None
    if invoices is not None:
        invoice_path = write_csv(tmp_path, "invoice.csv", INVOICE_HEADER, invoices)
    return audit_files(
        app_logs_path=app_path,
        provider_records_path=provider_path,
        policy_path=policy_path,
        invoice_path=invoice_path,
        partial=partial,
        origin="SYNTHETIC",
        store_backend="duckdb",
    )


def _categories(report: dict[str, Any]) -> list[str]:
    return [item["category"] for item in report["findings"]]


def _finding(report: dict[str, Any], category: str) -> list[dict[str, Any]]:
    return [item for item in report["findings"] if item["category"] == category]


def test_row_in_period_linked_to_billed_generation_is_verified(tmp_path: Path) -> None:
    report, code = _run(
        tmp_path,
        apps=[app_row()],
        providers=[provider_row()],
        invoices=[invoice_row()],
    )
    assert code == 0
    assert report["business_verdict"] == "VERIFIED_LOCAL_SCOPE"
    assert report["totals"]["known_provider_spend"] == "0.012000000000"
    assert report["totals"]["unattributed_provider_spend"] == "0.000000000000"
    assert report["findings"] == []


def test_row_linked_to_not_billed_generation_contributes_confirmed_zero(
    tmp_path: Path,
) -> None:
    report, code = _run(
        tmp_path,
        apps=[app_row()],
        providers=[provider_row(outcome="PROVIDER_CONFIRMED_NOT_BILLED", provider_cost_usd=None)],
        invoices=[invoice_row()],
    )
    assert code == 0
    assert report["totals"]["known_provider_spend"] == "0.000000000000"
    assert report["totals"]["unattributed_provider_spend"] == "0.000000000000"
    assert report["coverage"]["unlinked_timeouts_count"] == 0
    assert report["findings"] == []


def test_row_provider_linked_to_out_of_period_attempt_excluded(tmp_path: Path) -> None:
    report, code = _run(
        tmp_path,
        apps=[
            app_row(
                source_receipt_id="r0",
                source_event_id="evt-prev",
                provider_attempt_id="att-prev",
                occurred_at="2026-11-30T23:59:59Z",
            ),
            app_row(source_receipt_id="r1", source_event_id="evt-in", provider_attempt_id="att-in"),
        ],
        providers=[
            provider_row(
                source_receipt_id="p-prev",
                provider_generation_id="gen-prev",
                provider_attempt_id="att-prev",
                provider_cost_usd="0.010",
            ),
            provider_row(
                source_receipt_id="p-in",
                provider_generation_id="gen-in",
                provider_attempt_id="att-in",
            ),
        ],
        invoices=[invoice_row()],
    )
    assert code == 0
    assert report["business_verdict"] == "VERIFIED_LOCAL_SCOPE"
    inputs = {item["role"]: item for item in report["inputs"]}
    assert inputs["app_logs"]["rows_excluded"] == 1
    assert inputs["provider_records"]["rows_excluded"] == 1
    assert report["totals"]["known_provider_spend"] == "0.012000000000"
    assert report["findings"] == []
    assert any("att-prev" in item for item in report["coverage"]["exclusions"])
    assert any("p-prev" in item for item in report["coverage"]["exclusions"])


def test_row_conflicted_generation_with_in_period_claiming_attempt(tmp_path: Path) -> None:
    report, code = _run(
        tmp_path,
        apps=[
            app_row(
                source_receipt_id="r1",
                source_event_id="evt-1",
                provider_attempt_id="att-1",
                provider_generation_id="gen-1",
            ),
            app_row(source_receipt_id="r2", source_event_id="evt-2", provider_attempt_id="att-2"),
        ],
        providers=[
            provider_row(
                source_receipt_id="p-1",
                provider_generation_id="gen-1",
                provider_attempt_id="att-2",
                provider_cost_usd="0.010",
            )
        ],
        invoices=[invoice_row()],
    )
    assert code == 3
    assert report["business_verdict"] == "UNDETERMINED"
    assert report["totals"]["known_provider_spend"] == "0.010000000000"
    assert report["totals"]["unattributed_provider_spend"] == "0.010000000000"
    assert _categories(report) == [
        "conflicting_link",
        "unattributed_provider_spend",
        "unlinked_attempt",
        "unlinked_attempt",
    ]
    conflict = _finding(report, "conflicting_link")[0]
    assert conflict["source_ids"] == ["gen-1", "p-1"]
    assert _finding(report, "unattributed_provider_spend")[0]["source_ids"] == ["gen-1", "p-1"]


def test_row_conflicted_generation_outside_period_excluded_without_finding(
    tmp_path: Path,
) -> None:
    report, code = _run(
        tmp_path,
        apps=[
            app_row(
                source_receipt_id="r1",
                source_event_id="evt-1",
                provider_attempt_id="att-1",
                provider_generation_id="gen-1",
            ),
            app_row(source_receipt_id="r2", source_event_id="evt-2", provider_attempt_id="att-2"),
        ],
        providers=[
            provider_row(
                source_receipt_id="p-1",
                provider_generation_id="gen-1",
                provider_attempt_id="att-2",
                observed_at="2026-11-30T10:00:00Z",
            )
        ],
        invoices=[invoice_row()],
    )
    assert code == 3
    # The conflict generation has in-period claiming attempts, so it is in population;
    # for an out-of-period-only conflict we remove the app claims instead.
    assert report["business_verdict"] == "UNDETERMINED"
    report2, code2 = _run(
        tmp_path / "no_claim",
        apps=[
            app_row(
                source_receipt_id="r1",
                source_event_id="evt-1",
                provider_attempt_id="att-1",
                occurred_at="2026-11-30T10:00:00Z",
            ),
            app_row(
                source_receipt_id="r2",
                source_event_id="evt-2",
                provider_attempt_id="att-2",
                occurred_at="2026-11-30T10:00:00Z",
            ),
        ],
        providers=[
            provider_row(
                source_receipt_id="p-1",
                provider_generation_id="gen-1",
                provider_attempt_id="att-x",
                observed_at="2026-11-30T10:00:00Z",
            ),
            provider_row(
                source_receipt_id="p-2",
                provider_generation_id="gen-1",
                provider_attempt_id="att-y",
                observed_at="2026-11-30T10:00:00Z",
            ),
            provider_row(
                source_receipt_id="p-in",
                provider_generation_id="gen-in",
                provider_attempt_id="att-in",
                observed_at="2026-12-01T10:00:00Z",
            ),
            provider_row(
                source_receipt_id="p-in-app",
                provider_generation_id="gen-in2",
                provider_attempt_id="att-in",
                provider_cost_usd="0.010",
            ),
        ],
        invoices=[invoice_row()],
    )
    assert code2 in (0, 3)
    assert not any(f["category"] == "conflicting_link" for f in report2["findings"])
    assert any("gen-1" in item for item in report2["coverage"]["exclusions"])


def test_row_unlinked_unknown_outcome_and_normalized_failure(tmp_path: Path) -> None:
    report, code = _run(
        tmp_path,
        apps=[
            app_row(
                source_receipt_id="r1",
                source_event_id="evt-fail",
                provider_attempt_id="att-A",
                outcome="APP_OBSERVED_FAILURE",
                http_status=None,
                provider_generation_id=None,
            ),
            app_row(
                source_receipt_id="r2",
                source_event_id="evt-B",
                logical_request_id="req-2",
                provider_attempt_id="att-B",
            ),
        ],
        providers=[
            provider_row(
                source_receipt_id="p-B",
                provider_generation_id="gen-B",
                provider_attempt_id="att-B",
                provider_cost_usd="0.009",
            )
        ],
        invoices=[invoice_row()],
    )
    assert code == 3
    assert report["business_verdict"] == "UNDETERMINED"
    assert report["coverage"]["unlinked_timeouts_count"] == 1
    assert _categories(report) == ["unlinked_timeout", "outcome_normalized"]
    timeout = _finding(report, "unlinked_timeout")[0]
    assert timeout["source_ids"] == ["att-A", "evt-fail"]
    assert _finding(report, "outcome_normalized")[0]["source_ids"] == ["att-A", "evt-fail"]


def test_row_unlinked_success_or_failure_cannot_be_verified_or_mismatch(
    tmp_path: Path,
) -> None:
    report, code = _run(
        tmp_path,
        apps=[
            app_row(
                source_receipt_id="r1",
                source_event_id="evt-unlinked",
                provider_attempt_id="att-unlinked",
            ),
            app_row(
                source_receipt_id="r2",
                source_event_id="evt-linked",
                logical_request_id="req-2",
                provider_attempt_id="att-linked",
            ),
        ],
        providers=[
            provider_row(
                source_receipt_id="p-linked",
                provider_generation_id="gen-linked",
                provider_attempt_id="att-linked",
            )
        ],
        invoices=[invoice_row(invoice_amount="0.06")],
    )
    assert code == 3
    assert report["business_verdict"] == "UNDETERMINED"
    assert "unlinked_attempt" in _categories(report)
    assert report["coverage"]["unlinked_timeouts_count"] == 0


def test_row_provider_only_billed_orphan_is_unattributed(tmp_path: Path) -> None:
    report, code = _run(
        tmp_path,
        apps=[app_row(provider_attempt_id="att-1")],
        providers=[
            provider_row(),
            provider_row(
                source_receipt_id="p-orphan",
                provider_generation_id="gen-orphan",
                provider_attempt_id=None,
                provider_cost_usd="0.003",
            ),
        ],
        invoices=[invoice_row()],
    )
    assert code == 3
    assert report["business_verdict"] == "UNDETERMINED"
    assert report["totals"]["known_provider_spend"] == "0.015000000000"
    assert report["totals"]["unattributed_provider_spend"] == "0.003000000000"
    orphan = _finding(report, "unattributed_provider_spend")[0]
    assert orphan["source_ids"] == ["gen-orphan", "p-orphan"]


def test_row_provider_only_not_billed_is_info_only(tmp_path: Path) -> None:
    report, code = _run(
        tmp_path,
        apps=[app_row()],
        providers=[
            provider_row(),
            provider_row(
                source_receipt_id="p-zero",
                provider_generation_id="gen-zero",
                provider_attempt_id=None,
                outcome="PROVIDER_CONFIRMED_NOT_BILLED",
                provider_cost_usd=None,
            ),
        ],
        invoices=[invoice_row()],
    )
    assert code == 0
    assert report["business_verdict"] == "VERIFIED_LOCAL_SCOPE"
    assert _categories(report) == ["unlinked_not_billed"]
    assert _finding(report, "unlinked_not_billed")[0]["source_ids"] == ["gen-zero", "p-zero"]


@pytest.mark.parametrize(
    "variant", ["hint_hint", "explicit_absent_hint", "two_explicit", "contradiction"]
)
def test_row_claimed_by_two_attempts_or_hint_contradiction(tmp_path: Path, variant: str) -> None:
    if variant == "hint_hint":
        apps = [
            app_row(
                source_receipt_id="r1",
                source_event_id="evt-1",
                provider_attempt_id="att-1",
                provider_generation_id="gen-1",
            ),
            app_row(
                source_receipt_id="r2",
                source_event_id="evt-2",
                provider_attempt_id="att-2",
                provider_generation_id="gen-1",
            ),
        ]
        providers = [provider_row(provider_attempt_id=None)]
    elif variant == "explicit_absent_hint":
        apps = [
            app_row(
                source_receipt_id="r1",
                source_event_id="evt-1",
                provider_attempt_id="att-1",
                provider_generation_id="gen-1",
            )
        ]
        providers = [provider_row(provider_attempt_id="att-absent")]
    elif variant == "two_explicit":
        apps = [
            app_row(source_receipt_id="r1", source_event_id="evt-1", provider_attempt_id="att-1"),
            app_row(source_receipt_id="r2", source_event_id="evt-2", provider_attempt_id="att-2"),
        ]
        providers = [
            provider_row(source_receipt_id="p-1", provider_attempt_id="att-1"),
            provider_row(source_receipt_id="p-2", provider_attempt_id="att-2"),
        ]
    else:
        apps = [
            app_row(
                source_receipt_id="r1",
                source_event_id="evt-1",
                provider_attempt_id="att-1",
                provider_generation_id="gen-2",
            )
        ]
        providers = [
            provider_row(
                source_receipt_id="p-1", provider_generation_id="gen-1", provider_attempt_id="att-1"
            ),
            provider_row(
                source_receipt_id="p-2", provider_generation_id="gen-2", provider_attempt_id=None
            ),
        ]
    report, code = _run(
        tmp_path,
        apps=apps,
        providers=providers,
        invoices=[invoice_row()],
    )
    assert code == 3
    assert report["business_verdict"] == "UNDETERMINED"
    assert "conflicting_link" in _categories(report)
    assert "unattributed_provider_spend" in _categories(report)
    conflict = _finding(report, "conflicting_link")[0]
    assert "gen-1" in conflict["source_ids"] or "gen-2" in conflict["source_ids"]


@pytest.mark.parametrize("billed", [True, False])
def test_row_explicit_attempt_absent_from_log(tmp_path: Path, billed: bool) -> None:
    report, code = _run(
        tmp_path,
        apps=[app_row(provider_attempt_id="att-real")],
        providers=[
            provider_row(
                source_receipt_id="p-real",
                provider_generation_id="gen-real",
                provider_attempt_id="att-real",
            ),
            provider_row(
                source_receipt_id="p-absent",
                provider_generation_id="gen-absent",
                provider_attempt_id="att-absent",
                outcome="PROVIDER_CONFIRMED_BILLED" if billed else "PROVIDER_CONFIRMED_NOT_BILLED",
                provider_cost_usd="0.004" if billed else None,
            ),
        ],
        invoices=[invoice_row()],
    )
    if billed:
        assert code == 3
        assert report["business_verdict"] == "UNDETERMINED"
        assert _finding(report, "unattributed_provider_spend")[0]["source_ids"] == [
            "gen-absent",
            "p-absent",
        ]
        assert report["totals"]["unattributed_provider_spend"] == "0.004000000000"
    else:
        assert code == 0
        assert report["business_verdict"] == "VERIFIED_LOCAL_SCOPE"
        assert _categories(report) == ["unlinked_not_billed"]


def test_row_same_generation_agreeing_duplicate_merge(tmp_path: Path) -> None:
    report, code = _run(
        tmp_path,
        apps=[app_row()],
        providers=[
            provider_row(source_receipt_id="p-1", provider_attempt_id="att-1"),
            provider_row(source_receipt_id="p-2", provider_attempt_id=None),
        ],
        invoices=[invoice_row()],
    )
    assert code == 0
    assert report["business_verdict"] == "VERIFIED_LOCAL_SCOPE"
    assert _categories(report) == ["duplicate_ignored"]
    assert _finding(report, "duplicate_ignored")[0]["source_ids"] == ["gen-1", "p-2"]
    inputs = {item["role"]: item for item in report["inputs"]}
    assert inputs["provider_records"]["rows_accepted"] == 1
    assert inputs["provider_records"]["rows_excluded"] == 1


def test_row_same_generation_two_non_null_attempt_ids_conflict(tmp_path: Path) -> None:
    report, code = _run(
        tmp_path,
        apps=[
            app_row(source_receipt_id="r1", source_event_id="evt-1", provider_attempt_id="att-1"),
            app_row(source_receipt_id="r2", source_event_id="evt-2", provider_attempt_id="att-2"),
        ],
        providers=[
            provider_row(source_receipt_id="p-1", provider_attempt_id="att-1"),
            provider_row(source_receipt_id="p-2", provider_attempt_id="att-2"),
        ],
        invoices=[invoice_row()],
    )
    assert code == 3
    assert report["business_verdict"] == "UNDETERMINED"
    assert "conflicting_link" in _categories(report)
    assert "unattributed_provider_spend" in _categories(report)
    conflict = _finding(report, "conflicting_link")[0]
    assert conflict["source_ids"] == ["gen-1", "p-1", "p-2"]
    inputs = {item["role"]: item for item in report["inputs"]}
    assert inputs["provider_records"]["rows_accepted"] == 1
    assert inputs["provider_records"]["rows_excluded"] == 1


def test_row_same_generation_differing_metadata_or_duplicate_identity_exits_four(
    tmp_path: Path,
) -> None:
    with pytest.raises(AuditError):
        _run(
            tmp_path,
            apps=[app_row()],
            providers=[
                provider_row(source_receipt_id="p-1", provider_cost_usd="0.010"),
                provider_row(source_receipt_id="p-2", provider_cost_usd="0.011"),
            ],
            invoices=[invoice_row()],
        )
    with pytest.raises(AuditError):
        _run(
            tmp_path / "dup",
            apps=[app_row()],
            providers=[
                provider_row(source_receipt_id="p-1"),
                provider_row(source_receipt_id="p-1", provider_cost_usd="0.013"),
            ],
            invoices=[invoice_row()],
        )


def test_multiple_generations_for_one_attempt_emits_warning(tmp_path: Path) -> None:
    report, code = _run(
        tmp_path,
        apps=[app_row()],
        providers=[
            provider_row(
                source_receipt_id="p-1", provider_generation_id="gen-1", provider_attempt_id="att-1"
            ),
            provider_row(
                source_receipt_id="p-2", provider_generation_id="gen-2", provider_attempt_id="att-1"
            ),
        ],
        invoices=[invoice_row()],
    )
    assert code == 3
    assert report["business_verdict"] == "UNDETERMINED"
    assert _categories(report) == ["multiple_generations"]
    assert report["totals"]["known_provider_spend"] == "0.024000000000"


def test_verdict_precedence_all_pairs(tmp_path: Path) -> None:
    # INCOMPLETE over UNDETERMINED and over MISMATCH, with findings still emitted.
    report, code = _run(
        tmp_path / "inc",
        apps=[
            app_row(
                source_receipt_id="r1",
                source_event_id="e1",
                provider_attempt_id="att-1",
                outcome="UNKNOWN_PROVIDER_OUTCOME",
            )
        ],
        providers=[provider_row(provider_attempt_id="att-other")],
        invoices=[invoice_row(invoice_amount="0.06")],
        partial=("provider-records",),
    )
    assert code == 3
    assert report["business_verdict"] == "INCOMPLETE"
    assert "coverage_gap" in _categories(report)
    assert "invoice_difference" in _categories(report)
    assert "unlinked_timeout" in _categories(report)

    # INCOMPLETE over VERIFIED.
    report, code = _run(
        tmp_path / "inc2",
        apps=[app_row()],
        providers=[provider_row()],
        invoices=[invoice_row()],
        partial=("invoice",),
    )
    assert code == 3 and report["business_verdict"] == "INCOMPLETE"

    # UNDETERMINED over MISMATCH and over VERIFIED.
    report, code = _run(
        tmp_path / "und",
        apps=[app_row(source_receipt_id="r1", source_event_id="e1", provider_attempt_id="att-1")],
        providers=[
            provider_row(provider_attempt_id="att-1"),
            provider_row(
                source_receipt_id="p-orphan",
                provider_generation_id="gen-orphan",
                provider_attempt_id=None,
                provider_cost_usd="0.001",
            ),
        ],
        invoices=[invoice_row(invoice_amount="0.06")],
    )
    assert code == 3
    assert report["business_verdict"] == "UNDETERMINED"
    assert "invoice_difference" in _categories(report)

    # MISMATCH over VERIFIED.
    report, code = _run(
        tmp_path / "mis",
        apps=[app_row()],
        providers=[provider_row()],
        invoices=[invoice_row(invoice_amount="0.06")],
    )
    assert code == 2 and report["business_verdict"] == "MISMATCH"
    assert _categories(report) == ["invoice_difference"]

    # Exit 4 contract error outranks all verdicts (no report produced).
    with pytest.raises(AuditError):
        _run(
            tmp_path / "err",
            apps=[app_row()],
            providers=[provider_row()],
            invoices=[invoice_row(currency="EUR")],
        )


def test_invoice_period_membership_and_line_sum_rules(tmp_path: Path) -> None:
    # Wholly outside invoice excluded and disclosed.
    report, code = _run(
        tmp_path / "outside",
        apps=[app_row()],
        providers=[provider_row()],
        invoices=[
            invoice_row(
                invoice_id="inv-old",
                period_start="2026-11-01T00:00:00Z",
                period_end="2026-12-01T00:00:00Z",
            )
        ],
    )
    assert code == 3
    assert report["coverage"]["invoice_supplied"] is True
    assert report["coverage"]["invoice_covered"] is False
    assert report["totals"]["invoice_amount"] is None
    assert any("outside" in item for item in report["coverage"]["exclusions"])

    # Overlapping non-matching invoice makes coverage incomplete.
    report, code = _run(
        tmp_path / "overlap",
        apps=[app_row()],
        providers=[provider_row()],
        invoices=[
            invoice_row(
                invoice_id="inv-overlap",
                period_start="2026-12-01T12:00:00Z",
                period_end="2026-12-02T12:00:00Z",
            )
        ],
    )
    assert code == 3 and report["coverage"]["invoice_covered"] is False

    # Line sum mismatch makes coverage incomplete.
    report, code = _run(
        tmp_path / "lines",
        apps=[app_row()],
        providers=[provider_row()],
        invoices=[
            invoice_row(invoice_id="inv-1", invoice_line_id="l1", line_amount="0.02"),
            invoice_row(invoice_id="inv-1", invoice_line_id="l2", line_amount="0.02"),
        ],
    )
    assert code == 3 and report["coverage"]["invoice_covered"] is False
    assert report["totals"]["invoice_amount"] is None
    assert any("line amounts" in item for item in report["coverage"]["exclusions"])

    # Partial line_amount presence fails coverage.
    report, code = _run(
        tmp_path / "partial-lines",
        apps=[app_row()],
        providers=[provider_row()],
        invoices=[
            invoice_row(invoice_id="inv-1", invoice_line_id="l1", line_amount="0.05"),
            invoice_row(invoice_id="inv-1", invoice_line_id="l2", line_amount=None),
        ],
    )
    assert code == 3 and report["coverage"]["invoice_covered"] is False


def test_money_rounds_half_even_once_on_total(tmp_path: Path) -> None:
    apps = [
        app_row(
            source_receipt_id=f"r-{index}",
            source_event_id=f"evt-{index}",
            logical_request_id=f"req-{index}",
            provider_attempt_id=f"att-{index}",
        )
        for index in range(5)
    ]
    providers = [
        provider_row(
            source_receipt_id=f"p-{index}",
            provider_generation_id=f"gen-{index}",
            provider_attempt_id=f"att-{index}",
        )
        for index in range(5)
    ]
    report, code = _run(
        tmp_path,
        apps=apps,
        providers=providers,
        invoices=[invoice_row(invoice_amount="0.02")],
        policy_overrides={"unit_price": "0.005"},
    )
    assert code == 0
    assert report["totals"]["billable_units"] == 5
    assert report["totals"]["customer_charge"] == "0.02"


def test_period_edges_are_half_open(tmp_path: Path) -> None:
    report, code = _run(
        tmp_path,
        apps=[
            app_row(
                source_receipt_id="r-start",
                source_event_id="evt-start",
                provider_attempt_id="att-start",
                occurred_at="2026-12-01T00:00:00Z",
            ),
            app_row(
                source_receipt_id="r-end",
                source_event_id="evt-end",
                provider_attempt_id="att-end",
                occurred_at="2026-12-02T00:00:00Z",
            ),
        ],
        providers=[
            provider_row(
                source_receipt_id="p-start",
                provider_generation_id="gen-start",
                provider_attempt_id="att-start",
                observed_at="2026-12-02T00:00:00Z",
            ),
            provider_row(
                source_receipt_id="p-end",
                provider_generation_id="gen-end",
                provider_attempt_id="att-end",
                provider_cost_usd="0.010",
            ),
        ],
        invoices=[invoice_row()],
    )
    assert code == 0
    inputs = {item["role"]: item for item in report["inputs"]}
    assert inputs["app_logs"]["rows_accepted"] == 1
    assert inputs["app_logs"]["rows_excluded"] == 1
    assert inputs["provider_records"]["rows_accepted"] == 1
    assert inputs["provider_records"]["rows_excluded"] == 1
    assert report["totals"]["known_provider_spend"] == "0.012000000000"


def test_invoice_same_instant_different_offset_matches(tmp_path: Path) -> None:
    report, code = _run(
        tmp_path,
        apps=[app_row()],
        providers=[provider_row()],
        invoices=[
            invoice_row(
                period_start="2026-12-01T07:00:00+07:00",
                period_end="2026-12-02T07:00:00+07:00",
            )
        ],
    )
    assert code == 0
    assert report["coverage"]["invoice_covered"] is True
    assert report["totals"]["invoice_amount"] == "0.050000000000"


def test_app_duplicate_conflicting_content_and_receipt_exit_four(tmp_path: Path) -> None:
    with pytest.raises(AuditError):
        _run(
            tmp_path / "content",
            apps=[
                app_row(),
                app_row(source_receipt_id="r-2", logical_request_id="req-other"),
            ],
            providers=[provider_row()],
            invoices=[invoice_row()],
        )
    with pytest.raises(AuditError):
        _run(
            tmp_path / "receipt",
            apps=[
                app_row(),
                app_row(source_event_id="evt-2"),
            ],
            providers=[provider_row()],
            invoices=[invoice_row()],
        )


def test_invoice_difference_requires_covered_app_logs(tmp_path: Path) -> None:
    report, code = _run(
        tmp_path,
        apps=[],
        providers=[],
        invoices=[invoice_row(invoice_amount="0.06")],
    )
    assert code == 3
    assert report["business_verdict"] == "INCOMPLETE"
    assert "invoice_difference" not in _categories(report)
    assert report["totals"]["customer_charge"] is None
    assert report["totals"]["invoice_amount"] == "0.060000000000"
    partial_report, partial_code = _run(
        tmp_path / "partial-app",
        apps=[app_row()],
        providers=[provider_row()],
        invoices=[invoice_row(invoice_amount="0.06")],
        partial=("app-logs",),
    )
    assert partial_code == 3
    assert partial_report["coverage"]["app_logs_covered"] is False
    assert partial_report["totals"]["customer_charge"] == "0.05"
    assert partial_report["totals"]["invoice_amount"] == "0.060000000000"
    assert "invoice_difference" not in _categories(partial_report)
