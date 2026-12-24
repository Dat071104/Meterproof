"""Read-only per-case benchmark artifact collector with explicit DB bindings (H5)."""

from __future__ import annotations

import hashlib
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def parse_dbt_build_artifacts(
    *,
    manifest_path: Path | None,
    run_results_path: Path | None,
    dbt_exit_code: int | None,
    dbt_command: list[str] | None = None,
) -> dict[str, Any]:
    """Parse dbt manifest.json and run_results.json into normalized B0 evidence."""
    if manifest_path is None or not manifest_path.is_file():
        return {
            "dbt_command": dbt_command,
            "dbt_exit_code": dbt_exit_code,
            "dbt_which": None,
            "manifest_present": False,
            "run_results_present": bool(run_results_path and run_results_path.is_file()),
            "required_models": [],
            "executed_models": [],
            "failed_models": [],
            "required_tests": [],
            "executed_tests": [],
            "failed_or_error_or_skipped_tests": [],
        }
    manifest_doc = json.loads(manifest_path.read_text(encoding="utf-8"))
    nodes = manifest_doc.get("nodes", {})
    req_models = sorted(uid for uid, node in nodes.items() if node.get("resource_type") == "model")
    req_tests = sorted(uid for uid, node in nodes.items() if node.get("resource_type") == "test")

    if run_results_path is None or not run_results_path.is_file():
        return {
            "dbt_command": dbt_command,
            "dbt_exit_code": dbt_exit_code,
            "dbt_which": None,
            "manifest_present": True,
            "run_results_present": False,
            "required_models": req_models,
            "executed_models": [],
            "failed_models": [],
            "required_tests": req_tests,
            "executed_tests": [],
            "failed_or_error_or_skipped_tests": [],
        }

    rr_doc = json.loads(run_results_path.read_text(encoding="utf-8"))
    dbt_which = (rr_doc.get("args") or {}).get("which")
    results = rr_doc.get("results") or []
    req_model_set = set(req_models)
    req_test_set = set(req_tests)

    exec_models: list[str] = []
    failed_models: list[str] = []
    exec_tests: list[str] = []
    failed_tests: list[str] = []
    for entry in results:
        uid = str(entry.get("unique_id", ""))
        status = str(entry.get("status", "")).lower()
        if uid in req_model_set:
            exec_models.append(uid)
            if status != "success":
                failed_models.append(uid)
        elif uid in req_test_set:
            exec_tests.append(uid)
            if status != "pass":
                failed_tests.append(uid)

    return {
        "dbt_command": dbt_command,
        "dbt_exit_code": dbt_exit_code,
        "dbt_which": dbt_which,
        "manifest_present": True,
        "run_results_present": True,
        "required_models": req_models,
        "executed_models": sorted(exec_models),
        "failed_models": sorted(failed_models),
        "required_tests": req_tests,
        "executed_tests": sorted(exec_tests),
        "failed_or_error_or_skipped_tests": sorted(failed_tests),
    }


def _read_attempt_log_details(
    log_path: Path | None,
    *,
    expected_binding: dict[str, str],
    expected_outcome: str | None,
) -> dict[str, Any]:
    """Retain and validate publication-attempt bytes, binding, outcome and reason (M7)."""
    if log_path is None or not log_path.is_file():
        return {
            "attempt_log_path": str(log_path) if log_path is not None else None,
            "attempt_log_sha256": None,
            "parsed_binding": {},
            "parsed_outcome": None,
            "exception": None,
            "valid": False,
            "validation_reason": "MISSING_ATTEMPT_LOG",
        }
    sha = _sha256_file(log_path)
    text = log_path.read_text(encoding="utf-8", errors="replace")
    try:
        doc = json.loads(text)
    except json.JSONDecodeError:
        return {
            "attempt_log_path": str(log_path),
            "attempt_log_sha256": sha,
            "parsed_binding": {},
            "parsed_outcome": None,
            "exception": None,
            "valid": False,
            "validation_reason": "INVALID_ATTEMPT_LOG_FORMAT",
        }
    if not isinstance(doc, dict):
        return {
            "attempt_log_path": str(log_path),
            "attempt_log_sha256": sha,
            "parsed_binding": {},
            "parsed_outcome": None,
            "exception": None,
            "valid": False,
            "validation_reason": "INVALID_ATTEMPT_LOG_FORMAT",
        }
    parsed_binding = {key: doc.get(key) for key in expected_binding}
    mismatched = [key for key, value in expected_binding.items() if doc.get(key) != value]
    if mismatched:
        reason = f"ATTEMPT_BINDING_MISMATCH:{','.join(sorted(mismatched))}"
        valid = False
    elif doc.get("schema") != "meterproof.p7.publication_attempt.v1":
        reason = "INVALID_ATTEMPT_LOG_SCHEMA"
        valid = False
    elif not isinstance(doc.get("outcome"), str) or not doc["outcome"]:
        reason = "MISSING_ATTEMPT_OUTCOME"
        valid = False
    elif doc.get("call") != "core.publication.publisher.publish":
        reason = "MISSING_PUBLISH_CALL_BINDING"
        valid = False
    elif doc.get("result") != doc.get("outcome"):
        reason = "PUBLISH_CALL_RESULT_MISMATCH"
        valid = False
    elif expected_outcome is not None and doc.get("outcome") != expected_outcome:
        reason = f"OUTCOME_MISMATCH:{doc.get('outcome')}!={expected_outcome}"
        valid = False
    else:
        reason = "OK"
        valid = True
    return {
        "attempt_log_path": str(log_path),
        "attempt_log_sha256": sha,
        "parsed_binding": parsed_binding,
        "parsed_outcome": doc.get("outcome"),
        "exception": doc.get("exception") or doc.get("error"),
        "valid": valid,
        "validation_reason": reason,
    }


