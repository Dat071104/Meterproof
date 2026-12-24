"""Map sanitized P1.2 generation snapshots to PROVIDER receipts."""

from __future__ import annotations

import hashlib
import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from core.evidence.adapters.common import (
    AdapterError,
    ExceptionCode,
    build_coverage,
    ensure_coverage_destination_is_distinct,
    read_json_bytes,
    sha256_bytes,
    validate_timestamp,
    write_coverage_json,
)

LOGGER = logging.getLogger(__name__)

_COST_PATTERN = re.compile(r"^(0|[1-9][0-9]{0,11})(\.[0-9]{1,12})?$")


@dataclass(frozen=True)
class ProviderImportResult:
    receipts: tuple[dict[str, Any], ...]
    coverage: dict[str, Any]


def import_openrouter_generation_snapshot(
    snapshot_path: Path,
    *,
    app_observations_path: Path,
    coverage_manifest_path: Path,
    unknown_register_path: Path,
    coverage_path: Path,
) -> ProviderImportResult:
    """Import P1.2's sanitized files; never contact the provider."""
    ensure_coverage_destination_is_distinct(
        coverage_path,
        (
            snapshot_path,
            app_observations_path,
            coverage_manifest_path,
            unknown_register_path,
        ),
    )
    snapshot_bytes, snapshot = read_json_bytes(snapshot_path)
    app_bytes, app_observations = read_json_bytes(app_observations_path)
    manifest_bytes, manifest = read_json_bytes(coverage_manifest_path)
    unknown_bytes, unknown_register = read_json_bytes(unknown_register_path)
    _require_snapshot(snapshot, app_observations, manifest, unknown_register)

    app_links = _app_generation_links(app_observations)
    receipts = tuple(
        _provider_receipt(record, app_links.get(record.get("provider_generation_id")))
        for record in snapshot["records"]
    )
    # P1.2's covered list is the returned set; app captures define expectations.
    expected = sorted(app_links)
    received = [str(receipt["provider_generation_id"]) for receipt in receipts]
    if len(set(received)) != len(received):
        raise AdapterError(ExceptionCode.INVALID_SNAPSHOT)
    if set(manifest["covered_generation_ids"]) != set(received):
        raise AdapterError(ExceptionCode.INVALID_SNAPSHOT)
    exclusions = _unknown_exclusions(unknown_register["unresolved_items"])
    _reconcile_unknown_attempts(app_observations, unknown_register)
    timestamps: list[dict[str, str | None]] = sorted(
        (
            {
                "source_event_id": str(receipt["source_event_id"]),
                "occurred_at": str(receipt["occurred_at"]),
                "first_observed_at": str(receipt["first_observed_at"]),
            }
            for receipt in receipts
        ),
        key=lambda item: (item["source_event_id"], item["first_observed_at"]),
    )
    coverage = build_coverage(
        source_kind="PROVIDER",
        origin="SANDBOX",
        expected_segments=expected,
        received_segments=received,
        exclusions=exclusions,
        source_timestamps=timestamps,
        file_sha256=sha256_bytes(snapshot_bytes),
    )
    coverage["supporting_file_sha256"] = {
        "app_observations": sha256_bytes(app_bytes),
        "coverage_manifest": sha256_bytes(manifest_bytes),
        "unknown_register": sha256_bytes(unknown_bytes),
    }
    write_coverage_json(coverage_path, coverage)
    LOGGER.info(
        "provider snapshot import complete: receipts=%d expected_segments=%d received_segments=%d evidence_state=%s",
        len(receipts),
        len(coverage["segments"]["expected"]),
        len(coverage["segments"]["received"]),
        coverage["evidence_state"],
    )
    return ProviderImportResult(receipts=receipts, coverage=coverage)


