from __future__ import annotations

import importlib
from pathlib import Path
from typing import Any

import pytest

from tools.meterproof.p1_spike import (
    _validate_verification_decision,
    canonical_json_bytes,
    compare_candidates,
    differing_business_keys,
    verify_manifest_sidecar,
)

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "tests/fixtures/p1_sandbox/p1.3_manifest.json"


def test_frozen_manifest_sidecar_pins_every_source_and_expected_file() -> None:
    assert verify_manifest_sidecar(ROOT, MANIFEST) == (
        "2d92de93c10cd08b071309b5bb7a0593edbdd247bcb3d02bee14a3730245ae20"
    )


def test_canonical_json_uses_domain_d5_scales_sorted_keys_and_utf8() -> None:
    payload = {
        "run_id": "fixture",
        "facts": {
            "invoice_amount_usd": "0.05",
            "customer_charge_usd": "0.0500",
            "source_exclusions": ["évent-late", "event-a"],
        },
    }
    canonical = canonical_json_bytes(payload)
    assert canonical.decode("utf-8") == (
        '{"facts":{"customer_charge_usd":"0.05","invoice_amount_usd":"0.050000000000",'
        '"source_exclusions":["event-a","évent-late"]},"run_id":"fixture"}'
    )


def test_canonical_money_rejects_precision_loss() -> None:
    with pytest.raises(ValueError, match="exceeds its DOMAIN_SPEC D5 scale"):
        canonical_json_bytes({"invoice_amount_usd": "0.0000000000001"})


def test_m1_differs_on_exact_billable_and_charge_keys() -> None:
    oracle_facts: dict[str, Any] = {"billable_units": 1, "customer_charge_usd": "0.05"}
    mutant_facts: dict[str, Any] = {"billable_units": 2, "customer_charge_usd": "0.10"}
    oracle = [
        {
            "case_id": "F1-S",
            "origin": "SANDBOX",
            "facts": oracle_facts,
        }
    ]
    sql_mutant = [
        {
            "case_id": "F1-S",
            "origin": "SANDBOX",
            "facts": mutant_facts,
        }
    ]
    status, keys = compare_candidates(oracle, sql_mutant, "a" * 64, "a" * 64)
    assert status == "DIFFERENT"
    assert keys == ["billable_units", "customer_charge_usd"]
    assert differing_business_keys(oracle_facts, mutant_facts) == keys


def test_m4_changed_manifest_sha_is_not_comparable_not_mismatch() -> None:
    candidates = [{"case_id": "F1-S", "origin": "SANDBOX", "facts": {"billable_units": 1}}]
    status, keys = compare_candidates(candidates, candidates, "a" * 64, "b" * 64)
    assert status == "NOT_COMPARABLE"
    assert keys == []


def test_not_comparable_verification_decision_passes_frozen_schema() -> None:
    decision = {
        "schema_version": "1",
        "origin": "SANDBOX",
        "run_id": "p1.4-m4-test",
        "manifest_sha256": "a" * 64,
        "scope": "one frozen fixture",
        "comparison_status": "NOT_COMPARABLE",
        "business_verdict": "UNDETERMINED",
        "coverage_summary": "bounded P1.3 fixture",
        "source_exclusions": [],
        "test_receipts": ["M4 changed manifest identity"],
        "unresolved_items": [],
        "published_eligible": False,
    }
    _validate_verification_decision(ROOT, decision)

    mismatch = dict(decision, business_verdict="MISMATCH")
    jsonschema_exceptions: Any = importlib.import_module("jsonschema.exceptions")
    validation_error: Any = jsonschema_exceptions.ValidationError
    with pytest.raises(validation_error):
        _validate_verification_decision(ROOT, mismatch)
