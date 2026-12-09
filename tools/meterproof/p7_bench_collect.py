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


def _read_bound_attempt_log(
    log_path: Path | None,
    *,
    expected_binding: dict[str, str],
    expected_outcome: str,
) -> tuple[str | None, bool, str]:
    """Read and validate a structured publication log bound to the complete case cut (M7)."""
    if log_path is None or not log_path.is_file():
        return None, False, "MISSING_ATTEMPT_LOG"
    sha = _sha256_file(log_path)
    text = log_path.read_text(encoding="utf-8", errors="replace")
    try:
        doc = json.loads(text)
    except json.JSONDecodeError:
        return sha, False, "INVALID_ATTEMPT_LOG_FORMAT"
    if not isinstance(doc, dict):
        return sha, False, "INVALID_ATTEMPT_LOG_FORMAT"
    mismatched = [key for key, value in expected_binding.items() if doc.get(key) != value]
    if mismatched:
        return sha, False, f"ATTEMPT_BINDING_MISMATCH:{','.join(sorted(mismatched))}"
    if doc.get("outcome") != expected_outcome:
        return sha, False, f"OUTCOME_MISMATCH:{doc.get('outcome')}!={expected_outcome}"
    return sha, True, "OK"


def fetch_core_decision_readonly(
    dsn: str,
    *,
    tenant_id: str,
    run_id: str,
    scope: str,
    billing_period_id: str,
    origin: str,
    manifest_sha256: str,
    price_policy_version: str,
    sql_execution_id: str,
    stream_execution_id: str | None = None,
    publication_attempt_outcome: str | None = None,
    publication_attempt_log_path: Path | None = None,
) -> dict[str, Any]:
    """Fetch Core verification decision, pointer movements & stream rows in REPEATABLE READ READ ONLY (H5/M7)."""
    norm_dsn = dsn.replace("postgresql+psycopg://", "postgresql://", 1)
    t0 = time.perf_counter_ns()
    with psycopg.connect(norm_dsn) as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT d.tenant_id, d.run_id, d.scope, d.batch_candidate_id, d.origin,
                       d.manifest_sha256, d.comparison_status, d.business_verdict,
                       d.affected_business_keys, d.unresolved_items, d.source_exclusions,
                       d.published_eligible,
                       r.state AS replay_state,
                       e.expected_pointer_version,
                       e.billing_period_id,
                       m.price_policy_version,
                       cp.payload AS candidate_payload
                  FROM meterproof.verification_decisions d
                  JOIN meterproof.replay_runs r
                    ON r.tenant_id = d.tenant_id AND r.run_id = d.run_id
                  JOIN meterproof.source_manifests m
                    ON m.tenant_id = d.tenant_id AND m.run_id = d.run_id
                   AND m.manifest_sha256 = d.manifest_sha256
                  JOIN meterproof.publication_executions e
                    ON e.tenant_id = d.tenant_id AND e.run_id = d.run_id AND e.scope = d.scope
                  LEFT JOIN meterproof.candidate_payloads cp
                    ON cp.tenant_id = d.tenant_id AND cp.run_id = d.run_id
                   AND cp.candidate_id = d.batch_candidate_id
                 WHERE d.tenant_id = %s
                   AND d.run_id = %s
                   AND d.scope = %s
                   AND e.billing_period_id = %s
                   AND e.origin = %s
                   AND d.origin = %s
                   AND d.manifest_sha256 = %s
                   AND m.billing_period_id = %s
                   AND m.origin = %s
                   AND m.price_policy_version = %s
                """,
                (
                    tenant_id,
                    run_id,
                    scope,
                    billing_period_id,
                    origin,
                    origin,
                    manifest_sha256,
                    billing_period_id,
                    origin,
                    price_policy_version,
                ),
            )
            dec_row = cur.fetchone()
            cur.execute(
                """
                SELECT report_version_id, run_id, billing_period_id, origin,
                       source_manifest_sha256, business_verdict
                  FROM meterproof.report_versions
                 WHERE tenant_id = %s AND scope = %s AND billing_period_id = %s AND origin = %s
                 ORDER BY published_at ASC
                """,
                (tenant_id, scope, billing_period_id, origin),
            )
            report_rows = cur.fetchall()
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
            pointer_movements = [dict(r) for r in cur.fetchall()]
            stream_candidates: list[dict[str, Any]] = []
            sink_commit_receipts: list[dict[str, Any]] = []
            if stream_execution_id:
                cur.execute(
                    """
                    SELECT execution_id, tenant_id, origin, billing_period_id,
                           price_policy_version, case_id, source_manifest_sha256,
                           facts, finalized, finalized_watermark_ms, candidate_sha256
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
                stream_candidates = [dict(r) for r in cur.fetchall()]
                cur.execute(
                    """
                    SELECT execution_id, tenant_id, source_manifest_sha256, descriptor_sha256,
                           commit_seq, case_count, canonical_digest, finalized_watermark_ms
                      FROM meterproof_stream.sink_commit_receipts
                     WHERE execution_id = %s AND tenant_id = %s AND source_manifest_sha256 = %s
                     ORDER BY commit_seq ASC
                    """,
                    (stream_execution_id, tenant_id, manifest_sha256),
                )
                sink_commit_receipts = [dict(r) for r in cur.fetchall()]
        conn.rollback()
    lookup_ms = round((time.perf_counter_ns() - t0) / 1_000_000, 4)

    if dec_row is None:
        return {
            "comparison_status": None,
            "business_verdict": None,
            "published_eligible": None,
            "publication_outcome": "NOT_MEASURED",
            "candidate_payload": None,
            "provenance": {
                "tenant_id": tenant_id,
                "run_id": run_id,
                "scope": scope,
                "billing_period_id": billing_period_id,
                "origin": origin,
                "manifest_sha256": manifest_sha256,
                "price_policy_version": price_policy_version,
                "sql_execution_id": sql_execution_id,
                "stream_execution_id": stream_execution_id,
            },
            "stream_execution_id": stream_execution_id,
            "stream_candidates": stream_candidates,
            "sink_commit_receipts": sink_commit_receipts,
            "pointer_movements": pointer_movements,
            "sql_execution_id": sql_execution_id,
            "affected_business_keys": [],
            "unresolved_items": [],
            "source_exclusions": [],
            "db_lookup_ms": lookup_ms,
        }

    published_for_run = any(r["run_id"] == run_id for r in report_rows)
    expected_attempt_binding = {
        "tenant_id": tenant_id,
        "run_id": run_id,
        "scope": scope,
        "billing_period_id": billing_period_id,
        "origin": origin,
        "manifest_sha256": manifest_sha256,
        "price_policy_version": price_policy_version,
        "sql_execution_id": sql_execution_id,
        "stream_execution_id": str(stream_execution_id or ""),
    }
    attempt_log_sha, attempt_bound, attempt_reason = _read_bound_attempt_log(
        publication_attempt_log_path,
        expected_binding=expected_attempt_binding,
        expected_outcome=str(publication_attempt_outcome or ""),
    )
    if published_for_run:
        pub_outcome = (
            "PUBLISHED"
            if publication_attempt_outcome == "PUBLISHED" and attempt_log_sha and attempt_bound
            else "NOT_MEASURED"
        )
    elif publication_attempt_outcome in {"DENIED", "STALE", "NOT_ATTEMPTED"}:
        pub_outcome = (
            publication_attempt_outcome if (attempt_log_sha and attempt_bound) else "NOT_MEASURED"
        )
    else:
        pub_outcome = "NOT_MEASURED"

    return {
        "comparison_status": dec_row["comparison_status"],
        "business_verdict": dec_row["business_verdict"],
        "published_eligible": bool(dec_row["published_eligible"]),
        "replay_state": dec_row["replay_state"],
        "expected_pointer_version": dec_row["expected_pointer_version"],
        "candidate_payload": dec_row["candidate_payload"],
        "provenance": {
            "tenant_id": tenant_id,
            "run_id": run_id,
            "scope": scope,
            "billing_period_id": billing_period_id,
            "origin": origin,
            "manifest_sha256": manifest_sha256,
            "price_policy_version": price_policy_version,
            "sql_execution_id": sql_execution_id,
            "stream_execution_id": stream_execution_id,
        },
        "stream_execution_id": stream_execution_id,
        "stream_candidates": stream_candidates,
        "sink_commit_receipts": sink_commit_receipts,
        "pointer_movements": pointer_movements,
        "affected_business_keys": list(dec_row["affected_business_keys"] or []),
        "unresolved_items": list(dec_row["unresolved_items"] or []),
        "source_exclusions": list(dec_row["source_exclusions"] or []),
        "publication_outcome": pub_outcome,
        "publication_evidence": {
            "report_version_count": len(report_rows),
            "published_for_this_run": published_for_run,
            "pointer_version": ptr_row["pointer_version"] if ptr_row else 0,
            "movement_kind": ptr_row["movement_kind"] if ptr_row else None,
            "pointer_movements": pointer_movements,
            "attempt_log_sha256": attempt_log_sha,
            "attempt_log_bound": attempt_bound,
            "attempt_log_status": attempt_reason,
            "attempt_binding": expected_attempt_binding,
        },
        "sql_execution_id": sql_execution_id,
        "db_lookup_ms": lookup_ms,
    }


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
            "run_id",
            "scope",
            "billing_period_id",
            "origin",
            "manifest_sha256",
            "price_policy_version",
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
        expected_provenance = (
            {
                key: binding.get(key)
                for key in (
                    "tenant_id",
                    "run_id",
                    "scope",
                    "billing_period_id",
                    "origin",
                    "manifest_sha256",
                    "price_policy_version",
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
        if ev.get("attempt_binding") != expected_provenance:
            errors.append("PUBLICATION_ATTEMPT_BINDING_MISMATCH")
        if pub == "PUBLISHED":
            if ev.get("published_for_this_run") is not True:
                errors.append("PUBLISHED_WITHOUT_RUN_REPORT_ROW")
        elif pub in {"DENIED", "STALE", "NOT_ATTEMPTED"}:
            pass
        else:
            errors.append(f"INVALID_OR_UNMEASURED_PUBLICATION_OUTCOME:{pub}")

    return {"valid": len(errors) == 0, "errors": errors}


def write_case_bundle(
    *,
    out_dir: Path,
    bundle: dict[str, Any],
    artifact_paths: dict[str, Path],
) -> dict[str, Any]:
    """Persist per-case bundle JSON and SHA-256 manifest (D4e)."""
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
