"""Baseline evaluators B0 (dbt build), B1 (totals parity), and B2 (row-level diff).

AST boundary (D4d): this module MUST NOT import from independent_oracle,
core.publication, coverage, admission, or decision modules.
"""

from __future__ import annotations

import time
from decimal import Decimal, InvalidOperation
from typing import Any

from core.comparator.p5_diff import compare_rows

B1_FROZEN_FIELDS: tuple[str, ...] = (
    "customer_charge_usd",
    "known_provider_spend_usd",
    "unattributed_known_spend_usd",
    "invoice_amount_usd",
    "invoice_delta",
    "billable_units",
)


def _norm_loc_tuple(origin: str, case_id: str, field: str) -> dict[str, str]:
    return {"origin": origin, "case_id": case_id, "field": field}


def evaluate_b0(bundle: dict[str, Any]) -> dict[str, Any]:
    """B0: ACCEPT iff case-bound dbt build executed required models & tests with 0 failures."""
    t0 = time.perf_counter_ns()
    sql = bundle.get("sql_artifacts")
    if not isinstance(sql, dict):
        return {
            "evaluator": "B0",
            "decision": "NOT_MEASURED",
            "reason_code": "MISSING_SQL_ARTIFACTS",
            "localization_applicable": False,
            "localized_tuples": None,
            "defect_detected": False,
            "eval_wall_ms": round((time.perf_counter_ns() - t0) / 1_000_000, 4),
        }

    dbt_which = sql.get("dbt_which")
    has_manifest = bool(sql.get("manifest_present"))
    has_run_results = bool(sql.get("run_results_present"))
    req_models = set(sql.get("required_models") or [])
    exec_models = set(sql.get("executed_models") or [])
    req_tests = set(sql.get("required_tests") or [])
    exec_tests = set(sql.get("executed_tests") or [])

    if (
        dbt_which != "build"
        or not has_manifest
        or not has_run_results
        or not req_models
        or not req_tests
    ):
        return {
            "evaluator": "B0",
            "decision": "NOT_MEASURED",
            "reason_code": (
                "DBT_RUN_ONLY_NOT_BUILD" if dbt_which == "run" else "MISSING_DBT_BUILD_EVIDENCE"
            ),
            "localization_applicable": False,
            "localized_tuples": None,
            "defect_detected": False,
            "eval_wall_ms": round((time.perf_counter_ns() - t0) / 1_000_000, 4),
        }

    if not (req_models <= exec_models) or not (req_tests <= exec_tests):
        return {
            "evaluator": "B0",
            "decision": "NOT_MEASURED",
            "reason_code": "INCOMPLETE_DBT_BUILD_COVERAGE",
            "localization_applicable": False,
            "localized_tuples": None,
            "defect_detected": False,
            "eval_wall_ms": round((time.perf_counter_ns() - t0) / 1_000_000, 4),
        }

    failed_models = list(sql.get("failed_models") or [])
    failed_tests = list(sql.get("failed_or_error_or_skipped_tests") or [])
    exit_code = sql.get("dbt_exit_code")
    if exit_code == 0 and not failed_models and not failed_tests:
        decision = "ACCEPT"
        reason = "DBT_BUILD_AND_TESTS_PASSED"
        defect = False
    else:
        decision = "REJECT"
        reason = "DBT_BUILD_OR_TEST_FAILED"
        defect = True

    return {
        "evaluator": "B0",
        "decision": decision,
        "reason_code": reason,
        "localization_applicable": False,
        "localized_tuples": None,
        "defect_detected": defect,
        "eval_wall_ms": round((time.perf_counter_ns() - t0) / 1_000_000, 4),
    }


_MISSING = object()


