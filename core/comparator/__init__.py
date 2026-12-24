"""Canonical comparison primitives shared by candidate exporters and P1 tooling."""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal, InvalidOperation
from typing import Any

MONEY_SCALES = {
    "customer_charge_usd": 2,
    "known_provider_spend_usd": 12,
    "unattributed_known_spend_usd": 12,
    "invoice_amount_usd": 12,
    "invoice_delta": 12,
}
_UNORDERED_TEXT_ARRAYS = {
    "provider_generation_ids_counted",
    "counted_invoice_source_event_ids",
    "source_exclusions",
    "unresolved_items",
}


def _normalize(value: Any, field: str | None = None) -> Any:
    scale = _money_scale(field)
    if scale is not None and value is not None:
        if not isinstance(value, str):
            raise TypeError(f"money field {field} must be a decimal string or null")
        try:
            amount = Decimal(value)
        except InvalidOperation as exc:
            raise ValueError(f"money field {field} is not a Decimal string") from exc
        if not amount.is_finite():
            raise ValueError(f"money field {field} must be finite")
        quantum = Decimal(1).scaleb(-scale)
        canonical_amount = amount.quantize(quantum)
        if canonical_amount != amount:
            raise ValueError(f"money field {field} exceeds its DOMAIN_SPEC D5 scale")
        return f"{canonical_amount:.{scale}f}"
    if isinstance(value, dict):
        return {key: _normalize(value[key], key) for key in sorted(value)}
    if isinstance(value, list):
        normalized_items = [_normalize(item) for item in value]
        if field in _UNORDERED_TEXT_ARRAYS:
            if not all(isinstance(item, str) for item in normalized_items):
                raise TypeError(f"unordered array {field} must contain strings")
            return sorted(normalized_items)
        return normalized_items
    return value


def _money_scale(field: str | None) -> int | None:
    if field is None:
        return None
    return MONEY_SCALES.get(field)


def canonical_json_bytes(value: Any) -> bytes:
    """Canonical sorted-key UTF-8 JSON using DOMAIN_SPEC D5 money scales."""
    normalized = _normalize(value)
    return json.dumps(
        normalized,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def canonical_sha256(value: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def differing_business_keys(left: dict[str, Any], right: dict[str, Any]) -> list[str]:
    """Return exact differing fact keys after deterministic canonicalization."""
    left_value = _normalize(left)
    right_value = _normalize(right)
    differing: set[str] = set()

    def walk(a: Any, b: Any, path: tuple[str, ...]) -> None:
        if isinstance(a, dict) and isinstance(b, dict):
            for key in sorted(set(a) | set(b)):
                if key not in a or key not in b:
                    differing.add(".".join((*path, key)))
                else:
                    walk(a[key], b[key], (*path, key))
        elif a != b:
            differing.add(".".join(path) or "candidate")

    walk(left_value, right_value, ())
    return sorted(differing)


def compare_candidates(
    left: list[dict[str, Any]],
    right: list[dict[str, Any]],
    left_manifest_sha256: str,
    right_manifest_sha256: str,
) -> tuple[str, list[str]]:
    """Compare candidate outputs only after confirming the manifest identity."""
    if left_manifest_sha256 != right_manifest_sha256:
        return "NOT_COMPARABLE", []
    left_by_id = {row["case_id"]: row for row in left}
    right_by_id = {row["case_id"]: row for row in right}
    if set(left_by_id) != set(right_by_id):
        return "DIFFERENT", sorted(
            {f"missing_case:{case_id}" for case_id in set(left_by_id) - set(right_by_id)}
            | {f"unexpected_case:{case_id}" for case_id in set(right_by_id) - set(left_by_id)}
        )

    differing: set[str] = set()
    for case_id in sorted(left_by_id):
        left_row = left_by_id[case_id]
        right_row = right_by_id[case_id]
        if left_row.get("origin") != right_row.get("origin"):
            differing.add("origin" if len(left_by_id) == 1 else f"{case_id}.origin")
        keys = differing_business_keys(left_row["facts"], right_row["facts"])
        differing.update(keys if len(left_by_id) == 1 else (f"{case_id}.{key}" for key in keys))
    return ("DIFFERENT", sorted(differing)) if differing else ("EQUAL", [])


__all__ = [
    "MONEY_SCALES",
    "canonical_json_bytes",
    "canonical_sha256",
    "compare_candidates",
    "differing_business_keys",
]
