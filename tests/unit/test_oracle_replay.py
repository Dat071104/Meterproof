from __future__ import annotations

import copy
import hashlib
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from independent_oracle import replay_fixture, replay_manifest

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "tests/fixtures/p1_sandbox/p1.3_manifest.json"
MONEY_FIELDS = {
    "customer_charge_usd",
    "known_provider_spend_usd",
    "invoice_amount_usd",
    "invoice_delta",
    "unattributed_known_spend_usd",
}


def test_manifest_candidates_match_frozen_expected_facts() -> None:
    candidates = {item["case_id"]: item for item in replay_manifest(MANIFEST, ROOT)}
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))

    assert set(candidates) == {
        "F1-S",
        "F2-S",
        "F3_DUPLICATE_DELIVERY",
        "F3_LATE_LINE_EXCLUDED",
        "F3_WRONG_INVOICE_AMOUNT",
    }
    for manifest_case in manifest["cases"]:
        expected = json.loads((ROOT / manifest_case["expected_path"]).read_text(encoding="utf-8"))
        case_id = manifest_case["case_id"]
        if case_id in {"F1-S", "F2-S"}:
            fixture = json.loads((ROOT / manifest_case["input_path"]).read_text(encoding="utf-8"))
            assert candidates[case_id]["facts"]["source_exclusions"] == [
                fixture["scope"]["invoice_exclusion"]
            ]
            invoice_explanation = expected["business_verdicts_by_scope"][
                "customer_charge_vs_invoice"
            ]
            assert invoice_explanation["in_scope"] is False
            assert "No invoice" in invoice_explanation["reason"]

        if "cases" in expected:
            expected_cases = expected["cases"]
        else:
            expected_cases = [
                {
                    "case_id": case_id,
                    "expected_facts": expected["expected_facts"],
                }
            ]
        for expected_case in expected_cases:
            actual_facts = candidates[expected_case["case_id"]]["facts"]
            for key, expected_value in expected_case["expected_facts"].items():
                if key == "known_provider_spend_basis":
                    continue
                assert key in actual_facts, f"{expected_case['case_id']}: missing {key}"
                actual_value = actual_facts[key]
                if key == "source_exclusions" and expected_case["case_id"] in {"F1-S", "F2-S"}:
                    continue
                if key in MONEY_FIELDS and expected_value is not None:
                    assert Decimal(actual_value) == Decimal(expected_value)
                else:
                    assert actual_value == expected_value


def test_duplicate_source_event_is_counted_once_and_receipt_order_is_irrelevant() -> None:
    fixture_path = ROOT / "tests/fixtures/contracts/F3_invoice_late_duplicate_wrong.json"
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    original = replay_fixture(fixture)

    shuffled = copy.deepcopy(fixture)
    for case in shuffled["cases"]:
        case["receipts"].reverse()
    shuffled["cases"].reverse()
    assert replay_fixture(shuffled) == original

    duplicate_case = next(
        candidate for candidate in original if candidate["case_id"] == "F3_DUPLICATE_DELIVERY"
    )
    assert duplicate_case["facts"]["counted_invoice_source_event_ids"] == ["invoice-event-line-dup"]
    assert duplicate_case["facts"]["invoice_amount_usd"] == "0.050000000000"

    without_redelivery = copy.deepcopy(fixture)
    without_redelivery["cases"][0]["receipts"].pop()
    assert replay_fixture(without_redelivery) == original


def test_late_receipt_is_excluded_at_the_frozen_knowledge_cut() -> None:
    fixture_path = ROOT / "tests/fixtures/contracts/F3_invoice_late_duplicate_wrong.json"
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    candidates = replay_fixture(fixture)
    late_case = next(
        candidate for candidate in candidates if candidate["case_id"] == "F3_LATE_LINE_EXCLUDED"
    )

    assert late_case["facts"]["source_exclusions"] == [
        (
            "invoice-event-line-late: first_observed_at 2026-12-03T00:00:00Z "
            "is after source cut 2026-12-01T00:00:00Z"
        )
    ]
    assert late_case["facts"]["invoice_amount_usd"] == "0.050000000000"


