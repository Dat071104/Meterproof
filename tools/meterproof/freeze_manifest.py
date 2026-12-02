"""Freeze a tenant-scoped P2 source cut for independent batch and oracle replay."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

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


@dataclass(frozen=True)
class FrozenManifest:
    manifest: dict[str, Any]
    oracle_receipt_export: dict[str, Any]


def canonical_manifest_sha256(manifest: Mapping[str, Any]) -> str:
    """Hash a manifest as sorted, compact JSON, excluding its digest field."""
    payload = {key: value for key, value in manifest.items() if key != "manifest_sha256"}
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode(
        "utf-8"
    )
    return hashlib.sha256(encoded).hexdigest()


def verify_manifest_sha256(manifest: Mapping[str, Any]) -> str:
    """Verify that a sidecar's digest covers every field, including per-case exclusions."""
    expected = manifest.get("manifest_sha256")
    if not isinstance(expected, str) or _SHA256_RE.fullmatch(expected) is None:
        raise ManifestIntegrityError("manifest SHA-256 is missing or malformed")
    actual = canonical_manifest_sha256(manifest)
    if actual != expected:
        raise ManifestIntegrityError("manifest SHA-256 does not match canonical JSON")
    return expected


def dbt_vars_for_manifest(manifest: Mapping[str, Any]) -> dict[str, Any]:
    """Verify an immutable manifest before constructing Dbt's sidecar variables."""
    verify_manifest_sha256(manifest)
    if manifest.get("schema") != "meterproof.p2.source-manifest.v1":
        raise ManifestIntegrityError("unsupported source manifest schema")
    tenant_id = manifest.get("tenant_id")
    run_id = manifest.get("run_id")
    case_ids = manifest.get("candidate_receipt_ids")
    exclusions = manifest.get("candidate_source_exclusions")
    if (
        not isinstance(tenant_id, str)
        or not tenant_id
        or not isinstance(run_id, str)
        or not run_id
        or not isinstance(case_ids, dict)
        or not case_ids
        or not isinstance(exclusions, dict)
        or set(exclusions) != set(case_ids)
    ):
        raise ManifestIntegrityError("manifest candidate scope is invalid")
    for case_id, receipt_ids in case_ids.items():
        if not isinstance(case_id, str) or not case_id:
            raise ManifestIntegrityError("manifest candidate case is invalid")
        if (
            not isinstance(receipt_ids, list)
            or not receipt_ids
            or any(not isinstance(item, str) or not item for item in receipt_ids)
        ):
            raise ManifestIntegrityError("manifest candidate receipt IDs are invalid")
        scoped_exclusions = exclusions[case_id]
        if not isinstance(scoped_exclusions, list) or any(
            not isinstance(item, str) or not item for item in scoped_exclusions
        ):
            raise ManifestIntegrityError("manifest candidate exclusions are invalid")

    return {
        "manifest_tenant_id": tenant_id,
        "manifest_run_id": run_id,
        "source_manifest": dict(manifest),
    }


