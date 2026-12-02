"""F4: caller-controlled event IDs must never become raw log content."""

import logging
from typing import Any

import pytest

from services.durable_worker import worker
from services.ingestion_api import app as api_module
from services.ingestion_api.auth import APIClient
from services.ingestion_api.storage import ReceiptConflict


def test_f4_api_conflict_log_redacts_event_id(monkeypatch: pytest.MonkeyPatch, caplog: Any) -> None:
    from fastapi.testclient import TestClient

    application = api_module.create_app()
    application.dependency_overrides[api_module.current_client] = lambda: APIClient("t", None)
    monkeypatch.setattr(
        api_module, "ingest_receipt", lambda *a: (_ for _ in ()).throw(ReceiptConflict())
    )
    raw = "event\nFORGED_LINE"
    body = {
        "schema_version": "1",
        "source_receipt_id": "r",
        "source_event_id": raw,
        "source_kind": "APP",
        "origin": "SYNTHETIC",
        "tenant_id": "t",
        "logical_request_id": "l",
        "outcome": "REQUEST_INTENT",
        "occurred_at": "2026-12-01T00:00:00Z",
        "first_observed_at": "2026-12-01T00:00:00Z",
    }
    with caplog.at_level(logging.INFO, logger=api_module.__name__):
        response = TestClient(application).post("/v1/source-receipts", json=body)
    assert response.status_code == 409
    record = next(r for r in caplog.records if r.name == api_module.__name__)
    assert "FORGED_LINE" not in record.getMessage()
    assert "\n" not in record.getMessage()
    assert "source_event_id_sha256=" in record.getMessage()
    assert f"source_event_id_length={len(raw)}" in record.getMessage()


def test_f4_worker_lease_log_redacts_event_id(monkeypatch: pytest.MonkeyPatch, caplog: Any) -> None:
    raw = "event\nFORGED_WORKER"
    event = worker.LeasedEvent("t", "APP", raw, "j", "w", 1, 1, {}, "a" * 64)
    monkeypatch.setattr(worker, "_claim_event", lambda **kw: event)
    monkeypatch.setattr(
        worker, "_apply_side_effect", lambda e: (_ for _ in ()).throw(worker.LeaseLost())
    )
    with caplog.at_level(logging.WARNING, logger=worker.__name__):
        assert worker.process_event_once()
    record = caplog.records[-1]
    assert "FORGED_WORKER" not in record.getMessage()
    assert "\n" not in record.getMessage()
    assert "source_event_id_sha256=" in record.getMessage()