def test_manifest_rejects_a_changed_pinned_input(tmp_path: Path) -> None:
    (tmp_path / "source.json").write_text('{"value":1}', encoding="utf-8")
    (tmp_path / "expected.json").write_text("{}", encoding="utf-8")
    manifest = {
        "source_inputs": [],
        "cases": [
            {
                "case_id": "case-1",
                "input_path": "source.json",
                "input_sha256": "0" * 64,
                "expected_path": "expected.json",
                "expected_sha256": hashlib.sha256(
                    (tmp_path / "expected.json").read_bytes()
                ).hexdigest(),
            }
        ],
    }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        replay_manifest(manifest_path, tmp_path)


def test_money_inputs_reject_binary_float() -> None:
    fixture_path = ROOT / "tests/fixtures/p1_sandbox/P1.3_F1-S.json"
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    fixture["price_policy"]["unit_price_usd"] = 0.05

    with pytest.raises(TypeError, match="decimal string"):
        replay_fixture(fixture)


@pytest.mark.parametrize("amount", ["01.00", "1e-2", "-0.01", "1." + "0" * 13])
def test_money_inputs_follow_frozen_decimal_representation(amount: str) -> None:
    fixture_path = ROOT / "tests/fixtures/p1_sandbox/P1.3_F1-S.json"
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    fixture["price_policy"]["unit_price_usd"] = amount

    with pytest.raises(ValueError, match="v1 decimal representation"):
        replay_fixture(fixture)


def test_oracle_all_out_of_period_and_late_only_invoice_scope() -> None:
    base: dict[str, Any] = {
        "origin": "SYNTHETIC",
        "fixture_id": "S1-ORACLE",
        "billing_period": {
            "billing_period_id": "2026-11-01_UTC",
            "start": "2026-11-01T00:00:00Z",
            "end": "2026-12-01T00:00:00Z",
            "time_zone": "UTC",
        },
        "price_policy": {
            "price_policy_version": "demo-v1",
            "unit_price_usd": "0.05",
            "currency": "USD",
            "rounding_mode": "ROUND_HALF_EVEN",
        },
        "source_cut": {
            "as_known_at": "2026-12-01T00:00:00Z",
            "rule": "include source receipts with first_observed_at <= as_known_at",
        },
        "receipts": [
            {
                "schema_version": "1",
                "source_receipt_id": "r-app",
                "source_event_id": "e-app",
                "origin": "SYNTHETIC",
                "source_kind": "APP",
                "tenant_id": "t1",
                "logical_request_id": "l1",
                "provider_attempt_id": "a1",
                "provider_generation_id": None,
                "occurred_at": "2026-11-15T10:00:00Z",
                "first_observed_at": "2026-11-15T10:00:01Z",
                "outcome": "APP_OBSERVED_SUCCESS",
                "known_provider_cost_usd": None,
                "provider_amount_evidence_id": None,
                "billing_period_id": "2026-11-01_UTC",
                "source_reference": None,
                "redaction_status": "SANITIZED",
            },
            {
                "schema_version": "1",
                "source_receipt_id": "r-inv",
                "source_event_id": "e-inv",
                "origin": "SYNTHETIC",
                "source_kind": "INVOICE",
                "tenant_id": "t1",
                "logical_request_id": None,
                "provider_attempt_id": None,
                "provider_generation_id": None,
                "occurred_at": "2026-12-01T00:00:00Z",
                "first_observed_at": "2026-11-20T00:00:01Z",
                "outcome": "INVOICE_OBSERVED",
                "known_provider_cost_usd": None,
                "provider_amount_evidence_id": None,
                "billing_period_id": "2026-11-01_UTC",
                "source_reference": "inv-1",
                "redaction_status": "SANITIZED",
                "invoice_amount_usd": "0.05",
            },
        ],
    }
    in_cut_out_of_period = replay_fixture(copy.deepcopy(base))[0]["facts"]
    assert in_cut_out_of_period["invoice_amount_usd"] == "0.000000000000"
    assert in_cut_out_of_period["invoice_delta"] == "-0.050000000000"
    assert in_cut_out_of_period["counted_invoice_source_event_ids"] == []

    late_only = copy.deepcopy(base)
    late_only["receipts"][1]["first_observed_at"] = "2026-12-02T00:00:00Z"
    late_facts = replay_fixture(late_only)[0]["facts"]
    assert late_facts["invoice_amount_usd"] is None
    assert late_facts["invoice_delta"] is None
    assert "counted_invoice_source_event_ids" not in late_facts


