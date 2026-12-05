"""View-backed read-only adapter connecting exclusively as meterproof_read."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row

from core.publication.publisher import serialize_published_report

EXPECTED_READ_ROLE = "meterproof_read"


class ReadDatabaseConfigError(RuntimeError):
    """Verification database DSN is missing or uses a forbidden role."""


def _verification_dsn(database_url: str | None = None) -> str:
    value = database_url or os.getenv("METERPROOF_VERIFICATION_DATABASE_URL")
    if not value:
        raise ReadDatabaseConfigError("METERPROOF_VERIFICATION_DATABASE_URL must be set")
    normalized = value.replace("postgresql+psycopg://", "postgresql://", 1)
    try:
        parsed = conninfo_to_dict(normalized)
    except psycopg.Error as exc:
        raise ReadDatabaseConfigError("invalid verification database DSN") from exc
    if parsed.get("user") != EXPECTED_READ_ROLE:
        raise ReadDatabaseConfigError(f"verification_api must connect only as {EXPECTED_READ_ROLE}")
    return normalized


@contextmanager
def _read_transaction(
    tenant_id: str,
    *,
    database_url: str | None = None,
) -> Iterator[psycopg.Connection[Any]]:
    dsn = _verification_dsn(database_url)
    with psycopg.connect(dsn) as conn, conn.transaction():
        conn.execute("SET LOCAL TRANSACTION READ ONLY")
        conn.execute("SELECT set_config('meterproof.tenant_id', %s, true)", (tenant_id,))
        yield conn


def check_readiness(*, database_url: str | None = None) -> None:
    """Verify read-role connectivity against PostgreSQL without exposing secrets."""
    dsn = _verification_dsn(database_url)
    with psycopg.connect(dsn) as conn, conn.transaction():
        conn.execute("SET LOCAL TRANSACTION READ ONLY")
        row = conn.execute("SELECT current_user").fetchone()
        if row is None or row[0] != EXPECTED_READ_ROLE:
            raise ReadDatabaseConfigError("unexpected database session user")


def verify_public_demo_tenant(
    tenant_id: str,
    *,
    database_url: str | None = None,
) -> bool:
    """Return True only when tenant_id is explicitly marked public_demo with SYNTHETIC origin."""
    with (
        _read_transaction(tenant_id, database_url=database_url) as conn,
        conn.cursor(row_factory=dict_row) as cursor,
    ):
        cursor.execute(
            "SELECT tenant_id, public_demo, allowed_origins "
            "FROM meterproof_read_model.v_demo_tenants "
            "WHERE tenant_id = %s",
            (tenant_id,),
        )
        row = cursor.fetchone()
    if row is None:
        return False
    return bool(row["public_demo"]) and list(row["allowed_origins"]) == ["SYNTHETIC"]


def _format_scope_summary(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "report_version_id": row["report_version_id"],
        "run_id": row["run_id"],
        "scope": row["scope"],
        "billing_period_id": row["billing_period_id"],
        "origin": row["origin"],
        "source_manifest_sha256": row["source_manifest_sha256"],
        "comparison_status": row["comparison_status"],
        "business_verdict": row["business_verdict"],
        "coverage_passed": bool(row["coverage_passed"]),
        "unresolved_count": int(row["unresolved_count"]),
        "exclusion_count": int(row["exclusion_count"]),
        "receipt_count": int(row["receipt_count"]),
        "evidence_state": row["evidence_state"],
        "profile_disclosure": row["profile_disclosure"],
        "created_at": row["created_at"].isoformat(),
    }


def _format_incident(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "incident_id": row["incident_id"],
        "run_id": row["run_id"],
        "scope": row["scope"],
        "billing_period_id": row["billing_period_id"],
        "origin": row["origin"],
        "source_manifest_sha256": row["source_manifest_sha256"],
        "comparison_status": row["comparison_status"],
        "business_verdict": row["business_verdict"],
        "published_eligible": False,
        "non_billing_label": row["non_billing_label"],
        "approved_by": row["approved_by"],
        "approved_at": None if row["approved_at"] is None else row["approved_at"].isoformat(),
        "affected_business_keys": list(row["affected_business_keys"]),
        "coverage_reasons": list(row["coverage_reasons"]),
        "diff_digest": row["diff_digest"],
        "sanitized_slice": list(row["sanitized_slice"]),
        "redacted_references": list(row["redacted_references"]),
        "summary_note": row["summary_note"],
        "created_at": row["created_at"].isoformat(),
    }


def list_published_reports(
    tenant_id: str,
    *,
    origin_filter: str | None = None,
    scope: str | None = None,
    billing_period_id: str | None = None,
    origin: str | None = None,
    database_url: str | None = None,
) -> list[dict[str, Any]]:
    """List immutable published reports and pointer metadata for the resolved tenant."""
    if origin_filter is not None and origin is not None and origin != origin_filter:
        return []
    effective_origin = origin_filter if origin_filter is not None else origin
    clauses = ["r.tenant_id = %s"]
    params: list[Any] = [tenant_id]
    if effective_origin is not None:
        clauses.append("r.origin = %s")
        params.append(effective_origin)
    if scope is not None:
        clauses.append("r.scope = %s")
        params.append(scope)
    if billing_period_id is not None:
        clauses.append("r.billing_period_id = %s")
        params.append(billing_period_id)
    where_sql = " AND ".join(clauses)

    with (
        _read_transaction(tenant_id, database_url=database_url) as conn,
        conn.cursor(row_factory=dict_row) as cursor,
    ):
        cursor.execute(
            f"SELECT r.*, s.evidence_state AS summary_evidence_state, "
            f"s.coverage_passed AS summary_coverage_passed, "
            f"s.exclusion_count AS summary_exclusion_count, "
            f"s.receipt_count AS summary_receipt_count, "
            f"s.profile_disclosure AS summary_profile_disclosure "
            f"FROM meterproof_read_model.v_published_reports r "
            f"LEFT JOIN meterproof_read_model.v_published_scope_summaries s "
            f"  ON s.tenant_id = r.tenant_id AND s.report_version_id = r.report_version_id "
            f"WHERE {where_sql} "
            f"ORDER BY r.published_at DESC, r.report_version_id DESC",
            params,
        )
        rows = cursor.fetchall()

    items: list[dict[str, Any]] = []
    for row in rows:
        summary: dict[str, Any] | None = None
        if row["summary_evidence_state"] is not None:
            summary = {
                "evidence_state": row["summary_evidence_state"],
                "coverage_passed": bool(row["summary_coverage_passed"]),
                "exclusion_count": int(row["summary_exclusion_count"]),
                "receipt_count": int(row["summary_receipt_count"]),
                "profile_disclosure": row["summary_profile_disclosure"],
            }
        items.append(
            {
                "report": serialize_published_report(row),
                "scope": row["scope"],
                "run_id": row["run_id"],
                "is_current": bool(row["is_current"]),
                "current_pointer_version": row["current_pointer_version"],
                "previous_report_version_id": row["previous_report_version_id"],
                "movement_kind": row["current_movement_kind"],
                "coverage_summary": summary,
            }
        )
    return items


def get_published_report_detail(
    tenant_id: str,
    report_version_id: str,
    *,
    origin_filter: str | None = None,
    database_url: str | None = None,
) -> dict[str, Any] | None:
    """Return one published report plus pointer lineage and coverage summary."""
    clauses = ["tenant_id = %s", "report_version_id = %s"]
    params: list[Any] = [tenant_id, report_version_id]
    if origin_filter is not None:
        clauses.append("origin = %s")
        params.append(origin_filter)
    where_sql = " AND ".join(clauses)

    with (
        _read_transaction(tenant_id, database_url=database_url) as conn,
        conn.cursor(row_factory=dict_row) as cursor,
    ):
        cursor.execute(
            f"SELECT * FROM meterproof_read_model.v_published_reports WHERE {where_sql}",
            params,
        )
        row = cursor.fetchone()
        if row is None:
            return None
        cursor.execute(
            "SELECT * FROM meterproof_read_model.v_published_scope_summaries "
            "WHERE tenant_id = %s AND report_version_id = %s",
            (tenant_id, report_version_id),
        )
        summary_row = cursor.fetchone()

    return {
        "report": serialize_published_report(row),
        "scope": row["scope"],
        "run_id": row["run_id"],
        "is_current": bool(row["is_current"]),
        "current_pointer_version": row["current_pointer_version"],
        "previous_report_version_id": row["previous_report_version_id"],
        "movement_kind": row["current_movement_kind"],
        "coverage_summary": None if summary_row is None else _format_scope_summary(summary_row),
    }


def get_current_report(
    tenant_id: str,
    *,
    scope: str,
    billing_period_id: str,
    origin: str,
    origin_filter: str | None = None,
    database_url: str | None = None,
) -> dict[str, Any] | None:
    """Resolve the current pointer for (tenant, scope, billing_period_id, origin)."""
    if origin_filter is not None and origin != origin_filter:
        return None
    with (
        _read_transaction(tenant_id, database_url=database_url) as conn,
        conn.cursor(row_factory=dict_row) as cursor,
    ):
        cursor.execute(
            "SELECT current_report_version_id "
            "FROM meterproof_read_model.v_report_pointers "
            "WHERE tenant_id = %s AND scope = %s AND billing_period_id = %s AND origin = %s",
            (tenant_id, scope, billing_period_id, origin),
        )
        pointer = cursor.fetchone()
    if pointer is None or pointer["current_report_version_id"] is None:
        return None
    detail = get_published_report_detail(
        tenant_id,
        str(pointer["current_report_version_id"]),
        origin_filter=origin_filter,
        database_url=database_url,
    )
    return None if detail is None else detail["report"]


def get_report_coverage_summary(
    tenant_id: str,
    report_version_id: str,
    *,
    origin_filter: str | None = None,
    database_url: str | None = None,
) -> dict[str, Any] | None:
    """Read approved scope/coverage summary for a published report version."""
    clauses = ["tenant_id = %s", "report_version_id = %s"]
    params: list[Any] = [tenant_id, report_version_id]
    if origin_filter is not None:
        clauses.append("origin = %s")
        params.append(origin_filter)
    where_sql = " AND ".join(clauses)

    with (
        _read_transaction(tenant_id, database_url=database_url) as conn,
        conn.cursor(row_factory=dict_row) as cursor,
    ):
        cursor.execute(
            f"SELECT * FROM meterproof_read_model.v_published_scope_summaries WHERE {where_sql}",
            params,
        )
        row = cursor.fetchone()
    return None if row is None else _format_scope_summary(row)


def list_approved_incidents(
    tenant_id: str,
    *,
    origin_filter: str | None = None,
    database_url: str | None = None,
) -> list[dict[str, Any]]:
    """List operator-approved sanitized diagnostic projections (non-billing)."""
    clauses = ["tenant_id = %s"]
    params: list[Any] = [tenant_id]
    if origin_filter is not None:
        clauses.append("origin = %s")
        params.append(origin_filter)
    where_sql = " AND ".join(clauses)

    with (
        _read_transaction(tenant_id, database_url=database_url) as conn,
        conn.cursor(row_factory=dict_row) as cursor,
    ):
        cursor.execute(
            f"SELECT * FROM meterproof_read_model.v_approved_incidents "
            f"WHERE {where_sql} ORDER BY created_at DESC, incident_id DESC",
            params,
        )
        rows = cursor.fetchall()
    return [_format_incident(row) for row in rows]


def get_approved_incident(
    tenant_id: str,
    incident_id: str,
    *,
    origin_filter: str | None = None,
    database_url: str | None = None,
) -> dict[str, Any] | None:
    """Fetch one operator-approved sanitized diagnostic projection."""
    clauses = ["tenant_id = %s", "incident_id = %s"]
    params: list[Any] = [tenant_id, incident_id]
    if origin_filter is not None:
        clauses.append("origin = %s")
        params.append(origin_filter)
    where_sql = " AND ".join(clauses)

    with (
        _read_transaction(tenant_id, database_url=database_url) as conn,
        conn.cursor(row_factory=dict_row) as cursor,
    ):
        cursor.execute(
            f"SELECT * FROM meterproof_read_model.v_approved_incidents WHERE {where_sql}",
            params,
        )
        row = cursor.fetchone()
    return None if row is None else _format_incident(row)
