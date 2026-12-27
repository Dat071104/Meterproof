"""Differential check against the reviewer-written independent reference."""

from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

from products.lite.adapters import AuditError
from products.lite.engine import audit_files
from products.lite.report import to_json_bytes
from tests.lite.independent_generator import generate_cases
from tests.lite.independent_reference import reference_audit
from tests.lite.support import app_header, provider_header

INDEPENDENT_CASES = 1000
INDEPENDENT_SEED = 20261225
STORE_SAMPLE_EVERY = 10
INVOICE_HEADER = [
    "schema_version",
    "invoice_id",
    "invoice_line_id",
    "period_start",
    "period_end",
    "timezone",
    "currency",
    "invoice_amount",
    "line_amount",
    "provider_generation_id",
    "provider",
    "model",
]


def _csv_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "True" if value else "False"
    return str(value)


def _write_case_files(case: dict[str, Any], folder: Path, use_csv: bool) -> dict[str, str]:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "policy.json").write_text(json.dumps(case["policy"]), encoding="utf-8")
    if use_csv:
        app_path = folder / "app.csv"
        with app_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(app_header()), lineterminator="\n")
            writer.writeheader()
            for row in case["app_rows"]:
                writer.writerow({key: _csv_value(row.get(key)) for key in app_header()})
        provider_path = folder / "provider.csv"
        with provider_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(provider_header()), lineterminator="\n")
            writer.writeheader()
            for row in case["provider_rows"]:
                writer.writerow({key: _csv_value(row.get(key)) for key in provider_header()})
    else:
        app_path = folder / "app.jsonl"
        app_path.write_text(
            "".join(json.dumps(row) + "\n" for row in case["app_rows"]),
            encoding="utf-8",
        )
        provider_path = folder / "provider.json"
        provider_path.write_text(json.dumps(case["provider_rows"]), encoding="utf-8")
    paths = {
        "app": str(app_path),
        "provider": str(provider_path),
        "policy": str(folder / "policy.json"),
    }
    if case["invoice_rows"] is not None:
        invoice_path = folder / "invoice.csv"
        with invoice_path.open("w", newline="", encoding="utf-8") as handle:
            inv_writer = csv.writer(handle)
            inv_writer.writerow(INVOICE_HEADER)
            for row in case["invoice_rows"]:
                inv_writer.writerow(
                    ["" if row.get(key) is None else row.get(key) for key in INVOICE_HEADER]
                )
        paths["invoice"] = str(invoice_path)
    return paths


def _engine_result(
    case: dict[str, Any], folder: Path, backend: str, use_csv: bool
) -> tuple[dict[str, Any], bytes | None]:
    paths = _write_case_files(case, folder, use_csv)
    try:
        report, code = audit_files(
            app_logs_path=paths["app"],
            provider_records_path=paths["provider"],
            policy_path=paths["policy"],
            invoice_path=paths.get("invoice"),
            partial=tuple(case["partial"]),
            origin="SYNTHETIC",
            store_backend=backend,
        )
    except AuditError as exc:
        return {"exit_code": 4, "error": str(exc)}, None
    except Exception as exc:  # noqa: BLE001 - test reports the exact failure with seed/case
        return {"exit_code": "CRASH", "error": f"{type(exc).__name__}: {exc}"}, None
    normalized = {
        "exit_code": code,
        "v": report["business_verdict"],
        "cov": {key: value for key, value in report["coverage"].items() if key != "exclusions"},
        "tot": report["totals"],
        "inp": {
            item["role"]: (item["rows_accepted"], item["rows_excluded"])
            for item in report["inputs"]
        },
        "f": sorted(
            (item["category"], item["severity"], tuple(item["source_ids"]))
            for item in report["findings"]
        ),
    }
    return normalized, to_json_bytes(report)


def _reference_result(case: dict[str, Any]) -> dict[str, Any]:
    result = reference_audit(
        case["policy"],
        case["app_rows"],
        case["provider_rows"],
        case["invoice_rows"],
        case["partial"],
    )
    if result["exit_code"] == 4:
        return result
    return {
        "exit_code": result["exit_code"],
        "v": result["business_verdict"],
        "cov": {key: value for key, value in result["coverage"].items() if key != "exclusions"},
        "tot": result["totals"],
        "inp": {
            role: (counts["rows_accepted"], counts["rows_excluded"])
            for role, counts in result["inputs"].items()
        },
        "f": sorted(
            (category, severity, tuple(ids)) for category, severity, ids in result["findings"]
        ),
    }