def test_oracle_pinned_cut_reports_post_cut_exclusions() -> None:
    fixture_path = ROOT / "tests/fixtures/contracts/F3_invoice_late_duplicate_wrong.json"
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    late_case = next(
        case for case in fixture["cases"] if case["case_id"] == "F3_LATE_LINE_EXCLUDED"
    )
    fixture["cases"] = [late_case]
    pinned_ids = [
        r["source_receipt_id"]
        for r in late_case["receipts"]
        if r["first_observed_at"] <= fixture["source_cut"]["as_known_at"]
    ]
    assert len(pinned_ids) < len(late_case["receipts"])
    fixture["pinned_cut"] = {
        "as_known_at": fixture["source_cut"]["as_known_at"],
        "receipt_ids": pinned_ids,
        "attribution_policy": "earliest-admitted-app-receipt-v1",
        "tenant_id": "demo-tenant",
        "origin": "SYNTHETIC",
        "metadata_by_receipt_id": {},
    }

    rows = replay_fixture(fixture)
    assert len(rows) == 1
    assert any("is after source cut" in item for item in rows[0]["facts"]["source_exclusions"])


@pytest.mark.parametrize("outcome", ["APP_OBSERVED_SUCCESS", "UNKNOWN_PROVIDER_OUTCOME"])
def test_oracle_empty_declared_provider_scope_emits_null_spend(outcome: str) -> None:
    fixture: dict[str, Any] = {
        "origin": "SYNTHETIC",
        "fixture_id": f"D-A3-7-{outcome}",
        "billing_period": {
            "billing_period_id": "2026-11-01_UTC",
            "start": "2026-11-01T00:00:00Z",
            "end": "2026-12-01T00:00:00Z",
            "time_zone": "UTC",
        },
        "price_policy": {
            "price_policy_version": "demo-v1",
            "unit_price_usd": "0.05",
            "currency": "USD",
            "rounding_mode": "ROUND_HALF_EVEN",
        },
        "source_cut": {
            "as_known_at": "2026-12-01T00:00:00Z",
            "rule": "include source receipts with first_observed_at <= as_known_at",
        },
        "provider_scope": {
            "expected_generation_ids": [],
            "expected_attempt_ids": [],
            "unknown_attempt_ids": [],
            "expected_logical_ids": [],
            "provider_receipt_ids": [],
            "expected_receipt_ids": [],
        },
        "receipts": [
            {
                "schema_version": "1",
                "source_receipt_id": "r-app",
                "source_event_id": "e-app",
                "origin": "SYNTHETIC",
                "source_kind": "APP",
                "tenant_id": "t1",
                "logical_request_id": "l1",
                "provider_attempt_id": "a1",
                "provider_generation_id": None,
                "occurred_at": "2026-11-15T10:00:00Z",
                "first_observed_at": "2026-11-15T10:00:01Z",
                "outcome": outcome,
                "known_provider_cost_usd": None,
                "provider_amount_evidence_id": None,
                "billing_period_id": "2026-11-01_UTC",
                "source_reference": None,
                "redaction_status": "SANITIZED",
            }
        ],
    }
    facts = replay_fixture(fixture)[0]["facts"]
    assert facts["known_provider_spend_usd"] is None
    assert "unattributed_known_spend_usd" not in facts
    assert "provider_generation_ids_counted" not in facts
    fixture["pinned_cut"] = {
        "as_known_at": "2026-12-01T00:00:00Z",
        "receipt_ids": ["r-app"],
        "attribution_policy": "earliest-admitted-app-receipt-v1",
        "tenant_id": "t1",
        "origin": "SYNTHETIC",
        "metadata_by_receipt_id": {},
    }
    pinned_facts = replay_fixture(fixture)[0]["facts"]
    assert pinned_facts["known_provider_spend_usd"] is None
    assert "unattributed_known_spend_usd" not in pinned_facts
    assert "provider_generation_ids_counted" not in pinned_facts
