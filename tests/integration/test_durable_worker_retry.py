"""P2.2 bounded backoff and dead-letter behavior."""

from __future__ import annotations

import hashlib
import os
from uuid import uuid4

import psycopg
import pytest
from psycopg.types.json import Jsonb

from services.durable_worker.worker import process_event_once, retry_delay_seconds

DATABASE_URL = os.getenv(
    "METERPROOF_DATABASE_URL",
    "postgresql://meterproof_local:meterproof_local_only@127.0.0.1:54329/meterproof",
).replace("postgresql+psycopg://", "postgresql://", 1)


def test_worker_retry_delay_is_exponential_and_capped() -> None:
    assert [retry_delay_seconds(attempt) for attempt in range(1, 7)] == [2, 4, 8, 16, 32, 60]


@pytest.mark.integration
@pytest.mark.skipif(
    os.getenv("METERPROOF_DB_SMOKE") != "1",
    reason="set METERPROOF_DB_SMOKE=1 to run against the local Compose database",
)
def test_worker_marks_fifth_failed_attempt_dead(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("METERPROOF_TEST_MODE", "1")
    tenant_id = f"p2-dead-{uuid4().hex}"
    source_event_id = uuid4().hex
    payload = {"source_receipt_id": uuid4().hex}
    payload_digest = hashlib.sha256(source_event_id.encode("utf-8")).hexdigest()
    with psycopg.connect(DATABASE_URL) as connection:
        connection.execute(
            "INSERT INTO meterproof.outbox_events "
            "(tenant_id, source_kind, source_event_id, aggregate_id, event_type, payload, payload_sha256) "
            "VALUES (%s, 'APP', %s, %s, 'source.received', %s, %s)",
            (tenant_id, source_event_id, source_event_id, Jsonb(payload), payload_digest),
        )

    for attempt in range(1, 6):
        assert process_event_once(
            tenant_id=tenant_id,
            source_kind="APP",
            source_event_id=source_event_id,
            worker_id=f"dead-letter-test-{attempt}",
        )
        with psycopg.connect(DATABASE_URL) as connection:
            event_state = connection.execute(
                "SELECT status, attempt_count, error_class FROM meterproof.outbox_events "
                "WHERE tenant_id = %s AND source_kind = 'APP' AND source_event_id = %s",
                (tenant_id, source_event_id),
            ).fetchone()
            lease_count = connection.execute(
                "SELECT count(*) FROM meterproof.job_leases "
                "WHERE tenant_id = %s AND source_kind = 'APP' AND source_event_id = %s",
                (tenant_id, source_event_id),
            ).fetchone()
            if attempt < 5:
                connection.execute(
                    "UPDATE meterproof.outbox_events SET available_at = now() - interval '1 second' "
                    "WHERE tenant_id = %s AND source_kind = 'APP' AND source_event_id = %s",
                    (tenant_id, source_event_id),
                )
        assert event_state is not None
        assert event_state[1] == attempt
        assert event_state[2] == "NormalizationError"
        assert lease_count == (0,)
        assert event_state[0] == ("DEAD" if attempt == 5 else "PENDING")
