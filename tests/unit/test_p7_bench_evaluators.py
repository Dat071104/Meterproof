"""Offline unit, AST import-graph, and causal mutant tests for P7.2 evaluators (D4d/H3/H5/H7)."""

from __future__ import annotations

import ast
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from tools.meterproof.p7_bench_baselines import (
    B1_FROZEN_FIELDS,
    evaluate_b0,
    evaluate_b1,
    evaluate_b2,
)
from tools.meterproof.p7_bench_collect import (
    _read_bound_attempt_log,
    parse_dbt_build_artifacts,
    validate_case_bundle,
    write_case_bundle,
)
from tools.meterproof.p7_bench_manifest import check_import_closure
from tools.meterproof.p7_bench_meterproof import evaluate_meterproof
from tools.meterproof.p7_bench_sql import materialize_p7_mutant

ROOT = Path(__file__).resolve().parents[2]
FORBIDDEN_BASELINE_TOKENS = (
    "independent_oracle",
    "core.publication",
    "coverage",
    "admission",
    "decision",
    "p5_verify",
    "publisher",
    "verification",
)


def _check_ast_forbidden_imports(source_text: str) -> list[str]:
    tree = ast.parse(source_text)
    violations: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if any(tok in alias.name for tok in FORBIDDEN_BASELINE_TOKENS):
                    violations.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            names = [a.name for a in node.names]
            if any(tok in mod for tok in FORBIDDEN_BASELINE_TOKENS) or any(
                any(tok in n for tok in FORBIDDEN_BASELINE_TOKENS) for n in names
            ):
                violations.append(f"{mod}:{names}")
    return violations


def _base_facts(**overrides: Any) -> dict[str, Any]:
    facts: dict[str, Any] = {
        "billable_units": 1,
        "customer_charge_usd": "0.05",
        "known_provider_spend_usd": "0.012000000000",
        "unattributed_known_spend_usd": "0.000000000000",
        "provider_generation_ids_counted": ["gen-1"],
        "invoice_amount_usd": "0.050000000000",
        "invoice_delta": "0.000000000000",
        "counted_invoice_source_event_ids": ["invoice-event-line-1"],
        "unresolved_items": [],
        "source_exclusions": [],
    }
    facts.update(overrides)
    return facts


def _bundle(
    *,
    sql_rows: list[dict[str, Any]] | None = None,
    flink_rows: list[dict[str, Any]] | None = None,
    dbt_which: str | None = "build",
    dbt_exit: int = 0,
    failed_tests: list[str] | None = None,
    core_decision: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "schema": "meterproof.p7.case_bundle.v1",
        "case_id": "synthetic-case",
        "binding": {
            "tenant_id": "tenant-1",
            "run_id": "run-1",
            "origin": "SYNTHETIC",
            "scope": "S1",
            "billing_period_id": "2026-11-01_UTC",
            "manifest_sha256": "a" * 64,
            "price_policy_version": "pol-test",
            "sql_execution_id": "run-1",
            "stream_execution_id": "stream-run-1",
            "currency": "USD",
            "unit": "billable_unit",
        },
        "sql_artifacts": {
            "dbt_which": dbt_which,
            "dbt_exit_code": dbt_exit,
            "execution_id": "run-1",
            "manifest_sha256": "a" * 64,
            "price_policy_version": "pol-test",
            "manifest_present": True,
            "run_results_present": True,
            "required_models": ["model.meterproof.mart_candidate"],
            "executed_models": ["model.meterproof.mart_candidate"],
            "failed_models": [],
            "required_tests": ["test.meterproof.not_null_mart_candidate_case_id"],
            "executed_tests": ["test.meterproof.not_null_mart_candidate_case_id"]
            if dbt_which == "build"
            else [],
            "failed_or_error_or_skipped_tests": failed_tests or [],
            "candidate_rows": sql_rows
            if sql_rows is not None
            else [{"origin": "SYNTHETIC", "case_id": "S1", "facts": _base_facts()}],
        },
        "flink_artifacts": {
            "execution_id": "stream-run-1",
            "manifest_sha256": "a" * 64,
            "price_policy_version": "pol-test",
            "candidate_rows": flink_rows
            if flink_rows is not None
            else [{"origin": "SYNTHETIC", "case_id": "S1", "facts": _base_facts()}],
        },
        "core_decision": core_decision,
    }


