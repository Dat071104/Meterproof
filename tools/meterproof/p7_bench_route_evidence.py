"""Bound Core/SQL/Flink evidence, scoring, and evaluator receipts for P7.2 routes."""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from tools.meterproof.p7_bench_routes import (
    DUPLICATE_DELIVERY_FAMILIES,
    T01_DUPLICATE_TRANSPORT_FAMILIES,
)


def requires_duplicate_delivery_audit(family: str) -> bool:
    """Return whether the collector must persist raw duplicate-delivery audit rows."""
    return family in DUPLICATE_DELIVERY_FAMILIES


def format_duplicate_delivery_audit(
    audit_rows: Iterable[tuple[Any, Any]],
) -> list[dict[str, Any]]:
    """Normalize raw-delivery disposition/count query rows for route evidence."""
    return [{"disposition": str(row[0]), "count": int(row[1])} for row in audit_rows]


def build_route_execution_evidence(
    *,
    route: dict[str, Any],
    case_id: str,
    scope: str,
    invocation_root: Path,
    case_dir: Path,
    stream_dir: Path,
    attempt_dir: Path,
    sql_meta: dict[str, Any],
    route_receipt_path: Path,
    mutant_identity: dict[str, Any] | None,
    stream_order: str | None,
    stream_transport: dict[str, Any] | None,
    duplicate_delivery_audit: list[dict[str, Any]] | None,
    maven_provenance: dict[str, Any] | None,
    active_jar_sha: str | None,
    java_jar_path: Path | None,
    t04_watermark_path: Path | None,
    sha256_file: Callable[[Path], str],
) -> dict[str, Any]:
    """Build route execution evidence identically for live collection and offline rehearsal."""
    route_execution = {
        "family": route["family"],
        "case_id": case_id,
        "scope": scope,
        "invocation_root": str(Path(invocation_root)),
        "source_case_dir": str(case_dir),
        "stream_input_dir": str(stream_dir),
        "attempt_dir": str(attempt_dir),
        "b0_build_log": str(sql_meta.get("dbt_build_log") or ""),
        "b0_manifest": str(sql_meta.get("manifest_path") or ""),
        "b0_run_results": str(sql_meta.get("run_results_path") or ""),
        "declared_population_keys": list(route.get("batch_population_keys") or []),
        "source_preparation_receipt": str(route_receipt_path),
        "source_preparation_sha256": sha256_file(route_receipt_path),
        "mutant_identity": (
            {
                key: mutant_identity[key]
                for key in (
                    "catalogue_path",
                    "catalogue_sha256",
                    "name",
                    "kind",
                    "target",
                    "entry_sha256",
                    "parent_file_sha256",
                    "patch_path",
                    "patch_sha256",
                    "patch_lf_sha256",
                )
            }
            if mutant_identity
            else None
        ),
        "stream_order": stream_order or None,
        "duplicate_transport": stream_transport,
        "duplicate_delivery_audit": duplicate_delivery_audit,
        "java_build": maven_provenance,
        "java_jar_sha256": active_jar_sha if java_jar_path else None,
        "t04_watermark_evidence_path": (
            str(t04_watermark_path) if t04_watermark_path is not None else None
        ),
        "t04_watermark_evidence_sha256": (
            sha256_file(t04_watermark_path) if t04_watermark_path is not None else None
        ),
    }
    return route_execution


def _canonical_json_equal(left: Any, right: Any) -> bool:
    """Compare persisted JSON artifacts with in-memory values using the writers' json.dumps settings."""
    return json.dumps(left, sort_keys=True, indent=2) == json.dumps(right, sort_keys=True, indent=2)


