"""SYNTHETIC revision identity and cut controls for WAVE-05."""

from uuid import uuid4

import psycopg
import pytest
from conftest import DATABASE_URL


def test_new_observations_are_revisions_but_redelivery_is_not(api_harness):
    a = api_harness.receipt(source_kind="PROVIDER")
    assert api_harness.post("provider", a).status_code == 201
    b = dict(
        a,
        source_receipt_id=uuid4().hex,
        source_event_id=uuid4().hex,
        known_provider_cost_usd="0.0002",
    )
    assert api_harness.post("provider", b).status_code == 201
    assert api_harness.post("provider", a).status_code == 200
    changed = dict(a, known_provider_cost_usd="0.9")
    assert api_harness.post("provider", changed).status_code == 409
    c = dict(a, source_receipt_id=uuid4().hex, source_event_id=uuid4().hex)
    assert api_harness.post("provider", c).status_code == 201
    with psycopg.connect(DATABASE_URL) as db:
        assert db.execute(
            "SELECT revision_number FROM meterproof.provider_observation_revisions "
            "WHERE tenant_id=%s ORDER BY revision_number",
            (api_harness.tenant_id,),
        ).fetchall() == [(1,), (2,), (3,)]


def test_new_revision_cannot_backdate_knowledge(api_harness):
    a = api_harness.receipt(source_kind="PROVIDER")
    assert api_harness.post("provider", a).status_code == 201
    forward = dict(
        a,
        source_receipt_id=uuid4().hex,
        source_event_id=uuid4().hex,
        first_observed_at="2026-12-02T00:00:00Z",
        known_provider_cost_usd="0.0002",
    )
    assert api_harness.post("provider", forward).status_code == 201
    b = dict(
        a,
        source_receipt_id=uuid4().hex,
        source_event_id=uuid4().hex,
        first_observed_at="2026-11-01T00:00:00Z",
    )
    assert api_harness.post("provider", b).status_code == 409
    assert api_harness.count_event_rows(b["source_event_id"]) == (0, 0)


def test_revision_allocation_is_atomic_with_outbox_and_retry(api_harness):
    from services.durable_worker.normalizer import normalize_outbox_event

    a = api_harness.receipt(source_kind="PROVIDER")
    assert api_harness.post("provider", a).status_code == 201
    with psycopg.connect(DATABASE_URL) as db:
        row = db.execute(
            "SELECT payload,payload_sha256 FROM meterproof.outbox_events "
            "WHERE tenant_id=%s AND source_event_id=%s",
            (api_harness.tenant_id, a["source_event_id"]),
        ).fetchone()
        assert row is not None
        for _ in range(2):
            normalize_outbox_event(
                db,
                tenant_id=api_harness.tenant_id,
                source_kind="PROVIDER",
                source_event_id=a["source_event_id"],
                outbox_payload=row[0],
                outbox_payload_sha256=row[1],
            )
        assert db.execute(
            "SELECT count(*) FROM meterproof.provider_observation_revisions WHERE tenant_id=%s",
            (api_harness.tenant_id,),
        ).fetchone() == (1,)


@pytest.mark.parametrize("operation", ["UPDATE", "DELETE", "TRUNCATE"])
def test_revisions_reject_mutation(api_harness, operation):
    a = api_harness.receipt(source_kind="PROVIDER")
    assert api_harness.post("provider", a).status_code == 201
    query = {
        "UPDATE": "UPDATE meterproof.provider_observation_revisions SET revision_number=9",
        "DELETE": "DELETE FROM meterproof.provider_observation_revisions",
        "TRUNCATE": "TRUNCATE meterproof.provider_observation_revisions",
    }[operation]
    with (
        psycopg.connect(DATABASE_URL) as db,
        pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState),
    ):
        db.execute(query)


@pytest.mark.parametrize(
    "table", ["source_admissions", "provider_observation_revisions", "provider_generation_owners"]
)
def test_server_metadata_cannot_be_forged(api_harness, table):
    a = api_harness.receipt(source_kind="PROVIDER")
    assert api_harness.post("provider", a).status_code == 201
    with (
        psycopg.connect(DATABASE_URL) as db,
        pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState),
    ):
        db.execute(f"INSERT INTO meterproof.{table} SELECT * FROM meterproof.{table} LIMIT 1")


def test_competing_revisions_allocate_unique_monotonic_numbers(api_harness):
    from concurrent.futures import ThreadPoolExecutor

    a = api_harness.receipt(source_kind="PROVIDER")
    assert api_harness.post("provider", a).status_code == 201
    revisions = [
        dict(a, source_event_id=uuid4().hex, source_receipt_id=uuid4().hex) for _ in range(2)
    ]
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(lambda r: api_harness.post("provider", r).status_code, revisions))
    assert statuses == [201, 201]
    with psycopg.connect(DATABASE_URL) as db:
        assert db.execute(
            "SELECT revision_number FROM meterproof.provider_observation_revisions "
            "WHERE tenant_id=%s ORDER BY revision_number",
            (api_harness.tenant_id,),
        ).fetchall() == [(1,), (2,), (3,)]


def test_competing_generation_owners_cannot_cross_tenants():
    from concurrent.futures import ThreadPoolExecutor

    from services.ingestion_api.auth import APIClient, ProviderBinding
    from services.ingestion_api.generation_guard import GenerationAttemptConflict
    from services.ingestion_api.storage import ingest_receipt

    generation = uuid4().hex
    binding = ProviderBinding("synthetic-provider", "competing-account")

    def insert(index):
        tenant = "competing-" + uuid4().hex
        body = {
            "schema_version": "1",
            "source_receipt_id": uuid4().hex,
            "source_event_id": uuid4().hex,
            "origin": "SYNTHETIC",
            "source_kind": "PROVIDER",
            "tenant_id": tenant,
            "provider_generation_id": generation,
            "logical_request_id": None,
            "provider_attempt_id": None,
            "occurred_at": "2026-12-01T00:00:00Z",
            "first_observed_at": "2026-12-01T00:00:01Z",
            "outcome": "PROVIDER_CONFIRMED_NOT_BILLED",
            "redaction_status": "SANITIZED",
        }
        try:
            ingest_receipt(body, APIClient(tenant, binding))
            return "admitted"
        except GenerationAttemptConflict:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(insert, range(2))) == ["admitted", "conflict"]
