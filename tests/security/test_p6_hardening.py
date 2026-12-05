"""P6.3 security hardening: 413/429, malicious JSON, guarded CSV, key prohibition, and isolation."""

from __future__ import annotations

import ast
import asyncio
import hashlib
import json
import logging
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import psycopg
import pytest

from core.evidence.adapters.invoice_csv import CSV_COLUMNS
from services.ingestion_api.app import create_app as create_ingestion_app
from services.ingestion_api.invoice_imports import CsvGuardError, guarded_import_local_invoice_csv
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
