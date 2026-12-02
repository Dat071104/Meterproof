"""FIX2 F1/F2: receipt links, canonical observations and first-failure DLQ."""

from __future__ import annotations

import os
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from conftest import DATABASE_URL, PROVIDER_BINDING
from test_provider_source_binding_db import insert_outbox, insert_receipt

from services.durable_worker.normalizer import NormalizationError, _normalize_app_attempt
from services.durable_worker.worker import process_event_once

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.getenv("METERPROOF_DB_SMOKE") != "1", reason="local DB opt-in required"),
]


def attempts(h: Any) -> tuple[str, str, str]:
    logical, x, y = (uuid4().hex for _ in range(3))
    for attempt in (x, y):
        assert (
            h.post(
                "app", h.receipt(logical_request_id=logical, provider_attempt_id=attempt)
            ).status_code
            == 201
        )
    return logical, x, y


@pytest.mark.parametrize("kind", ["APP", "PROVIDER"])
def test_f1_api_generation_cannot_link_two_intent_attempts(api_harness: Any, kind: str) -> None:
    h = api_harness
    logical, x, y = attempts(h)
    generation = uuid4().hex
    first = h.receipt(
        outcome="APP_OBSERVED_SUCCESS",
        logical_request_id=logical,
        provider_attempt_id=x,
        provider_generation_id=generation,
    )
    assert h.post("app", first).status_code == 201
    second = h.receipt(
        source_kind=kind,
        outcome="APP_OBSERVED_SUCCESS" if kind == "APP" else None,
        logical_request_id=logical,
        provider_attempt_id=y,
        provider_generation_id=generation,
    )
    response = h.post("app", second)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "PROVIDER_GENERATION_ATTEMPT_CONFLICT"
    assert h.count_event_rows(second["source_event_id"]) == (0, 0)
    assert h.post("app", first).status_code == 200


def test_f1_worker_checks_receipt_links(api_harness: Any) -> None:
    h = api_harness
    logical, x, y = attempts(h)
    generation = uuid4().hex
    first = h.receipt(
        outcome="APP_OBSERVED_SUCCESS",
        logical_request_id=logical,
        provider_attempt_id=x,
        provider_generation_id=generation,
    )
    assert h.post("app", first).status_code == 201
    with psycopg.connect(DATABASE_URL) as connection, pytest.raises(NormalizationError):
        _normalize_app_attempt(
            connection,
            tenant_id=h.tenant_id,
            logical_request_id=logical,
            provider_attempt_id=y,
            provider_generation_id=generation,
            **PROVIDER_BINDING,
        )


def test_f1_direct_sql_receipt_link_guard(api_harness: Any) -> None:
    h = api_harness
    logical, x, y = attempts(h)
    generation = uuid4().hex
    first = h.receipt(
        outcome="APP_OBSERVED_SUCCESS",
        logical_request_id=logical,
        provider_attempt_id=x,
        provider_generation_id=generation,
    )
    assert h.post("app", first).status_code == 201
    with psycopg.connect(DATABASE_URL) as connection:
        event = uuid4().hex
        insert_outbox(connection, h.tenant_id, event)
        with pytest.raises(
            psycopg.errors.UniqueViolation, match="PROVIDER_GENERATION_ATTEMPT_CONFLICT"
        ):
            insert_receipt(
                connection,
                tenant_id=h.tenant_id,
                receipt_id=uuid4().hex,
                event_id=event,
                logical_request_id=logical,
                outcome="APP_OBSERVED_SUCCESS",
                provider_attempt_id=y,
                provider_generation_id=generation,
                **PROVIDER_BINDING,
            )


def test_f2_unlinked_provider_reobservation_rejected_without_job(api_harness: Any) -> None:
    h = api_harness
    generation = uuid4().hex
    first = h.receipt(source_kind="PROVIDER", provider_generation_id=generation)
    assert h.post("provider", first).status_code == 201
    assert process_event_once(
        tenant_id=h.tenant_id, source_kind="PROVIDER", source_event_id=first["source_event_id"]
    )
    logical, x, _ = attempts(h)
    second = h.receipt(
        source_kind="PROVIDER",
        logical_request_id=logical,
        provider_attempt_id=x,
        provider_generation_id=generation,
    )
    response = h.post("provider", second)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "PROVIDER_GENERATION_ALREADY_OBSERVED"
    assert h.count_event_rows(second["source_event_id"]) == (0, 0)
    assert h.post("provider", first).status_code == 200


def test_f2_unique_observation_failure_is_dead_on_first_attempt(
    api_harness: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    h = api_harness
    first, second = (h.receipt(source_kind="PROVIDER") for _ in range(2))
    for body in (first, second):
        assert h.post("provider", body).status_code == 201
    assert process_event_once(
        tenant_id=h.tenant_id, source_kind="PROVIDER", source_event_id=first["source_event_id"]
    )

    def conflicting_observation(connection: Any, **kwargs: Any) -> None:
        connection.execute(
            "INSERT INTO meterproof.provider_observations "
            "(tenant_id, source_receipt_id, provider_id, provider_account_ref, provider_generation_id) "
            "VALUES (%s, %s, %s, %s, %s)",
            (
                h.tenant_id,
                second["source_receipt_id"],
                *PROVIDER_BINDING.values(),
                first["provider_generation_id"],
            ),
        )

    # Exercise a real PostgreSQL index violation in an otherwise valid leased job.
    monkeypatch.setattr(
        "services.durable_worker.worker.normalize_outbox_event", conflicting_observation
    )
    assert process_event_once(
        tenant_id=h.tenant_id, source_kind="PROVIDER", source_event_id=second["source_event_id"]
    )
    with psycopg.connect(DATABASE_URL) as connection:
        row = connection.execute(
            "SELECT status, attempt_count, error_class FROM meterproof.outbox_events "
            "WHERE tenant_id=%s AND source_event_id=%s",
            (h.tenant_id, second["source_event_id"]),
        ).fetchone()
    assert row == ("DEAD", 1, "PROVIDER_GENERATION_ALREADY_OBSERVED")
