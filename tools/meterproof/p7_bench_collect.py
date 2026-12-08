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


def fetch_core_decision_readonly(
    dsn: str,
    *,
    tenant_id: str,
    run_id: str,
    scope: str,
    origin: str,
    manifest_sha256: str,
    publication_attempt_outcome: str | None = None,
    publication_attempt_log_path: Path | None = None,
) -> dict[str, Any]:
    """Fetch persisted Core verification decision & publication state in a READ ONLY transaction (H5)."""
    norm_dsn = dsn.replace("postgresql+psycopg://", "postgresql://", 1)
    t0 = time.perf_counter_ns()
    with psycopg.connect(norm_dsn) as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT d.tenant_id, d.run_id, d.scope, d.batch_candidate_id, d.origin,
                       d.manifest_sha256, d.comparison_status, d.business_verdict,
                       d.affected_business_keys, d.unresolved_items, d.source_exclusions,
                       d.published_eligible,
                       r.state AS replay_state,
                       e.expected_pointer_version,
                       cp.payload AS candidate_payload
                  FROM meterproof.verification_decisions d
                  JOIN meterproof.replay_runs r
                    ON r.tenant_id = d.tenant_id AND r.run_id = d.run_id
                  JOIN meterproof.publication_executions e
                    ON e.tenant_id = d.tenant_id AND e.run_id = d.run_id AND e.scope = d.scope
                  LEFT JOIN meterproof.candidate_payloads cp
                    ON cp.tenant_id = d.tenant_id AND cp.run_id = d.run_id
                   AND cp.candidate_id = d.batch_candidate_id
                 WHERE d.tenant_id = %s
                   AND d.run_id = %s
                   AND d.scope = %s
                   AND d.origin = %s
                   AND d.manifest_sha256 = %s
                """,
                (tenant_id, run_id, scope, origin, manifest_sha256),
            )
            dec_row = cur.fetchone()
            cur.execute(
                """
                SELECT report_version_id, run_id, business_verdict
                  FROM meterproof.report_versions
                 WHERE tenant_id = %s AND scope = %s AND origin = %s
                 ORDER BY published_at ASC
                """,
                (tenant_id, scope, origin),
            )
            report_rows = cur.fetchall()
            cur.execute(
                """
                SELECT pointer_version, current_report_version_id, movement_kind
                  FROM meterproof.report_pointers
                 WHERE tenant_id = %s AND scope = %s AND origin = %s
                """,
                (tenant_id, scope, origin),
            )
            ptr_row = cur.fetchone()
        conn.rollback()
    lookup_ms = round((time.perf_counter_ns() - t0) / 1_000_000, 4)

    if dec_row is None:
        return {
            "comparison_status": None,
            "business_verdict": None,
            "published_eligible": None,
            "publication_outcome": "NOT_MEASURED",
            "affected_business_keys": [],
            "unresolved_items": [],
            "source_exclusions": [],
            "db_lookup_ms": lookup_ms,
        }

    published_for_run = any(r["run_id"] == run_id for r in report_rows)
    if published_for_run:
        pub_outcome = "PUBLISHED"
    elif publication_attempt_outcome in {"DENIED", "STALE", "NOT_ATTEMPTED"}:
        pub_outcome = publication_attempt_outcome
    else:
        pub_outcome = "NOT_ATTEMPTED"

    attempt_log_sha = (
        _sha256_file(publication_attempt_log_path)
        if publication_attempt_log_path and publication_attempt_log_path.is_file()
        else None
    )

    return {
        "comparison_status": dec_row["comparison_status"],
        "business_verdict": dec_row["business_verdict"],
        "published_eligible": bool(dec_row["published_eligible"]),
        "replay_state": dec_row["replay_state"],
        "expected_pointer_version": dec_row["expected_pointer_version"],
        "affected_business_keys": list(dec_row["affected_business_keys"] or []),
        "unresolved_items": list(dec_row["unresolved_items"] or []),
        "source_exclusions": list(dec_row["source_exclusions"] or []),
        "publication_outcome": pub_outcome,
        "publication_evidence": {
            "report_version_count": len(report_rows),
            "published_for_this_run": published_for_run,
            "pointer_version": ptr_row["pointer_version"] if ptr_row else 0,
            "movement_kind": ptr_row["movement_kind"] if ptr_row else None,
            "attempt_log_sha256": attempt_log_sha,
        },
        "db_lookup_ms": lookup_ms,
    }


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