def _group_totals(
    rows: list[dict[str, Any]], currency: str, unit: str
) -> dict[str, dict[tuple[str, str, str], dict[str, tuple[int, int, Decimal]]]]:
    """Compute B1 totals per (origin, currency, unit), keeping missing vs NULL sentinels distinct (S1)."""
    seen_keys: set[tuple[str, str]] = set()
    seen_scopes: set[tuple[str, str]] = set()
    by_origin: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        origin = str(row["origin"])
        case_id = str(row["case_id"])
        if "currency" in row and str(row["currency"]) != currency:
            raise ValueError(f"Heterogeneous B1 row currency: {row['currency']!r} != {currency!r}")
        if "unit" in row and str(row["unit"]) != unit:
            raise ValueError(f"Heterogeneous B1 row unit: {row['unit']!r} != {unit!r}")
        mscope = str(row.get("membership_scope") or case_id)
        if not mscope:
            raise ValueError("B1 candidate row is missing a membership scope")
        scope_key = (origin, mscope)
        if scope_key in seen_scopes:
            raise ValueError(f"Overlapping B1 membership scope: {scope_key!r}")
        seen_scopes.add(scope_key)
        key = (origin, case_id)
        if key in seen_keys:
            raise ValueError(f"Duplicate candidate business key in B1 population: {key}")
        seen_keys.add(key)
        by_origin.setdefault(origin, []).append(row)

    totals: dict[tuple[str, str, str], dict[str, tuple[int, int, Decimal]]] = {}
    for origin, group_rows in sorted(by_origin.items()):
        field_totals: dict[str, tuple[int, int, Decimal]] = {}
        for field in B1_FROZEN_FIELDS:
            raw_vals: list[Any] = []
            for r in group_rows:
                facts = r.get("facts")
                if not isinstance(facts, dict) or field not in facts:
                    raw_vals.append(_MISSING)
                else:
                    raw_vals.append(facts[field])
            missing_count = sum(v is _MISSING for v in raw_vals)
            null_count = sum(v is None for v in raw_vals)
            try:
                numeric_sum = sum(
                    (Decimal(str(v)) for v in raw_vals if v is not _MISSING and v is not None),
                    Decimal(0),
                )
            except (InvalidOperation, ValueError) as exc:
                raise ValueError(f"Non-numeric B1 value for {field}: {raw_vals!r}") from exc
            if not numeric_sum.is_finite():
                raise ValueError(f"Non-finite B1 value for {field}: {raw_vals!r}")
            field_totals[field] = (missing_count, null_count, numeric_sum)
        totals[(origin, currency, unit)] = field_totals
    return {"totals": totals}


def _totals_equal(
    left: dict[tuple[str, str, str], dict[str, tuple[int, int, Decimal]]],
    right: dict[tuple[str, str, str], dict[str, tuple[int, int, Decimal]]],
) -> bool:
    if set(left.keys()) != set(right.keys()):
        return False
    for group_key, lf in left.items():
        rf = right[group_key]
        for field in B1_FROZEN_FIELDS:
            if lf.get(field, (0, 0, Decimal(0))) != rf.get(field, (0, 0, Decimal(0))):
                return False
    return True