def _read_bound_attempt_log(
    log_path: Path | None,
    *,
    expected_binding: dict[str, str],
    expected_outcome: str,
) -> tuple[str | None, bool, str]:
    """Compatibility helper returning hash, validity and reason for an attempt log (M7)."""
    details = _read_attempt_log_details(
        log_path,
        expected_binding=expected_binding,
        expected_outcome=expected_outcome,
    )
    return (
        details["attempt_log_sha256"],
        details["valid"],
        details["validation_reason"],
    )


def fetch_core_decision_readonly(
    dsn: str,
    *,
    tenant_id: str,
    manifest_run_label: str,
    run_id: str | None,
    scope: str,
    billing_period_id: str,
    origin: str,
    manifest_sha256: str,
    price_policy_version: str,
    sql_execution_id: str,
    sealed_bundle_digest: str,
    stream_execution_id: str | None = None,
    publication_attempt_outcome: str | None = None,
    publication_attempt_log_path: Path | None = None,
) -> dict[str, Any]:
    """Select one exact publication execution and retain all attempt evidence (H5/M7)."""
    norm_dsn = dsn.replace("postgresql+psycopg://", "postgresql://", 1)
    t0 = time.perf_counter_ns()
    expected_binding: dict[str, str] = {
        "tenant_id": tenant_id,
        "manifest_run_label": manifest_run_label,
        "run_id": str(run_id or ""),
        "scope": scope,
        "billing_period_id": billing_period_id,
        "origin": origin,
        "manifest_sha256": manifest_sha256,
        "price_policy_version": price_policy_version,
        "sealed_bundle_digest": sealed_bundle_digest,
        "sql_execution_id": sql_execution_id,
        "stream_execution_id": str(stream_execution_id or ""),
    }
    attempt = _read_attempt_log_details(
        publication_attempt_log_path,
        expected_binding=expected_binding,
        expected_outcome=publication_attempt_outcome,
    )

    def _no_decision(status: str, reason: str, *, lookup_ms: float) -> dict[str, Any]:
        evidence = {
            **attempt,
            "attempt_log_bound": bool(attempt["valid"]),
            "attempt_log_status": attempt["validation_reason"],
            "expected_binding": expected_binding,
            "published_for_this_run": False,
            "pointer_version": 0,
            "movement_kind": None,
            "pointer_movements": [],
        }
        return {
            "binding_status": status,
            "binding_reason": reason,
            "comparison_status": None,
            "business_verdict": None,
            "published_eligible": None,
            "publication_outcome": "NOT_MEASURED",
            "candidate_payload": None,
            "candidate_payload_sha256": None,
            "candidate_policy_version": None,
            "candidate_id": None,
            "candidate_canonical_payload": None,
            "manifest_run_label": manifest_run_label,
            "provenance": dict(expected_binding),
            "stream_execution_id": stream_execution_id,
            "stream_candidates": [],
            "sink_commit_receipts": [],
            "pointer_movements": [],
            "sql_execution_id": sql_execution_id,
            "affected_business_keys": [],
            "unresolved_items": [],
            "source_exclusions": [],
            "publication_evidence": evidence,
            "db_lookup_ms": lookup_ms,
        }

    if not run_id:
        attempt["valid"] = False
        attempt["validation_reason"] = "MISSING_PUBLICATION_RUN_BINDING"
        return _no_decision(
            "MISSING_PUBLICATION_RUN_BINDING",
            "MISSING_PUBLICATION_RUN_BINDING",
            lookup_ms=round((time.perf_counter_ns() - t0) / 1_000_000, 4),
        )
    if not manifest_run_label:
        attempt["valid"] = False
        attempt["validation_reason"] = "MISSING_MANIFEST_RUN_LABEL"
        return _no_decision(
            "NOT_MEASURED",
            "MISSING_MANIFEST_RUN_LABEL",
            lookup_ms=round((time.perf_counter_ns() - t0) / 1_000_000, 4),
        )

    with psycopg.connect(norm_dsn) as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT d.tenant_id, d.run_id, d.scope, d.batch_candidate_id, d.origin,
                       d.manifest_sha256, d.policy_version AS decision_policy_version,
                       d.comparison_status, d.business_verdict, d.published_eligible,
                       d.affected_business_keys, d.unresolved_items, d.source_exclusions,
                       r.state AS replay_state,
                       r.manifest_sha256 AS replay_manifest_sha256,
                       m.run_id AS manifest_run_label,
                       m.billing_period_id AS manifest_billing_period_id,
                       m.origin AS manifest_origin,
                       m.price_policy_version AS manifest_price_policy_version,
                       e.run_id AS publication_run_id,
                       e.expected_pointer_version,
                       e.billing_period_id AS publication_billing_period_id,
                       e.origin AS publication_origin,
                       cp.policy_version AS candidate_policy_version,
                       b.candidate_id AS candidate_id,
                       b.output_sha256 AS candidate_payload_sha256,
                       cp.canonical_payload AS candidate_canonical_payload,
                       cp.payload AS candidate_payload
                  FROM meterproof.verification_decisions d
                  JOIN meterproof.replay_runs r
                    ON r.tenant_id = d.tenant_id AND r.run_id = d.run_id
                   AND r.manifest_sha256 = d.manifest_sha256
                  JOIN meterproof.source_manifests m
                    ON m.tenant_id = d.tenant_id
                   AND m.manifest_sha256 = d.manifest_sha256
                  JOIN meterproof.publication_executions e
                    ON e.tenant_id = d.tenant_id AND e.run_id = d.run_id AND e.scope = d.scope
                  JOIN meterproof.batch_candidates b
                    ON b.tenant_id = d.tenant_id AND b.run_id = d.run_id
                   AND b.candidate_id = d.batch_candidate_id
                  JOIN meterproof.candidate_payloads cp
                    ON cp.tenant_id = d.tenant_id AND cp.run_id = d.run_id
                   AND cp.candidate_id = d.batch_candidate_id
                   AND cp.policy_version = d.policy_version
                 WHERE d.tenant_id = %s
                   AND d.run_id = %s
                   AND d.scope = %s
                   AND e.billing_period_id = %s
                   AND e.origin = %s
                   AND d.origin = %s
                   AND d.manifest_sha256 = %s
                   AND r.manifest_sha256 = %s
                   AND m.billing_period_id = %s
                   AND m.origin = %s
                   AND m.price_policy_version = d.policy_version
                   AND d.policy_version = %s
                   AND cp.policy_version = d.policy_version
                """,
                (
                    tenant_id,
                    run_id,
                    scope,
                    billing_period_id,
                    origin,
                    origin,
                    manifest_sha256,
                    manifest_sha256,
                    billing_period_id,
                    origin,
                    price_policy_version,
                ),
            )
            decision_rows = [dict(row) for row in cur.fetchall()]
            cur.execute(
                """
                SELECT report_version_id, run_id, billing_period_id, origin,
                       source_manifest_sha256, business_verdict
                  FROM meterproof.report_versions
                 WHERE tenant_id = %s AND run_id = %s AND scope = %s
                   AND billing_period_id = %s AND origin = %s
                   AND source_manifest_sha256 = %s
                 ORDER BY published_at ASC, report_version_id ASC
                """,
                (tenant_id, run_id, scope, billing_period_id, origin, manifest_sha256),
            )
            report_rows = [dict(row) for row in cur.fetchall()]
            cur.execute(
                """
                SELECT pointer_version, current_report_version_id, movement_kind
                  FROM meterproof.report_pointers
                 WHERE tenant_id = %s AND scope = %s AND billing_period_id = %s AND origin = %s
                """,
                (tenant_id, scope, billing_period_id, origin),
            )
            ptr_row = cur.fetchone()
            cur.execute(
                """
                SELECT movement_id, from_report_version_id, to_report_version_id,
                       pointer_version, movement_kind, moved_at::text AS moved_at
                  FROM meterproof.pointer_movements
                 WHERE tenant_id = %s AND scope = %s AND billing_period_id = %s AND origin = %s
                 ORDER BY movement_id ASC
                """,
                (tenant_id, scope, billing_period_id, origin),
            )
            pointer_movements = [dict(row) for row in cur.fetchall()]
            stream_candidates: list[dict[str, Any]] = []
            sink_commit_receipts: list[dict[str, Any]] = []
            if stream_execution_id:
                cur.execute(
                    """
                    SELECT execution_id, tenant_id, origin, billing_period_id,
                           price_policy_version, case_id, descriptor_sha256,
                           source_manifest_sha256, facts, finalized,
                           finalized_watermark_ms, candidate_sha256
                      FROM meterproof_stream.stream_candidates
                     WHERE execution_id = %s AND tenant_id = %s AND origin = %s
                       AND billing_period_id = %s AND price_policy_version = %s
                       AND source_manifest_sha256 = %s
                     ORDER BY case_id ASC
                    """,
                    (
                        stream_execution_id,
                        tenant_id,
                        origin,
                        billing_period_id,
                        price_policy_version,
                        manifest_sha256,
                    ),
                )
                stream_candidates = [dict(row) for row in cur.fetchall()]
                cur.execute(
                    """
                    SELECT execution_id, tenant_id, descriptor_sha256, source_manifest_sha256,
                           commit_seq, case_count, canonical_digest, last_committed_offset_vector,
                           finalized_watermark_ms
                      FROM meterproof_stream.sink_commit_receipts
                     WHERE execution_id = %s AND tenant_id = %s AND source_manifest_sha256 = %s
                     ORDER BY commit_seq ASC
                    """,
                    (stream_execution_id, tenant_id, manifest_sha256),
                )
                sink_commit_receipts = [dict(row) for row in cur.fetchall()]
        conn.rollback()

    lookup_ms = round((time.perf_counter_ns() - t0) / 1_000_000, 4)
    expected_row_values = {
        "tenant_id": tenant_id,
        "run_id": run_id,
        "scope": scope,
        "origin": origin,
        "manifest_sha256": manifest_sha256,
        "replay_manifest_sha256": manifest_sha256,
        "manifest_run_label": manifest_run_label,
        "manifest_billing_period_id": billing_period_id,
        "manifest_origin": origin,
        "manifest_price_policy_version": price_policy_version,
        "publication_run_id": run_id,
        "publication_billing_period_id": billing_period_id,
        "publication_origin": origin,
        "decision_policy_version": price_policy_version,
        "candidate_policy_version": price_policy_version,
    }
    exact_rows = [
        row
        for row in decision_rows
        if all(row.get(key) == value for key, value in expected_row_values.items())
    ]

    if not exact_rows:
        binding_status = "NOT_MEASURED"
        binding_reason = "NO_MATCHING_DECISION_OR_CANDIDATE_BINDING"
        dec_row = None
    elif len(exact_rows) > 1:
        binding_status = "AMBIGUOUS_EXECUTION_BINDING"
        binding_reason = "MULTIPLE_MATCHING_DECISION_CANDIDATE_BINDINGS"
        dec_row = None
    else:
        binding_status = "BOUND"
        binding_reason = "OK"
        dec_row = exact_rows[0]

    published_for_run = bool(report_rows) and all(
        row.get("run_id") == run_id
        and row.get("source_manifest_sha256") == manifest_sha256
        and row.get("billing_period_id") == billing_period_id
        and row.get("origin") == origin
        for row in report_rows
    )
    if dec_row is None:
        result = _no_decision(binding_status, binding_reason, lookup_ms=lookup_ms)
        evidence = result["publication_evidence"]
        evidence.update(
            {
                "published_for_this_run": published_for_run,
                "pointer_version": ptr_row["pointer_version"] if ptr_row else 0,
                "movement_kind": ptr_row["movement_kind"] if ptr_row else None,
                "pointer_movements": pointer_movements,
            }
        )
        result.update(
            {
                "stream_candidates": stream_candidates,
                "sink_commit_receipts": sink_commit_receipts,
                "pointer_movements": pointer_movements,
            }
        )
        return result

    logged_outcome = attempt.get("parsed_outcome")
    if not attempt["valid"]:
        pub_outcome = "NOT_MEASURED"
    elif logged_outcome == "PUBLISHED" and published_for_run:
        pub_outcome = "PUBLISHED"
    elif logged_outcome == "PUBLISHED" or published_for_run:
        pub_outcome = "NOT_MEASURED"
        attempt["validation_reason"] = "ATTEMPT_REPORT_ROW_CONFLICT"
    elif logged_outcome in {"DENIED", "STALE", "NOT_ATTEMPTED"}:
        pub_outcome = str(logged_outcome)
    else:
        pub_outcome = "NOT_MEASURED"

    provenance = dict(expected_binding)
    publication_evidence = {
        **attempt,
        "attempt_log_bound": bool(attempt["valid"]),
        "attempt_log_status": attempt["validation_reason"],
        "expected_binding": expected_binding,
        "report_version_count": len(report_rows),
        "published_for_this_run": published_for_run,
        "pointer_version": ptr_row["pointer_version"] if ptr_row else 0,
        "movement_kind": ptr_row["movement_kind"] if ptr_row else None,
        "pointer_movements": pointer_movements,
    }
    return {
        "binding_status": binding_status,
        "binding_reason": binding_reason,
        "comparison_status": dec_row["comparison_status"],
        "business_verdict": dec_row["business_verdict"],
        "published_eligible": bool(dec_row["published_eligible"]),
        "replay_state": dec_row["replay_state"],
        "expected_pointer_version": dec_row["expected_pointer_version"],
        "candidate_payload": dec_row["candidate_payload"],
        "candidate_payload_sha256": dec_row["candidate_payload_sha256"],
        "candidate_policy_version": dec_row["candidate_policy_version"],
        "candidate_id": dec_row["candidate_id"],
        "candidate_canonical_payload": dec_row["candidate_canonical_payload"],
        "manifest_run_label": manifest_run_label,
        "provenance": provenance,
        "stream_execution_id": stream_execution_id,
        "stream_candidates": stream_candidates,
        "sink_commit_receipts": sink_commit_receipts,
        "pointer_movements": pointer_movements,
        "affected_business_keys": list(dec_row["affected_business_keys"] or []),
        "unresolved_items": list(dec_row["unresolved_items"] or []),
        "source_exclusions": list(dec_row["source_exclusions"] or []),
        "publication_outcome": pub_outcome,
        "publication_evidence": publication_evidence,
        "sql_execution_id": sql_execution_id,
        "db_lookup_ms": lookup_ms,
    }


def _is_sha256(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(character in "0123456789abcdef" for character in value.lower())
    )


def _sha256_json_value(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _validate_execution_evidence(
    *,
    binding: dict[str, Any] | None,
    sql: dict[str, Any] | None,
    flink: dict[str, Any] | None,
    core: dict[str, Any] | None,
    bundle: dict[str, Any],
    errors: list[str],
) -> None:
    evidence = bundle.get("execution_evidence")
    if not isinstance(evidence, dict):
        errors.append("MISSING_EXECUTION_EVIDENCE")
        return
    if not isinstance(binding, dict) or not isinstance(sql, dict) or not isinstance(flink, dict):
        errors.append("INCOMPLETE_EXECUTION_EVIDENCE_CONTEXT")
        return

    sql_ev = evidence.get("sql")
    if not isinstance(sql_ev, dict):
        errors.append("MISSING_SQL_EXECUTION_EVIDENCE")
    else:
        meta = sql_ev.get("meta")
        candidate = sql_ev.get("candidate")
        if not isinstance(meta, dict) or not isinstance(candidate, dict):
            errors.append("MISSING_SQL_META_OR_CANDIDATE_ARTIFACT")
        else:
            for hash_key in ("meta_sha256", "candidate_sha256"):
                if not _is_sha256(sql_ev.get(hash_key)):
                    errors.append(f"MISSING_OR_INVALID_SQL_ARTIFACT_HASH:{hash_key}")
            for label, artifact in (("META", meta), ("CANDIDATE", candidate)):
                if artifact.get("execution_id") != binding.get("sql_execution_id"):
                    errors.append(f"SQL_{label}_EXECUTION_BINDING_MISMATCH")
                if artifact.get("run_id") != binding.get("run_id"):
                    errors.append(f"SQL_{label}_PUBLICATION_RUN_BINDING_MISMATCH")
                if artifact.get("manifest_run_label") != binding.get("manifest_run_label"):
                    errors.append(f"SQL_{label}_MANIFEST_RUN_LABEL_MISMATCH")
                if artifact.get("manifest_sha256") != binding.get("manifest_sha256"):
                    errors.append(f"SQL_{label}_MANIFEST_BINDING_MISMATCH")
                if artifact.get("price_policy_version") != binding.get("price_policy_version"):
                    errors.append(f"SQL_{label}_POLICY_BINDING_MISMATCH")
                if artifact.get("bundle_digest") != binding.get("sealed_bundle_digest"):
                    errors.append(f"SQL_{label}_SEALED_BUNDLE_BINDING_MISMATCH")
            if candidate.get("rows") != sql.get("candidate_rows"):
                errors.append("SQL_CANDIDATE_ARTIFACT_ROWS_MISMATCH")
            if candidate.get("candidate_digest") != (core or {}).get("candidate_payload_sha256"):
                errors.append("SQL_CANDIDATE_DIGEST_DIFFERS_FROM_PERSISTED_CORE_DIGEST")
            if candidate.get("rows") != (core or {}).get("candidate_payload"):
                errors.append("SQL_CANDIDATE_ROWS_DIFFER_FROM_PERSISTED_CORE_PAYLOAD")

    flink_ev = evidence.get("flink")
    if not isinstance(flink_ev, dict):
        errors.append("MISSING_FLINK_EXECUTION_EVIDENCE")
        return
    completion = flink_ev.get("completion")
    descriptor = flink_ev.get("descriptor")
    execution_descriptor = flink_ev.get("execution_descriptor")
    proof = flink_ev.get("p5_proof")
    sink = flink_ev.get("sink_commit_receipt")
    for hash_key in (
        "completion_sha256",
        "descriptor_file_sha256",
        "p5_proof_sha256",
        "sink_commit_receipt_sha256",
    ):
        if not _is_sha256(flink_ev.get(hash_key)):
            errors.append(f"MISSING_OR_INVALID_FLINK_ARTIFACT_HASH:{hash_key}")
    if (
        not isinstance(completion, dict)
        or not isinstance(descriptor, dict)
        or not isinstance(proof, dict)
        or not isinstance(sink, dict)
    ):
        errors.append("MISSING_FLINK_COMPLETION_DESCRIPTOR_PROOF_OR_SINK_RECEIPT")
        return
    if execution_descriptor is None:
        execution_descriptor = descriptor
    elif not isinstance(execution_descriptor, dict):
        errors.append("INVALID_FLINK_EXECUTION_DESCRIPTOR")
        return
    if flink_ev.get("execution_descriptor") is not None and not _is_sha256(
        flink_ev.get("execution_descriptor_file_sha256")
    ):
        errors.append("MISSING_OR_INVALID_FLINK_EXECUTION_DESCRIPTOR_HASH")

    stream_id = binding.get("stream_execution_id")
    manifest_sha = binding.get("manifest_sha256")
    policy = binding.get("price_policy_version")
    publication_run = binding.get("run_id")
    if flink_ev.get("execution_id") != stream_id or completion.get("execution_id") != stream_id:
        errors.append("FLINK_COMPLETION_EXECUTION_BINDING_MISMATCH")
    if (
        flink_ev.get("manifest_sha256") != manifest_sha
        or completion.get("source_manifest_sha256") != manifest_sha
        or descriptor.get("source_manifest_sha256") != manifest_sha
        or execution_descriptor.get("source_manifest_sha256") != manifest_sha
    ):
        errors.append("FLINK_COMPLETION_MANIFEST_BINDING_MISMATCH")
    if flink_ev.get("price_policy_version") != policy:
        errors.append("FLINK_POLICY_BINDING_MISMATCH")
    descriptor_sha = descriptor.get("descriptor_sha256")
    execution_descriptor_sha = execution_descriptor.get("descriptor_sha256")
    if (
        not _is_sha256(descriptor_sha)
        or not _is_sha256(execution_descriptor_sha)
        or completion.get("descriptor_sha256") != execution_descriptor_sha
        or sink.get("descriptor_sha256") != execution_descriptor_sha
    ):
        errors.append("FLINK_EXECUTION_DESCRIPTOR_BINDING_MISMATCH")
    if completion.get("sink_commit_seq") != sink.get("commit_seq"):
        errors.append("FLINK_SINK_COMMIT_SEQUENCE_MISMATCH")
    if completion.get("canonical_digest") != sink.get("canonical_digest"):
        errors.append("FLINK_SINK_CANONICAL_DIGEST_MISMATCH")
    proof_status = proof.get("status")
    if proof_status not in {"VALIDATED", "NOT_COMPARABLE"}:
        errors.append("P5_PROOF_PUBLICATION_RUN_BINDING_MISMATCH")
    if proof_status == "VALIDATED":
        if proof.get("run_id") != publication_run:
            errors.append("P5_PROOF_PUBLICATION_RUN_BINDING_MISMATCH")
        if proof.get("manifest_sha256") != manifest_sha:
            errors.append("P5_PROOF_MANIFEST_BINDING_MISMATCH")
        if proof.get("descriptor_sha256") != descriptor_sha:
            errors.append("P5_PROOF_VERIFICATION_DESCRIPTOR_BINDING_MISMATCH")
    elif (
        proof_status == "NOT_COMPARABLE"
        and (core or {}).get("comparison_status") != "NOT_COMPARABLE"
    ):
        errors.append("P5_PROOF_NOT_COMPARABLE_CORE_DECISION_MISMATCH")
    proof_rows = proof.get("rows_sha256")
    sql_candidate = (sql_ev or {}).get("candidate") if isinstance(sql_ev, dict) else None
    if (
        proof_status == "VALIDATED"
        and isinstance(proof_rows, dict)
        and isinstance(sql_candidate, dict)
    ):
        if proof_rows.get("sql") != sql_candidate.get("candidate_digest"):
            errors.append("P5_PROOF_SQL_DIGEST_BINDING_MISMATCH")
        if proof_rows.get("flink") != sink.get("canonical_digest"):
            errors.append("P5_PROOF_FLINK_DIGEST_BINDING_MISMATCH")
    elif proof_status == "VALIDATED":
        errors.append("MISSING_P5_PROOF_ROW_DIGESTS")
    if completion.get("candidates") is not None and completion.get("candidates") != flink.get(
        "candidate_rows"
    ):
        errors.append("FLINK_COMPLETION_CANDIDATE_ROWS_MISMATCH")
    if sink not in ((core or {}).get("sink_commit_receipts") or []):
        errors.append("SELECTED_SINK_RECEIPT_NOT_IN_READ_ONLY_SNAPSHOT")
    elif flink_ev.get("sink_commit_receipt_sha256") != _sha256_json_value(sink):
        errors.append("SINK_COMMIT_RECEIPT_HASH_MISMATCH")


def validate_case_bundle(bundle: dict[str, Any]) -> dict[str, Any]:
    """Validate completeness and publication/evidence bindings of a collected case bundle (M7)."""
    errors: list[str] = []
    binding = bundle.get("binding")
    if not isinstance(binding, dict):
        errors.append("MISSING_BINDING")
    else:
        if binding.get("origin") in {"PRODUCTION", "PILOT"}:
            errors.append(f"FORBIDDEN_ORIGIN:{binding.get('origin')}")
        for req_k in (
            "tenant_id",
            "manifest_run_label",
            "run_id",
            "scope",
            "billing_period_id",
            "origin",
            "manifest_sha256",
            "price_policy_version",
            "sealed_bundle_digest",
            "sql_execution_id",
            "stream_execution_id",
            "currency",
            "unit",
        ):
            if not binding.get(req_k):
                errors.append(f"MISSING_BINDING_{req_k.upper()}")

    sql = bundle.get("sql_artifacts")
    if not isinstance(sql, dict):
        errors.append("MISSING_SQL_ARTIFACTS")
    else:
        if not isinstance(sql.get("candidate_rows"), list) or not sql["candidate_rows"]:
            errors.append("MISSING_SQL_CANDIDATE_ROWS")
        if isinstance(binding, dict) and (
            sql.get("execution_id") != binding.get("sql_execution_id")
            or sql.get("manifest_sha256") != binding.get("manifest_sha256")
            or sql.get("price_policy_version") != binding.get("price_policy_version")
        ):
            errors.append("SQL_EXECUTION_BINDING_MISMATCH")
        if isinstance(binding, dict) and binding.get("sql_execution_id") == binding.get("run_id"):
            errors.append("SQL_EXECUTION_ID_RELABELED_PUBLICATION_RUN")
        if sql.get("dbt_which") != "build" or sql.get("dbt_exit_code") is None:
            errors.append("MISSING_DBT_BUILD_EVIDENCE")
        if sql.get("manifest_present") is not True or sql.get("run_results_present") is not True:
            errors.append("MISSING_DBT_ARTIFACTS")

    flink = bundle.get("flink_artifacts")
    if not isinstance(flink, dict):
        errors.append("MISSING_FLINK_ARTIFACTS")
    else:
        if not isinstance(flink.get("candidate_rows"), list) or not flink["candidate_rows"]:
            errors.append("MISSING_FLINK_CANDIDATE_ROWS")
        if isinstance(binding, dict) and flink.get("execution_id") != binding.get(
            "stream_execution_id"
        ):
            errors.append("FLINK_EXECUTION_BINDING_MISMATCH")
        if isinstance(binding, dict) and flink.get("manifest_sha256") != binding.get(
            "manifest_sha256"
        ):
            errors.append("FLINK_MANIFEST_BINDING_MISMATCH")
        if isinstance(binding, dict) and flink.get("price_policy_version") != binding.get(
            "price_policy_version"
        ):
            errors.append("FLINK_POLICY_BINDING_MISMATCH")

    core = bundle.get("core_decision")
    if not isinstance(core, dict):
        errors.append("MISSING_CORE_DECISION")
    else:
        if core.get("binding_status") != "BOUND":
            errors.append(f"CORE_DECISION_NOT_BOUND:{core.get('binding_status')}")
        if core.get("comparison_status") is None:
            errors.append("CORE_DECISION_NOT_MEASURED")
        expected_provenance = (
            {
                key: binding.get(key)
                for key in (
                    "tenant_id",
                    "manifest_run_label",
                    "run_id",
                    "scope",
                    "billing_period_id",
                    "origin",
                    "manifest_sha256",
                    "price_policy_version",
                    "sealed_bundle_digest",
                    "sql_execution_id",
                    "stream_execution_id",
                )
            }
            if isinstance(binding, dict)
            else {}
        )
        if core.get("provenance") != expected_provenance:
            errors.append("CORE_PROVENANCE_BINDING_MISMATCH")
        if core.get("candidate_payload") is None:
            errors.append("MISSING_CORE_CANDIDATE_PAYLOAD")
        elif isinstance(sql, dict) and core.get("candidate_payload") != sql.get("candidate_rows"):
            errors.append("CORE_CANDIDATE_PAYLOAD_DIFFERS_FROM_SQL_CANDIDATE")
        canonical_payload = core.get("candidate_canonical_payload")
        if not isinstance(canonical_payload, str):
            errors.append("MISSING_CORE_CANONICAL_CANDIDATE_PAYLOAD")
        else:
            try:
                if json.loads(canonical_payload) != core.get("candidate_payload"):
                    errors.append("CORE_CANONICAL_CANDIDATE_PAYLOAD_MISMATCH")
            except json.JSONDecodeError:
                errors.append("INVALID_CORE_CANONICAL_CANDIDATE_PAYLOAD")
        if isinstance(binding, dict) and core.get("candidate_policy_version") != binding.get(
            "price_policy_version"
        ):
            errors.append("CORE_CANDIDATE_POLICY_BINDING_MISMATCH")
        if not isinstance(core.get("pointer_movements"), list):
            errors.append("MISSING_POINTER_MOVEMENT_HISTORY")
        stream_rows = core.get("stream_candidates")
        sink_receipts = core.get("sink_commit_receipts")
        if not isinstance(stream_rows, list) or not stream_rows:
            errors.append("MISSING_BOUND_STREAM_CANDIDATES")
        elif isinstance(binding, dict):
            for row in stream_rows:
                for key in (
                    "tenant_id",
                    "origin",
                    "billing_period_id",
                    "price_policy_version",
                    "source_manifest_sha256",
                ):
                    expected_value = (
                        binding.get("manifest_sha256")
                        if key == "source_manifest_sha256"
                        else binding.get(key)
                    )
                    if row.get(key) != expected_value:
                        errors.append(f"STREAM_CANDIDATE_BINDING_MISMATCH:{key}")
                if row.get("finalized") is not True:
                    errors.append("UNFINALIZED_STREAM_CANDIDATE")
                if row.get("execution_id") != binding.get("stream_execution_id"):
                    errors.append("STREAM_EXECUTION_BINDING_MISMATCH")
        if not isinstance(sink_receipts, list) or not sink_receipts:
            errors.append("MISSING_SINK_COMMIT_RECEIPT")
        elif isinstance(binding, dict):
            for receipt in sink_receipts:
                if receipt.get("tenant_id") != binding.get("tenant_id") or receipt.get(
                    "source_manifest_sha256"
                ) != binding.get("manifest_sha256"):
                    errors.append("SINK_RECEIPT_BINDING_MISMATCH")
                if receipt.get("execution_id") != binding.get("stream_execution_id"):
                    errors.append("SINK_RECEIPT_EXECUTION_BINDING_MISMATCH")
        if isinstance(flink, dict) and isinstance(stream_rows, list):
            stream_view = [
                {
                    "origin": row.get("origin"),
                    "case_id": row.get("case_id"),
                    "facts": row.get("facts"),
                }
                for row in stream_rows
            ]
            candidate_view = flink.get("candidate_rows")
            if candidate_view != stream_view:
                errors.append("FLINK_ROWS_DIFFER_FROM_BOUND_STREAM_CANDIDATES")
        pub = core.get("publication_outcome")
        ev = core.get("publication_evidence") or {}
        log_sha = ev.get("attempt_log_sha256")
        if (
            not isinstance(log_sha, str)
            or len(log_sha) != 64
            or any(ch not in "0123456789abcdef" for ch in log_sha.lower())
        ):
            errors.append("MISSING_OR_INVALID_ATTEMPT_LOG_SHA256")
        if ev.get("attempt_log_bound") is not True or ev.get("attempt_log_status") != "OK":
            errors.append("UNBOUND_PUBLICATION_ATTEMPT_LOG")
        if ev.get("parsed_binding") != expected_provenance:
            errors.append("PUBLICATION_ATTEMPT_BINDING_MISMATCH")
        if pub == "PUBLISHED":
            if ev.get("published_for_this_run") is not True:
                errors.append("PUBLISHED_WITHOUT_RUN_REPORT_ROW")
        elif pub in {"DENIED", "STALE", "NOT_ATTEMPTED"}:
            pass
        else:
            errors.append(f"INVALID_OR_UNMEASURED_PUBLICATION_OUTCOME:{pub}")

    _validate_execution_evidence(
        binding=binding if isinstance(binding, dict) else None,
        sql=sql if isinstance(sql, dict) else None,
        flink=flink if isinstance(flink, dict) else None,
        core=core if isinstance(core, dict) else None,
        bundle=bundle,
        errors=errors,
    )

    return {"valid": len(errors) == 0, "errors": errors}


def write_case_bundle(
    *,
    out_dir: Path,
    bundle: dict[str, Any],
    artifact_paths: dict[str, Path],
) -> dict[str, Any]:
    """Persist per-case bundle JSON and SHA-256 manifest (D4e)."""
    execution_evidence = bundle.get("execution_evidence")
    if isinstance(execution_evidence, dict):
        sql_evidence = execution_evidence.get("sql") or {}
        flink_evidence = execution_evidence.get("flink") or {}
        bound_files = {
            "sql_meta": sql_evidence.get("meta_sha256"),
            "sql_candidate": sql_evidence.get("candidate_sha256"),
            "flink_completion": flink_evidence.get("completion_sha256"),
            "flink_verification_descriptor": flink_evidence.get("descriptor_file_sha256"),
            "flink_execution_descriptor": flink_evidence.get("execution_descriptor_file_sha256"),
            "p5_verification": flink_evidence.get("p5_proof_sha256"),
        }
        for label, expected_sha in bound_files.items():
            path = artifact_paths.get(label)
            if path is None or not path.is_file():
                raise FileNotFoundError(f"Missing bound execution artifact {label}: {path}")
            if not _is_sha256(expected_sha) or _sha256_file(path) != expected_sha:
                raise ValueError(f"Bound execution artifact hash mismatch: {label}")
        selected_sink = flink_evidence.get("sink_commit_receipt")
        if not isinstance(selected_sink, dict) or flink_evidence.get(
            "sink_commit_receipt_sha256"
        ) != _sha256_json_value(selected_sink):
            raise ValueError("Selected sink commit receipt hash mismatch")
    out_dir.mkdir(parents=True, exist_ok=True)
    bundle_path = out_dir / "case_bundle.v1.json"
    bundle_text = json.dumps(bundle, indent=2, sort_keys=True) + "\n"
    bundle_path.write_text(bundle_text, encoding="utf-8")

    file_hashes: dict[str, str] = {"case_bundle.v1.json": _sha256_file(bundle_path)}
    for label, path in sorted(artifact_paths.items()):
        if path.is_file():
            file_hashes[label] = _sha256_file(path)

    manifest_doc = {
        "schema": "meterproof.p7.case_bundle_manifest.v1",
        "created_at": datetime.now(UTC).isoformat(),
        "case_id": bundle["case_id"],
        "protocol_commit_sha": bundle.get("protocol_commit_sha"),
        "protocol_tree_sha": bundle.get("protocol_tree_sha"),
        "file_sha256": file_hashes,
    }
    manifest_path = out_dir / "manifest.sha256.json"
    manifest_path.write_text(
        json.dumps(manifest_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return {
        "bundle_path": str(bundle_path),
        "manifest_path": str(manifest_path),
        "hashes": file_hashes,
    }
