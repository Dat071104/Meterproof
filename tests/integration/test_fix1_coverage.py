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
    population = seed(api_harness, artifacts, expected_segments=("invoice-2026-11", "absent"))
    frozen, _ = freeze(population, artifacts / "bundle")
    snapshot = load_verified_snapshot(artifacts / "bundle", ROOT)
    if missing_evidence:
        # Legacy imports have NULL evidence: seal those exact durable bytes.

        from core.replay.seal_snapshot import seal_frozen

        for row in frozen.snapshot_export["invoice_imports"]:
            row.pop("coverage_evidence", None)
        seal_frozen(frozen, artifacts / "legacy", ROOT)
        snapshot = load_verified_snapshot(artifacts / "legacy", ROOT)
    bundle = artifacts / ("legacy" if missing_evidence else "bundle")
    with psycopg.connect(DATABASE_URL) as db:
        run = begin_execution(db, snapshot["source_manifest"], "P3-F1")
    candidate = replay_bundle(bundle, ROOT, DATABASE_URL, artifacts, run_id=run)
    with psycopg.connect(DATABASE_URL) as db:
        decision = finalize_execution(db, snapshot, candidate, run, "P3-F1", oracle_for(snapshot))
        assert not decision["published_eligible"]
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
