"""Offline evidence controls for route-specific expected-fact and bundle receipts."""

from __future__ import annotations

import pytest

from tools.meterproof.p7_bench_route_evidence import check_expected_facts


def test_route_expected_facts_match_only_the_selected_synthetic_scope() -> None:
    decision = {
        "oracle_rows": [
            {
                "origin": "SYNTHETIC",
                "case_id": "T02-TWO-ATTEMPTS",
                "facts": {
                    "billable_units": 1,
                    "known_provider_spend_usd": "0.020000000000",
                    "customer_charge_usd": "0.05",
                    "provider_generation_ids_counted": ["generation-b", "generation-a"],
                },
            }
        ]
    }
    check_expected_facts(
        case_id="t02-two-attempts",
        scope="T02-TWO-ATTEMPTS",
        expected={
            "billable_units": 1,
            "known_provider_spend_usd": "0.020000000000",
            "customer_charge_usd": "0.05",
            "provider_generation_ids_counted": ["generation-a", "generation-b"],
        },
        decision=decision,
    )


def test_route_expected_facts_reject_missing_generation_and_unknown_timeout_as_free() -> None:
    decision = {
        "oracle_rows": [
            {
                "origin": "SYNTHETIC",
                "case_id": "MP004-TIMEOUT",
                "facts": {
                    "known_provider_spend_usd": "0.000000000000",
                    "unresolved_items": ["timeout-att-1: UNKNOWN_PROVIDER_OUTCOME"],
                },
            }
        ]
    }
    with pytest.raises(RuntimeError, match="unresolved_items"):
        check_expected_facts(
            case_id="mp004-scope-b-timeout",
            scope="MP004-TIMEOUT",
            expected={
                "known_provider_spend_usd": "0.000000000000",
                "unresolved_items": [],
            },
            decision=decision,
        )
