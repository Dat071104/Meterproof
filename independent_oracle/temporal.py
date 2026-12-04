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
    # Admission belongs to the seal. Correlation derives only from raw bindings.
    anchors: dict[str, dict[str, Any]] = {}
    for app in admitted:
        if app["source_kind"] != "APP":
            continue
        logical = app["logical_request_id"]
        anchor_rank = (
            _time(app["occurred_at"]),
            _time(app["first_observed_at"]),
            app["source_receipt_id"],
        )
        old = anchors.get(logical)
        if old is None or anchor_rank < (
            _time(old["occurred_at"]),
            _time(old["first_observed_at"]),
            old["source_receipt_id"],
        ):
            anchors[logical] = app
    effective: dict[str, str | None] = {
        app["source_receipt_id"]: anchors[app["logical_request_id"]]["occurred_at"]
        for app in admitted
        if app["source_kind"] == "APP"
    }
    unresolved: list[str] = []
    winners = []
    for raw in latest.values():
        receipt = dict(raw)
        rid = receipt["source_receipt_id"]
        if receipt.get("provider_attempt_id") is None:
            binding = metadata[rid]
            matches = [
                app
                for app in admitted
                if app["source_kind"] == "APP"
                and app.get("provider_generation_id") == receipt["provider_generation_id"]
                and metadata[app["source_receipt_id"]]["provider_id"] == binding["provider_id"]
                and metadata[app["source_receipt_id"]]["provider_account_ref"]
                == binding["provider_account_ref"]
            ]
            if matches:
                # The source identity contract admits at most one owner attempt.
                owners = {(a["logical_request_id"], a.get("provider_attempt_id")) for a in matches}
                if len(owners) != 1:
                    raise ValueError("ambiguous account-qualified generation owner")
                receipt["logical_request_id"], receipt["provider_attempt_id"] = next(iter(owners))
        logical = receipt.get("logical_request_id")
        if logical is None:
            effective[rid] = receipt["occurred_at"]
        else:
            anchor = anchors.get(logical)
            effective[rid] = None if anchor is None else anchor["occurred_at"]
            if anchor is None:
                unresolved.append(f"{rid}: MISSING_ADMITTED_APP_ANCHOR")
        winners.append(receipt)
    selected = [r for r in admitted if r["source_kind"] != "PROVIDER"] + winners
    return sorted(selected, key=lambda r: r["source_receipt_id"]), effective, sorted(unresolved)
