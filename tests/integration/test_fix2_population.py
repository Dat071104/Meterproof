"""Whole-import coverage cannot attest a caller-selected subset."""

from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from conftest import DATABASE_URL
from p3_support import ROOT, freeze, oracle_for, seed

from core.publication.publisher import PublicationDenied, begin_execution, publish
from core.publication.verification import finalize_execution
from core.replay.isolated import load_verified_snapshot, replay_bundle


@pytest.mark.parametrize("subset", [True, False])
def test_complete_import_population(api_harness, subset):
    artifacts = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof/wave05/fix2-population") / uuid4().hex
    artifacts.mkdir(parents=True)
    csv = artifacts / "invoice.csv"
    csv.write_text(
        "invoice_line_id,segment_id,billing_period_id,source_reference,invoice_amount_usd,occurred_at,first_observed_at\n"
        "a,A,2026-11-01_UTC,synthetic/a,0.05,2026-11-20T00:00:00Z,2026-11-20T00:00:01Z\n"
        "b,B,2026-11-01_UTC,synthetic/b,0,2026-11-20T00:00:00Z,2026-11-20T00:00:01Z\n"
    )
    population = seed(api_harness, artifacts, expected_segments=("A", "B"), invoice_path=csv)
    with psycopg.connect(DATABASE_URL) as db:
        invoices = db.execute(
            "SELECT source_receipt_id,source_event_id FROM meterproof.source_receipts WHERE tenant_id=%s AND source_kind='INVOICE' ORDER BY source_event_id",
            (population["tenant"],),
        ).fetchall()
    if subset:
        # Retain A, the balanced line; B is durably admitted but caller-omitted.
        from core.evidence.adapters.invoice_csv import import_invoice_csv

        imported = import_invoice_csv(
            csv,
            tenant_id=population["tenant"],
            expected_segments=("A", "B"),
            coverage_path=artifacts / "again.json",
        )
        population["ids"].remove(imported.receipts[1]["source_receipt_id"])
    frozen, _ = freeze(population, artifacts / "bundle")
    snapshot = load_verified_snapshot(artifacts / "bundle", ROOT)
    with psycopg.connect(DATABASE_URL) as db:
        run = begin_execution(db, frozen.manifest, "P3-F1")
    candidate = replay_bundle(artifacts / "bundle", ROOT, DATABASE_URL, artifacts, run_id=run)
    with psycopg.connect(DATABASE_URL) as db:
        decision = finalize_execution(db, snapshot, candidate, run, "P3-F1", oracle_for(snapshot))
        assert decision["comparison_status"] == "EQUAL"
        if subset:
            assert "INVOICE_POPULATION_MISMATCH" in decision["coverage"]["unresolved_items"]
            with pytest.raises(PublicationDenied):
                publish(db, tenant_id=population["tenant"], run_id=run, scope="P3-F1")
            assert db.execute(
                "SELECT count(*) FROM meterproof.report_versions WHERE tenant_id=%s",
                (population["tenant"],),
            ).fetchone() == (0,)
            assert db.execute(
                "SELECT pointer_version FROM meterproof.report_pointers WHERE tenant_id=%s",
                (population["tenant"],),
            ).fetchall() in ([], [(0,)])
        else:
            assert decision["published_eligible"]
            publish(db, tenant_id=population["tenant"], run_id=run, scope="P3-F1")
    assert sorted(frozen.manifest["invoice_scope"]["event_ids_by_import_id"].values()) == [
        sorted(event for _, event in invoices)
    ]
