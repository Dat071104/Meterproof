"""Fresh and populated predecessor compatibility in a disposable local database."""

import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import psycopg
from conftest import DATABASE_URL
from psycopg import sql

from services.ingestion_api.auth import APIClient, ProviderBinding
from services.ingestion_api.storage import ingest_receipt

ROOT = Path(__file__).resolve().parents[2]


def alembic(url, *args):
    return subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "infra/db/alembic.ini", *args],
        cwd=ROOT,
        env={**os.environ, "METERPROOF_DATABASE_URL": url},
        capture_output=True,
        text=True,
        check=False,
    )


def test_populated_predecessor_downgrade_and_revision_only_refusal(monkeypatch):
    name = "p31_" + uuid4().hex
    base = DATABASE_URL.rsplit("/", 1)[0]
    url = base + "/" + name
    with psycopg.connect(base + "/postgres", autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    try:
        result = alembic(url, "upgrade", "0004")
        assert result.returncode == 0, result.stderr
        monkeypatch.setenv("METERPROOF_DATABASE_URL", url)
        body = {
            "schema_version": "1",
            "source_receipt_id": "revision-a",
            "source_event_id": "event-a",
            "tenant_id": "migration-synthetic",
            "source_kind": "PROVIDER",
            "origin": "SYNTHETIC",
            "logical_request_id": None,
            "provider_attempt_id": None,
            "provider_generation_id": "g",
            "occurred_at": "2026-12-01T00:00:01Z",
            "first_observed_at": "2026-12-01T00:00:02Z",
            "outcome": "PROVIDER_CONFIRMED_BILLED",
            "known_provider_cost_usd": "0.001",
            "provider_amount_evidence_id": "synthetic-evidence-a",
            "redaction_status": "SANITIZED",
        }
        assert isinstance(body["tenant_id"], str)
        client = APIClient(body["tenant_id"], ProviderBinding("synthetic", "migration-account"))
        ingest_receipt(body, client)
        for args in (("upgrade", "head"), ("downgrade", "0004"), ("upgrade", "head")):
            result = alembic(url, *args)
            assert result.returncode == 0, result.stderr
            with psycopg.connect(url) as db:
                assert db.execute("SELECT count(*) FROM meterproof.source_receipts").fetchone() == (
                    1,
                )
        with psycopg.connect(url) as db:
            assert db.execute(
                "SELECT revision_number FROM meterproof.provider_observation_revisions"
            ).fetchone() == (1,)
        ingest_receipt(
            dict(
                body,
                source_receipt_id="revision-b",
                source_event_id="event-b",
                known_provider_cost_usd="0.0002",
            ),
            client,
        )
        with psycopg.connect(url) as db:
            current_revision = db.execute("SELECT version_num FROM alembic_version").fetchone()
            before = db.execute(
                "SELECT to_jsonb(r) FROM meterproof.source_receipts r ORDER BY source_receipt_id"
            ).fetchall()
        result = alembic(url, "downgrade", "0004")
        assert result.returncode != 0 and "would lose revision history" in result.stderr
        with psycopg.connect(url) as db:
            assert (
                db.execute(
                    "SELECT to_jsonb(r) FROM meterproof.source_receipts r ORDER BY source_receipt_id"
                ).fetchall()
                == before
            )
            assert (
                db.execute("SELECT version_num FROM alembic_version").fetchone() == current_revision
            )
    finally:
        with psycopg.connect(base + "/postgres", autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))
