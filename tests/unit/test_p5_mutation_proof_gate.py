"""Mutation proof validation is an explicit local test mode, never a fallback."""

from pathlib import Path

import pytest

from tools.meterproof.p4_handshake import CutBlocked
from tools.meterproof.p5_proof import load_proof_snapshot, validate_p5_rows


def test_mutation_proof_requires_explicit_test_mode(monkeypatch):
    monkeypatch.delenv("METERPROOF_MUTATION_SMOKE", raising=False)
    with pytest.raises(ValueError, match="test-only"):
        load_proof_snapshot(Path("absent"), mutation_parent_root=Path.cwd())


def test_normal_proof_keeps_frozen_loader(monkeypatch):
    calls = []

    def loader(bundle, root):
        calls.append((bundle, root))
        return {"normal": True}

    monkeypatch.setattr(
        "tools.meterproof.p5_proof.load_verified_snapshot",
        loader,
    )
    assert load_proof_snapshot(Path("sealed")) == {"normal": True}
    assert calls == [(Path("sealed"), Path.cwd())]


def test_validate_p5_rows_allows_null_provider_spend_without_provider_keys():
    descriptor = {"origin": "SYNTHETIC", "case_ids": ["half-even"]}
    base_facts = {
        "billable_units": 1,
        "customer_charge_usd": "0.02",
        "known_provider_spend_usd": None,
        "invoice_amount_usd": None,
        "invoice_delta": None,
        "counted_invoice_source_event_ids": [],
        "unresolved_items": [],
        "source_exclusions": [],
    }
    validate_p5_rows(
        [{"case_id": "half-even", "origin": "SYNTHETIC", "facts": base_facts}], descriptor
    )
    bad = dict(base_facts, known_provider_spend_usd="0.000000000000")
    with pytest.raises(CutBlocked, match="candidate fact fields differ"):
        validate_p5_rows(
            [{"case_id": "half-even", "origin": "SYNTHETIC", "facts": bad}], descriptor
        )
