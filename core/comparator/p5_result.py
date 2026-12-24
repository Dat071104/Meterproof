"""Three-way diff assembly; admission remains owned by publication."""

from decimal import Decimal
from typing import Any

from core.comparator import MONEY_SCALES, canonical_sha256
from core.comparator.p5_diff import compare_rows


def aggregate(rows: list[dict[str, Any]], memberships: dict[str, list[str]]) -> dict[str, Any]:
    seen: set[str] = set()
    for row in rows:
        members = memberships.get(row["case_id"])
        if members is None or len(members) != len(set(members)) or seen.intersection(members):
            return {"status": "NON_ADDITIVE"}
        seen.update(members)
    totals: dict[str, Any] = {}
    for field in MONEY_SCALES:
        values = [row["facts"].get(field) for row in rows]
        totals[field] = (
            None
            if not values or any(v is None for v in values)
            else str(sum((Decimal(v) for v in values), Decimal(0)))
        )
    return {"status": "ADDITIVE", "totals": totals}


def three_way_diff(
    *,
    sql_rows: list[dict[str, Any]],
    flink_rows: list[dict[str, Any]],
    oracle_rows: list[dict[str, Any]],
    memberships: dict[str, list[str]],
) -> dict[str, Any]:
    pairs = {
        "sql_flink": compare_rows(sql_rows, flink_rows),
        "sql_oracle": compare_rows(sql_rows, oracle_rows),
        "flink_oracle": compare_rows(flink_rows, oracle_rows),
    }
    result = {
        "comparison_status": "DIFFERENT" if any(pairs.values()) else "EQUAL",
        "row_diffs": pairs,
        "aggregates": {
            role: aggregate(rows, memberships)
            for role, rows in (("sql", sql_rows), ("flink", flink_rows), ("oracle", oracle_rows))
        },
    }
    result["business_diff_sha256"] = canonical_sha256(result)
    return result
