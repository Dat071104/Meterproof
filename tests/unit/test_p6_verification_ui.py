"""Offline UX, XSS escaping, CSP header, and error-sanitization tests for P6.1 UI."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from services.verification_api import app as app_module
from services.verification_api.app import create_app


class _SyncASGITestClient:
    def __init__(self, app: FastAPI, headers: dict[str, str] | None = None) -> None:
        self._app = app
        self._headers = headers or {}

    def get(self, path: str, *, headers: dict[str, str] | None = None) -> httpx.Response:
        merged = {**self._headers, **(headers or {})}

        async def _send() -> httpx.Response:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=self._app), base_url="http://verify.test"
            ) as cli:
                return await cli.get(path, headers=merged)

        return asyncio.run(_send())


def _make_demo_client(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    *,
    malicious_text: str,
) -> _SyncASGITestClient:
    token = "ux-test-token"
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    reg = tmp_path / "verify-clients.json"
    reg.write_text(
        json.dumps(
            {"clients": [{"token_sha256": digest, "tenant_id": "demo-synthetic", "scope": "read"}]}
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("METERPROOF_VERIFICATION_API_CLIENTS_FILE", str(reg))

    report_v1 = {
        "schema_version": "1",
        "report_version_id": "rep-v1",
        "tenant_id": "demo-synthetic",
        "origin": "SYNTHETIC",
        "source_manifest_sha256": "a" * 64,
        "published_at": "2026-12-05T10:00:00+00:00",
        "billing_period_id": "2026-11-01_UTC",
        "business_verdict": "VERIFIED",
        "coverage_note": "Verified only for the declared sealed scope.",
        "source_refs": ["a" * 64],
        "read_only": True,
        "known_provider_spend_usd": "0.020000000000",
        "customer_charge_usd": "0.05",
        "invoice_amount_usd": "0.050000000000",
    }
    report_v2 = {
        **report_v1,
        "report_version_id": "rep-v2",
        "published_at": "2026-12-05T11:00:00+00:00",
        "coverage_note": f"Scoped note {malicious_text}",
    }
    items: list[dict[str, Any]] = [
        {
            "report": report_v2,
            "scope": f"scope-{malicious_text}",
            "run_id": "run-2",
            "is_current": True,
            "current_pointer_version": 2,
            "previous_report_version_id": "rep-v1",
            "movement_kind": "PUBLISH",
            "coverage_summary": {
                "report_version_id": "rep-v2",
                "run_id": "run-2",
                "scope": f"scope-{malicious_text}",
                "billing_period_id": "2026-11-01_UTC",
                "origin": "SYNTHETIC",
                "source_manifest_sha256": "a" * 64,
                "comparison_status": "EQUAL",
                "business_verdict": "VERIFIED",
                "coverage_passed": True,
                "unresolved_count": 0,
                "exclusion_count": 0,
                "receipt_count": 5,
                "evidence_state": "COMPLETE",
                "profile_disclosure": "local demo; no public deployment; Flink lab on demand",
                "created_at": "2026-12-05T11:00:00+00:00",
            },
        },
        {
            "report": report_v1,
            "scope": "scope-clean",
            "run_id": "run-1",
            "is_current": False,
            "current_pointer_version": 2,
            "previous_report_version_id": None,
            "movement_kind": "PUBLISH",
            "coverage_summary": None,
        },
    ]
    incident = {
        "incident_id": "inc-1",
        "run_id": "run-inc",
        "scope": "MP004-BILLED",
        "billing_period_id": "2026-11-01_UTC",
        "origin": "SYNTHETIC",
        "source_manifest_sha256": "b" * 64,
        "comparison_status": "DIFFERENT",
        "business_verdict": "UNDETERMINED",
        "published_eligible": False,
        "non_billing_label": "UNPUBLISHED_NON_BILLING_EVIDENCE",
        "approved_by": "operator",
        "approved_at": "2026-12-05T11:05:00+00:00",
        "affected_business_keys": ["MP004-BILLED.customer_charge_usd"],
        "coverage_reasons": [f"Reason {malicious_text}"],
        "diff_digest": "c" * 64,
        "sanitized_slice": [
            {
                "case_id": "MP004-BILLED",
                "field": "customer_charge_usd",
                "origin": "SYNTHETIC",
                "left_value": "0.10",
                "right_value": "0.05",
            }
        ],
        "redacted_references": ["APP:sha256:abcdef012345"],
        "summary_note": f"Diagnostic summary {malicious_text}",
        "created_at": "2026-12-05T11:05:00+00:00",
    }

    monkeypatch.setattr(app_module, "list_published_reports", lambda *_a, **_kw: items)
    monkeypatch.setattr(
        app_module,
        "get_published_report_detail",
        lambda _t, rid, **_kw: next(
            (x for x in items if x["report"]["report_version_id"] == rid), None
        ),
    )
    monkeypatch.setattr(app_module, "list_approved_incidents", lambda *_a, **_kw: [incident])
    monkeypatch.setattr(
        app_module,
        "get_approved_incident",
        lambda _t, iid, **_kw: incident if iid == "inc-1" else None,
    )

    api = create_app()
    return _SyncASGITestClient(api, headers={"Authorization": f"Bearer {token}"})


def test_ui_pages_render_resolve_links_escape_xss_and_enforce_csp(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    xss_payload = '<script>alert("xss")</script><img src=x onerror=alert(1)>'
    cli = _make_demo_client(monkeypatch, tmp_path, malicious_text=xss_payload)
    pages = [
        "/ui",
        "/ui/reports/rep-v2",
        "/ui/reports/rep-v1",
        "/ui/incidents",
        "/ui/incidents/inc-1",
        "/ui/coverage",
    ]
    for path in pages:
        resp = cli.get(path)
        assert resp.status_code == 200, path
        body = resp.text
        assert "READ-ONLY VERIFICATION SURFACE" in body
        assert "local demo; no public deployment; Flink lab on demand" in body
        assert "SYNTHETIC" in body
        assert "<form" not in body.lower()
        assert "<script>" not in body.lower()
        assert "<img src=x" not in body.lower()
        assert "default-src 'none'" in resp.headers.get("content-security-policy", "")
        assert resp.headers.get("x-frame-options") == "DENY"
        assert resp.headers.get("x-content-type-options") == "nosniff"
        for href in re.findall(r'href="([^"]+)"', body):
            target = cli.get(href)
            assert target.status_code == 200, f"broken link {href} on {path}"

    detail_html = cli.get("/ui/reports/rep-v2").text
    assert "IMMUTABLE REPORT VERSION" in detail_html
    assert "/ui/reports/rep-v1" in detail_html
    assert "&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;" in detail_html

    inc_html = cli.get("/ui/incidents/inc-1").text
    assert "UNPUBLISHED_NON_BILLING_EVIDENCE" in inc_html
    assert "&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;" in inc_html


def test_error_pages_leak_no_internal_details(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cli = _make_demo_client(monkeypatch, tmp_path, malicious_text="clean")
    missing = cli.get("/ui/reports/does-not-exist")
    assert missing.status_code == 404
    assert "postgresql://" not in missing.text
    assert "Traceback" not in missing.text
    assert "report_not_found" in missing.text

    app = create_app()
    monkeypatch.delenv("METERPROOF_PUBLIC_DEMO_TENANT", raising=False)
    anon = _SyncASGITestClient(app)
    denied = anon.get("/ui")
    assert denied.status_code == 404
    assert "not_found" in denied.text
    assert "Traceback" not in denied.text

    bad_auth = anon.get("/ui", headers={"Authorization": "Bearer invalid-token"})
    assert bad_auth.status_code == 401
    assert "unauthorized" in bad_auth.text
