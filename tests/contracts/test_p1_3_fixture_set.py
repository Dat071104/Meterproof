from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import jsonschema  # type: ignore[import-untyped]
import pytest

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures"
SANDBOX = FIXTURES / "p1_sandbox"
SOURCE_RECEIPT_SCHEMA = json.loads(
    (ROOT / "contracts" / "jsonschema" / "source_receipt.v1.schema.json").read_text(
        encoding="utf-8"
    )
)
VALIDATOR_TYPE = jsonschema.validators.validator_for(SOURCE_RECEIPT_SCHEMA)
RECEIPT_VALIDATOR = VALIDATOR_TYPE(
    SOURCE_RECEIPT_SCHEMA,
    format_checker=jsonschema.FormatChecker(),
)
MANIFEST_SHA = SANDBOX / "P1.3_MANIFEST.sha256"


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)
    assert isinstance(value, dict)
    return value


def sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def manifest_entries() -> dict[str, str]:
    entries: dict[str, str] = {}
    for line in MANIFEST_SHA.read_text(encoding="utf-8").splitlines():
        digest, relative = line.split("  ", maxsplit=1)
        entries[relative] = digest
    return entries


def iter_fixture_receipts(case: dict[str, Any]) -> list[dict[str, Any]]:
    receipts = case.get("receipts")
    assert isinstance(receipts, list)
    assert all(isinstance(receipt, dict) for receipt in receipts)
    return receipts


def test_p1_3_fixture_manifest_pins_sources_fixtures_and_expected_json() -> None:
    entries = manifest_entries()
    manifest = read_json(SANDBOX / "p1.3_manifest.json")
    cases = manifest["cases"]
    assert isinstance(cases, list)
    assert {case["case_id"] for case in cases} == {"F1-S", "F2-S", "F3"}

    referenced_paths = {item["path"] for item in manifest["source_inputs"]} | {
        case[field] for case in cases for field in ("input_path", "expected_path")
    }
    assert referenced_paths <= entries.keys()
    assert "tests/fixtures/contracts/F3_invoice_late_duplicate_wrong.json" in entries

    for relative_path, expected_digest in entries.items():
        resolved = (ROOT / relative_path).resolve()
        assert resolved.is_relative_to(ROOT.resolve())
        assert sha256_bytes(resolved.read_bytes()) == expected_digest

    for source in manifest["source_inputs"]:
        assert entries[source["path"]] == source["sha256"]
    for case in cases:
        assert entries[case["input_path"]] == case["input_sha256"]
        assert entries[case["expected_path"]] == case["expected_sha256"]


def test_p1_3_records_are_schema_valid_and_keep_origin_per_case() -> None:
    cases = (
        ("P1.3_F1-S.json", "SANDBOX"),
        ("P1.3_F2-S.json", "SANDBOX"),
    )
    for filename, expected_origin in cases:
        fixture = read_json(SANDBOX / filename)
        assert fixture["origin"] == expected_origin
        assert fixture["redaction_status"] == "SANITIZED"
        for receipt in fixture["receipts"]:
            RECEIPT_VALIDATOR.validate(receipt)
            assert receipt["origin"] == expected_origin

    synthetic_f3 = read_json(FIXTURES / "contracts" / "F3_invoice_late_duplicate_wrong.json")
    assert synthetic_f3["origin"] == "SYNTHETIC"
    for case in synthetic_f3["cases"]:
        for receipt in iter_fixture_receipts(case):
            RECEIPT_VALIDATOR.validate(receipt)
            assert receipt["origin"] == "SYNTHETIC"


def test_f1_s_two_confirmed_attempts_count_one_billable_request() -> None:
    fixture = read_json(SANDBOX / "P1.3_F1-S.json")
    expected = read_json(SANDBOX / "expected_P1.3_F1-S.json")
    receipts = fixture["receipts"]
    app_successes = [
        receipt
        for receipt in receipts
        if receipt["source_kind"] == "APP" and receipt["outcome"] == "APP_OBSERVED_SUCCESS"
    ]
    provider_receipts = [receipt for receipt in receipts if receipt["source_kind"] == "PROVIDER"]
    logical_ids = {receipt["logical_request_id"] for receipt in app_successes}
    spend = sum(
        (Decimal(receipt["known_provider_cost_usd"]) for receipt in provider_receipts),
        Decimal(0),
    )

    assert len(app_successes) == 2
    assert len(logical_ids) == 1
    assert len({receipt["provider_attempt_id"] for receipt in provider_receipts}) == 2
    assert len({receipt["provider_generation_id"] for receipt in provider_receipts}) == 2
    assert all(receipt["outcome"] == "PROVIDER_CONFIRMED_BILLED" for receipt in provider_receipts)
    assert spend == Decimal(expected["expected_facts"]["known_provider_spend_usd"]) == Decimal(0)
    assert expected["expected_facts"]["billable_units"] == 1
    assert expected["expected_facts"]["customer_charge_usd"] == "0.05"
    assert expected["comparison_status"] == "EQUAL"
    assert expected["business_verdict"] == "VERIFIED"
    assert expected["expected_facts"]["unresolved_items"] == []


