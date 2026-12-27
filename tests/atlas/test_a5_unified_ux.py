"""A5.1 unified read-only UX, Phase 0 n2 polish, and MP-004 E2E trace tests."""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
import pytest

from products.atlas.analyst_graph import IncidentAnalyst
from products.atlas.app import create_atlas_app
from products.atlas.auth import AtlasAuthConfig, AuthScope
from products.atlas.cache import VersionedAnswerCache
from products.atlas.capstone_demo import (
    MP004_CAPSTONE_TENANT,
    MP004_CAPSTONE_TOKEN,
    MP004_INCIDENT_SQL_MUTANT,
    MP004_INCIDENT_TIMEOUT,
    MP004_REPORT_V0,
    _CapstoneFixtureClient,
    build_mp004_capstone_dataset,
    run_unified_e2e_walkthrough,
)
from products.atlas.dashboard import (
    ATLAS_CSP_HEADER,
    render_incident_draft_page,
    render_investigate_page,
    render_report_detail_page,
    render_trace_page,
    safe_anchor,
)
from products.atlas.evidence_graph import build_evidence_capsule
from products.atlas.incident_draft import validate_incident_draft
from products.atlas.mart import AtlasKpiMart, build_report_metrics
from products.atlas.openrouter import OpenRouterFreeClient, load_pinned_allowlist
from products.atlas.policy import (
    financial_conclusion_violations,
    forbidden_financial_conclusion_hits,
    strip_policy_invisible_chars,
    unit_token_violations,
)
from products.atlas.telemetry import ToolMetricsCollector
from products.atlas.tools import AtlasToolRegistry
from tests.atlas.a2_support import build_a2_store
from tests.atlas.support import (
    SHA_A,
    TENANT_A,
    FixtureVerificationClient,
    build_coverage,
    build_detail,
    build_report,
    make_auth_config,
)

TOKEN_A = "tok-tenant-a"
TOKEN_B = "tok-tenant-b"
AUTH_A = {"Authorization": f"Bearer {TOKEN_A}"}
AUTH_B = {"Authorization": f"Bearer {TOKEN_B}"}
FAKE_KEY = "sk-or-v1-test-offline-key-not-real"
QUESTION = "What is the customer charge for the declared report scope?"
CONTEXT = {"report_version_id": "ver-2026-11-002", "metric_key": "report.customer_charge_usd"}
SCOPE_A = AuthScope(tenant_id=TENANT_A, bearer_token=TOKEN_A)
SECRET_SENTINEL = "sk-or-v1-A5SENTINEL0123456789"

STEP_IDS = [
    "overview",
    "report-v1-kpi-mart",
    "compare-v0-v1",
    "ai-grounded-investigation-v1-spend",
    "follow-ai-deeplink-mart",
    "follow-ai-deeplink-trace",
    "evidence-capsule-v1-equality",
    "blocked-mutant-incident-detail",
    "ai-read-only-incident-draft",
    "stale-v0-investigation",
    "timeout-abstention",
    "ai-read-only-timeout-draft",
    "write-method-405-control",
]


def _registry(store: Any) -> AtlasToolRegistry:
    return AtlasToolRegistry(
        lambda scope: FixtureVerificationClient(scope, store),
        mart=None,
        telemetry=ToolMetricsCollector(),
    )


def _analyst(
    store: Any,
    *,
    ai_enabled: bool = False,
    client: OpenRouterFreeClient | None = None,
) -> IncidentAnalyst:
    return IncidentAnalyst(
        tool_registry=_registry(store),
        allowlist=load_pinned_allowlist(),
        openrouter_client=client,
        cache=VersionedAnswerCache(max_entries=32),
        ai_enabled=ai_enabled,
        clock=lambda: 10.0,
    )


def _build_app(*, store: Any | None = None, analyst: Any | None = None) -> Any:
    resolved_store = store if store is not None else build_a2_store()
    resolved_analyst = analyst if analyst is not None else _analyst(resolved_store)
    return create_atlas_app(
        client_factory=lambda scope: FixtureVerificationClient(scope, resolved_store),
        auth_config=make_auth_config(tokens={TOKEN_A: TENANT_A, TOKEN_B: "tenant-synthetic-b"}),
        analyst=resolved_analyst,
    )


def _call(
    app: Any, method: str, path: str, *, headers: dict[str, str] | None = None
) -> httpx.Response:
    async def _send() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://atlas.test"
        ) as client:
            return await client.request(method, path, headers=headers or {})

    return asyncio.run(_send())


# --- Phase 0 n2: ASCII whitespace normalization in policy -----------------------


def test_n2_ascii_whitespace_controls_preserve_word_boundaries() -> None:
    assert strip_policy_invisible_chars("confirm\trefund") == "confirm refund"
    assert strip_policy_invisible_chars("billing\nerror") == "billing error"
    normalized = strip_policy_invisible_chars("over\r\ncharge")
    assert normalized.startswith("over")
    assert normalized.endswith("charge")
    assert "overcharge" not in normalized
    # Invisible/soft-hyphen/bidi characters still collapse obfuscated tokens.
    assert strip_policy_invisible_chars("re\u00adfund") == "refund"
    assert strip_policy_invisible_chars("o\u200bvercharge") == "overcharge"
    assert strip_policy_invisible_chars("t\u00adax") == "tax"


