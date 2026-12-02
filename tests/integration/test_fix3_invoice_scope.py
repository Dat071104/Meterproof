"""S1 (R2-N1): in-scope all-out-of-period invoice parity and fail-closed null totals."""

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from conftest import DATABASE_URL
from p3_support import ROOT, freeze, oracle_for, seed

from core.comparator import canonical_sha256, compare_candidates
from core.evidence.adapters.invoice_csv import import_invoice_csv
from core.publication.publisher import PublicationDenied, begin_execution, publish
from core.publication.verification import finalize_execution
from core.replay.isolated import load_verified_snapshot, replay_bundle
from services.durable_worker.worker import process_event_once
from services.ingestion_api.invoice_imports import persist_invoice_import


def _write_out_of_period_csv(path: Path) -> None:
    path.write_text(
        "invoice_line_id,segment_id,billing_period_id,source_reference,invoice_amount_usd,occurred_at,first_observed_at\n"
        "before,A,2026-11-01_UTC,synthetic/before,0.05,2026-10-31T23:59:59Z,2026-11-20T00:00:01Z\n"
        "at_end,A,2026-11-01_UTC,synthetic/at-end,0.07,2026-12-01T00:00:00Z,2026-11-20T00:00:01Z\n",
        encoding="utf-8",
    )


def _seed_zero_charge_with_invoice(api_harness, artifacts: Path, csv_path: Path) -> dict:
    logical = uuid4().hex
    attempt = uuid4().hex
    generation = uuid4().hex
    app = api_harness.receipt(
        origin="SYNTHETIC",
        outcome="APP_OBSERVED_FAILURE",
        logical_request_id=logical,
        provider_attempt_id=attempt,
        provider_generation_id=generation,
    )
    app.update(occurred_at="2026-11-20T00:00:00Z", first_observed_at="2026-11-20T00:00:01Z")
    provider = api_harness.receipt(
        source_kind="PROVIDER",
        origin="SYNTHETIC",
        logical_request_id=logical,
        provider_attempt_id=attempt,
        provider_generation_id=generation,
    )
    provider.update(
        occurred_at="2026-11-21T00:00:00Z",
        first_observed_at="2026-11-21T00:00:01Z",
        known_provider_cost_usd="0.01",
    )
    receipts = [app, provider]
    for token, body in (("app", app), ("provider", provider)):
        assert api_harness.post(token, body).status_code == 201
        assert process_event_once(
            tenant_id=api_harness.tenant_id,
            source_kind=body["source_kind"],
            source_event_id=body["source_event_id"],
        )
    imported = import_invoice_csv(
        csv_path,
        tenant_id=api_harness.tenant_id,
        expected_segments=("A",),
        coverage_path=artifacts / "invoice-coverage.json",
    )
    with psycopg.connect(DATABASE_URL) as db:
        persisted = persist_invoice_import(
            db,
            tenant_id=api_harness.tenant_id,
            invoice_import_id=uuid4().hex,
            billing_period_id="2026-11-01_UTC",
            first_observed_at=datetime(2026, 11, 30, 14, 0, 1, tzinfo=UTC),
            import_result=imported,
        )
        db.execute(
            "INSERT INTO meterproof.price_policies VALUES "
            "(%s,'p3-v1','USD',0.05,'ROUND_HALF_EVEN','2026-11-01T00:00:00Z')",
            (api_harness.tenant_id,),
        )
    for event in persisted.source_event_ids:
        assert process_event_once(
            tenant_id=api_harness.tenant_id,
            source_kind="INVOICE",
            source_event_id=event,
        )
    return {
        "tenant": api_harness.tenant_id,
        "receipts": receipts,
        "ids": sorted({r["source_receipt_id"] for r in [*receipts, *imported.receipts]}),
    }


