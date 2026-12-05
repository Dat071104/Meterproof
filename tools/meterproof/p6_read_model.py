"""Private P6 runner helpers for provisioning meterproof_read and seeding sanitized read models."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

READ_ROLE = "meterproof_read"
_ALLOWED_ORIGINS = frozenset({"PRODUCTION", "PILOT", "SANDBOX", "SYNTHETIC"})
_ALLOWED_SLICE_KEYS = frozenset({"case_id", "field", "origin", "left_value", "right_value"})
_FORBIDDEN_TEXT_PATTERNS = (
    re.compile(r"sk-or-v1-[A-Za-z0-9_-]+"),
    re.compile(r"Bearer\s+[A-Za-z0-9._-]+", re.IGNORECASE),
    re.compile(r"[A-Za-z]:\\"),
)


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
    cleaned = value.strip()[:max_len]
    for pattern in _FORBIDDEN_TEXT_PATTERNS:
        if pattern.search(cleaned):
            raise ValueError("forbidden secret or local path pattern in diagnostic text")
    return cleaned


def _sanitize_slice_rows(
    row_diffs: Mapping[str, Sequence[Mapping[str, Any]]] | None,
    *,
    expected_origin: str,
) -> list[dict[str, str]]:
    if not row_diffs:
        return []
    sanitized: list[dict[str, str]] = []
    for group_name in ("sql_flink", "sql_oracle", "flink_oracle"):
        for item in row_diffs.get(group_name, ()):
            if len(sanitized) >= 25:
                break
            left = item.get("left") or {}
            right = item.get("right") or {}
            entry = {
                "case_id": _sanitize_text(str(item.get("case_id", "")), max_len=80),
                "field": _sanitize_text(str(item.get("field", "")), max_len=80),
                "origin": _sanitize_text(str(item.get("origin", expected_origin)), max_len=20),
                "left_value": _sanitize_text(str(left.get("value")), max_len=64),
                "right_value": _sanitize_text(str(right.get("value")), max_len=64),
            }
            if set(entry) != _ALLOWED_SLICE_KEYS or entry["origin"] != expected_origin:
                raise ValueError("invalid sanitized slice entry")
            sanitized.append(entry)
    return sanitized


def redact_reference_id(source_kind: str, raw_identifier: str) -> str:
    """Create a bounded redacted reference identifier without leaking raw payloads."""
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
    keys_clean = [_sanitize_text(k, max_len=80) for k in list(affected_business_keys)[:20]]
    reasons_clean = [_sanitize_text(r, max_len=160) for r in list(coverage_reasons)[:20]]
    refs_clean = [_sanitize_text(r, max_len=80) for r in list(redacted_references)[:20]]
    slice_clean = _sanitize_slice_rows(row_diffs, expected_origin=origin)
    note_clean = _sanitize_text(summary_note, max_len=240)
    approved_at = datetime.now(tz=UTC) if approved_for_explorer else None
    approver = (
        _sanitize_text(approved_by, max_len=80) if (approved_for_explorer and approved_by) else None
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
                tenant_id,
                incident_id,
                run_id,
                scope,
                billing_period_id,
                origin,
                source_manifest_sha256,
                comparison_status,
                business_verdict,
                approved_for_explorer,
                approver,
                approved_at,
                Jsonb(keys_clean),
                Jsonb(reasons_clean),
                diff_digest,
                Jsonb(slice_clean),
                Jsonb(refs_clean),
                note_clean,
            ),
        )
