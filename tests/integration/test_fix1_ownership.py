"""Attempt-only predecessor ownership survives head migration and denies admissions."""

from uuid import uuid4

import psycopg
import pytest
from conftest import DATABASE_URL
from psycopg import sql
from psycopg.types.json import Jsonb
from test_p3_migration import alembic

from services.ingestion_api.contracts import canonical_payload_sha256


@pytest.mark.parametrize("contradictory", [False, True])
def test_attempt_only_predecessor_ownership(api_harness, monkeypatch, contradictory):
    name = "fix1_" + uuid4().hex
    base = DATABASE_URL.rsplit("/", 1)[0]
    url = base + "/" + name
    with psycopg.connect(base + "/postgres", autocommit=True) as db:
        db.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    try:
        assert alembic(url, "upgrade", "0004").returncode == 0
        with psycopg.connect(url) as db:
            for tenant, logical, attempt, generation in (
                ("legacy-owner", "owner-request", "owner-attempt", "legacy-generation"),
                (api_harness.tenant_id, "competitor-request", "competitor-attempt", None),
            ):
                db.execute(
                    "INSERT INTO meterproof.request_intents(tenant_id,logical_request_id,origin) VALUES (%s,%s,'SYNTHETIC')",
                    (tenant, logical),
                )
                db.execute(
                    "INSERT INTO meterproof.provider_attempts(tenant_id,provider_attempt_id,logical_request_id,provider_id,provider_account_ref,provider_generation_id) VALUES (%s,%s,%s,'openrouter','openrouter-sandbox-01',%s)",
                    (tenant, attempt, logical, generation),
                )
        if contradictory:
            assert alembic(url, "upgrade", "0007").returncode == 0
            with psycopg.connect(url) as db:
                db.execute(
                    "ALTER TABLE meterproof.provider_generation_owners DISABLE TRIGGER trg_generation_owner_writer"
                )
                db.execute(
                    "INSERT INTO meterproof.provider_generation_owners VALUES ('openrouter','openrouter-sandbox-01','legacy-generation','contradiction',NULL,'SYNTHETIC')"
                )
                db.execute(
                    "ALTER TABLE meterproof.provider_generation_owners ENABLE TRIGGER trg_generation_owner_writer"
                )
            result = alembic(url, "upgrade", "head")
            assert result.returncode != 0
            assert "CONTRADICTORY_GENERATION_OWNERSHIP" in result.stderr
            with psycopg.connect(url) as db:
                assert db.execute("SELECT version_num FROM alembic_version").fetchone() == ("0007",)
                assert db.execute(
                    "SELECT tenant_id FROM meterproof.provider_generation_owners"
                ).fetchall() == [("contradiction",)]
                assert db.execute(
                    "SELECT count(*) FROM information_schema.columns WHERE table_schema='meterproof' AND table_name='invoice_imports' AND column_name='coverage_evidence'"
                ).fetchone() == (0,)
            return
        result = alembic(url, "upgrade", "head")
        assert result.returncode == 0, result.stderr
        with psycopg.connect(url) as db:
            assert db.execute(
                "SELECT tenant_id,provider_attempt_id FROM meterproof.provider_generation_owners"
            ).fetchall() == [("legacy-owner", "owner-attempt")]
        monkeypatch.setenv("METERPROOF_DATABASE_URL", url)
        for linked in (False, True):
            body = api_harness.receipt(
                source_kind="PROVIDER",
                origin="SYNTHETIC",
                provider_generation_id="legacy-generation",
                logical_request_id="competitor-request" if linked else None,
                provider_attempt_id="competitor-attempt" if linked else None,
            )
            assert api_harness.post("provider", body).status_code == 409
            with psycopg.connect(url) as db:
                with pytest.raises(psycopg.errors.UniqueViolation), db.transaction():
                    digest = canonical_payload_sha256(body)
                    db.execute(
                        "INSERT INTO meterproof.outbox_events(tenant_id,source_kind,source_event_id,aggregate_id,event_type,payload,payload_sha256) VALUES (%s,'PROVIDER',%s,'legacy-generation','source.received',%s,%s)",
                        (api_harness.tenant_id, body["source_event_id"], Jsonb(body), digest),
                    )
                    db.execute(
                        "INSERT INTO meterproof.source_receipts(tenant_id,source_receipt_id,schema_version,source_event_id,payload_sha256,origin,source_kind,logical_request_id,provider_attempt_id,provider_generation_id,occurred_at,first_observed_at,outcome,known_provider_cost_usd,provider_amount_evidence_id,redaction_status,provider_id,provider_account_ref) VALUES (%s,%s,'1',%s,%s,'SYNTHETIC','PROVIDER',%s,%s,'legacy-generation',%s,%s,%s,%s,%s,'SANITIZED','openrouter','openrouter-sandbox-01')",
                        (
                            api_harness.tenant_id,
                            body["source_receipt_id"],
                            body["source_event_id"],
                            digest,
                            body["logical_request_id"],
                            body["provider_attempt_id"],
                            body["occurred_at"],
                            body["first_observed_at"],
                            body["outcome"],
                            body["known_provider_cost_usd"],
                            body["provider_amount_evidence_id"],
                        ),
                    )
                for table in ("source_receipts", "outbox_events", "provider_observation_revisions"):
                    assert db.execute(
                        sql.SQL("SELECT count(*) FROM meterproof.{}").format(sql.Identifier(table))
                    ).fetchone() == (0,)
    finally:
        with psycopg.connect(base + "/postgres", autocommit=True) as db:
            db.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))