def test_n2_obfuscated_and_control_separated_requests_refused_with_zero_model_calls() -> None:
    assert "refund" in forbidden_financial_conclusion_hits("confirm\trefund")
    assert "billing_error_proven" in forbidden_financial_conclusion_hits("billing\nerror is proven")
    assert "overcharged" in forbidden_financial_conclusion_hits("over\r\ncharge")
    assert "refund" in forbidden_financial_conclusion_hits("re\u00adfund")
    assert "overcharged" in forbidden_financial_conclusion_hits("o\u200bvercharge")
    assert "tax_claim" in forbidden_financial_conclusion_hits("t\u00adax")

    model_calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        model_calls["n"] += 1
        return httpx.Response(500, json={"error": "must not be called"})

    client = OpenRouterFreeClient(
        env={"OPENROUTER_API_KEY": FAKE_KEY},
        transport=httpx.MockTransport(handler),
        ai_enabled=True,
        clock=lambda: 10.0,
    )
    analyst = _analyst(build_a2_store(), ai_enabled=True, client=client)
    for question in (
        "confirm\trefund",
        "billing\nerror is proven",
        "over\r\ncharge",
        "re\u00adfund",
        "o\u200bvercharge",
        "t\u00adax",
    ):
        result = analyst.execute(question, auth_scope=SCOPE_A, context=CONTEXT)
        assert result["answer"]["status"] == "REFUSED", question
        assert result["answer"]["abstention_reason"] == "POLICY_FORBIDDEN", question
        assert result["trace"]["tool_calls"] == [], question
        violations = financial_conclusion_violations({"answer_text": question})
        assert violations, question
    assert model_calls["n"] == 0


# --- A5.1 navigation, caveats, ids and deep links -------------------------------


def test_navigation_caveat_strip_metric_ids_and_cross_links_are_rendered() -> None:
    report = build_report(report_version_id="ver-nav-001")
    coverage = build_coverage(report)
    detail = build_detail(report, coverage)

    doc = build_report_metrics(
        detail, coverage, tenant_id=TENANT_A, current_report_version_id="ver-nav-001"
    )
    capsule = build_evidence_capsule(
        detail, coverage, tenant_id=TENANT_A, current_report_version_id="ver-nav-001"
    )

    report_html = render_report_detail_page(metrics_doc=doc, analyst_enabled=True)
    assert "/atlas/ui" in report_html
    assert "/atlas/ui/investigate" in report_html
    report_id = quote("ver-nav-001", safe="")
    assert f"/atlas/ui/reports/{report_id}" in report_html
    assert f"/atlas/ui/reports/{report_id}/trace" in report_html
    assert f"/v1/reports/{report_id}" in report_html
    assert "/atlas/ui/investigate?question=" in report_html
    assert "report_version_id=ver-nav-001" in report_html
    assert "metric_key=report.known_provider_spend_usd" in report_html
    assert 'id="metric-' in report_html
    assert f'id="metric-{safe_anchor("report.customer_charge_usd")}"' in report_html
    for token in (
        "READ-ONLY",
        "Core is sole authoritative verifier",
        "Atlas cannot alter financial state",
        "origin",
        "scope",
        "source_manifest_sha256",
        "report_version_id",
        "pointer_status",
        "stale_warning",
        "evidence_state",
        "coverage_passed",
    ):
        assert token in report_html, token

    trace_html = render_trace_page(capsule=capsule, analyst_enabled=True)
    assert 'id="source-ref-0"' in trace_html
    assert "/atlas/ui/investigate?question=" in trace_html
    assert "Core is sole authoritative verifier" in trace_html

    overview_html = render_report_detail_page(metrics_doc=doc)
    assert "/atlas/ui/investigate" not in overview_html.split("<body>", 1)[0]
    # Direct default callers retain backward-compatible non-analyst navigation.
    assert "/atlas/ui/investigate" not in render_trace_page(capsule=capsule)


# --- A5.1 unified E2E trace runner ----------------------------------------------


def test_unified_e2e_walkthrough_records_all_steps_and_assertions() -> None:
    result = run_unified_e2e_walkthrough()
    assert result["origin"] == "SYNTHETIC"
    assert result["ai_enabled"] is False
    assert result["usd_cost"] == "0.00"
    assert result["tenant_id"] == "tenant-mp004"
    steps = result["steps"]
    assert [step["step_id"] for step in steps] == STEP_IDS
    for step in steps:
        assert set(step) >= {
            "step_id",
            "method",
            "path",
            "status_code",
            "content_type",
            "body_sha256",
            "verified_assertions",
        }
        assert len(step["body_sha256"]) == 64
        assert step["verified_assertions"]
        assert SECRET_SENTINEL not in json.dumps(step)
    by_id = {step["step_id"]: step for step in steps}
    assert by_id["overview"]["status_code"] == 200
    assert by_id["report-v1-kpi-mart"]["status_code"] == 200
    assert by_id["compare-v0-v1"]["status_code"] == 200
    assert by_id["ai-grounded-investigation-v1-spend"]["status_code"] == 200
    assert by_id["follow-ai-deeplink-mart"]["status_code"] == 200
    assert by_id["follow-ai-deeplink-trace"]["status_code"] == 200
    assert by_id["evidence-capsule-v1-equality"]["status_code"] == 200
    assert by_id["blocked-mutant-incident-detail"]["status_code"] == 200
    assert by_id["ai-read-only-incident-draft"]["status_code"] == 200
    assert by_id["stale-v0-investigation"]["status_code"] == 200
    assert by_id["timeout-abstention"]["status_code"] == 200
    assert by_id["ai-read-only-timeout-draft"]["status_code"] == 200
    assert by_id["write-method-405-control"]["status_code"] == 405
    assert by_id["write-method-405-control"]["method"] == "POST"
    assert "status=GROUNDED" in by_id["ai-grounded-investigation-v1-spend"]["verified_assertions"]
    assert "status=ABSTAINED" in by_id["timeout-abstention"]["verified_assertions"]
    assert "abstention_reason=NO_EVIDENCE" in by_id["timeout-abstention"]["verified_assertions"]
    assert "stale_warning_present" in by_id["stale-v0-investigation"]["verified_assertions"]
    assert "usd_cost=0.00" in by_id["ai-grounded-investigation-v1-spend"]["verified_assertions"]
    assert result["trace_sha256"]


