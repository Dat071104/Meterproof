"""Aggregates must not conceal NULLs or overlapping populations."""

from core.comparator.p5_result import aggregate, three_way_diff


def test_null_not_zero():
    assert (
        aggregate([{"case_id": "a", "facts": {"invoice_delta": None}}], {"a": ["r"]})["totals"][
            "invoice_delta"
        ]
        is None
    )


def test_origin_memberships_can_overlap_without_double_counting():
    rows = [
        {"case_id": "a", "origin": origin, "facts": {"customer_charge_usd": "0.05"}}
        for origin in ["SYNTHETIC", "SANDBOX"]
    ]
    assert aggregate(rows, {"a": ["r"]})["status"] == "NON_ADDITIVE"


def test_three_way_divergence():
    a = [{"case_id": "a", "origin": "SYNTHETIC", "facts": {"customer_charge_usd": "0.05"}}]
    b = [{"case_id": "a", "origin": "SYNTHETIC", "facts": {"customer_charge_usd": "0.10"}}]
    assert (
        three_way_diff(sql_rows=a, flink_rows=b, oracle_rows=a, memberships={"a": ["r"]})[
            "comparison_status"
        ]
        == "DIFFERENT"
    )
