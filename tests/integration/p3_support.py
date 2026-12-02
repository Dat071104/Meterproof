"""Independent SYNTHETIC P3 source population, persisted through real writers."""

import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import psycopg
from conftest import DATABASE_URL

from core.evidence.adapters.invoice_csv import import_invoice_csv
from core.replay.seal_snapshot import seal_frozen
from services.durable_worker.worker import process_event_once
from services.ingestion_api.invoice_imports import persist_invoice_import
from tools.meterproof.freeze_manifest import freeze_manifest

ROOT = Path(__file__).resolve().parents[2]
PERIOD = {
    "billing_period_id": "2026-11-01_UTC",
    "start": "2026-11-01T00:00:00Z",
    "end": "2026-12-01T00:00:00Z",
    "time_zone": "UTC",
}


def seed(
    harness, artifacts, *, expected_segments=("invoice-2026-11",), scenario=None, invoice_path=None
):
    logical = uuid4().hex
    receipts = []
    pending = None
    for index in range(2):
        attempt, generation = uuid4().hex, uuid4().hex
        app = harness.receipt(
            origin="SYNTHETIC",
            outcome="APP_OBSERVED_SUCCESS",
            logical_request_id=logical,
            provider_attempt_id=attempt,
            provider_generation_id=generation,
        )
        app.update(occurred_at="2026-11-20T00:00:00Z", first_observed_at="2026-11-20T00:00:01Z")
        provider = harness.receipt(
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
        if index == 0 and scenario in {"timeout", "no-generation"}:
            app["outcome"] = "UNKNOWN_PROVIDER_OUTCOME"
            pending = provider
            if scenario == "no-generation":
                app["provider_generation_id"] = None
        elif index == 0 and scenario == "unlinked":
            pending = dict(provider)
            provider["logical_request_id"] = None
            provider["provider_attempt_id"] = None
        pairs = (
            (("app", app),)
            if index == 0 and scenario in {"timeout", "no-generation"}
            else (("app", app), ("provider", provider))
        )
        for token, body in pairs:
            assert harness.post(token, body).status_code == 201
            assert process_event_once(
                tenant_id=harness.tenant_id,
                source_kind=body["source_kind"],
                source_event_id=body["source_event_id"],
            )
            receipts.append(body)
    imported = import_invoice_csv(
        invoice_path or ROOT / "tests/fixtures/p2_invoice/f3_duplicate_delivery.csv",
        tenant_id=harness.tenant_id,
        expected_segments=expected_segments,
        coverage_path=artifacts / "invoice-coverage.json",
    )
    with psycopg.connect(DATABASE_URL) as db:
        persisted = persist_invoice_import(
            db,
            tenant_id=harness.tenant_id,
            invoice_import_id=uuid4().hex,
            billing_period_id=PERIOD["billing_period_id"],
            first_observed_at=datetime(2026, 11, 30, 14, 0, 1, tzinfo=UTC),
            import_result=imported,
        )
        db.execute(
            "INSERT INTO meterproof.price_policies VALUES (%s,'p3-v1','USD',0.05,'ROUND_HALF_EVEN','2026-11-01T00:00:00Z'),(%s,'p3-v2','USD',0.06,'ROUND_HALF_EVEN','2026-11-01T00:00:00Z')",
            (harness.tenant_id, harness.tenant_id),
        )
    for event in persisted.source_event_ids:
        assert process_event_once(
            tenant_id=harness.tenant_id, source_kind="INVOICE", source_event_id=event
        )
    return {
        "pending": pending,
        "tenant": harness.tenant_id,
        "receipts": receipts,
        "ids": sorted({r["source_receipt_id"] for r in [*receipts, *imported.receipts]}),
    }


def freeze(
    population,
    destination,
    *,
    policy="p3-v1",
    parent=None,
    mutant=False,
    scope="P3-F1",
    as_known_at="2026-12-01T00:00:00Z",
):
    model_vars = {}
    if mutant:
        model_vars["mp004_wrong_bill_per_attempt"] = True
    with psycopg.connect(DATABASE_URL) as db:
        frozen = freeze_manifest(
            db,
            tenant_id=population["tenant"],
            run_id=uuid4().hex,
            billing_period=PERIOD,
            origin="SYNTHETIC",
            as_known_at=as_known_at,
            price_policy_version=policy,
            candidate_receipt_ids={scope: population["ids"]},
            candidate_source_exclusions={scope: []},
            sql_git_sha=subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
            ).strip(),
            oracle_fixture_sha256=hashlib.sha256(
                json.dumps(
                    {"fixture": "P3-F1", "source_ids": population["ids"]}, sort_keys=True
                ).encode()
            ).hexdigest(),
            sql_model_vars=model_vars,
            include_snapshot=True,
            parent_bundle_digest=parent,
        )
    digest = seal_frozen(frozen, destination, ROOT)
    return frozen, digest


def oracle_for(snapshot, scope="P3-F1", as_known_at="2026-12-01T00:00:00Z"):
    from independent_oracle import replay_fixture

    manifest = snapshot["source_manifest"]
    ids = set(manifest["candidate_receipt_ids"][scope])
    return replay_fixture(
        {
            "fixture_id": scope,
            "scope": {
                "invoice_included": any(
                    r["source_kind"] == "INVOICE"
                    for rid, r in snapshot["oracle_export"]["receipts_by_id"].items()
                    if rid in ids
                )
            },
            "origin": manifest["origin"],
            "billing_period": manifest["billing_period"],
            "price_policy": manifest["price_policy"],
            "source_cut": {
                "rule": "include source receipts with first_observed_at <= as_known_at",
                "as_known_at": manifest["as_known_at"],
            },
            "provider_scope": manifest["external_provider_scope"],
            "pinned_cut": snapshot["oracle_export"]["pinned_cut"],
            "receipts": [
                r for rid, r in snapshot["oracle_export"]["receipts_by_id"].items() if rid in ids
            ],
        },
        case_id=scope,
    )
