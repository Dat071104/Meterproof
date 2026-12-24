"""Namespace isolation preserves references and never mutates the manual input."""

import json
from pathlib import Path

from tools.meterproof.p5_manual import namespace_cases


def test_manual_namespace_preserves_cross_period_correlation():
    cases = json.loads(Path("tests/fault/p5_manual_reference.json").read_text())["cases"]
    original = json.dumps(cases, sort_keys=True)
    result = namespace_cases(cases, "isolated")
    correlated = next(c for c in result if c["case_id"] == "truth-b")
    app, provider = correlated["receipts"]
    assert app["body"]["provider_generation_id"] == provider["body"]["provider_generation_id"]
    assert app["metadata"]["provider_account_ref"] == provider["metadata"]["provider_account_ref"]
    assert correlated["expected_facts"]["provider_generation_ids_counted"] == [
        provider["body"]["provider_generation_id"]
    ]
    assert correlated["expected_facts"]["known_provider_spend_usd"] == "0.012000000000"
    assert json.dumps(cases, sort_keys=True) == original