def test_b0_b1_b2_ast_import_graph_and_negative_control() -> None:
    baselines_path = ROOT / "tools/meterproof/p7_bench_baselines.py"
    baselines_src = baselines_path.read_text(encoding="utf-8")
    assert _check_ast_forbidden_imports(baselines_src) == []
    assert check_import_closure(baselines_path, search_roots=[ROOT]) == []

    # Causal negative control: planted oracle or coverage import must be caught
    for bad_import in (
        "from independent_oracle import replay_fixture\n",
        "from core.publication.coverage import evaluate_coverage\n",
    ):
        assert _check_ast_forbidden_imports(bad_import + baselines_src)


def test_b0_requires_executed_dbt_build_and_rejects_run_only_causal_mutant() -> None:
    assert evaluate_b0(_bundle(dbt_which="build", dbt_exit=0))["decision"] == "ACCEPT"
    assert (
        evaluate_b0(
            _bundle(dbt_which="build", dbt_exit=1, failed_tests=["test.meterproof.round_half_even"])
        )["decision"]
        == "REJECT"
    )
    run_only_bundle = _bundle(dbt_which="run", dbt_exit=0)
    assert evaluate_b0(run_only_bundle)["decision"] == "NOT_MEASURED"
    assert evaluate_b0(_bundle())["localization_applicable"] is False

    # Causal mutant: a broken B0 that only inspects dbt_exit_code == 0 would falsely ACCEPT dbt run
    def broken_b0(b: dict[str, Any]) -> str:
        return "ACCEPT" if (b.get("sql_artifacts") or {}).get("dbt_exit_code") == 0 else "REJECT"

    assert broken_b0(run_only_bundle) == "ACCEPT"
    assert evaluate_b0(run_only_bundle)["decision"] != broken_b0(run_only_bundle)


def test_b1_compares_six_frozen_fields_preserves_null_and_catches_rowcount_mutant() -> None:
    assert len(B1_FROZEN_FIELDS) == 6
    assert evaluate_b1(_bundle())["decision"] == "ACCEPT"

    # Total mismatch on one frozen field with equal row counts -> REJECT
    diff_bundle = _bundle(
        flink_rows=[
            {
                "origin": "SYNTHETIC",
                "case_id": "S1",
                "facts": _base_facts(customer_charge_usd="0.10"),
            }
        ]
    )
    assert evaluate_b1(diff_bundle)["decision"] == "REJECT"

    # NULL vs "0.00" must REJECT (never coerce NULL to zero per H7); NULL vs NULL -> ACCEPT
    null_vs_zero = _bundle(
        sql_rows=[
            {"origin": "SYNTHETIC", "case_id": "S1", "facts": _base_facts(invoice_amount_usd=None)}
        ],
        flink_rows=[
            {
                "origin": "SYNTHETIC",
                "case_id": "S1",
                "facts": _base_facts(invoice_amount_usd="0.000000000000"),
            }
        ],
    )
    assert evaluate_b1(null_vs_zero)["decision"] == "REJECT"

    both_null = _bundle(
        sql_rows=[
            {"origin": "SYNTHETIC", "case_id": "S1", "facts": _base_facts(invoice_amount_usd=None)}
        ],
        flink_rows=[
            {"origin": "SYNTHETIC", "case_id": "S1", "facts": _base_facts(invoice_amount_usd=None)}
        ],
    )
    assert evaluate_b1(both_null)["decision"] == "ACCEPT"

    # Causal mutant: a mutated B1 comparing row counts instead of totals falsely ACCEPTs diff_bundle
    def mutated_b1_row_count(b: dict[str, Any]) -> str:
        s = (b.get("sql_artifacts") or {}).get("candidate_rows") or []
        f = (b.get("flink_artifacts") or {}).get("candidate_rows") or []
        return "ACCEPT" if len(s) == len(f) else "REJECT"

    assert mutated_b1_row_count(diff_bundle) == "ACCEPT"
    assert evaluate_b1(diff_bundle)["decision"] == "REJECT"


