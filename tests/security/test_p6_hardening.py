"""P6.3 security hardening: 413/429, malicious JSON, guarded CSV, key prohibition, and isolation."""

from __future__ import annotations

import ast
import asyncio
import hashlib
import json
import logging
import os
import threading
from collections.abc import MutableMapping
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import psycopg
import pytest

import services.ingestion_api.invoice_imports as invoice_imports_module
from core.evidence.adapters.invoice_csv import CSV_COLUMNS
from services.ingestion_api.app import create_app as create_ingestion_app
from services.ingestion_api.invoice_imports import (
    CsvGuardError,
    InvoiceImportConflict,
    PersistedInvoiceImport,
    guarded_import_local_invoice_csv,
)
from services.verification_api.app import create_app as create_verification_app
from tests.security.conftest import DATABASE_URL

ROOT = Path(__file__).resolve().parents[2]
FIRST_OBSERVED_AT = datetime(2026, 12, 1, tzinfo=UTC)


def _async_req(
    app: Any,
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    content: Any = None,
    params: dict[str, str] | None = None,
) -> httpx.Response:
    async def _send() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://security.test"
        ) as cli:
            return await cli.request(method, path, headers=headers, content=content, params=params)

    return asyncio.run(_send())


def test_static_scan_prohibits_provider_management_key_fields() -> None:
    forbidden_field_names = {
        "api_key",
        "provider_api_key",
        "openrouter_api_key",
        "openrouter_key",
        "management_key",
        "secret_key",
    }
    openapi_files = [
        ROOT / "docs" / "contracts" / "openapi" / "ingestion_api.v1.json",
        ROOT / "docs" / "contracts" / "openapi" / "verification_api.v1.json",
        ROOT / "contracts" / "jsonschema" / "source_receipt.v1.schema.json",
    ]
    for path in openapi_files:
        text = path.read_text(encoding="utf-8").lower()
        for forbidden in forbidden_field_names:
            assert f'"{forbidden}"' not in text, f"{path} exposes {forbidden}"

    for py_path in (
        *(ROOT / "services" / "ingestion_api").glob("*.py"),
        *(ROOT / "services" / "verification_api").glob("*.py"),
    ):
        tree = ast.parse(py_path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert node.value.lower() not in forbidden_field_names, (
                    f"{py_path} contains forbidden field constant {node.value}"
                )


def test_rate_and_size_limits_and_recovery_on_both_apis(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # 1) verification_api: 413 on oversized target/body and 429 + window recovery.
    monkeypatch.setenv("METERPROOF_VERIFICATION_MAX_REQUEST_BYTES", "128")
    monkeypatch.setenv("METERPROOF_VERIFICATION_RATE_LIMIT_REQUESTS", "2")
    monkeypatch.setenv("METERPROOF_VERIFICATION_RATE_LIMIT_WINDOW_SECONDS", "0.3")
    vapp = create_verification_app()

    # Causal control: unguarded query fits within 128 bytes -> 404 (not 413).
    assert _async_req(vapp, "GET", "/v1/reports", params={"q": "ok"}).status_code == 404
    # Oversized query exceeds 128 bytes -> 413.
    assert _async_req(vapp, "GET", "/v1/reports", params={"q": "x" * 200}).status_code == 413
    # Oversized Content-Length -> 413.
    assert (
        _async_req(vapp, "GET", "/v1/reports", headers={"Content-Length": "9999"}).status_code
        == 413
    )

    # 2 requests consumed above? Let's test 429 cleanly with fresh limiter instance:
    vapp2 = create_verification_app()
    assert _async_req(vapp2, "GET", "/v1/reports").status_code == 404
    assert _async_req(vapp2, "GET", "/v1/reports").status_code == 404
    limited = _async_req(vapp2, "GET", "/v1/reports")
    assert limited.status_code == 429
    assert int(limited.headers["retry-after"]) >= 1

    import time

    time.sleep(0.35)
    assert _async_req(vapp2, "GET", "/v1/reports").status_code == 404

    # 2) ingestion_api: streamed chunked body WITHOUT Content-Length -> 413, plus 429 + recovery.
    tok = "rate-limit-tok"
    reg = tmp_path / "ingest-reg.json"
    reg.write_text(
        json.dumps(
            {
                "clients": [
                    {
                        "token_sha256": hashlib.sha256(tok.encode()).hexdigest(),
                        "tenant_id": "t-limit",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("METERPROOF_API_CLIENTS_FILE", str(reg))
    monkeypatch.setenv("METERPROOF_INGESTION_MAX_REQUEST_BYTES", "256")
    monkeypatch.setenv("METERPROOF_INGESTION_RATE_LIMIT_REQUESTS", "2")
    monkeypatch.setenv("METERPROOF_INGESTION_RATE_LIMIT_WINDOW_SECONDS", "0.3")
    iapp = create_ingestion_app()

    async def _stream_chunks():
        for _ in range(10):
            yield b'{"pad":"' + (b"a" * 40) + b'"}'

    async def _send_streamed() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=iapp), base_url="http://security.test"
        ) as cli:
            return await cli.post(
                "/v1/source-receipts",
                headers={"Authorization": f"Bearer {tok}"},
                content=_stream_chunks(),
            )

    streamed_resp = asyncio.run(_send_streamed())
    assert streamed_resp.status_code == 413

    # Rate limit + recovery on ingestion_api.
    iapp2 = create_ingestion_app()
    r1 = _async_req(
        iapp2,
        "POST",
        "/v1/source-receipts",
        headers={"Authorization": f"Bearer {tok}"},
        content=b"{}",
    )
    assert r1.status_code == 422
    r2 = _async_req(
        iapp2,
        "POST",
        "/v1/source-receipts",
        headers={"Authorization": f"Bearer {tok}"},
        content=b"{}",
    )
    assert r2.status_code == 422
    r3 = _async_req(
        iapp2,
        "POST",
        "/v1/source-receipts",
        headers={"Authorization": f"Bearer {tok}"},
        content=b"{}",
    )
    assert r3.status_code == 429
    assert int(r3.headers["retry-after"]) >= 1
    time.sleep(0.35)
    r4 = _async_req(
        iapp2,
        "POST",
        "/v1/source-receipts",
        headers={"Authorization": f"Bearer {tok}"},
        content=b"{}",
    )
    assert r4.status_code == 422


def test_verification_api_chunked_get_aborts_early_at_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("METERPROOF_VERIFICATION_MAX_REQUEST_BYTES", "128")
    monkeypatch.setenv("METERPROOF_VERIFICATION_RATE_LIMIT_REQUESTS", "100")
    vapp = create_verification_app()

    chunk_size = 64
    total_chunks = 25  # 1,600 bytes total (> 128 byte limit)
    bytes_consumed = 0
    sent_chunks = 0
    response_status = 0

    async def _run_raw_asgi() -> None:
        nonlocal bytes_consumed, sent_chunks, response_status
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/v1/reports",
            "raw_path": b"/v1/reports",
            "query_string": b"",
            "headers": [(b"host", b"security.test"), (b"transfer-encoding", b"chunked")],
            "client": ("127.0.0.1", 50000),
            "server": ("security.test", 80),
        }

        async def _receive() -> dict[str, Any]:
            nonlocal bytes_consumed, sent_chunks
            if sent_chunks < total_chunks:
                sent_chunks += 1
                chunk = b"a" * chunk_size
                bytes_consumed += len(chunk)
                return {
                    "type": "http.request",
                    "body": chunk,
                    "more_body": sent_chunks < total_chunks,
                }
            return {"type": "http.request", "body": b"", "more_body": False}

        async def _send(message: MutableMapping[str, Any]) -> None:
            nonlocal response_status
            if message["type"] == "http.response.start":
                response_status = int(message["status"])

        await vapp(scope, _receive, _send)

    asyncio.run(_run_raw_asgi())
    assert response_status == 413
    assert bytes_consumed <= 128 + chunk_size, (
        f"expected early abort <= {128 + chunk_size} bytes, consumed {bytes_consumed}"
    )


def test_canonical_rate_limit_keys_and_bounded_invalid_buckets_on_both_apis(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import time

    tok = "canonical-token-x"
    digest = hashlib.sha256(tok.encode("utf-8")).hexdigest()

    v_reg = tmp_path / "verify-canon.json"
    v_reg.write_text(
        json.dumps(
            {"clients": [{"token_sha256": digest, "tenant_id": "t-canon", "scope": "read"}]}
        ),
        encoding="utf-8",
    )
    i_reg = tmp_path / "ingest-canon.json"
    i_reg.write_text(
        json.dumps({"clients": [{"token_sha256": digest, "tenant_id": "t-canon"}]}),
        encoding="utf-8",
    )

    # 1) verification_api: equivalent Bearer variants share ONE bucket, recover after window,
    #    and distinct invalid headers share bounded client-IP bucket (never bypasses 429).
    monkeypatch.setenv("METERPROOF_VERIFICATION_API_CLIENTS_FILE", str(v_reg))
    monkeypatch.setenv("METERPROOF_VERIFICATION_RATE_LIMIT_REQUESTS", "2")
    monkeypatch.setenv("METERPROOF_VERIFICATION_RATE_LIMIT_WINDOW_SECONDS", "0.3")
    monkeypatch.setenv("METERPROOF_VERIFICATION_UNAUTH_RATE_LIMIT_MAX_BUCKETS", "4")
    monkeypatch.delenv("METERPROOF_VERIFICATION_DATABASE_URL", raising=False)
    vapp = create_verification_app()

    assert (
        _async_req(
            vapp, "GET", "/v1/reports", headers={"Authorization": f"Bearer {tok}"}
        ).status_code
        == 503
    )
    assert (
        _async_req(
            vapp, "GET", "/v1/reports", headers={"Authorization": f"Bearer  {tok}"}
        ).status_code
        == 503
    )
    v_limited = _async_req(vapp, "GET", "/v1/reports", headers={"Authorization": f"bearer {tok}"})
    assert v_limited.status_code == 429
    assert int(v_limited.headers["retry-after"]) >= 1
    time.sleep(0.35)
    assert (
        _async_req(
            vapp, "GET", "/v1/reports", headers={"Authorization": f"BEARER   {tok}"}
        ).status_code
        == 503
    )

    # Many distinct invalid Authorization headers from same client IP hit 429 after 2 requests.
    vapp_inv = create_verification_app()
    assert (
        _async_req(
            vapp_inv, "GET", "/v1/reports", headers={"Authorization": "Bearer invalid-0"}
        ).status_code
        == 401
    )
    assert (
        _async_req(
            vapp_inv, "GET", "/v1/reports", headers={"Authorization": "Bearer invalid-1"}
        ).status_code
        == 401
    )
    assert (
        _async_req(
            vapp_inv, "GET", "/v1/reports", headers={"Authorization": "Bearer invalid-2"}
        ).status_code
        == 429
    )

    # 2) ingestion_api: equivalent Bearer variants share ONE bucket, recover after window,
    #    and distinct invalid headers share bounded client-IP bucket.
    monkeypatch.setenv("METERPROOF_API_CLIENTS_FILE", str(i_reg))
    monkeypatch.setenv("METERPROOF_INGESTION_RATE_LIMIT_REQUESTS", "2")
    monkeypatch.setenv("METERPROOF_INGESTION_RATE_LIMIT_WINDOW_SECONDS", "0.3")
    monkeypatch.setenv("METERPROOF_INGESTION_UNAUTH_RATE_LIMIT_MAX_BUCKETS", "4")
    iapp = create_ingestion_app()

    assert (
        _async_req(
            iapp,
            "POST",
            "/v1/source-receipts",
            headers={"Authorization": f"Bearer {tok}"},
            content=b"{}",
        ).status_code
        == 422
    )
    assert (
        _async_req(
            iapp,
            "POST",
            "/v1/source-receipts",
            headers={"Authorization": f"Bearer  {tok}"},
            content=b"{}",
        ).status_code
        == 422
    )
    i_limited = _async_req(
        iapp,
        "POST",
        "/v1/source-receipts",
        headers={"Authorization": f"bearer {tok}"},
        content=b"{}",
    )
    assert i_limited.status_code == 429
    assert int(i_limited.headers["retry-after"]) >= 1
    time.sleep(0.35)
    assert (
        _async_req(
            iapp,
            "POST",
            "/v1/source-receipts",
            headers={"Authorization": f"BEARER   {tok}"},
            content=b"{}",
        ).status_code
        == 422
    )

    iapp_inv = create_ingestion_app()
    assert (
        _async_req(
            iapp_inv,
            "POST",
            "/v1/source-receipts",
            headers={"Authorization": "Bearer bad-0"},
            content=b"{}",
        ).status_code
        == 401
    )
    assert (
        _async_req(
            iapp_inv,
            "POST",
            "/v1/source-receipts",
            headers={"Authorization": "Bearer bad-1"},
            content=b"{}",
        ).status_code
        == 401
    )
    assert (
        _async_req(
            iapp_inv,
            "POST",
            "/v1/source-receipts",
            headers={"Authorization": "Bearer bad-2"},
            content=b"{}",
        ).status_code
        == 429
    )

    # Bounded memory under many invalid headers across distinct client IPs (LRU cap=4) & 0 auth buckets.
    async def _flood_ips(app: Any, method: str, path: str) -> None:
        for idx in range(30):
            scope = {
                "type": "http",
                "asgi": {"version": "3.0"},
                "http_version": "1.1",
                "method": method,
                "scheme": "http",
                "path": path,
                "raw_path": path.encode("ascii"),
                "query_string": b"",
                "headers": [
                    (b"host", b"security.test"),
                    (b"authorization", f"Bearer invalid-flood-{idx}".encode("ascii")),
                ],
                "client": (f"10.0.0.{idx + 1}", 40000 + idx),
                "server": ("security.test", 80),
            }

            async def _recv() -> dict[str, Any]:
                return {"type": "http.request", "body": b"", "more_body": False}

            async def _send(_msg: MutableMapping[str, Any]) -> None:
                return None

            await app(scope, _recv, _send)

    asyncio.run(_flood_ips(vapp_inv, "GET", "/v1/reports"))
    assert vapp_inv.state.auth_limiter.bucket_count() == 0
    assert vapp_inv.state.unauth_limiter.bucket_count() <= 4

    asyncio.run(_flood_ips(iapp_inv, "POST", "/v1/source-receipts"))
    assert iapp_inv.state.auth_limiter.bucket_count() == 0
    assert iapp_inv.state.unauth_limiter.bucket_count() <= 4

    # Stale bucket eviction: expired buckets are removed on subsequent calls.
    from services.ingestion_api.hardening import IngestionRateLimiter
    from services.verification_api.limits import SlidingWindowRateLimiter

    now = [100.0]
    for limiter_cls in (SlidingWindowRateLimiter, IngestionRateLimiter):
        lim = limiter_cls(max_requests=2, window_seconds=1.0, max_buckets=10, clock=lambda: now[0])
        assert lim.allow("k1")[0] is True
        assert lim.allow("k2")[0] is True
        assert lim.bucket_count() == 2
        now[0] += 1.5
        assert lim.allow("k3")[0] is True
        assert lim.bucket_count() == 1


def test_ingestion_malicious_json_depth_types_control_chars_and_key_prohibition(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    tok = "malicious-json-tok"
    reg = tmp_path / "clients.json"
    reg.write_text(
        json.dumps(
            {
                "clients": [
                    {
                        "token_sha256": hashlib.sha256(tok.encode()).hexdigest(),
                        "tenant_id": "t-mal",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("METERPROOF_API_CLIENTS_FILE", str(reg))
    monkeypatch.setenv("METERPROOF_INGESTION_MAX_JSON_DEPTH", "6")
    monkeypatch.setenv("METERPROOF_INGESTION_RATE_LIMIT_REQUESTS", "100")
    app = create_ingestion_app()
    headers = {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}

    # Deeply nested JSON rejected BEFORE schema validation.
    deep: Any = {"x": 1}
    for _ in range(10):
        deep = {"nested": deep}
    deep_resp = _async_req(
        app, "POST", "/v1/source-receipts", headers=headers, content=json.dumps(deep).encode()
    )
    assert deep_resp.status_code == 422
    assert deep_resp.json()["detail"]["code"] == "json_depth_exceeded"

    # Control character (\x00 / \x07) rejected.
    ctrl_payload = json.dumps({"source_event_id": "evt\x07bad"}).encode("utf-8")
    ctrl_resp = _async_req(
        app, "POST", "/v1/source-receipts", headers=headers, content=ctrl_payload
    )
    assert ctrl_resp.status_code == 422
    assert ctrl_resp.json()["detail"]["code"] == "invalid_control_characters"

    # Wrong types rejected.
    wrong_type = json.dumps({"schema_version": 123, "tenant_id": ["bad"]}).encode("utf-8")
    assert (
        _async_req(
            app, "POST", "/v1/source-receipts", headers=headers, content=wrong_type
        ).status_code
        == 422
    )

    # Provider management key-like field rejected and never logged.
    probe_marker = "nonsecret-forbidden-keyfield-999"
    with caplog.at_level(logging.DEBUG):
        key_resp = _async_req(
            app,
            "POST",
            "/v1/source-receipts",
            headers=headers,
            content=json.dumps(
                {
                    "schema_version": "1",
                    "source_receipt_id": "r-key-1",
                    "source_event_id": "e-key-1",
                    "origin": "SYNTHETIC",
                    "source_kind": "APP",
                    "tenant_id": "t-mal",
                    "logical_request_id": "lr-1",
                    "occurred_at": "2026-12-01T00:00:00Z",
                    "first_observed_at": "2026-12-01T00:00:01Z",
                    "outcome": "REQUEST_INTENT",
                    "redaction_status": "SANITIZED",
                    "provider_api_key": probe_marker,
                }
            ).encode("utf-8"),
        )
    assert key_resp.status_code == 422
    assert probe_marker not in caplog.text


@pytest.mark.integration
@pytest.mark.skipif(os.getenv("METERPROOF_DB_SMOKE") != "1", reason="local DB opt-in")
def test_ingestion_malicious_payload_unicode_and_idempotency_conflict_db(
    api_harness: Any, caplog: pytest.LogCaptureFixture
) -> None:
    # Positive control: valid UTF-8 Unicode succeeds.
    good = api_harness.receipt(origin="SYNTHETIC")
    good["source_reference"] = "café-naïve-2026-11"
    resp = api_harness.post("app", good)
    assert resp.status_code == 201
    assert api_harness.count_event_rows(str(good["source_event_id"])) == (1, 1)

    # Duplicate idempotency key (source_event_id) with a DIFFERENT payload -> 409 conflict, 0 extra rows.
    mutated = dict(good, source_receipt_id=uuid4().hex, logical_request_id=f"other-{uuid4().hex}")
    conflict = api_harness.post("app", mutated)
    assert conflict.status_code == 409
    assert api_harness.count_event_rows(str(good["source_event_id"])) == (1, 1)

    # Posting key-like field rejected with zero DB persistence and zero log leak.
    probe_marker = "nonsecret-forbidden-keyfield-123"
    key_body = api_harness.receipt(origin="SYNTHETIC")
    key_body["provider_api_key"] = probe_marker
    with caplog.at_level(logging.DEBUG):
        key_resp = api_harness.post("app", key_body)
    assert key_resp.status_code == 422
    assert api_harness.count_event_rows(str(key_body["source_event_id"])) == (0, 0)
    assert probe_marker not in caplog.text


@pytest.mark.integration
@pytest.mark.skipif(os.getenv("METERPROOF_DB_SMOKE") != "1", reason="local DB opt-in")
@pytest.mark.parametrize(
    ("label", "payload_bytes", "expected_code"),
    [
        (
            "formula_eq",
            (
                ",".join(CSV_COLUMNS)
                + "\n=SUM(A1),seg1,2026-11-01_UTC,ref1,0.05,2026-11-30T14:00:00Z,2026-11-30T14:00:01Z\n"
            ).encode(),
            "CSV_FORMULA_INJECTION_REJECTED",
        ),
        (
            "formula_plus",
            (
                ",".join(CSV_COLUMNS)
                + "\nline1,seg1,2026-11-01_UTC,+cmd,0.05,2026-11-30T14:00:00Z,2026-11-30T14:00:01Z\n"
            ).encode(),
            "CSV_FORMULA_INJECTION_REJECTED",
        ),
        (
            "formula_minus",
            (
                ",".join(CSV_COLUMNS)
                + "\nline1,-seg1,2026-11-01_UTC,ref1,0.05,2026-11-30T14:00:00Z,2026-11-30T14:00:01Z\n"
            ).encode(),
            "CSV_FORMULA_INJECTION_REJECTED",
        ),
        (
            "formula_at",
            (
                ",".join(CSV_COLUMNS)
                + "\nline1,seg1,2026-11-01_UTC,@SUM(1),0.05,2026-11-30T14:00:00Z,2026-11-30T14:00:01Z\n"
            ).encode(),
            "CSV_FORMULA_INJECTION_REJECTED",
        ),
        (
            "formula_leading_tab",
            (
                ",".join(CSV_COLUMNS)
                + "\nline1,seg1,2026-11-01_UTC,\t=1+1,0.05,2026-11-30T14:00:00Z,2026-11-30T14:00:01Z\n"
            ).encode(),
            "CSV_FORMULA_INJECTION_REJECTED",
        ),
        (
            "formula_leading_ctrl",
            (
                ",".join(CSV_COLUMNS)
                + "\nline1,seg1,2026-11-01_UTC,\x01+evil,0.05,2026-11-30T14:00:00Z,2026-11-30T14:00:01Z\n"
            ).encode(),
            "CSV_FORMULA_INJECTION_REJECTED",
        ),
        (
            "utf8_bom",
            b"\xef\xbb\xbf"
            + (
                ",".join(CSV_COLUMNS)
                + "\nline1,seg1,2026-11-01_UTC,ref1,0.05,2026-11-30T14:00:00Z,2026-11-30T14:00:01Z\n"
            ).encode(),
            "INVALID_CSV_ENCODING",
        ),
        (
            "bad_encoding",
            b"\xff\xfe",
            "INVALID_CSV_ENCODING",
        ),
        (
            "bad_header",
            b"wrong,header\n1,2\n",
            "INVALID_CSV_HEADER",
        ),
        (
            "missing_column",
            (
                ",".join(CSV_COLUMNS)
                + "\nline1,seg1,2026-11-01_UTC,ref1,0.05,2026-11-30T14:00:00Z\n"
            ).encode(),
            "INVALID_CSV_ROW",
        ),
        (
            "valid_then_invalid_atomic",
            (
                ",".join(CSV_COLUMNS)
                + "\nline-good,seg1,2026-11-01_UTC,ref-good,0.05,2026-11-30T14:00:00Z,2026-11-30T14:00:01Z\n"
                + "line-bad,seg1,2026-11-01_UTC,=HYPERLINK(),0.05,2026-11-30T14:00:00Z,2026-11-30T14:00:01Z\n"
            ).encode(),
            "CSV_FORMULA_INJECTION_REJECTED",
        ),
    ],
)
def test_guarded_csv_rejects_malicious_inputs_atomically(
    tmp_path: Path, label: str, payload_bytes: bytes, expected_code: str
) -> None:
    in_root = tmp_path / "in"
    out_root = tmp_path / "out"
    in_root.mkdir()
    out_root.mkdir()
    csv_file = in_root / f"{label}.csv"
    csv_file.write_bytes(payload_bytes)
    cov_file = out_root / f"{label}-coverage.json"
    tenant = f"csv-sec-{uuid4().hex[:10]}"
    import_id = f"imp-{uuid4().hex[:8]}"

    with psycopg.connect(DATABASE_URL) as conn:
        with pytest.raises(CsvGuardError) as exc:
            guarded_import_local_invoice_csv(
                conn,
                csv_path=csv_file,
                allowed_input_root=in_root,
                coverage_path=cov_file,
                allowed_output_root=out_root,
                tenant_id=tenant,
                invoice_import_id=import_id,
                billing_period_id="2026-11-01_UTC",
                first_observed_at=FIRST_OBSERVED_AT,
                expected_segments=("seg1",),
            )
        assert exc.value.code == expected_code
        assert not cov_file.exists()
        assert conn.execute(
            "SELECT count(*) FROM meterproof.invoice_imports WHERE tenant_id=%s", (tenant,)
        ).fetchone() == (0,)
        assert conn.execute(
            "SELECT count(*) FROM meterproof.source_receipts WHERE tenant_id=%s", (tenant,)
        ).fetchone() == (0,)
        assert conn.execute(
            "SELECT count(*) FROM meterproof.outbox_events WHERE tenant_id=%s", (tenant,)
        ).fetchone() == (0,)


@pytest.mark.integration
@pytest.mark.skipif(os.getenv("METERPROOF_DB_SMOKE") != "1", reason="local DB opt-in")
def test_guarded_csv_bounds_and_unicode_positive_control(tmp_path: Path) -> None:
    in_root = tmp_path / "in"
    out_root = tmp_path / "out"
    in_root.mkdir()
    out_root.mkdir()
    outside = tmp_path / "escape.csv"
    outside.write_text(
        ",".join(CSV_COLUMNS)
        + "\nline1,seg1,2026-11-01_UTC,ref1,0.05,2026-11-30T14:00:00Z,2026-11-30T14:00:01Z\n",
        encoding="utf-8",
    )
    tenant = f"csv-pos-{uuid4().hex[:10]}"
    with psycopg.connect(DATABASE_URL) as conn:
        # Path traversal outside allowed_input_root rejected.
        with pytest.raises(CsvGuardError, match="CSV_PATH_OUTSIDE_ALLOWED_ROOT"):
            guarded_import_local_invoice_csv(
                conn,
                csv_path=in_root / ".." / "escape.csv",
                allowed_input_root=in_root,
                coverage_path=out_root / "cov.json",
                allowed_output_root=out_root,
                tenant_id=tenant,
                invoice_import_id="imp-path",
                billing_period_id="2026-11-01_UTC",
                first_observed_at=FIRST_OBSERVED_AT,
                expected_segments=("seg1",),
            )

        # Oversized file rejected.
        big_csv = in_root / "oversized.csv"
        big_csv.write_bytes(b"a" * 2048)
        with pytest.raises(CsvGuardError, match="CSV_TOO_LARGE"):
            guarded_import_local_invoice_csv(
                conn,
                csv_path=big_csv,
                allowed_input_root=in_root,
                coverage_path=out_root / "cov.json",
                allowed_output_root=out_root,
                tenant_id=tenant,
                invoice_import_id="imp-big",
                billing_period_id="2026-11-01_UTC",
                first_observed_at=FIRST_OBSERVED_AT,
                expected_segments=("seg1",),
                max_bytes=1024,
            )

        # Too many rows rejected.
        many_csv = in_root / "many.csv"
        many_rows = [",".join(CSV_COLUMNS)] + [
            f"l{i},seg1,2026-11-01_UTC,ref{i},0.05,2026-11-30T14:00:00Z,2026-11-30T14:00:01Z"
            for i in range(4)
        ]
        many_csv.write_text("\n".join(many_rows) + "\n", encoding="utf-8")
        with pytest.raises(CsvGuardError, match="CSV_TOO_MANY_ROWS"):
            guarded_import_local_invoice_csv(
                conn,
                csv_path=many_csv,
                allowed_input_root=in_root,
                coverage_path=out_root / "cov.json",
                allowed_output_root=out_root,
                tenant_id=tenant,
                invoice_import_id="imp-many",
                billing_period_id="2026-11-01_UTC",
                first_observed_at=FIRST_OBSERVED_AT,
                expected_segments=("seg1",),
                max_rows=2,
            )

        # Positive control: valid Unicode + ordinary filename succeeds without rewriting facts.
        good_csv = in_root / "invoice_nov_2026.csv"
        good_bytes = (
            ",".join(CSV_COLUMNS)
            + "\nline-unicode,seg1,2026-11-01_UTC,Facture Café 2026-11,0.0500,2026-11-30T14:00:00Z,2026-11-30T14:00:01Z\n"
        ).encode("utf-8")
        good_csv.write_bytes(good_bytes)
        cov_ok = out_root / "ok-cov.json"
        persisted = guarded_import_local_invoice_csv(
            conn,
            csv_path=good_csv,
            allowed_input_root=in_root,
            coverage_path=cov_ok,
            allowed_output_root=out_root,
            tenant_id=tenant,
            invoice_import_id="imp-ok",
            billing_period_id="2026-11-01_UTC",
            first_observed_at=FIRST_OBSERVED_AT,
            expected_segments=("seg1",),
        )
        assert persisted.new_receipt_count == 1
        row = conn.execute(
            "SELECT source_reference, invoice_amount_usd::text FROM meterproof.source_receipts "
            "WHERE tenant_id=%s AND source_kind='INVOICE'",
            (tenant,),
        ).fetchone()
        assert row == ("Facture Café 2026-11", "0.050000000000")
        assert json.loads(cov_ok.read_text(encoding="utf-8"))["file_sha256"] == (
            hashlib.sha256(good_bytes).hexdigest()
        )


@pytest.mark.integration
@pytest.mark.skipif(os.getenv("METERPROOF_DB_SMOKE") != "1", reason="local DB opt-in")
def test_guarded_csv_preserves_prior_coverage_and_db_on_conflicting_import(tmp_path: Path) -> None:
    in_root = tmp_path / "in"
    out_root = tmp_path / "out"
    in_root.mkdir()
    out_root.mkdir()
    tenant = f"csv-preserve-{uuid4().hex[:10]}"

    prior_csv = in_root / "prior.csv"
    prior_bytes = (
        ",".join(CSV_COLUMNS)
        + "\nline-prior,seg1,2026-11-01_UTC,ref-prior,0.0500,2026-11-30T14:00:00Z,2026-11-30T14:00:01Z\n"
    ).encode("utf-8")
    prior_csv.write_bytes(prior_bytes)
    cov_path = out_root / "shared-coverage.json"

    with psycopg.connect(DATABASE_URL) as conn:
        prior_res = guarded_import_local_invoice_csv(
            conn,
            csv_path=prior_csv,
            allowed_input_root=in_root,
            coverage_path=cov_path,
            allowed_output_root=out_root,
            tenant_id=tenant,
            invoice_import_id="imp-prior-1",
            billing_period_id="2026-11-01_UTC",
            first_observed_at=FIRST_OBSERVED_AT,
            expected_segments=("seg1",),
        )
        assert prior_res.new_receipt_count == 1
        prior_cov_bytes = cov_path.read_bytes()

        # Case A: Conflicting CSV with changed content targeting the SAME coverage_path.
        conflict_csv = in_root / "conflict.csv"
        conflict_csv.write_bytes(
            (
                ",".join(CSV_COLUMNS)
                + "\nline-prior,seg1,2026-11-01_UTC,ref-conflict,0.0900,2026-11-30T14:00:00Z,2026-11-30T14:00:01Z\n"
            ).encode("utf-8")
        )
        with pytest.raises((CsvGuardError, InvoiceImportConflict)):
            guarded_import_local_invoice_csv(
                conn,
                csv_path=conflict_csv,
                allowed_input_root=in_root,
                coverage_path=cov_path,
                allowed_output_root=out_root,
                tenant_id=tenant,
                invoice_import_id="imp-prior-1",
                billing_period_id="2026-11-01_UTC",
                first_observed_at=FIRST_OBSERVED_AT,
                expected_segments=("seg1",),
            )
        assert cov_path.exists(), "prior coverage file was deleted on conflict"
        assert cov_path.read_bytes() == prior_cov_bytes, "prior coverage bytes were overwritten"

        # Case B: Identical CSV bytes with a conflicting invoice_import_id hitting DB conflict.
        with pytest.raises(InvoiceImportConflict):
            guarded_import_local_invoice_csv(
                conn,
                csv_path=prior_csv,
                allowed_input_root=in_root,
                coverage_path=cov_path,
                allowed_output_root=out_root,
                tenant_id=tenant,
                invoice_import_id="imp-conflict-2",
                billing_period_id="2026-11-01_UTC",
                first_observed_at=FIRST_OBSERVED_AT,
                expected_segments=("seg1",),
            )
        assert cov_path.exists(), "prior coverage file was deleted on DB conflict"
        assert cov_path.read_bytes() == prior_cov_bytes

        # DB rows remain strictly equal to prior import (1 import, 1 receipt, 1 outbox).
        assert conn.execute(
            "SELECT count(*) FROM meterproof.invoice_imports WHERE tenant_id=%s", (tenant,)
        ).fetchone() == (1,)
        assert conn.execute(
            "SELECT count(*) FROM meterproof.source_receipts WHERE tenant_id=%s", (tenant,)
        ).fetchone() == (1,)
        assert conn.execute(
            "SELECT count(*) FROM meterproof.outbox_events WHERE tenant_id=%s", (tenant,)
        ).fetchone() == (1,)

        # Let the guarded wrapper own the full persistence/install transaction.
        conn.commit()

        # Case C: Fresh non-existent coverage path + DB conflict cleans up only its temp file.
        missing_cov = out_root / "new-conflict-cov.json"
        with pytest.raises(InvoiceImportConflict):
            guarded_import_local_invoice_csv(
                conn,
                csv_path=conflict_csv,
                allowed_input_root=in_root,
                coverage_path=missing_cov,
                allowed_output_root=out_root,
                tenant_id=tenant,
                invoice_import_id="imp-prior-1",
                billing_period_id="2026-11-01_UTC",
                first_observed_at=FIRST_OBSERVED_AT,
                expected_segments=("seg1",),
            )
        assert not missing_cov.exists()
        assert list(out_root.glob("*.tmp")) == []
        assert cov_path.read_bytes() == prior_cov_bytes


@pytest.mark.integration
@pytest.mark.skipif(os.getenv("METERPROOF_DB_SMOKE") != "1", reason="local DB opt-in")
def test_guarded_csv_two_writer_collision_preserves_winner_and_rolls_back_loser(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    in_root = tmp_path / "in"
    out_root = tmp_path / "out"
    in_root.mkdir()
    out_root.mkdir()
    tenant = f"csv-race-{uuid4().hex[:10]}"
    coverage_path = out_root / "shared-coverage.json"
    sources: dict[str, Path] = {}
    for label, amount in (("one", "0.05"), ("two", "0.09")):
        source = in_root / f"{label}.csv"
        source.write_bytes(
            (
                ",".join(CSV_COLUMNS) + f"\nline-{label},seg1,2026-11-01_UTC,ref-{label},{amount},"
                "2026-11-30T14:00:00Z,2026-11-30T14:00:01Z\n"
            ).encode("utf-8")
        )
        sources[label] = source

    barrier = threading.Barrier(2)
    staged_bytes_by_label: dict[str, bytes] = {}
    worker_context = threading.local()
    original_import = invoice_imports_module.import_invoice_csv

    def record_staged_bytes(*args: Any, **kwargs: Any) -> Any:
        result = original_import(*args, **kwargs)
        staged_bytes_by_label[worker_context.label] = Path(kwargs["coverage_path"]).read_bytes()
        if hasattr(invoice_imports_module, "_coverage_reservation"):
            # Both claimants are ready before either takes the destination reservation.
            barrier.wait(timeout=30)
        return result

    monkeypatch.setattr(invoice_imports_module, "import_invoice_csv", record_staged_bytes)
    publish = getattr(invoice_imports_module, "_publish_coverage_no_clobber", None)
    if publish is None:
        # FIX1 path: synchronize the final absent-target check after both DB persists.
        original_exists = Path.exists
        original_persist = invoice_imports_module.persist_invoice_import

        def mark_persisted(*args: Any, **kwargs: Any) -> Any:
            result = original_persist(*args, **kwargs)
            worker_context.persisted = True
            return result

        def synchronized_exists(path: Path) -> bool:
            exists = original_exists(path)
            if path == coverage_path and getattr(worker_context, "persisted", False) and not exists:
                barrier.wait(timeout=30)
            return exists

        monkeypatch.setattr(invoice_imports_module, "persist_invoice_import", mark_persisted)
        monkeypatch.setattr(Path, "exists", synchronized_exists)
    elif not hasattr(invoice_imports_module, "_coverage_reservation"):
        # FIX2 path: exercise the same collision at the atomic no-clobber install point.
        def synchronized_publish(
            staged_path: Path, destination: Path
        ) -> tuple[bool, tuple[int, int] | None]:
            barrier.wait(timeout=30)
            return publish(staged_path, destination)

        monkeypatch.setattr(
            invoice_imports_module, "_publish_coverage_no_clobber", synchronized_publish
        )

    def import_one(label: str) -> tuple[str, PersistedInvoiceImport | CsvGuardError]:
        worker_context.label = label
        try:
            with psycopg.connect(DATABASE_URL) as conn:
                result = guarded_import_local_invoice_csv(
                    conn,
                    csv_path=sources[label],
                    allowed_input_root=in_root,
                    coverage_path=coverage_path,
                    allowed_output_root=out_root,
                    tenant_id=tenant,
                    invoice_import_id=f"imp-race-{label}",
                    billing_period_id="2026-11-01_UTC",
                    first_observed_at=FIRST_OBSERVED_AT,
                    expected_segments=("seg1",),
                )
            return label, result
        except CsvGuardError as exc:
            return label, exc

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(import_one, label) for label in ("one", "two")]
        outcomes = [future.result(timeout=60) for future in as_completed(futures)]

    winners = [
        (label, value) for label, value in outcomes if isinstance(value, PersistedInvoiceImport)
    ]
    losers = [(label, value) for label, value in outcomes if isinstance(value, CsvGuardError)]
    assert len(winners) == 1, outcomes
    assert len(losers) == 1, outcomes
    winner_label, _ = winners[0]
    assert losers[0][1].code == "COVERAGE_DESTINATION_EXISTS"
    assert coverage_path.read_bytes() == staged_bytes_by_label[winner_label]
    assert list(out_root.glob(f".{coverage_path.name}.*.tmp")) == []

    with psycopg.connect(DATABASE_URL) as conn:
        import_rows = conn.execute(
            "SELECT invoice_import_id FROM meterproof.invoice_imports "
            "WHERE tenant_id=%s ORDER BY invoice_import_id",
            (tenant,),
        ).fetchall()
        receipt_row = conn.execute(
            "SELECT count(*) FROM meterproof.source_receipts WHERE tenant_id=%s", (tenant,)
        ).fetchone()
        event_row = conn.execute(
            "SELECT count(*) FROM meterproof.outbox_events WHERE tenant_id=%s", (tenant,)
        ).fetchone()
    assert receipt_row is not None
    assert event_row is not None
    receipt_count = receipt_row[0]
    event_count = event_row[0]
    assert import_rows == [(f"imp-race-{winner_label}",)]
    assert receipt_count == 1
    assert event_count == 1
