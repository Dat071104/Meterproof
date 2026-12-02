"""P3.2 lifecycle transitions are enforced even for raw SQL callers."""

from pathlib import Path
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from conftest import DATABASE_URL
from sqlalchemy import create_engine
from test_dbt_seed_fixture import seed_dbt_cut_fixture


def test_replay_run_lifecycle_and_immutability():
    engine = create_engine(DATABASE_URL.replace("postgresql://", "postgresql+psycopg://"))
    try:
        with engine.begin() as connection:
            fixture: dict[str, Any] = seed_dbt_cut_fixture(connection)
        manifest = fixture["variables"]["source_manifest"]
        tenant, digest = manifest["tenant_id"], manifest["manifest_sha256"]
        run = uuid4().hex
        with psycopg.connect(DATABASE_URL) as db:
            with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState), db.transaction():
                db.execute(
                    "INSERT INTO meterproof.replay_runs(tenant_id,run_id,manifest_sha256,state) VALUES (%s,%s,%s,'COMPLETED')",
                    (tenant, run, digest),
                )
            db.execute(
                "INSERT INTO meterproof.replay_runs(tenant_id,run_id,manifest_sha256,state) VALUES (%s,%s,%s,'PENDING')",
                (tenant, run, digest),
            )
            db.execute(
                "UPDATE meterproof.replay_runs SET state='RUNNING',started_at=clock_timestamp() WHERE tenant_id=%s AND run_id=%s",
                (tenant, run),
            )
            with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState), db.transaction():
                db.execute(
                    "UPDATE meterproof.replay_runs SET manifest_sha256=%s WHERE tenant_id=%s AND run_id=%s",
                    ("0" * 64, tenant, run),
                )
            db.execute(
                "UPDATE meterproof.replay_runs SET state='COMPLETED',completed_at=clock_timestamp() WHERE tenant_id=%s AND run_id=%s",
                (tenant, run),
            )
            for query in [
                "UPDATE meterproof.replay_runs SET state='RUNNING'",
                "DELETE FROM meterproof.replay_runs",
                "TRUNCATE meterproof.replay_runs CASCADE",
            ]:
                with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState), db.transaction():
                    db.execute(query)
    finally:
        engine.dispose()


def test_freezer_snapshot_seals_typed_bundle(api_harness, tmp_path):
    import hashlib
    import json
    import subprocess

    from core.replay.seal_snapshot import seal_frozen
    from core.replay.sealed_bundle import verify_bundle
    from services.durable_worker.worker import process_event_once
    from tools.meterproof.freeze_manifest import freeze_manifest

    receipt = api_harness.receipt()
    assert api_harness.post("app", receipt).status_code == 201
    assert process_event_once(
        tenant_id=api_harness.tenant_id,
        source_kind="APP",
        source_event_id=receipt["source_event_id"],
    )
    with psycopg.connect(DATABASE_URL) as db:
        db.execute(
            "INSERT INTO meterproof.price_policies VALUES (%s,'seal-v1','USD',0.05,'ROUND_HALF_EVEN','2026-12-01T00:00:00Z')",
            (api_harness.tenant_id,),
        )
    root = Path(__file__).resolve().parents[2]
    with psycopg.connect(DATABASE_URL) as db:
        frozen = freeze_manifest(
            db,
            tenant_id=api_harness.tenant_id,
            run_id=uuid4().hex,
            billing_period={
                "billing_period_id": "2026-12_UTC",
                "start": "2026-12-01T00:00:00Z",
                "end": "2027-01-01T00:00:00Z",
                "time_zone": "UTC",
            },
            origin="SANDBOX",
            as_known_at="2026-12-03T00:00:00Z",
            price_policy_version="seal-v1",
            candidate_receipt_ids={"seal-case": [receipt["source_receipt_id"]]},
            candidate_source_exclusions={"seal-case": []},
            sql_git_sha=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
            oracle_fixture_sha256=hashlib.sha256(b"synthetic-seal").hexdigest(),
            include_snapshot=True,
        )
    destination = tmp_path / "bundle"
    digest = seal_frozen(frozen, destination, root)
    payload = json.loads(verify_bundle(destination)["snapshot.json"])
    assert payload["source_manifest"] == frozen.manifest
    assert (
        payload["tables"]["source_receipts"][0]["source_receipt_id"] == receipt["source_receipt_id"]
    )
    assert payload["oracle_export"]["pinned_cut"]["receipt_ids"] == [receipt["source_receipt_id"]]
    assert len(digest) == 64


