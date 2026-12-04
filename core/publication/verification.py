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


def _has_known_missing_or_pending_segment(snapshot: dict[str, Any]) -> bool:
    manifest = snapshot.get("source_manifest", {})
    invoice_scope = manifest.get("invoice_scope", {})
    persisted = [
        row.get("coverage_evidence")
        for row in snapshot.get("tables", {}).get("invoice_imports", [])
        if isinstance(row, dict)
    ]
    declared = list((invoice_scope.get("coverage_by_import_id") or {}).values())
    for evidence in (*persisted, *declared):
        if not isinstance(evidence, dict):
            continue
        if evidence.get("evidence_state") in {"INCOMPLETE", "PENDING"}:
            return True
        segments = evidence.get("segments")
        if (
            isinstance(segments, dict)
            and isinstance(segments.get("missing"), list)
            and segments["missing"]
        ):
            return True
        exclusions = evidence.get("exclusions")
        if isinstance(exclusions, list) and any(
            isinstance(item, dict) and item.get("exception_code") == "MISSING_EXPECTED_SEGMENT"
            for item in exclusions
        ):
            return True
    return False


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
            "VERIFIED"
            if eligible and balanced
            else "MISMATCH"
            if eligible
            else "INCOMPLETE"
            if _has_known_missing_or_pending_segment(snapshot)
            else "UNDETERMINED"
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


def finalize_p5_execution(
    connection: Any,
    snapshot: dict[str, Any],
    candidate: dict[str, Any],
    run_id: str,
    scope: str,
    *,
    oracle_rows: list[dict[str, Any]] | None = None,
    flink_rows: list[dict[str, Any]] | None = None,
    proof: dict[str, Any] | None,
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
        allow_missing_rows = proof is not None and proof.get("status") in {
            "ERROR",
            "NOT_COMPARABLE",
        }
        if (oracle_rows is None or flink_rows is None) and not allow_missing_rows:
            raise ValueError("oracle_rows and flink_rows required")
        oracle = oracle_rows or []
        from core.comparator.p5_preflight import validate_proof
        from core.comparator.p5_result import three_way_diff

        reason = validate_proof(
            proof,
            run_id=run_id,
            manifest_sha256=manifest["manifest_sha256"],
            rows={
                "sql": candidate["rows"],
                "flink": flink_rows or [],
                "oracle": oracle,
            },
        )
        diff: dict[str, Any]
        if allow_missing_rows and (oracle_rows is None or flink_rows is None):
            comparison = str(proof["status"]) if proof is not None else "ERROR"
            keys = []
            diff = {"comparison_status": comparison, "row_diffs": {}, "aggregates": {}}
        else:
            assert oracle_rows is not None and flink_rows is not None
            try:
                diff = three_way_diff(
                    sql_rows=candidate["rows"],
                    flink_rows=flink_rows,
                    oracle_rows=oracle_rows,
                    memberships=manifest["candidate_receipt_ids"],
                )
                comparison = "NOT_COMPARABLE" if reason else diff["comparison_status"]
                if proof is not None and proof.get("status") == "ERROR":
                    comparison = "ERROR"
                keys = sorted(
                    {
                        f"{r['case_id']}.{r['field']}"
                        for pair in diff["row_diffs"].values()
                        for r in pair
                    }
                )
            except (ValueError, TypeError, ArithmeticError) as error:
                comparison, keys = "ERROR", []
                reason = "INVALID_CANDIDATE: " + str(error)
                diff = {"comparison_status": "ERROR", "row_diffs": {}, "aggregates": {}}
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
        if reason:
            coverage["unresolved_items"] = sorted({*coverage["unresolved_items"], reason})
            coverage["passed"] = False
        diagnostic = proof.get("diagnostic") if isinstance(proof, dict) else None
        if isinstance(diagnostic, str) and diagnostic:
            coverage["diagnostic"] = diagnostic
            diff["diagnostic"] = diagnostic
            if reason:
                coverage["unresolved_items"] = sorted(
                    {*coverage["unresolved_items"], f"{reason}: {diagnostic}"}
                )
        eligible = comparison == "EQUAL" and coverage["passed"]
        balanced = invoice_matches(
            candidate["rows"], scope, manifest["origin"], invoice_in_scope=in_scope
        )
        verdict = (
            "VERIFIED"
            if eligible and balanced
            else "MISMATCH"
            if eligible
            else "INCOMPLETE"
            if _has_known_missing_or_pending_segment(snapshot)
            else "UNDETERMINED"
        )
        eligible = verdict == "VERIFIED"
        diff.update(
            schema_version="1",
            comparison_status=comparison,
            business_verdict=verdict,
            published_eligible=eligible,
            reason=reason,
        )
        diff["source_coverage"] = (proof or {}).get("source_coverage", {})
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
        "diff": diff,
    }