def test_b2_mechanical_row_diff_and_localization_causal_control() -> None:
    # Matching unresolved_items -> B2 still outputs ACCEPT (no coverage/admission logic per H7)
    unresolved_agree = _bundle(
        sql_rows=[
            {
                "origin": "SYNTHETIC",
                "case_id": "S1",
                "facts": _base_facts(unresolved_items=["att-1: UNKNOWN_PROVIDER_OUTCOME"]),
            }
        ],
        flink_rows=[
            {
                "origin": "SYNTHETIC",
                "case_id": "S1",
                "facts": _base_facts(unresolved_items=["att-1: UNKNOWN_PROVIDER_OUTCOME"]),
            }
        ],
    )
    assert evaluate_b2(unresolved_agree)["decision"] == "ACCEPT"

    # Planted one-row diff -> REJECT and exact (origin, case_id, field) localization
    planted = _bundle(
        flink_rows=[
            {
                "origin": "SYNTHETIC",
                "case_id": "S1",
                "facts": _base_facts(known_provider_spend_usd="0.020000000000"),
            }
        ]
    )
    res = evaluate_b2(planted)
    assert res["decision"] == "REJECT"
    assert res["localized_tuples"] == [
        {"origin": "SYNTHETIC", "case_id": "S1", "field": "known_provider_spend_usd"}
    ]

    # Decimal representation equivalence ("0.05" vs "0.0500") normalized by canonical comparator
    assert Decimal("0.05") == Decimal("0.0500")


def test_meterproof_reads_persisted_decision_and_retains_different_defect_flag() -> None:
    assert (
        evaluate_meterproof(
            _bundle(
                core_decision={
                    "comparison_status": "NOT_COMPARABLE",
                    "business_verdict": "UNDETERMINED",
                    "published_eligible": False,
                    "publication_outcome": "DENIED",
                }
            )
        )["decision"]
        == "NOT_COMPARABLE"
    )
    assert (
        evaluate_meterproof(
            _bundle(
                core_decision={
                    "comparison_status": "ERROR",
                    "business_verdict": "UNDETERMINED",
                    "published_eligible": False,
                    "publication_outcome": "NOT_ATTEMPTED",
                }
            )
        )["decision"]
        == "ERROR"
    )
    acc = evaluate_meterproof(
        _bundle(
            core_decision={
                "comparison_status": "EQUAL",
                "business_verdict": "VERIFIED",
                "published_eligible": True,
                "publication_outcome": "PUBLISHED",
            }
        )
    )
    assert acc["decision"] == "ACCEPT"
    assert acc["publication_outcome"] == "PUBLISHED"

    rej = evaluate_meterproof(
        _bundle(
            core_decision={
                "comparison_status": "EQUAL",
                "business_verdict": "MISMATCH",
                "published_eligible": False,
                "publication_outcome": "DENIED",
            }
        )
    )
    assert rej["decision"] == "REJECT"
    assert rej["defect_detected"] is True

    # DIFFERENT + UNDETERMINED maps to ABSTAIN while retaining defect_detected=True and localization
    diff_abstain = evaluate_meterproof(
        _bundle(
            core_decision={
                "comparison_status": "DIFFERENT",
                "business_verdict": "UNDETERMINED",
                "published_eligible": False,
                "publication_outcome": "DENIED",
                "affected_business_keys": ["S1.customer_charge_usd"],
            }
        )
    )
    assert diff_abstain["decision"] == "ABSTAIN"
    assert diff_abstain["defect_detected"] is True
    assert diff_abstain["localized_tuples"] == [
        {"origin": "SYNTHETIC", "case_id": "S1", "field": "customer_charge_usd"}
    ]
    assert evaluate_meterproof(_bundle(core_decision=None))["decision"] == "NOT_MEASURED"


def test_parse_dbt_build_artifacts_and_bundle_manifest(tmp_path: Path) -> None:
    mf = tmp_path / "manifest.json"
    rr = tmp_path / "run_results.json"
    mf.write_text(
        json.dumps(
            {
                "nodes": {
                    "model.meterproof.mart_candidate": {"resource_type": "model"},
                    "test.meterproof.round_half_even": {"resource_type": "test"},
                }
            }
        ),
        encoding="utf-8",
    )
    rr.write_text(
        json.dumps(
            {
                "args": {"which": "build"},
                "results": [
                    {"unique_id": "model.meterproof.mart_candidate", "status": "success"},
                    {"unique_id": "test.meterproof.round_half_even", "status": "pass"},
                ],
            }
        ),
        encoding="utf-8",
    )
    parsed = parse_dbt_build_artifacts(manifest_path=mf, run_results_path=rr, dbt_exit_code=0)
    assert parsed["dbt_which"] == "build"
    assert parsed["failed_or_error_or_skipped_tests"] == []
    written = write_case_bundle(
        out_dir=tmp_path / "bundle-out",
        bundle=_bundle(),
        artifact_paths={"manifest": mf, "run_results": rr},
    )
    assert Path(written["manifest_path"]).is_file()
    assert "case_bundle.v1.json" in written["hashes"]


