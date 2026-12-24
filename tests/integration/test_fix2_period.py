"""DEC-0021 invoice boundaries and cross-period timeout parity, using sealed replay."""

from pathlib import Path
from uuid import uuid4

import p3_support
import psycopg
import pytest
from conftest import DATABASE_URL
from p3_support import ROOT, freeze, oracle_for, seed

from core.comparator import compare_candidates
from core.publication.publisher import begin_execution
from core.publication.verification import finalize_execution
from core.replay.isolated import load_verified_snapshot, replay_bundle
from services.durable_worker.worker import process_event_once


@pytest.mark.parametrize("scenario", ["invoices", "timeout", "resolved", "in_period_timeout"])
def test_period_all_fields(api_harness, monkeypatch, scenario):
    artifacts = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof/wave05/fix2-period") / uuid4().hex
    artifacts.mkdir(parents=True)
    csv = artifacts / "invoice.csv"
    csv.write_text(
        "invoice_line_id,segment_id,billing_period_id,source_reference,invoice_amount_usd,occurred_at,first_observed_at\n"
        "start,A,2026-11-01_UTC,synthetic/start,0.05,2026-11-01T00:00:00Z,2026-11-20T00:00:01Z\n"
        "end,A,2026-11-01_UTC,synthetic/end,0.07,2026-12-01T00:00:00Z,2026-12-02T00:00:01Z\n"
        "outside,A,2026-11-01_UTC,synthetic/outside,0.09,2026-10-31T00:00:00Z,2026-11-20T00:00:01Z\n"
    )
    population = seed(
        api_harness,
        artifacts,
        scenario="timeout" if scenario != "invoices" else None,
        expected_segments=("A",),
        invoice_path=csv,
    )
    if scenario in {"timeout", "resolved"}:
        population["ids"] = [r["source_receipt_id"] for r in population["receipts"]]
        monkeypatch.setattr(
            p3_support,
            "PERIOD",
            dict(
                p3_support.PERIOD,
                billing_period_id="2026-12-01_UTC",
                start="2026-12-01T00:00:00Z",
                end="2027-01-01T00:00:00Z",
            ),
        )
        if scenario == "resolved":
            body = population["pending"]
            assert api_harness.post("provider", body).status_code == 201
            assert process_event_once(
                tenant_id=population["tenant"],
                source_kind="PROVIDER",
                source_event_id=body["source_event_id"],
            )
            population["ids"].append(body["source_receipt_id"])
    frozen, _ = freeze(population, artifacts / "bundle", as_known_at="2027-01-01T00:00:00Z")
    snapshot = load_verified_snapshot(artifacts / "bundle", ROOT)
    with psycopg.connect(DATABASE_URL) as db:
        run = begin_execution(db, frozen.manifest, "P3-F1")
    candidate = replay_bundle(artifacts / "bundle", ROOT, DATABASE_URL, artifacts, run_id=run)
    oracle = oracle_for(snapshot)
    result, keys = compare_candidates(
        candidate["rows"],
        oracle,
        left_manifest_sha256=frozen.manifest["manifest_sha256"],
        right_manifest_sha256=frozen.manifest["manifest_sha256"],
    )
    assert result == "EQUAL", keys
    assert candidate["rows"][0]["facts"]["source_exclusions"] == []
    with psycopg.connect(DATABASE_URL) as db:
        decision = finalize_execution(db, snapshot, candidate, run, "P3-F1", oracle)
    if scenario in {"timeout", "in_period_timeout"}:
        assert decision["comparison_status"] == "EQUAL"
        assert decision["business_verdict"] == "UNDETERMINED"
        assert "PROVIDER_SCOPE_unknown_attempt_ids" in decision["coverage"]["unresolved_items"]
    if scenario == "in_period_timeout":
        unresolved = candidate["rows"][0]["facts"]["unresolved_items"]
        assert len(unresolved) == 1
        assert "UNKNOWN_PROVIDER_OUTCOME with provider_generation_id " in unresolved[0]
        assert unresolved[0].endswith("but no linked provider receipt; cost is not inferred")
        assert oracle[0]["facts"]["unresolved_items"] == unresolved
    if scenario == "invoices":
        assert candidate["rows"][0]["facts"]["invoice_amount_usd"] == "0.050000000000"
