"""Origin-qualified canonical field differences, preserving missing versus NULL."""

import json
from typing import Any

from core.comparator import canonical_json_bytes


def _index(rows: list[dict[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
    result = {}
    for row in rows:
        key = (row["origin"], row["case_id"])
        if key in result:
            raise ValueError("duplicate candidate business key")
        result[key] = json.loads(canonical_json_bytes(row["facts"]))
    return result


def compare_rows(left: list[dict[str, Any]], right: list[dict[str, Any]]) -> list[dict[str, Any]]:
    a, b = _index(left), _index(right)
    changes = []
    for key in sorted(a.keys() | b.keys()):
        if key not in a or key not in b:
            changes.append(
                {
                    "origin": key[0],
                    "case_id": key[1],
                    "field": "candidate",
                    "left": {"present": key in a},
                    "right": {"present": key in b},
                }
            )
            continue
        for field in sorted(a[key].keys() | b[key].keys()):
            av = {"present": field in a[key]}
            bv = {"present": field in b[key]}
            if field in a[key]:
                av["value"] = a[key][field]
            if field in b[key]:
                bv["value"] = b[key][field]
            if (
                canonical_json_bytes({field: av.get("value")})
                != canonical_json_bytes({field: bv.get("value")})
                or av["present"] != bv["present"]
            ):
                changes.append(
                    {"origin": key[0], "case_id": key[1], "field": field, "left": av, "right": bv}
                )
    return changes