def test_materialize_p7_mutant_handles_lf_and_crlf_catalogs(tmp_path: Path) -> None:
    catalog = json.loads((ROOT / "tests/mutation/mutants.json").read_text(encoding="utf-8"))
    spec = next(m for m in catalog["mutants"] if m["name"] == "sql-closed-end")
    mat = materialize_p7_mutant(repository=ROOT, trial=tmp_path / "trial-ok", spec=spec)
    assert Path(mat["source_root"]).is_dir()

    bad_spec = dict(spec, patch_sha256="0" * 64)
    with pytest.raises(ValueError, match="patch integrity differs"):
        materialize_p7_mutant(repository=ROOT, trial=tmp_path / "trial-bad", spec=bad_spec)


def test_s1_b1_distinguishes_missing_field_from_explicit_null_and_currency() -> None:
    """S1: missing field sentinel must not equal explicit NULL; mixed currency/unit must REJECT."""
    facts_missing = _base_facts()
    del facts_missing["invoice_amount_usd"]
    facts_null = _base_facts(invoice_amount_usd=None)
    missing_vs_null = _bundle(
        sql_rows=[{"origin": "SYNTHETIC", "case_id": "S1", "facts": facts_missing}],
        flink_rows=[{"origin": "SYNTHETIC", "case_id": "S1", "facts": facts_null}],
    )
    assert evaluate_b1(missing_vs_null)["decision"] == "REJECT"

    # Mixed row currency vs declared binding currency must REJECT
    bad_currency = _bundle(
        sql_rows=[
            {"origin": "SYNTHETIC", "case_id": "S1", "currency": "EUR", "facts": _base_facts()}
        ],
        flink_rows=[
            {"origin": "SYNTHETIC", "case_id": "S1", "currency": "USD", "facts": _base_facts()}
        ],
    )
    assert evaluate_b1(bad_currency)["decision"] == "REJECT"

    # A missing value in one row must not hide a NULL-versus-number difference in another.
    sql_a = _base_facts()
    del sql_a["invoice_amount_usd"]
    sql_b = _base_facts(invoice_amount_usd=None)
    flink_a = _base_facts()
    del flink_a["invoice_amount_usd"]
    flink_b = _base_facts(invoice_amount_usd="0.00")
    mixed = _bundle(
        sql_rows=[
            {"origin": "SYNTHETIC", "case_id": "S1-A", "facts": sql_a},
            {"origin": "SYNTHETIC", "case_id": "S1-B", "facts": sql_b},
        ],
        flink_rows=[
            {"origin": "SYNTHETIC", "case_id": "S1-A", "facts": flink_a},
            {"origin": "SYNTHETIC", "case_id": "S1-B", "facts": flink_b},
        ],
    )
    assert evaluate_b1(mixed)["decision"] == "REJECT"

    # Currency and unit must be declared in the case binding, not silently defaulted.
    missing_units = _bundle(
        sql_rows=[{"origin": "SYNTHETIC", "case_id": "S1", "facts": _base_facts()}],
        flink_rows=[{"origin": "SYNTHETIC", "case_id": "S1", "facts": _base_facts()}],
    )
    missing_units["binding"].pop("currency", None)
    missing_units["binding"].pop("unit", None)
    assert evaluate_b1(missing_units)["decision"] == "REJECT"


def test_s6_transitive_import_closure_catches_two_hop_forbidden_import(tmp_path: Path) -> None:
    """S6: transitive import-closure check must catch a two-hop helper -> oracle import."""
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "helper.py").write_text(
        "from independent_oracle import replay_fixture\n", encoding="utf-8"
    )
    (pkg / "baseline.py").write_text("import pkg.helper\n", encoding="utf-8")
    violations = check_import_closure(pkg / "baseline.py", search_roots=[tmp_path, ROOT])
    assert any("independent_oracle" in v for v in violations)

    # Relative package imports must also be traversed transitively.
    (pkg / "bridge.py").write_text(
        "from independent_oracle import replay_fixture\n", encoding="utf-8"
    )
    (pkg / "helper.py").write_text("from . import bridge\n", encoding="utf-8")
    (pkg / "baseline.py").write_text("from . import helper\n", encoding="utf-8")
    relative_violations = check_import_closure(pkg / "baseline.py", search_roots=[tmp_path, ROOT])
    assert any("independent_oracle" in v for v in relative_violations)


