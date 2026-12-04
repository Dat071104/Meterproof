"""Dependency-specific assertions used by fresh-process comparator mutation trials."""

from core.comparator.p5_diff import compare_rows
from core.comparator.p5_result import three_way_diff


def inputs():
    a = [
        {"case_id": "money", "origin": "SYNTHETIC", "facts": {"known_provider_spend_usd": "0.012"}}
    ]
    b = [
        {"case_id": "money", "origin": "SYNTHETIC", "facts": {"known_provider_spend_usd": "0.021"}}
    ]
    return a, b


def test_provider_money_disagreement_is_localized():
    a, b = inputs()
    assert [row["field"] for row in compare_rows(a, b)] == ["known_provider_spend_usd"]


def test_three_way_disagreement_cannot_be_equal():
    a, b = inputs()
    assert (
        three_way_diff(sql_rows=a, flink_rows=b, oracle_rows=a, memberships={"money": ["r"]})[
            "comparison_status"
        ]
        == "DIFFERENT"
    )
