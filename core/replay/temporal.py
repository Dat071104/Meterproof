"""Pinned snapshot membership and SQL attribution; no timestamp-only stability claim."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC
from typing import Any

import psycopg
from psycopg.rows import dict_row

ATTRIBUTION_POLICY = "earliest-admitted-app-receipt-v1"

# Select the whole latest revision before considering period membership or outcome.
TEMPORAL_SQL = """
WITH admitted AS MATERIALIZED (
    SELECT r.*, rev.revision_number
    FROM meterproof.source_receipts r
    LEFT JOIN meterproof.provider_observation_revisions rev
      USING (tenant_id, source_receipt_id)
    WHERE r.tenant_id=%s AND r.source_receipt_id=ANY(%s)
), ranked AS (
    SELECT r.*, row_number() OVER (
        PARTITION BY provider_id, provider_account_ref, provider_generation_id
        ORDER BY first_observed_at DESC, revision_number DESC) AS revision_rank
    FROM admitted r WHERE source_kind='PROVIDER'
), current_evidence AS (
    SELECT r.*, anchor.source_receipt_id AS anchor_receipt_id,
        CASE WHEN r.provider_attempt_id IS NULL THEN r.occurred_at
             ELSE anchor.occurred_at END AS period_effective_at,
        CASE WHEN r.provider_attempt_id IS NULL THEN 'UNLINKED_PROVIDER_EVIDENCE'
             WHEN anchor.source_receipt_id IS NULL THEN 'MISSING_ADMITTED_APP_ANCHOR'
             ELSE NULL END AS attribution_unresolved
    FROM ranked r
    LEFT JOIN LATERAL (
        SELECT a.source_receipt_id, a.occurred_at FROM admitted a
        WHERE a.source_kind='APP' AND a.tenant_id=r.tenant_id AND a.origin=r.origin
          AND a.provider_attempt_id=r.provider_attempt_id
        ORDER BY a.occurred_at, a.first_observed_at, a.source_receipt_id LIMIT 1
    ) anchor ON TRUE
    WHERE revision_rank=1
)
SELECT source_receipt_id, revision_number, anchor_receipt_id,
       period_effective_at, attribution_unresolved, outcome, known_provider_cost_usd
FROM current_evidence
WHERE %s::timestamptz IS NULL
   OR period_effective_at IS NULL
   OR (period_effective_at >= %s::timestamptz AND period_effective_at < %s::timestamptz)
ORDER BY source_receipt_id
"""


def select_provider_evidence(
    connection: psycopg.Connection[Any],
    cut: dict[str, Any],
    *,
    start: str | None = None,
    end: str | None = None,
) -> list[dict[str, Any]]:
    """Replay SQL over explicit admitted membership, never recompute membership from T."""
    if cut.get("attribution_policy") != ATTRIBUTION_POLICY:
        raise ValueError("unsupported attribution policy")
    with connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute(TEMPORAL_SQL, (cut["tenant_id"], cut["receipt_ids"], start, start, end))
        return cursor.fetchall()


def capture_cut(
    connection: psycopg.Connection[Any],
    *,
    tenant_id: str,
    origin: str,
    as_known_at: str,
    receipt_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Call inside the caller's REPEATABLE READ transaction, sharing its snapshot."""
    isolation = connection.execute("SHOW transaction_isolation").fetchone()
    if isolation != ("repeatable read",):
        raise ValueError("cut capture requires repeatable read")
    with connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            "SELECT r.source_receipt_id,r.provider_id,r.provider_account_ref, "
            "a.admitted_at,a.admission_xid::text,rev.revision_number "
            "FROM meterproof.source_receipts r JOIN meterproof.source_admissions a "
            "USING (tenant_id,source_receipt_id) "
            "LEFT JOIN meterproof.provider_observation_revisions rev "
            "USING (tenant_id,source_receipt_id) "
            "WHERE r.tenant_id=%s AND r.origin=%s AND r.first_observed_at<=%s "
            "AND (%s::text[] IS NULL OR r.source_receipt_id=ANY(%s)) "
            "ORDER BY r.source_receipt_id",
            (tenant_id, origin, as_known_at, receipt_ids, receipt_ids),
        )
        rows = cursor.fetchall()
    snapshot = connection.execute("SELECT pg_current_snapshot()::text").fetchone()
    assert snapshot is not None
    cut: dict[str, Any] = {
        "schema": "meterproof.p3.pinned-cut.v1",
        "tenant_id": tenant_id,
        "origin": origin,
        "as_known_at": as_known_at,
        "snapshot": snapshot[0],
        "attribution_policy": ATTRIBUTION_POLICY,
        "receipt_ids": [r["source_receipt_id"] for r in rows],
        "metadata_by_receipt_id": {
            r["source_receipt_id"]: {
                **{k: v for k, v in r.items() if k not in {"source_receipt_id", "admitted_at"}},
                "admitted_at": r["admitted_at"].astimezone(UTC).isoformat(),
            }
            for r in rows
        },
    }
    cut["anchor_receipt_ids"] = {
        r["source_receipt_id"]: r["anchor_receipt_id"]
        for r in select_provider_evidence(connection, cut)
    }
    cut["cut_sha256"] = hashlib.sha256(
        json.dumps(cut, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return cut