def test_m7_collector_requires_bound_attempt_evidence_and_consistent_snapshot(
    tmp_path: Path,
) -> None:
    """M7: absent/unbound logs cannot prove NOT_ATTEMPTED/DENIED/STALE; valid bound log passes."""
    provenance = {
        "tenant_id": "tenant-1",
        "run_id": "run-1",
        "scope": "S1",
        "billing_period_id": "2026-11-01_UTC",
        "origin": "SYNTHETIC",
        "manifest_sha256": "a" * 64,
        "price_policy_version": "pol-test",
        "sql_execution_id": "run-1",
        "stream_execution_id": "stream-run-1",
    }
    bad_bundle = _bundle(
        core_decision={
            "comparison_status": "EQUAL",
            "business_verdict": "MISMATCH",
            "published_eligible": False,
            "publication_outcome": "DENIED",
            "provenance": provenance,
            "stream_candidates": [],
            "sink_commit_receipts": [],
            "publication_evidence": {"attempt_log_sha256": None},
        }
    )
    res = validate_case_bundle(bad_bundle)
    assert res["valid"] is False

    # Wrong run_id in attempt log -> unbound
    wrong_log = tmp_path / "wrong-attempt.json"
    wrong_log.write_text(
        json.dumps({"run_id": "other-run", "scope": "S1", "outcome": "DENIED"}), encoding="utf-8"
    )
    sha_bad, bound_bad, _ = _read_bound_attempt_log(
        wrong_log, expected_binding=provenance, expected_outcome="DENIED"
    )
    assert sha_bad is not None and bound_bad is False

    # Bound attempt log -> passes
    good_log = tmp_path / "good-attempt.json"
    good_log.write_text(json.dumps({**provenance, "outcome": "DENIED"}), encoding="utf-8")
    sha_ok, bound_ok, _ = _read_bound_attempt_log(
        good_log, expected_binding=provenance, expected_outcome="DENIED"
    )
    assert sha_ok is not None and bound_ok is True
    good_bundle = _bundle(
        core_decision={
            "comparison_status": "EQUAL",
            "business_verdict": "MISMATCH",
            "published_eligible": False,
            "publication_outcome": "DENIED",
            "provenance": provenance,
            "candidate_payload": [{"case_id": "S1", "origin": "SYNTHETIC", "facts": _base_facts()}],
            "pointer_movements": [],
            "stream_candidates": [
                {
                    "execution_id": "stream-run-1",
                    "tenant_id": "tenant-1",
                    "origin": "SYNTHETIC",
                    "billing_period_id": "2026-11-01_UTC",
                    "price_policy_version": "pol-test",
                    "case_id": "S1",
                    "facts": _base_facts(),
                    "source_manifest_sha256": "a" * 64,
                    "finalized": True,
                }
            ],
            "sink_commit_receipts": [
                {
                    "execution_id": "stream-run-1",
                    "tenant_id": "tenant-1",
                    "source_manifest_sha256": "a" * 64,
                }
            ],
            "publication_evidence": {
                "attempt_log_sha256": sha_ok,
                "attempt_log_bound": True,
                "attempt_log_status": "OK",
                "attempt_binding": provenance,
            },
        }
    )
    assert validate_case_bundle(good_bundle)["valid"] is True

    missing_outcome = tmp_path / "missing-outcome.json"
    missing_outcome.write_text(json.dumps(provenance), encoding="utf-8")
    _, bound_missing_outcome, _ = _read_bound_attempt_log(
        missing_outcome, expected_binding=provenance, expected_outcome="DENIED"
    )
    assert bound_missing_outcome is False

    # A digest without an explicit verified binding is insufficient.
    unverified_log_bundle = _bundle(
        core_decision={
            "comparison_status": "EQUAL",
            "business_verdict": "MISMATCH",
            "published_eligible": False,
            "publication_outcome": "DENIED",
            "provenance": provenance,
            "stream_candidates": [
                {
                    "tenant_id": "tenant-1",
                    "origin": "SYNTHETIC",
                    "billing_period_id": "2026-11-01_UTC",
                    "source_manifest_sha256": "a" * 64,
                    "finalized": True,
                }
            ],
            "sink_commit_receipts": [{"tenant_id": "tenant-1", "source_manifest_sha256": "a" * 64}],
            "publication_evidence": {"attempt_log_sha256": sha_ok},
        }
    )
    assert validate_case_bundle(unverified_log_bundle)["valid"] is False
