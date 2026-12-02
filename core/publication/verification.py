"""Independent oracle comparison and immutable candidate/coverage persistence."""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

from psycopg.types.json import Jsonb

from core.comparator import canonical_json_bytes, canonical_sha256, compare_candidates
from core.publication.coverage import evaluate_coverage


def _matching_row(rows: list[dict[str, Any]], scope: str, origin: str) -> dict[str, Any]:
    matching = [row for row in rows if row["case_id"] == scope and row["origin"] == origin]
    if len(matching) != 1:
        raise ValueError("candidate scope is missing or duplicated")
    return matching[0]


def _has_in_cut_invoice_receipt(snapshot: dict[str, Any], scope: str) -> bool:
    manifest = snapshot.get("source_manifest", {})
    declared = set(manifest.get("candidate_receipt_ids", {}).get(scope, []))
    admitted = set(manifest.get("receipt_ids", []))
    in_cut = declared & admitted
    return any(
        row.get("source_kind") == "INVOICE" and row.get("source_receipt_id") in in_cut
        for row in snapshot.get("tables", {}).get("source_receipts", [])
    )


def invoice_matches(
    rows: list[dict[str, Any]],
    scope: str,
    origin: str,
    *,
    invoice_in_scope: bool | None = None,
) -> bool:
    facts = _matching_row(rows, scope, origin)["facts"]
    in_scope = (
        ("counted_invoice_source_event_ids" in facts)
        if invoice_in_scope is None
        else invoice_in_scope
    )
    amount = facts.get("invoice_amount_usd")
    delta = facts.get("invoice_delta")
    if in_scope:
        return amount is not None and delta is not None and Decimal(delta) == 0
    return delta is None or Decimal(delta) == 0


def finalize_execution(
    connection: Any,
    snapshot: dict[str, Any],
    candidate: dict[str, Any],
    run_id: str,
    scope: str,
    oracle_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    manifest = snapshot["source_manifest"]
    tenant = manifest["tenant_id"]
    with connection.transaction():
        run = connection.execute(
            "SELECT manifest_sha256,state FROM meterproof.replay_runs WHERE tenant_id=%s AND run_id=%s",
            (tenant, run_id),
        ).fetchone()
        if (
            run != (manifest["manifest_sha256"], "RUNNING")
            or candidate.get("run_id") != run_id
            or candidate["manifest_sha256"] != manifest["manifest_sha256"]
        ):
            raise ValueError("execution binding differs")
        if candidate["candidate_digest"] != canonical_sha256(candidate["rows"]):
            raise ValueError("candidate digest differs")
        oracle = oracle_rows
        comparison, keys = compare_candidates(
            candidate["rows"],
            oracle,
            left_manifest_sha256=manifest["manifest_sha256"],
            right_manifest_sha256=manifest["manifest_sha256"],
        )
        coverage = evaluate_coverage(snapshot, candidate["rows"], scope)
        facts = _matching_row(candidate["rows"], scope, manifest["origin"])["facts"]
        in_scope = ("counted_invoice_source_event_ids" in facts) or _has_in_cut_invoice_receipt(
            snapshot, scope
        )
        if in_scope and (
            facts.get("invoice_amount_usd") is None or facts.get("invoice_delta") is None
        ):
            coverage["unresolved_items"] = sorted(
                {*coverage["unresolved_items"], "INVOICE_NULL_AMOUNT_OR_DELTA"}
            )
            coverage["passed"] = False
        eligible = comparison == "EQUAL" and coverage["passed"]
        balanced = invoice_matches(
            candidate["rows"], scope, manifest["origin"], invoice_in_scope=in_scope
        )
        verdict = (
            "VERIFIED" if eligible and balanced else "MISMATCH" if eligible else "UNDETERMINED"
        )
        eligible = verdict == "VERIFIED"
        connection.execute(
            "UPDATE meterproof.replay_runs SET state='COMPLETED',completed_at=clock_timestamp() WHERE tenant_id=%s AND run_id=%s",
            (tenant, run_id),
        )
        connection.execute(
            "INSERT INTO meterproof.batch_candidates VALUES (%s,%s,%s,%s,%s)",
            (tenant, run_id, "dbt-v1", manifest["sql_git_sha"], candidate["candidate_digest"]),
        )
        connection.execute(
            "INSERT INTO meterproof.candidate_payloads VALUES (%s,%s,%s,%s,%s,%s)",
            (
                tenant,
                run_id,
                "dbt-v1",
                canonical_json_bytes(candidate["rows"]).decode(),
                Jsonb(json.loads(canonical_json_bytes(candidate["rows"]))),
                manifest["price_policy_version"],
            ),
        )
        connection.execute(
            "INSERT INTO meterproof.coverage_evidence VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING",
            (tenant, manifest["manifest_sha256"], scope, Jsonb(coverage)),
        )
        connection.execute(
            "INSERT INTO meterproof.verification_decisions(tenant_id,run_id,scope,batch_candidate_id,origin,manifest_sha256,comparison_status,business_verdict,coverage_summary,source_exclusions,affected_business_keys,unresolved_items,policy_version,published_eligible) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                tenant,
                run_id,
                scope,
                "dbt-v1",
                manifest["origin"],
                manifest["manifest_sha256"],
                comparison,
                verdict,
                Jsonb(coverage),
                Jsonb(coverage["source_exclusions"]),
                Jsonb(keys),
                Jsonb(coverage["unresolved_items"]),
                manifest["price_policy_version"],
                eligible,
            ),
        )
    return {
        "comparison_status": comparison,
        "business_verdict": verdict,
        "published_eligible": eligible,
        "affected_business_keys": keys,
        "coverage": coverage,
        "oracle_rows": oracle,
    }
