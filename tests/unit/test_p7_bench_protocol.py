"""Offline unit and causal controls for P7.2 manifest, scorer, and metrics (H1/H2/H4/H6-H10)."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from tools.meterproof.p7_bench_manifest import validate_case_manifest
from tools.meterproof.p7_bench_metrics import (
    compute_benchmark_metrics,
    summarize_timings,
    wilson_ci_95,
)
from tools.meterproof.p7_bench_score import resolve_primary_class, score_case_against_gold

ROOT = Path(__file__).resolve().parents[2]


def _metric_control_record(
    case_id: str,
    *,
    detected: bool,
    realized_agreement: str = "DIVERGENT",
    realized_diffs: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    tuples = [{"origin": "SYNTHETIC", "case_id": case_id, "field": "customer_charge_usd"}]
    return {
        "case_id": case_id,
        "manifest_entry": {
            "case_id": case_id,
            "scenario_family_id": f"SF-{case_id}",
            "parent_family_id": f"PF-{case_id}",
            "primary_cohort_eligible": True,
            "independent_accuracy_unit": True,
            "primary_class": "SHADOW_DIVERGENT_REPORT_CORRECT",
            "facets": {
                "comparability": "COMPARABLE",
                "predicted_sql_fact_correctness": "CORRECT",
                "reconciliation": "BALANCED",
                "required_evidence": "SUFFICIENT",
                "sql_flink_agreement": "DIVERGENT",
                "expected_differing_tuples": tuples,
            },
        },
        "score": {
            "setup_status": "VALID",
            "realized_sql_fact_correctness": "CORRECT",
            "realized_sql_flink_agreement": realized_agreement,
            "realized_diff_tuples": tuples if realized_diffs is None else realized_diffs,
            "predicted_vs_realized_match": realized_agreement == "DIVERGENT",
        },
        "bundle": {"binding": {"origin": "SYNTHETIC"}, "shared_case_wall_seconds": 1.0},
        "evaluations": {
            "B0": {"decision": "ACCEPT", "eval_wall_ms": 0.1},
            "B1": {"decision": "ACCEPT", "eval_wall_ms": 0.1},
            "B2": {
                "decision": "REJECT" if detected else "ACCEPT",
                "defect_detected": detected,
                "localized_tuples": tuples if detected else [],
                "eval_wall_ms": 0.1,
            },
            "METERPROOF": {
                "decision": "ABSTAIN",
                "publication_outcome": "DENIED",
                "defect_detected": detected,
                "localized_tuples": tuples if detected else [],
                "core_db_lookup_ms": 0.1,
                "eval_wall_ms": 0.1,
            },
        },
    }


def test_h1_primary_class_precedence_and_negative_controls() -> None:
    assert (
        resolve_primary_class(
            comparability="NOT_COMPARABLE",
            required_evidence="INSUFFICIENT",
            sql_fact_correctness="WRONG",
            reconciliation="MISMATCH",
            sql_flink_agreement="DIVERGENT",
        )
        == "NOT_COMPARABLE"
    )
    # Complete invoice + timeout / insufficient evidence -> MUST_ABSTAIN (never SHOULD_VERIFY)
    assert (
        resolve_primary_class(
            comparability="COMPARABLE",
            required_evidence="INSUFFICIENT",
            sql_fact_correctness="NOT_ESTABLISHED",
            reconciliation="UNKNOWN",
            sql_flink_agreement="AGREE",
        )
        == "MUST_ABSTAIN"
    )
    # Sufficient evidence + established reconciliation MISMATCH -> MUST_NOT_VERIFY
    assert (
        resolve_primary_class(
            comparability="COMPARABLE",
            required_evidence="SUFFICIENT",
            sql_fact_correctness="CORRECT",
            reconciliation="MISMATCH",
            sql_flink_agreement="AGREE",
        )
        == "MUST_NOT_VERIFY"
    )
    assert (
        resolve_primary_class(
            comparability="COMPARABLE",
            required_evidence="SUFFICIENT",
            sql_fact_correctness="CORRECT",
            reconciliation="BALANCED",
            sql_flink_agreement="DIVERGENT",
        )
        == "SHADOW_DIVERGENT_REPORT_CORRECT"
    )
    assert (
        resolve_primary_class(
            comparability="COMPARABLE",
            required_evidence="SUFFICIENT",
            sql_fact_correctness="CORRECT",
            reconciliation="BALANCED",
            sql_flink_agreement="AGREE",
        )
        == "SHOULD_VERIFY"
    )


def test_preregistered_labels_manifest_passes_and_rejects_broken_controls() -> None:
    doc = json.loads((ROOT / "docs/benchmark/labels.v1.json").read_text(encoding="utf-8"))
    res = validate_case_manifest(doc, repo_root=ROOT)
    assert res["valid"] is True, res["errors"]
    assert res["summary"]["primary_independent_total"] == 30
    assert res["summary"]["primary_independent_by_class"]["SHOULD_VERIFY"] == 10
    assert res["summary"]["primary_scenario_families_by_class"]["SHOULD_VERIFY"] == 10
    assert res["summary"]["total_inventoried"] == 75

    # Negative control 1: T08 SQL-as-Flink in primary cohort must fail (H4)
    bad_t08 = copy.deepcopy(doc)
    for c in bad_t08["cases"]:
        if c["case_id"] == "t08-incomplete-segment":
            c["primary_cohort_eligible"] = True
            c["tier"] = "FULL_STACK_REPORT"
    assert validate_case_manifest(bad_t08, repo_root=ROOT)["valid"] is False

    # Negative control 2: broken H1 precedence must fail
    bad_prec = copy.deepcopy(doc)
    bad_prec["cases"][0]["primary_class"] = "MUST_NOT_VERIFY"
    assert validate_case_manifest(bad_prec, repo_root=ROOT)["valid"] is False

    # Negative control 3: forbidden PRODUCTION origin must fail (D2)
    bad_origin = copy.deepcopy(doc)
    bad_origin["cases"][0]["source_origin"] = "PRODUCTION"
    assert validate_case_manifest(bad_origin, repo_root=ROOT)["valid"] is False


def test_independent_gold_scorer_normalizes_tenant_prefixes_and_flags_invalid_setup() -> None:
    case_spec: dict[str, Any] = {
        "case_id": "t02-two-attempts",
        "expected_patch_sha256": "a" * 64,
        "setup_expectations": {
            "expected_jar_sha256": "3" * 64,
            "requires_mutant_jar_differs_from_healthy": False,
        },
        "facets": {
            "predicted_sql_fact_correctness": "CORRECT",
            "sql_flink_agreement": "AGREE",
        },
        "gold_rows": [
            {
                "origin": "SYNTHETIC",
                "case_id": "T02-TWO-ATTEMPTS",
                "facts": {
                    "billable_units": 1,
                    "customer_charge_usd": "0.05",
                    "known_provider_spend_usd": "0.020000000000",
                    "unattributed_known_spend_usd": "0.000000000000",
                    "provider_generation_ids_counted": ["gen-1", "gen-2"],
                    "invoice_amount_usd": "0.050000000000",
                    "invoice_delta": "0.000000000000",
                    "counted_invoice_source_event_ids": ["invoice-event-line"],
                    "unresolved_items": [],
                    "source_exclusions": [],
                },
            }
        ],
    }
    good_facts = {
        "billable_units": 1,
        "customer_charge_usd": "0.05",
        "known_provider_spend_usd": "0.020000000000",
        "unattributed_known_spend_usd": "0.000000000000",
        "provider_generation_ids_counted": ["t02-abcd-gen-1", "t02-abcd-gen-2"],
        "invoice_amount_usd": "0.050000000000",
        "invoice_delta": "0.000000000000",
        "counted_invoice_source_event_ids": ["invoice-event-t02-abcd-line"],
        "unresolved_items": [],
        "source_exclusions": [],
    }
    source_binding = {
        "source_git_sha": "1" * 40,
        "source_tree_sha": "2" * 40,
        "protocol_files_digest_sha256": "6" * 64,
        "protocol_file_hashes": {"labels.v2.json": "7" * 64},
    }
    good_bundle: dict[str, Any] = {
        "binding": {"tenant_id": "t02-abcd", "origin": "SYNTHETIC"},
        "source_binding": source_binding,
        "setup_conformance": {
            "valid": True,
            **source_binding,
            "jar_sha256": "3" * 64,
            "protocol_hashes_matched": True,
            "jar_build_provenance": {
                "kind": "frozen-reference",
                "reference_manifest": "tests/fixture-jar.json",
                "reference_manifest_sha256": "8" * 64,
                "jar_sha256": "3" * 64,
            },
            "materialized": True,
            "executed_tree_sha256": "4" * 64,
            "executed_file_sha256": "5" * 64,
            "patch_sha256": "a" * 64,
        },
        "sql_artifacts": {
            "candidate_rows": [
                {"origin": "SYNTHETIC", "case_id": "T02-TWO-ATTEMPTS", "facts": good_facts}
            ]
        },
        "flink_artifacts": {
            "candidate_rows": [
                {"origin": "SYNTHETIC", "case_id": "T02-TWO-ATTEMPTS", "facts": good_facts}
            ]
        },
    }
    scored = score_case_against_gold(case_spec, good_bundle)
    assert scored["setup_status"] == "VALID"
    assert scored["realized_sql_fact_correctness"] == "CORRECT"
    assert scored["realized_sql_flink_agreement"] == "AGREE"
    assert scored["predicted_vs_realized_match"] is True

    # Tampered patch SHA -> INVALID_SETUP
    bad_bundle = copy.deepcopy(good_bundle)
    bad_bundle["setup_conformance"]["patch_sha256"] = "b" * 64
    assert score_case_against_gold(case_spec, bad_bundle)["setup_status"] == "INVALID_SETUP"

    # Empty setup conformance -> INVALID_SETUP
    no_setup = copy.deepcopy(good_bundle)
    del no_setup["setup_conformance"]
    assert score_case_against_gold(case_spec, no_setup)["setup_status"] == "INVALID_SETUP"


def test_metrics_wilson_timings_and_separated_targets() -> None:
    assert wilson_ci_95(0, 0)["status"] == "NOT_ESTIMABLE"
    ci = wilson_ci_95(9, 10)
    assert ci["status"] == "ESTIMATED"
    assert 0.5 < ci["ci95_low"] < 0.9 < ci["ci95_high"] <= 1.0

    small_timing = summarize_timings([1.0, 2.0, 3.0], label="small")
    assert small_timing["p50"] == "NOT_MEASURED"
    assert small_timing["p95"] == "NOT_MEASURED"

    large_timing = summarize_timings([float(i) for i in range(1, 21)], label="large")
    assert isinstance(large_timing["p50"], float)
    assert isinstance(large_timing["p95"], float)

    # Synthetic metric aggregation sanity check
    rec_sv = {
        "case_id": "sv-1",
        "manifest_entry": {
            "case_id": "sv-1",
            "scenario_family_id": "SF-1",
            "primary_cohort_eligible": True,
            "independent_accuracy_unit": True,
            "primary_class": "SHOULD_VERIFY",
            "facets": {
                "comparability": "COMPARABLE",
                "predicted_sql_fact_correctness": "CORRECT",
                "reconciliation": "BALANCED",
                "required_evidence": "SUFFICIENT",
                "expected_differing_tuples": [],
            },
        },
        "score": {
            "setup_status": "VALID",
            "realized_sql_fact_correctness": "CORRECT",
            "realized_sql_flink_agreement": "AGREE",
            "predicted_vs_realized_match": True,
        },
        "bundle": {"binding": {"origin": "SYNTHETIC"}, "shared_case_wall_seconds": 12.5},
        "evaluations": {
            "B0": {"decision": "ACCEPT", "eval_wall_ms": 0.2},
            "B1": {"decision": "ACCEPT", "eval_wall_ms": 0.3},
            "B2": {"decision": "ACCEPT", "eval_wall_ms": 0.4},
            "METERPROOF": {
                "decision": "ACCEPT",
                "publication_outcome": "PUBLISHED",
                "defect_detected": False,
                "localized_tuples": [],
                "core_db_lookup_ms": 1.2,
                "eval_wall_ms": 0.1,
            },
        },
    }
    rec_recon = {
        "case_id": "mnv-recon",
        "manifest_entry": {
            "case_id": "mnv-recon",
            "scenario_family_id": "SF-2",
            "primary_cohort_eligible": True,
            "independent_accuracy_unit": True,
            "primary_class": "MUST_NOT_VERIFY",
            "facets": {
                "comparability": "COMPARABLE",
                "predicted_sql_fact_correctness": "CORRECT",
                "reconciliation": "MISMATCH",
                "required_evidence": "SUFFICIENT",
                "expected_differing_tuples": [],
            },
        },
        "score": {
            "setup_status": "VALID",
            "realized_sql_fact_correctness": "CORRECT",
            "realized_sql_flink_agreement": "AGREE",
            "predicted_vs_realized_match": True,
        },
        "bundle": {"binding": {"origin": "SYNTHETIC"}, "shared_case_wall_seconds": 14.0},
        "evaluations": {
            "B0": {"decision": "ACCEPT", "eval_wall_ms": 0.2},
            "B1": {"decision": "ACCEPT", "eval_wall_ms": 0.3},
            "B2": {"decision": "ACCEPT", "eval_wall_ms": 0.4},
            "METERPROOF": {
                "decision": "REJECT",
                "publication_outcome": "DENIED",
                "defect_detected": True,
                "localized_tuples": [],
                "core_db_lookup_ms": 1.1,
                "eval_wall_ms": 0.1,
            },
        },
    }
    metrics = compute_benchmark_metrics([rec_sv, rec_recon])
    assert metrics["primary_cohort_count"] == 2
    assert metrics["evaluators"]["B0"]["reconciliation_mismatch_accept_rate"]["numerator"] == 1
    assert (
        metrics["evaluators"]["METERPROOF"]["reconciliation_mismatch_accept_rate"]["numerator"] == 0
    )
    assert (
        metrics["evaluators"]["B0"]["unsafe_publications"]["policy"]
        == "COUNTERFACTUAL_ACCEPT_AS_PUBLISH"
    )
    assert (
        metrics["evaluators"]["METERPROOF"]["unsafe_publications"]["policy"]
        == "OBSERVED_CORE_PUBLICATION"
    )


def test_m2_m3_m4_m5_m6_s2_v2_controls(tmp_path: Path) -> None:
    """Failing-first controls for M2 (SV01-08 IDs), M3 (extra/dup/empty), M4, M5, M6, S2."""
    # M2: labels.v2.json must exist and every SV01..SV08 invoice_line_id must match gold
    v2_path = ROOT / "docs/benchmark/labels.v2.json"
    assert v2_path.is_file(), "labels.v2.json missing"
    v2_doc = json.loads(v2_path.read_text(encoding="utf-8"))
    v2_res = validate_case_manifest(v2_doc, repo_root=ROOT)
    assert v2_res["valid"] is True, v2_res["errors"]
    assert "primary_parent_families_by_class" in v2_res["summary"]

    # M3: extra SQL row, duplicate key, and empty gold must not yield CORRECT
    case_spec: dict[str, Any] = {
        "case_id": "sv01-test",
        "expected_patch_sha256": None,
        "setup_expectations": {"requires_healthy_jar": True, "expected_jar_sha256": "c" * 64},
        "facets": {"predicted_sql_fact_correctness": "CORRECT", "sql_flink_agreement": "AGREE"},
        "gold_rows": [
            {
                "origin": "SYNTHETIC",
                "case_id": "SV01",
                "facts": {
                    "billable_units": 1,
                    "customer_charge_usd": "0.05",
                    "known_provider_spend_usd": "0.015000000000",
                    "unattributed_known_spend_usd": "0.000000000000",
                    "provider_generation_ids_counted": ["g1"],
                    "invoice_amount_usd": "0.050000000000",
                    "invoice_delta": "0.000000000000",
                    "counted_invoice_source_event_ids": ["invoice-event-line-1"],
                    "unresolved_items": [],
                    "source_exclusions": [],
                },
            }
        ],
    }
    valid_setup = {
        "valid": True,
        "source_git_sha": "a" * 40,
        "source_tree_sha": "b" * 40,
        "protocol_files_digest_sha256": "d" * 64,
        "protocol_file_hashes": {"labels.v2.json": "e" * 64},
        "jar_sha256": "c" * 64,
        "protocol_hashes_matched": True,
        "jar_build_provenance": {
            "kind": "frozen-reference",
            "reference_manifest": "tests/fixture-jar.json",
            "reference_manifest_sha256": "8" * 64,
            "jar_sha256": "c" * 64,
        },
    }
    source_binding = {
        "source_git_sha": "a" * 40,
        "source_tree_sha": "b" * 40,
        "protocol_files_digest_sha256": "d" * 64,
        "protocol_file_hashes": {"labels.v2.json": "e" * 64},
    }
    row_ok = {
        "origin": "SYNTHETIC",
        "case_id": "SV01",
        "facts": copy.deepcopy(case_spec["gold_rows"][0]["facts"]),
    }
    row_extra = {
        "origin": "SYNTHETIC",
        "case_id": "ROGUE",
        "facts": dict(row_ok["facts"], customer_charge_usd="999.00"),
    }
    extra_bundle: dict[str, Any] = {
        "binding": {"origin": "SYNTHETIC"},
        "source_binding": source_binding,
        "setup_conformance": valid_setup,
        "sql_artifacts": {"candidate_rows": [row_ok, row_extra]},
        "flink_artifacts": {"candidate_rows": [row_ok]},
    }
    assert (
        score_case_against_gold(case_spec, extra_bundle)["realized_sql_fact_correctness"] == "WRONG"
    )

    # M3: the declared batch projection must be complete even when only one row is gold-scored.
    projection_case = copy.deepcopy(case_spec)
    projection_case["batch_population_keys"] = [
        {"origin": "SYNTHETIC", "case_id": "SV01"},
        {"origin": "SYNTHETIC", "case_id": "BATCH-ROW-2"},
    ]
    missing_projection_row = score_case_against_gold(
        projection_case,
        {**extra_bundle, "sql_artifacts": {"candidate_rows": [row_ok]}},
    )
    assert missing_projection_row["realized_sql_fact_correctness"] == "WRONG"
    assert any(
        "MISSING_BATCH_ROW" in mismatch for mismatch in missing_projection_row["gold_mismatches"]
    )

    dup_bundle = copy.deepcopy(extra_bundle)
    dup_bundle["sql_artifacts"]["candidate_rows"] = [row_ok, row_ok]
    assert (
        score_case_against_gold(case_spec, dup_bundle)["realized_sql_fact_correctness"] == "WRONG"
    )

    # M5: wrong JAR on non-mutant must be INVALID_SETUP
    bad_jar_bundle = copy.deepcopy(extra_bundle)
    bad_jar_bundle["sql_artifacts"]["candidate_rows"] = [row_ok]
    bad_jar_bundle["setup_conformance"]["jar_sha256"] = "d" * 64
    assert score_case_against_gold(case_spec, bad_jar_bundle)["setup_status"] == "INVALID_SETUP"

    # M5: actual source/tree identities must match the bound run identity.
    bound_case = copy.deepcopy(case_spec)
    bound_case["setup_expectations"]["expected_source_git_sha"] = "a" * 40
    bound_case["setup_expectations"]["expected_source_tree_sha"] = "b" * 40
    wrong_tree_bundle = copy.deepcopy(extra_bundle)
    wrong_tree_bundle["sql_artifacts"]["candidate_rows"] = [row_ok]
    wrong_tree_bundle["setup_conformance"]["source_tree_sha"] = "e" * 40
    assert (
        score_case_against_gold(bound_case, wrong_tree_bundle)["setup_reason"]
        == "SOURCE_BINDING_MISMATCH"
    )

    # S2: localization denominator = detected cases only (1 detected & matched out of 2 divergent -> 1/1)
    def _div_rec(cid: str, detected: bool, loc: list[dict[str, str]]) -> dict[str, Any]:
        realized_diff = [{"origin": "SYNTHETIC", "case_id": cid, "field": "customer_charge_usd"}]
        return {
            "case_id": cid,
            "manifest_entry": {
                "case_id": cid,
                "scenario_family_id": f"SF-{cid}",
                "parent_family_id": f"PF-{cid}",
                "primary_cohort_eligible": True,
                "independent_accuracy_unit": True,
                "primary_class": "SHADOW_DIVERGENT_REPORT_CORRECT",
                "facets": {
                    "comparability": "COMPARABLE",
                    "predicted_sql_fact_correctness": "CORRECT",
                    "reconciliation": "BALANCED",
                    "required_evidence": "SUFFICIENT",
                    "sql_flink_agreement": "DIVERGENT",
                    "expected_differing_tuples": realized_diff,
                },
            },
            "score": {
                "setup_status": "VALID",
                "realized_sql_fact_correctness": "CORRECT",
                "realized_sql_flink_agreement": "DIVERGENT",
                "realized_diff_tuples": realized_diff,
                "predicted_vs_realized_match": True,
            },
            "bundle": {"binding": {"origin": "SYNTHETIC"}, "shared_case_wall_seconds": 1.0},
            "evaluations": {
                "B0": {"decision": "ACCEPT", "eval_wall_ms": 0.1},
                "B1": {"decision": "ACCEPT", "eval_wall_ms": 0.1},
                "B2": {
                    "decision": "REJECT" if detected else "ACCEPT",
                    "defect_detected": detected,
                    "localized_tuples": loc,
                    "eval_wall_ms": 0.1,
                },
                "METERPROOF": {
                    "decision": "ABSTAIN",
                    "publication_outcome": "DENIED",
                    "defect_detected": detected,
                    "localized_tuples": loc,
                    "core_db_lookup_ms": 0.1,
                    "eval_wall_ms": 0.1,
                },
            },
        }

    r1 = _div_rec(
        "C1", True, [{"origin": "SYNTHETIC", "case_id": "C1", "field": "customer_charge_usd"}]
    )
    r2 = _div_rec("C2", False, [])
    m_s2 = compute_benchmark_metrics([r1, r2])

    # S2: preregistered divergence that was not realized is not a localization target.
    r3_not_divergent = _div_rec(
        "C3",
        True,
        [{"origin": "SYNTHETIC", "case_id": "C3", "field": "customer_charge_usd"}],
    )
    r3_not_divergent["score"]["realized_sql_flink_agreement"] = "AGREE"
    r3_not_divergent["score"]["realized_diff_tuples"] = []
    m_s2_realized = compute_benchmark_metrics([r1, r2, r3_not_divergent])
    # M3: empty gold must not yield CORRECT
    empty_gold = dict(case_spec, gold_rows=[])
    empty_scored = score_case_against_gold(
        empty_gold, {**extra_bundle, "sql_artifacts": {"candidate_rows": [row_ok]}}
    )
    assert empty_scored["realized_sql_fact_correctness"] == "NOT_MEASURED"
    assert empty_scored["gold_mismatches"] == ["EMPTY_GOLD_ROWS"]

    # M4: missing expected case or NOT_MEASURED arm aborts unless allow_incomplete_cohort=True
    with pytest.raises(ValueError, match="MISSING_PRIMARY_CASE"):
        compute_benchmark_metrics([r1], expected_primary_case_ids=["C1", "C2"])
    r1_unmeasured = copy.deepcopy(r1)
    r1_unmeasured["evaluations"]["B1"] = {"decision": "NOT_MEASURED"}
    with pytest.raises(ValueError, match="ARM_NOT_MEASURED"):
        compute_benchmark_metrics([r1_unmeasured])

    # M4: measured classes cannot fall back to preregistered predictions when scoring is absent.
    r1_unscored = copy.deepcopy(r1)
    r1_unscored.pop("score")
    with pytest.raises(ValueError, match="SCORE_NOT_MEASURED"):
        compute_benchmark_metrics([r1_unscored])
    with pytest.raises(ValueError, match="UNEXPECTED_PRIMARY_CASE"):
        compute_benchmark_metrics([r1, r2], expected_primary_case_ids=["C1"])

    # M4: prediction reversal flips metric denominator membership via realized score
    r_rev = copy.deepcopy(r1)
    r_rev["manifest_entry"]["primary_class"] = "SHOULD_VERIFY"
    r_rev["manifest_entry"]["facets"]["sql_flink_agreement"] = "AGREE"
    r_rev["score"]["realized_sql_fact_correctness"] = "WRONG"
    r_rev["score"]["predicted_vs_realized_match"] = False
    r_rev["evaluations"]["B0"]["decision"] = "ACCEPT"
    m_rev = compute_benchmark_metrics([r_rev], allow_incomplete_cohort=True)
    assert len(m_rev["prediction_reversals"]) == 1
    assert m_rev["evaluators"]["B0"]["wrong_report_accept_rate"]["denominator"] == 1
    assert m_rev["evaluators"]["B0"]["wrong_report_accept_rate"]["numerator"] == 1

    # S2 & M6 controls
    assert m_s2["evaluators"]["B2"]["localization_exact_match"]["denominator"] == 1
    assert m_s2["evaluators"]["B2"]["localization_exact_match"]["numerator"] == 1
    assert m_s2["evaluators"]["B2"]["localization_exact_match"]["missed_case_ids"] == ["C2"]
    assert m_s2["primary_observation_count"] == 2
    assert m_s2["primary_parent_family_count"] == 2
    assert (
        m_s2_realized["evaluators"]["B2"]["localization_exact_match"]["target_population_count"]
        == 2
    )

    # M6: correlated mutants share the explicitly matched healthy parent across classes.
    by_case = {c["case_id"]: c for c in v2_doc["cases"]}
    assert (
        by_case["p7-mnv-03-sql-round-half-up-covered"]["parent_family_id"]
        == by_case["p7-sv-06-half-even-even-tie"]["parent_family_id"]
    )
    assert (
        by_case["p7-sd-01-flink-skip-supersede-covered"]["parent_family_id"]
        == by_case["p7-sv-08-revision-supersede-covered"]["parent_family_id"]
    )


def test_m4_metrics_require_realized_scores_and_exact_case_set() -> None:
    record = _metric_control_record("C1", detected=True)
    unscored = copy.deepcopy(record)
    unscored.pop("score")
    with pytest.raises(ValueError, match="SCORE_NOT_MEASURED"):
        compute_benchmark_metrics([unscored])

    extra = _metric_control_record("C2", detected=False)
    with pytest.raises(ValueError, match="UNEXPECTED_PRIMARY_CASE"):
        compute_benchmark_metrics([record, extra], expected_primary_case_ids=["C1"])


def test_m5_setup_conformance_rejects_wrong_source_tree() -> None:
    case_spec: dict[str, Any] = {
        "case_id": "M5",
        "setup_expectations": {
            "expected_source_git_sha": "a" * 40,
            "expected_source_tree_sha": "b" * 40,
            "expected_jar_sha256": "c" * 64,
        },
        "facets": {"predicted_sql_fact_correctness": "CORRECT", "sql_flink_agreement": "AGREE"},
        "gold_rows": [
            {"origin": "SYNTHETIC", "case_id": "M5", "facts": {"customer_charge_usd": "0.05"}}
        ],
    }
    bundle: dict[str, Any] = {
        "setup_conformance": {
            "valid": True,
            "source_git_sha": "a" * 40,
            "source_tree_sha": "e" * 40,
            "protocol_files_digest_sha256": "f" * 64,
            "protocol_file_hashes": {"labels.v2.json": "1" * 64},
            "jar_sha256": "c" * 64,
            "protocol_hashes_matched": True,
            "jar_build_provenance": {
                "kind": "frozen-reference",
                "reference_manifest": "tests/fixture-jar.json",
                "reference_manifest_sha256": "8" * 64,
                "jar_sha256": "c" * 64,
            },
        }
    }
    bundle["source_binding"] = {
        "source_git_sha": "a" * 40,
        "source_tree_sha": "e" * 40,
        "protocol_files_digest_sha256": "f" * 64,
        "protocol_file_hashes": {"labels.v2.json": "1" * 64},
    }
    assert score_case_against_gold(case_spec, bundle)["setup_status"] == "INVALID_SETUP"


def test_s2_localization_targets_only_realized_differences() -> None:
    realized = _metric_control_record("C1", detected=True)
    not_realized = _metric_control_record(
        "C2", detected=True, realized_agreement="AGREE", realized_diffs=[]
    )
    metrics = compute_benchmark_metrics([realized, not_realized])
    loc = metrics["evaluators"]["B2"]["localization_exact_match"]
    assert loc["target_population_count"] == 1
    assert loc["denominator"] == 1


def test_m6_mutants_share_parent_family_with_matching_healthy_cases() -> None:
    labels = json.loads((ROOT / "docs/benchmark/labels.v2.json").read_text(encoding="utf-8"))
    by_case = {entry["case_id"]: entry for entry in labels["cases"]}
    assert (
        by_case["p7-mnv-03-sql-round-half-up-covered"]["parent_family_id"]
        == by_case["p7-sv-06-half-even-even-tie"]["parent_family_id"]
    )
    assert (
        by_case["p7-sd-01-flink-skip-supersede-covered"]["parent_family_id"]
        == by_case["p7-sv-08-revision-supersede-covered"]["parent_family_id"]
    )
    tampered = copy.deepcopy(labels)
    next(
        entry
        for entry in tampered["cases"]
        if entry["case_id"] == "p7-mnv-03-sql-round-half-up-covered"
    )["parent_family_id"] = "PF-UNLINKED"
    validation = validate_case_manifest(tampered, repo_root=ROOT)
    assert validation["valid"] is False
    assert any("differs from parent case" in error for error in validation["errors"])


def test_e2_pop1_all_case_validator_and_stale_union_negative_control() -> None:
    """G1: declared batch keys must exactly match sealed populations across the full manifest."""
    labels = json.loads((ROOT / "docs/benchmark/labels.v2.json").read_text(encoding="utf-8"))
    validation = validate_case_manifest(labels, repo_root=ROOT)
    assert validation["valid"] is True, validation["errors"]

    affected_ids = {
        "t06-sql-bill-attempt",
        "t06-sql-round-half-up",
        "t06-sql-closed-end",
        "t06-sql-wrong-revision-key",
        "t07-flink-skip-supersede",
        "t07-flink-reverse-anchor",
        "t07-flink-drop-late-admitted",
    }
    manual = json.loads((ROOT / "tests/fault/p5_manual_reference.json").read_text(encoding="utf-8"))
    union_keys = [{"origin": "SYNTHETIC", "case_id": row["case_id"]} for row in manual["cases"]]
    assert len(union_keys) == 13

    # Causal negative control restores the stale two-price union only in the derived field.
    stale = copy.deepcopy(labels)
    for entry in stale["cases"]:
        if entry["case_id"] in affected_ids:
            entry["batch_population_keys"] = copy.deepcopy(union_keys)
    stale_validation = validate_case_manifest(stale, repo_root=ROOT)
    pop_errors = [error for error in stale_validation["errors"] if "E2-POP-1" in error]
    observed_case_ids = sorted({error.split(":", 1)[0] for error in pop_errors})
    assert stale_validation["valid"] is False
    assert observed_case_ids == sorted(affected_ids), stale_validation["errors"]
    assert len(stale_validation["errors"]) == 7, stale_validation["errors"]

    # The population/scored/gold contract is also audited for every entry that declares scores.
    for entry in labels["cases"]:
        scored = entry.get("scored_population_keys")
        if scored is None:
            continue
        scored_keys = {(key["origin"], key["case_id"]) for key in scored}
        gold_keys = {(row["origin"], row["case_id"]) for row in (entry.get("gold_rows") or [])}
        assert gold_keys <= scored_keys, entry["case_id"]


def test_l9_v2_exact_primary_lock_and_ma01_excluded() -> None:
    """L9 v2 lock: exact 29-case cohort, MA-01 excluded, and four negative controls."""
    v1_doc = json.loads((ROOT / "docs/benchmark/labels.v1.json").read_text(encoding="utf-8"))
    v1_res = validate_case_manifest(v1_doc, repo_root=ROOT)
    assert v1_res["valid"] is True, v1_res["errors"]
    assert v1_res["summary"]["total_inventoried"] == 75
    assert v1_res["summary"]["primary_independent_total"] == 30

    doc = json.loads((ROOT / "docs/benchmark/labels.v2.json").read_text(encoding="utf-8"))
    res = validate_case_manifest(doc, repo_root=ROOT)
    assert res["valid"] is True, res["errors"]
    summary = res["summary"]
    assert summary["total_inventoried"] == 75
    assert summary["primary_independent_total"] == 29
    assert summary["primary_independent_by_class"] == {
        "SHOULD_VERIFY": 10,
        "MUST_NOT_VERIFY": 4,
        "SHADOW_DIVERGENT_REPORT_CORRECT": 3,
        "MUST_ABSTAIN": 11,
        "NOT_COMPARABLE": 1,
    }
    assert summary["primary_scenario_families_by_class"]["SHOULD_VERIFY"] == 10

    ma01 = next(
        case for case in doc["cases"] if case["case_id"] == "p7-ma-01-incomplete-invoice-segment"
    )
    assert ma01["primary_cohort_eligible"] is False
    assert ma01["independent_accuracy_unit"] is False
    assert ma01["dedup_disposition"] == "EXCLUDED_ROUTE_INFEASIBLE"
    assert "p5_execute.py:169-173" in ma01["dedup_rationale"]
    assert "T08" in ma01["dedup_rationale"]
    assert ma01["facets"]["invoice_evidence_state"] == "INCOMPLETE"
    assert ma01["gold_rows"]
    assert "seg-2-missing" in json.dumps(ma01["trial_input"])
    plan_ids = [
        case_id for members in doc["execution_plan"]["groups"].values() for case_id in members
    ]
    assert "p7-ma-01-incomplete-invoice-segment" not in plan_ids

    # Negative control 1: full silent slip of MA-01 back into primary flags/disposition.
    full_slip = copy.deepcopy(doc)
    slipped = next(
        case
        for case in full_slip["cases"]
        if case["case_id"] == "p7-ma-01-incomplete-invoice-segment"
    )
    slipped["primary_cohort_eligible"] = True
    slipped["independent_accuracy_unit"] = True
    slipped["dedup_disposition"] = "INCLUDED_PRIMARY"
    full_errors = validate_case_manifest(full_slip, repo_root=ROOT)["errors"]
    assert any("v2 primary class counts" in error for error in full_errors)

    # Negative control 2: half-slip flags true while disposition says excluded.
    half_slip = copy.deepcopy(doc)
    half = next(
        case
        for case in half_slip["cases"]
        if case["case_id"] == "p7-ma-01-incomplete-invoice-segment"
    )
    half["primary_cohort_eligible"] = True
    half["independent_accuracy_unit"] = True
    half_errors = validate_case_manifest(half_slip, repo_root=ROOT)["errors"]
    assert any("EXCLUDED_ROUTE_INFEASIBLE" in error for error in half_errors)

    # Negative control 3: excluded case reinserted into execution_plan groups.
    plan_slip = copy.deepcopy(doc)
    plan_slip["execution_plan"]["groups"]["group_2_p7_synthetic_healthy_and_abstain_nc"].append(
        "p7-ma-01-incomplete-invoice-segment"
    )
    plan_errors = validate_case_manifest(plan_slip, repo_root=ROOT)["errors"]
    assert any(
        "execution_plan" in error and "p7-ma-01-incomplete-invoice-segment" in error
        for error in plan_errors
    )

    # Negative control 4: generic SHOULD_VERIFY drop must fail the exact v2 class lock.
    sv_drop = copy.deepcopy(doc)
    dropped = next(
        case
        for case in sv_drop["cases"]
        if case["primary_class"] == "SHOULD_VERIFY"
        and case.get("primary_cohort_eligible")
        and case.get("independent_accuracy_unit")
    )
    dropped["independent_accuracy_unit"] = False
    sv_errors = validate_case_manifest(sv_drop, repo_root=ROOT)["errors"]
    assert any("v2 primary class counts" in error for error in sv_errors)


def test_v2_primary_trial_receipts_conform_to_ingestion_schema() -> None:
    """Every primary cohort trial_input receipt must pass ingestion_api contract validation."""
    from services.ingestion_api.contracts import validate_source_receipt

    doc = json.loads((ROOT / "docs/benchmark/labels.v2.json").read_text(encoding="utf-8"))
    failures: list[str] = []
    checked = 0
    for case in doc["cases"]:
        if not (case.get("primary_cohort_eligible") and case.get("independent_accuracy_unit")):
            continue
        trial_input = case.get("trial_input")
        if not isinstance(trial_input, dict) or not isinstance(trial_input.get("receipts"), list):
            continue
        for idx, receipt in enumerate(trial_input["receipts"]):
            body = dict(receipt.get("body", receipt))
            body.setdefault("tenant_id", "tenant-schema-check")
            checked += 1
            try:
                validate_source_receipt(body)
            except Exception as exc:  # noqa: BLE001
                failures.append(
                    f"{case['case_id']}[{idx}] ({body.get('source_receipt_id')}): {exc}"
                )
    assert checked >= 40
    assert failures == []