def test_every_immutable_fact_rejects_update_delete_and_truncate():
    from psycopg.types.json import Jsonb

    from core.comparator import canonical_json_bytes, canonical_sha256
    from core.publication.publisher import begin_execution

    engine = create_engine(DATABASE_URL.replace("postgresql://", "postgresql+psycopg://"))
    try:
        with engine.begin() as connection:
            fixture: dict[str, Any] = seed_dbt_cut_fixture(connection)
        manifest = fixture["variables"]["source_manifest"]
        tenant, digest = manifest["tenant_id"], manifest["manifest_sha256"]
        run = uuid4().hex
        with psycopg.connect(DATABASE_URL) as db:
            scope = fixture["case_id"]
            run = begin_execution(db, manifest, scope)
            db.execute(
                "UPDATE meterproof.replay_runs SET state='COMPLETED',completed_at=clock_timestamp() WHERE tenant_id=%s AND run_id=%s",
                (tenant, run),
            )
            rows = [
                {
                    "case_id": scope,
                    "origin": "SYNTHETIC",
                    "facts": {
                        "known_provider_spend_usd": "0.000000000000",
                        "customer_charge_usd": "0.00",
                        "invoice_amount_usd": None,
                    },
                }
            ]
            db.execute(
                "INSERT INTO meterproof.batch_candidates VALUES (%s,%s,'candidate',%s,%s)",
                (tenant, run, "0" * 40, canonical_sha256(rows)),
            )
            db.execute(
                "INSERT INTO meterproof.candidate_payloads VALUES (%s,%s,'candidate',%s,%s,%s)",
                (
                    tenant,
                    run,
                    canonical_json_bytes(rows).decode(),
                    Jsonb(rows),
                    manifest["price_policy_version"],
                ),
            )
            db.execute(
                "INSERT INTO meterproof.coverage_evidence VALUES (%s,%s,%s,%s)",
                (
                    tenant,
                    digest,
                    scope,
                    Jsonb(
                        {
                            "manifest_sha256": digest,
                            "passed": True,
                            "receipt_ids": [],
                            "unresolved_items": [],
                            "source_exclusions": [],
                            "correction_policy": manifest["correction_window_policy"],
                        }
                    ),
                ),
            )
            db.execute(
                "INSERT INTO meterproof.verification_decisions(tenant_id,run_id,scope,batch_candidate_id,origin,manifest_sha256,comparison_status,business_verdict,policy_version,published_eligible) VALUES (%s,%s,%s,'candidate','SYNTHETIC',%s,'EQUAL','VERIFIED',%s,true)",
                (tenant, run, scope, digest, manifest["price_policy_version"]),
            )
            db.execute(
                "INSERT INTO meterproof.report_versions(tenant_id,report_version_id,run_id,scope,source_manifest_sha256,origin,business_verdict,published_at,billing_period_id,coverage_note,known_provider_spend_usd,customer_charge_usd) VALUES (%s,'version',%s,%s,%s,'SYNTHETIC','VERIFIED',now(),%s,'SYNTHETIC mutation fixture',0,0)",
                (tenant, run, scope, digest, manifest["billing_period_id"]),
            )
            for table in (
                "source_manifests",
                "batch_candidates",
                "verification_decisions",
                "report_versions",
            ):
                for query in (
                    f"UPDATE meterproof.{table} SET tenant_id=tenant_id WHERE tenant_id=%s",
                    f"DELETE FROM meterproof.{table} WHERE tenant_id=%s",
                    f"TRUNCATE meterproof.{table} CASCADE",
                ):
                    with (
                        pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState),
                        db.transaction(),
                    ):
                        db.execute(query, (tenant,) if "%s" in query else None)
    finally:
        engine.dispose()
