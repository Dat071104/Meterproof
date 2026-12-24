"""Export the rows actually used by a cut while the freezer snapshot is open."""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

from psycopg import sql


def export_snapshot(
    connection: Any, tenant: str, receipt_ids: list[str], run_id: str, policy: str
) -> dict[str, Any]:
    result = {}
    for table in (
        "source_receipts",
        "outbox_events",
        "provider_observation_revisions",
        "source_admissions",
        "provider_observations",
        "provider_attempts",
        "request_intents",
        "invoice_imports",
        "price_policies",
        "source_manifests",
    ):
        query = sql.SQL("SELECT to_jsonb(t)::text FROM meterproof.{} t WHERE tenant_id=%s").format(
            sql.Identifier(table)
        )
        rows = [
            json.loads(r[0], parse_float=Decimal)
            for r in connection.execute(query, (tenant,)).fetchall()
        ]
        if table in {
            "source_receipts",
            "provider_observation_revisions",
            "source_admissions",
            "provider_observations",
        }:
            rows = [r for r in rows if r["source_receipt_id"] in receipt_ids]
        elif table == "outbox_events":
            rows = [r for r in rows if r["payload"].get("source_receipt_id") in receipt_ids]
        elif table == "price_policies":
            rows = [r for r in rows if r["price_policy_version"] == policy]
        elif table == "source_manifests":
            rows = [r for r in rows if r["run_id"] == run_id]
        result[table] = sorted(rows, key=lambda r: json.dumps(r, sort_keys=True, default=str))
    receipts = result["source_receipts"]
    attempts = {r["provider_attempt_id"] for r in receipts if r.get("provider_attempt_id")}
    logicals = {r["logical_request_id"] for r in receipts if r.get("logical_request_id")}
    imports = {
        r["invoice_import_id"] for r in result["outbox_events"] if r.get("invoice_import_id")
    }
    for table, field, members in (
        ("provider_attempts", "provider_attempt_id", attempts),
        ("request_intents", "logical_request_id", logicals),
        ("invoice_imports", "invoice_import_id", imports),
    ):
        result[table] = [r for r in result[table] if r[field] in members]
    result["postgres_version"] = connection.execute("SHOW server_version").fetchone()[0]
    return result
