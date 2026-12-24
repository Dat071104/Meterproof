"""Pre-registered P7.2 benchmark manifest validator and population counter (H1/H4/H8/H10)."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import sys
from collections import deque
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.meterproof.p7_bench_score import PRIMARY_CLASSES, resolve_primary_class

DEFAULT_LABELS_PATH = ROOT / "docs" / "benchmark" / "labels.v2.json"
VALID_SCHEMAS = {
    "meterproof.p7.benchmark_labels.v1",
    "meterproof.p7.benchmark_labels.v2",
}
EXPECTED_V2_PRIMARY_INDEPENDENT_BY_CLASS = {
    "SHOULD_VERIFY": 10,
    "MUST_NOT_VERIFY": 4,
    "SHADOW_DIVERGENT_REPORT_CORRECT": 3,
    "MUST_ABSTAIN": 11,
    "NOT_COMPARABLE": 1,
}
FORBIDDEN_BASELINE_IMPORT_TOKENS: tuple[str, ...] = (
    "independent_oracle",
    "core.publication",
    "coverage",
    "admission",
    "decision",
    "p5_verify",
    "publisher",
    "verification",
)
VALID_TIERS = {
    "FULL_STACK_REPORT",
    "DB_FIXTURE",
    "LEGACY_SQL_ORACLE",
    "META_VERIFIER",
    "SECURITY",
    "RECOVERY_CONTROL",
    "NOT_RUN_ARM",
}
VALID_DEDUP = {
    "INCLUDED_PRIMARY",
    "CORRELATED_STAGE",
    "REPLICATE_REPEAT",
    "DEDUPLICATED_OVERLAP",
    "AUXILIARY_NON_PRIMARY",
    "NOT_RUN_REAL_SCOPE",
    "EXCLUDED_ROUTE_INFEASIBLE",
}
FORBIDDEN_ORIGINS = {"PRODUCTION", "PILOT"}


def _sealed_population_keys(
    entry: dict[str, Any], *, repo_root: Path
) -> set[tuple[str, str]] | None:
    """Derive the declared candidate key set from its frozen population source (E2-POP-1)."""
    population = str(entry.get("sealed_population", ""))
    manual_prefix = "p5_manual_reference population="
    origin = str(entry.get("source_origin", ""))
    if population.startswith(manual_prefix):
        price = population.removeprefix(manual_prefix)
        reference_path = repo_root / "tests/fault/p5_manual_reference.json"
        reference = json.loads(reference_path.read_text(encoding="utf-8"))
        # Mirrors frozen prepare_manual's exact unit_price filter (p5_manual.py:86-87).
        return {
            (origin, str(case["case_id"]))
            for case in reference.get("cases", [])
            if str(case.get("unit_price_usd")) == price
        }

    scope = str(entry.get("candidate_scope", ""))
    if not scope:
        trial = entry.get("trial_input") or {}
        if isinstance(trial, dict):
            scope = str(trial.get("scope", ""))
    return {(origin, scope)} if origin and scope else None


def _resolve_local_module(
    module_name: str,
    *,
    current_file: Path,
    search_roots: list[Path],
    level: int = 0,
) -> Path | None:
    """Resolve a relative or absolute Python module to a local .py file under search_roots."""
    if level > 0:
        base_dir = current_file.parent
        for _ in range(level - 1):
            base_dir = base_dir.parent
        rel_parts = module_name.split(".") if module_name else []
        candidates = [
            base_dir.joinpath(*rel_parts).with_suffix(".py"),
            base_dir.joinpath(*rel_parts, "__init__.py"),
        ]
        for cand in candidates:
            if cand.is_file():
                return cand.resolve()
        return None

    parts = module_name.split(".") if module_name else []
    if not parts:
        return None
    for root in search_roots:
        for cand in (
            root.joinpath(*parts).with_suffix(".py"),
            root.joinpath(*parts, "__init__.py"),
        ):
            if cand.is_file():
                return cand.resolve()
    return None


def check_import_closure(
    entry_path: Path,
    *,
    search_roots: list[Path] | None = None,
    forbidden_tokens: tuple[str, ...] = FORBIDDEN_BASELINE_IMPORT_TOKENS,
) -> list[str]:
    """Verify AST transitive import closure under search_roots is free of forbidden tokens (S6)."""
    roots = [r.resolve() for r in (search_roots or [ROOT])]
    queue: deque[tuple[Path, str]] = deque([(entry_path.resolve(), entry_path.name)])
    visited: set[Path] = set()
    violations: list[str] = []

    while queue:
        mod_path, chain = queue.popleft()
        resolved = mod_path.resolve()
        if resolved in visited or not resolved.is_file():
            continue
        visited.add(resolved)
        tree = ast.parse(resolved.read_text(encoding="utf-8"), filename=str(resolved))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    target = alias.name
                    if any(tok in target for tok in forbidden_tokens):
                        violations.append(f"{chain} -> {target}")
                    nxt = _resolve_local_module(
                        target, current_file=resolved, search_roots=roots, level=0
                    )
                    if nxt and nxt not in visited:
                        queue.append((nxt, f"{chain} -> {target}"))
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                names = [a.name for a in node.names]
                if any(tok in mod for tok in forbidden_tokens) or any(
                    any(tok in n for tok in forbidden_tokens) for n in names
                ):
                    violations.append(f"{chain} -> {mod}:{names}")
                if mod:
                    nxt = _resolve_local_module(
                        mod, current_file=resolved, search_roots=roots, level=node.level
                    )
                    if nxt and nxt not in visited:
                        queue.append((nxt, f"{chain} -> {mod}"))
                    for name in names:
                        sub_nxt = _resolve_local_module(
                            f"{mod}.{name}",
                            current_file=resolved,
                            search_roots=roots,
                            level=node.level,
                        )
                        if sub_nxt and sub_nxt not in visited:
                            queue.append((sub_nxt, f"{chain} -> {mod}.{name}"))
                else:
                    for name in names:
                        nxt = _resolve_local_module(
                            name, current_file=resolved, search_roots=roots, level=node.level
                        )
                        if nxt and nxt not in visited:
                            queue.append((nxt, f"{chain} -> relative:{name}"))
    return violations


def validate_case_manifest(
    manifest_doc: dict[str, Any],
    *,
    repo_root: Path = ROOT,
) -> dict[str, Any]:
    """Validate labels.v1.json / labels.v2.json against H1, H2, H4, H8, D2, M2, M3, M5, M6."""
    errors: list[str] = []
    schema = manifest_doc.get("schema")
    if schema not in VALID_SCHEMAS:
        errors.append(f"Unexpected schema: {schema!r}")
    is_v2 = schema == "meterproof.p7.benchmark_labels.v2"

    cases = manifest_doc.get("cases")
    if not isinstance(cases, list) or not cases:
        return {"valid": False, "errors": ["cases list missing or empty"], "summary": {}}

    mutants_catalog = json.loads(
        (repo_root / "tests/mutation/mutants.json").read_text(encoding="utf-8")
    )["mutants"]
    p5_mutants_catalog = json.loads(
        (repo_root / "tests/mutation/p5_mutants.json").read_text(encoding="utf-8")
    )["mutants"]
    patch_hashes = {m["name"]: m["patch_sha256"] for m in [*mutants_catalog, *p5_mutants_catalog]}

    seen_ids: set[str] = set()
    entries_by_id = {
        str(entry.get("case_id", "")): entry for entry in cases if isinstance(entry, dict)
    }
    primary_families_by_class: dict[str, set[str]] = {c: set() for c in PRIMARY_CLASSES}
    primary_counts_by_class: dict[str, int] = {c: 0 for c in PRIMARY_CLASSES}
    primary_parent_families_by_class: dict[str, set[str]] = {c: set() for c in PRIMARY_CLASSES}
    parent_by_sealed_pop: dict[str, str] = {}
    tier_counts: dict[str, int] = {}
    dedup_counts: dict[str, int] = {}

    for entry in cases:
        cid = str(entry.get("case_id", ""))
        if not cid:
            errors.append("Empty case_id")
            continue
        if cid in seen_ids:
            errors.append(f"Duplicate case_id: {cid}")
        seen_ids.add(cid)

        origin = str(entry.get("source_origin", ""))
        if origin in FORBIDDEN_ORIGINS:
            errors.append(f"{cid}: forbidden origin {origin} under D2")

        tier = str(entry.get("tier", ""))
        if tier not in VALID_TIERS:
            errors.append(f"{cid}: invalid tier {tier!r}")
        tier_counts[tier] = tier_counts.get(tier, 0) + 1

        dedup = str(entry.get("dedup_disposition", ""))
        if dedup not in VALID_DEDUP:
            errors.append(f"{cid}: invalid dedup_disposition {dedup!r}")
        dedup_counts[dedup] = dedup_counts.get(dedup, 0) + 1

        is_primary = bool(entry.get("primary_cohort_eligible"))
        is_indep = bool(entry.get("independent_accuracy_unit"))

        if dedup == "EXCLUDED_ROUTE_INFEASIBLE" and (is_primary or is_indep):
            errors.append(
                f"{cid}: EXCLUDED_ROUTE_INFEASIBLE cannot have primary_cohort_eligible "
                "or independent_accuracy_unit true (L9 v2)"
            )

        if is_v2:
            gold_rows_all = list(entry.get("gold_rows") or [])
            scored_keys_all = entry.get("scored_population_keys")
            if scored_keys_all is not None:
                if not isinstance(scored_keys_all, list):
                    errors.append(f"{cid}: scored_population_keys must be a list (E2-POP-1)")
                else:
                    scored_key_set = {
                        (str(key.get("origin", "")), str(key.get("case_id", "")))
                        for key in scored_keys_all
                        if isinstance(key, dict)
                    }
                    gold_key_set = {
                        (str(row.get("origin", "")), str(row.get("case_id", "")))
                        for row in gold_rows_all
                        if isinstance(row, dict)
                    }
                    if len(scored_key_set) != len(scored_keys_all):
                        errors.append(f"{cid}: invalid/duplicate scored_population_keys (E2-POP-1)")
                    if not gold_key_set <= scored_key_set:
                        errors.append(
                            f"{cid}: gold row key is outside scored_population_keys (E2-POP-1)"
                        )

            declared_batch_keys = entry.get("batch_population_keys")
            if declared_batch_keys is not None:
                if not isinstance(declared_batch_keys, list):
                    errors.append(f"{cid}: batch_population_keys must be a list (E2-POP-1)")
                else:
                    actual_batch_keys = {
                        (str(key.get("origin", "")), str(key.get("case_id", "")))
                        for key in declared_batch_keys
                        if isinstance(key, dict)
                    }
                    if len(actual_batch_keys) != len(declared_batch_keys):
                        errors.append(f"{cid}: invalid/duplicate batch_population_keys (E2-POP-1)")
                    expected_batch_keys = _sealed_population_keys(entry, repo_root=repo_root)
                    if expected_batch_keys is None:
                        errors.append(
                            f"{cid}: cannot derive batch_population_keys from sealed_population "
                            "(E2-POP-1)"
                        )
                    elif actual_batch_keys != expected_batch_keys:
                        errors.append(
                            f"{cid}: batch_population_keys differ from sealed_population "
                            f"(expected {len(expected_batch_keys)} keys, got {len(actual_batch_keys)}; E2-POP-1)"
                        )
                    if isinstance(scored_keys_all, list):
                        scored_key_set = {
                            (str(key.get("origin", "")), str(key.get("case_id", "")))
                            for key in scored_keys_all
                            if isinstance(key, dict)
                        }
                        if not scored_key_set <= actual_batch_keys:
                            errors.append(
                                f"{cid}: batch_population_keys omit scored_population_keys "
                                "(E2-POP-1)"
                            )

        if is_primary and tier != "FULL_STACK_REPORT":
            errors.append(f"{cid}: primary_cohort_eligible requires FULL_STACK_REPORT, got {tier}")

        # Verify H4 T08 SQL-as-Flink never enters primary cohort
        if cid.startswith("t08-") and is_primary:
            errors.append(f"{cid}: T08 SQL-as-Flink fixture cannot enter primary cohort (H4)")

        facets = entry.get("facets")
        if not isinstance(facets, dict):
            errors.append(f"{cid}: missing facets")
            continue

        resolved = resolve_primary_class(
            comparability=str(facets.get("comparability", "")),
            required_evidence=str(facets.get("required_evidence", "")),
            sql_fact_correctness=str(facets.get("predicted_sql_fact_correctness", "")),
            reconciliation=str(facets.get("reconciliation", "")),
            sql_flink_agreement=str(facets.get("sql_flink_agreement", "")),
        )
        declared_cls = str(entry.get("primary_class", ""))
        if declared_cls != resolved:
            errors.append(
                f"{cid}: primary_class {declared_cls!r} violates H1 precedence (expected {resolved!r})"
            )

        # Verify patch SHA matches committed catalog (exact LF or documented CRLF catalog hash)
        patch_name = entry.get("mutant_name")
        if patch_name:
            expected_sha = patch_hashes.get(patch_name)
            if expected_sha is None:
                errors.append(f"{cid}: unknown mutant_name {patch_name!r}")
            elif entry.get("expected_patch_sha256") != expected_sha:
                errors.append(
                    f"{cid}: expected_patch_sha256 mismatch for {patch_name}: "
                    f"{entry.get('expected_patch_sha256')} != {expected_sha}"
                )
            patch_file = repo_root / "tests/mutation" / f"{patch_name}.patch"
            if not patch_file.is_file():
                errors.append(f"{cid}: missing patch file {patch_file}")
            else:
                raw_bytes = patch_file.read_bytes()
                lf_sha = hashlib.sha256(raw_bytes).hexdigest()
                crlf_sha = hashlib.sha256(
                    raw_bytes.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
                ).hexdigest()
                if entry.get("expected_patch_lf_sha256") != lf_sha:
                    errors.append(
                        f"{cid}: expected_patch_lf_sha256 mismatch for {patch_name}: "
                        f"{entry.get('expected_patch_lf_sha256')} != {lf_sha}"
                    )
                if expected_sha not in (lf_sha, crlf_sha):
                    errors.append(
                        f"{cid}: patch file hash (LF={lf_sha}, CRLF={crlf_sha}) differs from catalog {expected_sha} for {patch_name}"
                    )

        if is_v2 and is_primary:
            pf = str(entry.get("parent_family_id", ""))
            if not pf:
                errors.append(f"{cid}: v2 primary case missing parent_family_id (M6)")
            parent_case_id = entry.get("parent_case_id")
            if parent_case_id:
                parent = entries_by_id.get(str(parent_case_id))
                if parent is None or str(parent_case_id) == cid:
                    errors.append(f"{cid}: invalid parent_case_id {parent_case_id!r} (M6)")
                elif str(parent.get("parent_family_id", "")) != pf:
                    errors.append(
                        f"{cid}: parent_family_id {pf!r} differs from parent case "
                        f"{parent_case_id!r} family {parent.get('parent_family_id')!r} (M6)"
                    )
            sealed_pop = entry.get("sealed_population")
            if isinstance(sealed_pop, str) and sealed_pop:
                prev_pf = parent_by_sealed_pop.get(sealed_pop)
                if prev_pf is not None and prev_pf != pf:
                    errors.append(
                        f"{cid}: sealed_population {sealed_pop!r} maps to {pf!r} != {prev_pf!r} (M6)"
                    )
                parent_by_sealed_pop[sealed_pop] = pf

            gold_rows = list(entry.get("gold_rows") or [])
            if not gold_rows:
                errors.append(f"{cid}: v2 primary case has empty gold_rows (M3)")
            else:
                gold_keys = [
                    {"origin": str(g["origin"]), "case_id": str(g["case_id"])} for g in gold_rows
                ]
                scored_keys = entry.get("scored_population_keys")
                if scored_keys != gold_keys:
                    errors.append(
                        f"{cid}: scored_population_keys must match gold_rows keys exactly (M3)"
                    )
                gold_key_tuples = [(k["origin"], k["case_id"]) for k in gold_keys]
                if len(set(gold_key_tuples)) != len(gold_key_tuples):
                    errors.append(f"{cid}: duplicate gold_rows business key (M3)")
                batch_keys = entry.get("batch_population_keys")
                if batch_keys is not None:
                    if not isinstance(batch_keys, list) or not batch_keys:
                        errors.append(f"{cid}: batch_population_keys must be a nonempty list (M3)")
                    else:
                        batch_key_tuples = [
                            (str(k.get("origin", "")), str(k.get("case_id", "")))
                            for k in batch_keys
                            if isinstance(k, dict)
                        ]
                        if len(batch_key_tuples) != len(batch_keys) or len(
                            set(batch_key_tuples)
                        ) != len(batch_key_tuples):
                            errors.append(f"{cid}: invalid/duplicate batch_population_keys (M3)")
                        if not set(gold_key_tuples) <= set(batch_key_tuples):
                            errors.append(
                                f"{cid}: batch_population_keys omit a scored gold key (M3)"
                            )
                refs = entry.get("gold_construction_refs")
                required_gold_fields = {
                    str(field) for gold in gold_rows for field in (gold.get("facts") or {})
                }
                if not isinstance(refs, dict) or not required_gold_fields <= set(refs):
                    errors.append(f"{cid}: missing gold_construction_refs (M2)")

            trial = entry.get("trial_input") or {}
            inv = trial.get("invoice") if isinstance(trial, dict) else None
            inv_rows = (inv.get("rows") or []) if isinstance(inv, dict) else []
            for row in inv_rows:
                lid = row.get("invoice_line_id") if isinstance(row, dict) else None
                if lid:
                    expected_ev_id = f"invoice-event-{lid}"
                    for g in gold_rows:
                        ev_ids = (g.get("facts") or {}).get(
                            "counted_invoice_source_event_ids"
                        ) or []
                        if ev_ids and expected_ev_id not in ev_ids:
                            errors.append(
                                f"{cid}: invoice_line_id {lid!r} yields "
                                f"{expected_ev_id!r}, missing from gold {ev_ids!r} (M2)"
                            )

            setup_exp = entry.get("setup_expectations")
            if not isinstance(setup_exp, dict):
                errors.append(f"{cid}: v2 primary case missing setup_expectations (M5)")

        if is_primary and is_indep:
            fam = str(entry.get("scenario_family_id", ""))
            primary_counts_by_class[declared_cls] = primary_counts_by_class.get(declared_cls, 0) + 1
            if fam in primary_families_by_class[declared_cls]:
                errors.append(
                    f"{cid}: duplicate independent scenario_family_id {fam!r} in class {declared_cls}"
                )
            primary_families_by_class[declared_cls].add(fam)
            pf = str(entry.get("parent_family_id") or fam)
            primary_parent_families_by_class[declared_cls].add(pf)

    if primary_counts_by_class.get("SHOULD_VERIFY", 0) < 10:
        errors.append(
            f"H8 requires >= 10 independent SHOULD_VERIFY scenario families, got {primary_counts_by_class.get('SHOULD_VERIFY', 0)}"
        )

    if is_v2:
        if primary_counts_by_class != EXPECTED_V2_PRIMARY_INDEPENDENT_BY_CLASS:
            errors.append(
                "v2 primary class counts must match the exact L9 lock "
                f"{EXPECTED_V2_PRIMARY_INDEPENDENT_BY_CLASS} "
                f"(total {sum(EXPECTED_V2_PRIMARY_INDEPENDENT_BY_CLASS.values())}), "
                f"got {primary_counts_by_class} "
                f"(total {sum(primary_counts_by_class.values())})"
            )
        execution_plan = manifest_doc.get("execution_plan")
        groups = execution_plan.get("groups") if isinstance(execution_plan, dict) else None
        if not isinstance(groups, dict):
            errors.append("v2 manifest missing execution_plan.groups")
        else:
            excluded_ids = {
                cid
                for cid, entry in entries_by_id.items()
                if str(entry.get("dedup_disposition", "")) == "EXCLUDED_ROUTE_INFEASIBLE"
            }
            for group_name, members in groups.items():
                if not isinstance(members, list):
                    errors.append(f"execution_plan group {group_name!r} must be a list")
                    continue
                for member in members:
                    member_id = str(member)
                    if member_id in excluded_ids:
                        errors.append(
                            f"execution_plan group {group_name!r} contains "
                            f"EXCLUDED_ROUTE_INFEASIBLE case {member_id!r} (L9 v2)"
                        )

    summary = {
        "schema": schema,
        "total_inventoried": len(cases),
        "primary_independent_total": sum(primary_counts_by_class.values()),
        "primary_independent_by_class": primary_counts_by_class,
        "primary_observations_by_class": primary_counts_by_class,
        "primary_scenario_families_by_class": {
            k: len(v) for k, v in primary_families_by_class.items()
        },
        "primary_parent_families_by_class": {
            k: len(v) for k, v in primary_parent_families_by_class.items()
        },
        "counts_by_tier": tier_counts,
        "counts_by_dedup_disposition": dedup_counts,
    }
    return {"valid": len(errors) == 0, "errors": errors, "summary": summary}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--labels", type=Path, default=DEFAULT_LABELS_PATH)
    args = parser.parse_args(argv)
    doc = json.loads(args.labels.read_text(encoding="utf-8"))
    res = validate_case_manifest(doc)
    print(json.dumps(res, indent=2))
    return 0 if res["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
