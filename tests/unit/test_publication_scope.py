"""Invoice admission uses the requested case regardless of row order."""

import pytest

from core.publication.verification import invoice_matches


@pytest.mark.parametrize("reverse", [False, True])
def test_invoice_gate_selects_scope(reverse):
    rows = [
        {
            "case_id": "balanced",
            "origin": "SYNTHETIC",
            "facts": {"invoice_delta": "0.000000000000"},
        },
        {
            "case_id": "unbalanced",
            "origin": "SYNTHETIC",
            "facts": {"invoice_delta": "-0.010000000000"},
        },
    ]
    if reverse:
        rows.reverse()
    assert not invoice_matches(rows, "unbalanced", "SYNTHETIC")
    assert invoice_matches(rows, "balanced", "SYNTHETIC")
    with pytest.raises(ValueError):
        invoice_matches(rows, "missing", "SYNTHETIC")