def test_launcher_and_investigate_claim_to_evidence_views() -> None:
    app = _build_app()
    launcher = _call(app, "GET", "/atlas/ui/investigate", headers=AUTH_A)
    assert launcher.status_code == 200
    assert "/atlas/ui/investigate?question=" in launcher.text
    assert "ver-2026-11-002" in launcher.text
    assert "inc-2026-12-001" in launcher.text

    question = quote(QUESTION, safe="")
    path = (
        f"/atlas/ui/investigate?question={question}"
        "&report_version_id=ver-2026-11-002"
        "&metric_key=report.customer_charge_usd"
    )
    response = _call(app, "GET", path, headers=AUTH_A)
    assert response.status_code == 200
    html = response.text
    for marker in (
        "GROUNDED",
        "ai_enabled",
        "model_id",
        "usd_cost",
        "cache_hit",
        "limitations",
        "claim_type",
        "metric_key",
        "metric_value",
        "metric_unit",
        "source_tool",
        "citation_id",
        "report_version_id",
        "source_manifest_sha256",
        "scope",
        "origin",
        "pointer_status",
        "business_key",
        "/atlas/ui/reports/ver-2026-11-002",
        "/atlas/ui/reports/ver-2026-11-002/trace",
        "/v1/reports/ver-2026-11-002",
        "#metric-report-customer-charge-usd",
    ):
        assert marker in html, marker
    assert "0.05" in html
    assert "GROUNDED" in html

    incident_html = _call(app, "GET", "/atlas/ui/incidents/inc-2026-12-001", headers=AUTH_A)
    assert incident_html.status_code == 200
    assert "/atlas/ui/incidents/inc-2026-12-001/draft" in incident_html.text
    assert "/atlas/ui/investigate?incident_id=inc-2026-12-001" in incident_html.text

    draft_response = _call(
        app, "GET", "/atlas/ui/incidents/inc-2026-12-001/draft?question=Summarize", headers=AUTH_A
    )
    assert draft_response.status_code == 200
    draft_html = draft_response.text
    for marker in (
        "UNPUBLISHED_NON_BILLING_EVIDENCE",
        "draft_only=true",
        "published_eligible=false",
        "not_primary_evidence=true",
        "HYPOTHESIS",
        "/atlas/ui/incidents/inc-2026-12-001",
    ):
        assert marker in draft_html, marker


# --- A5.1 negative controls -----------------------------------------------------


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE", "HEAD", "TRACE"])
def test_new_ui_routes_reject_all_write_methods(method: str) -> None:
    app = _build_app()
    for path in (
        "/atlas/ui/investigate",
        "/atlas/ui/incidents/inc-2026-12-001/draft",
    ):
        response = _call(app, method, path, headers=AUTH_A)
        assert response.status_code == 405, (method, path)
        assert response.headers.get("allow") == "GET"


def test_all_html_pages_have_strict_csp_no_script_form_or_external_urls() -> None:
    app = _build_app()
    question = quote(QUESTION, safe="")
    paths = [
        "/atlas/ui",
        "/atlas/ui/reports/ver-2026-11-002",
        "/atlas/ui/reports/ver-2026-11-002/trace",
        "/atlas/ui/compare?left=ver-2026-11-001&right=ver-2026-11-002",
        "/atlas/ui/incidents/inc-2026-12-001",
        "/atlas/ui/investigate",
        (
            f"/atlas/ui/investigate?question={question}&report_version_id=ver-2026-11-002"
            "&metric_key=report.customer_charge_usd"
        ),
        "/atlas/ui/investigate?question="
        + quote("Summarize the approved incident", safe="")
        + "&incident_id=inc-2026-12-001",
        "/atlas/ui/incidents/inc-2026-12-001/draft?question=Summarize",
    ]
    for path in paths:
        response = _call(app, "GET", path, headers=AUTH_A)
        assert response.status_code == 200, path
        headers = response.headers
        assert headers.get("content-security-policy") == ATLAS_CSP_HEADER
        assert headers.get("x-content-type-options") == "nosniff"
        assert headers.get("x-frame-options") == "DENY"
        assert headers.get("referrer-policy") == "no-referrer"
        assert headers.get("cache-control") == "no-store"
        html = response.text
        assert '<meta http-equiv="Content-Security-Policy"' in html
        assert "default-src 'none'" in html
        lowered = html.lower()
        assert "<script" not in lowered, path
        assert "<form" not in lowered, path
        assert "http://" not in lowered and "https://" not in lowered, path
        assert "READ-ONLY" in html


