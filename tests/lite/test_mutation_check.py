"""Mutation check: break engine rules one at a time in a temporary copy."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

MUTATIONS: list[tuple[str, str, list[tuple[str, str]], str]] = [
    (
        "verdict-precedence-incomplete",
        "products/lite/engine.py",
        [
            (
                '        if gap_roles:\n            verdict = "INCOMPLETE"',
                '        if False:\n            verdict = "INCOMPLETE"',
            )
        ],
        "tests/lite/test_decision_table.py::test_verdict_precedence_all_pairs",
    ),
    (
        "timeout-count",
        "products/lite/engine.py",
        [("unlinked_timeouts += 1", "unlinked_timeouts += 0")],
        "tests/lite/test_decision_table.py::test_row_unlinked_unknown_outcome_and_normalized_failure",
    ),
    (
        "round-half-even",
        "products/lite/report.py",
        [
            (
                "from decimal import ROUND_HALF_EVEN, Decimal, Inexact, localcontext",
                "from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal, Inexact, localcontext",
            ),
            ("rounding=ROUND_HALF_EVEN", "rounding=ROUND_HALF_UP"),
        ],
        "tests/lite/test_decision_table.py::test_money_rounds_half_even_once_on_total",
    ),
    (
        "app-duplicate-conflict",
        "products/lite/_engine_steps.py",
        [
            (
                "    if bad:\n        event = str(bad[0][0])",
                "    if False:\n        event = str(bad[0][0])",
            )
        ],
        "tests/lite/test_decision_table.py::test_app_duplicate_conflicting_content_and_receipt_exit_four",
    ),
    (
        "generation-metadata-conflict",
        "products/lite/_engine_steps.py",
        [("                if getter(row) != first_value:", "                if False:")],
        "tests/lite/test_decision_table.py::test_row_same_generation_differing_metadata_or_duplicate_identity_exits_four",
    ),
    (
        "period-half-open",
        "products/lite/_engine_steps.py",
        [
            (
                '"in_period": policy.period_start <= occurred < policy.period_end,',
                '"in_period": policy.period_start <= occurred <= policy.period_end,',
            )
        ],
        "tests/lite/test_decision_table.py::test_period_edges_are_half_open",
    ),
    (
        "out-of-period-link-exclusion",
        "products/lite/_engine_steps.py",
        [
            (
                '            attempt = attempts[generation["linked_attempt"]]\n            if attempt["in_period"]:',
                '            attempt = attempts[generation["linked_attempt"]]\n            if True:',
            )
        ],
        "tests/lite/test_decision_table.py::test_row_provider_linked_to_out_of_period_attempt_excluded",
    ),
    (
        "conflicting-link-no-guess",
        "products/lite/_engine_steps.py",
        [
            (
                '        if len(claim_set) > 1 or generation["conflict_merge"]:',
                '        if len(claim_set) > 99 or generation["conflict_merge"]:',
            ),
            ("        elif len(claim_set) == 1:", "        elif len(claim_set) >= 1:"),
        ],
        "tests/lite/test_decision_table.py::test_row_conflicted_generation_with_in_period_claiming_attempt",
    ),
    (
        "hint-contradiction-absent-provider",
        "products/lite/_engine_steps.py",
        [
            (
                '        if exp_gens and any(hint not in exp_gens for hint in attempt["hints"]):',
                '        if exp_gens and any(hint not in exp_gens for hint in attempt["hints"] & set(generations)):',
            )
        ],
        "tests/lite/test_fix1_regressions.py::test_k1_hint_absent_from_provider_is_contradiction",
    ),
    (
        "m1-contradiction-all-hints-miss",
        "products/lite/_engine_steps.py",
        [
            (
                '        if exp_gens and any(hint not in exp_gens for hint in attempt["hints"]):',
                '        if exp_gens and all(hint not in exp_gens for hint in attempt["hints"]):',
            )
        ],
        "tests/lite/test_fix2_regressions.py::test_m1_contradiction_is_per_hint_not_per_attempt",
    ),
    (
        "outcome-normalization",
        "products/lite/_engine_steps.py",
        [
            (
                '                row.outcome == "APP_OBSERVED_FAILURE"',
                '                row.outcome == "NEVER_NORMALIZE"',
            )
        ],
        "tests/lite/test_decision_table.py::test_row_unlinked_unknown_outcome_and_normalized_failure",
    ),
    (
        "billable-units-distinct-request",
        "products/lite/engine.py",
        [
            (
                '"SELECT COUNT(DISTINCT logical_request_id) FROM attempts "',
                '"SELECT COUNT(logical_request_id) FROM attempts "',
            )
        ],
        "tests/lite/test_worked_examples.py::test_worked_examples_match_l0_fixtures",
    ),
    (
        "unattributed-subset",
        "products/lite/engine.py",
        [
            (
                "\"AND outcome = 'PROVIDER_CONFIRMED_BILLED' AND unattributed = 1 ORDER BY generation_id\"",
                "\"AND outcome = 'PROVIDER_CONFIRMED_BILLED' ORDER BY generation_id\"",
            )
        ],
        "tests/lite/test_decision_table.py::test_row_in_period_linked_to_billed_generation_is_verified",
    ),
    (
        "invoice-difference-requires-app-coverage",
        "products/lite/engine.py",
        [
            (
                "            app_logs_covered\n            and invoice_covered",
                "            invoice_covered",
            )
        ],
        "tests/lite/test_decision_table.py::test_invoice_difference_requires_covered_app_logs",
    ),
    (
        "invoice-line-sum",
        "products/lite/_invoice_step.py",
        [
            (
                "                    if line_sum != group_rows[0].invoice_amount_dec:",
                "                    if False:",
            )
        ],
        "tests/lite/test_decision_table.py::test_invoice_period_membership_and_line_sum_rules",
    ),
    (
        "invoice-period-instant-membership",
        "products/lite/_invoice_step.py",
        [
            (
                "            if row.period_start == policy.period_start and row.period_end == policy.period_end:",
                "            if row.period_start_text == policy.period_start_text and row.period_end_text == policy.period_end_text:",
            )
        ],
        "tests/lite/test_decision_table.py::test_invoice_same_instant_different_offset_matches",
    ),
    (
        "same-generation-extra-rows",
        "products/lite/_engine_steps.py",
        [
            (
                '            "extra_rows": [r for r in rows if r is not kept],',
                '            "extra_rows": [],',
            )
        ],
        "tests/lite/test_decision_table.py::test_row_same_generation_agreeing_duplicate_merge",
    ),
    (
        "invoice-difference-equality",
        "products/lite/engine.py",
        [
            (
                "            and Decimal(invoice_amount) != Decimal(customer_charge)",
                "            and Decimal(invoice_amount) == Decimal(customer_charge)",
            )
        ],
        "tests/lite/test_decision_table.py::test_row_in_period_linked_to_billed_generation_is_verified",
    ),
]


def _make_copy(target: Path) -> None:
    shutil.copytree(
        ROOT / "products" / "lite",
        target / "products" / "lite",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    schema_dir = target / "contracts" / "jsonschema"
    schema_dir.mkdir(parents=True)
    shutil.copy2(
        ROOT / "contracts" / "jsonschema" / "lite_audit_report.v1.schema.json",
        schema_dir / "lite_audit_report.v1.schema.json",
    )
    shutil.copytree(
        ROOT / "tests" / "lite",
        target / "tests" / "lite",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    for relative in (
        Path("tests/fixtures/lite/worked"),
        Path("tests/fixtures/contracts/lite_audit_report"),
    ):
        shutil.copytree(ROOT / relative, target / relative)
    (target / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\naddopts = "-p no:cacheprovider"\npythonpath = ["."]\n',
        encoding="utf-8",
    )


def _run_test(target: Path, node: str) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, "-B", "-m", "pytest", node, "-q", "--no-header"],
        cwd=str(target),
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def test_at_least_ten_engine_mutations_are_killed(tmp_path: Path) -> None:
    assert len(MUTATIONS) >= 10
    control = tmp_path / "control"
    _make_copy(control)
    control_result = _run_test(
        control, "tests/lite/test_decision_table.py::test_verdict_precedence_all_pairs"
    )
    assert control_result.returncode == 0, control_result.stdout + control_result.stderr
    killed: list[str] = []
    for index, (name, relative, replacements, node) in enumerate(MUTATIONS):
        target = tmp_path / f"mutation_{index}"
        _make_copy(target)
        source = target / relative
        text = source.read_text(encoding="utf-8")
        for old, new in replacements:
            assert old in text, f"mutation {name}: target text not found"
            text = text.replace(old, new, 1)
        source.write_text(text, encoding="utf-8")
        result = _run_test(target, node)
        assert result.returncode == 1, (
            f"mutation {name} was not killed (exit {result.returncode}): "
            f"{result.stdout}\n{result.stderr}"
        )
        killed.append(name)
    assert len(killed) == len(MUTATIONS)
