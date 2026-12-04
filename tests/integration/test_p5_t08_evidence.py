"""Real DB/fixture T08 controls: INCOMPLETE missing segment vs UNDETERMINED timeout (R1)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from conftest import DATABASE_URL
from p3_support import freeze, oracle_for, seed

from core.comparator import canonical_sha256
from core.publication.publisher import PublicationDenied, begin_execution, publish
from core.publication.verification import finalize_p5_execution
from core.replay.isolated import replay_bundle
from core.replay.sealed_bundle import verify_bundle

ROOT = Path(__file__).resolve().parents[2]

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.getenv("METERPROOF_DB_SMOKE") != "1", reason="local DB opt-in"),
]


@pytest.mark.parametrize("mode", ["incomplete-segment", "unknown-timeout"])
def test_t08_incomplete_segment_vs_unknown_timeout(api_harness, mode: str) -> None:
    artifacts = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b/t08") / uuid4().hex
    artifacts.mkdir(parents=True)

    if mode == "incomplete-segment":
        population = seed(
            api_harness,
            artifacts,
            expected_segments=("invoice-2026-11", "invoice-2026-11-missing"),
        )
        expected_verdict = "INCOMPLETE"
    else:
        population = seed(api_harness, artifacts, scenario="no-generation")
        expected_verdict = "UNDETERMINED"

    frozen, _ = freeze(population, artifacts / "sealed")
    snapshot = json.loads(verify_bundle(artifacts / "sealed")["snapshot.json"])

    with psycopg.connect(DATABASE_URL) as db:
        run_id = begin_execution(db, frozen.manifest, "P3-F1")

    candidate = replay_bundle(artifacts / "sealed", ROOT, DATABASE_URL, artifacts, run_id=run_id)
    oracle_rows = oracle_for(snapshot)
    facts = candidate["rows"][0]["facts"]

    # Known subtotals are retained in both cases (no fake spend, no zeroing of known rows).
    assert facts["customer_charge_usd"] == "0.05"
    assert facts["invoice_amount_usd"] == "0.050000000000"
    if mode == "incomplete-segment":
        assert facts["known_provider_spend_usd"] == "0.020000000000"
    else:
        assert facts["known_provider_spend_usd"] == "0.010000000000"
        assert facts["unresolved_items"]

    proof = {
        "status": "VALIDATED",
        "run_id": run_id,
        "manifest_sha256": frozen.manifest["manifest_sha256"],
        "rows_sha256": {
            role: canonical_sha256(value)
            for role, value in (
                ("sql", candidate["rows"]),
                ("flink", candidate["rows"]),
                ("oracle", oracle_rows),
            )
        },
    }

    with psycopg.connect(DATABASE_URL) as db:
        result = finalize_p5_execution(
            db,
            snapshot,
            candidate,
            run_id,
            "P3-F1",
            oracle_rows=oracle_rows,
            flink_rows=candidate["rows"],
            proof=proof,
        )
        assert result["comparison_status"] == "EQUAL"
        assert result["business_verdict"] == expected_verdict
        assert result["published_eligible"] is False

        if mode == "incomplete-segment":
            assert "INCOMPLETE_INVOICE_COVERAGE" in result["coverage"]["unresolved_items"]
            persisted_cov = snapshot["tables"]["invoice_imports"][0]["coverage_evidence"]
            assert persisted_cov["evidence_state"] == "INCOMPLETE"
            assert persisted_cov["segments"]["missing"] == ["invoice-2026-11-missing"]

        decision = db.execute(
            "SELECT comparison_status, business_verdict, published_eligible "
            "FROM meterproof.verification_decisions WHERE tenant_id=%s AND run_id=%s AND scope=%s",
            (population["tenant"], run_id, "P3-F1"),
        ).fetchone()
        assert decision == ("EQUAL", expected_verdict, False)

        with pytest.raises(PublicationDenied):
            publish(db, tenant_id=population["tenant"], run_id=run_id, scope="P3-F1")

        assert db.execute(
            "SELECT count(*) FROM meterproof.report_versions WHERE tenant_id=%s",
            (population["tenant"],),
        ).fetchone() == (0,)
        assert db.execute(
            "SELECT pointer_version FROM meterproof.report_pointers WHERE tenant_id=%s",
            (population["tenant"],),
        ).fetchone() == (0,)
