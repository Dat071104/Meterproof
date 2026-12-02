"""Independent oracle comparison and immutable candidate/coverage persistence."""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

from psycopg.types.json import Jsonb

from core.comparator import canonical_json_bytes, canonical_sha256, compare_candidates
from core.publication.coverage import evaluate_coverage


def invoice_matches(rows: list[dict[str, Any]], scope: str, origin: str) -> bool:
    matching = [row for row in rows if row["case_id"] == scope and row["origin"] == origin]
    if len(matching) != 1:
        raise ValueError("candidate scope is missing or duplicated")
    delta = matching[0]["facts"].get("invoice_delta")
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
        eligible = comparison == "EQUAL" and coverage["passed"]
        balanced = invoice_matches(candidate["rows"], scope, manifest["origin"])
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
