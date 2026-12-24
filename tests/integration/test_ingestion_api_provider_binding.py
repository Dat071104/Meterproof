"""P2.2 provider-binding, idempotency and tenant-boundary tests."""

from __future__ import annotations

import logging
import os
from typing import Any
from uuid import uuid4

import pytest

from services.durable_worker.worker import process_event_once

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("METERPROOF_DB_SMOKE") != "1",
        reason="set METERPROOF_DB_SMOKE=1 to run against the local Compose database",
    ),
]


def _drain_event(harness: Any, receipt: dict[str, object]) -> None:
    assert process_event_once(
        tenant_id=harness.tenant_id,
        source_kind=str(receipt["source_kind"]),
        source_event_id=str(receipt["source_event_id"]),
        worker_id=f"test-worker-{uuid4().hex}",
    )


def test_unbound_client_generation_id_is_422_without_writes(api_harness: Any) -> None:
    body = api_harness.receipt(
        outcome="APP_OBSERVED_SUCCESS",
        provider_attempt_id=f"attempt-{uuid4().hex}",
        provider_generation_id=f"generation-{uuid4().hex}",
    )

    response = api_harness.post("unbound", body)

    assert response.status_code == 422
    assert api_harness.count_event_rows(str(body["source_event_id"])) == (0, 0)


def test_generation_free_receipt_does_not_require_provider_binding(api_harness: Any) -> None:
    body = api_harness.receipt(
        outcome="APP_OBSERVED_SUCCESS",
        provider_attempt_id=f"attempt-{uuid4().hex}",
    )

    response = api_harness.post("unbound", body)

    assert response.status_code == 201
    assert api_harness.source_binding(str(body["source_receipt_id"])) == (None, None)


def test_binding_is_stored_then_worker_copies_it_without_config_lookup(
    api_harness: Any,
) -> None:
    logical_id = f"logical-{uuid4().hex}"
    attempt_id = f"attempt-{uuid4().hex}"
    generation_id = f"generation-{uuid4().hex}"
    request_intent = api_harness.receipt(logical_request_id=logical_id)
    app_receipt = api_harness.receipt(
        outcome="APP_OBSERVED_SUCCESS",
        logical_request_id=logical_id,
        provider_attempt_id=attempt_id,
        provider_generation_id=generation_id,
    )
    provider_receipt = api_harness.receipt(
        source_kind="PROVIDER",
        outcome="PROVIDER_CONFIRMED_BILLED",
        logical_request_id=logical_id,
        provider_attempt_id=attempt_id,
        provider_generation_id=generation_id,
    )

    for body, token_name in (
        (request_intent, "app"),
        (app_receipt, "app"),
        (provider_receipt, "provider"),
    ):
        assert api_harness.post(token_name, body).status_code == 201

    assert api_harness.source_binding(str(app_receipt["source_receipt_id"])) == (
        "openrouter",
        "openrouter-sandbox-01",
    )

    api_harness.clients_file.unlink()
    for body in (request_intent, app_receipt, provider_receipt):
        _drain_event(api_harness, body)

    assert api_harness.provider_attempt(attempt_id) == (
        "openrouter",
        "openrouter-sandbox-01",
        generation_id,
    )
    assert api_harness.provider_observation(str(provider_receipt["source_receipt_id"])) == (
        "openrouter",
        "openrouter-sandbox-01",
        generation_id,
    )


