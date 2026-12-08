"""P7.2 benchmark metrics, Wilson 95% intervals, counterfactual publish, and timing (H6/H7/H9)."""

from __future__ import annotations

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
) -> dict[str, Any]:
    """Compute separated P7.2 metrics over deduplicated primary independent cases (H6/H7/H8/H9)."""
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

    comparable_wrong = [
        r
        for r in primary
        if r["manifest_entry"]["facets"]["comparability"] == "COMPARABLE"
        and r["manifest_entry"]["facets"]["predicted_sql_fact_correctness"] == "WRONG"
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
    should_verify = [r for r in primary if r["manifest_entry"]["primary_class"] == "SHOULD_VERIFY"]
    shadow_correct = [
        r
        for r in primary
        if r["manifest_entry"]["primary_class"] == "SHADOW_DIVERGENT_REPORT_CORRECT"
    ]
    must_abstain = [r for r in primary if r["manifest_entry"]["primary_class"] == "MUST_ABSTAIN"]
    not_comparable = [
        r for r in primary if r["manifest_entry"]["primary_class"] == "NOT_COMPARABLE"
    ]

    # Localization population: comparable cases with expected differing (origin, case_id, field) tuples
    loc_targets = [
        r for r in primary if r["manifest_entry"]["facets"].get("expected_differing_tuples")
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
            cls = r["manifest_entry"]["primary_class"]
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

        # Localization exact-match rate (B0 and B1 NOT_APPLICABLE per H7)
        if ev in ("B0", "B1"):
            loc_summary: Any = {
                "status": "NOT_APPLICABLE",
                "reason": "Totals/build-only baseline (H7)",
            }
        else:
            loc_matched: list[str] = []
            for r in loc_targets:
                cid = r["case_id"]
                ev_res = r["evaluations"][ev]
                if not (ev_res.get("defect_detected") or ev_res["decision"] == "REJECT"):
                    continue
                expected_set = {
                    (str(t["origin"]), str(t["case_id"]), str(t["field"]))
                    for t in r["manifest_entry"]["facets"]["expected_differing_tuples"]
                }
                got_set = _norm_tuple_set(
                    ev_res.get("localized_tuples"), prefixes_by_case=prefixes_by_case, case_id=cid
                )
                if got_set == expected_set:
                    loc_matched.append(cid)
            loc_summary = _rate_entry([r["case_id"] for r in loc_targets], loc_matched)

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

    return {
        "schema": "meterproof.p7.benchmark_metrics.v1",
        "primary_cohort_count": len(primary),
        "primary_scenario_family_count": len(
            {r["manifest_entry"]["scenario_family_id"] for r in primary}
        ),
        "class_case_ids": {
            cls: sorted(
                r["case_id"] for r in primary if r["manifest_entry"]["primary_class"] == cls
            )
            for cls in classes
        },
        "evaluators": per_eval,
        "core_db_lookup_timing_ms": summarize_timings(
            core_lookup_ms, label="core_persisted_decision_lookup_ms"
        ),
        "shared_case_wall_timing_s": summarize_timings(
            shared_wall_s, label="shared_case_wall_seconds"
        ),
    }