def test_f2_s_timeout_is_unknown_and_never_zero_cost() -> None:
    fixture = read_json(SANDBOX / "P1.3_F2-S.json")
    expected = read_json(SANDBOX / "expected_P1.3_F2-S.json")
    app_unknowns = [
        receipt
        for receipt in fixture["receipts"]
        if receipt["source_kind"] == "APP" and receipt["outcome"] == "UNKNOWN_PROVIDER_OUTCOME"
    ]

    assert len(app_unknowns) == 1
    assert app_unknowns[0]["provider_generation_id"] is None
    assert all(receipt["source_kind"] != "PROVIDER" for receipt in fixture["receipts"])
    assert expected["expected_facts"]["known_provider_spend_usd"] == "0"
    assert expected["business_verdicts_by_scope"]["provider_spend"]["business_verdict"] == (
        "UNDETERMINED"
    )
    assert len(expected["expected_facts"]["unresolved_items"]) == 1
    assert "not zero" in expected["business_verdicts_by_scope"]["provider_spend"]["reason"]


def test_f3_synthetic_invoice_truth_tables_preserve_duplicate_late_and_wrong_cases() -> None:
    source = read_json(FIXTURES / "contracts" / "F3_invoice_late_duplicate_wrong.json")
    expected = read_json(SANDBOX / "expected_P1.3_F3.json")
    source_cases = {case["case_id"]: case for case in source["cases"]}
    expected_cases = {case["case_id"]: case for case in expected["cases"]}
    assert set(expected_cases) == set(source_cases)
    assert expected["origin"] == "SYNTHETIC"

    duplicate = expected_cases["F3_DUPLICATE_DELIVERY"]
    duplicate_ids = [
        receipt["source_event_id"]
        for receipt in source_cases["F3_DUPLICATE_DELIVERY"]["receipts"]
        if receipt["source_kind"] == "INVOICE"
    ]
    assert duplicate_ids == ["invoice-event-line-dup", "invoice-event-line-dup"]
    assert duplicate["expected_facts"]["counted_invoice_source_event_ids"] == [
        "invoice-event-line-dup"
    ]
    assert duplicate["comparison_status"] == "EQUAL"
    assert duplicate["business_verdict"] == "VERIFIED"

    late = expected_cases["F3_LATE_LINE_EXCLUDED"]
    assert len(late["expected_facts"]["source_exclusions"]) == 1
    assert (
        "first_observed_at 2026-12-03T00:00:00Z" in late["expected_facts"]["source_exclusions"][0]
    )
    assert late["comparison_status"] == "EQUAL"
    assert late["business_verdict"] == "VERIFIED"

    wrong = expected_cases["F3_WRONG_INVOICE_AMOUNT"]
    assert wrong["expected_facts"]["invoice_delta"] == "-0.01"
    assert wrong["comparison_status"] == "EQUAL"
    assert wrong["business_verdict"] == "MISMATCH"
    assert all(
        case["expected_facts"]["known_provider_spend_usd"] is None
        for case in expected_cases.values()
    )


def test_manifest_negative_control_rejects_one_byte_mutation(tmp_path: Path) -> None:
    fixture = SANDBOX / "P1.3_F1-S.json"
    expected_digest = manifest_entries()["tests/fixtures/p1_sandbox/P1.3_F1-S.json"]
    mutated_copy = tmp_path / fixture.name
    mutated_copy.write_bytes(fixture.read_bytes() + b"x")

    assert sha256_bytes(fixture.read_bytes()) == expected_digest
    assert sha256_bytes(mutated_copy.read_bytes()) != expected_digest


def test_source_schema_negative_control_rejects_billed_receipt_without_amount_evidence() -> None:
    fixture = read_json(SANDBOX / "P1.3_F1-S.json")
    billed = next(
        receipt for receipt in fixture["receipts"] if receipt["source_kind"] == "PROVIDER"
    )
    invalid_receipt = dict(billed)
    invalid_receipt.pop("provider_amount_evidence_id")

    with pytest.raises(jsonschema.ValidationError):
        RECEIPT_VALIDATOR.validate(invalid_receipt)
