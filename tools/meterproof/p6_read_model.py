"""Private P6 runner helpers for provisioning meterproof_read and seeding sanitized read models."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from services.verification_api.sanitize import (
    ALLOWED_ORIGINS as _ALLOWED_ORIGINS,
)
from services.verification_api.sanitize import (
    ALLOWED_REFERENCE_KINDS as _ALLOWED_REFERENCE_KINDS,
)
from services.verification_api.sanitize import (
    check_safe_diagnostic_text,
    sanitize_slice_rows,
    validate_business_key,
    validate_identifier,
    validate_redacted_reference,
    validate_sha256_hex,
)

READ_ROLE = "meterproof_read"


def _normalize_dsn(database_url: str) -> str:
    return database_url.replace("postgresql+psycopg://", "postgresql://", 1)


def provision_ephemeral_read_login(
    admin_dsn: str,
    *,
    password: str,
) -> str:
    """Enable LOGIN with an ephemeral password on meterproof_read in the owned lab cluster."""
    if not password or len(password) < 12:
        raise ValueError("ephemeral password must be at least 12 characters")
    dsn = _normalize_dsn(admin_dsn)
    with psycopg.connect(dsn) as conn, conn.transaction():
        role = conn.execute(
            "SELECT rolsuper, rolinherit, rolcreaterole, rolcreatedb, rolreplication, rolbypassrls "
            "FROM pg_roles WHERE rolname = %s",
            (READ_ROLE,),
        ).fetchone()
        if role is None:
            raise RuntimeError("meterproof_read role missing; run migration 0011 first")
        if any(bool(flag) for flag in role):
            raise RuntimeError("unsafe privilege attribute on meterproof_read")
        conn.execute(
            sql.SQL(
                "ALTER ROLE {} WITH LOGIN PASSWORD {} "
                "NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS"
            ).format(sql.Identifier(READ_ROLE), sql.Literal(password))
        )
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    parts = conninfo_to_dict(dsn)
    parts["user"] = READ_ROLE
    parts["password"] = password
    return make_conninfo("", **{k: str(v) for k, v in parts.items() if v is not None})


def set_public_demo_tenant(
    admin_dsn: str,
    *,
    tenant_id: str,
    public_demo: bool,
) -> None:
    """Configure whether a SYNTHETIC tenant is allowlisted for anonymous public demo access."""
    if not tenant_id or tenant_id != tenant_id.strip():
        raise ValueError("invalid tenant_id")
    dsn = _normalize_dsn(admin_dsn)
    with psycopg.connect(dsn) as conn, conn.transaction():
        conn.execute(
            "INSERT INTO meterproof_read_model.tenant_demo_settings "
            "(tenant_id, public_demo, allowed_origins) "
            "VALUES (%s, %s, ARRAY['SYNTHETIC']::text[]) "
            "ON CONFLICT (tenant_id) DO UPDATE SET public_demo = EXCLUDED.public_demo",
            (tenant_id, public_demo),
        )


def upsert_published_scope_summary(
    admin_dsn: str,
    *,
    tenant_id: str,
    report_version_id: str,
    run_id: str,
    scope: str,
    billing_period_id: str,
    origin: str,
    source_manifest_sha256: str,
    receipt_count: int,
    exclusion_count: int = 0,
    profile_disclosure: str = "local demo; no public deployment; Flink lab on demand",
) -> None:
    """Populate a bounded scope/coverage summary linked to an admitted Core report_version."""
    if origin not in _ALLOWED_ORIGINS:
        raise ValueError("invalid origin")
    if receipt_count < 0 or exclusion_count < 0:
        raise ValueError("counts must be non-negative")
    dsn = _normalize_dsn(admin_dsn)
    with psycopg.connect(dsn) as conn, conn.transaction():
        conn.execute(
            "INSERT INTO meterproof_read_model.published_scope_summaries "
            "(tenant_id, report_version_id, run_id, scope, billing_period_id, origin, "
            "source_manifest_sha256, comparison_status, business_verdict, coverage_passed, "
            "unresolved_count, exclusion_count, receipt_count, evidence_state, profile_disclosure) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, 'EQUAL', 'VERIFIED', true, 0, %s, %s, 'COMPLETE', %s) "
            "ON CONFLICT (tenant_id, report_version_id) DO NOTHING",
            (
                tenant_id,
                report_version_id,
                run_id,
                scope,
                billing_period_id,
                origin,
                source_manifest_sha256,
                exclusion_count,
                receipt_count,
                profile_disclosure[:240],
            ),
        )


def _sanitize_text(value: str, *, max_len: int = 200) -> str:
    return check_safe_diagnostic_text(value, max_len=max_len)


def _sanitize_slice_rows(
    row_diffs: Mapping[str, Sequence[Mapping[str, Any]]] | None,
    *,
    expected_origin: str,
) -> list[dict[str, str]]:
    return sanitize_slice_rows(row_diffs, expected_origin=expected_origin)


def redact_reference_id(source_kind: str, raw_identifier: str) -> str:
    """Create a bounded redacted reference identifier without leaking raw payloads."""
    if source_kind not in _ALLOWED_REFERENCE_KINDS:
        raise ValueError(f"unallowlisted reference kind: {source_kind}")
    if not isinstance(raw_identifier, str) or not raw_identifier:
        raise ValueError("raw_identifier must be a non-empty string")
    digest = hashlib.sha256(raw_identifier.encode("utf-8")).hexdigest()[:12]
    return f"{source_kind}:sha256:{digest}"


def record_sanitized_incident_projection(
    admin_dsn: str,
    *,
    tenant_id: str,
    incident_id: str,
    run_id: str,
    scope: str,
    billing_period_id: str,
    origin: str,
    source_manifest_sha256: str,
    comparison_status: str,
    business_verdict: str,
    affected_business_keys: Sequence[str],
    coverage_reasons: Sequence[str],
    diff_digest: str | None,
    row_diffs: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
    redacted_references: Sequence[str] = (),
    summary_note: str,
    approved_for_explorer: bool = False,
    approved_by: str | None = None,
) -> None:
    """Persist an allowlisted non-billing incident projection; never copies raw manifests/tables."""
    if origin not in _ALLOWED_ORIGINS:
        raise ValueError("invalid origin")
    if comparison_status not in {"DIFFERENT", "NOT_COMPARABLE", "ERROR", "EQUAL"}:
        raise ValueError("invalid comparison_status")
    if business_verdict not in {"MISMATCH", "INCOMPLETE", "UNDETERMINED"}:
        raise ValueError("incident projection cannot carry VERIFIED verdict")
    tenant_clean = validate_identifier(tenant_id, field_name="tenant_id", max_len=80)
    incident_clean = validate_identifier(incident_id, field_name="incident_id", max_len=80)
    run_clean = validate_identifier(run_id, field_name="run_id", max_len=80)
    scope_clean = validate_identifier(scope, field_name="scope", max_len=80)
    period_clean = validate_identifier(
        billing_period_id, field_name="billing_period_id", max_len=80
    )
    manifest_clean = validate_sha256_hex(
        source_manifest_sha256, field_name="source_manifest_sha256"
    )
    diff_digest_clean = (
        None if diff_digest is None else validate_sha256_hex(diff_digest, field_name="diff_digest")
    )
    keys_clean = [validate_business_key(k) for k in list(affected_business_keys)[:20]]
    reasons_clean = [_sanitize_text(r, max_len=160) for r in list(coverage_reasons)[:20]]
    refs_clean = [validate_redacted_reference(r) for r in list(redacted_references)[:20]]
    slice_clean = _sanitize_slice_rows(row_diffs, expected_origin=origin)
    note_clean = _sanitize_text(summary_note, max_len=240)
    approved_at = datetime.now(tz=UTC) if approved_for_explorer else None
    approver = (
        validate_identifier(approved_by, field_name="approved_by", max_len=80)
        if (approved_for_explorer and approved_by is not None)
        else None
    )

    dsn = _normalize_dsn(admin_dsn)
    with psycopg.connect(dsn) as conn, conn.transaction():
        conn.execute(
            "INSERT INTO meterproof_read_model.incident_summaries "
            "(tenant_id, incident_id, run_id, scope, billing_period_id, origin, "
            "source_manifest_sha256, comparison_status, business_verdict, published_eligible, "
            "non_billing_label, approved_for_explorer, approved_by, approved_at, "
            "affected_business_keys, coverage_reasons, diff_digest, sanitized_slice, "
            "redacted_references, summary_note) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, false, "
            "'UNPUBLISHED_NON_BILLING_EVIDENCE', %s, %s, %s, %s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (tenant_id, incident_id) DO UPDATE SET "
            "approved_for_explorer = EXCLUDED.approved_for_explorer, "
            "approved_by = EXCLUDED.approved_by, "
            "approved_at = EXCLUDED.approved_at",
            (
                tenant_clean,
                incident_clean,
                run_clean,
                scope_clean,
                period_clean,
                origin,
                manifest_clean,
                comparison_status,
                business_verdict,
                approved_for_explorer,
                approver,
                approved_at,
                Jsonb(keys_clean),
                Jsonb(reasons_clean),
                diff_digest_clean,
                Jsonb(slice_clean),
                Jsonb(refs_clean),
                note_clean,
            ),
        )
