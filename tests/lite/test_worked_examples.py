"""Worked-example fixture and store-parity tests for the Lite audit engine."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from products.lite import LITE_PACKAGE_VERSION
from products.lite.engine import audit_files
from products.lite.report import to_json_bytes

ROOT = Path(__file__).resolve().parents[2]
WORKED = ROOT / "tests" / "fixtures" / "lite" / "worked"
REPORTS = ROOT / "tests" / "fixtures" / "contracts" / "lite_audit_report"

CASES: list[tuple[str, int, tuple[str, ...]]] = [
    ("valid_verified_local_scope.json", 0, ()),
    ("valid_undetermined_timeout.json", 3, ()),
    ("valid_invoice_difference_plus_timeout.json", 3, ()),
    ("valid_orphan_billed_record.json", 3, ()),
    ("valid_verified_without_invoice.json", 0, ()),
    ("valid_incomplete_partial_invoice.json", 3, ("invoice",)),
    ("valid_mismatch.json", 2, ()),
    ("valid_out_of_period_link_excluded.json", 0, ()),
    ("valid_same_generation_duplicate.json", 0, ()),
    ("valid_cross_mechanism_conflict.json", 3, ()),
    ("valid_statusless_failure_then_success.json", 0, ()),
]


def _paths(case: str) -> tuple[Path, Path, Path, Path | None]:
    folder = WORKED / case
    provider = folder / "provider_records.csv"
    if not provider.exists():
        provider = folder / "provider_records.json"
    invoice = folder / "invoice.csv"
    return (
        folder / "app_logs.jsonl",
        provider,
        folder / "policy.json",
        invoice if invoice.exists() else None,
    )


def _run(case: str, partial: tuple[str, ...], backend: str) -> tuple[dict[str, Any], int]:
    app, provider, policy, invoice = _paths(case)
    return audit_files(
        app_logs_path=str(app),
        provider_records_path=str(provider),
        policy_path=str(policy),
        invoice_path=str(invoice) if invoice else None,
        partial=partial,
        origin="SYNTHETIC",
        store_backend=backend,
    )


def _comparable(report: dict[str, Any]) -> dict[str, Any]:
    copy = json.loads(json.dumps(report))
    copy.pop("generator_version", None)
    for item in copy["inputs"]:
        item.pop("sha256", None)
    for finding in copy["findings"]:
        finding.pop("summary", None)
        finding.pop("suggestion", None)
    return copy


@pytest.mark.parametrize(("name", "expected_exit", "partial"), CASES)
def test_worked_examples_match_l0_fixtures(
    name: str, expected_exit: int, partial: tuple[str, ...]
) -> None:
    case = name.removesuffix(".json")
    report, exit_code = _run(case, partial, "duckdb")
    fixture = json.loads((REPORTS / name).read_text(encoding="utf-8"))
    assert exit_code == expected_exit
    assert report["generator_version"] == f"meterproof-lite/{LITE_PACKAGE_VERSION}"
    assert _comparable(report) == _comparable(fixture)


@pytest.mark.parametrize(("name", "expected_exit", "partial"), CASES)
def test_worked_examples_store_parity_byte_identical(
    name: str, expected_exit: int, partial: tuple[str, ...]
) -> None:
    case = name.removesuffix(".json")
    duck_report, duck_exit = _run(case, partial, "duckdb")
    sqlite_report, sqlite_exit = _run(case, partial, "sqlite")
    assert duck_exit == sqlite_exit == expected_exit
    assert to_json_bytes(duck_report) == to_json_bytes(sqlite_report)