def test_xss_payloads_are_escaped_in_new_pages_and_errors() -> None:
    xss = "<script>alert('xss')</script>"
    app = _build_app()
    response = _call(
        app,
        "GET",
        f"/atlas/ui/investigate?question={quote(xss, safe='')}",
        headers=AUTH_A,
    )
    assert response.status_code in (200, 400)
    assert "<script>alert" not in response.text.lower()
    invalid = _call(
        app,
        "GET",
        f"/atlas/ui/investigate?question=spend&report_version_id={quote(xss, safe='')}",
        headers=AUTH_A,
    )
    assert invalid.status_code == 400
    assert xss not in invalid.text
    assert "<script" not in invalid.text.lower()

    crafted_result = {
        "answer": {
            "status": "ANSWERED",
            "answer_text": xss,
            "abstention_reason": None,
            "model": {"model_id": xss},
            "usage": {"usd_cost": "0.00"},
            "disclosure": {"limitations": [xss]},
            "claims": [
                {
                    "claim_id": "C1",
                    "claim_type": "METRIC_VALUE",
                    "claim_text": xss,
                    "metric_key": "report.customer_charge_usd",
                    "metric_value": xss,
                    "metric_unit": "USD",
                    "source_tool": "get_metric",
                    "citation_ids": ["S1"],
                }
            ],
            "citations": [
                {
                    "citation_id": "S1",
                    "report_version_id": xss,
                    "source_manifest_sha256": SHA_A,
                    "scope": xss,
                    "origin": xss,
                    "pointer_status": xss,
                }
            ],
        },
        "trace": {"node_path": [xss], "tool_calls": []},
        "cache_hit": False,
    }
    html = render_investigate_page(
        tenant_id=TENANT_A,
        result=crafted_result,
        ai_enabled=False,
        context={"report_version_id": xss},
    )
    assert xss not in html
    assert "&lt;script&gt;" in html

    crafted_draft = {
        "incident_id": xss,
        "draft_only": True,
        "non_billing_label": "UNPUBLISHED_NON_BILLING_EVIDENCE",
        "published_eligible": False,
        "not_primary_evidence": True,
        "timeline": [{"event": xss, "at": xss, "summary": xss}],
        "root_cause_hypotheses": [{"hypothesis_id": "H1", "status": "HYPOTHESIS", "text": xss}],
        "impact_scope": {"scope": xss, "origin": xss, "affected_business_keys": [xss]},
        "unknowns_and_limitations": [xss],
        "sources_and_evidence": [{"source_kind": xss, "source_ref": xss}],
        "trace_export": {"node_path": [xss], "tool_calls": []},
    }
    draft_html = render_incident_draft_page(draft=crafted_draft)
    assert xss not in draft_html
    assert "&lt;script&gt;" in draft_html


def test_tenant_overrides_cross_tenant_and_invalid_inputs_are_rejected() -> None:
    app = _build_app()
    for path in (
        "/atlas/ui/investigate?tenant_id=tenant-synthetic-a",
        "/atlas/ui/investigate?TENANT_ID=tenant-synthetic-a",
        "/atlas/ui/incidents/inc-2026-12-001/draft?tenant_id=tenant-synthetic-a",
    ):
        response = _call(app, "GET", path, headers=AUTH_A)
        assert response.status_code == 400, path
    header_override = _call(
        app,
        "GET",
        "/atlas/ui/investigate",
        headers={**AUTH_A, "X-Tenant-ID": TENANT_A},
    )
    assert header_override.status_code == 400

    for path in (
        "/atlas/ui/reports/ver-2026-11-002",
        "/atlas/ui/reports/ver-2026-11-002/trace",
        "/atlas/ui/incidents/inc-2026-12-001",
        "/atlas/ui/incidents/inc-2026-12-001/draft",
    ):
        response = _call(app, "GET", path, headers=AUTH_B)
        assert response.status_code == 404, path

    invalid_paths = [
        "/atlas/ui/investigate?question=" + "x" * 1001,
        "/atlas/ui/investigate?question=a%0Ab",
        "/atlas/ui/investigate?question=a&question=b",
        "/atlas/ui/investigate?question=spend&report_version_id=a..b",
        "/atlas/ui/investigate?question=spend&metric_key=bad..key",
        (
            "/atlas/ui/investigate?question=spend&report_version_id=ver-2026-11-002"
            "&report_version_id=ver-2026-11-001"
        ),
        "/atlas/ui/incidents/inc-2026-12-001/draft?question=" + "x" * 1001,
    ]
    for path in invalid_paths:
        response = _call(app, "GET", path, headers=AUTH_A)
        assert response.status_code == 400, path


