"""Actual sealed dbt and independent oracle compare every canonical field."""

from pathlib import Path
from uuid import uuid4

import p3_support
import pytest
from conftest import DATABASE_URL
from p3_support import ROOT, freeze, oracle_for, seed

from core.comparator import compare_candidates
from core.replay.isolated import load_verified_snapshot, replay_bundle
from services.durable_worker.worker import process_event_once


@pytest.mark.parametrize("period", ["nov", "dec"])
def test_midnight_boundary_and_link_correction_all_fields(api_harness, monkeypatch, period):
    artifacts = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof/wave05/fix3") / uuid4().hex
    artifacts.mkdir(parents=True)
    population = seed(api_harness, artifacts)
    population["ids"] = [r["source_receipt_id"] for r in population["receipts"]]
    attempt, generation, logical = uuid4().hex, uuid4().hex, uuid4().hex
    intent = api_harness.receipt(
        origin="SYNTHETIC", logical_request_id=logical, provider_attempt_id=attempt
    )
    intent.update(occurred_at="2026-11-30T23:59:59Z", first_observed_at="2026-12-01T00:00:01Z")
    success = dict(
        intent,
        source_event_id=uuid4().hex,
        source_receipt_id=uuid4().hex,
        outcome="APP_OBSERVED_SUCCESS",
        occurred_at="2026-12-01T00:00:00Z",
        provider_generation_id=generation,
    )
    provider = api_harness.receipt(
        source_kind="PROVIDER", origin="SYNTHETIC", provider_generation_id=generation
    )
    provider.update(occurred_at="2026-12-01T00:00:00Z", first_observed_at="2026-12-01T00:00:02Z")

    def admit(token, body):
        assert api_harness.post(token, body).status_code == 201
        assert process_event_once(
            tenant_id=population["tenant"],
            source_kind=body["source_kind"],
            source_event_id=body["source_event_id"],
        )
        population["ids"].append(body["source_receipt_id"])

    for token, body in (("app", intent), ("app", success), ("provider", provider)):
        admit(token, body)
    if period == "dec":
        monkeypatch.setattr(
            p3_support,
            "PERIOD",
            {
                "billing_period_id": "2026-12-01_UTC",
                "start": "2026-12-01T00:00:00Z",
                "end": "2027-01-01T00:00:00Z",
                "time_zone": "UTC",
            },
        )
    old_digest = None
    for version in ("unlinked", "linked"):
        if version == "linked":
            correction = dict(
                provider,
                source_event_id=uuid4().hex,
                source_receipt_id=uuid4().hex,
                first_observed_at="2026-12-02T00:00:00Z",
                logical_request_id=logical,
                provider_attempt_id=attempt,
            )
            admit("provider", correction)
        frozen, _ = freeze(population, artifacts / version, as_known_at="2027-01-01T00:00:00Z")
        snapshot = load_verified_snapshot(artifacts / version, ROOT)
        candidate = replay_bundle(artifacts / version, ROOT, DATABASE_URL, artifacts)
        result, keys = compare_candidates(
            candidate["rows"],
            oracle_for(snapshot),
            left_manifest_sha256=frozen.manifest["manifest_sha256"],
            right_manifest_sha256=frozen.manifest["manifest_sha256"],
        )
        assert result == "EQUAL", keys
        if version == "unlinked":
            old_digest = candidate["candidate_digest"]
    assert (
        replay_bundle(artifacts / "unlinked", ROOT, DATABASE_URL, artifacts)["candidate_digest"]
        == old_digest
    )
