"""Offline unit controls for P5 wrapper error boundary and finalizer row guards."""

from __future__ import annotations

import json
from typing import Any

import pytest

from core.comparator import canonical_sha256
from core.publication.verification import finalize_p5_execution
from tools.meterproof import p5_verify
from tools.meterproof.p4_cut_registry import RetiredCutError
from tools.meterproof.p4_handshake import CutBlocked


def _sample_snapshot() -> dict[str, Any]:
    return {
        "source_manifest": {
            "tenant_id": "t1",
            "origin": "SYNTHETIC",
            "manifest_sha256": "a" * 64,
            "price_policy_version": "p3-v1",
            "correction_window_policy": "first-observed-at-as-known-at-cut-v1",
            "app_source_cut": {"postgres_lsn": "0/1"},
            "candidate_receipt_ids": {"c1": ["r1"]},
        },
        "tables": {},
    }


def _sample_candidate() -> dict[str, Any]:
    rows = [{"case_id": "c1", "origin": "SYNTHETIC", "facts": {"billable_units": 1}}]
    return {
        "rows": rows,
        "run_id": "run-1",
        "manifest_sha256": "a" * 64,
        "candidate_digest": canonical_sha256(rows),
    }


def test_trusted_context_failure_raises_typed_error_without_finalizing(tmp_path, monkeypatch):
    called = []
    monkeypatch.setattr(
        p5_verify,
        "load_proof_snapshot",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(ValueError("bad bundle")),
    )
    monkeypatch.setattr(p5_verify, "finalize_p5_execution", lambda *a, **k: called.append((a, k)))

    with pytest.raises(p5_verify.TrustedContextError, match="ValueError: bad bundle"):
        p5_verify.verify_execution(
            directory=tmp_path,
            run=tmp_path / "run",
            jar=tmp_path / "app.jar",
            connection=None,
            candidate=_sample_candidate(),
            run_id="run-1",
            scope="c1",
        )
    assert called == []


@pytest.mark.parametrize(
    ("exc", "expected_status", "expected_reason"),
    [
        (CutBlocked("lsn mismatch"), "NOT_COMPARABLE", "SOURCE_CUT_BLOCKED"),
        (RetiredCutError("cut retired"), "NOT_COMPARABLE", "SOURCE_CUT_BLOCKED"),
        (RuntimeError("boom"), "ERROR", "INTERNAL_ERROR"),
    ],
)
def test_wrapper_maps_post_context_refusals_and_errors(
    tmp_path, monkeypatch, exc, expected_status, expected_reason
):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (tmp_path / "descriptor.json").write_text(
        json.dumps({"offsets": [], "policy_sha256": "b" * 64}), encoding="utf-8"
    )
    monkeypatch.setattr(p5_verify, "load_proof_snapshot", lambda *_a, **_k: _sample_snapshot())
    monkeypatch.setattr(p5_verify, "oracle_rows_for_snapshot", lambda _s: [])

    def _raise_proof(**_kwargs):
        raise exc

    monkeypatch.setattr(p5_verify, "validate_p5_proof", _raise_proof)

    captured: dict[str, Any] = {}

    def _fake_finalize(_conn, _snap, _cand, _run_id, _scope, *, oracle_rows, flink_rows, proof):
        captured.update(oracle_rows=oracle_rows, flink_rows=flink_rows, proof=proof)
        return {
            "comparison_status": proof["status"],
            "business_verdict": "UNDETERMINED",
            "published_eligible": False,
            "affected_business_keys": [],
            "coverage": {},
            "oracle_rows": oracle_rows or [],
            "diff": {},
        }

    monkeypatch.setattr(p5_verify, "finalize_p5_execution", _fake_finalize)

    result = p5_verify.verify_execution(
        directory=tmp_path,
        run=run_dir,
        jar=tmp_path / "app.jar",
        connection=None,
        candidate=_sample_candidate(),
        run_id="run-1",
        scope="c1",
    )
    assert result["comparison_status"] == expected_status
    assert captured["flink_rows"] is None
    assert captured["proof"]["status"] == expected_status
    assert captured["proof"]["reason_code"] == expected_reason
    assert type(exc).__name__ in captured["proof"]["diagnostic"]
    assert str(exc) in captured["proof"]["diagnostic"]


class _DummyTx:
    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


class _DummyConn:
    def __init__(self, manifest_sha256: str) -> None:
        self._manifest = manifest_sha256

    def transaction(self):
        return _DummyTx()

    def execute(self, *_args, **_kwargs):
        return self

    def fetchone(self):
        return (self._manifest, "RUNNING")


@pytest.mark.parametrize("proof", [None, {"status": "VALIDATED"}])
def test_finalizer_requires_rows_unless_proof_blocked(proof):
    snap = _sample_snapshot()
    cand = _sample_candidate()
    conn = _DummyConn(snap["source_manifest"]["manifest_sha256"])

    with pytest.raises(ValueError, match="oracle_rows and flink_rows required"):
        finalize_p5_execution(
            conn, snap, cand, "run-1", "c1", oracle_rows=[], flink_rows=None, proof=proof
        )
