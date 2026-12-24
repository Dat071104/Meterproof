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


def _is_hex(value: Any, length: int) -> bool:
    if not isinstance(value, str) or len(value) != length:
        return False
    return all(ch in "0123456789abcdef" for ch in value.lower())


def _normalize_row_key(origin: Any, case_id: Any, prefixes: list[str]) -> tuple[str, str]:
    return (str(origin), str(normalize_fact_tokens(str(case_id), prefixes)))


def check_setup_conformance(case_spec: dict[str, Any], bundle: dict[str, Any]) -> tuple[bool, str]:
    """Verify patch/JAR/tree conformance against pre-registered expectations (H2/M5)."""
    setup = bundle.get("setup_conformance")
    if not isinstance(setup, dict) or setup.get("valid") is not True:
        reason = setup.get("reason") if isinstance(setup, dict) else "MISSING_SETUP_CONFORMANCE"
        return False, str(reason or "INVALID_SETUP")

    source_binding = bundle.get("source_binding")
    if not isinstance(source_binding, dict):
        return False, "MISSING_SOURCE_BINDING"
    if not _is_hex(source_binding.get("source_git_sha"), 40) or not _is_hex(
        source_binding.get("source_tree_sha"), 40
    ):
        return False, "MISSING_OR_INVALID_SOURCE_SHA"
    if not _is_hex(source_binding.get("protocol_files_digest_sha256"), 64):
        return False, "MISSING_OR_INVALID_PROTOCOL_FILES_DIGEST"
    protocol_hashes = source_binding.get("protocol_file_hashes")
    if (
        not isinstance(protocol_hashes, dict)
        or not protocol_hashes
        or any(
            not isinstance(name, str) or not _is_hex(sha, 64)
            for name, sha in protocol_hashes.items()
        )
    ):
        return False, "MISSING_OR_INVALID_PROTOCOL_FILE_HASHES"
    if (
        setup.get("source_git_sha") != source_binding["source_git_sha"]
        or setup.get("source_tree_sha") != source_binding["source_tree_sha"]
        or setup.get("protocol_files_digest_sha256")
        != source_binding["protocol_files_digest_sha256"]
        or setup.get("protocol_file_hashes") != protocol_hashes
    ):
        return False, "SOURCE_BINDING_MISMATCH"
    if setup.get("protocol_hashes_matched") is not True:
        return False, "PROTOCOL_HASH_MISMATCH"

    setup_exp = case_spec.get("setup_expectations")
    if not isinstance(setup_exp, dict):
        return False, "MISSING_SETUP_EXPECTATIONS"
    expected_git = setup_exp.get("expected_source_git_sha")
    expected_tree = setup_exp.get("expected_source_tree_sha")
    if expected_git and source_binding["source_git_sha"] != expected_git:
        return False, "SOURCE_GIT_SHA_MISMATCH"
    if expected_tree and source_binding["source_tree_sha"] != expected_tree:
        return False, "SOURCE_TREE_SHA_MISMATCH"

    jar_sha = setup.get("jar_sha256")
    if not _is_hex(jar_sha, 64):
        return False, "MISSING_OR_INVALID_JAR_SHA256"
    jar_provenance = setup.get("jar_build_provenance")
    if not isinstance(jar_provenance, dict) or not jar_provenance.get("kind"):
        return False, "MISSING_JAR_BUILD_PROVENANCE"
    if jar_provenance.get("jar_sha256") != jar_sha:
        return False, "JAR_BUILD_PROVENANCE_MISMATCH"
    if jar_provenance.get("kind") == "frozen-reference":
        if not isinstance(jar_provenance.get("reference_manifest"), str) or not _is_hex(
            jar_provenance.get("reference_manifest_sha256"), 64
        ):
            return False, "MISSING_FROZEN_JAR_REFERENCE"
    elif jar_provenance.get("kind") == "maven-image":
        if not _is_hex(jar_provenance.get("image_digest_sha256"), 64) or not _is_hex(
            jar_provenance.get("build_command_sha256"), 64
        ):
            return False, "MISSING_MAVEN_BUILD_PROVENANCE"
    else:
        return False, f"UNKNOWN_JAR_BUILD_PROVENANCE:{jar_provenance.get('kind')}"

    expected_jar = setup_exp.get("expected_jar_sha256") or case_spec.get("expected_jar_sha256")
    if not setup_exp.get("requires_mutant_jar_differs_from_healthy") and not expected_jar:
        return False, "MISSING_EXPECTED_JAR_SHA256"
    if expected_jar and jar_sha != expected_jar:
        return False, f"JAR_SHA_MISMATCH:{jar_sha}!={expected_jar}"
    if setup_exp.get("requires_mutant_jar_differs_from_healthy"):
        healthy_ok, healthy_reason = check_healthy_jar_reference(case_spec, setup)
        if not healthy_ok:
            return False, healthy_reason
        healthy_jar = setup.get("healthy_jar_sha256")
        if not _is_hex(healthy_jar, 64) or jar_sha == healthy_jar:
            return False, "MUTANT_JAR_NOT_REBUILT"

    return check_patch_conformance(case_spec, setup)


