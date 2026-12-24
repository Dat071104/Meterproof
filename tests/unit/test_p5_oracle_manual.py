"""Independent oracle must reproduce the handwritten reference, every fact field."""

import copy
import json
from pathlib import Path

import pytest

from independent_oracle import replay_fixture

REFERENCE = json.loads(Path("tests/fault/p5_manual_reference.json").read_text())
NOT_BILLED = copy.deepcopy(next(c for c in REFERENCE["cases"] if c["case_id"] == "unlinked"))
NOT_BILLED["case_id"] = "unlinked-not-billed"
NOT_BILLED["receipts"][0]["body"].update(
    outcome="PROVIDER_CONFIRMED_NOT_BILLED",
    known_provider_cost_usd=None,
    provider_amount_evidence_id=None,
)
NOT_BILLED["expected_facts"].update(
    known_provider_spend_usd="0.000000000000",
    unattributed_known_spend_usd="0.000000000000",
    provider_generation_ids_counted=[],
)


def _group_provider_scope(unit_price_usd: str) -> dict[str, list[str]]:
    scope: dict[str, list[str]] = {
        "expected_generation_ids": [],
        "expected_attempt_ids": [],
        "unknown_attempt_ids": [],
        "expected_logical_ids": [],
        "provider_receipt_ids": [],
        "expected_receipt_ids": [],
    }
    for case in REFERENCE["cases"]:
        if case["unit_price_usd"] != unit_price_usd:
            continue
        for row in case["receipts"]:
            body = row["body"]
            if body["source_kind"] == "PROVIDER":
                scope["provider_receipt_ids"].append(body["source_receipt_id"])
                if body.get("provider_generation_id"):
                    scope["expected_generation_ids"].append(body["provider_generation_id"])
            elif body.get("outcome") == "UNKNOWN_PROVIDER_OUTCOME" and body.get(
                "provider_attempt_id"
            ):
                scope["unknown_attempt_ids"].append(body["provider_attempt_id"])
    return scope


@pytest.mark.parametrize(
    "case", [*REFERENCE["cases"], NOT_BILLED], ids=lambda case: case["case_id"]
)
def test_oracle_matches_manual_reference(case):
    receipts = [row["body"] for row in case["receipts"]]
    result = replay_fixture(
        {
            "fixture_id": case["case_id"],
            "origin": "SYNTHETIC",
            "billing_period": REFERENCE["billing_period"],
            "price_policy": {
                "unit_price_usd": case["unit_price_usd"],
                "rounding_mode": "ROUND_HALF_EVEN",
            },
            "source_cut": {
                "rule": "include source receipts with first_observed_at <= as_known_at",
                "as_known_at": REFERENCE["as_known_at"],
            },
            "provider_scope": _group_provider_scope(case["unit_price_usd"]),
            "receipts": receipts,
            "pinned_cut": {
                "tenant_id": "manual-tenant",
                "origin": "SYNTHETIC",
                "attribution_policy": "earliest-admitted-app-receipt-v1",
                "receipt_ids": [r["source_receipt_id"] for r in receipts],
                "metadata_by_receipt_id": {
                    r["body"]["source_receipt_id"]: r["metadata"] for r in case["receipts"]
                },
            },
        },
        case_id=case["case_id"],
    )
    assert result[0]["facts"] == case["expected_facts"]