def _structural_signature(case: dict[str, Any]) -> str:
    fields = (
        "logical_request_id",
        "provider_attempt_id",
        "provider_generation_id",
        "source_receipt_id",
        "source_event_id",
        "invoice_id",
        "invoice_line_id",
        "provider",
        "model",
    )
    values: dict[str, list[Any]] = {field: [] for field in fields}
    for row in (case["app_rows"] or []) + (case["provider_rows"] or []):
        for field in fields:
            if row.get(field) is not None:
                values[field].append(row[field])
    for row in case["invoice_rows"] or []:
        for field in fields:
            if row.get(field) is not None:
                values[field].append(row[field])
    mapping: dict[tuple[str, Any], str] = {}
    for field in fields:
        for index, value in enumerate(sorted(set(values[field]), key=str)):
            mapping[(field, value)] = f"{field[:3].upper()}{index}"

    def renamed(rows: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
        if rows is None:
            return []
        result = []
        for row in rows:
            item = dict(row)
            for field in fields:
                value = item.get(field)
                if value is not None:
                    item[field] = mapping[(field, value)]
            result.append(item)
        return sorted(result, key=lambda item: json.dumps(item, sort_keys=True, default=str))

    payload = {
        "policy": case["policy"],
        "app_rows": renamed(case["app_rows"]),
        "provider_rows": renamed(case["provider_rows"]),
        "invoice_rows": None if case["invoice_rows"] is None else renamed(case["invoice_rows"]),
        "partial": sorted(case["partial"]),
    }
    raw = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _reason_family(text: str) -> str:
    lowered = text.lower()
    if "unsupported_schema_version" in lowered or "unsupported schema_version" in lowered:
        return "schema_version"
    if "fractional seconds" in lowered or "submicrosecond" in lowered:
        return "submicrosecond_precision"
    if (
        "ambiguous_offset" in lowered
        or "ambiguous rfc" in lowered
        or "naive_timestamp" in lowered
        or "invalid_timestamp" in lowered
        or "timestamp" in lowered
    ):
        return "timestamp"
    if "effective_window" in lowered or "effective window" in lowered:
        return "effective_window"
    if "timezone" in lowered:
        return "timezone"
    if "partial" in lowered:
        return "partial"
    if "rounding" in lowered:
        return "rounding"
    if "currency" in lowered:
        return "currency"
    if (
        "differing logical_request_id" in lowered
        or "success and failure" in lowered
        or "multiple_logical_requests" in lowered
        or "success_and_failure" in lowered
    ):
        return "attempt_conflict"
    if "period_start must precede period_end" in lowered or "invalid_period_order" in lowered:
        return "period_order"
    if (
        lowered.startswith("provider_records")
        or "provider_records" in lowered
        or "provider[" in lowered
    ) and (
        "conflicting value" in lowered
        or "duplicate source_receipt_id" in lowered
        or "provider_generation_conflict" in lowered
        or "provider_duplicate_content_conflict" in lowered
    ):
        return "provider_conflict"
    if (lowered.startswith("invoice") or "invoice[" in lowered) and (
        "conflicting_invoice_amount" in lowered
        or "invoice_duplicate" in lowered
        or "duplicate line identity" in lowered
        or "differing invoice_amount" in lowered
        or "conflicting invoice period" in lowered
    ):
        return "invoice_conflict"
    if "app_duplicate_content_conflict" in lowered or "app_receipt_two_events" in lowered:
        return "app_identity_conflict"
    if (lowered.startswith("app_logs") or "app[" in lowered) and (
        "duplicate source_event_id" in lowered or "two source_event_id" in lowered
    ):
        return "app_identity_conflict"
    if "provider" in lowered and (
        "conflicting value" in lowered
        or "provider_generation_conflict" in lowered
        or "provider_duplicate_content_conflict" in lowered
    ):
        return "provider_conflict"
    if (
        "http_status" in lowered
        or "invalid_int" in lowered
        or "latency_ms" in lowered
        or "integer" in lowered
    ):
        return "integer_field"
    if (
        "money" in lowered
        or "cost" in lowered
        or "invoice_amount" in lowered
        or "invoice amount" in lowered
        or "negative_money" in lowered
    ):
        return "money"
    if (
        "duplicate" in lowered
        or "conflicting" in lowered
        or "conflict" in lowered
        or "two_events" in lowered
        or "two events" in lowered
    ):
        return "duplicate_or_conflict"
    if "outcome" in lowered:
        return "outcome"
    return "other"


def test_independent_differential_1000_cases_store_sample_and_coverage(
    tmp_path: Path,
) -> None:
    cases = generate_cases(INDEPENDENT_CASES, seed=INDEPENDENT_SEED)
    verdicts: Counter[str] = Counter()
    categories: Counter[str] = Counter()
    exit4_cases = 0
    store_checked = 0
    csv_cases = 0
    reason_pairs: Counter[tuple[str, str]] = Counter()
    reason_mismatch_examples: list[str] = []
    structural_signatures = {_structural_signature(case) for case in cases}
    workdir = tmp_path / "case"
    for index, case in enumerate(cases):
        seed_message = (
            f"seed={INDEPENDENT_SEED} case_index={index} case={json.dumps(case, default=str)}"
        )
        use_csv = index % 2 == 0
        if use_csv:
            csv_cases += 1
        engine_result, report_bytes = _engine_result(case, workdir, "sqlite", use_csv)
        reference_result = _reference_result(case)

        if engine_result["exit_code"] == 4 and reference_result["exit_code"] == 4:
            exit4_cases += 1
            engine_reason = str(engine_result.get("error", ""))
            reference_reason = str(reference_result.get("error", ""))
            engine_family = _reason_family(engine_reason)
            reference_family = _reason_family(reference_reason)
            reason_pairs[(engine_family, reference_family)] += 1
            if engine_family != reference_family:
                reason_mismatch_examples.append(
                    f"{seed_message} engine={engine_reason} reference={reference_reason}"
                )
        elif engine_result["exit_code"] == 4 or reference_result["exit_code"] == 4:
            assert False, (
                f"exit mismatch: {seed_message}\n"
                f"engine={engine_result}\nreference={reference_result}"
            )
        else:
            assert engine_result == reference_result, (
                f"engine/reference mismatch: {seed_message}\n"
                f"engine={engine_result}\nreference={reference_result}"
            )
            verdicts[engine_result["v"]] += 1
            for finding in engine_result["f"]:
                categories[finding[0]] += 1

        if index % STORE_SAMPLE_EVERY == 0:
            duck_result, duck_bytes = _engine_result(case, workdir, "duckdb", use_csv)
            assert duck_result == engine_result, (
                f"DuckDB/SQLite result mismatch: {seed_message}\n"
                f"duckdb={duck_result}\nsqlite={engine_result}"
            )
            if report_bytes is not None and duck_bytes is not None:
                assert duck_bytes == report_bytes, f"store bytes differ: {seed_message}"
            store_checked += 1

    expected_verdicts = {
        "VERIFIED_LOCAL_SCOPE",
        "MISMATCH",
        "INCOMPLETE",
        "UNDETERMINED",
    }
    expected_categories = {
        "invoice_difference",
        "unlinked_timeout",
        "unlinked_attempt",
        "unattributed_provider_spend",
        "conflicting_link",
        "multiple_generations",
        "coverage_gap",
        "outcome_normalized",
        "duplicate_ignored",
        "unlinked_not_billed",
    }
    assert set(verdicts) == expected_verdicts, verdicts
    assert set(categories) == expected_categories, categories
    assert exit4_cases > 0
    assert store_checked >= 100
    assert csv_cases >= 450
    print("independent_cases", len(cases))
    print("csv_cases", csv_cases)
    print("structurally_distinct_cases", len(structural_signatures))
    print("verdicts", dict(verdicts))
    print("categories", dict(categories))
    print("exit4_cases", exit4_cases)
    print("exit4_reason_pairs", dict(reason_pairs))
    print("exit4_reason_mismatches", len(reason_mismatch_examples))
    for example in reason_mismatch_examples:
        print("exit4_reason_mismatch_example", example)
    print("store_sample_checked", store_checked)
    # Exit-4 reason mismatches are counted and printed for review; both sides must still exit 4.