def test_unbound_generation_free_attempt_keeps_provider_observation_binding(
    api_harness: Any,
) -> None:
    logical_id = f"logical-{uuid4().hex}"
    attempt_id = f"attempt-{uuid4().hex}"
    generation_id = f"generation-{uuid4().hex}"
    app_receipt = api_harness.receipt(
        outcome="APP_OBSERVED_SUCCESS",
        logical_request_id=logical_id,
        provider_attempt_id=attempt_id,
    )
    provider_receipt = api_harness.receipt(
        source_kind="PROVIDER",
        outcome="PROVIDER_CONFIRMED_BILLED",
        logical_request_id=logical_id,
        provider_attempt_id=attempt_id,
        provider_generation_id=generation_id,
    )

    assert api_harness.post("unbound", app_receipt).status_code == 201
    assert api_harness.post("provider", provider_receipt).status_code == 201
    api_harness.clients_file.unlink()
    _drain_event(api_harness, app_receipt)
    _drain_event(api_harness, provider_receipt)

    assert api_harness.provider_attempt(attempt_id) == (None, None, None)
    assert api_harness.provider_observation(str(provider_receipt["source_receipt_id"])) == (
        "openrouter",
        "openrouter-sandbox-01",
        generation_id,
    )


def test_duplicate_with_same_payload_and_different_binding_is_409(
    api_harness: Any,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="services.ingestion_api.app")
    body = api_harness.receipt(
        outcome="APP_OBSERVED_SUCCESS",
        provider_attempt_id=f"attempt-{uuid4().hex}",
        provider_generation_id=f"generation-{uuid4().hex}",
    )

    first = api_harness.post("app", body)
    conflicting = api_harness.post("other", body)

    assert first.status_code == 201
    assert conflicting.status_code == 409
    assert api_harness.count_event_rows(str(body["source_event_id"])) == (1, 1)
    assert str(body["provider_attempt_id"]) not in caplog.text
    assert api_harness.tokens["app"] not in caplog.text
    assert api_harness.source_binding(str(body["source_receipt_id"])) == (
        "openrouter",
        "openrouter-sandbox-01",
    )


def test_duplicate_with_same_payload_and_binding_returns_existing_receipt_200(
    api_harness: Any,
) -> None:
    body = api_harness.receipt()

    first = api_harness.post("app", body)
    duplicate = api_harness.post("app", body)

    assert first.status_code == 201
    assert duplicate.status_code == 200
    assert duplicate.json()["source_receipt_id"] == body["source_receipt_id"]
    assert api_harness.count_event_rows(str(body["source_event_id"])) == (1, 1)


def test_duplicate_with_changed_content_is_409_without_second_write(api_harness: Any) -> None:
    body = api_harness.receipt()
    changed = {**body, "origin": "SYNTHETIC"}

    first = api_harness.post("app", body)
    conflict = api_harness.post("app", changed)

    assert first.status_code == 201
    assert conflict.status_code == 409
    assert api_harness.count_event_rows(str(body["source_event_id"])) == (1, 1)


def test_body_tenant_spoof_is_403_without_writes(api_harness: Any) -> None:
    body = api_harness.receipt()
    body["tenant_id"] = api_harness.foreign_tenant_id

    response = api_harness.post("app", body)

    assert response.status_code == 403
    assert api_harness.count_event_rows(str(body["source_event_id"])) == (0, 0)
    assert api_harness.count_event_rows(
        str(body["source_event_id"]), tenant_id=api_harness.foreign_tenant_id
    ) == (0, 0)


def test_other_tenant_cannot_read_receipt(api_harness: Any) -> None:
    body = api_harness.receipt()
    created = api_harness.post("app", body)
    response = api_harness.get(
        "foreign",
        f"/v1/source-receipts/{body['source_receipt_id']}",
    )

    assert created.status_code == 201
    assert response.status_code == 404


def test_receipt_body_cannot_supply_provider_identity(api_harness: Any) -> None:
    body = api_harness.receipt()
    body["provider_id"] = "openrouter"

    response = api_harness.post("unbound", body)

    assert response.status_code == 422
    assert api_harness.count_event_rows(str(body["source_event_id"])) == (0, 0)


def test_invoice_receipt_uses_csv_import_boundary(api_harness: Any) -> None:
    body = api_harness.receipt(source_kind="INVOICE", origin="SYNTHETIC")

    response = api_harness.post("app", body)

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invoice_csv_import_required"
    assert api_harness.count_event_rows(str(body["source_event_id"])) == (0, 0)
