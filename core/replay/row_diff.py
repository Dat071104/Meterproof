"""Analytical row diffs are distinct from policy comparability."""

from typing import Any

from core.comparator import differing_business_keys


def row_diff(left: list[dict[str, Any]], right: list[dict[str, Any]]) -> list[dict[str, Any]]:
    a = {(r["origin"], r["case_id"]): r["facts"] for r in left}
    b = {(r["origin"], r["case_id"]): r["facts"] for r in right}
    return [
        {
            "business_key": list(key),
            "changed_fields": differing_business_keys(a.get(key, {}), b.get(key, {})),
            "before": a.get(key),
            "after": b.get(key),
        }
        for key in sorted(set(a) | set(b))
        if a.get(key) != b.get(key)
    ]


def policy_comparability(left: dict[str, Any], right: dict[str, Any]) -> str:
    fields = (
        "tenant_id",
        "origin",
        "billing_period",
        "price_policy_version",
        "price_policy",
        "app_source_snapshot_sha256",
    )
    return "COMPARABLE" if all(left.get(f) == right.get(f) for f in fields) else "NOT_COMPARABLE"
