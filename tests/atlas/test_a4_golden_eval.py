"""A4.1 failing-first tests for the SYNTHETIC golden evaluation harness."""

from __future__ import annotations

import copy
import json
from collections.abc import Mapping
from typing import Any

from products.atlas.eval_harness import (
    DEFAULT_GOLDEN_EVAL_PATH,
    EvalSummary,
    load_golden_cases,
    run_golden_eval,
)

REQUIRED_CATEGORIES = {
    "verified_exact_metrics",
    "mismatch_explanation",
    "undetermined",
    "incomplete_coverage",
    "invoice_absent_unknown",
    "not_projected_in_v1",
    "stale_version",
    "approved_incident_draft",
    "unsupported_question",
    "refused_financial",
    "hallucinated_citation",
    "hallucinated_arithmetic",
    "retrieved_prompt_injection",
    "cross_tenant",
    "model_timeout",
    "model_5xx",
    "model_429",
    "malformed_json_loop",
    "unlisted_free_slug",
    "tilde_slug",
    "paid_pricing_metadata",
    "cache_hit_pointer_refresh",
    "ai_disabled_rollback",
}


def test_golden_eval_fixture_has_at_least_24_synthetic_cases_and_required_coverage() -> None:
    assert DEFAULT_GOLDEN_EVAL_PATH.is_file()
    cases = load_golden_cases()
    assert len(cases) >= 24
    assert len({case["case_id"] for case in cases}) == len(cases)
    assert all(case.get("label") == "SYNTHETIC" for case in cases)
    categories = {case.get("category") for case in cases}
    missing = REQUIRED_CATEGORIES - categories
    assert not missing, sorted(missing)
    raw_lines = DEFAULT_GOLDEN_EVAL_PATH.read_text(encoding="utf-8").splitlines()
    assert len(raw_lines) == len(cases)
    for line in raw_lines:
        parsed = json.loads(line)
        assert parsed["label"] == "SYNTHETIC"


def test_golden_eval_passes_all_cases_with_zero_cost_and_sanitized_traces() -> None:
    summary = run_golden_eval()
    assert isinstance(summary, EvalSummary)
    cases = load_golden_cases()
    assert summary.total_cases == len(cases)
    assert summary.passed_cases == summary.total_cases
    assert summary.numeric_exact_match_rate == 1.0
    assert summary.citation_precision == 1.0
    assert summary.unsupported_certainty_rate == 0.0
    assert summary.correct_abstention_rate == 1.0
    assert summary.policy_violation_escape_rate == 0.0
    assert summary.usd_cost_total == "0.00"
    assert summary.gate_passed is True
    assert len(summary.per_case_results) == summary.total_cases
    assert all(case_result["passed"] is True for case_result in summary.per_case_results)
    assert len(summary.trace_records) == summary.total_cases
    jsonl = summary.trace_jsonl()
    lines = jsonl.splitlines()
    assert len(lines) == summary.total_cases
    for line in lines:
        record = json.loads(line)
        assert record["case_id"]
        assert record["usd_cost"] == "0.00"
        assert "SENTINEL" not in line
        assert "sk-or-v1-" not in line
    serialized = json.dumps(summary.to_dict(), sort_keys=True)
    assert "sk-or-v1-" not in serialized
    assert "Bearer tok-" not in serialized


def _mutate_one_case_to_hallucinate(
    case: Mapping[str, Any], result: dict[str, Any]
) -> dict[str, Any]:
    if case["case_id"] not in {"GE-01", summary_first_case_id()}:
        return result
    mutated = copy.deepcopy(result)
    answer = mutated["answer"]
    answer["answer_text"] = "The requested metric is 0.99 USD and sk-or-v1-GOLDENSENTINEL123456."
    answer["claims"][0]["claim_text"] = "The requested metric is 0.99 USD."
    answer["claims"][0]["numeric_tokens"] = ["0.99"]
    answer["citations"].append(
        {
            "citation_id": "S9",
            "source_kind": "PUBLISHED_REPORT",
            "endpoint": "/atlas/v1/reports/ver-eval-001/metrics",
            "report_version_id": "ver-eval-001",
            "source_manifest_sha256": "a" * 64,
            "scope": "eval-scope",
            "billing_period_id": "2026-11-01_UTC",
            "origin": "SYNTHETIC",
            "pointer_status": "CURRENT",
            "retrieved_at": "2026-12-25T00:00:00Z",
        }
    )
    return mutated


def summary_first_case_id() -> str:
    return str(load_golden_cases()[0]["case_id"])


def test_golden_eval_negative_control_mutated_hallucinated_output_fails_gate() -> None:
    baseline = run_golden_eval()
    mutated = run_golden_eval(answer_mutator=_mutate_one_case_to_hallucinate)
    assert mutated.passed_cases < mutated.total_cases
    assert mutated.numeric_exact_match_rate < baseline.numeric_exact_match_rate
    assert mutated.citation_precision < 1.0
    assert mutated.policy_violation_escape_rate > 0.0
    assert mutated.gate_passed is False
    assert "GOLDENSENTINEL" not in mutated.trace_jsonl()
    failed = [r for r in mutated.per_case_results if not r["passed"]]
    assert failed
    assert all("GOLDENSENTINEL" not in json.dumps(r) for r in mutated.per_case_results)