def freeze_manifest(
    connection: psycopg.Connection[Any],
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
    sql_model_vars: Mapping[str, Any] | None = None,
    correction_window_policy: str = CORRECTION_WINDOW_POLICY,
) -> FrozenManifest:
    """Persist a repeatable-read source manifest and export its receipt payloads.

    The caller supplies stable business case-to-receipt links from the fixture
    plan. Receipt bodies and payload hashes are read back from the durable
    outbox/source tables inside one PostgreSQL snapshot.
    """
    _validate_request(
        tenant_id=tenant_id,
        run_id=run_id,
        billing_period=billing_period,
        origin=origin,
        as_known_at=as_known_at,
        price_policy_version=price_policy_version,
        candidate_receipt_ids=candidate_receipt_ids,
        candidate_source_exclusions=candidate_source_exclusions,
        sql_git_sha=sql_git_sha,
        oracle_fixture_sha256=oracle_fixture_sha256,
        sql_model_vars=sql_model_vars,
        correction_window_policy=correction_window_policy,
    )
    cutoff = _parse_timestamp(as_known_at)
    canonical_cutoff = _format_timestamp(cutoff)
    case_receipt_ids = {
        case_id: sorted(set(receipt_ids)) for case_id, receipt_ids in candidate_receipt_ids.items()
    }
    all_candidate_ids = sorted(
        {item for receipt_ids in case_receipt_ids.values() for item in receipt_ids}
    )
    declared_exclusions = {
        case_id: sorted(set(items)) for case_id, items in candidate_source_exclusions.items()
    }

    with connection.transaction():
        connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        snapshot_row = connection.execute(
            "SELECT txid_current_snapshot()::text AS snapshot, pg_current_wal_lsn()::text AS lsn"
        ).fetchone()
        if snapshot_row is None:
            raise ManifestError("could not capture PostgreSQL source snapshot")
        snapshot_id, postgres_lsn = snapshot_row

        with connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                "SELECT receipt.source_receipt_id, receipt.source_event_id, "
                "receipt.payload_sha256 AS receipt_payload_sha256, receipt.origin, "
                "receipt.source_kind, receipt.first_observed_at, receipt.occurred_at, "
                "receipt.billing_period_id, receipt.logical_request_id, "
                "receipt.provider_attempt_id, receipt.provider_generation_id, receipt.outcome, "
                "receipt.provider_id, receipt.provider_account_ref, event.payload, "
                "event.payload_sha256 AS outbox_payload_sha256, event.status, "
                "event.invoice_import_id, invoice.export_sha256, observation.provider_id AS observation_provider_id, "
                "observation.provider_account_ref AS observation_account_ref, "
                "observation.provider_generation_id AS observation_generation_id "
                "FROM meterproof.source_receipts AS receipt "
                "JOIN meterproof.outbox_events AS event "
                "ON event.tenant_id = receipt.tenant_id "
                "AND event.source_kind = receipt.source_kind "
                "AND event.source_event_id = receipt.source_event_id "
                "LEFT JOIN meterproof.invoice_imports AS invoice "
                "ON invoice.tenant_id = event.tenant_id "
                "AND invoice.invoice_import_id = event.invoice_import_id "
                "LEFT JOIN meterproof.provider_observations AS observation "
                "ON observation.tenant_id = receipt.tenant_id "
                "AND observation.source_receipt_id = receipt.source_receipt_id "
                "WHERE receipt.tenant_id = %s AND receipt.source_receipt_id = ANY(%s)",
                (tenant_id, all_candidate_ids),
            )
            rows = cursor.fetchall()
            policy = connection.execute(
                "SELECT currency, unit_price_usd, rounding_mode, effective_from "
                "FROM meterproof.price_policies "
                "WHERE tenant_id = %s AND price_policy_version = %s",
                (tenant_id, price_policy_version),
            ).fetchone()
            if policy is None:
                raise ManifestError("pinned price policy is absent for the tenant")

            by_id = {row["source_receipt_id"]: row for row in rows}
            if set(by_id) != set(all_candidate_ids):
                raise ManifestError(
                    "manifest candidate receipt set does not match persisted receipts"
                )
            for receipt_id, row in by_id.items():
                _validate_persisted_receipt(
                    row,
                    receipt_id=receipt_id,
                    tenant_id=tenant_id,
                    origin=origin,
                    billing_period_id=billing_period["billing_period_id"],
                )

        payload_sha256_by_receipt_id = {
            receipt_id: str(by_id[receipt_id]["receipt_payload_sha256"])
            for receipt_id in all_candidate_ids
        }
        admitted_ids = sorted(
            receipt_id
            for receipt_id in all_candidate_ids
            if _parse_timestamp(by_id[receipt_id]["payload"]["first_observed_at"]) <= cutoff
        )
        # v1 stores generation IDs without bindings; reject ambiguous admitted cuts.
        generation_bindings: dict[str, tuple[str, str]] = {}
        for receipt_id in admitted_ids:
            row = by_id[receipt_id]
            generation_id = row["provider_generation_id"]
            if generation_id is None:
                continue
            binding = (row["provider_id"], row["provider_account_ref"])
            if generation_bindings.setdefault(generation_id, binding) != binding:
                raise ManifestError("generation id appears under multiple provider bindings")
        app_source_cut = {
            "as_known_at": canonical_cutoff,
            "receipt_ids": admitted_ids,
            "payload_sha256_by_receipt_id": payload_sha256_by_receipt_id,
            "postgres_snapshot_cut": snapshot_id,
            "postgres_lsn": postgres_lsn,
        }
        app_snapshot_sha256 = hashlib.sha256(_canonical_json_bytes(app_source_cut)).hexdigest()

        app_generation_ids = sorted(
            {
                str(row["payload"]["provider_generation_id"])
                for row in by_id.values()
                if row["payload"].get("source_kind") == "APP"
                and row["payload"].get("provider_generation_id") is not None
                and _parse_timestamp(row["payload"]["first_observed_at"]) <= cutoff
            }
        )
        provider_generation_ids = sorted(
            {
                str(row["payload"]["provider_generation_id"])
                for row in by_id.values()
                if row["payload"].get("source_kind") == "PROVIDER"
                and row["payload"].get("provider_generation_id") is not None
                and _parse_timestamp(row["payload"]["first_observed_at"]) <= cutoff
            }
        )
        unknown_attempt_ids = sorted(
            {
                str(row["payload"]["provider_attempt_id"])
                for row in by_id.values()
                if row["payload"].get("source_kind") == "APP"
                and row["payload"].get("outcome") == "UNKNOWN_PROVIDER_OUTCOME"
                and row["payload"].get("provider_attempt_id") is not None
                and _parse_timestamp(row["payload"]["first_observed_at"]) <= cutoff
            }
        )
        unlinked_provider_ids = sorted(
            {
                str(row["payload"]["provider_generation_id"])
                for row in by_id.values()
                if row["payload"].get("source_kind") == "PROVIDER"
                and row["payload"].get("provider_generation_id") is not None
                and row["payload"].get("provider_attempt_id") is None
                and _parse_timestamp(row["payload"]["first_observed_at"]) <= cutoff
            }
        )
        account_bindings = sorted(
            {
                (str(row["provider_id"]), str(row["provider_account_ref"]))
                for row in by_id.values()
                if row["payload"].get("source_kind") == "PROVIDER"
                and row["payload"].get("provider_generation_id") is not None
            }
        )
        external_provider_scope = {
            "expected_generation_ids": app_generation_ids,
            "retrieved_generation_ids": provider_generation_ids,
            "missing_generation_ids": sorted(
                set(app_generation_ids) - set(provider_generation_ids)
            ),
            "unknown_attempt_ids": unknown_attempt_ids,
            "unlinked_provider_generation_ids": unlinked_provider_ids,
            "provider_account_bindings": [
                {"provider_id": provider_id, "provider_account_ref": account_ref}
                for provider_id, account_ref in account_bindings
            ],
        }

        invoice_import_ids = sorted(
            {
                str(row["invoice_import_id"])
                for row in by_id.values()
                if row["payload"].get("source_kind") == "INVOICE"
                and row["invoice_import_id"] is not None
            }
        )
        invoice_scope = {
            "import_ids": invoice_import_ids,
            "export_sha256_by_import_id": {
                invoice_import_id: next(
                    str(row["export_sha256"])
                    for row in by_id.values()
                    if row["invoice_import_id"] == invoice_import_id
                )
                for invoice_import_id in invoice_import_ids
            },
        }

        late_invoice_exclusions = [
            _late_exclusion(row, canonical_cutoff)
            for row in by_id.values()
            if row["payload"].get("source_kind") == "INVOICE"
            and _parse_timestamp(row["payload"]["first_observed_at"]) > cutoff
        ]
        exclusions = sorted(
            {item for items in declared_exclusions.values() for item in items}
            | set(late_invoice_exclusions)
        )
        policy_currency, policy_unit_price, policy_rounding, policy_effective_from = policy
        if policy_currency != "USD" or policy_rounding != "ROUND_HALF_EVEN":
            raise ManifestError("pinned P2 policy must use USD and ROUND_HALF_EVEN")
        if billing_period.get("time_zone") != "UTC":
            raise ManifestError("P2 replay manifests require UTC billing periods")

        created_at = _format_timestamp(datetime.now(UTC))
        model_vars = dict(sql_model_vars or {})
        manifest: dict[str, Any] = {
            "schema": "meterproof.p2.source-manifest.v1",
            "tenant_id": tenant_id,
            "run_id": run_id,
            "billing_period_id": billing_period["billing_period_id"],
            "billing_period": dict(billing_period),
            "origin": origin,
            "schema_version": "1",
            "price_policy_version": price_policy_version,
            "price_policy": {
                "currency": policy_currency,
                "unit_price_usd": format(policy_unit_price, ".12f"),
                "rounding_mode": policy_rounding,
                "effective_from": _format_timestamp(policy_effective_from),
            },
            "money_currency": policy_currency,
            "money_rounding_mode": policy_rounding,
            "money_precision": "NUMERIC(24,12)",
            "time_zone": billing_period["time_zone"],
            "as_known_at": canonical_cutoff,
            "postgres_snapshot_cut": snapshot_id,
            "postgres_lsn": postgres_lsn,
            "app_source_snapshot_sha256": app_snapshot_sha256,
            "app_source_cut": app_source_cut,
            "receipt_ids": admitted_ids,
            "payload_sha256_by_receipt_id": payload_sha256_by_receipt_id,
            "candidate_receipt_ids": case_receipt_ids,
            "candidate_source_exclusions": declared_exclusions,
            "external_provider_scope": external_provider_scope,
            "invoice_scope": invoice_scope,
            "source_exclusions": exclusions,
            "sql_git_sha": sql_git_sha,
            "sql_model_vars": model_vars,
            "flink_git_sha": None,
            "flink_artifact_sha256": None,
            "oracle_fixture_sha256": oracle_fixture_sha256,
            "kafka_offset_vector": [],
            "correction_window_policy": correction_window_policy,
            "previous_publication_id": None,
            "created_at": created_at,
        }
        manifest["manifest_sha256"] = canonical_manifest_sha256(manifest)
        verify_manifest_sha256(manifest)

        connection.execute(
            "INSERT INTO meterproof.source_manifests "
            "(tenant_id, run_id, billing_period_id, origin, manifest_sha256, "
            "app_source_snapshot_sha256, app_source_cut, external_provider_scope, invoice_scope, "
            "source_exclusions, price_policy_version, money_currency, money_rounding_mode, time_zone, "
            "sql_git_sha, flink_git_sha, flink_artifact_sha256, oracle_fixture_sha256, "
            "correction_window_policy, kafka_offset_vector) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NULL, NULL, %s, %s, %s) "
            "ON CONFLICT (tenant_id, run_id) DO NOTHING",
            (
                tenant_id,
                run_id,
                billing_period["billing_period_id"],
                origin,
                manifest["manifest_sha256"],
                app_snapshot_sha256,
                Jsonb(app_source_cut),
                Jsonb(external_provider_scope),
                Jsonb(invoice_scope),
                Jsonb(exclusions),
                price_policy_version,
                policy_currency,
                policy_rounding,
                billing_period["time_zone"],
                sql_git_sha,
                oracle_fixture_sha256,
                correction_window_policy,
                Jsonb([]),
            ),
        )
        existing_manifest = connection.execute(
            "SELECT manifest_sha256 FROM meterproof.source_manifests "
            "WHERE tenant_id = %s AND run_id = %s",
            (tenant_id, run_id),
        ).fetchone()
        if existing_manifest != (manifest["manifest_sha256"],):
            raise ManifestConflict("run_id already maps to different immutable manifest bytes")

        oracle_receipt_export = {
            "schema": "meterproof.p2.oracle-receipt-export.v1",
            "manifest_sha256": manifest["manifest_sha256"],
            "tenant_id": tenant_id,
            "run_id": run_id,
            "candidate_receipt_ids": case_receipt_ids,
            "payload_sha256_by_receipt_id": payload_sha256_by_receipt_id,
            "receipts_by_id": {
                receipt_id: by_id[receipt_id]["payload"] for receipt_id in all_candidate_ids
            },
        }

    return FrozenManifest(manifest=manifest, oracle_receipt_export=oracle_receipt_export)