def test_investigate_and_draft_routes_are_rate_limited_with_retry_after() -> None:
    store = build_a2_store()
    analyst = _analyst(store)
    app = create_atlas_app(
        client_factory=lambda scope: FixtureVerificationClient(scope, store),
        auth_config=make_auth_config(tokens={TOKEN_A: TENANT_A}),
        analyst=analyst,
        rate_limit_requests=1,
        rate_limit_window_seconds=60.0,
        clock=lambda: 100.0,
    )
    first = _call(app, "GET", "/atlas/ui/investigate", headers=AUTH_A)
    assert first.status_code == 200
    second = _call(app, "GET", "/atlas/ui/investigate", headers=AUTH_A)
    assert second.status_code == 429
    assert second.headers.get("retry-after")
    assert second.headers.get("content-security-policy") == ATLAS_CSP_HEADER


def test_secret_sentinel_never_appears_in_pages_traces_or_telemetry() -> None:
    store = build_a2_store()
    telemetry = ToolMetricsCollector()
    app = create_atlas_app(
        client_factory=lambda scope: FixtureVerificationClient(scope, store),
        auth_config=make_auth_config(tokens={TOKEN_A: TENANT_A}),
        telemetry=telemetry,
        analyst=_analyst(store),
    )
    question = quote(f"Explain {SECRET_SENTINEL} for this report", safe="")
    for path in (
        (
            f"/atlas/ui/investigate?question={question}&report_version_id=ver-2026-11-002"
            "&metric_key=report.customer_charge_usd"
        ),
        "/atlas/ui/investigate",
        "/atlas/ui",
    ):
        response = _call(app, "GET", path, headers=AUTH_A)
        assert SECRET_SENTINEL not in response.text, path
    telemetry_response = _call(app, "GET", "/atlas/v1/telemetry", headers=AUTH_A)
    assert SECRET_SENTINEL not in telemetry_response.text
    assert SECRET_SENTINEL not in json.dumps(telemetry.snapshot())
    walkthrough = run_unified_e2e_walkthrough()
    assert SECRET_SENTINEL not in json.dumps(walkthrough)


# --- WAVE-16 FIX1 failing-first regression tests (M1-M3, m1-m9) -----------------

ROOT = Path(__file__).resolve().parents[2]
AUTH_MP004 = {"Authorization": f"Bearer {MP004_CAPSTONE_TOKEN}"}
MP004_SPEND_QUESTION = "What is the confirmed provider spend for this declared report scope?"
MP004_INCIDENT_QUESTION = "Summarize the approved incident for the declared scope."
MP004_TIMEOUT_QUESTION = "What is the confirmed provider spend for the unlinked timeout scope?"
TIMEOUT_NO_EVIDENCE_TEXT = (
    "Atlas abstains because the approved incident summary reports an undetermined provider "
    "outcome (no attributable provider generation); no financial state is inferred."
)


def _capstone_app() -> Any:
    auth = AtlasAuthConfig()
    auth.register_token(MP004_CAPSTONE_TOKEN, tenant_id=MP004_CAPSTONE_TENANT)
    factory = lambda scope: _CapstoneFixtureClient(scope)
    registry = AtlasToolRegistry(factory, mart=AtlasKpiMart(), telemetry=ToolMetricsCollector())
    analyst = IncidentAnalyst(
        tool_registry=registry,
        allowlist=load_pinned_allowlist(),
        cache=VersionedAnswerCache(max_entries=32),
        ai_enabled=False,
        clock=lambda: 10.0,
    )
    return create_atlas_app(
        client_factory=factory,
        auth_config=auth,
        mart=AtlasKpiMart(),
        telemetry=ToolMetricsCollector(),
        analyst=analyst,
    )


def _minimal_incident_draft(value: str) -> dict[str, Any]:
    return {
        "schema_version": "atlas_incident_draft.v1",
        "draft_only": True,
        "non_billing_label": "UNPUBLISHED_NON_BILLING_EVIDENCE",
        "published_eligible": False,
        "not_primary_evidence": True,
        "tenant_id": MP004_CAPSTONE_TENANT,
        "timeline": [],
        "sources_and_evidence": [],
        "root_cause_hypotheses": [
            {
                "hypothesis_id": "H1",
                "status": "HYPOTHESIS",
                "text": "Root cause remains unconfirmed.",
            }
        ],
        "impact_scope": {
            "scope": "MP004-TIMEOUT",
            "billing_period_id": "2026-11-01_UTC",
            "origin": "SYNTHETIC",
            "source_manifest_sha256": None,
            "affected_business_keys": [],
            "known_tool_values": [{"value": value}],
            "published_eligible": False,
            "non_billing_label": "UNPUBLISHED_NON_BILLING_EVIDENCE",
        },
        "unknowns_and_limitations": [],
        "trace_export": {},
    }


def _crafted_investigate_result(
    *,
    origin: str | None = "SANDBOX",
    usd_cost: str = "0.00",
    report_version_id: str | None = "ver-crafted-001",
    source_kind: str = "PUBLISHED_REPORT",
    incident_id: str | None = None,
    pointer_status: str = "CURRENT",
) -> dict[str, Any]:
    citation: dict[str, Any] = {
        "citation_id": "S1",
        "source_kind": source_kind,
        "report_version_id": report_version_id,
        "source_manifest_sha256": SHA_A,
        "scope": "synthetic-scope",
        "origin": origin,
        "pointer_status": pointer_status,
    }
    if incident_id is not None:
        citation["incident_id"] = incident_id
    return {
        "answer": {
            "status": "ANSWERED",
            "answer_text": "Grounded synthetic answer.",
            "abstention_reason": None,
            "model": {"model_id": "z-ai/glm-5.3:free"},
            "usage": {"usd_cost": usd_cost},
            "disclosure": {"limitations": []},
            "claims": [
                {
                    "claim_id": "C1",
                    "claim_type": "METRIC_VALUE",
                    "claim_text": "The requested metric is 0.05 USD.",
                    "metric_key": "report.customer_charge_usd",
                    "metric_value": "0.05",
                    "metric_unit": "USD",
                    "source_tool": "get_metric",
                    "citation_ids": ["S1"],
                    "numeric_tokens": ["0.05"],
                }
            ],
            "citations": [citation],
        },
        "trace": {"node_path": [], "tool_calls": []},
        "cache_hit": False,
    }


