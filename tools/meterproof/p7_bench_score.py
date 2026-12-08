"""Independent gold-fact scorer and H1 primary-class resolver (H1/H2).

AST boundary: never consults B0-B2/Core decisions or independent_oracle.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any

from core.comparator.p5_diff import compare_rows

PRIMARY_CLASSES: tuple[str, ...] = (
    "NOT_COMPARABLE",
    "MUST_ABSTAIN",
    "MUST_NOT_VERIFY",
    "SHADOW_DIVERGENT_REPORT_CORRECT",
    "SHOULD_VERIFY",
)


def resolve_primary_class(
    *,
    comparability: str,
    required_evidence: str,
    sql_fact_correctness: str,
    reconciliation: str,
    sql_flink_agreement: str,
) -> str:
    """Resolve the single primary class in strict H1 precedence order."""
    if comparability == "NOT_COMPARABLE":
        return "NOT_COMPARABLE"
    if required_evidence == "INSUFFICIENT" or sql_fact_correctness == "NOT_ESTABLISHED":
        return "MUST_ABSTAIN"
    if sql_fact_correctness == "WRONG" or reconciliation == "MISMATCH":
        return "MUST_NOT_VERIFY"
    if (
        sql_fact_correctness == "CORRECT"
        and required_evidence == "SUFFICIENT"
        and reconciliation == "BALANCED"
        and sql_flink_agreement == "DIVERGENT"
    ):
        return "SHADOW_DIVERGENT_REPORT_CORRECT"
    return "SHOULD_VERIFY"


def normalize_fact_tokens(value: Any, tenant_prefixes: list[str]) -> Any:
    """Normalize dynamic run/tenant namespace prefixes back to canonical gold tokens (H2)."""
    if not tenant_prefixes:
        return value
    if isinstance(value, str):
        out = value
        for prefix in sorted(tenant_prefixes, key=len, reverse=True):
            if prefix:
                out = re.sub(re.escape(prefix) + r"-?", "", out)
        return out
    if isinstance(value, list):
        return [normalize_fact_tokens(v, tenant_prefixes) for v in value]
    if isinstance(value, dict):
        return {k: normalize_fact_tokens(v, tenant_prefixes) for k, v in value.items()}
    return value


def _facts_match_gold(
    actual_facts: dict[str, Any],
    gold_facts: dict[str, Any],
    *,
    tenant_prefixes: list[str],
) -> tuple[bool, list[str]]:
    norm_actual = normalize_fact_tokens(actual_facts, tenant_prefixes)
    mismatches: list[str] = []
    all_fields = sorted(set(gold_facts.keys()) | set(norm_actual.keys()))
    for field in all_fields:
        if field not in gold_facts or field not in norm_actual:
            mismatches.append(f"{field}:presence")
            continue
        gv = gold_facts[field]
        av = norm_actual[field]
        if isinstance(gv, str) and isinstance(av, str):
            # Compare canonical numeric Decimal values when numeric
            try:
                if Decimal(gv) == Decimal(av):
                    continue
            except InvalidOperation:
                # Non-numeric strings fall through to literal comparison below
                gv = str(gv)
        if isinstance(gv, list) and isinstance(av, list):
            if sorted(str(x) for x in gv) != sorted(str(x) for x in av):
                mismatches.append(f"{field}:list")
            continue
        if gv != av:
            mismatches.append(f"{field}:value")
    return len(mismatches) == 0, mismatches


def check_setup_conformance(case_spec: dict[str, Any], bundle: dict[str, Any]) -> tuple[bool, str]:
    """Verify patch/JAR/tree conformance against pre-registered expectations (H2)."""
    setup = bundle.get("setup_conformance") or {}
    if setup.get("valid") is False:
        return False, str(setup.get("reason", "INVALID_SETUP"))
    expected_patch = case_spec.get("expected_patch_sha256")
    if expected_patch and setup.get("patch_sha256") != expected_patch:
        return False, f"PATCH_SHA_MISMATCH:{setup.get('patch_sha256')}!={expected_patch}"
    return True, "OK"


def score_case_against_gold(
    case_spec: dict[str, Any],
    bundle: dict[str, Any],
) -> dict[str, Any]:
    """Score realized SQL candidate facts and SQL-Flink agreement against frozen gold (H2)."""
    setup_ok, setup_reason = check_setup_conformance(case_spec, bundle)
    if not setup_ok:
        return {
            "case_id": case_spec["case_id"],
            "setup_status": "INVALID_SETUP",
            "setup_reason": setup_reason,
            "realized_sql_fact_correctness": "NOT_MEASURED",
            "realized_sql_flink_agreement": "NOT_MEASURED",
            "gold_mismatches": [],
            "realized_diff_tuples": [],
            "predicted_vs_realized_match": False,
        }

    sql_rows = (bundle.get("sql_artifacts") or {}).get("candidate_rows")
    flink_rows = (bundle.get("flink_artifacts") or {}).get("candidate_rows")
    binding = bundle.get("binding") or {}
    prefixes = list(binding.get("namespace_prefixes") or [])
    if binding.get("tenant_id"):
        prefixes.append(str(binding["tenant_id"]))

    gold_rows: list[dict[str, Any]] = list(case_spec.get("gold_rows") or [])
    if sql_rows is None:
        sql_status = "NOT_MEASURED"
        gold_mismatches = ["MISSING_SQL_ROWS"]
    else:
        by_key = {(str(r["origin"]), str(r["case_id"])): r["facts"] for r in sql_rows}
        gold_mismatches = []
        for g in gold_rows:
            target_scope = str(g["case_id"])
            matched_facts = None
            for (orig, cid), facts in by_key.items():
                if orig == str(g["origin"]) and (
                    cid == target_scope or normalize_fact_tokens(cid, prefixes) == target_scope
                ):
                    matched_facts = facts
                    break
            if matched_facts is None:
                gold_mismatches.append(f"{g['origin']}.{target_scope}:MISSING_ROW")
            else:
                ok, diffs = _facts_match_gold(matched_facts, g["facts"], tenant_prefixes=prefixes)
                if not ok:
                    gold_mismatches.extend(f"{g['origin']}.{target_scope}.{d}" for d in diffs)
        sql_status = "CORRECT" if not gold_mismatches else "WRONG"

    if sql_rows is None or flink_rows is None:
        agreement = "NOT_MEASURED"
        diff_tuples: list[dict[str, str]] = []
    else:
        raw_diffs = compare_rows(sql_rows, flink_rows)
        agreement = "AGREE" if not raw_diffs else "DIVERGENT"
        diff_tuples = [
            {"origin": o, "case_id": c, "field": f}
            for o, c, f in sorted(
                {(str(d["origin"]), str(d["case_id"]), str(d["field"])) for d in raw_diffs}
            )
        ]

    predicted_sql = case_spec["facets"]["predicted_sql_fact_correctness"]
    predicted_agree = case_spec["facets"]["sql_flink_agreement"]
    pred_match = (sql_status == predicted_sql) and (agreement == predicted_agree)

    return {
        "case_id": case_spec["case_id"],
        "setup_status": "VALID",
        "setup_reason": "OK",
        "predicted_sql_fact_correctness": predicted_sql,
        "realized_sql_fact_correctness": sql_status,
        "predicted_sql_flink_agreement": predicted_agree,
        "realized_sql_flink_agreement": agreement,
        "gold_mismatches": gold_mismatches,
        "realized_diff_tuples": diff_tuples,
        "predicted_vs_realized_match": pred_match,
    }
