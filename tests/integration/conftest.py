"""Shared P2.2 API test harness; credentials exist only in temporary hashed config."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest


@pytest.fixture(autouse=True)
def isolated_migration_database(request, monkeypatch):
    """Destructive migration probes own a database, never the integration population."""
    if (
        request.module.__name__.split(".")[-1]
        not in {"test_migration_smoke", "test_fix2_migration"}
        or os.getenv("METERPROOF_DB_SMOKE") != "1"
    ):
        yield
        return
    import psycopg
    import test_migration_smoke as smoke
    from psycopg import sql

    name = "migration_" + uuid4().hex
    base = DATABASE_URL.rsplit("/", 1)[0]
    url = base + "/" + name
    with psycopg.connect(base + "/postgres", autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    for module in {smoke, request.module}:
        for key, value in (("DATABASE_URL", url), ("PSYCOPG_DATABASE_URL", url), ("DB_NAME", name)):
            if hasattr(module, key):
                monkeypatch.setattr(module, key, value)
    try:
        smoke.require_success(smoke.run_alembic(smoke.DB_DIR, "upgrade", "head"))
        yield
    finally:
        with psycopg.connect(base + "/postgres", autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


PROVIDER_BINDING = {
    "provider_id": "openrouter",
    "provider_account_ref": "openrouter-sandbox-01",
}
DATABASE_URL = os.getenv(
    "METERPROOF_DATABASE_URL",
    "postgresql://meterproof_local:meterproof_local_only@127.0.0.1:54329/meterproof",
).replace("postgresql+psycopg://", "postgresql://", 1)


@dataclass(frozen=True)
class APIHarness:
    app: Any
    tenant_id: str
    foreign_tenant_id: str
    tokens: dict[str, str]
    clients_file: Path

    def receipt(
        self,
        *,
        source_kind: str = "APP",
        outcome: str | None = None,
        logical_request_id: str | None = None,
        provider_attempt_id: str | None = None,
        provider_generation_id: str | None = None,
        origin: str = "SANDBOX",
    ) -> dict[str, object]:
        body: dict[str, object] = {
            "schema_version": "1",
            "source_receipt_id": uuid4().hex,
            "source_event_id": uuid4().hex,
            "origin": origin,
            "source_kind": source_kind,
            "tenant_id": self.tenant_id,
            "occurred_at": "2026-12-01T00:00:00Z",
            "first_observed_at": "2026-12-01T00:00:01Z",
            "redaction_status": "SANITIZED",
        }
        if source_kind == "APP":
            body["logical_request_id"] = logical_request_id or f"logical-{uuid4().hex}"
            body["outcome"] = outcome or "REQUEST_INTENT"
            if provider_attempt_id is not None:
                body["provider_attempt_id"] = provider_attempt_id
            if provider_generation_id is not None:
                body["provider_generation_id"] = provider_generation_id
        elif source_kind == "PROVIDER":
            body["logical_request_id"] = logical_request_id
            body["provider_attempt_id"] = provider_attempt_id
            body["provider_generation_id"] = provider_generation_id or f"generation-{uuid4().hex}"
            body["outcome"] = outcome or "PROVIDER_CONFIRMED_BILLED"
            if body["outcome"] == "PROVIDER_CONFIRMED_BILLED":
                body["known_provider_cost_usd"] = "0.001"
                body["provider_amount_evidence_id"] = f"evidence-{uuid4().hex}"
            else:
                body["known_provider_cost_usd"] = None
                body["provider_amount_evidence_id"] = None
        elif source_kind == "INVOICE":
            body["logical_request_id"] = logical_request_id
            body["provider_attempt_id"] = None
            body["provider_generation_id"] = None
            body["known_provider_cost_usd"] = None
            body["provider_amount_evidence_id"] = None
            body["outcome"] = outcome or "INVOICE_OBSERVED"
            body["billing_period_id"] = "2026-11-01_UTC"
            body["source_reference"] = f"invoice-line-{uuid4().hex}"
            body["invoice_amount_usd"] = "0.05"
        else:
            raise ValueError("unsupported test receipt kind")
        return body

    def _request(
        self,
        method: str,
        path: str,
        token_name: str,
        body: dict[str, object] | None = None,
    ) -> Any:
        import httpx

        async def send() -> Any:
            transport = httpx.ASGITransport(app=self.app)
            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://meterproof.test",
            ) as client:
                return await client.request(
                    method,
                    path,
                    headers={"Authorization": f"Bearer {self.tokens[token_name]}"},
                    json=body,
                )

        return asyncio.run(send())

    def post(self, token_name: str, body: dict[str, object]) -> Any:
        return self._request("POST", "/v1/source-receipts", token_name, body)

    def get(self, token_name: str, path: str) -> Any:
        return self._request("GET", path, token_name)

    def count_event_rows(
        self, source_event_id: str, tenant_id: str | None = None
    ) -> tuple[int, int]:
        import psycopg

        selected_tenant = tenant_id or self.tenant_id
        with psycopg.connect(DATABASE_URL) as connection:
            receipt_row = connection.execute(
                "SELECT count(*) FROM meterproof.source_receipts "
                "WHERE tenant_id = %s AND source_event_id = %s",
                (selected_tenant, source_event_id),
            ).fetchone()
            outbox_row = connection.execute(
                "SELECT count(*) FROM meterproof.outbox_events "
                "WHERE tenant_id = %s AND source_event_id = %s",
                (selected_tenant, source_event_id),
            ).fetchone()
        assert receipt_row is not None and outbox_row is not None
        return receipt_row[0], outbox_row[0]

    def source_binding(self, source_receipt_id: str) -> tuple[str | None, str | None] | None:
        import psycopg

        with psycopg.connect(DATABASE_URL) as connection:
            return connection.execute(
                "SELECT provider_id, provider_account_ref FROM meterproof.source_receipts "
                "WHERE tenant_id = %s AND source_receipt_id = %s",
                (self.tenant_id, source_receipt_id),
            ).fetchone()

    def provider_attempt(self, provider_attempt_id: str) -> tuple[Any, ...] | None:
        import psycopg

        with psycopg.connect(DATABASE_URL) as connection:
            return connection.execute(
                "SELECT provider_id, provider_account_ref, provider_generation_id "
                "FROM meterproof.provider_attempts "
                "WHERE tenant_id = %s AND provider_attempt_id = %s",
                (self.tenant_id, provider_attempt_id),
            ).fetchone()

    def provider_observation(self, source_receipt_id: str) -> tuple[Any, ...] | None:
        import psycopg

        with psycopg.connect(DATABASE_URL) as connection:
            return connection.execute(
                "SELECT provider_id, provider_account_ref, provider_generation_id "
                "FROM meterproof.provider_observations "
                "WHERE tenant_id = %s AND source_receipt_id = %s",
                (self.tenant_id, source_receipt_id),
            ).fetchone()


@pytest.fixture
def api_harness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> APIHarness:
    tenant_id = f"p2-{uuid4().hex}"
    foreign_tenant_id = f"p2-{uuid4().hex}"
    tokens = {
        name: secrets.token_urlsafe(32)
        for name in ("app", "provider", "unbound", "other", "foreign")
    }
    clients: list[dict[str, object]] = []
    for name, client_tenant_id, binding in (
        ("app", tenant_id, PROVIDER_BINDING),
        ("provider", tenant_id, PROVIDER_BINDING),
        ("unbound", tenant_id, None),
        (
            "other",
            tenant_id,
            {"provider_id": "openrouter", "provider_account_ref": "operator-account-02"},
        ),
        ("foreign", foreign_tenant_id, None),
    ):
        entry: dict[str, object] = {
            "token_sha256": hashlib.sha256(tokens[name].encode("utf-8")).hexdigest(),
            "tenant_id": client_tenant_id,
        }
        if binding is not None:
            entry["provider_binding"] = binding
        clients.append(entry)

    clients_file = tmp_path / "api-clients.json"
    clients_file.write_text(json.dumps({"clients": clients}), encoding="utf-8")
    stored_config = clients_file.read_text(encoding="utf-8")
    assert all(token not in stored_config for token in tokens.values())
    monkeypatch.setenv("METERPROOF_API_CLIENTS_FILE", str(clients_file))

    from services.ingestion_api.app import create_app

    return APIHarness(create_app(), tenant_id, foreign_tenant_id, tokens, clients_file)


@pytest.fixture(scope="session")
def p4_transport_database():
    """Real CDC must not snapshot deliberately malformed Core constraint fixtures."""
    import subprocess
    import sys
    from pathlib import Path

    import psycopg
    from psycopg import sql

    name = "p4_transport_" + uuid4().hex
    base = DATABASE_URL.rsplit("/", 1)[0]
    with psycopg.connect(base + "/postgres", autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    url = base + "/" + name
    env = {
        **os.environ,
        "METERPROOF_DATABASE_URL": url.replace("postgresql://", "postgresql+psycopg://", 1),
    }
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "infra/db/alembic.ini", "upgrade", "head"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    assert result.returncode == 0, result.stderr
    artifacts = Path(
        os.getenv(
            "METERPROOF_WAVE06_ARTIFACTS",
            str(Path(__file__).resolve().parents[3] / ".meterproof" / "wave06"),
        )
    )
    artifacts.mkdir(parents=True, exist_ok=True)
    (artifacts / "transport-database.json").write_text(
        json.dumps(
            {
                "database": name,
                "purpose": "isolated real CDC fixtures",
                "teardown": "owner-authorized final Meterproof volume teardown",
            }
        )
    )
    # Retain its immutable source rows and fixed slot until the final authorized
    # stack teardown. Do not discard a slot underneath a running connector.
    return name, url


@pytest.fixture(autouse=True)
def p6_artifact_root_routing(request, monkeypatch):
    """Redirect writable legacy wave05/07 artifact paths into wave08 when requested for P6 regressions."""
    redirect_root = os.getenv("METERPROOF_P6_ARTIFACT_ROOT")
    if not redirect_root:
        return
    target_root = Path(redirect_root)
    target_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("METERPROOF_WAVE06_ARTIFACTS", str(target_root / "p4-transport"))
    if os.getenv("METERPROOF_P6_REDIRECT_WRITES") != "1":
        return

    original_init = Path.__init__

    def _redirect_init(self: Path, *args: Any, **kwargs: Any) -> None:
        if args:
            joined = "/".join(str(part).replace("\\", "/") for part in args)
            for legacy in ("/.meterproof/wave05/", "/.meterproof/wave07/", "/.meterproof/wave07b/"):
                if legacy in joined:
                    suffix = joined.split(legacy, 1)[1]
                    bucket = legacy.strip("/").split("/")[-1]
                    original_init(self, target_root / f"redirected-{bucket}" / suffix)
                    return
            for legacy_exact in (
                "/.meterproof/wave05",
                "/.meterproof/wave07",
                "/.meterproof/wave07b",
            ):
                if joined.endswith(legacy_exact):
                    bucket = legacy_exact.split("/")[-1]
                    original_init(self, target_root / f"redirected-{bucket}")
                    return
        original_init(self, *args, **kwargs)

    monkeypatch.setattr(Path, "__init__", _redirect_init)


@pytest.fixture(autouse=True)
def isolate_p4_transport_population(request, monkeypatch):
    """Keep real transport validation strict while Core DB tests use minimal rows."""
    module = request.module
    if (
        module.__name__.split(".")[-1]
        not in {"test_p4_cdc", "test_p4_identities_retention", "test_p4_stream"}
        or os.getenv("METERPROOF_DB_SMOKE") != "1"
    ):
        return
    import importlib

    name, url = request.getfixturevalue("p4_transport_database")
    monkeypatch.setenv(
        "METERPROOF_DATABASE_URL", url.replace("postgresql://", "postgresql+psycopg://", 1)
    )
    monkeypatch.setenv("METERPROOF_POSTGRES_DB", name)
    monkeypatch.setenv("METERPROOF_SINK_JDBC_URL", "jdbc:postgresql://postgres:5432/" + name)
    if hasattr(module, "DATABASE_URL"):
        monkeypatch.setattr(module, "DATABASE_URL", url)
    for helper in ("p4_candidate_lab", "p4_wave_lab", "p4_compare_lab"):
        monkeypatch.setattr(importlib.import_module("tools.meterproof." + helper), "DSN", url)


@pytest.fixture
def p6_read_dsn(monkeypatch: pytest.MonkeyPatch) -> str:
    """Ensure migrations are at head and provision an ephemeral meterproof_read login DSN."""
    import subprocess
    import sys

    from tools.meterproof.p6_read_model import provision_ephemeral_read_login

    root = Path(__file__).resolve().parents[2]
    alembic_res = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "infra/db/alembic.ini", "upgrade", "head"],
        cwd=root,
        env={**os.environ, "METERPROOF_DATABASE_URL": DATABASE_URL},
        capture_output=True,
        text=True,
        check=False,
    )
    assert alembic_res.returncode == 0, alembic_res.stderr
    ephemeral_pw = f"p6-read-{secrets.token_urlsafe(18)}"
    read_dsn = provision_ephemeral_read_login(DATABASE_URL, password=ephemeral_pw)
    monkeypatch.setenv("METERPROOF_VERIFICATION_DATABASE_URL", read_dsn)
    return read_dsn