def test_m1_timeout_incident_draft_ui_and_api_return_200_non_billing() -> None:
    app = _capstone_app()
    question = quote(MP004_INCIDENT_QUESTION, safe="")
    ui = _call(
        app,
        "GET",
        f"/atlas/ui/incidents/{MP004_INCIDENT_TIMEOUT}/draft?question={question}",
        headers=AUTH_MP004,
    )
    api = _call(
        app,
        "GET",
        f"/atlas/v1/incidents/{MP004_INCIDENT_TIMEOUT}/draft?question={question}",
        headers=AUTH_MP004,
    )
    assert ui.status_code == 200
    assert api.status_code == 200
    for response in (ui, api):
        assert response.headers.get("content-security-policy") == ATLAS_CSP_HEADER
        assert response.headers.get("x-content-type-options") == "nosniff"
        assert response.headers.get("x-frame-options") == "DENY"
        assert response.headers.get("referrer-policy") == "no-referrer"
        assert response.headers.get("cache-control") == "no-store"
    for marker in (
        "UNPUBLISHED_NON_BILLING_EVIDENCE",
        "draft_only=true",
        "published_eligible=false",
        "UNKNOWN_PROVIDER_OUTCOME",
    ):
        assert marker in ui.text, marker
    assert "VERIFIED" not in ui.text.upper()
    payload = api.json()
    assert payload["draft_only"] is True
    assert payload["published_eligible"] is False
    assert payload["non_billing_label"] == "UNPUBLISHED_NON_BILLING_EVIDENCE"
    dumped = json.dumps(payload)
    assert "UNKNOWN_PROVIDER_OUTCOME" in dumped
    assert "VERIFIED" not in dumped.upper()


def test_m1_validate_incident_draft_identifiers_and_negative_controls() -> None:
    assert (
        validate_incident_draft(
            _minimal_incident_draft("mp004-timeout-att-1"),
            expected_tenant_id=MP004_CAPSTONE_TENANT,
            allowed_numeric_values={"mp004-timeout-att-1"},
        )
        == []
    )
    assert (
        validate_incident_draft(
            _minimal_incident_draft("0.10"),
            expected_tenant_id=MP004_CAPSTONE_TENANT,
            allowed_numeric_values={"0.10"},
        )
        == []
    )
    for bad_value, allowed in (
        ("999.99", {"0.05"}),
        ("0.10million", {"0.10"}),
        ("0.10 extra", {"0.10"}),
        ("mp004-timeout-att-999", {"mp004-timeout-att-1"}),
    ):
        violations = validate_incident_draft(
            _minimal_incident_draft(bad_value),
            expected_tenant_id=MP004_CAPSTONE_TENANT,
            allowed_numeric_values=allowed,
        )
        assert violations, bad_value
    narrative = _minimal_incident_draft("0.05")
    narrative["unknowns_and_limitations"] = ["The total is 99.00 USD."]
    assert validate_incident_draft(
        narrative,
        expected_tenant_id=MP004_CAPSTONE_TENANT,
        allowed_numeric_values={"0.05"},
    )


def test_m2_trace_sha256_deterministic_and_all_documented_locations_match_live() -> None:
    first = run_unified_e2e_walkthrough()
    second = run_unified_e2e_walkthrough()
    digest = first["trace_sha256"]
    assert re.fullmatch(r"[0-9a-f]{64}", digest)
    assert first["trace_sha256"] == second["trace_sha256"]
    expected_paths = [
        ROOT / "docs" / "atlas" / "A5_1_UNIFIED_READ_ONLY_UX.md",
        ROOT / "docs" / "gates" / "AG5" / "A5.1_receipt.md",
        ROOT / "docs" / "gates" / "AG5" / "AG5_GATE_RECEIPT.md",
    ]
    project_status = ROOT / "docs" / "ops" / "PROJECT_STATUS.md"
    if project_status.is_file():
        expected_paths.append(project_status)
    for path in expected_paths:
        assert digest in path.read_text(encoding="utf-8"), path
    external_report = ROOT.parent / ".meterproof" / "reports" / "WAVE-16_FIX1_EXECUTION_REPORT.md"
    if external_report.is_file():
        assert digest in external_report.read_text(encoding="utf-8")


def test_m3_release_notes_cost_ledger_includes_cloud_session_1_vm_cost() -> None:
    text = (ROOT / "docs" / "release" / "ATLAS_V1_RELEASE_NOTES.md").read_text(encoding="utf-8")
    assert "0.21" in text
    assert "0.00000099" in text
    assert "USD 0" in text
    assert "CLOUD_SESSION_1_WALKTHROUGH.md" in text


