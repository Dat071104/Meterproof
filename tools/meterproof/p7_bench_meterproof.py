"""METERPROOF Core persisted-decision evaluator (H5/H7).

Reads ONLY the persisted DB decision and publication outcome captured in the
per-case bundle; never recomputes verdicts.
"""

from __future__ import annotations

import time
from typing import Any


def normalize_affected_keys(
    affected_keys: list[str],
    *,
    origin: str,
    default_case_id: str,
) -> list[dict[str, str]]:
    """Normalize Core affected_business_keys entries to (origin, case_id, field) tuples."""
    pairs: set[tuple[str, str, str]] = set()
    for raw in affected_keys:
        if "." in raw:
            case_id, field = raw.split(".", 1)
        else:
            case_id, field = default_case_id, raw
        pairs.add((origin, case_id, field))
    return [
        {"origin": o, "case_id": c, "field": f}
        for o, c, f in sorted(pairs, key=lambda item: (item[0], item[1], item[2]))
    ]


def evaluate_meterproof(bundle: dict[str, Any]) -> dict[str, Any]:
    """Map persisted Core verification_decisions + publication outcome per H5."""
    t0 = time.perf_counter_ns()
    core = bundle.get("core_decision")
    binding = bundle.get("binding") or {}
    origin = str(binding.get("origin", "SYNTHETIC"))
    default_case_id = str(binding.get("scope") or bundle.get("case_id") or "")

    if not isinstance(core, dict) or core.get("comparison_status") is None:
        return {
            "evaluator": "METERPROOF",
            "decision": "NOT_MEASURED",
            "reason_code": "MISSING_CORE_DECISION",
            "comparison_status": None,
            "business_verdict": None,
            "published_eligible": None,
            "publication_outcome": (core or {}).get("publication_outcome", "NOT_MEASURED")
            if isinstance(core, dict)
            else "NOT_MEASURED",
            "defect_detected": False,
            "localization_applicable": True,
            "localized_tuples": [],
            "core_db_lookup_ms": (core or {}).get("db_lookup_ms")
            if isinstance(core, dict)
            else None,
            "eval_wall_ms": round((time.perf_counter_ns() - t0) / 1_000_000, 4),
        }

    required_provenance = {
        key: binding.get(key)
        for key in (
            "tenant_id",
            "manifest_run_label",
            "run_id",
            "scope",
            "billing_period_id",
            "origin",
            "manifest_sha256",
            "price_policy_version",
            "sealed_bundle_digest",
            "sql_execution_id",
            "stream_execution_id",
        )
    }
    candidate_sha = core.get("candidate_payload_sha256")
    binding_verified = (
        all(isinstance(value, str) and value for value in required_provenance.values())
        and core.get("binding_status") == "BOUND"
        and core.get("provenance") == required_provenance
        and core.get("candidate_payload") is not None
        and core.get("candidate_policy_version") == binding.get("price_policy_version")
        and isinstance(candidate_sha, str)
        and len(candidate_sha) == 64
        and all(character in "0123456789abcdef" for character in candidate_sha.lower())
        and str(binding.get("sql_execution_id") or "").startswith("b0_")
        and binding.get("sql_execution_id") != binding.get("run_id")
        and str(binding.get("stream_execution_id") or "").startswith("p44-run-")
    )
    if not binding_verified:
        return {
            "evaluator": "METERPROOF",
            "decision": "NOT_MEASURED",
            "reason_code": "CORE_EXECUTION_BINDING_UNVERIFIED",
            "comparison_status": None,
            "business_verdict": None,
            "published_eligible": None,
            "publication_outcome": "NOT_MEASURED",
            "defect_detected": False,
            "localization_applicable": True,
            "localized_tuples": [],
            "core_db_lookup_ms": core.get("db_lookup_ms"),
            "eval_wall_ms": round((time.perf_counter_ns() - t0) / 1_000_000, 4),
        }

    comp = str(core["comparison_status"])
    verdict = core.get("business_verdict")
    eligible = core.get("published_eligible")
    pub_outcome = str(core.get("publication_outcome") or "NOT_MEASURED")
    raw_keys = list(core.get("affected_business_keys") or [])
    localized = normalize_affected_keys(raw_keys, origin=origin, default_case_id=default_case_id)
    defect_detected = comp == "DIFFERENT" or verdict == "MISMATCH"

    if comp == "NOT_COMPARABLE":
        decision = "NOT_COMPARABLE"
        reason = "CORE_NOT_COMPARABLE"
    elif comp == "ERROR":
        decision = "ERROR"
        reason = "CORE_EXECUTION_ERROR"
    elif verdict == "VERIFIED" and eligible is True:
        decision = "ACCEPT"
        reason = "CORE_VERIFIED_ELIGIBLE"
    elif verdict == "MISMATCH":
        decision = "REJECT"
        reason = "CORE_ESTABLISHED_MISMATCH"
    elif verdict in ("INCOMPLETE", "UNDETERMINED"):
        decision = "ABSTAIN"
        reason = f"CORE_{verdict}"
    else:
        decision = "ERROR"
        reason = f"UNEXPECTED_CORE_STATE:{comp}/{verdict}/{eligible}"

    return {
        "evaluator": "METERPROOF",
        "decision": decision,
        "reason_code": reason,
        "comparison_status": comp,
        "business_verdict": verdict,
        "published_eligible": eligible,
        "publication_outcome": pub_outcome,
        "defect_detected": defect_detected,
        "localization_applicable": True,
        "localized_tuples": localized,
        "core_db_lookup_ms": core.get("db_lookup_ms"),
        "eval_wall_ms": round((time.perf_counter_ns() - t0) / 1_000_000, 4),
    }