def check_healthy_jar_reference(
    case_spec: dict[str, Any], setup: dict[str, Any]
) -> tuple[bool, str]:
    """Check the healthy reference independently of a deferred mutant JAR build."""
    expected_healthy = (case_spec.get("setup_expectations") or {}).get("healthy_jar_sha256")
    if not _is_hex(expected_healthy, 64) or setup.get("healthy_jar_sha256") != expected_healthy:
        return False, "HEALTHY_JAR_REFERENCE_MISMATCH"
    return True, "OK"


def check_patch_conformance(case_spec: dict[str, Any], setup: dict[str, Any]) -> tuple[bool, str]:
    """Shared scorer checks for materialized patch identities and executed source."""
    setup_exp = case_spec.get("setup_expectations") or {}
    expected_patch = case_spec.get("expected_patch_sha256")
    if expected_patch:
        if setup.get("patch_sha256") != expected_patch:
            return False, f"PATCH_SHA_MISMATCH:{setup.get('patch_sha256')}!={expected_patch}"
        expected_lf = case_spec.get("expected_patch_lf_sha256")
        if expected_lf and setup.get("patch_lf_sha256") != expected_lf:
            return (
                False,
                f"PATCH_LF_SHA_MISMATCH:{setup.get('patch_lf_sha256')}!={expected_lf}",
            )
        if setup.get("materialized") is not True:
            return False, "MUTANT_NOT_MATERIALIZED"
        if not _is_hex(setup.get("executed_tree_sha256"), 64) or not _is_hex(
            setup.get("executed_file_sha256"), 64
        ):
            return False, "MISSING_MATERIALIZED_TREE_HASH"
        exp_tree = setup_exp.get("expected_executed_tree_sha256")
        if exp_tree and setup.get("executed_tree_sha256") != exp_tree:
            return False, "EXECUTED_TREE_SHA_MISMATCH"
        exp_file = setup_exp.get("expected_executed_file_sha256")
        if exp_file and setup.get("executed_file_sha256") != exp_file:
            return False, "EXECUTED_FILE_SHA_MISMATCH"
    return True, "OK"