def check_expected_facts(
    *, case_id: str, scope: str, expected: dict[str, Any] | None, decision: dict[str, Any]
) -> None:
    if expected is None:
        return
    rows = [
        row
        for row in decision.get("oracle_rows", [])
        if row.get("case_id") == scope and row.get("origin") == "SYNTHETIC"
    ]
    if len(rows) != 1:
        raise RuntimeError(f"{case_id}: expected one oracle row for scope {scope}, got {len(rows)}")
    observed = rows[0].get("facts")
    for key, expected_value in expected.items():
        observed_value = observed.get(key) if isinstance(observed, dict) else None
        if isinstance(expected_value, list) and isinstance(observed_value, list):
            equal = sorted(expected_value) == sorted(observed_value)
        else:
            equal = expected_value == observed_value
        if not equal:
            raise RuntimeError(
                f"{case_id}: frozen route expectation differs for {key}: "
                f"expected={expected_value!r}, observed={observed_value!r}"
            )


def collect_route_evidence(context: dict[str, Any]) -> dict[str, Any]:
    """Collect and validate one route's real execution artifacts after publication."""
    import psycopg

    from tools.meterproof.p7_bench_baselines import evaluate_b0, evaluate_b1, evaluate_b2
    from tools.meterproof.p7_bench_collect import (
        fetch_core_decision_readonly,
        parse_dbt_build_artifacts,
        validate_case_bundle,
        write_case_bundle,
    )
    from tools.meterproof.p7_bench_meterproof import evaluate_meterproof
    from tools.meterproof.p7_bench_score import score_case_against_gold

    case_spec = context["case_spec"]
    attempt_dir = context["attempt_dir"]
    case_started = context["case_started"]
    case_id = context["case_id"]
    route = context["route"]
    prepared = context["prepared"]
    manifest = context["manifest"]
    materialization = context["materialization"]
    mutant_identity = context["mutant_identity"]
    stream_order = context["stream_order"]
    stream_transport = context["stream_transport"]
    t04_watermark_path = context["t04_watermark_path"]
    maven_provenance = context["maven_provenance"]
    java_jar_path = context["java_jar_path"]
    source_binding = context["source_binding"]
    protocol_hashes_matched = context["protocol_hashes_matched"]
    healthy_jar = context["healthy_jar"]
    active_jar = context["active_jar"]
    jar_build_provenance = context["jar_build_provenance"]
    case_dir = context["case_dir"]
    stream_dir = context["stream_dir"]
    verify_dir = context["verify_dir"]
    publication_run_id = context["publication_run_id"]
    tenant_id = context["tenant_id"]
    scope = context["scope"]
    period = context["period"]
    policy_ver = context["policy_ver"]
    sealed_bundle_digest = context["sealed_bundle_digest"]
    dsn = context["dsn"]
    flink_execution = context["flink_execution"]
    decision = context["decision"]
    publication_outcome = context["publication_outcome"]
    publication_attempt_path = context["publication_attempt_path"]
    sql_meta = context["sql_meta"]
    sql_execution_id = context["sql_execution_id"]
    batch = context["batch"]
    deadline_monotonic = context["deadline_monotonic"]
    build_setup_conformance = context["build_setup_conformance"]
    sha256_file = context["sha256_file"]

    if time.monotonic() >= deadline_monotonic:
        raise TimeoutError(
            f"H18 60-minute group deadline reached before {case_id} read-only collection"
        )
    sql_artifacts = parse_dbt_build_artifacts(
        manifest_path=Path(sql_meta["manifest_path"]) if sql_meta.get("manifest_path") else None,
        run_results_path=(
            Path(sql_meta["run_results_path"]) if sql_meta.get("run_results_path") else None
        ),
        dbt_exit_code=sql_meta.get("dbt_exit_code"),
        dbt_command=sql_meta.get("dbt_command"),
    )
    sql_artifacts["candidate_rows"] = list(batch.get("rows") or [])
    sql_artifacts["execution_id"] = sql_execution_id
    sql_artifacts["run_id"] = publication_run_id
    sql_artifacts["manifest_sha256"] = str(manifest["manifest_sha256"])
    sql_artifacts["price_policy_version"] = policy_ver
    sql_artifacts["sealed_bundle_digest"] = sealed_bundle_digest
    sql_artifacts["candidate_digest"] = str(batch["candidate_digest"])

    exec_dir = stream_dir / str(flink_execution["execution_id"])
    completion_path = exec_dir / "completion.json"
    verification_path = exec_dir / "p5-verification.json"
    execution_descriptor_path = stream_dir / "descriptor.json"
    verification_descriptor_path = verify_dir / "descriptor.json"
    sql_meta_path = Path(sql_meta["meta_path"])
    sql_candidate_path = Path(sql_meta["candidate_path"])
    sql_meta_doc = json.loads(sql_meta_path.read_text(encoding="utf-8"))
    sql_candidate_doc = json.loads(sql_candidate_path.read_text(encoding="utf-8"))
    if not _canonical_json_equal(sql_meta_doc, sql_meta) or not _canonical_json_equal(
        sql_candidate_doc, batch
    ):
        raise RuntimeError("SQL meta/candidate artifacts differ from the returned B0 execution")
    completion_doc = json.loads(completion_path.read_text(encoding="utf-8"))
    p5_verification_doc = json.loads(verification_path.read_text(encoding="utf-8"))
    execution_descriptor_doc = json.loads(execution_descriptor_path.read_text(encoding="utf-8"))
    verification_descriptor_doc = json.loads(
        verification_descriptor_path.read_text(encoding="utf-8")
    )
    if completion_doc.get("execution_id") != flink_execution["execution_id"]:
        raise RuntimeError("Flink completion artifact execution ID differs from run_one result")
    if not _canonical_json_equal(p5_verification_doc.get("proof"), decision.get("proof")):
        raise RuntimeError("Persisted P5 proof differs from verify_execution result")

    core_decision = fetch_core_decision_readonly(
        dsn,
        tenant_id=tenant_id,
        manifest_run_label=str(manifest["run_id"]),
        run_id=publication_run_id,
        scope=scope,
        billing_period_id=str(period["billing_period_id"]),
        origin="SYNTHETIC",
        manifest_sha256=str(manifest["manifest_sha256"]),
        price_policy_version=policy_ver,
        sql_execution_id=sql_execution_id,
        sealed_bundle_digest=sealed_bundle_digest,
        stream_execution_id=str(flink_execution["execution_id"]),
        publication_attempt_outcome=publication_outcome,
        publication_attempt_log_path=publication_attempt_path,
    )
    if core_decision.get("binding_status") == "BOUND":
        if not _canonical_json_equal(core_decision.get("candidate_payload"), batch.get("rows")):
            raise RuntimeError("Persisted Core candidate rows differ from SQL B0 rows")
        if core_decision.get("candidate_payload_sha256") != batch.get("candidate_digest"):
            raise RuntimeError("Persisted Core candidate digest differs from SQL B0 digest")
        if core_decision.get("candidate_policy_version") != policy_ver:
            raise RuntimeError("Persisted Core candidate policy differs from the sealed source cut")

    selected_sink_receipts = [
        receipt
        for receipt in core_decision.get("sink_commit_receipts", [])
        if receipt.get("commit_seq") == completion_doc.get("sink_commit_seq")
    ]
    if len(selected_sink_receipts) != 1:
        raise RuntimeError(
            "Expected one selected Flink sink commit receipt for the completed execution"
        )
    selected_sink = selected_sink_receipts[0]
    stream_rows = [
        {"origin": row["origin"], "case_id": row["case_id"], "facts": row["facts"]}
        for row in core_decision.get("stream_candidates", [])
    ]

    duplicate_audit: list[dict[str, Any]] | None = None
    if requires_duplicate_delivery_audit(route["family"]):
        with psycopg.connect(dsn) as db:
            audit_rows = db.execute(
                "SELECT disposition,count(*) FROM meterproof_stream.raw_delivery_audit "
                "WHERE execution_id=%s GROUP BY disposition ORDER BY disposition",
                (str(flink_execution["execution_id"]),),
            ).fetchall()
        duplicate_audit = format_duplicate_delivery_audit(audit_rows)
        if not any(
            row["disposition"] == "DUPLICATE_DELIVERY" and row["count"] >= 1
            for row in duplicate_audit
        ):
            raise RuntimeError(f"{case_id}: duplicate transport has no raw-delivery audit")

    active_jar_sha = sha256_file(active_jar)
    healthy_jar_sha = sha256_file(healthy_jar)
    setup_conformance = build_setup_conformance(
        case_spec=case_spec,
        source_binding=source_binding,
        jar_path=active_jar,
        healthy_jar_sha256=healthy_jar_sha,
        protocol_hashes_matched=protocol_hashes_matched,
        materialization=materialization,
        jar_build_provenance=maven_provenance or jar_build_provenance,
    )
    route_receipt_path = Path(prepared["route_receipt_path"])
    route_execution = build_route_execution_evidence(
        route=route,
        case_id=case_id,
        scope=scope,
        invocation_root=Path(context["invocation_root"]),
        case_dir=case_dir,
        stream_dir=stream_dir,
        attempt_dir=attempt_dir,
        sql_meta=sql_meta,
        route_receipt_path=route_receipt_path,
        mutant_identity=mutant_identity,
        stream_order=stream_order,
        stream_transport=stream_transport,
        duplicate_delivery_audit=duplicate_audit,
        maven_provenance=maven_provenance,
        active_jar_sha=active_jar_sha,
        java_jar_path=java_jar_path,
        t04_watermark_path=t04_watermark_path,
        sha256_file=sha256_file,
    )
    from tools.meterproof.p7_bench_route_contract import validate_route_execution_contract

    route_contract = validate_route_execution_contract(
        route_execution=route_execution,
        attempt_root=attempt_dir,
        invocation_root=Path(context["invocation_root"]),
        active_jar_sha256=sha256_file(active_jar),
        healthy_jar_sha256=sha256_file(healthy_jar),
    )
    route_execution["contract_validation"] = route_contract
    if not route_contract["valid"]:
        raise RuntimeError(
            f"Incomplete route-specific evidence contract: {route_contract['errors']}"
        )
    bundle = {
        "schema": "meterproof.p7.case_bundle.v1",
        "case_id": case_id,
        "protocol_commit_sha": source_binding["source_git_sha"],
        "protocol_tree_sha": source_binding["source_tree_sha"],
        "source_binding": source_binding,
        "shared_case_wall_seconds": round(time.perf_counter() - case_started, 3),
        "binding": {
            "tenant_id": tenant_id,
            "manifest_run_label": str(manifest["run_id"]),
            "run_id": publication_run_id,
            "scope": scope,
            "billing_period_id": str(period["billing_period_id"]),
            "origin": "SYNTHETIC",
            "manifest_sha256": str(manifest["manifest_sha256"]),
            "price_policy_version": policy_ver,
            "sealed_bundle_digest": sealed_bundle_digest,
            "sql_execution_id": sql_execution_id,
            "stream_execution_id": str(flink_execution["execution_id"]),
            "currency": "USD",
            "unit": "billable_unit",
            "namespace_prefixes": [tenant_id],
        },
        "route_execution": route_execution,
        "setup_conformance": setup_conformance,
        "sql_artifacts": sql_artifacts,
        "flink_artifacts": {
            "execution_id": flink_execution["execution_id"],
            "manifest_sha256": str(manifest["manifest_sha256"]),
            "price_policy_version": policy_ver,
            "jar_sha256": active_jar_sha,
            "candidate_rows": stream_rows,
        },
        "execution_evidence": {
            "sql": {
                "meta": sql_meta_doc,
                "meta_sha256": sha256_file(sql_meta_path),
                "candidate": sql_candidate_doc,
                "candidate_sha256": sha256_file(sql_candidate_path),
            },
            "flink": {
                "execution_id": flink_execution["execution_id"],
                "manifest_sha256": str(manifest["manifest_sha256"]),
                "price_policy_version": policy_ver,
                "completion": completion_doc,
                "completion_sha256": sha256_file(completion_path),
                "descriptor": verification_descriptor_doc,
                "descriptor_file_sha256": sha256_file(verification_descriptor_path),
                "execution_descriptor": execution_descriptor_doc,
                "execution_descriptor_file_sha256": sha256_file(execution_descriptor_path),
                "p5_proof": p5_verification_doc["proof"],
                "p5_proof_sha256": sha256_file(verification_path),
                "sink_commit_receipt": selected_sink,
                "sink_commit_receipt_sha256": hashlib.sha256(
                    json.dumps(
                        selected_sink,
                        ensure_ascii=False,
                        sort_keys=True,
                        separators=(",", ":"),
                    ).encode("utf-8")
                ).hexdigest(),
            },
        },
        "core_decision": core_decision,
    }

    bundle_validation = validate_case_bundle(bundle)
    score = score_case_against_gold(case_spec, bundle)
    evaluations = {
        "B0": evaluate_b0(bundle),
        "B1": evaluate_b1(bundle),
        "B2": evaluate_b2(bundle),
        "METERPROOF": evaluate_meterproof(bundle),
    }
    result_path = attempt_dir / "evaluation-results.json"
    if result_path.exists():
        raise FileExistsError(f"Refusing to overwrite evaluation results {result_path}")
    result_path.write_text(
        json.dumps(
            {"bundle_validation": bundle_validation, "score": score, "evaluations": evaluations},
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    artifact_paths: dict[str, Path] = {
        "descriptor": verification_descriptor_path,
        "decision": case_dir / "decision.json",
        "publication_attempt": publication_attempt_path,
        "sql_meta": sql_meta_path,
        "sql_candidate": sql_candidate_path,
        "flink_completion": completion_path,
        "flink_verification_descriptor": verification_descriptor_path,
        "flink_execution_descriptor": execution_descriptor_path,
        "p5_verification": verification_path,
        "evaluation_results": result_path,
        "route_preparation": route_receipt_path,
        "source_bundle": case_dir / "sealed" / "bundle.json",
        "source_snapshot": case_dir / "sealed" / "snapshot.json",
        "source_descriptor": case_dir / "descriptor.json",
        "source_metadata": case_dir / "metadata.json",
        "source_captures": case_dir / "captures.json",
        "stream_captures": stream_dir / "captures.json",
    }
    for label, path in (
        ("source_topology", case_dir / "topology.json"),
        ("source_identity_reconciliation", case_dir / "identity-reconciliation.json"),
        ("stream_topology", stream_dir / "topology.json"),
        ("stream_identity_reconciliation", stream_dir / "identity-reconciliation.json"),
        ("manual_expected", case_dir / "manual-expected.json"),
    ):
        if path.is_file():
            artifact_paths[label] = path
    if route["family"] in T01_DUPLICATE_TRANSPORT_FAMILIES:
        artifact_paths["t01_transport"] = Path(context["t01_transport_path"])
    if t04_watermark_path is not None:
        artifact_paths["t04_watermarks"] = t04_watermark_path
    if maven_provenance:
        artifact_paths["maven_build_log"] = Path(maven_provenance["build_log"])
        artifact_paths["maven_services_stop_log"] = Path(maven_provenance["stop_log"])
        artifact_paths["maven_services_resume_log"] = Path(maven_provenance["resume_log"])
        artifact_paths["maven_cache_seed_receipt"] = Path(maven_provenance["cache_seed_receipt"])
    written = write_case_bundle(out_dir=attempt_dir, bundle=bundle, artifact_paths=artifact_paths)
    if not bundle_validation["valid"]:
        raise RuntimeError(f"Invalid collected bundle: {bundle_validation['errors']}")
    if (
        score.get("setup_status") != "VALID"
        or score.get("realized_sql_fact_correctness") in (None, "NOT_MEASURED")
        or score.get("realized_sql_flink_agreement") in (None, "NOT_MEASURED")
    ):
        raise RuntimeError(f"Non-measured or invalid gold score: {score}")
    invalid_arms = {
        name: result
        for name, result in evaluations.items()
        if result.get("decision") in (None, "NOT_MEASURED", "ERROR")
    }
    if invalid_arms:
        raise RuntimeError(f"Non-measured evaluator outputs: {invalid_arms}")
    return {
        "case_id": case_id,
        "manifest_entry": case_spec,
        "bundle": bundle,
        "bundle_manifest": written,
        "bundle_validation": bundle_validation,
        "score": score,
        "evaluations": evaluations,
    }
