"""Real importer to sealed dbt/oracle to publisher coverage controls."""

from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from conftest import DATABASE_URL
from p3_support import ROOT, freeze, oracle_for, seed

from core.publication.publisher import PublicationDenied, begin_execution, publish
from core.publication.verification import finalize_execution
from core.replay.isolated import load_verified_snapshot, replay_bundle


@pytest.mark.parametrize("missing_evidence", [False, True])
def test_invoice_coverage_survives_sealing(api_harness, missing_evidence):
    artifacts = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof/wave05/fix1") / uuid4().hex
    artifacts.mkdir(parents=True)
    population = seed(
        api_harness,
        artifacts,
        expected_segments=("invoice-2026-11",)
        if missing_evidence
        else ("invoice-2026-11", "absent"),
    )
    if missing_evidence:
        # Model a durable legacy row, before freeze; never mutate sealed bytes.
        with psycopg.connect(DATABASE_URL) as db:
            db.execute("ALTER TABLE meterproof.invoice_imports DISABLE TRIGGER USER")
            db.execute(
                "UPDATE meterproof.invoice_imports SET coverage_evidence=NULL WHERE tenant_id=%s",
                (population["tenant"],),
            )
            db.execute("ALTER TABLE meterproof.invoice_imports ENABLE TRIGGER USER")
    _frozen, _ = freeze(population, artifacts / "bundle")
    snapshot = load_verified_snapshot(artifacts / "bundle", ROOT)
    bundle = artifacts / "bundle"
    with psycopg.connect(DATABASE_URL) as db:
        run = begin_execution(db, snapshot["source_manifest"], "P3-F1")
    candidate = replay_bundle(bundle, ROOT, DATABASE_URL, artifacts, run_id=run)
    with psycopg.connect(DATABASE_URL) as db:
        decision = finalize_execution(db, snapshot, candidate, run, "P3-F1", oracle_for(snapshot))
        assert not decision["published_eligible"]
        if missing_evidence:
            assert "ABSENT_INVOICE_COVERAGE" in decision["coverage"]["unresolved_items"]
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
