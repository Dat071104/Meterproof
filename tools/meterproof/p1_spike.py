"""Run independent P1.4 reducers and compare their frozen fixture candidates."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from independent_oracle import replay_fixture, replay_manifest

_DEFAULT_MANIFEST = Path("tests/fixtures/p1_sandbox/p1.3_manifest.json")
_DEFAULT_REPORT_DIR = Path("tests/fixtures/p1_sandbox/spike_reports")
_DEFAULT_RAW_DIR = Path(r"D:\DATA_ENGINEER\METERPROOF\.meterproof\p1.4-spike")
_SIDE_CAR_NAME = "P1.3_MANIFEST.sha256"
_MONEY_SCALES = {
    "customer_charge_usd": 2,
    "known_provider_spend_usd": 12,
    "unattributed_known_spend_usd": 12,
    "invoice_amount_usd": 12,
    "invoice_delta": 12,
}
_UNORDERED_TEXT_ARRAYS = {
    "provider_generation_ids_counted",
    "counted_invoice_source_event_ids",
    "source_exclusions",
    "unresolved_items",
}


def _resolve_repo_file(root: Path, value: str | Path) -> Path:
    candidate = Path(value)
    if not candidate.is_absolute():
        candidate = root / candidate
    resolved = candidate.resolve(strict=True)
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"fixture path escapes repository root: {value}") from exc
    if not resolved.is_file():
        raise ValueError(f"fixture path is not a file: {value}")
    return resolved


def _load_object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise TypeError(f"{path} must contain a JSON object")
    return value


def verify_manifest_sidecar(root: Path, manifest_path: Path) -> str:
    """Verify every P1.3 source, fixture, expected file, and manifest pin."""
    manifest_path = _resolve_repo_file(root, manifest_path)
    manifest = _load_object(manifest_path)
    sidecar = manifest_path.with_name(_SIDE_CAR_NAME)
    sidecar = _resolve_repo_file(root, sidecar)
    entries: dict[str, str] = {}
    for line_number, line in enumerate(sidecar.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        parts = line.split(maxsplit=1)
        if len(parts) != 2 or len(parts[0]) != 64:
            raise ValueError(f"invalid SHA-256 entry at {sidecar}:{line_number}")
        relative = parts[1].lstrip("* ").replace("\\", "/")
        entries[relative] = parts[0].lower()

    required: set[str] = {manifest_path.relative_to(root).as_posix()}
    for source in manifest.get("source_inputs", []):
        required.add(str(source["path"]).replace("\\", "/"))
    for case in manifest.get("cases", []):
        required.add(str(case["input_path"]).replace("\\", "/"))
        required.add(str(case["expected_path"]).replace("\\", "/"))
    if set(entries) != required:
        missing = sorted(required - set(entries))
        extra = sorted(set(entries) - required)
        raise ValueError(f"manifest sidecar path set differs; missing={missing}, extra={extra}")

    for relative, expected_sha in entries.items():
        pinned_path = _resolve_repo_file(root, relative)
        actual_sha = hashlib.sha256(pinned_path.read_bytes()).hexdigest()
        if actual_sha != expected_sha:
            raise ValueError(
                f"SHA-256 mismatch for {relative}: expected {expected_sha}, got {actual_sha}"
            )
    return hashlib.sha256(manifest_path.read_bytes()).hexdigest()


def _money_scale(field: str | None) -> int | None:
    if field is None:
        return None
    return _MONEY_SCALES.get(field)


def _normalize(value: Any, field: str | None = None) -> Any:
    scale = _money_scale(field)
    if scale is not None and value is not None:
        if not isinstance(value, str):
            raise TypeError(f"money field {field} must be a decimal string or null")
        try:
            amount = Decimal(value)
        except InvalidOperation as exc:
            raise ValueError(f"money field {field} is not a Decimal string") from exc
        if not amount.is_finite():
            raise ValueError(f"money field {field} must be finite")
        quantum = Decimal(1).scaleb(-scale)
        canonical_amount = amount.quantize(quantum)
        if canonical_amount != amount:
            raise ValueError(f"money field {field} exceeds its DOMAIN_SPEC D5 scale")
        return f"{canonical_amount:.{scale}f}"
    if isinstance(value, dict):
        return {key: _normalize(value[key], key) for key in sorted(value)}
    if isinstance(value, list):
        normalized_items = [_normalize(item) for item in value]
        if field in _UNORDERED_TEXT_ARRAYS:
            if not all(isinstance(item, str) for item in normalized_items):
                raise TypeError(f"unordered array {field} must contain strings")
            return sorted(normalized_items)
        return normalized_items
    return value


def canonical_json_bytes(value: Any) -> bytes:
    """Canonical sorted-key UTF-8 JSON using DOMAIN_SPEC D5 money scales."""
    normalized = _normalize(value)
    return json.dumps(
        normalized,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def canonical_sha256(value: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def differing_business_keys(left: dict[str, Any], right: dict[str, Any]) -> list[str]:
    """Return exact differing fact keys after deterministic canonicalization."""
    left_value = _normalize(left)
    right_value = _normalize(right)
    differing: set[str] = set()

    def walk(a: Any, b: Any, path: tuple[str, ...]) -> None:
        if isinstance(a, dict) and isinstance(b, dict):
            for key in sorted(set(a) | set(b)):
                if key not in a or key not in b:
                    differing.add(".".join((*path, key)))
                else:
                    walk(a[key], b[key], (*path, key))
        elif a != b:
            differing.add(".".join(path) or "candidate")

    walk(left_value, right_value, ())
    return sorted(differing)


def compare_candidates(
    left: list[dict[str, Any]],
    right: list[dict[str, Any]],
    left_manifest_sha256: str,
    right_manifest_sha256: str,
) -> tuple[str, list[str]]:
    """Compare candidate outputs only after confirming the manifest identity."""
    if left_manifest_sha256 != right_manifest_sha256:
        return "NOT_COMPARABLE", []
    left_by_id = {row["case_id"]: row for row in left}
    right_by_id = {row["case_id"]: row for row in right}
    if set(left_by_id) != set(right_by_id):
        return "DIFFERENT", sorted(
            {f"missing_case:{case_id}" for case_id in set(left_by_id) - set(right_by_id)}
            | {f"unexpected_case:{case_id}" for case_id in set(right_by_id) - set(left_by_id)}
        )

    differing: set[str] = set()
    for case_id in sorted(left_by_id):
        left_row = left_by_id[case_id]
        right_row = right_by_id[case_id]
        if left_row.get("origin") != right_row.get("origin"):
            differing.add("origin" if len(left_by_id) == 1 else f"{case_id}.origin")
        keys = differing_business_keys(left_row["facts"], right_row["facts"])
        differing.update(keys if len(left_by_id) == 1 else (f"{case_id}.{key}" for key in keys))
    return ("DIFFERENT", sorted(differing)) if differing else ("EQUAL", [])


def _case_metadata(root: Path, manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    metadata: dict[str, dict[str, Any]] = {}
    for manifest_case in manifest["cases"]:
        fixture = _load_object(_resolve_repo_file(root, manifest_case["input_path"]))
        expected = _load_object(_resolve_repo_file(root, manifest_case["expected_path"]))
        if "cases" in expected:
            expected_cases = expected["cases"]
            fixture_cases = {item["case_id"]: item for item in fixture.get("cases", [])}
            for expected_case in expected_cases:
                case_id = expected_case["case_id"]
                metadata[case_id] = {
                    "expected_root": expected,
                    "expected_case": expected_case,
                    "fixture": fixture,
                    "fixture_case": fixture_cases[case_id],
                    "manifest_case": manifest_case,
                }
        else:
            case_id = manifest_case["case_id"]
            metadata[case_id] = {
                "expected_root": expected,
                "expected_case": expected,
                "fixture": fixture,
                "fixture_case": fixture,
                "manifest_case": manifest_case,
            }
    return metadata


def _validate_expected_facts(
    candidates: list[dict[str, Any]], metadata: dict[str, dict[str, Any]]
) -> None:
    by_id = {row["case_id"]: row for row in candidates}
    for case_id, detail in metadata.items():
        facts = by_id[case_id]["facts"]
        expected_case = detail["expected_case"]
        expected_facts = expected_case["expected_facts"]
        if case_id in {"F1-S", "F2-S"}:
            fixture = detail["fixture"]
            if facts.get("source_exclusions") != [fixture["scope"]["invoice_exclusion"]]:
                raise ValueError(f"{case_id} did not preserve its fixture invoice exclusion text")
            invoice_scope = detail["expected_root"]["business_verdicts_by_scope"][
                "customer_charge_vs_invoice"
            ]
            if invoice_scope.get("in_scope") is not False:
                raise ValueError(f"{case_id} expected invoice scope must remain out of scope")
        for key, expected_value in expected_facts.items():
            if key == "known_provider_spend_basis":
                continue
            if key == "source_exclusions" and case_id in {"F1-S", "F2-S"}:
                continue
            if key not in facts:
                raise ValueError(f"{case_id} candidate is missing expected fact {key}")
            actual = facts[key]
            if key in _MONEY_SCALES and expected_value is not None:
                if Decimal(actual) != Decimal(expected_value):
                    raise ValueError(
                        f"{case_id} expected {key}={expected_value}, observed {actual}"
                    )
            elif actual != expected_value:
                raise ValueError(
                    f"{case_id} expected {key}={expected_value!r}, observed {actual!r}"
                )


def _expected_verdict(detail: dict[str, Any]) -> str:
    expected_case = detail["expected_case"]
    return str(expected_case["business_verdict"])


def _decision_report(
    row: dict[str, Any],
    detail: dict[str, Any],
    manifest_sha256: str,
    status: str,
    affected_business_keys: list[str],
    test_receipts: list[str],
) -> dict[str, Any]:
    expected_case = detail["expected_case"]
    expected_root = detail["expected_root"]
    fixture = detail["fixture"]
    fixture_case = detail["fixture_case"]
    scope = fixture_case.get("scope", expected_root.get("scope"))
    if not isinstance(scope, str):
        scope = str(detail["manifest_case"].get("source_scope", "bounded frozen fixture scope"))
    facts = row["facts"]
    decision = {
        "schema_version": "1",
        "origin": row["origin"],
        "run_id": f"p1.4-{row['case_id']}-{manifest_sha256[:12]}",
        "manifest_sha256": manifest_sha256,
        "scope": scope,
        "comparison_status": status,
        "business_verdict": _expected_verdict(detail) if status == "EQUAL" else "UNDETERMINED",
        "coverage_summary": str(detail["manifest_case"].get("source_scope", scope)),
        "source_exclusions": list(facts.get("source_exclusions", [])),
        "test_receipts": test_receipts,
        "unresolved_items": list(facts.get("unresolved_items", [])),
        "policy_version": fixture.get("price_policy", {}).get("price_policy_version"),
        "published_eligible": bool(expected_case.get("published_eligible", False))
        if status == "EQUAL"
        else False,
    }
    if affected_business_keys:
        decision["affected_business_keys"] = affected_business_keys
    return decision


def _validate_verification_decision(root: Path, decision: dict[str, Any]) -> None:
    try:
        import importlib

        jsonschema = importlib.import_module("jsonschema")
    except ImportError as exc:
        raise RuntimeError(
            "jsonschema from the locked test group is required to validate reports"
        ) from exc
    schema = _load_object(root / "contracts/jsonschema/verification_decision.v1.schema.json")
    jsonschema.validate(decision, schema)


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _case_rows(rows: list[dict[str, Any]], prefix: str) -> list[dict[str, Any]]:
    return [row for row in rows if row["case_id"].startswith(prefix)]


def _sql_candidates(
    connection: Any, fixture: dict[str, Any], *, bill_per_attempt: bool = False
) -> list[dict[str, Any]]:
    payload = json.dumps(fixture, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    records = connection.execute(
        "SELECT case_id, origin, facts FROM meterproof_reduce_fixture(%s::jsonb, %s) ORDER BY case_id",
        (payload, bill_per_attempt),
    ).fetchall()
    return [
        {"case_id": case_id, "origin": origin, "facts": facts} for case_id, origin, facts in records
    ]


def _all_sql_candidates(
    connection: Any, root: Path, manifest: dict[str, Any], *, bill_per_attempt: bool = False
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for entry in manifest["cases"]:
        fixture = _load_object(_resolve_repo_file(root, entry["input_path"]))
        rows.extend(_sql_candidates(connection, fixture, bill_per_attempt=bill_per_attempt))
    return sorted(rows, key=lambda row: row["case_id"])


def _run_mutations(
    connection: Any,
    root: Path,
    manifest: dict[str, Any],
    fixtures: dict[str, dict[str, Any]],
    baseline_sql: list[dict[str, Any]],
    baseline_oracle: list[dict[str, Any]],
    manifest_sha256: str,
) -> dict[str, Any]:
    mutation_results: dict[str, Any] = {}

    f1 = fixtures["F1-S"]
    m1_sql = _sql_candidates(connection, f1, bill_per_attempt=True)
    m1_oracle = replay_fixture(f1, case_id="F1-S")
    m1_status, m1_keys = compare_candidates(m1_sql, m1_oracle, manifest_sha256, manifest_sha256)
    if m1_status != "DIFFERENT" or m1_keys != ["billable_units", "customer_charge_usd"]:
        raise AssertionError(f"M1 expected exact DIFFERENT keys, got {m1_status} {m1_keys}")
    mutation_results["M1"] = {
        "comparison_status": m1_status,
        "business_verdict": "UNDETERMINED",
        "affected_business_keys": m1_keys,
        "sql_customer_charge_usd": m1_sql[0]["facts"]["customer_charge_usd"],
    }

    f3 = fixtures["F3"]
    m2_fixture = copy.deepcopy(f3)
    duplicate_case = next(
        case for case in m2_fixture["cases"] if case["case_id"] == "F3_DUPLICATE_DELIVERY"
    )
    duplicate = copy.deepcopy(
        next(
            receipt
            for receipt in duplicate_case["receipts"]
            if receipt["source_event_id"] == "invoice-event-line-dup"
        )
    )
    duplicate["source_receipt_id"] = "receipt-invoice-dup-delivery-M2"
    duplicate["first_observed_at"] = "2026-11-20T00:00:03Z"
    duplicate_case["receipts"].append(duplicate)
    m2_sql = _sql_candidates(connection, m2_fixture)
    m2_oracle = replay_fixture(m2_fixture)
    m2_status, m2_keys = compare_candidates(m2_sql, m2_oracle, manifest_sha256, manifest_sha256)
    baseline_f3_sql = _case_rows(baseline_sql, "F3_")
    baseline_f3_oracle = _case_rows(baseline_oracle, "F3_")
    if (
        m2_status != "EQUAL"
        or m2_keys
        or canonical_sha256(m2_sql) != canonical_sha256(baseline_f3_sql)
        or canonical_sha256(m2_oracle) != canonical_sha256(baseline_f3_oracle)
    ):
        raise AssertionError(
            "M2 duplicate source_event_id was not deduplicated to the baseline digest"
        )
    mutation_results["M2"] = {
        "comparison_status": m2_status,
        "business_verdict": "UNDETERMINED",
        "affected_business_keys": [],
        "sql_digest_matches_baseline": True,
        "oracle_digest_matches_baseline": True,
    }

    m3_fixture = copy.deepcopy(f3)
    late_case = next(
        case for case in m3_fixture["cases"] if case["case_id"] == "F3_LATE_LINE_EXCLUDED"
    )
    late_line = copy.deepcopy(
        next(
            receipt
            for receipt in late_case["receipts"]
            if receipt["source_event_id"] == "invoice-event-line-late"
        )
    )
    late_line["source_receipt_id"] = "receipt-invoice-late-correction-M3"
    late_line["source_event_id"] = "invoice-event-line-late-correction-M3"
    late_line["first_observed_at"] = "2026-12-04T00:00:00Z"
    late_line["invoice_amount_usd"] = "0.99"
    late_case["receipts"].append(late_line)
    m3_sql = _sql_candidates(connection, m3_fixture)
    m3_oracle = replay_fixture(m3_fixture)
    m3_status, m3_keys = compare_candidates(m3_sql, m3_oracle, manifest_sha256, manifest_sha256)
    m3_row = next(row for row in m3_sql if row["case_id"] == "F3_LATE_LINE_EXCLUDED")
    expected_exclusion = (
        "invoice-event-line-late-correction-M3: first_observed_at 2026-12-04T00:00:00Z "
        "is after source cut 2026-12-01T00:00:00Z"
    )
    if (
        m3_status != "EQUAL"
        or m3_keys
        or expected_exclusion not in m3_row["facts"]["source_exclusions"]
    ):
        raise AssertionError(f"M3 late correction control failed: {m3_status} {m3_keys}")
    mutation_results["M3"] = {
        "comparison_status": m3_status,
        "business_verdict": "UNDETERMINED",
        "affected_business_keys": [],
        "late_correction_excluded": True,
        "source_exclusions": m3_row["facts"]["source_exclusions"],
    }

    deterministic_sql = _all_sql_candidates(connection, root, manifest)
    deterministic_oracle = replay_manifest(root / _DEFAULT_MANIFEST, root)
    if canonical_sha256(deterministic_sql) != canonical_sha256(baseline_sql) or canonical_sha256(
        deterministic_oracle
    ) != canonical_sha256(baseline_oracle):
        raise AssertionError("M4 repeat of the frozen manifest changed a candidate digest")
    changed_sha = ("1" if manifest_sha256[0] == "0" else "0") + manifest_sha256[1:]
    m4_status, m4_keys = compare_candidates(
        deterministic_sql, deterministic_oracle, manifest_sha256, changed_sha
    )
    if m4_status != "NOT_COMPARABLE" or m4_keys:
        raise AssertionError(
            f"M4 changed manifest identity must be NOT_COMPARABLE, got {m4_status} {m4_keys}"
        )
    mutation_results["M4"] = {
        "comparison_status": m4_status,
        "business_verdict": "UNDETERMINED",
        "affected_business_keys": [],
        "same_manifest_digest": canonical_sha256(deterministic_sql),
        "changed_manifest_sha256": changed_sha,
    }
    return mutation_results


def run_replay(
    project_root: str | Path,
    manifest_path: str | Path,
    dsn: str,
    report_dir: str | Path,
    raw_dir: str | Path,
    *,
    include_mutations: bool = True,
) -> dict[str, Any]:
    root = Path(project_root).resolve(strict=True)
    manifest_file = _resolve_repo_file(root, manifest_path)
    report_path = Path(report_dir)
    if not report_path.is_absolute():
        report_path = root / report_path
    report_path = report_path.resolve()
    try:
        report_path.relative_to(root)
    except ValueError as exc:
        raise ValueError("decision reports must be written inside the repository") from exc
    raw_path = Path(raw_dir).resolve()
    if raw_path == root or root in raw_path.parents:
        raise ValueError("raw SQL/oracle outputs must be written outside the repository")

    manifest_sha256 = verify_manifest_sidecar(root, manifest_file)
    manifest = _load_object(manifest_file)
    metadata = _case_metadata(root, manifest)
    fixtures = {
        entry["case_id"]: _load_object(_resolve_repo_file(root, entry["input_path"]))
        for entry in manifest["cases"]
    }
    oracle_rows = sorted(replay_manifest(manifest_file, root), key=lambda row: row["case_id"])
    _validate_expected_facts(oracle_rows, metadata)

    try:
        import psycopg
    except ImportError as exc:
        raise RuntimeError(
            "psycopg from the locked db group is required to run the SQL reducer"
        ) from exc
    sql_path = root / "pipelines/sql_spike/reducer.sql"
    connection = psycopg.connect(dsn, autocommit=True)
    try:
        connection.execute(sql_path.read_text(encoding="utf-8"), prepare=False)
        sql_rows = _all_sql_candidates(connection, root, manifest)
        _validate_expected_facts(sql_rows, metadata)
        status, affected = compare_candidates(
            sql_rows, oracle_rows, manifest_sha256, manifest_sha256
        )
        if status != "EQUAL":
            raise AssertionError(f"frozen SQL/oracle replay differs: {status} {affected}")

        sql_by_id = {row["case_id"]: row for row in sql_rows}
        oracle_by_id = {row["case_id"]: row for row in oracle_rows}
        sql_raw_path = raw_path / "sql_candidates.json"
        oracle_raw_path = raw_path / "oracle_candidates.json"
        _write_json(sql_raw_path, sql_rows)
        _write_json(oracle_raw_path, oracle_rows)
        sql_raw_sha = hashlib.sha256(sql_raw_path.read_bytes()).hexdigest()
        oracle_raw_sha = hashlib.sha256(oracle_raw_path.read_bytes()).hexdigest()

        report_records: dict[str, dict[str, Any]] = {}
        digest_records: dict[str, dict[str, Any]] = {}
        for case_id in sorted(sql_by_id):
            sql_row = sql_by_id[case_id]
            oracle_row = oracle_by_id[case_id]
            sql_digest = canonical_sha256(sql_row)
            oracle_digest = canonical_sha256(oracle_row)
            if sql_digest != oracle_digest:
                raise AssertionError(f"canonical candidate digest differs for {case_id}")
            receipt_refs = [
                f"sql_output_sha256:{sql_raw_sha}",
                f"oracle_output_sha256:{oracle_raw_sha}",
                f"candidate_sha256:{sql_digest}",
            ]
            decision = _decision_report(
                oracle_row, metadata[case_id], manifest_sha256, "EQUAL", [], receipt_refs
            )
            _validate_verification_decision(root, decision)
            report_records[case_id] = decision
            digest_records[case_id] = {
                "schema": "meterproof.p1.spike-digests.v1",
                "case_id": case_id,
                "manifest_sha256": manifest_sha256,
                "sql_sha256": sql_digest,
                "oracle_sha256": oracle_digest,
                "comparison_status": "EQUAL",
            }

        if include_mutations:
            mutation_results = _run_mutations(
                connection,
                root,
                manifest,
                fixtures,
                sql_rows,
                oracle_rows,
                manifest_sha256,
            )
            _write_json(raw_path / "mutation_receipts.json", mutation_results)
        else:
            mutation_results = {}
    finally:
        connection.close()

    raw_path.mkdir(parents=True, exist_ok=True)
    _write_json(
        raw_path / "manifest_receipt.json",
        {
            "manifest_path": manifest_file.relative_to(root).as_posix(),
            "manifest_sha256": manifest_sha256,
            "request_use": "no provider requests in P1.4",
            "raw_sql_output": sql_raw_path.as_posix(),
            "raw_oracle_output": oracle_raw_path.as_posix(),
        },
    )
    report_path.mkdir(parents=True, exist_ok=True)
    for case_id, decision in report_records.items():
        filename = case_id.replace("/", "_")
        _write_json(report_path / f"{filename}_report.json", decision)
        _write_json(report_path / f"{filename}_digests.json", digest_records[case_id])
    return {
        "manifest_sha256": manifest_sha256,
        "case_count": len(report_records),
        "comparison_status": "EQUAL",
        "candidate_digests": {
            case_id: row["sql_sha256"] for case_id, row in digest_records.items()
        },
        "mutations": mutation_results,
        "report_dir": report_path.as_posix(),
        "raw_dir": raw_path.as_posix(),
    }


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    parser.add_argument("--manifest", type=Path, default=_DEFAULT_MANIFEST)
    parser.add_argument("--report-dir", type=Path, default=_DEFAULT_REPORT_DIR)
    parser.add_argument(
        "--raw-dir",
        type=Path,
        default=Path(os.environ.get("METERPROOF_SPIKE_OUTPUT_DIR", str(_DEFAULT_RAW_DIR))),
    )
    parser.add_argument("--dsn", default=os.environ.get("METERPROOF_SQL_DSN"))
    parser.add_argument("--skip-mutations", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if not args.dsn:
        print(
            "ERROR: set METERPROOF_SQL_DSN or pass --dsn for the local PostgreSQL service",
            file=sys.stderr,
        )
        return 2
    try:
        result = run_replay(
            args.project_root,
            args.manifest,
            args.dsn,
            args.report_dir,
            args.raw_dir,
            include_mutations=not args.skip_mutations,
        )
    except (
        OSError,
        ValueError,
        TypeError,
        AssertionError,
        RuntimeError,
        KeyError,
        IndexError,
        ArithmeticError,
    ) as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
