"""Independent stdlib selection from raw observations and pinned membership."""

from datetime import UTC, datetime
from typing import Any


def _time(value: str) -> datetime:
    result = datetime.fromisoformat(value)
    if result.tzinfo is None:
        raise ValueError("timezone required")
    return result.astimezone(UTC)


def select_history(
    history: list[dict[str, Any]], cut: dict[str, Any]
) -> tuple[list[dict[str, Any]], dict[str, str | None], list[str]]:
    """Do not use production-selected revisions or the pinned anchor results."""
    if cut["attribution_policy"] != "earliest-admitted-app-receipt-v1":
        raise ValueError("unsupported oracle attribution policy")
    members = set(cut["receipt_ids"])
    metadata = cut["metadata_by_receipt_id"]
    admitted = [r for r in history if r["source_receipt_id"] in members]
    if {r["source_receipt_id"] for r in admitted} != members:
        raise ValueError("pinned history is missing receipts")
    latest: dict[tuple[str, str, str], dict[str, Any]] = {}
    for receipt in admitted:
        if receipt["tenant_id"] != cut["tenant_id"] or receipt["origin"] != cut["origin"]:
            raise ValueError("oracle cut scope differs")
        if receipt["source_kind"] != "PROVIDER":
            continue
        rid = receipt["source_receipt_id"]
        info = metadata[rid]
        key = (info["provider_id"], info["provider_account_ref"], receipt["provider_generation_id"])
        rank = (_time(receipt["first_observed_at"]), info["revision_number"])
        previous = latest.get(key)
        if previous is None or rank > (
            _time(previous["first_observed_at"]),
            metadata[previous["source_receipt_id"]]["revision_number"],
        ):
            latest[key] = receipt
    effective: dict[str, str | None] = {}
    unresolved: list[str] = []
    for receipt in latest.values():
        rid = receipt["source_receipt_id"]
        if receipt.get("provider_attempt_id") is None:
            effective[rid] = receipt["occurred_at"]
            unresolved.append(f"{rid}: UNLINKED_PROVIDER_EVIDENCE")
            continue
        anchors = [
            a
            for a in admitted
            if a["source_kind"] == "APP"
            and a.get("provider_attempt_id") == receipt["provider_attempt_id"]
        ]
        anchor = min(
            anchors,
            key=lambda a: (
                _time(a["occurred_at"]),
                _time(a["first_observed_at"]),
                a["source_receipt_id"],
            ),
            default=None,
        )
        effective[rid] = None if anchor is None else anchor["occurred_at"]
        if anchor is None:
            unresolved.append(f"{rid}: MISSING_ADMITTED_APP_ANCHOR")
    selected = [r for r in admitted if r["source_kind"] != "PROVIDER"] + list(latest.values())
    return sorted(selected, key=lambda r: r["source_receipt_id"]), effective, sorted(unresolved)