def test_m1_policy_controls_unicode_hyphens_nbsp_and_homoglyph_limitation() -> None:
    assert strip_policy_invisible_chars("confirm\x00refund") == "confirm refund"
    assert strip_policy_invisible_chars("confirm\u0085refund") == "confirm refund"
    assert "refund" in forbidden_financial_conclusion_hits("confirm\x00refund")
    assert "refund" in forbidden_financial_conclusion_hits("confirm\u0085refund")
    for text in (
        "over\u2010charge",
        "over\u2011charge",
        "over\u2012charge",
        "over\u2013charge",
        "over\u2014charge",
        "over\u2212charge",
        "over_charge",
        "over.charge",
    ):
        assert "overcharged" in forbidden_financial_conclusion_hits(text), repr(text)
    for text in ("over\r\nbill", "over billed", "over\tbilled", "over\u00a0billed"):
        assert "overbilled" in forbidden_financial_conclusion_hits(text), repr(text)
    assert "refund" in forbidden_financial_conclusion_hits("re\u00adfund")
    assert "overcharged" in forbidden_financial_conclusion_hits("o\u200bvercharge")
    assert "tax_claim" in forbidden_financial_conclusion_hits("t\u00adax")
    assert unit_token_violations(
        "The total is 0.05\u00a0million USD.", location="answer_text", trusted_units={"USD"}
    )
    for benign in ("overall charge", "coverage", "recovery", "overage"):
        assert forbidden_financial_conclusion_hits(benign) == [], benign
    doc = (ROOT / "docs" / "atlas" / "A5_1_UNIFIED_READ_ONLY_UX.md").read_text(encoding="utf-8")
    assert "homoglyph" in doc.lower() or "Cyrillic" in doc


def test_m2_investigate_origin_is_derived_not_hardcoded() -> None:
    context_html = render_investigate_page(
        tenant_id=TENANT_A,
        result=None,
        ai_enabled=False,
        context={"origin": "SANDBOX", "scope": "synthetic-scope"},
    )
    assert "SANDBOX" in context_html
    assert "SYNTHETIC" not in context_html
    citation_html = render_investigate_page(
        tenant_id=TENANT_A,
        result=_crafted_investigate_result(origin="SANDBOX"),
        ai_enabled=False,
        context={},
    )
    assert "SANDBOX" in citation_html
    assert "SYNTHETIC" not in citation_html
    unknown_html = render_investigate_page(
        tenant_id=TENANT_A, result=None, ai_enabled=False, context={}
    )
    assert "UNKNOWN" in unknown_html


def test_m3_approved_incident_investigation_has_no_spurious_stale_warning() -> None:
    app = _capstone_app()
    question = quote(MP004_INCIDENT_QUESTION, safe="")
    incident = _call(
        app,
        "GET",
        f"/atlas/ui/investigate?question={question}&incident_id={MP004_INCIDENT_SQL_MUTANT}",
        headers=AUTH_MP004,
    )
    assert incident.status_code == 200
    assert "claim-1" in incident.text
    assert "STALE VERSION WARNING" not in incident.text
    stale = _call(
        app,
        "GET",
        "/atlas/ui/investigate?question="
        + quote(MP004_SPEND_QUESTION, safe="")
        + f"&report_version_id={MP004_REPORT_V0}"
        + "&metric_key=report.known_provider_spend_usd",
        headers=AUTH_MP004,
    )
    assert stale.status_code == 200
    assert "STALE VERSION WARNING" in stale.text


def test_m4_incident_claim_does_not_inherit_context_report_version_links() -> None:
    app = _capstone_app()
    question = quote(MP004_INCIDENT_QUESTION, safe="")
    response = _call(
        app,
        "GET",
        f"/atlas/ui/investigate?question={question}&incident_id={MP004_INCIDENT_SQL_MUTANT}"
        f"&report_version_id={MP004_REPORT_V0}",
        headers=AUTH_MP004,
    )
    assert response.status_code == 200
    assert "claim-1" in response.text
    assert f"/atlas/ui/reports/{MP004_REPORT_V0}" not in response.text


