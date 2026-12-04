"""Real dbt SQL parity control for non-invoice post-cut source exclusions."""

from __future__ import annotations

import json
import os
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from conftest import DATABASE_URL
from p3_support import freeze, oracle_for, seed

from core.publication.publisher import begin_execution
from core.replay.isolated import replay_bundle
from core.replay.sealed_bundle import verify_bundle
from services.durable_worker.worker import process_event_once

ROOT = Path(__file__).resolve().parents[2]

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.getenv("METERPROOF_DB_SMOKE") != "1", reason="local DB opt-in"),
]


def test_dbt_emits_postcut_exclusion_for_app_receipt(api_harness) -> None:
    """Any candidate receipt with first_observed_at > as_known_at belongs in source_exclusions."""
    artifacts = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b/dbt-postcut") / uuid4().hex
    artifacts.mkdir(parents=True)

    population = seed(api_harness, artifacts)
    base = dict(population["receipts"][0])
    late_event_id = f"app-after-cut-{uuid4().hex[:8]}"
    late_receipt = {
        **base,
        "source_kind": "APP",
        "source_event_id": late_event_id,
        "source_receipt_id": f"{late_event_id}-receipt",
        "logical_request_id": f"{late_event_id}-req",
        "provider_attempt_id": f"{late_event_id}-att",
        "provider_generation_id": None,
        "occurred_at": "2026-11-20T00:00:00Z",
        "first_observed_at": "2026-12-03T00:00:00Z",
        "outcome": "APP_OBSERVED_SUCCESS",
    }
    assert api_harness.post("app", late_receipt).status_code == 201
    assert process_event_once(
        tenant_id=api_harness.tenant_id,
        source_kind="APP",
        source_event_id=late_event_id,
    )
    population["receipts"].append(late_receipt)
    population["ids"] = sorted({*population["ids"], late_receipt["source_receipt_id"]})

    frozen, _ = freeze(population, artifacts / "sealed", as_known_at="2026-12-01T00:00:00Z")
    snapshot = json.loads(verify_bundle(artifacts / "sealed")["snapshot.json"])

    with psycopg.connect(DATABASE_URL) as db:
        run_id = begin_execution(db, frozen.manifest, "P3-F1")

    candidate = replay_bundle(artifacts / "sealed", ROOT, DATABASE_URL, artifacts, run_id=run_id)
    oracle_rows = oracle_for(snapshot)

    expected_exclusion = (
        f"{late_event_id}: first_observed_at 2026-12-03T00:00:00Z "
        "is after source cut 2026-12-01T00:00:00Z"
    )
    sql_exclusions = candidate["rows"][0]["facts"]["source_exclusions"]
    oracle_exclusions = oracle_rows[0]["facts"]["source_exclusions"]

    assert oracle_exclusions == [expected_exclusion]
    assert sql_exclusions == oracle_exclusions
