"""Freeze a tenant-scoped P2 source cut for independent batch and oracle replay."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from core.replay.temporal import capture_cut
from tools.meterproof.manifest_support import (
    _SHA256_RE,
    CORRECTION_WINDOW_POLICY,
    ManifestConflict,
    ManifestError,
    ManifestIntegrityError,
    _canonical_json_bytes,
    _format_timestamp,
    _late_exclusion,
    _parse_timestamp,
    _require_external_path,
    _validate_persisted_receipt,
    _validate_request,
    _write_json,
)


@dataclass(frozen=True)
class FrozenManifest:
    manifest: dict[str, Any]
    oracle_receipt_export: dict[str, Any]
    snapshot_export: dict[str, Any] | None = None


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
    include_snapshot: bool = False,
    parent_bundle_digest: str | None = None,
) -> FrozenManifest:
    """Persist a repeatable-read source manifest and export its receipt payloads.

    The caller supplies stable business case-to-receipt links from the fixture
    plan. Receipt bodies and payload hashes are read back from the durable
    outbox/source tables inside one PostgreSQL snapshot.
    """
    if parent_bundle_digest is not None and _SHA256_RE.fullmatch(parent_bundle_digest) is None:
        raise ManifestError("parent bundle digest must be a lowercase SHA-256")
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
                "event.invoice_import_id, invoice.export_sha256, invoice.coverage_evidence, observation.provider_id AS observation_provider_id, "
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
        pinned_cut = capture_cut(
            connection,
            tenant_id=tenant_id,
            origin=origin,
            as_known_at=canonical_cutoff,
            receipt_ids=all_candidate_ids,
        )
        if pinned_cut["receipt_ids"] != admitted_ids:
            raise ManifestError("server admission membership differs from the requested cut")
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
            "pinned_cut": pinned_cut,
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
        # Preserve every observation in the cut; coverage reflects current revisions.
        from core.replay.temporal import select_provider_evidence

        current_provider = select_provider_evidence(connection, pinned_cut)
        current_rows = [by_id[item["source_receipt_id"]] for item in current_provider]
        resolved_attempts = {
            row["provider_attempt_id"]
            for row in current_rows
            if row["provider_attempt_id"] is not None
            and pinned_cut["anchor_receipt_ids"].get(row["source_receipt_id"]) is not None
        }
        unknown_attempt_ids = sorted(set(unknown_attempt_ids) - resolved_attempts)
        unlinked_provider_ids = sorted(
            {
                row["provider_generation_id"]
                for row in current_rows
                if row["provider_attempt_id"] is None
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
        from tools.meterproof.invoice_population import invoice_population, period_invoice_imports

        invoice_scope = {
            "event_ids_by_import_id": invoice_population(
                connection, tenant_id, origin, canonical_cutoff, invoice_import_ids
            ),
            "import_ids": invoice_import_ids,
            "period_import_ids": period_invoice_imports(
                connection,
                tenant_id,
                origin,
                billing_period["billing_period_id"],
                canonical_cutoff,
            ),
            "coverage_by_import_id": {
                import_id: next(
                    row["coverage_evidence"]
                    for row in by_id.values()
                    if row["invoice_import_id"] == import_id
                )
                for import_id in invoice_import_ids
            },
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
        if parent_bundle_digest is not None:
            manifest["parent_bundle_digest"] = parent_bundle_digest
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
            "pinned_cut": pinned_cut,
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

        snapshot_export = None
        if include_snapshot:
            from core.replay.snapshot_export import export_snapshot

            snapshot_export = export_snapshot(
                connection, tenant_id, all_candidate_ids, run_id, price_policy_version
            )

    return FrozenManifest(
        manifest=manifest,
        oracle_receipt_export=oracle_receipt_export,
        snapshot_export=snapshot_export,
    )


def main(argv: list[str] | None = None) -> int:
    from tools.meterproof.freeze_cli import main as cli_main

    return cli_main(argv)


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


if __name__ == "__main__":
    raise SystemExit(main())
