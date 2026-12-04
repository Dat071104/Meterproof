"""Pure replay of frozen METERPROOF fixture receipts."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from independent_oracle.temporal import select_history

_CUSTOMER_SCALE = Decimal("0.01")
_MONEY_SCALE = Decimal("0.000000000001")
_SOURCE_CUT_RULE = "include source receipts with first_observed_at <= as_known_at"
_MONEY_PATTERN = re.compile(r"(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,12})?\Z")
_APP_OUTCOMES = {
    "REQUEST_INTENT",
    "APP_OBSERVED_SUCCESS",
    "APP_OBSERVED_FAILURE",
    "UNKNOWN_PROVIDER_OUTCOME",
}
_PROVIDER_OUTCOMES = {"PROVIDER_CONFIRMED_BILLED", "PROVIDER_CONFIRMED_NOT_BILLED"}


def replay_manifest(manifest_path: str | Path, project_root: str | Path) -> list[dict[str, Any]]:
    """Verify a frozen fixture manifest and return candidate facts for its cases.

    Expected JSON files are byte-hash checked from the manifest, but never parsed
    or used to produce candidate facts.
    """
    root = Path(project_root).resolve(strict=True)
    manifest_file = _resolve_path(root, manifest_path, allow_absolute=True)
    manifest = _load_json(manifest_file)

    for entry in _require_list(manifest, "source_inputs"):
        _verify_pin(root, entry, "path", "sha256")

    candidates: list[dict[str, Any]] = []
    for entry in _require_list(manifest, "cases"):
        input_file = _verify_pin(root, entry, "input_path", "input_sha256")
        _verify_pin(root, entry, "expected_path", "expected_sha256")
        fixture = _load_json(input_file)
        candidates.extend(replay_fixture(fixture, case_id=_required_text(entry, "case_id")))
    return sorted(candidates, key=lambda item: item["case_id"])


def replay_fixture(fixture: dict[str, Any], *, case_id: str | None = None) -> list[dict[str, Any]]:
    """Reduce one P1 fixture to candidate business facts, without verdicts."""
    policy = _require_object(fixture, "price_policy")
    period = _require_object(fixture, "billing_period")
    source_cut = _require_object(fixture, "source_cut")
    if _required_text(source_cut, "rule") != _SOURCE_CUT_RULE:
        raise ValueError("unsupported source-cut rule")
    as_known_at = _parse_timestamp(_required_text(source_cut, "as_known_at"), "as_known_at")
    start = _parse_timestamp(_required_text(period, "start"), "billing_period.start")
    end = _parse_timestamp(_required_text(period, "end"), "billing_period.end")
    if start >= end:
        raise ValueError("billing period must have start < end")

    unit_price = _parse_money(policy.get("unit_price_usd"), "unit_price_usd")
    if _required_text(policy, "rounding_mode") != "ROUND_HALF_EVEN":
        raise ValueError("the frozen v1 oracle supports only ROUND_HALF_EVEN")

    if "cases" in fixture:
        outputs: list[dict[str, Any]] = []
        for item in _require_list(fixture, "cases"):
            item_receipts = _require_list(item, "receipts")
            outputs.append(
                _replay_case(
                    fixture,
                    item_receipts,
                    _required_text(item, "case_id"),
                    as_known_at,
                    start,
                    end,
                    unit_price,
                    invoice_in_scope=True,
                    invoice_exclusion=None,
                    provider_in_scope=_has_declared_provider_scope(fixture.get("provider_scope")),
                )
            )
        return sorted(outputs, key=lambda item: item["case_id"])

    scope = fixture.get("scope", {})
    if not isinstance(scope, dict):
        raise TypeError("scope must be an object")
    invoice_in_scope = bool(scope.get("invoice_included", True))
    invoice_exclusion = scope.get("invoice_exclusion") if not invoice_in_scope else None
    if invoice_exclusion is not None and not isinstance(invoice_exclusion, str):
        raise ValueError("scope.invoice_exclusion must be text")
    fixture_case_id = case_id or _required_text(fixture, "fixture_id")
    receipts = _require_list(fixture, "receipts")
    provider_in_scope = _has_declared_provider_scope(fixture.get("provider_scope"))
    return [
        _replay_case(
            fixture,
            receipts,
            fixture_case_id,
            as_known_at,
            start,
            end,
            unit_price,
            invoice_in_scope=invoice_in_scope,
            invoice_exclusion=invoice_exclusion,
            provider_in_scope=provider_in_scope,
        )
    ]


def _replay_case(
    fixture: dict[str, Any],
    receipts: list[dict[str, Any]],
    case_id: str,
    as_known_at: datetime,
    start: datetime,
    end: datetime,
    unit_price: Decimal,
    *,
    invoice_in_scope: bool,
    invoice_exclusion: str | None,
    provider_in_scope: bool,
) -> dict[str, Any]:
    period = _require_object(fixture, "billing_period")
    period_id = _required_text(period, "billing_period_id")
    eligible: list[dict[str, Any]] = []
    exclusions: set[str] = set()
    effective: dict[str, str | None] = {}
    temporal_unresolved: list[str] = []
    cut = fixture.get("pinned_cut")
    if cut is not None:
        for receipt in receipts:
            if not isinstance(receipt, dict):
                raise TypeError("each receipt must be an object")
            source_event_id = _required_text(receipt, "source_event_id")
            first_observed_text = _required_text(receipt, "first_observed_at")
            first_observed = _parse_timestamp(first_observed_text, "first_observed_at")
            if first_observed > as_known_at:
                exclusions.add(
                    f"{source_event_id}: first_observed_at {first_observed_text} "
                    f"is after source cut {_format_timestamp(as_known_at)}"
                )
        receipts, effective, temporal_unresolved = select_history(receipts, cut)
    has_in_cut_invoice = False
    has_in_cut_provider = False
    for receipt in receipts:
        if not isinstance(receipt, dict):
            raise TypeError("each receipt must be an object")
        source_event_id = _required_text(receipt, "source_event_id")
        first_observed_text = _required_text(receipt, "first_observed_at")
        first_observed = _parse_timestamp(first_observed_text, "first_observed_at")
        if first_observed > as_known_at:
            exclusions.add(
                f"{source_event_id}: first_observed_at {first_observed_text} "
                f"is after source cut {_format_timestamp(as_known_at)}"
            )
            continue

        if receipt.get("source_kind") == "PROVIDER":
            has_in_cut_provider = True

        receipt_period = receipt.get("billing_period_id")
        if (
            receipt.get("source_kind") == "INVOICE"
            and receipt.get("outcome") == "INVOICE_OBSERVED"
            and (receipt_period is None or receipt_period == period_id)
        ):
            has_in_cut_invoice = True

        occurred_text = effective.get(receipt["source_receipt_id"], receipt["occurred_at"])
        if occurred_text is None:
            # A linked generation with no admitted APP anchor is not priced as zero.
            continue
        occurred_at = _parse_timestamp(occurred_text, "occurred_at")
        if occurred_at < start or occurred_at >= end:
            # Pinned temporal cuts retain cross-period anchors/history. Ordinary
            # half-open period filtering is not evidence incompleteness.
            if cut is None:
                exclusions.add(
                    f"{source_event_id}: occurred_at {occurred_text} is outside billing period "
                    f"[{_format_timestamp(start)},{_format_timestamp(end)})"
                )
            continue
        if (
            receipt["source_kind"] == "INVOICE"
            and receipt_period is not None
            and receipt_period != period_id
        ):
            exclusions.add(
                f"{source_event_id}: billing_period_id {receipt_period} does not match {period_id}"
            )
            continue
        _validate_source_outcome(receipt)
        eligible.append(receipt)

    included = _deduplicate(eligible)
    tenant_ids = {receipt.get("tenant_id") for receipt in included}
    if len(tenant_ids) > 1:
        raise ValueError(f"case {case_id} mixes tenant scopes")

    app_successes = {
        (receipt.get("tenant_id"), _required_text(receipt, "logical_request_id"))
        for receipt in included
        if receipt["source_kind"] == "APP" and receipt["outcome"] == "APP_OBSERVED_SUCCESS"
    }
    billable_units = len(app_successes)
    customer_charge = (unit_price * billable_units).quantize(
        _CUSTOMER_SCALE, rounding=ROUND_HALF_EVEN
    )

    providers = [receipt for receipt in included if receipt["source_kind"] == "PROVIDER"]
    resolution_providers = (
        [
            r
            for r in receipts
            if r["source_kind"] == "PROVIDER"
            and _parse_timestamp(r["first_observed_at"], "first_observed_at") <= as_known_at
        ]
        if cut is not None
        else providers
    )
    linked_attempts = {
        receipt.get("provider_attempt_id")
        for receipt in resolution_providers
        if receipt.get("provider_attempt_id") is not None
    }
    linked_generations = {
        receipt.get("provider_generation_id")
        for receipt in providers
        if receipt.get("provider_generation_id") is not None
    }
    included_ids = {r["source_receipt_id"] for r in included}
    unresolved: set[str] = {
        item
        for item in temporal_unresolved
        if item.split(": ", 1)[0] in included_ids or item.endswith("MISSING_ADMITTED_APP_ANCHOR")
    }
    for receipt in included:
        if (
            receipt["source_kind"] != "APP"
            or receipt["outcome"] != "UNKNOWN_PROVIDER_OUTCOME"
            or receipt.get("provider_attempt_id") in linked_attempts
            or (cut is None and receipt.get("provider_generation_id") in linked_generations)
        ):
            continue
        attempt_id = _required_text(receipt, "provider_attempt_id")
        unknown_generation_id = receipt.get("provider_generation_id")
        reason = (
            "with no provider_generation_id"
            if unknown_generation_id is None
            else "with provider_generation_id "
            f"{unknown_generation_id} but no linked provider receipt"
        )
        if cut is not None:
            text = (
                "with no linked provider receipt"
                if unknown_generation_id is None
                else f"with provider_generation_id {unknown_generation_id} but no linked provider receipt; cost is not inferred"
            )
            unresolved.add(f"{attempt_id}: UNKNOWN_PROVIDER_OUTCOME {text}")
        else:
            unresolved.add(
                f"attempt {attempt_id}: UNKNOWN_PROVIDER_OUTCOME {reason}; cost is not inferred"
            )

    provider_costs: dict[tuple[str, str, str], tuple[Decimal, bool]] = {}
    for receipt in providers:
        generation_id = _required_text(receipt, "provider_generation_id")
        binding = (
            cut["metadata_by_receipt_id"][receipt["source_receipt_id"]]
            if cut is not None
            else receipt.get("provider_binding", {})
        )
        if cut is not None and receipt.get("provider_attempt_id") is None:
            unresolved.add(
                "UNLINKED_PROVIDER_EVIDENCE: provider "
                + binding["provider_id"]
                + ", account "
                + binding["provider_account_ref"]
                + ", generation "
                + generation_id
            )
        if receipt["outcome"] != "PROVIDER_CONFIRMED_BILLED":
            continue
        generation_key = (
            binding.get("provider_id", "legacy"),
            binding.get("provider_account_ref", "legacy"),
            generation_id,
        )
        cost = _parse_money(receipt.get("known_provider_cost_usd"), "known_provider_cost_usd")
        provider_attempt_id = receipt.get("provider_attempt_id")
        logical_id = receipt.get("logical_request_id")
        if (provider_attempt_id is None) != (logical_id is None):
            raise ValueError(
                "provider attempt and logical request must both be linked or both null"
            )
        unattributed = provider_attempt_id is None
        previous = provider_costs.get(generation_key)
        if previous is not None and previous != (cost, unattributed):
            raise ValueError(f"conflicting billed evidence for provider generation {generation_id}")
        provider_costs[generation_key] = (cost, unattributed)

    effective_invoice_in_scope = invoice_in_scope and has_in_cut_invoice
    invoice_receipts = [
        receipt
        for receipt in included
        if effective_invoice_in_scope
        and receipt["source_kind"] == "INVOICE"
        and receipt["outcome"] == "INVOICE_OBSERVED"
    ]
    invoice_total: Decimal | None = None
    if effective_invoice_in_scope:
        invoice_total = sum(
            (
                _parse_money(r.get("invoice_amount_usd"), "invoice_amount_usd")
                for r in invoice_receipts
            ),
            Decimal(0),
        )

    effective_provider_in_scope = provider_in_scope or has_in_cut_provider
    facts: dict[str, Any] = {
        "billable_units": billable_units,
        "customer_charge_usd": _format_money(customer_charge, 2),
        "known_provider_spend_usd": (
            _format_money(sum((item[0] for item in provider_costs.values()), Decimal(0)), 12)
            if effective_provider_in_scope
            and not any(item.endswith("MISSING_ADMITTED_APP_ANCHOR") for item in unresolved)
            else None
        ),
        "invoice_amount_usd": _format_money(invoice_total, 12)
        if invoice_total is not None
        else None,
        "invoice_delta": (
            _format_money(invoice_total - customer_charge, 12)
            if invoice_total is not None
            else None
        ),
        "unresolved_items": sorted(unresolved),
        "source_exclusions": sorted(exclusions),
    }

    if effective_provider_in_scope:
        facts["provider_generation_ids_counted"] = sorted(key[2] for key in provider_costs)
        facts["unattributed_known_spend_usd"] = _format_money(
            sum(
                (cost for cost, is_unattributed in provider_costs.values() if is_unattributed),
                Decimal(0),
            ),
            12,
        )
    if cut is not None:
        facts["counted_invoice_source_event_ids"] = []
    if effective_invoice_in_scope:
        facts["counted_invoice_source_event_ids"] = sorted(
            {_required_text(receipt, "source_event_id") for receipt in invoice_receipts}
        )
    elif invoice_exclusion:
        facts["source_exclusions"] = sorted({*facts["source_exclusions"], invoice_exclusion})

    return {"case_id": case_id, "origin": _required_text(fixture, "origin"), "facts": facts}


def _deduplicate(receipts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for receipt in receipts:
        tenant_id = _required_text(receipt, "tenant_id")
        event_id = _required_text(receipt, "source_event_id")
        _required_text(receipt, "source_receipt_id")
        grouped.setdefault((tenant_id, event_id), []).append(receipt)

    deduplicated: list[dict[str, Any]] = []
    for key in sorted(grouped):
        deliveries = grouped[key]
        first = dict(deliveries[0])
        first.pop("source_receipt_id", None)
        first.pop("first_observed_at", None)
        for delivery in deliveries[1:]:
            comparable = dict(delivery)
            comparable.pop("source_receipt_id", None)
            comparable.pop("first_observed_at", None)
            if comparable != first:
                raise ValueError(f"conflicting deliveries for source event {key[1]}")
        deduplicated.append(
            min(
                deliveries,
                key=lambda item: _parse_timestamp(item["first_observed_at"], "first_observed_at"),
            )
        )
    return deduplicated


def _validate_source_outcome(receipt: dict[str, Any]) -> None:
    source_kind = _required_text(receipt, "source_kind")
    outcome = _required_text(receipt, "outcome")
    valid = (
        source_kind == "APP"
        and outcome in _APP_OUTCOMES
        or source_kind == "PROVIDER"
        and outcome in _PROVIDER_OUTCOMES
        or source_kind == "INVOICE"
        and outcome == "INVOICE_OBSERVED"
    )
    if not valid:
        raise ValueError(f"unsupported source/outcome pair: {source_kind}/{outcome}")


def _parse_money(value: Any, field: str) -> Decimal:
    if not isinstance(value, str):
        raise TypeError(f"{field} must be a decimal string")
    if not _MONEY_PATTERN.fullmatch(value):
        raise ValueError(f"{field} does not match the v1 decimal representation")
    try:
        amount = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError(f"{field} is not a decimal string") from exc
    if not amount.is_finite() or amount < 0:
        raise ValueError(f"{field} must be a finite non-negative amount")
    return amount


def _format_money(value: Decimal, scale: int) -> str:
    quantum = _CUSTOMER_SCALE if scale == 2 else _MONEY_SCALE
    return f"{value.quantize(quantum, rounding=ROUND_HALF_EVEN):.{scale}f}"


def _parse_timestamp(value: str, field: str) -> datetime:
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValueError(f"{field} is not a valid timestamp") from exc
    if parsed.utcoffset() is None:
        raise ValueError(f"{field} must include a timezone")
    return parsed.astimezone(UTC)


def _format_timestamp(value: datetime) -> str:
    formatted = value.isoformat().replace("+00:00", "Z")
    return formatted.replace(".000000Z", "Z")


def _load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise TypeError(f"{path} must contain a JSON object")
    return value


def _has_declared_provider_scope(provider_scope: Any) -> bool:
    """Return True if P1 fixture provider_scope or run-level external_provider_scope is non-empty."""
    if not isinstance(provider_scope, dict):
        return False
    if any(
        key in provider_scope
        for key in ("coverage_note", "declared_scope", "complete_within_fixture")
    ):
        return True
    return any(isinstance(value, list) and len(value) > 0 for value in provider_scope.values())


def _verify_pin(root: Path, entry: dict[str, Any], path_field: str, digest_field: str) -> Path:
    relative_path = _required_text(entry, path_field)
    if Path(relative_path).is_absolute():
        raise ValueError(f"manifest {path_field} must be relative to the project root")
    path = _resolve_path(root, relative_path)
    expected = _required_text(entry, digest_field).lower()
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    if actual != expected:
        raise ValueError(f"SHA-256 mismatch for {relative_path}: expected {expected}, got {actual}")
    return path


def _resolve_path(root: Path, value: str | Path, *, allow_absolute: bool = False) -> Path:
    path = Path(value)
    if path.is_absolute() and not allow_absolute:
        raise ValueError(f"path must be relative to the project root: {path}")
    candidate = (
        path.resolve(strict=True) if path.is_absolute() else (root / path).resolve(strict=True)
    )
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"path escapes the project root: {path}") from exc
    if not candidate.is_file():
        raise ValueError(f"path is not a file: {path}")
    return candidate


def _require_object(value: dict[str, Any], field: str) -> dict[str, Any]:
    item = value.get(field)
    if not isinstance(item, dict):
        raise TypeError(f"{field} must be an object")
    return item


def _require_list(value: dict[str, Any], field: str) -> list[dict[str, Any]]:
    item = value.get(field)
    if not isinstance(item, list):
        raise TypeError(f"{field} must be an array")
    if any(not isinstance(element, dict) for element in item):
        raise TypeError(f"{field} entries must be objects")
    return item


def _required_text(value: dict[str, Any], field: str) -> str:
    item = value.get(field)
    if not isinstance(item, str) or not item:
        raise ValueError(f"{field} must be non-empty text")
    return item