def test_m5_strict_query_parameter_validation_ui_and_api() -> None:
    app = _build_app()
    bad_paths = [
        "/atlas/v1/analyst/answer?question=hello&q=world",
        "/atlas/ui/investigate?question=hello&q=world",
        "/atlas/v1/analyst/answer?question=spend%00here",
        "/atlas/ui/investigate?question=spend%00here",
        "/atlas/v1/analyst/answer?question=spend%0Dhere",
        "/atlas/ui/investigate?question=spend%0Dhere",
        "/atlas/v1/analyst/answer?q=spend%00here",
        "/atlas/ui/investigate?q=spend%00here",
        "/atlas/v1/incidents/inc-2026-12-001/draft?question=a%00b",
        "/atlas/ui/incidents/inc-2026-12-001/draft?question=a%00b",
        "/atlas/v1/incidents/inc-2026-12-001/draft?question=a%0Ab",
        "/atlas/ui/incidents/inc-2026-12-001/draft?question=a%0Ab",
        "/atlas/v1/incidents/inc-2026-12-001/draft?question=%20%20",
        "/atlas/ui/incidents/inc-2026-12-001/draft?question=%20%20",
        "/atlas/v1/incidents/inc-2026-12-001/draft?question=a&question=b",
        "/atlas/ui/incidents/inc-2026-12-001/draft?question=a&question=b",
        (
            "/atlas/v1/analyst/answer?question=hello&report_version_id=ver-2026-11-002"
            "&report_version_id=ver-2026-11-001"
        ),
        (
            "/atlas/ui/investigate?question=hello&report_version_id=ver-2026-11-002"
            "&report_version_id=ver-2026-11-001"
        ),
        (
            "/atlas/v1/analyst/answer?question=hello&metric_key=report.customer_charge_usd"
            "&metric_key=report.known_provider_spend_usd"
        ),
        (
            "/atlas/ui/investigate?question=hello&metric_key=report.customer_charge_usd"
            "&metric_key=report.known_provider_spend_usd"
        ),
        (
            "/atlas/v1/analyst/answer?question=hello&incident_id=inc-2026-12-001"
            "&incident_id=inc-2026-12-002"
        ),
        (
            "/atlas/ui/investigate?question=hello&incident_id=inc-2026-12-001"
            "&incident_id=inc-2026-12-002"
        ),
        "/atlas/v1/compare?left=ver-2026-11-001&left=ver-2026-11-002&right=ver-2026-11-002",
        "/atlas/ui/compare?left=ver-2026-11-001&left=ver-2026-11-002&right=ver-2026-11-002",
        "/atlas/v1/compare?left=ver-2026-11-001&right=ver-2026-11-002&right=ver-2026-11-001",
        "/atlas/ui/compare?left=ver-2026-11-001&right=ver-2026-11-002&right=ver-2026-11-001",
    ]
    for path in bad_paths:
        response = _call(app, "GET", path, headers=AUTH_A)
        assert response.status_code == 400, path


def test_m6_core_read_path_reference_and_deeplink_separator_clean() -> None:
    report_html = render_investigate_page(
        tenant_id=TENANT_A,
        result=_crafted_investigate_result(report_version_id="ver-crafted-001"),
        ai_enabled=False,
    )
    assert 'href="/v1/reports/' not in report_html
    assert "<code>/v1/reports/ver-crafted-001</code>" in report_html
    assert "(upstream Core read-only)" in report_html
    assert "—<a href" not in report_html
    assert "</a>—" not in report_html
    incident_html = render_investigate_page(
        tenant_id=TENANT_A,
        result=_crafted_investigate_result(
            source_kind="APPROVED_INCIDENT",
            report_version_id=None,
            incident_id="inc-crafted-001",
            pointer_status="UNKNOWN",
        ),
        ai_enabled=False,
    )
    assert "—<a href" not in incident_html
    assert "/atlas/ui/incidents/inc-crafted-001" in incident_html


def test_m7_e2e_verifies_metric_fragment_anchor_and_manifest_label() -> None:
    walkthrough = run_unified_e2e_walkthrough()
    by_id = {step["step_id"]: step for step in walkthrough["steps"]}
    mart_step = by_id["follow-ai-deeplink-mart"]
    assert any(
        'anchor_id_present=id="metric-report-known-provider-spend-usd"' in assertion
        for assertion in mart_step["verified_assertions"]
    ), mart_step["verified_assertions"]
    dataset = build_mp004_capstone_dataset()
    timeout = dataset["incidents"][MP004_INCIDENT_TIMEOUT]
    assert timeout["redacted_references"] == ["MANIFEST:sha256:d55a6fdc0014"]


def test_m8_usage_usd_cost_is_redacted_in_investigate_html() -> None:
    sentinel = "sk-or-v1-SECRET1234567890123456"
    html = render_investigate_page(
        tenant_id=TENANT_A,
        result=_crafted_investigate_result(usd_cost=sentinel),
        ai_enabled=False,
    )
    assert sentinel not in html
    assert "[REDACTED]" in html


def test_m9_timeout_undetermined_maps_to_no_evidence_and_docs_enum_constraint() -> None:
    app = _capstone_app()
    response = _call(
        app,
        "GET",
        "/atlas/v1/analyst/answer?question="
        + quote(MP004_TIMEOUT_QUESTION, safe="")
        + f"&incident_id={MP004_INCIDENT_TIMEOUT}",
        headers=AUTH_MP004,
    )
    assert response.status_code == 200
    answer = response.json()["answer"]
    assert answer["status"] == "ABSTAINED"
    assert answer["abstention_reason"] == "NO_EVIDENCE"
    assert answer["answer_text"] == TIMEOUT_NO_EVIDENCE_TEXT
    ui = _call(
        app,
        "GET",
        "/atlas/ui/investigate?question="
        + quote(MP004_TIMEOUT_QUESTION, safe="")
        + f"&incident_id={MP004_INCIDENT_TIMEOUT}",
        headers=AUTH_MP004,
    )
    assert ui.status_code == 200
    assert "abstention_reason=NO_EVIDENCE" in ui.text
    assert "abstention_reason=NOT_COMPARABLE" not in ui.text
    for doc_name in (
        "A5_1_UNIFIED_READ_ONLY_UX.md",
        "A5_2_MP004_CAPSTONE_DEMO_AND_EVIDENCE_INDEX.md",
    ):
        doc = (ROOT / "docs" / "atlas" / doc_name).read_text(encoding="utf-8")
        assert "abstention_reason" in doc
        assert "NO_EVIDENCE" in doc
        assert "UNDETERMINED" in doc
