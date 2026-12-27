"""A3.3 failing-first tests for the read-only non-billing incident draft."""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
from typing import Any

import httpx
import pytest

from products.atlas.analyst_graph import IncidentAnalyst
from products.atlas.auth import AuthScope
from products.atlas.incident_draft import (
    IncidentDraftError,
    build_incident_draft,
    validate_incident_draft,
)
from products.atlas.mart import AtlasKpiMart, project_incident_non_billing
from products.atlas.openrouter import load_pinned_allowlist
from products.atlas.tools import AtlasToolRegistry
from tests.atlas.support import (
    ORIGIN,
    TENANT_A,
    TENANT_B,
    FixtureVerificationClient,
    build_incident,
)

TOKEN_A = "tok-tenant-a"
SCOPE_A = AuthScope(tenant_id=TENANT_A, bearer_token=TOKEN_A)


def _incident_projection() -> dict[str, Any]:
    return project_incident_non_billing(
        build_incident(incident_id="inc-2026-12-001"), tenant_id=TENANT_A
    )


def _valid_draft() -> dict[str, Any]:
    return build_incident_draft(
        _incident_projection(),
        tenant_id=TENANT_A,
        trace_export={
            "trace_id": "trace-inc-1",
            "node_path": ["plan", "scope_check", "read_tools"],
            "usd_cost": "0.00",
            "cache_hit": False,
            "validation_status": "VALID",
        },
        generated_at="2026-12-25T00:00:00Z",
    )


def _allowed_values(draft: dict[str, Any]) -> set[str]:
    return {
        str(entry["value"])
        for entry in draft["impact_scope"]["known_tool_values"]
        if isinstance(entry, dict) and "value" in entry
    }


def test_incident_draft_is_non_billing_read_only_and_verifier_accepts_valid_draft() -> None:
    draft = _valid_draft()
    assert draft["schema_version"] == "atlas_incident_draft.v1"
    assert draft["draft_only"] is True
    assert draft["published_eligible"] is False
    assert draft["not_primary_evidence"] is True
    assert draft["non_billing_label"] == "UNPUBLISHED_NON_BILLING_EVIDENCE"
    assert draft["tenant_id"] == TENANT_A
    assert draft["incident_id"] == "inc-2026-12-001"
    assert draft["timeline"]
    assert draft["sources_and_evidence"]
    assert draft["root_cause_hypotheses"]
    assert all(
        hypothesis["status"] == "HYPOTHESIS" for hypothesis in draft["root_cause_hypotheses"]
    )
    assert draft["impact_scope"]["scope"] == "synthetic-incident-scope"
    assert draft["impact_scope"]["billing_period_id"] == "2026-11-01_UTC"
    assert draft["impact_scope"]["affected_business_keys"] == [
        "known_provider_spend_usd",
        "customer_charge_usd",
    ]
    known_values = draft["impact_scope"]["known_tool_values"]
    assert known_values
    assert {entry["value"] for entry in known_values} == {"0.05", "0.06"}
    assert draft["unknowns_and_limitations"]
    assert draft["trace_export"]["usd_cost"] == "0.00"
    assert "VERIFIED" not in json.dumps(draft).upper()
    assert "UNPUBLISHED_NON_BILLING_EVIDENCE" in json.dumps(draft)
    assert (
        validate_incident_draft(
            draft,
            expected_tenant_id=TENANT_A,
            allowed_numeric_values=_allowed_values(draft),
        )
        == []
    )

    with pytest.raises(IncidentDraftError):
        build_incident_draft(_incident_projection(), tenant_id=TENANT_B)