def _require_snapshot(
    snapshot: Any, app_observations: Any, manifest: Any, unknown_register: Any
) -> None:
    if (
        not isinstance(snapshot, dict)
        or snapshot.get("schema") != "meterproof.p1.provider-evidence.v1"
        or snapshot.get("origin") != "SANDBOX"
        or snapshot.get("redaction_status") != "SANITIZED"
        or not isinstance(snapshot.get("records"), list)
    ):
        raise AdapterError(ExceptionCode.INVALID_SNAPSHOT)
    if (
        not isinstance(app_observations, dict)
        or app_observations.get("schema") != "meterproof.p1_sandbox_app_observations.v1"
        or app_observations.get("origin") != "SANDBOX"
        or app_observations.get("redaction_status") != "SANITIZED"
        or not isinstance(app_observations.get("observations"), list)
    ):
        raise AdapterError(ExceptionCode.INVALID_SNAPSHOT)
    if (
        not isinstance(manifest, dict)
        or manifest.get("schema") != "meterproof.p1.coverage-manifest.v1"
        or manifest.get("origin") != "SANDBOX"
        or not isinstance(manifest.get("covered_generation_ids"), list)
        or any(not isinstance(item, str) or not item for item in manifest["covered_generation_ids"])
        or len(set(manifest["covered_generation_ids"])) != len(manifest["covered_generation_ids"])
    ):
        raise AdapterError(ExceptionCode.INVALID_SNAPSHOT)
    if (
        not isinstance(unknown_register, dict)
        or unknown_register.get("schema") != "meterproof.p1.unknown-register.v1"
        or unknown_register.get("origin") != "SANDBOX"
        or unknown_register.get("redaction_status") != "SANITIZED"
        or not isinstance(unknown_register.get("unresolved_items"), list)
    ):
        raise AdapterError(ExceptionCode.INVALID_SNAPSHOT)


def _reconcile_unknown_attempts(
    app_observations: Mapping[str, Any], unknown_register: Mapping[str, Any]
) -> None:
    # Check every ID before using values in a set: malformed JSON can contain
    # unhashable objects, which must map to the adapter's snapshot error.
    for observation in app_observations["observations"]:
        receipt = observation["source_receipt"]
        if (
            receipt.get("provider_generation_id") is None
            and receipt.get("outcome") != "REQUEST_INTENT"
        ):
            attempt = receipt.get("provider_attempt_id")
            if not isinstance(attempt, str) or not attempt:
                raise AdapterError(ExceptionCode.INVALID_SNAPSHOT)
    for item in unknown_register["unresolved_items"]:
        if item.get("source_outcome") == "UNKNOWN_PROVIDER_OUTCOME":
            attempt = item.get("provider_attempt_id")
            if not isinstance(attempt, str) or not attempt:
                raise AdapterError(ExceptionCode.INVALID_SNAPSHOT)

    # Intent precedes dispatch and is not an unresolved provider outcome.
    expected = {
        observation["source_receipt"].get("provider_attempt_id")
        for observation in app_observations["observations"]
        if observation["source_receipt"].get("provider_generation_id") is None
        and observation["source_receipt"].get("outcome") != "REQUEST_INTENT"
    }
    registered = [
        item.get("provider_attempt_id")
        for item in unknown_register["unresolved_items"]
        if item.get("source_outcome") == "UNKNOWN_PROVIDER_OUTCOME"
    ]
    if len(set(registered)) != len(registered) or set(registered) != expected:
        raise AdapterError(ExceptionCode.INVALID_SNAPSHOT)


def _app_generation_links(app_observations: Mapping[str, Any]) -> dict[str, dict[str, str]]:
    links: dict[str, dict[str, str]] = {}
    for observation in app_observations["observations"]:
        if (
            not isinstance(observation, Mapping)
            or observation.get("origin") != "SANDBOX"
            or observation.get("redaction_status") != "SANITIZED"
            or not isinstance(observation.get("source_receipt"), Mapping)
        ):
            raise AdapterError(ExceptionCode.INVALID_SNAPSHOT)
        receipt = observation["source_receipt"]
        if (
            receipt.get("source_kind") != "APP"
            or receipt.get("origin") != "SANDBOX"
            or receipt.get("redaction_status") != "SANITIZED"
            or receipt.get("outcome") != observation.get("outcome")
        ):
            raise AdapterError(ExceptionCode.INVALID_SNAPSHOT)
        generation_id = receipt.get("provider_generation_id")
        if generation_id is None:
            continue
        logical_request_id = receipt.get("logical_request_id")
        provider_attempt_id = receipt.get("provider_attempt_id")
        tenant_id = receipt.get("tenant_id")
        if (
            not isinstance(generation_id, str)
            or not generation_id
            or not isinstance(logical_request_id, str)
            or not isinstance(provider_attempt_id, str)
            or not isinstance(tenant_id, str)
            or not tenant_id
        ):
            raise AdapterError(ExceptionCode.INVALID_SNAPSHOT)
        link = {
            "logical_request_id": logical_request_id,
            "provider_attempt_id": provider_attempt_id,
            "tenant_id": tenant_id,
            "occurred_at": validate_timestamp(receipt.get("occurred_at")),
        }
        previous = links.get(generation_id)
        if previous is not None and previous != link:
            raise AdapterError(ExceptionCode.INVALID_SNAPSHOT)
        links[generation_id] = link
    return links


