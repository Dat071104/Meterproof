"""P7.2 benchmark metrics, Wilson 95% intervals, counterfactual publish, and timing (H6/H7/H9)."""

from __future__ import annotations

import json
import math
from typing import Any

WILSON_Z_95 = 1.959963984540054


def wilson_ci_95(k: int, n: int) -> dict[str, Any]:
    """Compute descriptive binomial 95% Wilson score interval, or NOT_ESTIMABLE when n == 0."""
    if n <= 0:
        return {
            "numerator": k,
            "denominator": n,
            "rate": None,
            "status": "NOT_ESTIMABLE",
            "ci95_low": None,
            "ci95_high": None,
            "note": "n=0; NOT_ESTIMABLE (H9)",
        }
    p = k / n
    z2 = WILSON_Z_95 * WILSON_Z_95
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    half = (WILSON_Z_95 * math.sqrt((p * (1.0 - p) + z2 / (4.0 * n)) / n)) / denom
    return {
        "numerator": k,
        "denominator": n,
        "rate": round(p, 6),
        "status": "ESTIMATED",
        "ci95_low": round(max(0.0, center - half), 6),
        "ci95_high": round(min(1.0, center + half), 6),
        "note": "Descriptive binomial interval; fixed synthetic design does not satisfy random-sampling assumptions (H9).",
    }


def _rate_entry(case_ids: list[str], matched_ids: list[str]) -> dict[str, Any]:
    ci = wilson_ci_95(len(matched_ids), len(case_ids))
    ci["numerator_case_ids"] = sorted(matched_ids)
    ci["denominator_case_ids"] = sorted(case_ids)
    return ci


def _percentile(values: list[float], pct: float) -> float:
    s = sorted(values)
    if len(s) == 1:
        return s[0]
    pos = (len(s) - 1) * pct
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return s[lo]
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def summarize_timings(values: list[float], *, label: str) -> dict[str, Any]:
    """Summarize latency observations; p50/p95 only when n >= 20 (H9)."""
    n = len(values)
    if n < 20:
        return {
            "label": label,
            "n": n,
            "raw_values": [round(v, 4) for v in values],
            "p50": "NOT_MEASURED",
            "p95": "NOT_MEASURED",
            "note": f"n={n} < 20; p50/p95 NOT_MEASURED per H9",
        }
    return {
        "label": label,
        "n": n,
        "raw_values": [round(v, 4) for v in values],
        "p50": round(_percentile(values, 0.50), 4),
        "p95": round(_percentile(values, 0.95), 4),
        "note": "Same-population timing summary (n >= 20)",
    }


def _norm_tuple_set(
    tuples_list: list[dict[str, str]] | None,
    *,
    prefixes_by_case: dict[str, list[str]],
    case_id: str,
) -> set[tuple[str, str, str]]:
    from tools.meterproof.p7_bench_score import normalize_fact_tokens

    if not tuples_list:
        return set()
    prefixes = prefixes_by_case.get(case_id, [])
    return {
        (
            str(t["origin"]),
            str(normalize_fact_tokens(t["case_id"], prefixes)),
            str(t["field"]),
        )
        for t in tuples_list
    }


