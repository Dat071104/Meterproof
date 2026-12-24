from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection

from tools.meterproof.freeze_manifest import CORRECTION_WINDOW_POLICY


def seed_dbt_cut_fixture(
    connection: Connection,
    *,
    frozen_unit_price: str = "0.050000000000",
    frozen_effective_from: str = "2026-11-01T00:00:00Z",
    omit_price_policy: bool = False,
    sidecar_correction_policy: str = CORRECTION_WINDOW_POLICY,
    row_correction_policy: str = CORRECTION_WINDOW_POLICY,
) -> dict[str, object]:
    token = uuid.uuid4().hex
    tenant_id = f"dbt_cut_{token}"
    run_id = f"dbt_run_{token}"
    case_id = f"dbt_cut_case_{token}"
    period_id = "2026-11-01_UTC"
    policy_version = f"dbt-test-{token}"
    invoice_import_id = f"invoice_import_{token}"
    logical_ids = [f"logical_cut_{token}", f"logical_late_{token}"]
    attempt_ids = [f"attempt_cut_{token}", f"attempt_late_{token}"]
    generation_ids = [f"gen_cut_{token}", f"gen_late_{token}"]
    provider_id = "openrouter"
    provider_account_ref = "openrouter-dbt-synthetic-01"

    cut_at = datetime(2026, 12, 1, tzinfo=UTC)
    observed_at = cut_at - timedelta(days=1)
    late_at = datetime(2026, 12, 3, tzinfo=UTC)
    receipt_specs: list[dict[str, Any]] = [
        {
            "suffix": "app_cut",
            "source_kind": "APP",
            "outcome": "APP_OBSERVED_SUCCESS",
            "logical_request_id": logical_ids[0],
            "provider_attempt_id": attempt_ids[0],
            "provider_generation_id": generation_ids[0],
            "first_observed_at": observed_at,
            "known_provider_cost_usd": None,
            "provider_amount_evidence_id": None,
            "billing_period_id": period_id,
            "source_reference": None,
            "invoice_amount_usd": None,
        },
        {
            "suffix": "app_late",
            "source_kind": "APP",
            "outcome": "APP_OBSERVED_SUCCESS",
            "logical_request_id": logical_ids[1],
            "provider_attempt_id": attempt_ids[1],
            "provider_generation_id": generation_ids[1],
            "first_observed_at": late_at,
            "known_provider_cost_usd": None,
            "provider_amount_evidence_id": None,
            "billing_period_id": period_id,
            "source_reference": None,
            "invoice_amount_usd": None,
        },
        {
            "suffix": "provider_cut",
            "source_kind": "PROVIDER",
            "outcome": "PROVIDER_CONFIRMED_BILLED",
            "logical_request_id": logical_ids[0],
            "provider_attempt_id": attempt_ids[0],
            "provider_generation_id": generation_ids[0],
            "first_observed_at": observed_at,
            "known_provider_cost_usd": "0.010000000000",
            "provider_amount_evidence_id": f"evidence_cut_{token}",
            "billing_period_id": period_id,
            "source_reference": None,
            "invoice_amount_usd": None,
        },
        {
            "suffix": "provider_late",
            "source_kind": "PROVIDER",
            "outcome": "PROVIDER_CONFIRMED_BILLED",
            "logical_request_id": logical_ids[1],
            "provider_attempt_id": attempt_ids[1],
            "provider_generation_id": generation_ids[1],
            "first_observed_at": late_at,
            "known_provider_cost_usd": "0.020000000000",
            "provider_amount_evidence_id": f"evidence_late_{token}",
            "billing_period_id": period_id,
            "source_reference": None,
            "invoice_amount_usd": None,
        },
        {
            "suffix": "invoice_cut",
            "source_kind": "INVOICE",
            "outcome": "INVOICE_OBSERVED",
            "logical_request_id": None,
            "provider_attempt_id": None,
            "provider_generation_id": None,
            "first_observed_at": observed_at,
            "known_provider_cost_usd": None,
            "provider_amount_evidence_id": None,
            "billing_period_id": period_id,
            "source_reference": f"invoice-line-cut-{token}",
            "invoice_amount_usd": "0.050000000000",
        },
        {
            "suffix": "invoice_late",
            "source_kind": "INVOICE",
            "outcome": "INVOICE_OBSERVED",
            "logical_request_id": None,
            "provider_attempt_id": None,
            "provider_generation_id": None,
            "first_observed_at": late_at,
            "known_provider_cost_usd": None,
            "provider_amount_evidence_id": None,
            "billing_period_id": period_id,
            "source_reference": f"invoice-line-late-{token}",
            "invoice_amount_usd": "0.020000000000",
        },
    ]

    receipt_ids: dict[str, str] = {}
    payload_sha_by_receipt_id: dict[str, str] = {}
    outbox_rows: list[dict[str, object]] = []
    receipt_rows: list[dict[str, object]] = []
    for spec in receipt_specs:
        receipt_id = f"receipt_{spec['suffix']}_{token}"
        event_id = f"event_{spec['suffix']}_{token}"
        payload_sha = hashlib.sha256(f"payload:{spec['suffix']}:{token}".encode()).hexdigest()
        receipt_ids[spec["suffix"]] = receipt_id
        payload_sha_by_receipt_id[receipt_id] = payload_sha
        outbox_rows.append(
            {
                "source_kind": spec["source_kind"],
                "source_event_id": event_id,
                "aggregate_id": spec["provider_attempt_id"] or invoice_import_id,
                "invoice_import_id": invoice_import_id
                if spec["source_kind"] == "INVOICE"
                else None,
                "payload": json.dumps({"test_case": case_id, "receipt": spec["suffix"]}),
                "payload_sha256": payload_sha,
            }
        )
        receipt_rows.append(
            {
                **spec,
                "source_receipt_id": receipt_id,
                "source_event_id": event_id,
                "payload_sha256": payload_sha,
                "provider_id": provider_id if spec["provider_generation_id"] else None,
                "provider_account_ref": provider_account_ref
                if spec["provider_generation_id"]
                else None,
            }
        )

    admitted_ids = [receipt_ids[name] for name in ("app_cut", "provider_cut", "invoice_cut")]
    candidate_ids = [row["source_receipt_id"] for row in receipt_rows]

    def _late_item(suffix: str) -> str:
        row = next(item for item in receipt_rows if item["suffix"] == suffix)
        return (
            f"{row['source_event_id']}: first_observed_at 2026-12-03T00:00:00Z "
            "is after source cut 2026-12-01T00:00:00Z"
        )

    app_late_exclusion = _late_item("app_late")
    provider_late_exclusion = _late_item("provider_late")
    late_exclusion = _late_item("invoice_late")
    scope_exclusion = f"declared source scope exclusion for {case_id}"
    expected_source_exclusions = sorted(
        [app_late_exclusion, provider_late_exclusion, late_exclusion, scope_exclusion]
    )
    external_provider_scope = {
        "retrieved_generation_ids": [generation_ids[0]],
        "unknown_attempt_ids": [],
    }
    invoice_scope = {"import_ids": [invoice_import_id]}
    manifest: dict[str, object] = {
        "schema": "meterproof.p2.source-manifest.v1",
        "tenant_id": tenant_id,
        "run_id": run_id,
        "billing_period_id": period_id,
        "origin": "SYNTHETIC",
        "price_policy_version": policy_version,
        "price_policy": {
            "currency": "USD",
            "unit_price_usd": frozen_unit_price,
            "rounding_mode": "ROUND_HALF_EVEN",
            "effective_from": frozen_effective_from,
        },
        "correction_window_policy": sidecar_correction_policy,
        "money_currency": "USD",
        "money_rounding_mode": "ROUND_HALF_EVEN",
        "time_zone": "UTC",
        "as_known_at": "2026-12-01T00:00:00Z",
        "receipt_ids": admitted_ids,
        "payload_sha256_by_receipt_id": payload_sha_by_receipt_id,
        "candidate_receipt_ids": {case_id: candidate_ids},
        "candidate_source_exclusions": {case_id: [scope_exclusion]},
        "external_provider_scope": external_provider_scope,
        "invoice_scope": invoice_scope,
        "source_exclusions": expected_source_exclusions,
    }
    if omit_price_policy:
        del manifest["price_policy"]
    manifest["manifest_sha256"] = hashlib.sha256(
        json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    app_source_cut = {
        "as_known_at": manifest["as_known_at"],
        "receipt_ids": admitted_ids,
        "payload_sha256_by_receipt_id": payload_sha_by_receipt_id,
    }

    connection.execute(
        text(
            """
            insert into meterproof.price_policies
                (tenant_id, price_policy_version, currency, unit_price_usd, rounding_mode, effective_from)
            values (:tenant_id, :version, 'USD', 0.05, 'ROUND_HALF_EVEN', :effective_from)
            """
        ),
        {
            "tenant_id": tenant_id,
            "version": policy_version,
            "effective_from": datetime(2026, 11, 1, tzinfo=UTC),
        },
    )
    connection.execute(
        text(
            """
            insert into meterproof.request_intents (tenant_id, logical_request_id, origin)
            values (:tenant_id, :logical_request_id, 'SYNTHETIC')
            """
        ),
        [{"tenant_id": tenant_id, "logical_request_id": logical_id} for logical_id in logical_ids],
    )
    connection.execute(
        text(
            """
            insert into meterproof.provider_attempts
                (tenant_id, provider_attempt_id, logical_request_id, provider_id,
                 provider_account_ref, provider_generation_id)
            values (:tenant_id, :attempt_id, :logical_id, :provider_id, :account_ref, :generation_id)
            """
        ),
        [
            {
                "tenant_id": tenant_id,
                "attempt_id": attempt_ids[index],
                "logical_id": logical_ids[index],
                "provider_id": provider_id,
                "account_ref": provider_account_ref,
                "generation_id": generation_ids[index],
            }
            for index in range(2)
        ],
    )
    connection.execute(
        text(
            """
            insert into meterproof.invoice_imports
                (tenant_id, invoice_import_id, billing_period_id, origin, export_sha256, first_observed_at)
            values (:tenant_id, :invoice_import_id, :period_id, 'SYNTHETIC', :export_sha, :first_observed_at)
            """
        ),
        {
            "tenant_id": tenant_id,
            "invoice_import_id": invoice_import_id,
            "period_id": period_id,
            "export_sha": hashlib.sha256(f"invoice:{token}".encode()).hexdigest(),
            "first_observed_at": cut_at,
        },
    )
    connection.execute(
        text(
            """
            insert into meterproof.outbox_events
                (tenant_id, source_kind, source_event_id, aggregate_id, invoice_import_id,
                 event_type, payload, payload_sha256, status, attempt_count, processed_at)
            values
                (:tenant_id, :source_kind, :source_event_id, :aggregate_id, :invoice_import_id,
                 'SOURCE_RECEIPT', cast(:payload as jsonb), :payload_sha256, 'DONE', 1, now())
            """
        ),
        [{"tenant_id": tenant_id, **row} for row in outbox_rows],
    )

    columns = [
        "tenant_id",
        "source_receipt_id",
        "schema_version",
        "source_event_id",
        "payload_sha256",
        "origin",
        "source_kind",
        "logical_request_id",
        "provider_attempt_id",
        "provider_generation_id",
        "occurred_at",
        "source_committed_at",
        "first_observed_at",
        "outcome",
        "known_provider_cost_usd",
        "provider_amount_evidence_id",
        "billing_period_id",
        "source_reference",
        "redaction_status",
        "invoice_amount_usd",
    ]
    binding_columns_exist: bool = connection.execute(
        text(
            """
            select count(*) = 2
            from information_schema.columns
            where table_schema = 'meterproof'
              and table_name = 'source_receipts'
              and column_name in ('provider_id', 'provider_account_ref')
            """
        )
    ).scalar_one()
    if binding_columns_exist:
        columns.extend(["provider_id", "provider_account_ref"])
    placeholders = ", ".join(f":{column}" for column in columns)
    insert_receipt = text(
        f"insert into meterproof.source_receipts ({', '.join(columns)}) values ({placeholders})"
    )
    insert_rows = []
    for row in receipt_rows:
        insert_row = {
            "tenant_id": tenant_id,
            "schema_version": "1",
            "origin": "SYNTHETIC",
            "occurred_at": cut_at,
            "source_committed_at": None,
            "redaction_status": "SANITIZED",
            **row,
        }
        if binding_columns_exist:
            insert_row["provider_id"] = row["provider_id"]
            insert_row["provider_account_ref"] = row["provider_account_ref"]
        insert_rows.append({column: insert_row[column] for column in columns})
    connection.execute(insert_receipt, insert_rows)

    connection.execute(
        text(
            """
            insert into meterproof.provider_observations
                (tenant_id, source_receipt_id, provider_id, provider_account_ref, provider_generation_id)
            values (:tenant_id, :source_receipt_id, :provider_id, :account_ref, :generation_id)
            """
        ),
        [
            {
                "tenant_id": tenant_id,
                "source_receipt_id": receipt_ids[f"provider_{which}"],
                "provider_id": provider_id,
                "account_ref": provider_account_ref,
                "generation_id": generation_ids[index],
            }
            for index, which in enumerate(("cut", "late"))
        ],
    )
    connection.execute(
        text(
            """
            insert into meterproof.source_manifests
                (tenant_id, run_id, billing_period_id, origin, manifest_sha256,
                 app_source_snapshot_sha256, app_source_cut, external_provider_scope,
                 invoice_scope, source_exclusions, price_policy_version, money_currency,
                 money_rounding_mode, time_zone, sql_git_sha, correction_window_policy)
            values
                (:tenant_id, :run_id, :period_id, 'SYNTHETIC', :manifest_sha,
                 :snapshot_sha, cast(:app_source_cut as jsonb), cast(:provider_scope as jsonb),
                 cast(:invoice_scope as jsonb), cast(:source_exclusions as jsonb), :policy_version,
                 'USD', 'ROUND_HALF_EVEN', 'UTC', :sql_git_sha, :correction_policy)
            """
        ),
        {
            "tenant_id": tenant_id,
            "run_id": run_id,
            "period_id": period_id,
            "manifest_sha": manifest["manifest_sha256"],
            "snapshot_sha": hashlib.sha256(f"snapshot:{token}".encode()).hexdigest(),
            "app_source_cut": json.dumps(app_source_cut, sort_keys=True),
            "provider_scope": json.dumps(external_provider_scope, sort_keys=True),
            "invoice_scope": json.dumps(invoice_scope, sort_keys=True),
            "source_exclusions": json.dumps(expected_source_exclusions),
            "policy_version": policy_version,
            "sql_git_sha": "0" * 40,
            "correction_policy": row_correction_policy,
        },
    )

    return {
        "case_id": case_id,
        "late_exclusion": late_exclusion,
        "app_late_exclusion": app_late_exclusion,
        "provider_late_exclusion": provider_late_exclusion,
        "scope_exclusion": scope_exclusion,
        "generation_id": generation_ids[0],
        "invoice_event_id": next(
            row["source_event_id"] for row in receipt_rows if row["suffix"] == "invoice_cut"
        ),
        "variables": {
            "manifest_tenant_id": tenant_id,
            "manifest_run_id": run_id,
            "source_manifest": manifest,
        },
    }