def _provider_receipt(record: Any, app_link: Mapping[str, str] | None) -> dict[str, Any]:
    if not isinstance(record, Mapping) or record.get("origin") != "SANDBOX":
        raise AdapterError(ExceptionCode.INVALID_SNAPSHOT)
    if record.get("redaction_status") != "SANITIZED":
        raise AdapterError(ExceptionCode.INVALID_SNAPSHOT)
    generation_id = record.get("provider_generation_id")
    metadata = record.get("metadata")
    p1_receipt = record.get("source_receipt")
    if (
        not isinstance(generation_id, str)
        or not generation_id
        or not isinstance(metadata, Mapping)
        or not isinstance(p1_receipt, Mapping)
    ):
        raise AdapterError(ExceptionCode.INVALID_SNAPSHOT)

    evidence_id = _generation_evidence_id(generation_id)
    if (
        p1_receipt.get("schema_version") != "1"
        or p1_receipt.get("source_receipt_id") != evidence_id
        or p1_receipt.get("source_event_id") != generation_id
        or p1_receipt.get("source_kind") != "PROVIDER"
        or p1_receipt.get("origin") != "SANDBOX"
        or p1_receipt.get("provider_generation_id") != generation_id
        or p1_receipt.get("redaction_status") != "SANITIZED"
    ):
        raise AdapterError(ExceptionCode.INVALID_SNAPSHOT)

    logical_request_id = record.get("logical_request_id")
    provider_attempt_id = record.get("provider_attempt_id")
    if (
        (logical_request_id is None) != (provider_attempt_id is None)
        or p1_receipt.get("logical_request_id") != logical_request_id
        or p1_receipt.get("provider_attempt_id") != provider_attempt_id
        or (app_link is None and logical_request_id is not None)
        or (
            app_link is not None
            and (
                app_link.get("logical_request_id") != logical_request_id
                or app_link.get("provider_attempt_id") != provider_attempt_id
                or p1_receipt.get("tenant_id") != app_link.get("tenant_id")
            )
        )
    ):
        raise AdapterError(ExceptionCode.INVALID_SNAPSHOT)

    cost_present = "total_cost" in metadata
    cost_text = _exact_cost(metadata["total_cost"]) if cost_present else None
    outcome = "PROVIDER_CONFIRMED_BILLED" if cost_present else "PROVIDER_CONFIRMED_NOT_BILLED"
    evidence_link = evidence_id if cost_present else None
    if (
        p1_receipt.get("outcome") != outcome
        or p1_receipt.get("known_provider_cost_usd") != cost_text
        or p1_receipt.get("provider_amount_evidence_id") != evidence_link
        or record.get("outcome") != outcome
        or record.get("known_provider_cost_usd") != cost_text
        or record.get("snapshot_record_id") != evidence_id
        or record.get("provider_amount_evidence_id") != evidence_link
        or record.get("not_billed_signal") != (None if cost_present else "total_cost_absent")
    ):
        raise AdapterError(ExceptionCode.INVALID_SNAPSHOT)

    created_at = validate_timestamp(metadata.get("created_at"))
    occurred_at = datetime.fromisoformat(created_at).astimezone(UTC)
    first_observed_at = validate_timestamp(p1_receipt.get("first_observed_at"))
    tenant_id = p1_receipt.get("tenant_id")
    billing_period_id = p1_receipt.get("billing_period_id")
    source_reference = p1_receipt.get("source_reference")
    if not all(
        isinstance(value, str) and value
        for value in (tenant_id, billing_period_id, source_reference)
    ):
        raise AdapterError(ExceptionCode.INVALID_SNAPSHOT)

    return {
        "schema_version": "1",
        "source_receipt_id": evidence_id,
        "source_event_id": generation_id,
        "origin": "SANDBOX",
        "source_kind": "PROVIDER",
        "tenant_id": tenant_id,
        "logical_request_id": logical_request_id,
        "provider_attempt_id": provider_attempt_id,
        "provider_generation_id": generation_id,
        "occurred_at": occurred_at.isoformat().replace("+00:00", "Z"),
        "first_observed_at": first_observed_at,
        "outcome": outcome,
        "known_provider_cost_usd": cost_text,
        "provider_amount_evidence_id": evidence_link,
        "billing_period_id": billing_period_id,
        "source_reference": source_reference,
        "redaction_status": "SANITIZED",
    }