def _load_request(path_value: str | Path, project_root: Path) -> dict[str, Any]:
    request_path = _require_external_path(path_value, project_root)
    try:
        request = json.loads(request_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ManifestError("manifest request file cannot be read as JSON") from exc
    if not isinstance(request, dict):
        raise ManifestError("manifest request must be a JSON object")
    return request


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request-json", required=True)
    parser.add_argument("--manifest-output", required=True)
    parser.add_argument("--oracle-export-output", required=True)
    args = parser.parse_args(argv)
    project_root = Path(__file__).resolve().parents[2]

    database_url = os.getenv("METERPROOF_DATABASE_URL")
    if not database_url:
        parser.error("METERPROOF_DATABASE_URL must point to the local database")
    database_url = database_url.replace("postgresql+psycopg://", "postgresql://", 1)
    request = _load_request(args.request_json, project_root)
    try:
        with psycopg.connect(database_url) as connection:
            frozen = freeze_manifest(connection, **request)
        write_manifest_outputs(
            frozen,
            manifest_path=args.manifest_output,
            oracle_export_path=args.oracle_export_output,
            project_root=project_root,
        )
    except (ManifestError, psycopg.Error) as exc:
        print(f"manifest freeze failed: {type(exc).__name__}", file=sys.stderr)
        return 1
    print(
        f"manifest_sha256={frozen.manifest['manifest_sha256']} "
        f"cases={len(frozen.manifest['candidate_receipt_ids'])} "
        f"receipts={len(frozen.manifest['receipt_ids'])}"
    )
    return 0


def write_manifest_outputs(
    frozen: FrozenManifest,
    *,
    manifest_path: str | Path,
    oracle_export_path: str | Path,
    project_root: str | Path,
) -> None:
    root = Path(project_root).resolve(strict=True)
    manifest_target = _require_external_path(manifest_path, root)
    oracle_target = _require_external_path(oracle_export_path, root)
    if manifest_target == oracle_target:
        raise ManifestError("manifest and oracle export paths must differ")
    _write_json(manifest_target, frozen.manifest)
    _write_json(oracle_target, frozen.oracle_receipt_export)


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
    if receipt_period is not None and receipt_period != billing_period_id:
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


if __name__ == "__main__":
    raise SystemExit(main())
