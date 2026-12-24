"""Offline unit controls for P5 wrapper error boundary and finalizer row guards."""

from __future__ import annotations

import json
from typing import Any

import pytest

from core.comparator import canonical_sha256
from core.publication.verification import finalize_execution, finalize_p5_execution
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
            "sql_git_sha": "d" * 40,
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


def _complete_facts(*, unresolved: list[str] | None = None) -> dict[str, Any]:
    return {
        "billable_units": 1,
        "customer_charge_usd": "0.05",
        "known_provider_spend_usd": "0.010000000000",
        "unattributed_known_spend_usd": "0.000000000000",
        "provider_generation_ids_counted": ["g1"],
        "invoice_amount_usd": "0.050000000000",
        "invoice_delta": "0.000000000000",
        "counted_invoice_source_event_ids": ["e-inv"],
        "unresolved_items": unresolved or [],
        "source_exclusions": [],
    }


class _VerdictConn:
    def __init__(self, manifest_sha256: str) -> None:
        self._manifest = manifest_sha256
        self.executed: list[tuple[str, Any]] = []

    def transaction(self):
        return _DummyTx()

    def execute(self, query: str, params: Any = None):
        self.executed.append((query, params))
        return self

    def fetchone(self):
        return (self._manifest, "RUNNING")


def _r1_snapshot(
    *, evidence_state: str, missing: list[str], unknown_attempts: list[str]
) -> dict[str, Any]:
    cov = {
        "schema": "meterproof.source-coverage.v1",
        "source_kind": "INVOICE",
        "origin": "SYNTHETIC",
        "evidence_state": evidence_state,
        "segments": {
            "expected": ["seg-1", *missing],
            "received": ["seg-1"],
            "missing": missing,
        },
        "exclusions": [
            {
                "segment_id": seg,
                "exception_code": "MISSING_EXPECTED_SEGMENT",
                "reason": "Expected source segment was not received.",
            }
            for seg in missing
        ],
        "source_timestamps": [
            {
                "source_event_id": "e-inv",
                "occurred_at": "2026-11-15T00:00:00Z",
                "first_observed_at": "2026-11-15T00:00:01Z",
            }
        ],
        "file_sha256": "c" * 64,
    }
    return {
        "source_manifest": {
            "tenant_id": "t1",
            "origin": "SYNTHETIC",
            "manifest_sha256": "a" * 64,
            "price_policy_version": "p3-v1",
            "sql_git_sha": "d" * 40,
            "correction_window_policy": "first-observed-at-as-known-at-cut-v1",
            "app_source_cut": {"postgres_lsn": "0/1"},
            "receipt_ids": ["r-app", "r-inv"],
            "candidate_receipt_ids": {"c1": ["r-app", "r-inv"]},
            "source_exclusions": [],
            "external_provider_scope": {
                "missing_generation_ids": [],
                "unknown_attempt_ids": unknown_attempts,
                "unlinked_provider_generation_ids": [],
            },
            "invoice_scope": {
                "import_ids": ["imp-1"],
                "period_import_ids": ["imp-1"],
                "export_sha256_by_import_id": {"imp-1": "c" * 64},
                "event_ids_by_import_id": {"imp-1": ["e-inv"]},
                "coverage_by_import_id": {"imp-1": cov},
            },
        },
        "tables": {
            "source_receipts": [
                {"source_receipt_id": "r-app"},
                {"source_receipt_id": "r-inv"},
            ],
            "outbox_events": [
                {
                    "invoice_import_id": "imp-1",
                    "source_event_id": "e-inv",
                    "payload": {"source_receipt_id": "r-inv"},
                }
            ],
            "invoice_imports": [
                {
                    "invoice_import_id": "imp-1",
                    "export_sha256": "c" * 64,
                    "coverage_evidence": cov,
                }
            ],
        },
    }


@pytest.mark.parametrize(
    ("evidence_state", "missing", "unknown_attempts", "expected_verdict"),
    [
        ("INCOMPLETE", ["seg-missing"], [], "INCOMPLETE"),
        ("PENDING", [], [], "INCOMPLETE"),
        ("COMPLETE", [], ["att-timeout"], "UNDETERMINED"),
    ],
)
def test_finalizer_classifies_known_missing_or_pending_segment_as_incomplete(
    evidence_state, missing, unknown_attempts, expected_verdict
):
    snap = _r1_snapshot(
        evidence_state=evidence_state, missing=missing, unknown_attempts=unknown_attempts
    )
    rows = [
        {
            "case_id": "c1",
            "origin": "SYNTHETIC",
            "facts": _complete_facts(
                unresolved=[
                    f"{a}: UNKNOWN_PROVIDER_OUTCOME with no linked provider receipt"
                    for a in unknown_attempts
                ]
            ),
        }
    ]
    cand = {
        "rows": rows,
        "run_id": "run-1",
        "manifest_sha256": "a" * 64,
        "candidate_digest": canonical_sha256(rows),
    }
    proof = {
        "status": "VALIDATED",
        "run_id": "run-1",
        "manifest_sha256": "a" * 64,
        "rows_sha256": {role: canonical_sha256(rows) for role in ("sql", "flink", "oracle")},
    }
    conn = _VerdictConn("a" * 64)
    res = finalize_p5_execution(
        conn, snap, cand, "run-1", "c1", oracle_rows=rows, flink_rows=rows, proof=proof
    )
    assert res["comparison_status"] == "EQUAL"
    assert res["published_eligible"] is False
    assert res["business_verdict"] == expected_verdict
    assert res["diff"]["business_verdict"] == expected_verdict


@pytest.mark.parametrize(
    ("evidence_state", "missing"),
    [
        ("INCOMPLETE", ["seg-missing"]),
        ("PENDING", []),
    ],
)
def test_legacy_finalizer_persists_undetermined_on_missing_or_pending_segment(
    evidence_state: str, missing: list[str]
) -> None:
    snap = _r1_snapshot(evidence_state=evidence_state, missing=missing, unknown_attempts=[])
    rows = [{"case_id": "c1", "origin": "SYNTHETIC", "facts": _complete_facts()}]
    cand = {
        "rows": rows,
        "run_id": "run-1",
        "manifest_sha256": "a" * 64,
        "candidate_digest": canonical_sha256(rows),
    }
    conn = _VerdictConn("a" * 64)
    res = finalize_execution(conn, snap, cand, "run-1", "c1", oracle_rows=rows)
    assert res["comparison_status"] == "EQUAL"
    assert res["published_eligible"] is False
    assert res["business_verdict"] == "UNDETERMINED"
    decision_inserts = [
        params
        for query, params in conn.executed
        if "INSERT INTO meterproof.verification_decisions" in query
    ]
    assert len(decision_inserts) == 1
    assert decision_inserts[0][7] == "UNDETERMINED"
    assert decision_inserts[0][13] is False