@pytest.mark.parametrize("zero_charge", [False, True])
def test_all_out_of_period_invoice_import(api_harness, zero_charge):
    artifacts = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof/wave05/fix3-s1") / uuid4().hex
    artifacts.mkdir(parents=True)
    csv = artifacts / "invoice.csv"
    _write_out_of_period_csv(csv)
    if zero_charge:
        population = _seed_zero_charge_with_invoice(api_harness, artifacts, csv)
    else:
        population = seed(api_harness, artifacts, expected_segments=("A",), invoice_path=csv)

    frozen, _ = freeze(population, artifacts / "bundle")
    snapshot = load_verified_snapshot(artifacts / "bundle", ROOT)
    with psycopg.connect(DATABASE_URL) as db:
        run = begin_execution(db, frozen.manifest, "P3-F1")
    candidate = replay_bundle(artifacts / "bundle", ROOT, DATABASE_URL, artifacts, run_id=run)
    oracle = oracle_for(snapshot)

    status, keys = compare_candidates(
        candidate["rows"],
        oracle,
        left_manifest_sha256=frozen.manifest["manifest_sha256"],
        right_manifest_sha256=frozen.manifest["manifest_sha256"],
    )
    assert status == "EQUAL", keys

    expected_delta = "0.000000000000" if zero_charge else "-0.050000000000"
    for side in (candidate["rows"][0]["facts"], oracle[0]["facts"]):
        assert side["invoice_amount_usd"] == "0.000000000000"
        assert side["invoice_delta"] == expected_delta
        assert side["counted_invoice_source_event_ids"] == []

    with psycopg.connect(DATABASE_URL) as db:
        decision = finalize_execution(db, snapshot, candidate, run, "P3-F1", oracle)
        assert decision["comparison_status"] == "EQUAL"
        if zero_charge:
            assert decision["business_verdict"] == "VERIFIED"
            assert decision["published_eligible"]
            report = publish(db, tenant_id=population["tenant"], run_id=run, scope="P3-F1")
            assert report["business_verdict"] == "VERIFIED"
            assert report["customer_charge_usd"] == "0.00"
            assert report["invoice_amount_usd"] == "0.000000000000"
        else:
            assert decision["business_verdict"] != "VERIFIED"
            assert decision["business_verdict"] == "MISMATCH"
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


def test_in_scope_null_invoice_totals_fail_closed(api_harness):
    artifacts = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof/wave05/fix3-s1-null") / uuid4().hex
    artifacts.mkdir(parents=True)
    csv = artifacts / "invoice.csv"
    _write_out_of_period_csv(csv)
    population = _seed_zero_charge_with_invoice(api_harness, artifacts, csv)

    frozen, _ = freeze(population, artifacts / "bundle")
    snapshot = load_verified_snapshot(artifacts / "bundle", ROOT)
    with psycopg.connect(DATABASE_URL) as db:
        run = begin_execution(db, frozen.manifest, "P3-F1")
    candidate = replay_bundle(artifacts / "bundle", ROOT, DATABASE_URL, artifacts, run_id=run)
    oracle = oracle_for(snapshot)

    for rows in (candidate["rows"], oracle):
        rows[0]["facts"]["invoice_amount_usd"] = None
        rows[0]["facts"]["invoice_delta"] = None
        rows[0]["facts"]["counted_invoice_source_event_ids"] = []
    candidate["candidate_digest"] = canonical_sha256(candidate["rows"])

    with psycopg.connect(DATABASE_URL) as db:
        decision = finalize_execution(db, snapshot, candidate, run, "P3-F1", oracle)
        assert decision["comparison_status"] == "EQUAL"
        assert decision["business_verdict"] != "VERIFIED"
        assert decision["business_verdict"] == "UNDETERMINED"
        assert not decision["published_eligible"]
        assert "INVOICE_NULL_AMOUNT_OR_DELTA" in decision["coverage"]["unresolved_items"]
        stored_unresolved = db.execute(
            "SELECT unresolved_items FROM meterproof.verification_decisions "
            "WHERE tenant_id=%s AND run_id=%s AND scope='P3-F1'",
            (population["tenant"], run),
        ).fetchone()
        assert stored_unresolved is not None
        assert "INVOICE_NULL_AMOUNT_OR_DELTA" in stored_unresolved[0]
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