def test_incident_draft_redacts_secrets_and_omits_raw_payload_fields() -> None:
    incident = build_incident(incident_id="inc-secret-001")
    incident["summary_note"] = (
        "Synthetic note Bearer tok-secret-draft-123456 sk-or-v1-DRAFTSECRET123456"
    )
    incident["redacted_references"] = [
        "PROVIDER:sha256:" + "d" * 16,
        "Authorization: Bearer tok-secret-ref-999999",
    ]
    projection = project_incident_non_billing(incident, tenant_id=TENANT_A)
    draft = build_incident_draft(
        projection,
        tenant_id=TENANT_A,
        trace_export={
            "trace_id": "trace-secret",
            "usd_cost": "0.00",
            "prompt": "raw prompt must never appear",
            "completion": "raw completion must never appear",
            "detail": "sk-or-v1-TRACESECRET123456",
        },
    )
    serialized = json.dumps(draft)
    for sentinel in (
        "tok-secret-draft-123456",
        "DRAFTSECRET123456",
        "tok-secret-ref-999999",
        "TRACESECRET123456",
        "raw prompt must never appear",
        "raw completion must never appear",
    ):
        assert sentinel not in serialized
    assert "prompt" not in draft["trace_export"]
    assert "completion" not in draft["trace_export"]
    assert (
        validate_incident_draft(
            draft,
            expected_tenant_id=TENANT_A,
            allowed_numeric_values=_allowed_values(draft),
        )
        == []
    )


def test_incident_draft_builder_rejects_foreign_or_unapproved_incident_payloads() -> None:
    bad = _incident_projection()
    bad["incident"]["published_eligible"] = True
    with pytest.raises(IncidentDraftError):
        build_incident_draft(bad, tenant_id=TENANT_A)

    missing_label = _incident_projection()
    missing_label["incident"].pop("non_billing_label", None)
    with pytest.raises(IncidentDraftError):
        build_incident_draft(missing_label, tenant_id=TENANT_A)

    tampered = _incident_projection()
    tampered["tenant_id"] = TENANT_B
    with pytest.raises(IncidentDraftError):
        build_incident_draft(tampered, tenant_id=TENANT_A)


def test_incident_draft_verifier_fails_closed_on_all_tampering_modes() -> None:
    draft = _valid_draft()
    allowed = _allowed_values(draft)

    mutations: list[tuple[str, Any]] = []

    def add(name: str, mutate: Any) -> None:
        mutated = copy.deepcopy(draft)
        mutate(mutated)
        mutations.append((name, mutated))

    add("published_eligible", lambda d: d.__setitem__("published_eligible", True))
    add(
        "nested_published_eligible",
        lambda d: d["sources_and_evidence"][0].__setitem__("published_eligible", True),
    )
    add("draft_only", lambda d: d.__setitem__("draft_only", False))
    add(
        "not_primary_evidence",
        lambda d: d.__setitem__("not_primary_evidence", False),
    )
    add("missing_non_billing_label", lambda d: d.pop("non_billing_label", None))
    add(
        "wrong_non_billing_label",
        lambda d: d.__setitem__("non_billing_label", "PUBLISHED_EVIDENCE"),
    )
    add(
        "verified_laundering",
        lambda d: d["root_cause_hypotheses"][0].__setitem__(
            "text", "The report is VERIFIED and the cause is proven."
        ),
    )
    add(
        "forbidden_financial_conclusion",
        lambda d: d["root_cause_hypotheses"][0].__setitem__(
            "text", "The customer was overcharged and owed a refund."
        ),
    )
    add(
        "ungrounded_narrative_number",
        lambda d: d["unknowns_and_limitations"].append(
            "A fabricated adjustment of 999.99 USD was applied."
        ),
    )
    add(
        "ungrounded_tool_value",
        lambda d: d["impact_scope"]["known_tool_values"][0].__setitem__("value", "9.99"),
    )
    add(
        "secret_leak",
        lambda d: d["unknowns_and_limitations"].append(
            "Leaked sk-or-v1-LEAKSECRET123456 and Bearer tok-leak-secret-123456"
        ),
    )
    add(
        "confirmed_hypothesis",
        lambda d: d["root_cause_hypotheses"][0].__setitem__("status", "CONFIRMED"),
    )
    add(
        "raw_prompt_field",
        lambda d: d["trace_export"].__setitem__("raw_prompt", "hidden"),
    )
    add("missing_schema_version", lambda d: d.pop("schema_version", None))

    for name, mutated in mutations:
        violations = validate_incident_draft(
            mutated,
            expected_tenant_id=TENANT_A,
            allowed_numeric_values=allowed,
        )
        assert violations, name

    wrong_tenant = validate_incident_draft(
        draft,
        expected_tenant_id=TENANT_B,
        allowed_numeric_values=allowed,
    )
    assert wrong_tenant
    assert (
        validate_incident_draft(
            draft,
            expected_tenant_id=TENANT_A,
            allowed_numeric_values=allowed,
        )
        == []
    )


