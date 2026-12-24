"""Real-process P2.2 crash/restart tests for the API and durable worker."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

import httpx
import psycopg
import pytest

ROOT = Path(__file__).resolve().parents[2]
DATABASE_URL = os.getenv(
    "METERPROOF_DATABASE_URL",
    "postgresql://meterproof_local:meterproof_local_only@127.0.0.1:54329/meterproof",
).replace("postgresql+psycopg://", "postgresql://", 1)
PROVIDER_BINDING = {
    "provider_id": "openrouter",
    "provider_account_ref": "openrouter-sandbox-01",
}

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("METERPROOF_DB_SMOKE") != "1",
        reason="set METERPROOF_DB_SMOKE=1 to run against the local Compose database",
    ),
]


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex}"


def _client_registry(tmp_path: Path, tenant_id: str) -> tuple[Path, str, str]:
    app_token = secrets.token_urlsafe(32)
    provider_token = secrets.token_urlsafe(32)
    clients_file = tmp_path / "api-clients.json"
    clients_file.write_text(
        json.dumps(
            {
                "clients": [
                    {
                        "token_sha256": hashlib.sha256(app_token.encode("utf-8")).hexdigest(),
                        "tenant_id": tenant_id,
                        "provider_binding": PROVIDER_BINDING,
                    },
                    {
                        "token_sha256": hashlib.sha256(provider_token.encode("utf-8")).hexdigest(),
                        "tenant_id": tenant_id,
                        "provider_binding": PROVIDER_BINDING,
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    contents = clients_file.read_text(encoding="utf-8")
    assert app_token not in contents and provider_token not in contents
    return clients_file, app_token, provider_token


def _receipt(tenant_id: str, *, source_kind: str = "APP") -> dict[str, object]:
    receipt: dict[str, object] = {
        "schema_version": "1",
        "source_receipt_id": _new_id("receipt"),
        "source_event_id": _new_id("event"),
        "origin": "SANDBOX",
        "source_kind": source_kind,
        "tenant_id": tenant_id,
        "occurred_at": "2026-12-01T00:00:00Z",
        "first_observed_at": "2026-12-01T00:00:01Z",
        "outcome": "REQUEST_INTENT" if source_kind == "APP" else "PROVIDER_CONFIRMED_BILLED",
        "redaction_status": "SANITIZED",
    }
    if source_kind == "APP":
        receipt["logical_request_id"] = _new_id("logical")
    else:
        receipt["logical_request_id"] = None
        receipt["provider_attempt_id"] = None
        receipt["provider_generation_id"] = _new_id("generation")
        receipt["known_provider_cost_usd"] = "0.001"
        receipt["provider_amount_evidence_id"] = _new_id("amount")
    return receipt


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _start_api(
    *,
    port: int,
    env: dict[str, str],
    log_path: Path,
) -> tuple[subprocess.Popen[bytes], object]:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_handle = log_path.open("wb")
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "services.ingestion_api.app:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--no-access-log",
        ],
        cwd=ROOT,
        env=env,
        stdout=log_handle,
        stderr=subprocess.STDOUT,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return process, log_handle


def _stop_process(process: subprocess.Popen[bytes], log_handle: object) -> None:
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
    log_handle.close()  # type: ignore[attr-defined]


def _wait_for_health(process: subprocess.Popen[bytes], port: int) -> None:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise AssertionError("API subprocess exited before /healthz became ready")
        try:
            response = httpx.get(
                f"http://127.0.0.1:{port}/healthz",
                timeout=0.25,
                trust_env=False,
            )
            if response.status_code == 200:
                return
        except httpx.HTTPError:
            time.sleep(0.05)
    raise AssertionError("API subprocess did not become ready on loopback")


def _post(port: int, token: str, body: dict[str, object]) -> httpx.Response:
    return httpx.post(
        f"http://127.0.0.1:{port}/v1/source-receipts",
        headers={"Authorization": f"Bearer {token}"},
        json=body,
        timeout=3,
        trust_env=False,
    )


def _count_rows(tenant_id: str, source_event_id: str) -> tuple[int, int]:
    with psycopg.connect(DATABASE_URL) as connection:
        receipts = connection.execute(
            "SELECT count(*) FROM meterproof.source_receipts "
            "WHERE tenant_id = %s AND source_event_id = %s",
            (tenant_id, source_event_id),
        ).fetchone()
        outbox = connection.execute(
            "SELECT count(*) FROM meterproof.outbox_events "
            "WHERE tenant_id = %s AND source_event_id = %s",
            (tenant_id, source_event_id),
        ).fetchone()
    assert receipts is not None and outbox is not None
    return receipts[0], outbox[0]


def test_real_api_crash_after_commit_retry_is_idempotent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant_id = _new_id("p2-crash-api")
    body = _receipt(tenant_id)
    clients_file, token, _ = _client_registry(tmp_path, tenant_id)
    port = _free_port()
    log_dir = Path(os.getenv("METERPROOF_TEST_LOG_DIR", tmp_path))
    base_env = {
        **os.environ,
        "METERPROOF_API_CLIENTS_FILE": str(clients_file),
        "METERPROOF_DATABASE_URL": DATABASE_URL,
        "METERPROOF_TEST_MODE": "1",
    }
    crash_env = {**base_env, "METERPROOF_FAULT": "crash_after_commit"}
    process, log_handle = _start_api(
        port=port,
        env=crash_env,
        log_path=log_dir / f"p2.2-api-crash-{uuid4().hex}.log",
    )
    try:
        _wait_for_health(process, port)
        with pytest.raises(httpx.TransportError):
            _post(port, token, body)
        assert process.wait(timeout=10) == 86
    finally:
        _stop_process(process, log_handle)

    retry_port = _free_port()
    retry_env = dict(base_env)
    retry_env.pop("METERPROOF_FAULT", None)
    retry_process, retry_log = _start_api(
        port=retry_port,
        env=retry_env,
        log_path=log_dir / f"p2.2-api-retry-{uuid4().hex}.log",
    )
    try:
        _wait_for_health(retry_process, retry_port)
        response = _post(retry_port, token, body)
    finally:
        _stop_process(retry_process, retry_log)

    assert response.status_code == 200
    assert response.json()["source_receipt_id"] == body["source_receipt_id"]
    assert _count_rows(tenant_id, str(body["source_event_id"])) == (1, 1)
    with psycopg.connect(DATABASE_URL) as connection:
        intent_count = connection.execute(
            "SELECT count(*) FROM meterproof.request_intents "
            "WHERE tenant_id = %s AND logical_request_id = %s",
            (tenant_id, body["logical_request_id"]),
        ).fetchone()
    assert intent_count == (1,)


def test_real_worker_crash_after_side_effect_replays_one_observation(
    tmp_path: Path,
) -> None:
    tenant_id = _new_id("p2-crash-worker")
    body = _receipt(tenant_id, source_kind="PROVIDER")
    clients_file, _, provider_token = _client_registry(tmp_path, tenant_id)
    port = _free_port()
    log_dir = Path(os.getenv("METERPROOF_TEST_LOG_DIR", tmp_path))
    api_env = {
        **os.environ,
        "METERPROOF_API_CLIENTS_FILE": str(clients_file),
        "METERPROOF_DATABASE_URL": DATABASE_URL,
    }
    api_process, api_log = _start_api(
        port=port,
        env=api_env,
        log_path=log_dir / f"p2.2-worker-setup-{uuid4().hex}.log",
    )
    try:
        _wait_for_health(api_process, port)
        response = _post(port, provider_token, body)
    finally:
        _stop_process(api_process, api_log)
    assert response.status_code == 201

    worker_command = [
        sys.executable,
        "-m",
        "services.durable_worker.worker",
        "--once",
        "--tenant-id",
        tenant_id,
        "--source-kind",
        "PROVIDER",
        "--source-event-id",
        str(body["source_event_id"]),
    ]
    worker_log_path = log_dir / f"p2.2-worker-crash-{uuid4().hex}.log"
    worker_log_path.parent.mkdir(parents=True, exist_ok=True)
    worker_env = {
        **os.environ,
        "METERPROOF_DATABASE_URL": DATABASE_URL,
        "METERPROOF_TEST_MODE": "1",
        "METERPROOF_FAULT": "crash_after_side_effect",
        "METERPROOF_WORKER_LEASE_SECONDS": "0.1",
    }
    with worker_log_path.open("wb") as worker_log:
        crashed = subprocess.run(
            worker_command,
            cwd=ROOT,
            env=worker_env,
            stdout=worker_log,
            stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            check=False,
        )
    assert crashed.returncode == 87

    with psycopg.connect(DATABASE_URL) as connection:
        observation_count = connection.execute(
            "SELECT count(*) FROM meterproof.provider_observations "
            "WHERE tenant_id = %s AND source_receipt_id = %s",
            (tenant_id, body["source_receipt_id"]),
        ).fetchone()
        event_state = connection.execute(
            "SELECT status FROM meterproof.outbox_events "
            "WHERE tenant_id = %s AND source_kind = 'PROVIDER' AND source_event_id = %s",
            (tenant_id, body["source_event_id"]),
        ).fetchone()
    assert observation_count == (1,)
    assert event_state == ("LEASED",)

    time.sleep(0.2)
    retry_env = {**worker_env}
    retry_env.pop("METERPROOF_FAULT", None)
    with (log_dir / f"p2.2-worker-retry-{uuid4().hex}.log").open("wb") as worker_log:
        retry = subprocess.run(
            worker_command,
            cwd=ROOT,
            env=retry_env,
            stdout=worker_log,
            stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            check=False,
        )
    assert retry.returncode == 0

    with psycopg.connect(DATABASE_URL) as connection:
        observation_count = connection.execute(
            "SELECT count(*) FROM meterproof.provider_observations "
            "WHERE tenant_id = %s AND source_receipt_id = %s",
            (tenant_id, body["source_receipt_id"]),
        ).fetchone()
        event_state = connection.execute(
            "SELECT status FROM meterproof.outbox_events "
            "WHERE tenant_id = %s AND source_kind = 'PROVIDER' AND source_event_id = %s",
            (tenant_id, body["source_event_id"]),
        ).fetchone()
        lease_count = connection.execute(
            "SELECT count(*) FROM meterproof.job_leases "
            "WHERE tenant_id = %s AND source_kind = 'PROVIDER' AND source_event_id = %s",
            (tenant_id, body["source_event_id"]),
        ).fetchone()
    assert observation_count == (1,)
    assert event_state == ("DONE",)
    assert lease_count == (0,)
    assert _count_rows(tenant_id, str(body["source_event_id"])) == (1, 1)
