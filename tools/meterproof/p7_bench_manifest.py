"""Pre-registered P7.2 benchmark manifest validator and population counter (H1/H4/H8/H10)."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from tools.meterproof.p7_bench_score import PRIMARY_CLASSES, resolve_primary_class

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_LABELS_PATH = ROOT / "docs" / "benchmark" / "labels.v1.json"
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
}
FORBIDDEN_ORIGINS = {"PRODUCTION", "PILOT"}


def validate_case_manifest(
    manifest_doc: dict[str, Any],
    *,
    repo_root: Path = ROOT,
) -> dict[str, Any]:
    """Validate labels.v1.json against H1, H2, H4, H8, and D2 constraints."""
    errors: list[str] = []
    if manifest_doc.get("schema") != "meterproof.p7.benchmark_labels.v1":
        errors.append(f"Unexpected schema: {manifest_doc.get('schema')!r}")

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
    primary_families_by_class: dict[str, set[str]] = {c: set() for c in PRIMARY_CLASSES}
    primary_counts_by_class: dict[str, int] = {c: 0 for c in PRIMARY_CLASSES}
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

        if is_primary and is_indep:
            fam = str(entry.get("scenario_family_id", ""))
            primary_counts_by_class[declared_cls] = primary_counts_by_class.get(declared_cls, 0) + 1
            if fam in primary_families_by_class[declared_cls]:
                errors.append(
                    f"{cid}: duplicate independent scenario_family_id {fam!r} in class {declared_cls}"
                )
            primary_families_by_class[declared_cls].add(fam)

    if primary_counts_by_class.get("SHOULD_VERIFY", 0) < 10:
        errors.append(
            f"H8 requires >= 10 independent SHOULD_VERIFY scenario families, got {primary_counts_by_class.get('SHOULD_VERIFY', 0)}"
        )

    summary = {
        "total_inventoried": len(cases),
        "primary_independent_total": sum(primary_counts_by_class.values()),
        "primary_independent_by_class": primary_counts_by_class,
        "primary_scenario_families_by_class": {
            k: len(v) for k, v in primary_families_by_class.items()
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