def test_analyst_draft_incident_uses_real_tool_and_exports_sanitized_trace() -> None:
    store_calls = {"n": 0}

    def factory(scope: AuthScope) -> FixtureVerificationClient:
        store_calls["n"] += 1
        from tests.atlas.a2_support import build_a2_store

        return FixtureVerificationClient(scope, build_a2_store())

    registry = AtlasToolRegistry(factory, mart=AtlasKpiMart())
    analyst = IncidentAnalyst(
        tool_registry=registry,
        allowlist=load_pinned_allowlist(),
        ai_enabled=False,
        clock=lambda: 10.0,
    )
    result = analyst.draft_incident(
        "inc-2026-12-001", auth_scope=SCOPE_A, question="Summarize this incident."
    )
    draft = result["draft"]
    assert draft["schema_version"] == "atlas_incident_draft.v1"
    assert draft["incident_id"] == "inc-2026-12-001"
    assert draft["published_eligible"] is False
    assert draft["draft_only"] is True
    assert "VERIFIED" not in json.dumps(draft).upper()
    assert (
        allowed_known_values := {
            str(entry["value"]) for entry in draft["impact_scope"]["known_tool_values"]
        }
    )
    assert allowed_known_values == {"0.05", "0.06"}
    assert (
        validate_incident_draft(
            draft,
            expected_tenant_id=TENANT_A,
            allowed_numeric_values=allowed_known_values,
        )
        == []
    )
    trace = result["trace"]
    assert trace["usd_cost"] == "0.00"
    assert "Summarize this incident." not in json.dumps(trace)
    assert "trace_id" in trace
    assert "sha256" in json.dumps(trace).lower() or "answer" not in json.dumps(trace)
    assert hashlib.sha256(b"inc-2026-12-001").hexdigest() not in json.dumps(draft["trace_export"])
    assert ORIGIN == "SYNTHETIC"


def _asgi_call(app: Any, method: str, path: str, **kwargs: Any) -> httpx.Response:
    async def _send() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://incident.test"
        ) as client:
            return await client.request(method, path, **kwargs)

    return asyncio.run(_send())


