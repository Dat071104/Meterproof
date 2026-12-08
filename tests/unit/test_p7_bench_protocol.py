"""Offline unit and causal controls for P7.2 manifest, scorer, and metrics (H1/H2/H4/H6-H10)."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from tools.meterproof.p7_bench_manifest import validate_case_manifest
from tools.meterproof.p7_bench_metrics import (
    compute_benchmark_metrics,
    summarize_timings,
    wilson_ci_95,
)
from tools.meterproof.p7_bench_score import resolve_primary_class, score_case_against_gold

ROOT = Path(__file__).resolve().parents[2]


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
    good_bundle: dict[str, Any] = {
        "binding": {"tenant_id": "t02-abcd", "origin": "SYNTHETIC"},
        "setup_conformance": {"valid": True, "patch_sha256": "a" * 64},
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
