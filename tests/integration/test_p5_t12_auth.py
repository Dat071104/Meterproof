"""T12 real API auth configuration with synthetic ephemeral tokens and causal guard control."""

from __future__ import annotations

import asyncio
import os
from typing import Any
from uuid import uuid4

import httpx
import psycopg
import pytest
from conftest import DATABASE_URL

from services.ingestion_api.app import current_client
from services.ingestion_api.auth import APIClient

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.getenv("METERPROOF_DB_SMOKE") != "1", reason="local DB opt-in"),
]


def _raw_request(
    app: Any,
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    body: dict[str, object] | None = None,
) -> httpx.Response:
    async def _send() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://meterproof.test") as cli:
            return await cli.request(method, path, headers=headers, json=body)

    return asyncio.run(_send())


def _assert_event_write_counts(source_event_id: str, expected_by_tenant: dict[str, int]) -> None:
    with psycopg.connect(DATABASE_URL) as db:
        for tenant, expected in expected_by_tenant.items():
            rcpt = db.execute(
                "SELECT count(*) FROM meterproof.source_receipts WHERE tenant_id=%s AND source_event_id=%s",
                (tenant, source_event_id),
            ).fetchone()
            outbox = db.execute(
                "SELECT count(*) FROM meterproof.outbox_events WHERE tenant_id=%s AND source_event_id=%s",
                (tenant, source_event_id),
            ).fetchone()
            assert rcpt == (expected,) and outbox == (expected,)


def _assert_zero_writes(source_event_id: str, *tenants: str) -> None:
    _assert_event_write_counts(source_event_id, {tenant: 0 for tenant in tenants})


def test_t12_own_tenant_access_and_foreign_isolation(api_harness: Any) -> None:
    body = api_harness.receipt(origin="SYNTHETIC")
    created = api_harness.post("app", body)
    assert created.status_code == 201

    own_get = api_harness.get("app", f"/v1/source-receipts/{body['source_receipt_id']}")
    assert own_get.status_code == 200
    assert own_get.json()["tenant_id"] == api_harness.tenant_id

    foreign_get = api_harness.get("foreign", f"/v1/source-receipts/{body['source_receipt_id']}")
    assert foreign_get.status_code == 404


def test_t12_body_spoof_returns_403_with_zero_writes(api_harness: Any) -> None:
    body = api_harness.receipt(origin="SYNTHETIC")
    body["tenant_id"] = api_harness.foreign_tenant_id

    resp = api_harness.post("app", body)
    assert resp.status_code == 403
    _assert_zero_writes(
        str(body["source_event_id"]), api_harness.tenant_id, api_harness.foreign_tenant_id
    )


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Basic ZHVtbXk6ZHVtbXk="},
        {"Authorization": f"Bearer invalid-ephemeral-{uuid4().hex}"},
    ],
)
def test_t12_missing_or_invalid_token_returns_401_with_zero_writes(
    api_harness: Any, headers: dict[str, str]
) -> None:
    body = api_harness.receipt(origin="SYNTHETIC")
    post_resp = _raw_request(
        api_harness.app, "POST", "/v1/source-receipts", headers=headers, body=body
    )
    get_resp = _raw_request(
        api_harness.app, "GET", f"/v1/source-receipts/{body['source_receipt_id']}", headers=headers
    )
    assert post_resp.status_code == 401
    assert get_resp.status_code == 401
    _assert_zero_writes(
        str(body["source_event_id"]), api_harness.tenant_id, api_harness.foreign_tenant_id
    )


def test_t12_causal_auth_guard_negative_control(api_harness: Any) -> None:
    """Bypassing current_client in an isolated test copy proves the 401/403 controls are causal."""
    unauth_body = api_harness.receipt(origin="SYNTHETIC")
    spoof_body = api_harness.receipt(origin="SYNTHETIC")
    spoof_body["tenant_id"] = api_harness.foreign_tenant_id

    try:
        api_harness.app.dependency_overrides[current_client] = lambda: APIClient(
            api_harness.tenant_id, None
        )
        bypass_unauth = _raw_request(
            api_harness.app, "POST", "/v1/source-receipts", headers={}, body=unauth_body
        )
        assert bypass_unauth.status_code == 201
        assert bypass_unauth.json()["source_receipt_id"] == unauth_body["source_receipt_id"]
        _assert_event_write_counts(
            str(unauth_body["source_event_id"]),
            {api_harness.tenant_id: 1, api_harness.foreign_tenant_id: 0},
        )

        api_harness.app.dependency_overrides[current_client] = lambda: APIClient(
            api_harness.foreign_tenant_id, None
        )
        bypass_spoof = _raw_request(
            api_harness.app, "POST", "/v1/source-receipts", headers={}, body=spoof_body
        )
        assert bypass_spoof.status_code == 201
        assert bypass_spoof.json()["source_receipt_id"] == spoof_body["source_receipt_id"]
        _assert_event_write_counts(
            str(spoof_body["source_event_id"]),
            {api_harness.foreign_tenant_id: 1, api_harness.tenant_id: 0},
        )
    finally:
        api_harness.app.dependency_overrides.clear()

    foreign_read = api_harness.get(
        "foreign", f"/v1/source-receipts/{spoof_body['source_receipt_id']}"
    )
    assert foreign_read.status_code == 200
    assert foreign_read.json()["tenant_id"] == api_harness.foreign_tenant_id
    own_read = api_harness.get("app", f"/v1/source-receipts/{spoof_body['source_receipt_id']}")
    assert own_read.status_code == 404

    restored_unauth = api_harness.receipt(origin="SYNTHETIC")
    restored_unauth_resp = _raw_request(
        api_harness.app, "POST", "/v1/source-receipts", headers={}, body=restored_unauth
    )
    assert restored_unauth_resp.status_code == 401
    _assert_zero_writes(
        str(restored_unauth["source_event_id"]),
        api_harness.tenant_id,
        api_harness.foreign_tenant_id,
    )

    restored_spoof = api_harness.receipt(origin="SYNTHETIC")
    restored_spoof["tenant_id"] = api_harness.foreign_tenant_id
    restored_spoof_resp = api_harness.post("app", restored_spoof)
    assert restored_spoof_resp.status_code == 403
    _assert_zero_writes(
        str(restored_spoof["source_event_id"]),
        api_harness.tenant_id,
        api_harness.foreign_tenant_id,
    )
