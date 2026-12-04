"""Mutation proof validation is an explicit local test mode, never a fallback."""

from pathlib import Path

import pytest

from tools.meterproof.p5_proof import load_proof_snapshot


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