def _exact_cost(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, (str, Decimal, int)):
        raise AdapterError(ExceptionCode.INVALID_DECIMAL)
    try:
        amount = Decimal(value) if isinstance(value, (str, int)) else value
    except InvalidOperation as exc:
        raise AdapterError(ExceptionCode.INVALID_DECIMAL) from exc
    rendered = format(amount, "f")
    if not amount.is_finite() or amount < 0 or not _COST_PATTERN.fullmatch(rendered):
        raise AdapterError(ExceptionCode.INVALID_DECIMAL)
    return rendered


def _generation_evidence_id(generation_id: str) -> str:
    digest = hashlib.sha256(generation_id.encode("utf-8")).hexdigest()
    return f"p1.2-generation-{digest}"


def _unknown_exclusions(unresolved_items: list[Any]) -> list[dict[str, Any]]:
    exclusions: list[dict[str, Any]] = []
    for item in unresolved_items:
        if not isinstance(item, Mapping) or item.get("resolution") != "UNDETERMINED":
            raise AdapterError(ExceptionCode.INVALID_SNAPSHOT)
        case_id = item.get("case_id")
        logical_request_id = item.get("logical_request_id")
        provider_attempt_id = item.get("provider_attempt_id")
        generation_id = item.get("provider_generation_id")
        if (
            not isinstance(case_id, str)
            or not case_id
            or item.get("origin") != "SANDBOX"
            or item.get("redaction_status") != "SANITIZED"
            or item.get("known_provider_cost_usd") is not None
            or (logical_request_id is not None and not isinstance(logical_request_id, str))
            or (provider_attempt_id is not None and not isinstance(provider_attempt_id, str))
            or (generation_id is not None and not isinstance(generation_id, str))
        ):
            raise AdapterError(ExceptionCode.INVALID_SNAPSHOT)
        source_outcome = item.get("source_outcome")
        if source_outcome == "UNKNOWN_PROVIDER_OUTCOME":
            if (
                generation_id is not None
                or not isinstance(logical_request_id, str)
                or not isinstance(provider_attempt_id, str)
            ):
                raise AdapterError(ExceptionCode.INVALID_SNAPSHOT)
            code = ExceptionCode.UNKNOWN_PROVIDER_OUTCOME
            reason = "Provider outcome is unresolved without a documented generation ID."
        elif source_outcome == "PROVIDER_METADATA_NOT_FOUND":
            if (
                not isinstance(generation_id, str)
                or logical_request_id is not None
                or provider_attempt_id is not None
            ):
                raise AdapterError(ExceptionCode.INVALID_SNAPSHOT)
            code = ExceptionCode.PROVIDER_METADATA_NOT_FOUND
            reason = "Provider metadata was not found; no receipt or amount is inferred."
        else:
            raise AdapterError(ExceptionCode.INVALID_SNAPSHOT)
        exclusions.append(
            {
                "case_id": case_id,
                "provider_attempt_id": provider_attempt_id,
                "provider_generation_id": generation_id,
                "exception_code": code.value,
                "reason": reason,
                "evidence_state": "UNDETERMINED",
            }
        )
    return exclusions