def evaluate_b1(bundle: dict[str, Any]) -> dict[str, Any]:
    """B1: ACCEPT iff SQL and Flink candidate totals equal on the 6 frozen B1 fields."""
    t0 = time.perf_counter_ns()
    sql_rows = (bundle.get("sql_artifacts") or {}).get("candidate_rows")
    flink_rows = (bundle.get("flink_artifacts") or {}).get("candidate_rows")
    if sql_rows is None or flink_rows is None:
        return {
            "evaluator": "B1",
            "decision": "NOT_MEASURED",
            "reason_code": "MISSING_SQL_OR_FLINK_CANDIDATES",
            "localization_applicable": False,
            "localized_tuples": None,
            "defect_detected": False,
            "eval_wall_ms": round((time.perf_counter_ns() - t0) / 1_000_000, 4),
        }

    binding = bundle.get("binding") or {}
    currency = binding.get("currency")
    unit = binding.get("unit")
    if not isinstance(currency, str) or not currency or not isinstance(unit, str) or not unit:
        return {
            "evaluator": "B1",
            "decision": "REJECT",
            "reason_code": "MISSING_B1_CURRENCY_OR_UNIT",
            "localization_applicable": False,
            "localized_tuples": None,
            "defect_detected": True,
            "eval_wall_ms": round((time.perf_counter_ns() - t0) / 1_000_000, 4),
        }
    try:
        sql_totals = _group_totals(sql_rows, currency, unit)["totals"]
        flink_totals = _group_totals(flink_rows, currency, unit)["totals"]
    except ValueError:
        return {
            "evaluator": "B1",
            "decision": "REJECT",
            "reason_code": "INVALID_OR_DUPLICATE_B1_CANDIDATE",
            "localization_applicable": False,
            "localized_tuples": None,
            "defect_detected": True,
            "eval_wall_ms": round((time.perf_counter_ns() - t0) / 1_000_000, 4),
        }

    if _totals_equal(sql_totals, flink_totals):
        return {
            "evaluator": "B1",
            "decision": "ACCEPT",
            "reason_code": "B1_TOTALS_EQUAL",
            "localization_applicable": False,
            "localized_tuples": None,
            "defect_detected": False,
            "eval_wall_ms": round((time.perf_counter_ns() - t0) / 1_000_000, 4),
        }
    return {
        "evaluator": "B1",
        "decision": "REJECT",
        "reason_code": "B1_TOTALS_MISMATCH",
        "localization_applicable": False,
        "localized_tuples": None,
        "defect_detected": True,
        "eval_wall_ms": round((time.perf_counter_ns() - t0) / 1_000_000, 4),
    }


def evaluate_b2(bundle: dict[str, Any]) -> dict[str, Any]:
    """B2: ACCEPT iff row-level SQL vs Flink canonical diff is empty (no oracle/coverage/admission)."""
    t0 = time.perf_counter_ns()
    sql_rows = (bundle.get("sql_artifacts") or {}).get("candidate_rows")
    flink_rows = (bundle.get("flink_artifacts") or {}).get("candidate_rows")
    if sql_rows is None or flink_rows is None:
        return {
            "evaluator": "B2",
            "decision": "NOT_MEASURED",
            "reason_code": "MISSING_SQL_OR_FLINK_CANDIDATES",
            "localization_applicable": True,
            "localized_tuples": [],
            "defect_detected": False,
            "eval_wall_ms": round((time.perf_counter_ns() - t0) / 1_000_000, 4),
        }

    try:
        diffs = compare_rows(sql_rows, flink_rows)
    except ValueError:
        return {
            "evaluator": "B2",
            "decision": "REJECT",
            "reason_code": "DUPLICATE_BUSINESS_KEY",
            "localization_applicable": True,
            "localized_tuples": [],
            "defect_detected": True,
            "eval_wall_ms": round((time.perf_counter_ns() - t0) / 1_000_000, 4),
        }

    if not diffs:
        return {
            "evaluator": "B2",
            "decision": "ACCEPT",
            "reason_code": "B2_ROW_DIFF_EMPTY",
            "localization_applicable": True,
            "localized_tuples": [],
            "defect_detected": False,
            "eval_wall_ms": round((time.perf_counter_ns() - t0) / 1_000_000, 4),
        }

    localized = [
        _norm_loc_tuple(origin, case_id, field)
        for origin, case_id, field in sorted(
            {(str(d["origin"]), str(d["case_id"]), str(d["field"])) for d in diffs}
        )
    ]
    return {
        "evaluator": "B2",
        "decision": "REJECT",
        "reason_code": "B2_ROW_DIFF_NONEMPTY",
        "localization_applicable": True,
        "localized_tuples": localized,
        "defect_detected": True,
        "eval_wall_ms": round((time.perf_counter_ns() - t0) / 1_000_000, 4),
    }
