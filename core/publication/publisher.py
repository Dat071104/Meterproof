"""Fence before computation, immutable candidate admission, atomic CAS and rollback."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from uuid import uuid4

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


class PublicationDenied(ValueError):
    """No eligible completed execution is bound to this publication."""


class StalePublication(PublicationDenied):
    """STALE_PUBLICATION: the captured pointer fence has already moved."""


def begin_execution(connection: Any, manifest: dict[str, Any], scope: str) -> str:
    if scope not in manifest["candidate_receipt_ids"]:
        raise PublicationDenied("scope is outside the declared manifest")
    run_id = "execution_" + uuid4().hex
    tenant = manifest["tenant_id"]
    key = (tenant, scope, manifest["billing_period_id"], manifest["origin"])
    with connection.transaction():
        connection.execute(
            "INSERT INTO meterproof.report_pointers(tenant_id,scope,billing_period_id,origin) VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING",
            key,
        )
        fence = connection.execute(
            "SELECT pointer_version FROM meterproof.report_pointers WHERE tenant_id=%s AND scope=%s AND billing_period_id=%s AND origin=%s",
            key,
        ).fetchone()
        if fence is None:
            raise PublicationDenied("missing pointer")
        connection.execute(
            "INSERT INTO meterproof.replay_runs(tenant_id,run_id,manifest_sha256,state) VALUES (%s,%s,%s,'PENDING')",
            (tenant, run_id, manifest["manifest_sha256"]),
        )
        connection.execute(
            "INSERT INTO meterproof.publication_executions(tenant_id,run_id,scope,billing_period_id,origin,expected_pointer_version) VALUES (%s,%s,%s,%s,%s,%s)",
            (tenant, run_id, scope, manifest["billing_period_id"], manifest["origin"], fence[0]),
        )
        connection.execute(
            "UPDATE meterproof.replay_runs SET state='RUNNING',started_at=clock_timestamp() WHERE tenant_id=%s AND run_id=%s",
            (tenant, run_id),
        )
    return run_id


def publish(connection: Any, *, tenant_id: str, run_id: str, scope: str) -> dict[str, Any]:
    with connection.transaction():
        with connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                "SELECT e.*,r.manifest_sha256,d.published_eligible,d.business_verdict,d.comparison_status,c.payload FROM meterproof.publication_executions e JOIN meterproof.replay_runs r USING(tenant_id,run_id) JOIN meterproof.verification_decisions d USING(tenant_id,run_id,scope) JOIN meterproof.candidate_payloads c ON c.tenant_id=d.tenant_id AND c.run_id=d.run_id AND c.candidate_id=d.batch_candidate_id WHERE e.tenant_id=%s AND e.run_id=%s AND e.scope=%s AND r.state='COMPLETED'",
                (tenant_id, run_id, scope),
            )
            execution = cursor.fetchone()
        if (
            execution is None
            or not execution["published_eligible"]
            or execution["business_verdict"] != "VERIFIED"
            or execution["comparison_status"] != "EQUAL"
        ):
            raise PublicationDenied("REPORT_ADMISSION_DENIED")
        matching = [
            row
            for row in execution["payload"]
            if row["case_id"] == scope and row["origin"] == execution["origin"]
        ]
        if len(matching) != 1:
            raise PublicationDenied("candidate scope differs")
        facts = matching[0]["facts"]
        version = uuid4().hex
        connection.execute(
            "INSERT INTO meterproof.report_versions(tenant_id,report_version_id,run_id,scope,source_manifest_sha256,origin,business_verdict,published_at,billing_period_id,coverage_note,source_refs,known_provider_spend_usd,customer_charge_usd,invoice_amount_usd) VALUES (%s,%s,%s,%s,%s,%s,'VERIFIED',clock_timestamp(),%s,%s,%s,%s,%s,%s)",
            (
                tenant_id,
                version,
                run_id,
                scope,
                execution["manifest_sha256"],
                execution["origin"],
                execution["billing_period_id"],
                "Verified only for the declared sealed scope; SQL vs independent test oracle.",
                Jsonb([execution["manifest_sha256"]]),
                facts["known_provider_spend_usd"],
                facts["customer_charge_usd"],
                facts.get("invoice_amount_usd"),
            ),
        )
        moved = connection.execute(
            "UPDATE meterproof.report_pointers SET current_report_version_id=%s,pointer_version=pointer_version+1,movement_kind='PUBLISH' WHERE tenant_id=%s AND scope=%s AND billing_period_id=%s AND origin=%s AND pointer_version=%s RETURNING pointer_version",
            (
                version,
                tenant_id,
                scope,
                execution["billing_period_id"],
                execution["origin"],
                execution["expected_pointer_version"],
            ),
        ).fetchone()
        if moved is None:
            raise StalePublication("STALE_PUBLICATION")
        return read_report(connection, tenant_id, version)


def serialize_published_report(row: Mapping[str, Any]) -> dict[str, Any]:
    """Project a published report row into the frozen v1 wire dictionary."""
    return {
        "schema_version": "1",
        "report_version_id": row["report_version_id"],
        "tenant_id": row["tenant_id"],
        "origin": row["origin"],
        "source_manifest_sha256": row["source_manifest_sha256"],
        "published_at": row["published_at"].isoformat(),
        "billing_period_id": row["billing_period_id"],
        "business_verdict": "VERIFIED",
        "coverage_note": row["coverage_note"],
        "source_refs": row["source_refs"],
        "read_only": True,
        "known_provider_spend_usd": format(row["known_provider_spend_usd"], ".12f"),
        "customer_charge_usd": format(row["customer_charge_usd"], ".2f"),
        "invoice_amount_usd": None
        if row["invoice_amount_usd"] is None
        else format(row["invoice_amount_usd"], ".12f"),
    }


def read_report(connection: Any, tenant_id: str, version: str) -> dict[str, Any]:
    with connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            "SELECT * FROM meterproof.report_versions WHERE tenant_id=%s AND report_version_id=%s",
            (tenant_id, version),
        )
        row = cursor.fetchone()
    if row is None:
        raise PublicationDenied("report not found")
    return serialize_published_report(row)


def rollback_report(
    connection: Any,
    *,
    tenant_id: str,
    scope: str,
    billing_period_id: str,
    origin: str,
    target_version: str,
    expected_version: int,
) -> int:
    with connection.transaction():
        target = connection.execute(
            "SELECT 1 FROM meterproof.report_versions target JOIN meterproof.report_pointers p "
            "ON (p.tenant_id,p.scope,p.billing_period_id,p.origin)=(target.tenant_id,target.scope,target.billing_period_id,target.origin) "
            "JOIN meterproof.report_versions current ON current.tenant_id=p.tenant_id AND current.report_version_id=p.current_report_version_id "
            "WHERE target.tenant_id=%s AND target.scope=%s AND target.billing_period_id=%s AND target.origin=%s "
            "AND target.report_version_id=%s AND target.published_at<current.published_at",
            (tenant_id, scope, billing_period_id, origin, target_version),
        ).fetchone()
        if target is None:
            raise PublicationDenied("rollback target must be an older same-scope version")
        moved = connection.execute(
            "UPDATE meterproof.report_pointers SET current_report_version_id=%s,pointer_version=pointer_version+1,movement_kind='ROLLBACK' WHERE tenant_id=%s AND scope=%s AND billing_period_id=%s AND origin=%s AND pointer_version=%s RETURNING pointer_version",
            (target_version, tenant_id, scope, billing_period_id, origin, expected_version),
        ).fetchone()
        if moved is None:
            raise StalePublication("STALE_PUBLICATION")
        return int(moved[0])
