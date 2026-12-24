"""Source-manifest validation and external-path boundary checks."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from services.ingestion_api.contracts import canonical_payload_sha256

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_GIT_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_ORIGINS = {"PRODUCTION", "PILOT", "SANDBOX", "SYNTHETIC"}
_SOURCE_CUT_RULE = "include source receipts with first_observed_at <= as_known_at"
CORRECTION_WINDOW_POLICY = "first-observed-at-as-known-at-cut-v1"


class ManifestError(ValueError):
    """A requested source cut cannot be frozen consistently."""


class ManifestIntegrityError(ManifestError):
    """A manifest sidecar does not match its canonical SHA-256."""


class ManifestConflict(ManifestError):
    """An immutable manifest identity already exists with different content."""


def _validate_request(
    *,
    tenant_id: str,
    run_id: str,
    billing_period: Mapping[str, str],
    origin: str,
    as_known_at: str,
    price_policy_version: str,
    candidate_receipt_ids: Mapping[str, Sequence[str]],
    candidate_source_exclusions: Mapping[str, Sequence[str]],
    sql_git_sha: str,
    oracle_fixture_sha256: str,
    sql_model_vars: Mapping[str, Any] | None,
    correction_window_policy: str,
) -> None:
    if any(not isinstance(value, str) or not value.strip() for value in (tenant_id, run_id)):
        raise ManifestError("tenant_id and run_id must be non-empty")
    if origin not in _ORIGINS:
        raise ManifestError("origin is not in the v1 origin set")
    if not isinstance(price_policy_version, str) or not price_policy_version:
        raise ManifestError("price_policy_version must be non-empty")
    if correction_window_policy != CORRECTION_WINDOW_POLICY:
        raise ManifestError("unsupported correction_window_policy")
    if _GIT_SHA_RE.fullmatch(sql_git_sha) is None:
        raise ManifestError("sql_git_sha must be a full lowercase Git SHA-1")
    if _SHA256_RE.fullmatch(oracle_fixture_sha256) is None:
        raise ManifestError("oracle_fixture_sha256 must be a lowercase SHA-256")
    _parse_timestamp(as_known_at)
    for field in ("billing_period_id", "start", "end", "time_zone"):
        if not isinstance(billing_period.get(field), str) or not billing_period[field]:
            raise ManifestError(f"billing_period.{field} must be non-empty text")
    start = _parse_timestamp(billing_period["start"])
    end = _parse_timestamp(billing_period["end"])
    if start >= end or billing_period.get("time_zone") != "UTC":
        raise ManifestError("billing period must be a half-open UTC interval")
    if set(candidate_receipt_ids) != set(candidate_source_exclusions) or not candidate_receipt_ids:
        raise ManifestError("every candidate case requires receipt IDs and source exclusions")
    for case_id, receipt_ids in candidate_receipt_ids.items():
        if not isinstance(case_id, str) or not case_id:
            raise ManifestError("candidate case IDs must be non-empty text")
        if not isinstance(receipt_ids, Sequence) or isinstance(receipt_ids, (str, bytes)):
            raise ManifestError("candidate receipt IDs must be arrays")
        if not receipt_ids or any(not isinstance(item, str) or not item for item in receipt_ids):
            raise ManifestError("candidate receipt ID arrays must be non-empty text arrays")
        if len(set(receipt_ids)) != len(receipt_ids):
            raise ManifestError("candidate receipt IDs must be unique within each case")
        exclusions = candidate_source_exclusions[case_id]
        if not isinstance(exclusions, Sequence) or isinstance(exclusions, (str, bytes)):
            raise ManifestError("candidate source exclusions must be arrays")
        if any(not isinstance(item, str) or not item for item in exclusions):
            raise ManifestError("candidate source exclusions must be non-empty text")
    model_vars = dict(sql_model_vars or {})
    if set(model_vars) - {"mp004_wrong_bill_per_attempt"}:
        raise ManifestError("unsupported SQL model variable")
    if "mp004_wrong_bill_per_attempt" in model_vars and not isinstance(
        model_vars["mp004_wrong_bill_per_attempt"], bool
    ):
        raise ManifestError("MP-004 model variable must be boolean")


def _validate_persisted_receipt(
    row: dict[str, Any],
    *,
    receipt_id: str,
    tenant_id: str,
    origin: str,
    billing_period_id: str,
) -> None:
    payload = row.get("payload")
    if not isinstance(payload, dict):
        raise ManifestError("persisted outbox payload is not a receipt object")
    payload_sha256 = canonical_payload_sha256(payload)
    if (
        row["source_receipt_id"] != receipt_id
        or row["origin"] != origin
        or payload.get("tenant_id") != tenant_id
        or payload.get("source_receipt_id") != receipt_id
        or payload.get("source_event_id") != row["source_event_id"]
        or payload.get("source_kind") != row["source_kind"]
        or payload.get("origin") != origin
        or row["receipt_payload_sha256"] != row["outbox_payload_sha256"]
        or payload_sha256 != row["receipt_payload_sha256"]
        or row["status"] != "DONE"
    ):
        raise ManifestError("persisted receipt and outbox identity do not agree")
    if "provider_id" in payload or "provider_account_ref" in payload:
        raise ManifestError("v1 receipt body contains server-derived provider identity")
    receipt_period = payload.get("billing_period_id")
    if (
        row["source_kind"] == "INVOICE"
        and receipt_period is not None
        and receipt_period != billing_period_id
    ):
        raise ManifestError("receipt billing period does not match the manifest")
    payload_first_observed = _parse_timestamp(payload.get("first_observed_at"))
    if payload_first_observed != _ensure_utc(row["first_observed_at"]):
        raise ManifestError("receipt first_observed_at differs from its persisted timestamp")
    if row["source_kind"] == "INVOICE":
        if (
            row["invoice_import_id"] is None
            or row["export_sha256"] is None
            or row["provider_id"] is not None
            or row["provider_account_ref"] is not None
        ):
            raise ManifestError(
                "invoice receipt lacks its import identity or carries provider identity"
            )
    elif row["invoice_import_id"] is not None:
        raise ManifestError("non-invoice receipt links to an invoice import")
    if (
        row["source_kind"] == "PROVIDER"
        and row["provider_generation_id"] is not None
        and (
            row["observation_generation_id"] != row["provider_generation_id"]
            or row["observation_provider_id"] != row["provider_id"]
            or row["observation_account_ref"] != row["provider_account_ref"]
        )
    ):
        raise ManifestError("provider receipt and normalized observation identity differ")


def _late_exclusion(row: dict[str, Any], cutoff_text: str) -> str:
    payload = row["payload"]
    first_observed = payload["first_observed_at"]
    return (
        f"{payload['source_event_id']}: first_observed_at {first_observed} "
        f"is after source cut {cutoff_text}"
    )


def _parse_timestamp(value: Any) -> datetime:
    if not isinstance(value, str):
        raise ManifestError("timestamp must be RFC 3339 text")
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ManifestError("timestamp must be RFC 3339 with an explicit timezone") from exc
    if parsed.utcoffset() is None:
        raise ManifestError("timestamp must include an explicit timezone")
    return parsed.astimezone(UTC)


def _ensure_utc(value: Any) -> datetime:
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ManifestError("database timestamp is not timezone aware")
    return value.astimezone(UTC)


def _format_timestamp(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _require_external_path(value: str | Path, project_root: Path) -> Path:
    path = Path(value).expanduser().resolve()
    try:
        path.relative_to(project_root)
    except ValueError:
        return path
    raise ManifestError("manifest and oracle export files must be outside the repository")


def _write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
