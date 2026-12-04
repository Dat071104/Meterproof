"""Canonical three-way business comparison controls."""

import pytest

from core.comparator import canonical_json_bytes
from core.comparator.p5_diff import compare_rows


def row(amount="0.05", **facts):
    return {
        "case_id": "case",
        "origin": "SYNTHETIC",
        "facts": {"customer_charge_usd": amount, **facts},
    }


def test_decimal_and_unordered_facts():
    assert (
        compare_rows(
            [row("0.050", unresolved_items=["b", "a"])], [row(unresolved_items=["a", "b"])]
        )
        == []
    )


def test_absent_is_not_null():
    diff = compare_rows([row()], [row(invoice_delta=None)])
    assert diff[0]["field"] == "invoice_delta"
    assert diff[0]["left"] == {"present": False}
    assert diff[0]["right"] == {"present": True, "value": None}


def test_duplicate_rejected():
    with pytest.raises(ValueError, match="duplicate"):
        compare_rows([row(), row()], [row()])


def test_origins_are_separate():
    other = row()
    other["origin"] = "SANDBOX"
    assert len(compare_rows([row()], [other])) == 2


def test_repeated_serialization_is_identical():
    from core.comparator.p5_result import three_way_diff

    def serialize():
        return canonical_json_bytes(
            three_way_diff(
                sql_rows=[row()],
                flink_rows=[row("0.10")],
                oracle_rows=[row()],
                memberships={"case": ["r"]},
            )
        )

    assert serialize() == serialize()