def test_m4_draft_incident_distinguishes_not_found_from_upstream_errors() -> None:
    from fastapi import FastAPI

    from products.atlas.analyst_graph import IncidentNotFoundError, IncidentUpstreamError
    from products.atlas.app import create_atlas_app
    from products.atlas.telemetry import ToolMetricsCollector
    from products.atlas.tools import ToolResult
    from tests.atlas.a2_support import build_a2_store
    from tests.atlas.support import make_auth_config

    class StatusRegistry:
        allowed_tool_names = (
            "get_published_report",
            "get_metric",
            "get_evidence",
            "get_incident",
        )

        def __init__(self, status: str, error_code: str) -> None:
            self._status = status
            self._error_code = error_code

        def dispatch(self, tool_name: str, *, auth_scope: AuthScope, params: Any) -> ToolResult:
            assert tool_name == "get_incident"
            return ToolResult(
                tool_name=tool_name,
                status=self._status,
                error_code=self._error_code,
                data=None,
            )

    def build_app(registry: StatusRegistry) -> FastAPI:
        analyst = IncidentAnalyst(
            tool_registry=registry,
            allowlist=load_pinned_allowlist(),
            ai_enabled=False,
            clock=lambda: 10.0,
        )
        return create_atlas_app(
            client_factory=lambda scope: FixtureVerificationClient(scope, build_a2_store()),
            auth_config=make_auth_config(tokens={TOKEN_A: TENANT_A}),
            mart=AtlasKpiMart(),
            telemetry=ToolMetricsCollector(),
            analyst=analyst,
        )

    cases = [
        ("NO_EVIDENCE", "NO_EVIDENCE", 404, "incident_not_found", False),
        ("RATE_LIMITED", "UPSTREAM_RATE_LIMITED", 429, "upstream_rate_limited", True),
        ("TOOL_ERROR", "UPSTREAM_ERROR", 503, "read_storage_unavailable", True),
        ("TOOL_ERROR", "TIMEOUT", 503, "read_storage_unavailable", True),
        ("TOOL_ERROR", "UPSTREAM_PAYLOAD_ERROR", 502, "upstream_payload_error", True),
        ("CIRCUIT_OPEN", "CIRCUIT_OPEN", 503, "read_storage_unavailable", True),
    ]
    for status, error_code, http_status, code, is_upstream in cases:
        registry = StatusRegistry(status, error_code)
        analyst = IncidentAnalyst(
            tool_registry=registry,
            allowlist=load_pinned_allowlist(),
            ai_enabled=False,
            clock=lambda: 10.0,
        )
        if is_upstream:
            with pytest.raises(IncidentUpstreamError):
                analyst.draft_incident("inc-2026-12-001", auth_scope=SCOPE_A)
        else:
            with pytest.raises(IncidentNotFoundError):
                analyst.draft_incident("inc-2026-12-001", auth_scope=SCOPE_A)
        app = build_app(registry)
        response = _asgi_call(
            app,
            "GET",
            "/atlas/v1/incidents/inc-2026-12-001/draft",
            headers={"Authorization": f"Bearer {TOKEN_A}"},
        )
        assert response.status_code == http_status, (status, response.text)
        assert response.json() == {"detail": {"code": code}}, (status, response.text)


def test_m5_validate_incident_draft_requires_explicit_allowed_values() -> None:
    draft = _valid_draft()
    allowed = _allowed_values(draft)
    assert validate_incident_draft(draft, expected_tenant_id=TENANT_A) != []
    assert (
        validate_incident_draft(
            draft,
            expected_tenant_id=TENANT_A,
            allowed_numeric_values=allowed,
        )
        == []
    )
    tampered = copy.deepcopy(draft)
    tampered["impact_scope"]["known_tool_values"][0]["value"] = "7.77"
    assert validate_incident_draft(tampered, expected_tenant_id=TENANT_A) != []
    assert (
        validate_incident_draft(
            tampered,
            expected_tenant_id=TENANT_A,
            allowed_numeric_values=allowed,
        )
        != []
    )


def test_m5_validate_incident_draft_binds_trusted_scope_and_business_keys() -> None:
    draft = _valid_draft()
    allowed = _allowed_values(draft)
    trusted_scope = draft["impact_scope"]["scope"]
    trusted_keys = list(draft["impact_scope"]["affected_business_keys"])
    assert (
        validate_incident_draft(
            draft,
            expected_tenant_id=TENANT_A,
            allowed_numeric_values=allowed,
            trusted_scope=trusted_scope,
            trusted_business_keys=trusted_keys,
        )
        == []
    )
    bad_scope = copy.deepcopy(draft)
    bad_scope["impact_scope"]["scope"] = "scope_999.99"
    assert (
        validate_incident_draft(
            bad_scope,
            expected_tenant_id=TENANT_A,
            allowed_numeric_values=allowed,
            trusted_scope=trusted_scope,
        )
        != []
    )
    bad_keys = copy.deepcopy(draft)
    bad_keys["impact_scope"]["affected_business_keys"].append("delta_999.99")
    assert (
        validate_incident_draft(
            bad_keys,
            expected_tenant_id=TENANT_A,
            allowed_numeric_values=allowed,
            trusted_business_keys=trusted_keys,
        )
        != []
    )