def score_case_against_gold(
    case_spec: dict[str, Any],
    bundle: dict[str, Any],
) -> dict[str, Any]:
    """Score realized SQL candidate facts and SQL-Flink agreement against frozen gold (H2/M3)."""
    predicted_sql = (case_spec.get("facets") or {}).get("predicted_sql_fact_correctness")
    predicted_agree = (case_spec.get("facets") or {}).get("sql_flink_agreement")

    setup_ok, setup_reason = check_setup_conformance(case_spec, bundle)
    if not setup_ok:
        return {
            "case_id": case_spec["case_id"],
            "setup_status": "INVALID_SETUP",
            "setup_reason": setup_reason,
            "predicted_sql_fact_correctness": predicted_sql,
            "realized_sql_fact_correctness": "NOT_MEASURED",
            "predicted_sql_flink_agreement": predicted_agree,
            "realized_sql_flink_agreement": "NOT_MEASURED",
            "gold_mismatches": [],
            "realized_diff_tuples": [],
            "realized_wrong_tuples": [],
            "predicted_vs_realized_match": False,
        }

    gold_rows: list[dict[str, Any]] = list(case_spec.get("gold_rows") or [])
    if not gold_rows:
        return {
            "case_id": case_spec["case_id"],
            "setup_status": "VALID",
            "setup_reason": "OK",
            "predicted_sql_fact_correctness": predicted_sql,
            "realized_sql_fact_correctness": "NOT_MEASURED",
            "predicted_sql_flink_agreement": predicted_agree,
            "realized_sql_flink_agreement": "NOT_MEASURED",
            "gold_mismatches": ["EMPTY_GOLD_ROWS"],
            "realized_diff_tuples": [],
            "realized_wrong_tuples": [],
            "predicted_vs_realized_match": False,
        }

    sql_rows = (bundle.get("sql_artifacts") or {}).get("candidate_rows")
    flink_rows = (bundle.get("flink_artifacts") or {}).get("candidate_rows")
    binding = bundle.get("binding") or {}
    prefixes = list(binding.get("namespace_prefixes") or [])
    if binding.get("tenant_id"):
        prefixes.append(str(binding["tenant_id"]))

    if sql_rows is None:
        sql_status = "NOT_MEASURED"
        gold_mismatches = ["MISSING_SQL_ROWS"]
        wrong_tuples: list[dict[str, str]] = []
    else:
        gold_mismatches = []
        wrong_tuples = []
        actual_by_key: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for row in sql_rows:
            norm_key = _normalize_row_key(row["origin"], row["case_id"], prefixes)
            actual_by_key.setdefault(norm_key, []).append(row["facts"])

        duplicate_keys = sorted(k for k, v in actual_by_key.items() if len(v) > 1)
        for orig, cid in duplicate_keys:
            gold_mismatches.append(f"{orig}.{cid}:DUPLICATE_ROW")
            wrong_tuples.append({"origin": orig, "case_id": cid, "field": "DUPLICATE_ROW"})

        gold_keys = {(str(g["origin"]), str(g["case_id"])) for g in gold_rows}
        scored_keys_raw = case_spec.get("scored_population_keys") or [
            {"origin": origin, "case_id": case_id} for origin, case_id in sorted(gold_keys)
        ]
        scored_keys = {
            _normalize_row_key(k["origin"], k["case_id"], prefixes) for k in scored_keys_raw
        }
        normalized_gold_keys = {
            _normalize_row_key(origin, case_id, prefixes) for origin, case_id in gold_keys
        }
        if scored_keys != normalized_gold_keys:
            gold_mismatches.append("SCORED_POPULATION_DIFFERS_FROM_GOLD")

        if "batch_population_keys" in case_spec:
            allowed_keys = {
                _normalize_row_key(k["origin"], k["case_id"], prefixes)
                for k in case_spec["batch_population_keys"]
            }
        else:
            allowed_keys = scored_keys
        actual_keys = set(actual_by_key)
        extra_keys = sorted(actual_keys - allowed_keys)
        for orig, cid in extra_keys:
            gold_mismatches.append(f"{orig}.{cid}:EXTRA_ROW")
            wrong_tuples.append({"origin": orig, "case_id": cid, "field": "ROW_PRESENCE"})
        missing_batch_keys = sorted(allowed_keys - actual_keys)
        for orig, cid in missing_batch_keys:
            gold_mismatches.append(f"{orig}.{cid}:MISSING_BATCH_ROW")
            wrong_tuples.append({"origin": orig, "case_id": cid, "field": "ROW_PRESENCE"})

        for g in gold_rows:
            key = _normalize_row_key(g["origin"], g["case_id"], prefixes)
            matches = actual_by_key.get(key) or []
            if not matches:
                gold_mismatches.append(f"{key[0]}.{key[1]}:MISSING_ROW")
                wrong_tuples.append({"origin": key[0], "case_id": key[1], "field": "ROW_PRESENCE"})
            elif len(matches) == 1:
                ok, diffs = _facts_match_gold(matches[0], g["facts"], tenant_prefixes=prefixes)
                if not ok:
                    gold_mismatches.extend(f"{key[0]}.{key[1]}.{d}" for d in diffs)
                    wrong_tuples.extend(
                        {
                            "origin": key[0],
                            "case_id": key[1],
                            "field": d.split(":", 1)[0],
                        }
                        for d in diffs
                    )

        if gold_mismatches:
            sql_status = "WRONG"
        elif predicted_sql == "NOT_ESTABLISHED":
            sql_status = "NOT_ESTABLISHED"
        else:
            sql_status = "CORRECT"

    if sql_rows is None or flink_rows is None:
        agreement = "NOT_MEASURED"
        diff_tuples: list[dict[str, str]] = []
    else:
        try:
            raw_diffs = compare_rows(sql_rows, flink_rows)
            agreement = "AGREE" if not raw_diffs else "DIVERGENT"
            diff_tuples = [
                {"origin": o, "case_id": c, "field": f}
                for o, c, f in sorted(
                    {(str(d["origin"]), str(d["case_id"]), str(d["field"])) for d in raw_diffs}
                )
            ]
        except ValueError:
            agreement = "DIVERGENT"
            diff_tuples = (
                [
                    {"origin": orig, "case_id": cid, "field": "DUPLICATE_CANDIDATE_KEY"}
                    for orig, cid in duplicate_keys
                ]
                if sql_rows is not None
                else []
            )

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
        "realized_wrong_tuples": [
            {"origin": origin, "case_id": case_id, "field": field}
            for origin, case_id, field in sorted(
                {(item["origin"], item["case_id"], item["field"]) for item in wrong_tuples}
            )
        ],
        "predicted_vs_realized_match": pred_match,
    }
