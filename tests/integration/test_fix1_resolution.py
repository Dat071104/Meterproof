"""Historical uncertainty resolves only in a new admitted sealed cut."""

from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from conftest import DATABASE_URL
from p3_support import ROOT, freeze, oracle_for, seed

from core.publication.publisher import PublicationDenied, begin_execution, publish
from core.publication.verification import finalize_execution
from core.replay.isolated import load_verified_snapshot, replay_bundle
from services.durable_worker.worker import process_event_once


@pytest.mark.parametrize("scenario", ["timeout", "unlinked", "no-generation"])
def test_resolution_changes_current_obligations_only(api_harness, scenario):
    artifacts = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof/wave05/fix2") / uuid4().hex
    artifacts.mkdir(parents=True)
    population = seed(api_harness, artifacts, scenario=scenario)
    old, _ = freeze(population, artifacts / "old")
    old_snapshot = load_verified_snapshot(artifacts / "old", ROOT)
    with psycopg.connect(DATABASE_URL) as db:
        old_run = begin_execution(db, old.manifest, "P3-F1")
    old_candidate = replay_bundle(artifacts / "old", ROOT, DATABASE_URL, artifacts, run_id=old_run)
    with psycopg.connect(DATABASE_URL) as db:
        decision = finalize_execution(
            db, old_snapshot, old_candidate, old_run, "P3-F1", oracle_for(old_snapshot)
        )
        assert decision["comparison_status"] == "EQUAL"
        assert not decision["published_eligible"]
        assert decision["business_verdict"] == "UNDETERMINED"
        with pytest.raises(PublicationDenied):
            publish(db, tenant_id=population["tenant"], run_id=old_run, scope="P3-F1")
    correction = dict(
        population["pending"],
        source_receipt_id=uuid4().hex,
        source_event_id=uuid4().hex,
        first_observed_at="2026-11-30T00:00:00Z",
    )
    assert api_harness.post("provider", correction).status_code == 201
    assert process_event_once(
        tenant_id=population["tenant"],
        source_kind="PROVIDER",
        source_event_id=correction["source_event_id"],
    )
    population["ids"].append(correction["source_receipt_id"])
    new, _ = freeze(population, artifacts / "new")
    external = new.manifest["external_provider_scope"]
    assert external["unknown_attempt_ids"] == []
    assert external["unlinked_provider_generation_ids"] == []
    snapshot = load_verified_snapshot(artifacts / "new", ROOT)
    with psycopg.connect(DATABASE_URL) as db:
        run = begin_execution(db, new.manifest, "P3-F1")
    candidate = replay_bundle(artifacts / "new", ROOT, DATABASE_URL, artifacts, run_id=run)
    with psycopg.connect(DATABASE_URL) as db:
        resolved_decision = finalize_execution(
            db, snapshot, candidate, run, "P3-F1", oracle_for(snapshot)
        )
        assert resolved_decision["comparison_status"] == "EQUAL"
        assert resolved_decision["published_eligible"]
        publish(db, tenant_id=population["tenant"], run_id=run, scope="P3-F1")
    if scenario == "no-generation":
        removed = dict(
            correction,
            source_receipt_id=uuid4().hex,
            source_event_id=uuid4().hex,
            first_observed_at="2026-11-30T01:00:00Z",
            logical_request_id=None,
            provider_attempt_id=None,
        )
        assert api_harness.post("provider", removed).status_code == 201
        assert process_event_once(
            tenant_id=population["tenant"],
            source_kind="PROVIDER",
            source_event_id=removed["source_event_id"],
        )
        population["ids"].append(removed["source_receipt_id"])
        reverted, _ = freeze(population, artifacts / "removed")
        reverted_snapshot = load_verified_snapshot(artifacts / "removed", ROOT)
        with psycopg.connect(DATABASE_URL) as db:
            reverted_run = begin_execution(db, reverted.manifest, "P3-F1")
        reverted_candidate = replay_bundle(
            artifacts / "removed", ROOT, DATABASE_URL, artifacts, run_id=reverted_run
        )
        with psycopg.connect(DATABASE_URL) as db:
            decision = finalize_execution(
                db,
                reverted_snapshot,
                reverted_candidate,
                reverted_run,
                "P3-F1",
                oracle_for(reverted_snapshot),
            )
            assert decision["comparison_status"] == "EQUAL"
            assert decision["business_verdict"] == "UNDETERMINED"
            assert not decision["published_eligible"]
            with pytest.raises(PublicationDenied):
                publish(db, tenant_id=population["tenant"], run_id=reverted_run, scope="P3-F1")
    assert (
        replay_bundle(artifacts / "old", ROOT, DATABASE_URL, artifacts)["candidate_digest"]
        == old_candidate["candidate_digest"]
    )
