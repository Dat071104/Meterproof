"""Manual reference structure and documented hand arithmetic, without reducers."""

import json
from pathlib import Path


def test_manual_reference_has_explicit_independent_answers():
    reference = json.loads(Path("tests/fault/p5_manual_reference.json").read_text())
    cases = {row["case_id"]: row for row in reference["cases"]}
    assert len(cases) >= 11
    assert cases["half-even"]["expected_facts"]["customer_charge_usd"] == "0.02"
    assert cases["two-attempts"]["expected_facts"]["known_provider_spend_usd"] == "0.021000000000"
    assert cases["truth-b"]["expected_facts"]["unresolved_items"] == []
    assert cases["truth-d"]["expected_facts"]["unresolved_items"]
    assert cases["admission-after-cut"]["expected_facts"]["billable_units"] == 1
    assert all(row["rule"] and row["receipts"] for row in cases.values())
