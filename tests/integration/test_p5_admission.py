"""Real DB P5 admission controls; transport proof validation is tested separately."""

import copy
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

pytestmark = pytest.mark.skipif(os.getenv("METERPROOF_DB_SMOKE") != "1", reason="local DB opt-in")


@pytest.mark.parametrize(
    "mode",
    [
        "internal-error",
        "divergent",
        "absent",
        "stale",
        "mismatch",
        "unknown",
        "valid",
        "null-both",
        "null-amount",
        "null-delta",
    ],
)
def test_p5_admission(api_harness, mode):
    artifacts = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07/admission") / uuid4().hex
    artifacts.mkdir(parents=True)
    population = seed(api_harness, artifacts, scenario="timeout" if mode == "unknown" else None)
    frozen, _ = freeze(population, artifacts / "sealed")
    from core.replay.sealed_bundle import verify_bundle

    snapshot = json.loads(verify_bundle(artifacts / "sealed")["snapshot.json"])
    rows = oracle_for(snapshot)
    # Both sides receive the same malformed facts: DIFFERENT cannot mask NULL guard.
    if mode.startswith("null-"):
        facts = rows[0]["facts"]
        facts.pop("counted_invoice_source_event_ids", None)
        if mode in {"null-both", "null-amount"}:
            facts["invoice_amount_usd"] = None
        if mode in {"null-both", "null-delta"}:
            facts["invoice_delta"] = None
    if mode == "mismatch":
        rows[0]["facts"].update(invoice_amount_usd="0.10", invoice_delta="0.05")
    stream = copy.deepcopy(rows)
    if mode == "divergent":
        stream[0]["facts"]["customer_charge_usd"] = "0.10"
    with psycopg.connect(DATABASE_URL) as db:
        run = begin_execution(db, frozen.manifest, "P3-F1")
        candidate = {
            "rows": rows,
            "run_id": run,
            "manifest_sha256": frozen.manifest["manifest_sha256"],
            "candidate_digest": canonical_sha256(rows),
        }
        proof = {
            "status": "VALIDATED",
            "run_id": "stale" if mode == "stale" else run,
            "manifest_sha256": candidate["manifest_sha256"],
            "rows_sha256": {
                role: canonical_sha256(value)
                for role, value in (("sql", rows), ("flink", stream), ("oracle", rows))
            },
        }
        if mode == "internal-error":
            proof = {
                "status": "ERROR",
                "reason_code": "INTERNAL_ERROR",
                "diagnostic": "injected unexpected fault",
            }
        result = finalize_p5_execution(
            db,
            snapshot,
            candidate,
            run,
            "P3-F1",
            oracle_rows=rows,
            flink_rows=stream,
            proof=None if mode == "absent" else proof,
        )
        if mode == "internal-error":
            assert result["comparison_status"] == "ERROR"
        assert result["published_eligible"] == (mode == "valid")
        if mode == "valid":
            publish(db, tenant_id=population["tenant"], run_id=run, scope="P3-F1")
        else:
            with pytest.raises(PublicationDenied):
                publish(db, tenant_id=population["tenant"], run_id=run, scope="P3-F1")
            assert db.execute(
                "SELECT count(*) FROM meterproof.report_versions WHERE tenant_id=%s",
                (population["tenant"],),
            ).fetchone() == (0,)
            assert db.execute(
                "SELECT pointer_version FROM meterproof.report_pointers WHERE tenant_id=%s",
                (population["tenant"],),
            ).fetchone() == (0,)
        if mode.startswith("null-"):
            assert "INVOICE_NULL_AMOUNT_OR_DELTA" in result["coverage"]["unresolved_items"]
        (artifacts / "decision.json").write_text(
            json.dumps(result, sort_keys=True), encoding="utf-8"
        )
