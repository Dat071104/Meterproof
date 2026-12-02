"""S3 (R1b): coverage gate requires all admitted invoice imports for the billing period."""

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from conftest import DATABASE_URL
from p3_support import ROOT, freeze, oracle_for, seed

from core.evidence.adapters.invoice_csv import import_invoice_csv
from core.publication.publisher import PublicationDenied, begin_execution, publish
from core.publication.verification import finalize_execution
from core.replay.isolated import load_verified_snapshot, replay_bundle
from services.durable_worker.worker import process_event_once
from services.ingestion_api.invoice_imports import persist_invoice_import


def _persist_csv(
    tenant_id: str,
    artifacts: Path,
    name: str,
    *,
    billing_period_id: str,
    occurred_at: str,
    first_observed_at: str,
    amount: str,
    persisted_observed_at: datetime,
):
    csv = artifacts / f"{name}.csv"
    csv.write_text(
        "invoice_line_id,segment_id,billing_period_id,source_reference,invoice_amount_usd,occurred_at,first_observed_at\n"
        f"{name},A,{billing_period_id},synthetic/{name},{amount},{occurred_at},{first_observed_at}\n",
        encoding="utf-8",
    )
    imported = import_invoice_csv(
        csv,
        tenant_id=tenant_id,
        expected_segments=("A",),
        coverage_path=artifacts / f"{name}-coverage.json",
    )
    import_id = f"imp-{name}-{uuid4().hex[:8]}"
    with psycopg.connect(DATABASE_URL) as db:
        persisted = persist_invoice_import(
            db,
            tenant_id=tenant_id,
            invoice_import_id=import_id,
            billing_period_id=billing_period_id,
            first_observed_at=persisted_observed_at,
            import_result=imported,
        )
    for event_id in persisted.source_event_ids:
        assert process_event_once(
            tenant_id=tenant_id,
            source_kind="INVOICE",
            source_event_id=event_id,
        )
    return import_id, [str(r["source_receipt_id"]) for r in imported.receipts]


@pytest.mark.parametrize("select_both", [False, True])
def test_period_invoice_imports_must_all_be_declared(api_harness, select_both):
    artifacts = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof/wave05/fix3-s3") / uuid4().hex
    artifacts.mkdir(parents=True)
    csv_x = artifacts / "import_x.csv"
    csv_x.write_text(
        "invoice_line_id,segment_id,billing_period_id,source_reference,invoice_amount_usd,occurred_at,first_observed_at\n"
        "x1,A,2026-11-01_UTC,synthetic/x1,0.05,2026-11-20T00:00:00Z,2026-11-20T00:00:01Z\n",
        encoding="utf-8",
    )
    population = seed(api_harness, artifacts, expected_segments=("A",), invoice_path=csv_x)

    with psycopg.connect(DATABASE_URL) as db:
        x_imports = db.execute(
            "SELECT invoice_import_id FROM meterproof.invoice_imports WHERE tenant_id=%s",
            (population["tenant"],),
        ).fetchall()
    assert len(x_imports) == 1
    import_x_id = x_imports[0][0]

    import_y_id, y_receipt_ids = _persist_csv(
        population["tenant"],
        artifacts,
        "import_y",
        billing_period_id="2026-11-01_UTC",
        occurred_at="2026-11-25T00:00:00Z",
        first_observed_at="2026-11-25T00:00:01Z",
        amount="0",
        persisted_observed_at=datetime(2026, 11, 30, 15, 0, 0, tzinfo=UTC),
    )
    other_period_id, _ = _persist_csv(
        population["tenant"],
        artifacts,
        "other_period",
        billing_period_id="2026-10-01_UTC",
        occurred_at="2026-10-15T00:00:00Z",
        first_observed_at="2026-10-15T00:00:01Z",
        amount="0.99",
        persisted_observed_at=datetime(2026, 10, 31, 12, 0, 0, tzinfo=UTC),
    )
    post_cut_id, _ = _persist_csv(
        population["tenant"],
        artifacts,
        "post_cut",
        billing_period_id="2026-11-01_UTC",
        occurred_at="2026-11-28T00:00:00Z",
        first_observed_at="2026-12-02T00:00:01Z",
        amount="0.11",
        persisted_observed_at=datetime(2026, 12, 2, 0, 0, 1, tzinfo=UTC),
    )

    if select_both:
        population["ids"] = sorted({*population["ids"], *y_receipt_ids})

    frozen, _ = freeze(population, artifacts / "bundle")
    period_imports = frozen.manifest["invoice_scope"]["period_import_ids"]
    assert period_imports == sorted([import_x_id, import_y_id])
    assert other_period_id not in period_imports
    assert post_cut_id not in period_imports

    snapshot = load_verified_snapshot(artifacts / "bundle", ROOT)
    with psycopg.connect(DATABASE_URL) as db:
        run = begin_execution(db, frozen.manifest, "P3-F1")
    candidate = replay_bundle(artifacts / "bundle", ROOT, DATABASE_URL, artifacts, run_id=run)
    with psycopg.connect(DATABASE_URL) as db:
        decision = finalize_execution(db, snapshot, candidate, run, "P3-F1", oracle_for(snapshot))
        assert decision["comparison_status"] == "EQUAL"
        if not select_both:
            assert not decision["published_eligible"]
            assert decision["business_verdict"] == "UNDETERMINED"
            assert "UNDECLARED_INVOICE_IMPORT" in decision["coverage"]["unresolved_items"]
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
            assert decision["business_verdict"] == "VERIFIED"
            assert decision["published_eligible"]
            assert set(frozen.manifest["invoice_scope"]["event_ids_by_import_id"]) == {
                import_x_id,
                import_y_id,
            }
            assert len(candidate["rows"][0]["facts"]["counted_invoice_source_event_ids"]) == 2
            report = publish(db, tenant_id=population["tenant"], run_id=run, scope="P3-F1")
            assert report["business_verdict"] == "VERIFIED"
            assert report["invoice_amount_usd"] == "0.050000000000"