def compute_benchmark_metrics(
    records: list[dict[str, Any]],
    *,
    t10_repeat_digests: dict[str, Any] | None = None,
    expected_primary_case_ids: list[str] | set[str] | None = None,
    allow_incomplete_cohort: bool = False,
) -> dict[str, Any]:
    """Compute separated P7.2 metrics over deduplicated primary independent cases (H6-H9/M4/M6/S2)."""
    primary = [
        r
        for r in records
        if r["manifest_entry"].get("primary_cohort_eligible")
        and r["manifest_entry"].get("independent_accuracy_unit")
    ]
    evaluators = ("B0", "B1", "B2", "METERPROOF")
    classes = (
        "SHOULD_VERIFY",
        "MUST_NOT_VERIFY",
        "MUST_ABSTAIN",
        "SHADOW_DIVERGENT_REPORT_CORRECT",
        "NOT_COMPARABLE",
    )

    seen_ids: set[str] = set()
    duplicate_ids: list[str] = []
    failed_or_invalid_cases: list[dict[str, str]] = []
    prediction_reversals: list[dict[str, Any]] = []

    for r in primary:
        cid = str(r["case_id"])
        if cid in seen_ids:
            duplicate_ids.append(cid)
        seen_ids.add(cid)

        score = r.get("score")
        if not isinstance(score, dict):
            failed_or_invalid_cases.append({"case_id": cid, "reason": "SCORE_NOT_MEASURED"})
        else:
            if score.get("setup_status") == "INVALID_SETUP":
                failed_or_invalid_cases.append(
                    {"case_id": cid, "reason": f"INVALID_SETUP:{score.get('setup_reason')}"}
                )
            elif (
                score.get("setup_status") != "VALID"
                or score.get("realized_sql_fact_correctness") in (None, "NOT_MEASURED")
                or score.get("realized_sql_flink_agreement") in (None, "NOT_MEASURED")
            ):
                failed_or_invalid_cases.append({"case_id": cid, "reason": "SCORE_NOT_MEASURED"})
            if score.get("predicted_vs_realized_match") is False:
                prediction_reversals.append(
                    {
                        "case_id": cid,
                        "predicted_sql": score.get("predicted_sql_fact_correctness"),
                        "realized_sql": score.get("realized_sql_fact_correctness"),
                        "predicted_agreement": score.get("predicted_sql_flink_agreement"),
                        "realized_agreement": score.get("realized_sql_flink_agreement"),
                        "gold_mismatches": list(score.get("gold_mismatches") or []),
                    }
                )

        evals = r.get("evaluations") or {}
        for ev in evaluators:
            ev_res = evals.get(ev)
            if not isinstance(ev_res, dict) or ev_res.get("decision") in (None, "NOT_MEASURED"):
                failed_or_invalid_cases.append({"case_id": cid, "reason": f"ARM_NOT_MEASURED:{ev}"})

    missing_case_ids: list[str] = []
    if expected_primary_case_ids is not None:
        expected_set = {str(x) for x in expected_primary_case_ids}
        missing_case_ids = sorted(expected_set - seen_ids)
        unexpected_case_ids = sorted(seen_ids - expected_set)
        for cid in missing_case_ids:
            failed_or_invalid_cases.append({"case_id": cid, "reason": "MISSING_PRIMARY_CASE"})
        for cid in unexpected_case_ids:
            failed_or_invalid_cases.append({"case_id": cid, "reason": "UNEXPECTED_PRIMARY_CASE"})
    else:
        unexpected_case_ids = []

    if duplicate_ids:
        for cid in sorted(set(duplicate_ids)):
            failed_or_invalid_cases.append({"case_id": cid, "reason": "DUPLICATE_PRIMARY_CASE"})

    if failed_or_invalid_cases and not allow_incomplete_cohort:
        raise ValueError(
            "Incomplete or invalid P7.2 cohort (pass allow_incomplete_cohort=True for partial/probe inspection): "
            + json.dumps(failed_or_invalid_cases, sort_keys=True)
        )

    def _eff_sql_fact(r: dict[str, Any]) -> str:
        score = r.get("score")
        if isinstance(score, dict) and "realized_sql_fact_correctness" in score:
            return str(score["realized_sql_fact_correctness"])
        return "NOT_MEASURED"

    def _eff_agreement(r: dict[str, Any]) -> str:
        score = r.get("score")
        if isinstance(score, dict) and "realized_sql_flink_agreement" in score:
            return str(score["realized_sql_flink_agreement"])
        return "NOT_MEASURED"

    def _eff_class(r: dict[str, Any]) -> str:
        facets = r["manifest_entry"]["facets"]
        comp = str(facets["comparability"])
        if comp == "NOT_COMPARABLE":
            return "NOT_COMPARABLE"
        sql_c = _eff_sql_fact(r)
        req_ev = str(facets["required_evidence"])
        recon = str(facets["reconciliation"])
        agree = _eff_agreement(r)
        if req_ev == "INSUFFICIENT" or sql_c in ("NOT_ESTABLISHED", "NOT_MEASURED"):
            return "MUST_ABSTAIN"
        if sql_c == "WRONG" or recon == "MISMATCH":
            return "MUST_NOT_VERIFY"
        if (
            sql_c == "CORRECT"
            and req_ev == "SUFFICIENT"
            and recon == "BALANCED"
            and agree == "DIVERGENT"
        ):
            return "SHADOW_DIVERGENT_REPORT_CORRECT"
        return "SHOULD_VERIFY"

    comparable_wrong = [
        r
        for r in primary
        if r["manifest_entry"]["facets"]["comparability"] == "COMPARABLE"
        and _eff_sql_fact(r) == "WRONG"
    ]
    comparable_recon_mismatch = [
        r
        for r in primary
        if r["manifest_entry"]["facets"]["comparability"] == "COMPARABLE"
        and r["manifest_entry"]["facets"]["reconciliation"] == "MISMATCH"
    ]
    comparable_insufficient = [
        r
        for r in primary
        if r["manifest_entry"]["facets"]["comparability"] == "COMPARABLE"
        and r["manifest_entry"]["facets"]["required_evidence"] == "INSUFFICIENT"
    ]
    unsafe_union_ids = sorted(
        {
            r["case_id"]
            for r in (*comparable_wrong, *comparable_recon_mismatch, *comparable_insufficient)
        }
    )
    should_verify = [r for r in primary if _eff_class(r) == "SHOULD_VERIFY"]
    shadow_correct = [r for r in primary if _eff_class(r) == "SHADOW_DIVERGENT_REPORT_CORRECT"]
    must_abstain = [r for r in primary if _eff_class(r) == "MUST_ABSTAIN"]
    not_comparable = [r for r in primary if _eff_class(r) == "NOT_COMPARABLE"]

    # Localization targets must be realized from SQL/Flink or SQL/gold evidence (S2).
    loc_targets = [
        r
        for r in primary
        if r["manifest_entry"]["facets"].get("comparability") == "COMPARABLE"
        and (
            (r.get("score") or {}).get("realized_diff_tuples")
            or (r.get("score") or {}).get("realized_wrong_tuples")
        )
    ]
    prefixes_by_case = {
        r["case_id"]: list(
            (r.get("bundle", {}).get("binding") or {}).get("namespace_prefixes") or []
        )
        + (
            [str(r["bundle"]["binding"]["tenant_id"])]
            if (r.get("bundle", {}).get("binding") or {}).get("tenant_id")
            else []
        )
        for r in primary
    }

    per_eval: dict[str, Any] = {}
    for ev in evaluators:
        confusion: dict[str, dict[str, int]] = {c: {} for c in classes}
        for r in primary:
            cls = _eff_class(r)
            dec = r["evaluations"][ev]["decision"]
            confusion[cls][dec] = confusion[cls].get(dec, 0) + 1

        wrong_acc = [
            r["case_id"] for r in comparable_wrong if r["evaluations"][ev]["decision"] == "ACCEPT"
        ]
        recon_acc = [
            r["case_id"]
            for r in comparable_recon_mismatch
            if r["evaluations"][ev]["decision"] == "ACCEPT"
        ]
        insuff_acc = [
            r["case_id"]
            for r in comparable_insufficient
            if r["evaluations"][ev]["decision"] == "ACCEPT"
        ]
        union_acc = sorted(set(wrong_acc) | set(recon_acc) | set(insuff_acc))

        sv_reject = [
            r["case_id"] for r in should_verify if r["evaluations"][ev]["decision"] == "REJECT"
        ]
        sv_abstain = [
            r["case_id"] for r in should_verify if r["evaluations"][ev]["decision"] == "ABSTAIN"
        ]
        sv_blocked = sorted(set(sv_reject) | set(sv_abstain))

        sd_detected = [
            r["case_id"]
            for r in shadow_correct
            if r["evaluations"][ev]["decision"] in ("REJECT", "ABSTAIN")
        ]
        sd_accept = [
            r["case_id"] for r in shadow_correct if r["evaluations"][ev]["decision"] == "ACCEPT"
        ]
        ma_abstain = [
            r["case_id"] for r in must_abstain if r["evaluations"][ev]["decision"] == "ABSTAIN"
        ]
        ma_reject = [
            r["case_id"] for r in must_abstain if r["evaluations"][ev]["decision"] == "REJECT"
        ]
        nc_accept = [
            r["case_id"] for r in not_comparable if r["evaluations"][ev]["decision"] == "ACCEPT"
        ]

        # Counterfactual publish (baselines ACCEPT=publish) vs Core observed PUBLISHED
        if ev == "METERPROOF":
            unsafe_published = [
                r["case_id"]
                for r in primary
                if r["case_id"] in unsafe_union_ids
                and r["evaluations"][ev].get("publication_outcome") == "PUBLISHED"
            ]
        else:
            unsafe_published = union_acc

        # Localization exact-match rate (S2: denominator = detected cases only; missed cases separated)
        if ev in ("B0", "B1"):
            loc_summary: Any = {
                "status": "NOT_APPLICABLE",
                "reason": "Totals/build-only baseline (H7)",
            }
        else:
            detected_target_ids: list[str] = []
            missed_target_ids: list[str] = []
            loc_matched: list[str] = []
            for r in loc_targets:
                cid = r["case_id"]
                ev_res = r["evaluations"][ev]
                if not (ev_res.get("defect_detected") or ev_res["decision"] == "REJECT"):
                    missed_target_ids.append(cid)
                    continue
                detected_target_ids.append(cid)
                score = r.get("score") or {}
                raw_expected = [
                    *(score.get("realized_diff_tuples") or []),
                    *(score.get("realized_wrong_tuples") or []),
                ]
                expected_tuple_set = _norm_tuple_set(
                    raw_expected, prefixes_by_case=prefixes_by_case, case_id=cid
                )
                got_set = _norm_tuple_set(
                    ev_res.get("localized_tuples"), prefixes_by_case=prefixes_by_case, case_id=cid
                )
                if got_set == expected_tuple_set:
                    loc_matched.append(cid)
            loc_summary = {
                **_rate_entry(detected_target_ids, loc_matched),
                "target_population_count": len(loc_targets),
                "detected_count": len(detected_target_ids),
                "missed_count": len(missed_target_ids),
                "missed_case_ids": sorted(missed_target_ids),
            }

        eval_ms = [
            float(r["evaluations"][ev]["eval_wall_ms"])
            for r in primary
            if r["evaluations"][ev].get("eval_wall_ms") is not None
        ]

        per_eval[ev] = {
            "confusion_matrix": confusion,
            "wrong_report_accept_rate": _rate_entry(
                [r["case_id"] for r in comparable_wrong], wrong_acc
            ),
            "reconciliation_mismatch_accept_rate": _rate_entry(
                [r["case_id"] for r in comparable_recon_mismatch], recon_acc
            ),
            "insufficient_evidence_accept_rate": _rate_entry(
                [r["case_id"] for r in comparable_insufficient], insuff_acc
            ),
            "deduplicated_unsafe_accept_rate": _rate_entry(unsafe_union_ids, union_acc),
            "false_block_should_verify_total": _rate_entry(
                [r["case_id"] for r in should_verify], sv_blocked
            ),
            "false_block_should_verify_reject": _rate_entry(
                [r["case_id"] for r in should_verify], sv_reject
            ),
            "false_block_should_verify_abstain": _rate_entry(
                [r["case_id"] for r in should_verify], sv_abstain
            ),
            "shadow_defect_detection_rate": _rate_entry(
                [r["case_id"] for r in shadow_correct], sd_detected
            ),
            "shadow_safe_sql_accept_rate": _rate_entry(
                [r["case_id"] for r in shadow_correct], sd_accept
            ),
            "abstention_correctness_on_must_abstain": _rate_entry(
                [r["case_id"] for r in must_abstain], ma_abstain
            ),
            "reject_on_must_abstain": _rate_entry([r["case_id"] for r in must_abstain], ma_reject),
            "not_comparable_accept_diagnostic": _rate_entry(
                [r["case_id"] for r in not_comparable], nc_accept
            ),
            "unsafe_publications": {
                "policy": (
                    "OBSERVED_CORE_PUBLICATION"
                    if ev == "METERPROOF"
                    else "COUNTERFACTUAL_ACCEPT_AS_PUBLISH"
                ),
                **_rate_entry(unsafe_union_ids, unsafe_published),
            },
            "localization_exact_match": loc_summary,
            "replay_determinism": (
                t10_repeat_digests
                if ev == "METERPROOF" and t10_repeat_digests is not None
                else {"status": "NOT_APPLICABLE" if ev != "METERPROOF" else "NOT_MEASURED"}
            ),
            "decision_timing_ms": summarize_timings(eval_ms, label=f"{ev}_artifact_eval_ms"),
        }

    core_lookup_ms = [
        float(r["evaluations"]["METERPROOF"]["core_db_lookup_ms"])
        for r in primary
        if r["evaluations"]["METERPROOF"].get("core_db_lookup_ms") is not None
    ]
    shared_wall_s = [
        float(r["bundle"]["shared_case_wall_seconds"])
        for r in primary
        if r.get("bundle", {}).get("shared_case_wall_seconds") is not None
    ]

    obs_by_class: dict[str, int] = {cls: 0 for cls in classes}
    parent_fams_by_class: dict[str, set[str]] = {cls: set() for cls in classes}
    for r in primary:
        cls = _eff_class(r)
        obs_by_class[cls] = obs_by_class.get(cls, 0) + 1
        pf = str(
            r["manifest_entry"].get("parent_family_id")
            or r["manifest_entry"].get("scenario_family_id")
            or r["case_id"]
        )
        parent_fams_by_class.setdefault(cls, set()).add(pf)

    return {
        "schema": "meterproof.p7.benchmark_metrics.v2",
        "primary_cohort_count": len(primary),
        "primary_observation_count": len(primary),
        "primary_scenario_family_count": len(
            {r["manifest_entry"]["scenario_family_id"] for r in primary}
        ),
        "primary_parent_family_count": len(
            {
                str(
                    r["manifest_entry"].get("parent_family_id")
                    or r["manifest_entry"].get("scenario_family_id")
                    or r["case_id"]
                )
                for r in primary
            }
        ),
        "primary_observations_by_class": obs_by_class,
        "primary_parent_families_by_class": {k: len(v) for k, v in parent_fams_by_class.items()},
        "failed_or_invalid_cases": failed_or_invalid_cases,
        "missing_primary_case_ids": missing_case_ids,
        "unexpected_primary_case_ids": unexpected_case_ids,
        "prediction_reversals": prediction_reversals,
        "class_case_ids": {
            cls: sorted(r["case_id"] for r in primary if _eff_class(r) == cls) for cls in classes
        },
        "evaluators": per_eval,
        "core_db_lookup_timing_ms": summarize_timings(
            core_lookup_ms, label="core_persisted_decision_lookup_ms"
        ),
        "shared_case_wall_timing_s": summarize_timings(
            shared_wall_s, label="shared_case_wall_seconds"
        ),
    }
