"""Operator-only lineage trace join graph from report_version_id to CDC/LSN and Flink sink."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row


class TraceNotFoundError(LookupError):
    """Requested report_version_id does not exist in meterproof.report_versions."""


def _normalize_dsn(database_url: str) -> str:
    return database_url.replace("postgresql+psycopg://", "postgresql://", 1)


def _find_local_run_artifacts(
    *,
    artifacts_roots: Sequence[Path],
    manifest_sha256: str,
    run_id: str,
    execution_ids: Sequence[str],
) -> dict[str, Any]:
    """Scan operator-local artifact directories for sealed bundle, descriptor, proof, and checkpoints."""
    descriptors: list[dict[str, Any]] = []
    completions: list[dict[str, Any]] = []
    snapshot_receipt_ids: set[str] = set()
    seen_descriptors: set[str] = set()
    seen_completions: set[str] = set()
    bound_proof: dict[str, Any] = {
        "status": "unavailable",
        "run_id": run_id,
        "bound_execution_id": None,
        "bound_descriptor_sha256": None,
        "reason": "no_artifacts_roots" if not artifacts_roots else "matching_p5_proof_not_found",
    }

    for root in artifacts_roots:
        if not root.is_dir():
            continue
        for desc_path in sorted(root.rglob("descriptor.json")):
            try:
                desc = json.loads(desc_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if desc.get("source_manifest_sha256") != manifest_sha256:
                continue
            dsha = str(desc.get("descriptor_sha256", ""))
            if dsha in seen_descriptors:
                continue
            seen_descriptors.add(dsha)
            descriptors.append(
                {
                    "descriptor_path": str(desc_path),
                    "descriptor_sha256": dsha,
                    "bundle_digest": desc.get("bundle_digest"),
                    "postgres_snapshot": desc.get("postgres_snapshot"),
                    "postgres_lsn": desc.get("postgres_lsn"),
                    "offsets": desc.get("offsets", []),
                    "flink_code_sha": desc.get("flink_code_sha"),
                    "jar_sha256": desc.get("jar_sha256"),
                }
            )
            snap_file = desc_path.parent / "sealed" / "snapshot.json"
            if snap_file.is_file():
                try:
                    snap = json.loads(snap_file.read_text(encoding="utf-8"))
                    for rid in snap.get("source_manifest", {}).get("receipt_ids", []):
                        snapshot_receipt_ids.add(str(rid))
                except (OSError, json.JSONDecodeError):
                    pass

        for exec_id in execution_ids:
            for comp_path in sorted(root.rglob(f"{exec_id}/completion.json")):
                resolved_comp = str(comp_path.resolve())
                if resolved_comp in seen_completions:
                    continue
                seen_completions.add(resolved_comp)
                try:
                    comp = json.loads(comp_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    continue
                completions.append(
                    {
                        "completion_path": str(comp_path),
                        "execution_id": comp.get("execution_id"),
                        "job_id": comp.get("job_id"),
                        "descriptor_sha256": comp.get("descriptor_sha256"),
                        "checkpoint_id": comp.get("checkpoint_id"),
                        "covering_checkpoint_id": comp.get("covering_checkpoint_id"),
                        "canonical_digest": comp.get("canonical_digest"),
                        "sink_commit_seq": comp.get("sink_commit_seq"),
                        "endpoints": comp.get("endpoints"),
                    }
                )

        if bound_proof["status"] != "bound":
            for p5_path in sorted(root.rglob("p5-verification.json")):
                try:
                    p5_doc = json.loads(p5_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    continue
                proof = p5_doc.get("proof")
                if not isinstance(proof, dict):
                    continue
                if proof.get("run_id") != run_id or proof.get("manifest_sha256") != manifest_sha256:
                    continue
                if proof.get("status") != "VALIDATED":
                    bound_proof = {
                        "status": "unavailable",
                        "run_id": run_id,
                        "bound_execution_id": None,
                        "bound_descriptor_sha256": proof.get("descriptor_sha256"),
                        "reason": f"p5_proof_not_validated:{proof.get('status')}",
                        "p5_verification_path": str(p5_path),
                    }
                    continue
                comp_sibling = p5_path.parent / "completion.json"
                bound_exec: str | None = None
                if comp_sibling.is_file():
                    try:
                        comp = json.loads(comp_sibling.read_text(encoding="utf-8"))
                        if comp.get("descriptor_sha256") == proof.get("descriptor_sha256"):
                            bound_exec = str(comp.get("execution_id") or "") or None
                    except (OSError, json.JSONDecodeError):
                        bound_exec = None
                bound_proof = {
                    "status": "bound" if bound_exec is not None else "unavailable",
                    "run_id": run_id,
                    "bound_execution_id": bound_exec,
                    "bound_descriptor_sha256": proof.get("descriptor_sha256"),
                    "proof_status": proof.get("status"),
                    "comparison_status": p5_doc.get("comparison_status"),
                    "rows_sha256": proof.get("rows_sha256"),
                    "p5_verification_path": str(p5_path),
                    "reason": None
                    if bound_exec is not None
                    else "missing_matching_completion_json",
                }
                if bound_proof["status"] == "bound":
                    break

    return {
        "descriptors": descriptors,
        "completions": completions,
        "snapshot_receipt_ids": sorted(snapshot_receipt_ids),
        "p5_proof_binding": bound_proof,
    }


def _format_audit_row(row: dict[str, Any]) -> dict[str, Any]:
    raw_lsn = row.get("debezium_lsn")
    raw_tx = row.get("debezium_tx_id")
    snap_flag = row.get("debezium_snapshot")
    lsn_available = raw_lsn is not None
    return {
        "audit_id": int(row["audit_id"]),
        "execution_id": row["execution_id"],
        "read_attempt_id": row["read_attempt_id"],
        "topic": row["topic"],
        "partition": int(row["partition"]),
        "kafka_offset": int(row["kafka_offset"]),
        "disposition": row["disposition"],
        "debezium_op": row["debezium_op"],
        "debezium_snapshot": snap_flag,
        "debezium_lsn": str(raw_lsn) if lsn_available else "unavailable",
        "debezium_lsn_status": "committed_wal" if lsn_available else "unavailable",
        "debezium_tx_id": str(raw_tx) if raw_tx is not None else "unavailable",
        "debezium_ts_ms": row.get("debezium_ts_ms"),
        "payload_sha256": row["payload_sha256"],
    }


def trace_report_version(
    dsn: str,
    report_version_id: str,
    *,
    tenant_id: str | None = None,
    artifacts_roots: Sequence[Path] = (),
) -> dict[str, Any]:
    """Build the full operator lineage join graph for a published report_version_id."""
    norm_dsn = _normalize_dsn(dsn)
    with psycopg.connect(norm_dsn, row_factory=dict_row) as conn:
        if tenant_id is not None:
            report = conn.execute(
                "SELECT * FROM meterproof.report_versions "
                "WHERE tenant_id = %s AND report_version_id = %s",
                (tenant_id, report_version_id),
            ).fetchone()
        else:
            matches = conn.execute(
                "SELECT * FROM meterproof.report_versions WHERE report_version_id = %s",
                (report_version_id,),
            ).fetchall()
            if len(matches) > 1:
                raise ValueError("ambiguous report_version_id across tenants; specify tenant_id")
            report = matches[0] if matches else None

        if report is None:
            raise TraceNotFoundError(f"report_version_id not found: {report_version_id}")

        resolved_tenant = str(report["tenant_id"])
        run_id = str(report["run_id"])
        scope = str(report["scope"])
        manifest_sha = str(report["source_manifest_sha256"])

        pointer = conn.execute(
            "SELECT * FROM meterproof.report_pointers "
            "WHERE tenant_id = %s AND scope = %s AND billing_period_id = %s AND origin = %s",
            (resolved_tenant, scope, report["billing_period_id"], report["origin"]),
        ).fetchone()

        movements = conn.execute(
            "SELECT movement_id, from_report_version_id, to_report_version_id, "
            "pointer_version, movement_kind, moved_at "
            "FROM meterproof.pointer_movements "
            "WHERE tenant_id = %s AND scope = %s AND billing_period_id = %s AND origin = %s "
            "ORDER BY movement_id ASC",
            (resolved_tenant, scope, report["billing_period_id"], report["origin"]),
        ).fetchall()

        replay_run = conn.execute(
            "SELECT * FROM meterproof.replay_runs WHERE tenant_id = %s AND run_id = %s",
            (resolved_tenant, run_id),
        ).fetchone()
        manifest = conn.execute(
            "SELECT * FROM meterproof.source_manifests WHERE tenant_id = %s AND manifest_sha256 = %s",
            (resolved_tenant, manifest_sha),
        ).fetchone()
        decision = conn.execute(
            "SELECT * FROM meterproof.verification_decisions "
            "WHERE tenant_id = %s AND run_id = %s AND scope = %s",
            (resolved_tenant, run_id, scope),
        ).fetchone()
        batch_candidate = conn.execute(
            "SELECT * FROM meterproof.batch_candidates WHERE tenant_id = %s AND run_id = %s",
            (resolved_tenant, run_id),
        ).fetchall()

        sink_receipts = conn.execute(
            "SELECT * FROM meterproof_stream.sink_commit_receipts "
            "WHERE tenant_id = %s AND source_manifest_sha256 = %s "
            "ORDER BY execution_id ASC, commit_seq ASC",
            (resolved_tenant, manifest_sha),
        ).fetchall()
        stream_candidates = conn.execute(
            "SELECT execution_id, case_id, candidate_sha256, applied_event_count, finalized, "
            "finalized_watermark_ms "
            "FROM meterproof_stream.stream_candidates "
            "WHERE tenant_id = %s AND source_manifest_sha256 = %s "
            "ORDER BY execution_id ASC, case_id ASC",
            (resolved_tenant, manifest_sha),
        ).fetchall()
        execution_ids = sorted(
            {str(r["execution_id"]) for r in sink_receipts}
            | {str(c["execution_id"]) for c in stream_candidates}
        )

        local_artifacts = _find_local_run_artifacts(
            artifacts_roots=artifacts_roots,
            manifest_sha256=manifest_sha,
            run_id=run_id,
            execution_ids=execution_ids,
        )
        p5_proof_binding = dict(local_artifacts["p5_proof_binding"])
        bound_execution_id: str | None = p5_proof_binding.get("bound_execution_id")
        if bound_execution_id is not None and sink_receipts:
            matching_sink = [
                r for r in sink_receipts if str(r["execution_id"]) == bound_execution_id
            ]
            if not matching_sink or (
                p5_proof_binding.get("bound_descriptor_sha256") is not None
                and all(
                    r.get("descriptor_sha256") != p5_proof_binding.get("bound_descriptor_sha256")
                    for r in matching_sink
                )
            ):
                p5_proof_binding["status"] = "unavailable"
                p5_proof_binding["bound_execution_id"] = None
                p5_proof_binding["reason"] = "bound_execution_descriptor_mismatch_in_db"
                bound_execution_id = None

        def _exec_role(exec_id: str) -> tuple[str, bool]:
            if bound_execution_id is None:
                return "unverified_same_manifest_execution", False
            if exec_id == bound_execution_id:
                return "bound_publication_execution", True
            return "sibling_or_recovery_execution", False

        app_source_cut = (manifest or {}).get("app_source_cut") or {}
        cut_hashes: dict[str, str] = {
            str(k): str(v)
            for k, v in (app_source_cut.get("payload_sha256_by_receipt_id") or {}).items()
        }
        cut_ids_raw = app_source_cut.get("receipt_ids") or (
            (app_source_cut.get("pinned_cut") or {}).get("receipt_ids") or []
        )
        cut_receipt_ids = sorted({str(rid) for rid in cut_ids_raw})
        snapshot_ids = list(local_artifacts["snapshot_receipt_ids"])
        if cut_receipt_ids:
            receipt_filter_ids = cut_receipt_ids
            cut_source = "app_source_cut"
        elif snapshot_ids:
            receipt_filter_ids = snapshot_ids
            cut_source = "sealed_snapshot"
        else:
            receipt_filter_ids = []
            cut_source = "unavailable"

        snapshot_matches_cut: bool | None = (
            set(cut_receipt_ids) == set(snapshot_ids)
            if (cut_receipt_ids and snapshot_ids)
            else None
        )

        if receipt_filter_ids:
            receipt_rows = conn.execute(
                "SELECT sr.tenant_id, sr.source_receipt_id, sr.source_kind, sr.source_event_id, "
                "sr.logical_request_id, sr.provider_attempt_id, sr.provider_generation_id, "
                "sr.payload_sha256 AS receipt_payload_sha256, sr.outcome, sr.first_observed_at, "
                "oe.status AS outbox_status, oe.payload_sha256 AS outbox_payload_sha256, "
                "oe.invoice_import_id, "
                "por.revision_number AS revision_number "
                "FROM meterproof.source_receipts sr "
                "JOIN meterproof.outbox_events oe "
                "  ON oe.tenant_id = sr.tenant_id "
                " AND oe.source_kind = sr.source_kind "
                " AND oe.source_event_id = sr.source_event_id "
                "LEFT JOIN meterproof.provider_observation_revisions por "
                "  ON por.tenant_id = sr.tenant_id AND por.source_receipt_id = sr.source_receipt_id "
                "WHERE sr.tenant_id = %s AND sr.source_receipt_id = ANY(%s) "
                "ORDER BY sr.first_observed_at ASC, sr.source_receipt_id ASC",
                (resolved_tenant, receipt_filter_ids),
            ).fetchall()
        else:
            receipt_rows = []

        event_keys = [
            (resolved_tenant, str(r["source_kind"]), str(r["source_event_id"]))
            for r in receipt_rows
        ]
        audit_by_event: dict[tuple[str, str], list[dict[str, Any]]] = {}
        inbox_by_event: dict[tuple[str, str], list[dict[str, Any]]] = {}
        if event_keys and execution_ids:
            source_event_ids = sorted({k[2] for k in event_keys})
            audit_rows = conn.execute(
                "SELECT audit_id, execution_id, read_attempt_id, topic, partition, kafka_offset, "
                "source_kind, source_event_id, source_receipt_id, payload_sha256, "
                "debezium_op, debezium_snapshot, debezium_lsn, debezium_tx_id, debezium_ts_ms, "
                "in_scope, disposition "
                "FROM meterproof_stream.raw_delivery_audit "
                "WHERE tenant_id = %s AND source_event_id = ANY(%s) AND execution_id = ANY(%s) "
                "ORDER BY audit_id ASC",
                (resolved_tenant, source_event_ids, execution_ids),
            ).fetchall()
            for arow in audit_rows:
                ekey = (str(arow["source_kind"]), str(arow["source_event_id"]))
                formatted = _format_audit_row(arow)
                role, is_bound = _exec_role(str(arow["execution_id"]))
                formatted["execution_role"] = role
                formatted["is_bound_execution"] = is_bound
                audit_by_event.setdefault(ekey, []).append(formatted)

            inbox_rows = conn.execute(
                "SELECT execution_id, source_kind, source_event_id, source_receipt_id, "
                "payload_sha256, first_topic, first_partition, first_offset "
                "FROM meterproof_stream.stream_inbox "
                "WHERE tenant_id = %s AND source_event_id = ANY(%s) AND execution_id = ANY(%s) "
                "ORDER BY execution_id ASC",
                (resolved_tenant, source_event_ids, execution_ids),
            ).fetchall()
            for irow in inbox_rows:
                ekey = (str(irow["source_kind"]), str(irow["source_event_id"]))
                role, is_bound = _exec_role(str(irow["execution_id"]))
                inbox_by_event.setdefault(ekey, []).append(
                    {
                        "execution_id": irow["execution_id"],
                        "execution_role": role,
                        "is_bound_execution": is_bound,
                        "first_topic": irow["first_topic"],
                        "first_partition": int(irow["first_partition"]),
                        "first_offset": int(irow["first_offset"]),
                        "payload_sha256": irow["payload_sha256"],
                    }
                )

    receipt_lineage: list[dict[str, Any]] = []
    all_receipt_hashes_match = True
    for r in receipt_rows:
        ekey = (str(r["source_kind"]), str(r["source_event_id"]))
        rid = str(r["source_receipt_id"])
        expected_hash = cut_hashes.get(rid)
        hash_matches: bool | None = (
            (expected_hash == r["receipt_payload_sha256"]) if expected_hash is not None else None
        )
        if hash_matches is False:
            all_receipt_hashes_match = False
        receipt_lineage.append(
            {
                "tenant_id": resolved_tenant,
                "source_kind": r["source_kind"],
                "source_event_id": r["source_event_id"],
                "source_receipt_id": rid,
                "logical_request_id": r["logical_request_id"],
                "provider_attempt_id": r["provider_attempt_id"],
                "provider_generation_id": r["provider_generation_id"],
                "revision_number": r["revision_number"],
                "outcome": r["outcome"],
                "receipt_payload_sha256": r["receipt_payload_sha256"],
                "cut_expected_payload_sha256": expected_hash,
                "cut_payload_hash_matches": hash_matches,
                "outbox_status": r["outbox_status"],
                "outbox_payload_sha256": r["outbox_payload_sha256"],
                "invoice_import_id": r["invoice_import_id"],
                "stream_inbox_links": inbox_by_event.get(ekey, []),
                "transport_audit_deliveries": audit_by_event.get(ekey, []),
            }
        )

    sibling_execution_ids = (
        [eid for eid in execution_ids if eid != bound_execution_id]
        if bound_execution_id is not None
        else []
    )
    unverified_execution_ids = execution_ids if bound_execution_id is None else []

    sink_receipt_entries: list[dict[str, Any]] = []
    for r in sink_receipts:
        role, is_bound = _exec_role(str(r["execution_id"]))
        sink_receipt_entries.append(
            {
                "execution_id": r["execution_id"],
                "execution_role": role,
                "is_bound_execution": is_bound,
                "commit_seq": int(r["commit_seq"]),
                "descriptor_sha256": r["descriptor_sha256"],
                "canonical_digest": r["canonical_digest"],
                "case_count": int(r["case_count"]),
                "last_committed_offset_vector": r["last_committed_offset_vector"],
                "covering_checkpoint_id": r["covering_checkpoint_id"],
                "completed_checkpoint_id": r["completed_checkpoint_id"],
                "flink_job_id": r["flink_job_id"],
            }
        )

    stream_candidate_entries: list[dict[str, Any]] = []
    for c in stream_candidates:
        role, is_bound = _exec_role(str(c["execution_id"]))
        stream_candidate_entries.append(
            {
                "execution_id": c["execution_id"],
                "execution_role": role,
                "is_bound_execution": is_bound,
                "case_id": c["case_id"],
                "candidate_sha256": c["candidate_sha256"],
                "applied_event_count": int(c["applied_event_count"]),
                "finalized": bool(c["finalized"]),
                "finalized_watermark_ms": c["finalized_watermark_ms"],
            }
        )

    completion_entries: list[dict[str, Any]] = []
    for comp in local_artifacts["completions"]:
        ceid = str(comp.get("execution_id") or "")
        role, is_bound = _exec_role(ceid)
        completion_entries.append(
            {
                **comp,
                "execution_role": role,
                "is_bound_execution": is_bound,
            }
        )

    return {
        "schema_version": "meterproof.p6_trace.v1",
        "operator_only": True,
        "cut_lineage": {
            "source": cut_source,
            "receipt_count": len(receipt_filter_ids),
            "expected_receipt_ids": receipt_filter_ids,
            "persisted_receipt_count": len(receipt_lineage),
            "all_receipt_hashes_match": all_receipt_hashes_match if receipt_lineage else None,
            "snapshot_matches_cut": snapshot_matches_cut,
        },
        "p5_proof_binding": p5_proof_binding,
        "report_version": {
            "report_version_id": report["report_version_id"],
            "tenant_id": resolved_tenant,
            "run_id": run_id,
            "scope": scope,
            "origin": report["origin"],
            "billing_period_id": report["billing_period_id"],
            "source_manifest_sha256": manifest_sha,
            "business_verdict": report["business_verdict"],
            "published_at": report["published_at"].isoformat(),
        },
        "pointer": (
            None
            if pointer is None
            else {
                "current_report_version_id": pointer["current_report_version_id"],
                "pointer_version": int(pointer["pointer_version"]),
                "movement_kind": pointer["movement_kind"],
            }
        ),
        "pointer_movements": [
            {
                "movement_id": int(m["movement_id"]),
                "from_report_version_id": m["from_report_version_id"],
                "to_report_version_id": m["to_report_version_id"],
                "pointer_version": int(m["pointer_version"]),
                "movement_kind": m["movement_kind"],
                "moved_at": m["moved_at"].isoformat(),
            }
            for m in movements
        ],
        "run_and_manifest": {
            "replay_state": None if replay_run is None else replay_run["state"],
            "manifest_sha256": manifest_sha,
            "app_source_snapshot_sha256": (
                None if manifest is None else manifest["app_source_snapshot_sha256"]
            ),
            "app_source_cut": None if manifest is None else manifest["app_source_cut"],
            "sql_git_sha": None if manifest is None else manifest["sql_git_sha"],
            "flink_git_sha": None if manifest is None else manifest["flink_git_sha"],
            "flink_artifact_sha256": None
            if manifest is None
            else manifest["flink_artifact_sha256"],
            "oracle_fixture_sha256": None
            if manifest is None
            else manifest["oracle_fixture_sha256"],
            "kafka_offset_vector": None if manifest is None else manifest["kafka_offset_vector"],
            "flink_completed_checkpoint_id": (
                None if manifest is None else manifest["flink_completed_checkpoint_id"]
            ),
            "flink_sink_commit_receipt": (
                None if manifest is None else manifest["flink_sink_commit_receipt"]
            ),
        },
        "verification_decision": (
            None
            if decision is None
            else {
                "comparison_status": decision["comparison_status"],
                "business_verdict": decision["business_verdict"],
                "published_eligible": bool(decision["published_eligible"]),
                "policy_version": decision["policy_version"],
                "batch_candidate_id": decision["batch_candidate_id"],
            }
        ),
        "batch_candidates": [
            {
                "candidate_id": b["candidate_id"],
                "sql_git_sha": b["sql_git_sha"],
                "output_sha256": b["output_sha256"],
            }
            for b in batch_candidate
        ],
        "stream_executions": {
            "bound_execution_id": bound_execution_id,
            "sibling_execution_ids": sibling_execution_ids,
            "unverified_execution_ids": unverified_execution_ids,
            "sink_commit_receipts": sink_receipt_entries,
            "stream_candidates": stream_candidate_entries,
            "local_descriptors": local_artifacts["descriptors"],
            "local_completions": completion_entries,
        },
        "receipts_and_deliveries": receipt_lineage,
    }
