"""Binding-scoped generation linkage checks inside the caller's transaction."""

from typing import Any

import psycopg


class GenerationAttemptConflict(Exception):
    """A generation is already linked to another tenant/attempt."""


def guard_generation_link(
    connection: psycopg.Connection[Any],
    *,
    tenant_id: str,
    provider_attempt_id: str | None,
    provider_id: str | None,
    provider_account_ref: str | None,
    provider_generation_id: str | None,
) -> None:
    if provider_generation_id is None:
        return
    connection.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(jsonb_build_array("
        "%s::text, %s::text, %s::text)::text, 0))",
        (provider_id, provider_account_ref, provider_generation_id),
    )
    if provider_attempt_id is None:
        return
    row = connection.execute(
        "SELECT 1 FROM ("
        "SELECT tenant_id, provider_attempt_id, provider_id, provider_account_ref, provider_generation_id "
        "FROM meterproof.provider_attempts UNION ALL "
        "SELECT tenant_id, provider_attempt_id, provider_id, provider_account_ref, provider_generation_id "
        "FROM meterproof.source_receipts) AS links "
        "WHERE provider_id=%s AND provider_account_ref=%s AND provider_generation_id=%s "
        "AND provider_attempt_id IS NOT NULL "
        "AND (tenant_id, provider_attempt_id) <> (%s, %s) LIMIT 1",
        (provider_id, provider_account_ref, provider_generation_id, tenant_id, provider_attempt_id),
    ).fetchone()
    if row is not None:
        raise GenerationAttemptConflict
