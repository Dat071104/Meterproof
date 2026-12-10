"""Offline evidence controls for route-specific expected-fact and bundle receipts."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from tools.meterproof.p7_bench_route_evidence import check_expected_facts, collect_route_evidence


def test_route_expected_facts_match_only_the_selected_synthetic_scope() -> None:
    decision = {
        "oracle_rows": [
            {
                "origin": "SYNTHETIC",
                "case_id": "T02-TWO-ATTEMPTS",
                "facts": {
                    "billable_units": 1,
                    "known_provider_spend_usd": "0.020000000000",
                    "customer_charge_usd": "0.05",
                    "provider_generation_ids_counted": ["generation-b", "generation-a"],
                },
            }
        ]
    }
    check_expected_facts(
        case_id="t02-two-attempts",
        scope="T02-TWO-ATTEMPTS",
        expected={
            "billable_units": 1,
            "known_provider_spend_usd": "0.020000000000",
            "customer_charge_usd": "0.05",
            "provider_generation_ids_counted": ["generation-a", "generation-b"],
        },
        decision=decision,
    )


def test_route_expected_facts_reject_missing_generation_and_unknown_timeout_as_free() -> None:
    decision = {
        "oracle_rows": [
            {
                "origin": "SYNTHETIC",
                "case_id": "MP004-TIMEOUT",
                "facts": {
                    "known_provider_spend_usd": "0.000000000000",
                    "unresolved_items": ["timeout-att-1: UNKNOWN_PROVIDER_OUTCOME"],
                },
            }
        ]
    }
    with pytest.raises(RuntimeError, match="unresolved_items"):
        check_expected_facts(
            case_id="mp004-scope-b-timeout",
            scope="MP004-TIMEOUT",
            expected={
                "known_provider_spend_usd": "0.000000000000",
                "unresolved_items": [],
            },
            decision=decision,
        )


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_json(
    path: Path, payload: Any, *, sort_keys: bool = True, indent: int | None = 2
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, sort_keys=sort_keys, indent=indent), encoding="utf-8")
    return path


def _build_collect_context(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    sql_meta_override: dict[str, Any] | None = None,
    sql_meta_disk_override: dict[str, Any] | None = None,
    batch_override: dict[str, Any] | None = None,
    batch_disk_override: dict[str, Any] | None = None,
    proof_memory: dict[str, Any] | None = None,
    proof_disk: dict[str, Any] | None = None,
    core_payload_override: Any = ...,
) -> dict[str, Any]:
    invocation_root = tmp_path / "inv"
    attempt_dir = invocation_root / "runner" / "cases" / "p7-sv-01" / "attempts" / "attempt-1"
    case_dir = attempt_dir / "case-source"
    stream_dir = case_dir
    flink_exec_id = "p44-run-abc123"
    exec_dir = stream_dir / flink_exec_id

    tmp_path.mkdir(parents=True, exist_ok=True)
    healthy_jar = tmp_path / "healthy.jar"
    healthy_jar.write_bytes(b"healthy-jar")
    active_jar = healthy_jar

    manifest_sha = "m" * 64
    bundle_digest = "b" * 64
    policy_ver = "p7-v1"
    pub_run_id = "execution_1234567890abcdef"
    sql_exec_id = "b0_bbbbbbbbbbbb_0000000000000001"
    scope = "P7-SV-01"
    tenant_id = "p7-sv-01-t"

    default_rows = [
        {
            "case_id": scope,
            "origin": "SYNTHETIC",
            "facts": {
                "billable_units": 1,
                "counted_invoice_source_event_ids": ["invoice-event-1"],
                "customer_charge_usd": "0.05",
            },
        }
    ]
    batch: dict[str, Any] = {
        "schema": "meterproof.p2.sql-candidate.v1",
        "manifest_sha256": manifest_sha,
        "candidate_digest": "c" * 64,
        "rows": default_rows,
        "run_id": pub_run_id,
        "execution_id": sql_exec_id,
        "manifest_run_label": "run-label-1",
        "price_policy_version": policy_ver,
        "bundle_digest": bundle_digest,
    }
    if batch_override:
        batch.update(batch_override)
    sql_run_dir = attempt_dir / "sql-replay" / sql_exec_id
    b0_manifest_path = _write_json(sql_run_dir / "b0-persisted" / "manifest.json", {"nodes": {}})
    b0_results_path = _write_json(
        sql_run_dir / "b0-persisted" / "run_results.json", {"results": []}
    )
    b0_log_path = sql_run_dir / "dbt-build.log"
    b0_log_path.parent.mkdir(parents=True, exist_ok=True)
    b0_log_path.write_text("ok\n", encoding="utf-8")
    meta_path = sql_run_dir / "b0-meta.json"
    candidate_path = sql_run_dir / "candidate.json"

    sql_meta: dict[str, Any] = {
        "schema": "meterproof.p7.b0_sql_execution.v1",
        "execution_id": sql_exec_id,
        "run_id": pub_run_id,
        "manifest_run_label": "run-label-1",
        "manifest_sha256": manifest_sha,
        "price_policy_version": policy_ver,
        "bundle_digest": bundle_digest,
        "dbt_which": "build",
        "dbt_command": ["python", "-m", "dbt.cli.main", "build"],
        "dbt_exit_code": 0,
        "dbt_build_log": str(b0_log_path),
        "manifest_path": str(b0_manifest_path),
        "run_results_path": str(b0_results_path),
        "candidate_exported": True,
        "candidate_path": str(candidate_path),
        "meta_path": str(meta_path),
    }
    if sql_meta_override:
        sql_meta.update(sql_meta_override)
    sql_meta_disk = {**sql_meta, **(sql_meta_disk_override or {})}
    batch_disk = {**batch, **(batch_disk_override or {})}
    _write_json(meta_path, sql_meta_disk, sort_keys=True, indent=2)
    _write_json(candidate_path, batch_disk, sort_keys=True, indent=2)

    default_proof_mem: dict[str, Any] = {
        "status": "VALIDATED",
        "run_id": pub_run_id,
        "manifest_sha256": manifest_sha,
        "rows_sha256": {"sql": "1" * 64, "flink": "1" * 64, "oracle": "1" * 64},
        "descriptor_sha256": "d" * 64,
        "source_coverage": {
            "present": [
                (tenant_id, "APP", "evt-1", "rcpt-1", "a" * 64),
            ],
            "missing": [],
            "extra": [],
        },
        "code_identities": {"sql": "s" * 40, "flink": "f" * 40, "oracle_fixture": "o" * 64},
    }
    mem_proof = proof_memory if proof_memory is not None else default_proof_mem
    disk_proof = proof_disk if proof_disk is not None else mem_proof

    _write_json(exec_dir / "completion.json", {"execution_id": flink_exec_id, "sink_commit_seq": 1})
    _write_json(exec_dir / "p5-verification.json", {"proof": disk_proof}, sort_keys=True, indent=2)
    _write_json(stream_dir / "descriptor.json", {"descriptor_sha256": "d" * 64})
    _write_json(case_dir / "decision.json", {"proof": mem_proof})
    _write_json(case_dir / "sealed" / "bundle.json", {"bundle_digest": bundle_digest})
    _write_json(case_dir / "sealed" / "snapshot.json", {"source_manifest": {}})
    _write_json(case_dir / "metadata.json", {})
    _write_json(case_dir / "captures.json", [])
    pub_attempt_path = _write_json(
        stream_dir / "publication-attempt.json", {"outcome": "PUBLISHED"}
    )
    route_prep_path = _write_json(attempt_dir / "route-prep.json", {"family": "p7", "scope": scope})

    payload_rows = (
        json.loads(json.dumps(batch["rows"]))
        if core_payload_override is ...
        else core_payload_override
    )
    core_decision = {
        "binding_status": "BOUND",
        "candidate_payload": payload_rows,
        "candidate_payload_sha256": batch["candidate_digest"],
        "candidate_policy_version": policy_ver,
        "sink_commit_receipts": [{"commit_seq": 1, "canonical_digest": "1" * 64}],
        "stream_candidates": [],
    }
    monkeypatch.setattr(
        "tools.meterproof.p7_bench_collect.fetch_core_decision_readonly",
        lambda *args, **kwargs: core_decision,
    )
    monkeypatch.setattr(
        "tools.meterproof.p7_bench_collect.parse_dbt_build_artifacts",
        lambda **kwargs: {
            "dbt_command": kwargs.get("dbt_command"),
            "dbt_exit_code": kwargs.get("dbt_exit_code"),
            "dbt_which": "build",
            "manifest_present": True,
            "run_results_present": True,
            "required_models": [],
            "executed_models": [],
            "failed_models": [],
            "required_tests": [],
            "executed_tests": [],
            "failed_or_error_or_skipped_tests": [],
        },
    )
    monkeypatch.setattr(
        "tools.meterproof.p7_bench_route_contract.validate_route_execution_contract",
        lambda **kwargs: {"valid": True, "errors": []},
    )
    monkeypatch.setattr(
        "tools.meterproof.p7_bench_collect.validate_case_bundle",
        lambda _bundle: {"valid": True, "errors": []},
    )
    monkeypatch.setattr(
        "tools.meterproof.p7_bench_score.score_case_against_gold",
        lambda _spec, _bundle: {
            "setup_status": "VALID",
            "realized_sql_fact_correctness": "CORRECT",
            "realized_sql_flink_agreement": "AGREE",
        },
    )
    for fn in ("evaluate_b0", "evaluate_b1", "evaluate_b2"):
        monkeypatch.setattr(
            f"tools.meterproof.p7_bench_baselines.{fn}",
            lambda _bundle: {"decision": "VERIFIED"},
        )
    monkeypatch.setattr(
        "tools.meterproof.p7_bench_meterproof.evaluate_meterproof",
        lambda _bundle: {"decision": "VERIFIED"},
    )
    monkeypatch.setattr(
        "tools.meterproof.p7_bench_collect.write_case_bundle",
        lambda **kwargs: {"manifest": "ok"},
    )

    return {
        "case_spec": {"case_id": "p7-sv-01"},
        "attempt_dir": attempt_dir,
        "invocation_root": invocation_root,
        "case_started": 0.0,
        "case_id": "p7-sv-01",
        "route": {"family": "p7", "batch_population_keys": [scope]},
        "prepared": {"route_receipt_path": str(route_prep_path)},
        "manifest": {"run_id": "run-label-1", "manifest_sha256": manifest_sha},
        "materialization": None,
        "mutant_identity": None,
        "stream_order": "",
        "stream_transport": None,
        "t04_watermark_path": None,
        "maven_provenance": None,
        "java_jar_path": None,
        "source_binding": {"source_git_sha": "a" * 40, "source_tree_sha": "b" * 40},
        "protocol_hashes_matched": True,
        "healthy_jar": healthy_jar,
        "active_jar": active_jar,
        "jar_build_provenance": {"kind": "frozen-reference"},
        "case_dir": case_dir,
        "stream_dir": stream_dir,
        "verify_dir": stream_dir,
        "publication_run_id": pub_run_id,
        "tenant_id": tenant_id,
        "scope": scope,
        "period": {"billing_period_id": "2026-11-01_UTC"},
        "policy_ver": policy_ver,
        "sealed_bundle_digest": bundle_digest,
        "dsn": "postgresql://unused",
        "flink_execution": {"execution_id": flink_exec_id},
        "decision": {"proof": mem_proof},
        "publication_outcome": "PUBLISHED",
        "publication_attempt_path": pub_attempt_path,
        "sql_meta": sql_meta,
        "sql_execution_id": sql_exec_id,
        "batch": batch,
        "deadline_monotonic": float("inf"),
        "build_setup_conformance": lambda **kwargs: {"valid": True},
        "sha256_file": _sha256_file,
    }


def test_collect_route_evidence_accepts_persisted_proof_with_tuple_source_coverage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    context = _build_collect_context(tmp_path, monkeypatch)
    result = collect_route_evidence(context)
    assert result["case_id"] == "p7-sv-01"


@pytest.mark.parametrize(
    ("field_name", "mutated_value"),
    [
        ("run_id", "execution_different"),
        ("rows_sha256", {"sql": "9" * 64, "flink": "1" * 64, "oracle": "1" * 64}),
    ],
)
def test_collect_route_evidence_rejects_persisted_proof_value_difference(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    field_name: str,
    mutated_value: Any,
) -> None:
    context = _build_collect_context(tmp_path, monkeypatch)
    disk_proof = json.loads(json.dumps(context["decision"]["proof"]))
    disk_proof[field_name] = mutated_value
    _write_json(
        context["stream_dir"] / context["flink_execution"]["execution_id"] / "p5-verification.json",
        {"proof": disk_proof},
        sort_keys=True,
        indent=2,
    )
    with pytest.raises(RuntimeError, match="Persisted P5 proof differs"):
        collect_route_evidence(context)


def test_collect_route_evidence_accepts_persisted_sql_meta_with_tuple_fields_and_rejects_diff(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = _build_collect_context(tmp_path / "ok", monkeypatch)
    json_proof = json.loads(json.dumps(base["decision"]["proof"]))
    sql_meta_override = {"dbt_command": ("python", "-m", "dbt.cli.main", "build")}
    ctx_ok = _build_collect_context(
        tmp_path / "pass",
        monkeypatch,
        sql_meta_override=sql_meta_override,
        proof_memory=json_proof,
        proof_disk=json_proof,
    )
    assert collect_route_evidence(ctx_ok)["case_id"] == "p7-sv-01"

    ctx_bad = _build_collect_context(
        tmp_path / "bad",
        monkeypatch,
        sql_meta_override=sql_meta_override,
        sql_meta_disk_override={"dbt_exit_code": 2},
        proof_memory=json_proof,
        proof_disk=json_proof,
    )
    with pytest.raises(RuntimeError, match="SQL meta/candidate artifacts differ"):
        collect_route_evidence(ctx_bad)


def test_collect_route_evidence_accepts_persisted_sql_candidate_with_tuple_fields_and_rejects_diff(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = _build_collect_context(tmp_path / "ok", monkeypatch)
    json_proof = json.loads(json.dumps(base["decision"]["proof"]))
    row = json.loads(json.dumps(base["batch"]["rows"][0]))
    row["facts"]["counted_invoice_source_event_ids"] = ("invoice-event-1",)
    batch_override = {"rows": [row]}
    ctx_ok = _build_collect_context(
        tmp_path / "pass",
        monkeypatch,
        batch_override=batch_override,
        proof_memory=json_proof,
        proof_disk=json_proof,
    )
    assert collect_route_evidence(ctx_ok)["case_id"] == "p7-sv-01"

    ctx_bad = _build_collect_context(
        tmp_path / "bad",
        monkeypatch,
        batch_override=batch_override,
        batch_disk_override={"candidate_digest": "f" * 64},
        proof_memory=json_proof,
        proof_disk=json_proof,
    )
    with pytest.raises(RuntimeError, match="SQL meta/candidate artifacts differ"):
        collect_route_evidence(ctx_bad)


def test_collect_route_evidence_accepts_persisted_core_payload_with_tuple_fields_and_rejects_diff(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = _build_collect_context(tmp_path / "ok", monkeypatch)
    json_proof = json.loads(json.dumps(base["decision"]["proof"]))
    payload_with_tuple = json.loads(json.dumps(base["batch"]["rows"]))
    payload_with_tuple[0]["facts"]["counted_invoice_source_event_ids"] = ("invoice-event-1",)
    ctx_ok = _build_collect_context(
        tmp_path / "pass",
        monkeypatch,
        core_payload_override=payload_with_tuple,
        proof_memory=json_proof,
        proof_disk=json_proof,
    )
    assert collect_route_evidence(ctx_ok)["case_id"] == "p7-sv-01"

    payload_diff = json.loads(json.dumps(base["batch"]["rows"]))
    payload_diff[0]["facts"]["billable_units"] = 2
    ctx_bad = _build_collect_context(
        tmp_path / "bad",
        monkeypatch,
        core_payload_override=payload_diff,
        proof_memory=json_proof,
        proof_disk=json_proof,
    )
    with pytest.raises(RuntimeError, match="Persisted Core candidate rows differ"):
        collect_route_evidence(ctx_bad)
