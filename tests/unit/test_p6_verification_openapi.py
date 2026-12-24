"""OpenAPI, pure serializer, read-only 405, and dependency-isolation unit tests for P6.1."""

from __future__ import annotations

import ast
import asyncio
import hashlib
import json
import sys
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from core.publication.publisher import serialize_published_report
from services.verification_api.app import create_app
from services.verification_api.auth import (
    AuthenticationError,
    ReadClientRegistryError,
    authenticate_read_bearer,
)

ROOT = Path(__file__).resolve().parents[2]


def test_exported_verification_openapi_matches_running_app() -> None:
    exported_path = ROOT / "docs" / "contracts" / "openapi" / "verification_api.v1.json"
    exported: dict[str, Any] = json.loads(exported_path.read_text(encoding="utf-8"))
    assert exported == create_app().openapi()
    for path_item in exported["paths"].values():
        assert set(path_item).issubset({"get"})


def test_serialize_published_report_matches_v1_wire_format() -> None:
    now = datetime(2026, 12, 5, 12, 0, 0, tzinfo=UTC)
    row = {
        "report_version_id": "ver-123",
        "tenant_id": "demo-synthetic",
        "origin": "SYNTHETIC",
        "source_manifest_sha256": "a" * 64,
        "published_at": now,
        "billing_period_id": "2026-11-01_UTC",
        "coverage_note": "Verified only for the declared sealed scope; SQL vs independent test oracle.",
        "source_refs": ["a" * 64],
        "known_provider_spend_usd": Decimal("0.021000000000"),
        "customer_charge_usd": Decimal("0.05"),
        "invoice_amount_usd": Decimal("0.050000000000"),
    }
    wire = serialize_published_report(row)
    assert wire == {
        "schema_version": "1",
        "report_version_id": "ver-123",
        "tenant_id": "demo-synthetic",
        "origin": "SYNTHETIC",
        "source_manifest_sha256": "a" * 64,
        "published_at": now.isoformat(),
        "billing_period_id": "2026-11-01_UTC",
        "business_verdict": "VERIFIED",
        "coverage_note": "Verified only for the declared sealed scope; SQL vs independent test oracle.",
        "source_refs": ["a" * 64],
        "read_only": True,
        "known_provider_spend_usd": "0.021000000000",
        "customer_charge_usd": "0.05",
        "invoice_amount_usd": "0.050000000000",
    }


def _asgi_request(app: FastAPI, method: str, path: str) -> httpx.Response:
    async def _send() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://verify.test"
        ) as cli:
            return await cli.request(method, path)

    return asyncio.run(_send())


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
def test_non_get_methods_return_405_with_causal_control(method: str) -> None:
    app = create_app()
    for path in ("/v1/reports", "/v1/incidents", "/ui", "/v1/nonexistent"):
        resp = _asgi_request(app, method, path)
        assert resp.status_code == 405
        assert resp.headers.get("allow") == "GET"
        assert "Content-Security-Policy" in resp.headers

    # Causal control: an unguarded FastAPI app with a POST route would accept POST (not 405).
    unguarded = FastAPI()

    @unguarded.post("/v1/reports")
    def _unguarded_post() -> dict[str, bool]:
        return {"written": True}

    assert _asgi_request(unguarded, "POST", "/v1/reports").status_code == 200


def test_read_registry_rejects_invalid_tokens_and_bad_scopes(tmp_path: Path) -> None:
    token = "read-token-123"
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    registry = tmp_path / "read-clients.json"
    registry.write_text(
        json.dumps({"clients": [{"token_sha256": digest, "tenant_id": "t1", "scope": "read"}]}),
        encoding="utf-8",
    )
    client, prefix = authenticate_read_bearer(f"Bearer {token}", str(registry))
    assert client.tenant_id == "t1"
    assert client.scope == "read"
    assert prefix == digest[:16]

    with pytest.raises(AuthenticationError):
        authenticate_read_bearer("Bearer wrong", str(registry))
    with pytest.raises(AuthenticationError):
        authenticate_read_bearer("Basic dXNlcjpwYXNz", str(registry))

    bad_scope = tmp_path / "bad-scope.json"
    bad_scope.write_text(
        json.dumps({"clients": [{"token_sha256": digest, "tenant_id": "t1", "scope": "write"}]}),
        encoding="utf-8",
    )
    with pytest.raises(ReadClientRegistryError):
        authenticate_read_bearer(f"Bearer {token}", str(bad_scope))


def test_verification_api_has_no_dbt_or_jinja_or_ingestion_imports() -> None:
    forbidden = {"dbt", "jinja2", "services.ingestion_api"}
    for path in (ROOT / "services" / "verification_api").glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not any(
                        alias.name == mod or alias.name.startswith(mod + ".") for mod in forbidden
                    ), f"{path} imports {alias.name}"
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not any(
                    node.module == mod or node.module.startswith(mod + ".") for mod in forbidden
                ), f"{path} imports {node.module}"
    assert "jinja2" not in sys.modules or "services.verification_api" not in sys.modules
