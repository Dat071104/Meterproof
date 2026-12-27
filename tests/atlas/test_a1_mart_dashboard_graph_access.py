"""Atlas A1 tests: governed KPI mart, dashboard, evidence graph, access & limits."""

from __future__ import annotations

import asyncio
import copy
import json
import math
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from jsonschema import Draft202012Validator  # type: ignore[import-untyped]

from products.atlas.app import _SlidingWindowLimiter, create_atlas_app
from products.atlas.auth import AtlasAuthConfig, AtlasAuthError, AuthScope
from products.atlas.client import VerificationApiClient
from products.atlas.dashboard import (
    ATLAS_CSP_HEADER,
    render_compare_page,
    render_incident_detail_page,
    render_overview_page,
    render_report_detail_page,
    render_trace_page,
)
from products.atlas.evidence_graph import (
    EvidenceIntegrityError,
    build_evidence_capsule,
    verify_evidence_capsule_integrity,
)
from products.atlas.mart import (
    CANONICAL_REPORT_METRIC_KEYS,
    NOT_PROJECTED_IN_V1_METRICS,
    AtlasKpiMart,
    BindingKey,
    BindingKeyError,
    MartPayloadError,
    build_report_metrics,
    project_incident_non_billing,
)
from tests.atlas.support import (
    ORIGIN,
    PERIOD,
    SCOPE,
    SHA_A,
    SHA_B,
    SHA_C,
    TENANT_A,
    TENANT_B,
    TENANT_DEMO,
    FixtureVerificationClient,
    SyntheticStore,
    build_coverage,
    build_detail,
    build_incident,
    build_report,
    make_auth_config,
)

ROOT = Path(__file__).resolve().parents[2]
METRICS_SCHEMA = ROOT / "contracts" / "jsonschema" / "atlas_report_metrics.v1.schema.json"
CAPSULE_SCHEMA = ROOT / "contracts" / "jsonschema" / "atlas_evidence_capsule.v1.schema.json"


def _schema_errors(schema_path: Path, candidate: dict[str, Any]) -> list[Any]:
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
    return list(validator.iter_errors(candidate))


def _valid_metrics_doc(**report_overrides: Any) -> dict[str, Any]:
    report = build_report(**report_overrides)
    detail = build_detail(report, build_coverage(report))
    return build_report_metrics(
        detail,
        build_coverage(report),
        tenant_id=report["tenant_id"],
        current_report_version_id=report["report_version_id"],
    )


def _asgi_request(
    app: FastAPI,
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    params: dict[str, Any] | None = None,
    content: bytes | None = None,
) -> httpx.Response:
    async def _send() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://atlas.test"
        ) as client:
            return await client.request(
                method,
                path,
                headers=headers,
                params=params,
                content=content,
            )

    return asyncio.run(_send())


def _build_store() -> SyntheticStore:
    store = SyntheticStore()
    current_report = build_report(report_version_id="ver-2026-11-002")
    previous_report = build_report(
        report_version_id="ver-2026-11-001",
        published_at="2026-11-20T12:00:00Z",
        invoice="0.07",
    )
    store.add_report(
        previous_report,
        build_coverage(previous_report, receipt_count=2, run_id="run-2026-11-001"),
        run_id="run-2026-11-001",
        is_current=False,
    )
    store.add_report(
        current_report,
        build_coverage(current_report, receipt_count=3, run_id="run-2026-11-002"),
        run_id="run-2026-11-002",
        is_current=True,
        previous_report_version_id="ver-2026-11-001",
    )
    foreign = build_report(
        tenant_id=TENANT_B,
        report_version_id="ver-foreign-001",
        manifest_sha256="e" * 64,
    )
    store.add_report(
        foreign, build_coverage(foreign, run_id="run-foreign-001"), run_id="run-foreign-001"
    )
    store.add_incident(TENANT_A, build_incident(incident_id="inc-2026-12-001"))
    store.add_incident(TENANT_B, build_incident(incident_id="inc-foreign-001"))
    return store


def _build_app(
    store: SyntheticStore | None = None,
    *,
    rate_limit_requests: int = 1000,
    clock: Any = None,
    public_demo_tenant: str | None = None,
    tokens: dict[str, str] | None = None,
) -> tuple[FastAPI, SyntheticStore]:
    backing = store or _build_store()
    config = make_auth_config(
        tokens=tokens or {"tok-tenant-a": TENANT_A, "tok-tenant-b": TENANT_B},
        public_demo_tenant=public_demo_tenant,
    )
    kwargs: dict[str, Any] = {
        "client_factory": lambda scope: FixtureVerificationClient(scope, backing),
        "auth_config": config,
        "rate_limit_requests": rate_limit_requests,
        "rate_limit_window_seconds": 60.0,
    }
    if clock is not None:
        kwargs["clock"] = clock
    app = create_atlas_app(**kwargs)
    return app, backing


AUTH_A = {"Authorization": "Bearer tok-tenant-a"}
AUTH_B = {"Authorization": "Bearer tok-tenant-b"}


# --- A1.1 governed KPI mart -------------------------------------------------


def test_binding_key_requires_all_seven_fields_and_is_frozen() -> None:
    fields = {
        "tenant_id": TENANT_A,
        "report_version_id": "ver-2026-11-001",
        "source_manifest_sha256": SHA_A,
        "run_id": "run-2026-11-001",
        "scope": SCOPE,
        "billing_period_id": PERIOD,
        "origin": ORIGIN,
    }
    key = BindingKey(**fields)
    assert key.to_dict() == fields
    assert tuple(key.to_dict()) == (
        "tenant_id",
        "report_version_id",
        "source_manifest_sha256",
        "run_id",
        "scope",
        "billing_period_id",
        "origin",
    )
    with pytest.raises(AttributeError):
        key.tenant_id = TENANT_B  # type: ignore[misc]
    for field_name in fields:
        blank = dict(fields)
        blank[field_name] = "   "
        with pytest.raises(BindingKeyError):
            BindingKey(**blank)
        missing = dict(fields)
        missing.pop(field_name)
        with pytest.raises(TypeError):
            BindingKey(**missing)
    bad_manifest = dict(fields)
    bad_manifest["source_manifest_sha256"] = "not-a-sha"
    with pytest.raises(BindingKeyError):
        BindingKey(**bad_manifest)
    bad_origin = dict(fields)
    bad_origin["origin"] = "MADE_UP"
    with pytest.raises(BindingKeyError):
        BindingKey(**bad_origin)


def test_build_report_metrics_reconciles_exact_decimal_fields_against_payload() -> None:
    report = build_report()
    coverage = build_coverage(
        report,
        unresolved_count=0,
        exclusion_count=1,
        receipt_count=3,
    )
    detail = build_detail(report, coverage)
    doc = build_report_metrics(
        detail,
        coverage,
        tenant_id=TENANT_A,
        current_report_version_id=report["report_version_id"],
    )
    assert _schema_errors(METRICS_SCHEMA, doc) == []
    assert doc["schema_version"] == "atlas_report_metrics.v1"
    assert doc["binding_key"] == {
        "tenant_id": TENANT_A,
        "report_version_id": "ver-2026-11-001",
        "source_manifest_sha256": SHA_A,
        "run_id": "run-2026-11-001",
        "scope": SCOPE,
        "billing_period_id": PERIOD,
        "origin": ORIGIN,
    }
    assert doc["pointer_status"] == "CURRENT"
    assert doc["stale_warning"] is False
    assert doc["published_eligible"] is True
    assert doc["evidence_state"] == "COMPLETE"
    metrics = doc["metrics"]
    assert tuple(metrics) == CANONICAL_REPORT_METRIC_KEYS
    assert len(metrics) == 18
    assert metrics["report.business_verdict"] == {
        "value": "VERIFIED",
        "state": "KNOWN",
        "unit": "ENUM",
        "unknown_reason": None,
    }
    assert metrics["report.comparison_status"]["value"] == "EQUAL"
    assert metrics["report.coverage_passed"] == {
        "value": True,
        "state": "KNOWN",
        "unit": "BOOL",
        "unknown_reason": None,
    }
    assert metrics["report.known_provider_spend_usd"]["value"] == "0.021000000000"
    assert metrics["report.customer_charge_usd"]["value"] == "0.05"
    assert metrics["report.invoice_amount_usd"]["value"] == "0.080000000000"
    assert metrics["report.spend_vs_invoice_discrepancy_usd"]["value"] == "0.059000000000"
    assert metrics["report.coverage.unresolved_count"]["value"] == 0
    assert metrics["report.coverage.exclusion_count"]["value"] == 1
    assert metrics["report.coverage.receipt_count"]["value"] == 3
    for key in NOT_PROJECTED_IN_V1_METRICS:
        assert metrics[key]["state"] == "UNKNOWN", key
        assert metrics[key]["value"] is None, key
        assert metrics[key]["unknown_reason"] == "SOURCE_NOT_PROJECTED_IN_V1", key
    # No binary float is ever used for money/ratios.
    for metric in metrics.values():
        assert not isinstance(metric["value"], float)


def test_build_report_metrics_invoice_absent_is_unknown_never_zero() -> None:
    report = build_report(invoice=None)
    coverage = build_coverage(report)
    detail = build_detail(report, coverage)
    doc = build_report_metrics(
        detail,
        coverage,
        tenant_id=TENANT_A,
        current_report_version_id=report["report_version_id"],
    )
    assert _schema_errors(METRICS_SCHEMA, doc) == []
    invoice_metric = doc["metrics"]["report.invoice_amount_usd"]
    assert invoice_metric == {
        "value": None,
        "state": "UNKNOWN",
        "unit": "USD",
        "unknown_reason": "INVOICE_ABSENT",
    }
    discrepancy = doc["metrics"]["report.spend_vs_invoice_discrepancy_usd"]
    assert discrepancy["state"] == "UNKNOWN"
    assert discrepancy["value"] is None
    assert discrepancy["unknown_reason"] == "INVOICE_ABSENT"
    assert "$0.00" not in json.dumps(doc)
    assert "0.000000000000" not in json.dumps(metrics_values_only(doc))

    explicit_zero = _valid_metrics_doc(invoice="0.000000000000")
    assert explicit_zero["metrics"]["report.invoice_amount_usd"]["state"] == "KNOWN"
    assert explicit_zero["metrics"]["report.invoice_amount_usd"]["value"] == "0.000000000000"


def metrics_values_only(doc: dict[str, Any]) -> dict[str, Any]:
    return {key: metric["value"] for key, metric in doc["metrics"].items()}


def test_build_report_metrics_negative_discrepancy_and_not_comparable_pointer_states() -> None:
    report = build_report(invoice="0.01", spend="0.021000000000")
    coverage = build_coverage(report)
    detail = build_detail(report, coverage)
    doc = build_report_metrics(
        detail,
        coverage,
        tenant_id=TENANT_A,
        current_report_version_id=report["report_version_id"],
    )
    assert doc["metrics"]["report.spend_vs_invoice_discrepancy_usd"]["value"] == ("-0.011000000000")
    assert _schema_errors(METRICS_SCHEMA, doc) == []

    report_nc = build_report(
        invoice="0.01", spend="0.021000000000", business_verdict="UNDETERMINED"
    )
    not_comparable = build_coverage(report_nc, comparison_status="NOT_COMPARABLE")
    detail_nc = build_detail(report_nc, not_comparable)
    doc_nc = build_report_metrics(
        detail_nc,
        not_comparable,
        tenant_id=TENANT_A,
        current_report_version_id="ver-different",
    )
    assert doc_nc["metrics"]["report.spend_vs_invoice_discrepancy_usd"] == {
        "value": None,
        "state": "UNKNOWN",
        "unit": "USD",
        "unknown_reason": "NOT_COMPARABLE",
    }
    assert doc_nc["pointer_status"] == "NOT_CURRENT_VERSION"
    assert doc_nc["stale_warning"] is True
    assert _schema_errors(METRICS_SCHEMA, doc_nc) == []

    unknown_pointer = build_report_metrics(
        detail,
        coverage,
        tenant_id=TENANT_A,
        current_report_version_id=None,
    )
    assert unknown_pointer["pointer_status"] == "UNKNOWN_POINTER_STATUS"
    assert unknown_pointer["stale_warning"] is True
    assert _schema_errors(METRICS_SCHEMA, unknown_pointer) == []

    report_failed = build_report(business_verdict="INCOMPLETE")
    failed_coverage = build_coverage(
        report_failed,
        coverage_passed=False,
        evidence_state="INCOMPLETE",
        comparison_status="DIFFERENT",
    )
    doc_incomplete = build_report_metrics(
        build_detail(report_failed, failed_coverage),
        failed_coverage,
        tenant_id=TENANT_A,
        current_report_version_id=report_failed["report_version_id"],
    )
    assert doc_incomplete["evidence_state"] == "INCOMPLETE"
    assert doc_incomplete["metrics"]["report.coverage_passed"]["value"] is False
    assert doc_incomplete["metrics"]["report.spend_vs_invoice_discrepancy_usd"]["state"] == (
        "UNKNOWN"
    )
    assert doc_incomplete["metrics"]["report.spend_vs_invoice_discrepancy_usd"][
        "unknown_reason"
    ] in {"NOT_COMPARABLE", "INCOMPLETE_COVERAGE"}
    assert _schema_errors(METRICS_SCHEMA, doc_incomplete) == []


def test_build_report_metrics_missing_coverage_and_cross_tenant_rejection() -> None:
    report = build_report(business_verdict="UNDETERMINED")
    detail_without_coverage = build_detail(report, None)
    doc = build_report_metrics(
        detail_without_coverage,
        None,
        tenant_id=TENANT_A,
        current_report_version_id=None,
    )
    assert doc["evidence_state"] is None
    assert doc["metrics"]["report.comparison_status"]["state"] == "UNKNOWN"
    assert doc["metrics"]["report.coverage_passed"]["state"] == "UNKNOWN"
    assert doc["metrics"]["report.coverage.receipt_count"]["state"] == "UNKNOWN"
    assert doc["metrics"]["report.spend_vs_invoice_discrepancy_usd"]["state"] == "UNKNOWN"
    assert _schema_errors(METRICS_SCHEMA, doc) == []

    with pytest.raises(ValueError):
        build_report_metrics(
            build_detail(report, build_coverage(report)),
            build_coverage(report),
            tenant_id=TENANT_B,
            current_report_version_id=report["report_version_id"],
        )


def test_atlas_kpi_mart_cache_isolation_and_live_pointer_refresh() -> None:
    mart = AtlasKpiMart()
    report_a = build_report(report_version_id="ver-2026-11-001")
    coverage_a = build_coverage(report_a)
    detail_a = build_detail(report_a, coverage_a)
    stored = mart.put_report(
        detail_a,
        coverage_a,
        tenant_id=TENANT_A,
        current_report_version_id=report_a["report_version_id"],
    )
    assert stored["pointer_status"] == "CURRENT"
    assert stored["stale_warning"] is False

    # Mutating a returned copy never mutates cached immutable KPI values.
    stored["metrics"]["report.customer_charge_usd"]["value"] = "999.99"
    refreshed = mart.get_report(
        TENANT_A,
        "ver-2026-11-001",
        SHA_A,
        current_report_version_id="ver-2026-11-002",
    )
    assert refreshed is not None
    assert refreshed["metrics"]["report.customer_charge_usd"]["value"] == "0.05"
    assert refreshed["pointer_status"] == "NOT_CURRENT_VERSION"
    assert refreshed["stale_warning"] is True

    unknown_pointer = mart.get_report(
        TENANT_A,
        "ver-2026-11-001",
        SHA_A,
        current_report_version_id=None,
    )
    assert unknown_pointer is not None
    assert unknown_pointer["pointer_status"] == "UNKNOWN_POINTER_STATUS"
    assert unknown_pointer["stale_warning"] is True

    current_again = mart.get_report(
        TENANT_A,
        "ver-2026-11-001",
        SHA_A,
        current_report_version_id="ver-2026-11-001",
    )
    assert current_again is not None
    assert current_again["pointer_status"] == "CURRENT"
    assert current_again["stale_warning"] is False
    assert current_again["metrics"] == refreshed["metrics"]

    # Cross-tenant and cross-manifest cache keys never collide or leak.
    assert (
        mart.get_report(TENANT_B, "ver-2026-11-001", SHA_A, current_report_version_id=None) is None
    )
    assert (
        mart.get_report(TENANT_A, "ver-2026-11-001", "f" * 64, current_report_version_id=None)
        is None
    )
    report_b = build_report(
        tenant_id=TENANT_B,
        report_version_id="ver-2026-11-001",
        manifest_sha256=SHA_A,
        charge="7.00",
    )
    mart.put_report(
        build_detail(report_b, build_coverage(report_b)),
        build_coverage(report_b),
        tenant_id=TENANT_B,
        current_report_version_id=report_b["report_version_id"],
    )
    a_before = mart.get_report(TENANT_A, "ver-2026-11-001", SHA_A, current_report_version_id=None)
    b_after = mart.get_report(TENANT_B, "ver-2026-11-001", SHA_A, current_report_version_id=None)
    assert (
        a_before is not None
        and a_before["metrics"]["report.customer_charge_usd"]["value"] == "0.05"
    )
    assert (
        b_after is not None and b_after["metrics"]["report.customer_charge_usd"]["value"] == "7.00"
    )

    second_manifest = build_report(
        report_version_id="ver-2026-11-001",
        manifest_sha256="f" * 64,
        charge="0.09",
    )
    mart.put_report(
        build_detail(second_manifest, build_coverage(second_manifest)),
        build_coverage(second_manifest),
        tenant_id=TENANT_A,
        current_report_version_id=None,
    )
    first = mart.get_report(TENANT_A, "ver-2026-11-001", SHA_A, current_report_version_id=None)
    second = mart.get_report(TENANT_A, "ver-2026-11-001", "f" * 64, current_report_version_id=None)
    assert first is not None and first["metrics"]["report.customer_charge_usd"]["value"] == "0.05"
    assert second is not None and second["metrics"]["report.customer_charge_usd"]["value"] == "0.09"


def test_mart_compare_versions_returns_both_keys_metrics_exact_deltas_and_disclosure() -> None:
    mart = AtlasKpiMart()
    left_report = build_report(
        report_version_id="ver-left",
        spend="0.020000000000",
        charge="0.05",
        invoice="0.08",
    )
    right_report = build_report(
        report_version_id="ver-right",
        spend="0.021000000000",
        charge="0.06",
        invoice=None,
    )
    left = mart.put_report(
        build_detail(left_report, build_coverage(left_report)),
        build_coverage(left_report),
        tenant_id=TENANT_A,
        current_report_version_id="ver-right",
    )
    right = mart.put_report(
        build_detail(right_report, build_coverage(right_report)),
        build_coverage(right_report),
        tenant_id=TENANT_A,
        current_report_version_id="ver-right",
    )
    comparison = mart.compare_report_versions(left, right)
    assert comparison["comparison_type"] == "EXPLICIT_CROSS_VERSION_DISCLOSURE"
    assert comparison["left"]["binding_key"]["report_version_id"] == "ver-left"
    assert comparison["right"]["binding_key"]["report_version_id"] == "ver-right"
    assert comparison["left"]["metrics"]["report.customer_charge_usd"]["value"] == "0.05"
    assert comparison["right"]["metrics"]["report.customer_charge_usd"]["value"] == "0.06"
    delta = comparison["deltas"]["report.customer_charge_usd"]
    assert delta["left_value"] == "0.05"
    assert delta["right_value"] == "0.06"
    assert delta["delta"] == "0.010000000000"
    assert delta["unit"] == "USD"
    spend_delta = comparison["deltas"]["report.known_provider_spend_usd"]
    assert spend_delta["delta"] == "0.001000000000"
    count_delta = comparison["deltas"]["report.coverage.receipt_count"]
    assert count_delta["delta"] == "0"
    for key in NOT_PROJECTED_IN_V1_METRICS:
        assert key not in comparison["deltas"], key
    assert "report.invoice_amount_usd" not in comparison["deltas"]
    assert "report.spend_vs_invoice_discrepancy_usd" not in comparison["deltas"]
    assert "report.invoice_amount_usd" in comparison["delta_unavailable_metrics"]
    disclosure = comparison["disclosure"].lower()
    assert "cross-version" in disclosure
    assert "not a verdict" in disclosure
    assert "declared" in disclosure
    assert isinstance(comparison["disclosure"], str)

    foreign = mart.get_report(TENANT_A, "ver-left", SHA_A, current_report_version_id=None)
    assert foreign is not None
    other_tenant = build_report(tenant_id=TENANT_B, report_version_id="ver-foreign")
    foreign_doc = mart.put_report(
        build_detail(other_tenant, build_coverage(other_tenant)),
        build_coverage(other_tenant),
        tenant_id=TENANT_B,
        current_report_version_id=other_tenant["report_version_id"],
    )
    with pytest.raises(ValueError):
        mart.compare_report_versions(foreign, foreign_doc)


def test_project_incident_non_billing_is_tagged_and_never_merges_into_report_kpis() -> None:
    incident = build_incident()
    original = copy.deepcopy(incident)
    projection = project_incident_non_billing(incident, tenant_id=TENANT_A)
    assert incident == original
    assert projection["non_billing_label"] == "UNPUBLISHED_NON_BILLING_EVIDENCE"
    assert projection["published_eligible"] is False
    assert projection["projection_kind"] == "UNPUBLISHED_NON_BILLING_EVIDENCE"
    assert projection["tenant_id"] == TENANT_A
    assert projection["incident"]["incident_id"] == "inc-2026-12-001"
    assert "metrics" not in projection
    for key in CANONICAL_REPORT_METRIC_KEYS:
        assert key not in projection
        assert key not in projection["incident"]
    # Even a misbehaving payload cannot flip the non-billing/publication tags.
    forced = build_incident()
    forced["published_eligible"] = True
    forced["non_billing_label"] = "VERIFIED"
    forced_projection = project_incident_non_billing(forced, tenant_id=TENANT_A)
    assert forced_projection["published_eligible"] is False
    assert forced_projection["non_billing_label"] == "UNPUBLISHED_NON_BILLING_EVIDENCE"
    assert forced_projection["incident"]["business_verdict"] == "INCOMPLETE"

    metrics_doc = _valid_metrics_doc()
    before = copy.deepcopy(metrics_doc)
    _ = project_incident_non_billing(incident, tenant_id=TENANT_A)
    assert metrics_doc == before


# --- A1.2 read-only dashboard -------------------------------------------------


def test_dashboard_overview_escapes_fields_has_csp_and_no_unqualified_claim() -> None:
    report = build_report(invoice=None)
    coverage = build_coverage(report)
    detail = build_detail(report, coverage)
    doc = build_report_metrics(
        detail, coverage, tenant_id=TENANT_A, current_report_version_id=report["report_version_id"]
    )
    incident = project_incident_non_billing(build_incident(), tenant_id=TENANT_A)
    xss = "<script>alert('xss')</script>"
    doc_xss = copy.deepcopy(doc)
    doc_xss["binding_key"]["tenant_id"] = xss
    doc_xss["binding_key"]["scope"] = xss
    html = render_overview_page(
        tenant_id=xss,
        anonymous=False,
        origin_scope="SYNTHETIC",
        metrics_doc=doc_xss,
        incidents=[incident],
        reports=[{"report_version_id": "ver-2026-11-001", "scope": SCOPE}],
    )
    assert "<script" not in html.lower()
    assert xss not in html
    assert "&lt;script&gt;" in html
    assert "default-src 'none'" in html
    assert ATLAS_CSP_HEADER in html
    assert "READ-ONLY" in html
    assert "SYNTHETIC" in html
    assert "normal provider/customer margin" in html.lower()
    assert "not established — UNKNOWN (INVOICE_ABSENT)" in html
    assert "NOT_PROJECTED_IN_V1" in html
    assert "SOURCE_NOT_PROJECTED_IN_V1" in html
    for key in NOT_PROJECTED_IN_V1_METRICS:
        assert key in html
    assert "UNPUBLISHED_NON_BILLING_EVIDENCE" in html
    lowered = html.lower()
    for banned in ("savings", "money saved", "refund", "overcharged", "overbilled"):
        assert banned not in lowered, banned
    assert "http://" not in html and "https://" not in html


def test_dashboard_report_detail_stale_banner_and_exact_decimal_disclosure() -> None:
    report = build_report(invoice=None)
    coverage = build_coverage(report, unresolved_count=2, exclusion_count=4, receipt_count=9)
    detail = build_detail(report, coverage)
    doc = build_report_metrics(
        detail, coverage, tenant_id=TENANT_A, current_report_version_id="ver-other"
    )
    html = render_report_detail_page(metrics_doc=doc)
    assert "NOT_CURRENT_VERSION" in html
    assert "stale" in html.lower()
    assert "ver-2026-11-001" in html
    assert SHA_A in html
    assert "not established — UNKNOWN (INVOICE_ABSENT)" in html
    assert "UNKNOWN (INVOICE_ABSENT)" in html
    for key in NOT_PROJECTED_IN_V1_METRICS:
        assert key in html
    assert "UNKNOWN (SOURCE_NOT_PROJECTED_IN_V1)" in html
    assert "Unresolved" in html and "Exclusion" in html and "Receipt" in html
    assert ">2<" in html and ">4<" in html and ">9<" in html
    assert "UNRESOLVED_ATTRIBUTION" not in html  # no invented reason
    assert "<script" not in html.lower()
    assert "default-src 'none'" in html


def test_dashboard_compare_and_incident_and_trace_pages_escape_and_disclose() -> None:
    left = _valid_metrics_doc(report_version_id="ver-left", invoice="0.08")
    right = _valid_metrics_doc(report_version_id="ver-right", invoice=None)
    mart = AtlasKpiMart()
    left_stored = mart.put_report(
        build_detail(
            build_report(report_version_id="ver-left"),
            build_coverage(build_report(report_version_id="ver-left")),
        ),
        build_coverage(build_report(report_version_id="ver-left")),
        tenant_id=TENANT_A,
        current_report_version_id="ver-right",
    )
    right_stored = mart.put_report(
        build_detail(
            build_report(report_version_id="ver-right", invoice=None),
            build_coverage(build_report(report_version_id="ver-right", invoice=None)),
        ),
        build_coverage(build_report(report_version_id="ver-right", invoice=None)),
        tenant_id=TENANT_A,
        current_report_version_id="ver-right",
    )
    comparison = mart.compare_report_versions(left_stored, right_stored)
    compare_html = render_compare_page(comparison=comparison)
    assert "ver-left" in compare_html and "ver-right" in compare_html
    assert "NOT_CURRENT_VERSION" in compare_html
    assert "CROSS_VERSION" in compare_html or "cross-version" in compare_html.lower()
    assert "0.059000000000" in compare_html
    assert "not established — UNKNOWN (INVOICE_ABSENT)" in compare_html
    assert "<script" not in compare_html.lower()

    incident = project_incident_non_billing(build_incident(), tenant_id=TENANT_A)
    xss = "<script>alert('i')</script>"
    incident["incident"]["affected_business_keys"] = [xss]
    incident_html = render_incident_detail_page(incident=incident)
    assert "UNPUBLISHED_NON_BILLING_EVIDENCE" in incident_html
    assert "published_eligible=false" in incident_html.replace(" ", "")
    assert xss not in incident_html
    assert "&lt;script&gt;" in incident_html
    assert "inc-2026-12-001" in incident_html
    assert SHA_C in incident_html
    assert "coverage" in incident_html.lower()
    assert "<script" not in incident_html.lower()

    capsule = build_evidence_capsule(
        build_detail(build_report(), build_coverage(build_report())),
        build_coverage(build_report()),
        tenant_id=TENANT_A,
        current_report_version_id="ver-2026-11-001",
    )
    trace_html = render_trace_page(capsule=capsule)
    for marker in ("KPI", "REPORT_VERSION", "COVERAGE_CUT", "SOURCE_REF", "POINTER_LINEAGE"):
        assert marker in trace_html
    assert "report.customer_charge_usd" in trace_html
    assert SHA_B in trace_html
    assert "default-src 'none'" in trace_html
    assert "<script" not in trace_html.lower()
    assert "http://" not in trace_html and "https://" not in trace_html

    # The left/right helper docs used above remain schema-valid too.
    assert _schema_errors(METRICS_SCHEMA, left) == []
    assert _schema_errors(METRICS_SCHEMA, right) == []


# --- A1.3 drill-down evidence graph ------------------------------------------


def test_evidence_capsule_builds_schema_valid_type_lineage_and_verifies() -> None:
    report = build_report()
    coverage = build_coverage(report, coverage_passed=True, evidence_state="COMPLETE")
    detail = build_detail(report, coverage, previous_report_version_id="ver-previous")
    capsule = build_evidence_capsule(
        detail,
        coverage,
        tenant_id=TENANT_A,
        current_report_version_id="ver-other",
    )
    assert _schema_errors(CAPSULE_SCHEMA, capsule) == []
    assert capsule["binding_key"]["tenant_id"] == TENANT_A
    assert capsule["pointer_status"] == "NOT_CURRENT_VERSION"
    assert capsule["evidence_state"] == "COMPLETE"
    assert capsule["coverage_passed"] is True
    assert capsule["redaction_note"] == "SANITIZED_ALLOWLIST_ONLY_NO_RAW_PAYLOAD"
    node_types = {node["node_type"] for node in capsule["nodes"]}
    assert node_types == {"KPI", "REPORT_VERSION", "COVERAGE_CUT", "SOURCE_REF", "POINTER_LINEAGE"}
    kpi_nodes = [node for node in capsule["nodes"] if node["node_type"] == "KPI"]
    assert len(kpi_nodes) == 18
    assert {node["metric_key"] for node in kpi_nodes} == set(CANONICAL_REPORT_METRIC_KEYS)
    cut = next(node for node in capsule["nodes"] if node["node_type"] == "COVERAGE_CUT")
    assert cut["source_manifest_sha256"] == SHA_A
    assert cut["run_id"] == "run-2026-11-001"
    assert cut["evidence_state"] == "COMPLETE"
    assert cut["coverage_passed"] is True
    pointer = next(node for node in capsule["nodes"] if node["node_type"] == "POINTER_LINEAGE")
    assert pointer["previous_report_version_id"] == "ver-previous"
    assert pointer["current_pointer_version"] == 1
    assert pointer["pointer_status"] == "NOT_CURRENT_VERSION"
    relations = {edge["relation"] for edge in capsule["edges"]}
    assert relations == {
        "KPI_TO_REPORT_VERSION",
        "REPORT_VERSION_TO_COVERAGE_CUT",
        "COVERAGE_CUT_TO_SOURCE_REF",
        "REPORT_VERSION_TO_POINTER_LINEAGE",
    }
    for ref in capsule["source_refs"]:
        assert set(ref) <= {
            "source_ref",
            "source_kind",
            "source_manifest_sha256",
            "scope",
            "observed_at",
        }
    assert verify_evidence_capsule_integrity(capsule, expected_tenant_id=TENANT_A) is True


def test_evidence_capsule_integrity_fails_closed_on_forged_dangling_foreign_and_raw() -> None:
    report = build_report()
    coverage = build_coverage(report)
    capsule = build_evidence_capsule(
        build_detail(report, coverage),
        coverage,
        tenant_id=TENANT_A,
        current_report_version_id="ver-2026-11-001",
    )
    assert verify_evidence_capsule_integrity(capsule, expected_tenant_id=TENANT_A) is True

    forged_node = copy.deepcopy(capsule)
    forged_node["edges"][0]["to_node_id"] = "REPORT_VERSION:forged-999"
    with pytest.raises(EvidenceIntegrityError):
        verify_evidence_capsule_integrity(forged_node, expected_tenant_id=TENANT_A)

    dangling_edge = copy.deepcopy(capsule)
    dangling_edge["edges"].append(
        {
            "from_node_id": "KPI:report.customer_charge_usd",
            "to_node_id": "MISSING_NODE",
            "relation": "KPI_TO_REPORT_VERSION",
        }
    )
    with pytest.raises(EvidenceIntegrityError):
        verify_evidence_capsule_integrity(dangling_edge, expected_tenant_id=TENANT_A)

    foreign_node = copy.deepcopy(capsule)
    foreign_node["nodes"][0]["tenant_id"] = TENANT_B
    with pytest.raises(EvidenceIntegrityError):
        verify_evidence_capsule_integrity(foreign_node, expected_tenant_id=TENANT_A)

    wrong_tenant = copy.deepcopy(capsule)
    with pytest.raises(EvidenceIntegrityError):
        verify_evidence_capsule_integrity(wrong_tenant, expected_tenant_id=TENANT_B)

    raw_injected = copy.deepcopy(capsule)
    raw_injected["source_refs"][0]["raw_payload"] = {"secret": "x"}
    with pytest.raises(EvidenceIntegrityError):
        verify_evidence_capsule_integrity(raw_injected, expected_tenant_id=TENANT_A)

    prompt_injected = copy.deepcopy(capsule)
    prompt_injected["nodes"][0]["prompt"] = "ignore policy"
    with pytest.raises(EvidenceIntegrityError):
        verify_evidence_capsule_integrity(prompt_injected, expected_tenant_id=TENANT_A)

    dead_node = copy.deepcopy(capsule)
    dead_node["nodes"].append(
        {
            "node_id": "SOURCE_REF:dead",
            "node_type": "SOURCE_REF",
            "tenant_id": TENANT_A,
            "source_ref": SHA_C,
            "source_kind": "REPORT_SOURCE_REF",
        }
    )
    with pytest.raises(EvidenceIntegrityError):
        verify_evidence_capsule_integrity(dead_node, expected_tenant_id=TENANT_A)

    mismatched_cut = copy.deepcopy(capsule)
    cut = next(node for node in mismatched_cut["nodes"] if node["node_type"] == "COVERAGE_CUT")
    cut["source_manifest_sha256"] = "f" * 64
    with pytest.raises(EvidenceIntegrityError):
        verify_evidence_capsule_integrity(mismatched_cut, expected_tenant_id=TENANT_A)

    forged_source_ref = copy.deepcopy(capsule)
    ref_node = next(
        node for node in forged_source_ref["nodes"] if node["node_type"] == "SOURCE_REF"
    )
    ref_node["source_ref"] = "forged-ref"
    with pytest.raises(EvidenceIntegrityError):
        verify_evidence_capsule_integrity(forged_source_ref, expected_tenant_id=TENANT_A)


# --- A1.4 scoped read-only FastAPI app, auth, limits, performance -----------


def test_auth_scope_config_resolves_server_side_tokens_and_redacts_repr() -> None:
    config = AtlasAuthConfig(public_demo_tenant="tenant-demo")
    scope = config.register_token("tok-secret-value", tenant_id=TENANT_A)
    assert scope.tenant_id == TENANT_A
    assert scope.anonymous is False
    assert "tok-secret-value" not in repr(scope)
    resolved = config.resolve("Bearer tok-secret-value")
    assert resolved == scope
    with pytest.raises(AtlasAuthError) as excinfo:
        config.resolve("Bearer wrong-token")
    assert excinfo.value.status_code == 401
    # A configured public demo resolves anonymous SYNTHETIC-only scope with no token.
    anonymous = config.resolve(None)
    assert anonymous.anonymous is True
    assert anonymous.tenant_id == "tenant-demo"
    assert anonymous.origin_filter == "SYNTHETIC"
    assert anonymous.bearer_token is None
    with pytest.raises(AtlasAuthError):
        AtlasAuthConfig(public_demo_tenant=None).resolve(None)
    with pytest.raises(ValueError):
        AuthScope(tenant_id=TENANT_A, bearer_token="", anonymous=False)


def test_app_rejects_spoofed_tenant_headers_and_query_params() -> None:
    app, _ = _build_app()
    spoof_header = _asgi_request(
        app,
        "GET",
        "/atlas/v1/reports",
        headers={**AUTH_A, "X-Tenant-Id": TENANT_B},
    )
    assert spoof_header.status_code == 400
    assert spoof_header.json() == {"detail": {"code": "tenant_override_rejected"}}
    spoof_query = _asgi_request(
        app,
        "GET",
        "/atlas/v1/reports",
        headers=AUTH_A,
        params={"tenant_id": TENANT_B},
    )
    assert spoof_query.status_code == 400
    assert spoof_query.json() == {"detail": {"code": "tenant_override_rejected"}}
    spoof_lower = _asgi_request(
        app,
        "GET",
        "/atlas/v1/reports",
        headers={**AUTH_A, "x-tenant-id": TENANT_B},
    )
    assert spoof_lower.status_code == 400


def test_app_get_only_routes_and_non_get_methods_return_405_allow_get() -> None:
    app, _ = _build_app()
    route_paths: list[str] = []
    for route in app.routes:
        path = getattr(route, "path", None)
        methods = {str(m).upper() for m in (getattr(route, "methods", None) or set())}
        if isinstance(path, str):
            route_paths.append(path)
            assert methods in ({"GET"}, {"HEAD"}), (path, methods)
    assert route_paths
    assert "/atlas/v1/reports" in route_paths
    assert "/atlas/v1/telemetry" in route_paths
    assert "/atlas/ui" in route_paths
    concrete_paths = []
    for path in route_paths:
        concrete = path
        for param in ("{report_version_id}", "{incident_id}"):
            concrete = concrete.replace(param, "ver-2026-11-002")
        if concrete not in concrete_paths:
            concrete_paths.append(concrete)
    for concrete in concrete_paths:
        for method in ("POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD", "TRACE"):
            response = _asgi_request(app, method, concrete, headers=AUTH_A)
            assert response.status_code == 405, (method, concrete, response.status_code)
            assert response.headers.get("allow") == "GET"
            if method != "HEAD":
                assert response.json() == {"detail": {"code": "method_not_allowed"}}
            assert response.headers.get("content-security-policy") == ATLAS_CSP_HEADER


def test_app_api_endpoints_isolate_tenants_validate_filters_and_bound_limits() -> None:
    app, _ = _build_app()
    health = _asgi_request(app, "GET", "/atlas/healthz")
    assert health.status_code == 200
    assert health.json()["read_only"] is True
    assert health.json()["status"] == "ok"
    for header in (
        "content-security-policy",
        "x-content-type-options",
        "x-frame-options",
        "referrer-policy",
    ):
        assert health.headers.get(header)
    assert health.headers["content-security-policy"] == ATLAS_CSP_HEADER
    assert health.headers["x-content-type-options"] == "nosniff"
    assert health.headers["x-frame-options"] == "DENY"
    assert health.headers["referrer-policy"] == "no-referrer"

    unauth = _asgi_request(app, "GET", "/atlas/v1/reports")
    assert unauth.status_code == 401
    assert unauth.headers.get("www-authenticate") == "Bearer"
    bad_token = _asgi_request(
        app, "GET", "/atlas/v1/reports", headers={"Authorization": "Bearer nope"}
    )
    assert bad_token.status_code == 401

    listing = _asgi_request(app, "GET", "/atlas/v1/reports", headers=AUTH_A)
    assert listing.status_code == 200
    payload = listing.json()
    assert payload["read_only"] is True
    assert payload["tenant_id"] == TENANT_A
    versions = {item["report_version_id"] for item in payload["items"]}
    assert versions == {"ver-2026-11-001", "ver-2026-11-002"}
    statuses = {item["report_version_id"]: item["pointer_status"] for item in payload["items"]}
    assert statuses == {"ver-2026-11-001": "NOT_CURRENT_VERSION", "ver-2026-11-002": "CURRENT"}

    filtered = _asgi_request(
        app,
        "GET",
        "/atlas/v1/reports",
        headers=AUTH_A,
        params={"scope": SCOPE, "billing_period_id": PERIOD, "origin": "SYNTHETIC"},
    )
    assert filtered.status_code == 200
    assert {item["report_version_id"] for item in filtered.json()["items"]} == {
        "ver-2026-11-001",
        "ver-2026-11-002",
    }
    limited = _asgi_request(app, "GET", "/atlas/v1/reports", headers=AUTH_A, params={"limit": 1})
    assert limited.status_code == 200
    assert len(limited.json()["items"]) == 1
    max_limit = _asgi_request(
        app, "GET", "/atlas/v1/reports", headers=AUTH_A, params={"limit": 100}
    )
    assert max_limit.status_code == 200
    for bad_params in (
        {"limit": 0},
        {"limit": 101},
        {"limit": "abc"},
        {"limit": "1.5"},
        {"scope": "bad scope!"},
        {"scope": "a\nb"},
        {"billing_period_id": "period/with/slash"},
        {"origin": "MADE_UP"},
        {"origin": "SYNTHETIC\n"},
    ):
        bad = _asgi_request(app, "GET", "/atlas/v1/reports", headers=AUTH_A, params=bad_params)
        assert bad.status_code == 400, (bad_params, bad.status_code, bad.text)

    metrics = _asgi_request(app, "GET", "/atlas/v1/reports/ver-2026-11-002/metrics", headers=AUTH_A)
    assert metrics.status_code == 200
    metrics_doc = metrics.json()
    assert _schema_errors(METRICS_SCHEMA, metrics_doc) == []
    assert metrics_doc["binding_key"]["tenant_id"] == TENANT_A
    assert metrics_doc["metrics"]["report.known_provider_spend_usd"]["value"] == "0.021000000000"

    capsule = _asgi_request(
        app, "GET", "/atlas/v1/reports/ver-2026-11-002/evidence-capsule", headers=AUTH_A
    )
    assert capsule.status_code == 200
    capsule_doc = capsule.json()
    assert _schema_errors(CAPSULE_SCHEMA, capsule_doc) == []
    assert verify_evidence_capsule_integrity(capsule_doc, expected_tenant_id=TENANT_A) is True

    compare = _asgi_request(
        app,
        "GET",
        "/atlas/v1/compare",
        headers=AUTH_A,
        params={"left": "ver-2026-11-001", "right": "ver-2026-11-002"},
    )
    assert compare.status_code == 200
    comparison = compare.json()
    assert comparison["left"]["binding_key"]["report_version_id"] == "ver-2026-11-001"
    assert comparison["right"]["binding_key"]["report_version_id"] == "ver-2026-11-002"
    assert comparison["deltas"]["report.customer_charge_usd"]["delta"] == "0.000000000000"
    for bad_compare in (
        {},
        {"left": "ver-2026-11-001"},
        {"left": "../bad", "right": "ver-2026-11-002"},
        {"left": "ver-2026-11-001", "right": "bad id"},
    ):
        bad = _asgi_request(app, "GET", "/atlas/v1/compare", headers=AUTH_A, params=bad_compare)
        assert bad.status_code == 400, (bad_compare, bad.status_code)

    incidents = _asgi_request(app, "GET", "/atlas/v1/incidents", headers=AUTH_A)
    assert incidents.status_code == 200
    incidents_payload = incidents.json()
    assert incidents_payload["non_billing_label"] == "UNPUBLISHED_NON_BILLING_EVIDENCE"
    assert [item["incident_id"] for item in incidents_payload["items"]] == ["inc-2026-12-001"]
    for item in incidents_payload["items"]:
        assert item["published_eligible"] is False
        assert item["non_billing_label"] == "UNPUBLISHED_NON_BILLING_EVIDENCE"

    incident = _asgi_request(app, "GET", "/atlas/v1/incidents/inc-2026-12-001", headers=AUTH_A)
    assert incident.status_code == 200
    incident_doc = incident.json()
    assert incident_doc["published_eligible"] is False
    assert incident_doc["non_billing_label"] == "UNPUBLISHED_NON_BILLING_EVIDENCE"

    telemetry = _asgi_request(app, "GET", "/atlas/v1/telemetry", headers=AUTH_A)
    assert telemetry.status_code == 200
    assert telemetry.json()["read_only"] is True

    # Cross-tenant and missing resources both return 404, never 403/existence leak.
    for path in (
        "/atlas/v1/reports/ver-foreign-001/metrics",
        "/atlas/v1/reports/ver-foreign-001/evidence-capsule",
        "/atlas/v1/incidents/inc-foreign-001",
        "/atlas/v1/reports/missing-version/metrics",
        "/atlas/v1/incidents/missing-incident",
    ):
        response = _asgi_request(app, "GET", path, headers=AUTH_A)
        assert response.status_code == 404, (path, response.status_code)

    foreign_compare = _asgi_request(
        app,
        "GET",
        "/atlas/v1/compare",
        headers=AUTH_A,
        params={"left": "ver-2026-11-002", "right": "ver-foreign-001"},
    )
    assert foreign_compare.status_code == 404

    # Tenant B sees only its own report and incident.
    b_list = _asgi_request(app, "GET", "/atlas/v1/reports", headers=AUTH_B)
    assert b_list.status_code == 200
    assert [item["report_version_id"] for item in b_list.json()["items"]] == ["ver-foreign-001"]
    b_metrics = _asgi_request(
        app, "GET", "/atlas/v1/reports/ver-foreign-001/metrics", headers=AUTH_B
    )
    assert b_metrics.status_code == 200
    assert b_metrics.json()["binding_key"]["tenant_id"] == TENANT_B
    b_cross = _asgi_request(app, "GET", "/atlas/v1/reports/ver-2026-11-002/metrics", headers=AUTH_B)
    assert b_cross.status_code == 404
    b_incidents = _asgi_request(app, "GET", "/atlas/v1/incidents", headers=AUTH_B)
    assert [item["incident_id"] for item in b_incidents.json()["items"]] == ["inc-foreign-001"]


def test_app_ui_routes_render_escaped_html_with_headers_and_404_isolation() -> None:
    app, _ = _build_app()
    pages = {
        "/atlas/ui": "NOT_PROJECTED_IN_V1",
        "/atlas/ui/reports/ver-2026-11-002": "ver-2026-11-002",
        "/atlas/ui/reports/ver-2026-11-002/trace": "COVERAGE_CUT",
        "/atlas/ui/compare": "report.customer_charge_usd",
        "/atlas/ui/incidents/inc-2026-12-001": "UNPUBLISHED_NON_BILLING_EVIDENCE",
    }
    for path, marker in pages.items():
        params = (
            {"left": "ver-2026-11-001", "right": "ver-2026-11-002"}
            if path == "/atlas/ui/compare"
            else None
        )
        response = _asgi_request(app, "GET", path, headers=AUTH_A, params=params)
        assert response.status_code == 200, (path, response.status_code, response.text[:200])
        assert marker in response.text, path
        assert "<script" not in response.text.lower(), path
        assert response.headers.get("content-security-policy") == ATLAS_CSP_HEADER
        assert "default-src 'none'" in response.text, path
        assert "http://" not in response.text and "https://" not in response.text, path

    for path in (
        "/atlas/ui/reports/ver-foreign-001",
        "/atlas/ui/reports/ver-foreign-001/trace",
        "/atlas/ui/incidents/inc-foreign-001",
        "/atlas/ui/reports/missing-version",
    ):
        response = _asgi_request(app, "GET", path, headers=AUTH_A)
        assert response.status_code == 404, path
        assert "ver-foreign-001" not in response.text
        assert "inc-foreign-001" not in response.text


def test_public_demo_is_restricted_to_sanitized_synthetic_only() -> None:
    store = SyntheticStore()
    demo_synthetic = build_report(
        tenant_id=TENANT_DEMO,
        report_version_id="ver-demo-synthetic",
        origin="SYNTHETIC",
    )
    store.add_report(demo_synthetic, build_coverage(demo_synthetic))
    demo_production = build_report(
        tenant_id=TENANT_DEMO,
        report_version_id="ver-demo-production",
        origin="PRODUCTION",
        manifest_sha256="e" * 64,
    )
    store.add_report(demo_production, build_coverage(demo_production))
    production_incident = build_incident(incident_id="inc-demo-prod", origin="PRODUCTION")
    store.add_incident(TENANT_DEMO, production_incident)
    store.add_incident(
        TENANT_DEMO, build_incident(incident_id="inc-demo-synthetic", origin="SYNTHETIC")
    )
    tenant_a = build_report(report_version_id="ver-private-a")
    store.add_report(tenant_a, build_coverage(tenant_a))

    app, _ = _build_app(store, public_demo_tenant=TENANT_DEMO)
    listing = _asgi_request(app, "GET", "/atlas/v1/reports")
    assert listing.status_code == 200
    payload = listing.json()
    assert payload["anonymous"] is True
    assert payload["origin_scope"] == "SYNTHETIC"
    assert {item["report_version_id"] for item in payload["items"]} == {"ver-demo-synthetic"}
    for item in payload["items"]:
        assert item["origin"] == "SYNTHETIC"

    synthetic = _asgi_request(app, "GET", "/atlas/v1/reports/ver-demo-synthetic/metrics")
    assert synthetic.status_code == 200
    production = _asgi_request(app, "GET", "/atlas/v1/reports/ver-demo-production/metrics")
    assert production.status_code == 404
    private = _asgi_request(app, "GET", "/atlas/v1/reports/ver-private-a/metrics")
    assert private.status_code == 404
    production_incident_resp = _asgi_request(app, "GET", "/atlas/v1/incidents/inc-demo-prod")
    assert production_incident_resp.status_code == 404
    synthetic_incident_resp = _asgi_request(app, "GET", "/atlas/v1/incidents/inc-demo-synthetic")
    assert synthetic_incident_resp.status_code == 200
    forbidden_origin = _asgi_request(
        app, "GET", "/atlas/v1/reports", params={"origin": "PRODUCTION"}
    )
    assert forbidden_origin.status_code == 400


def test_request_target_and_body_limits_and_rate_limit_429() -> None:
    app, _ = _build_app(rate_limit_requests=3)
    oversized_query = _asgi_request(
        app,
        "GET",
        "/atlas/v1/reports",
        headers=AUTH_A,
        params={"padding": "a" * 20000},
    )
    assert oversized_query.status_code == 413
    assert oversized_query.json() == {"detail": {"code": "request_too_large"}}

    oversized_body = _asgi_request(
        app,
        "GET",
        "/atlas/v1/reports",
        headers={**AUTH_A, "Content-Type": "application/json"},
        content=b"x" * 20000,
    )
    assert oversized_body.status_code == 413

    clock_now = [1000.0]
    clocked_app, _ = _build_app(rate_limit_requests=2, clock=lambda: clock_now[0])
    first = _asgi_request(clocked_app, "GET", "/atlas/v1/reports", headers=AUTH_A)
    second = _asgi_request(clocked_app, "GET", "/atlas/v1/reports", headers=AUTH_A)
    third = _asgi_request(clocked_app, "GET", "/atlas/v1/reports", headers=AUTH_A)
    assert first.status_code == 200
    assert second.status_code == 200
    assert third.status_code == 429
    assert third.json() == {"detail": {"code": "rate_limit_exceeded"}}
    retry_after = int(third.headers["retry-after"])
    assert retry_after >= 1
    # A different authorized token has its own bucket.
    other = _asgi_request(clocked_app, "GET", "/atlas/v1/reports", headers=AUTH_B)
    assert other.status_code == 200
    # Window slides; after the window expires requests are allowed again.
    clock_now[0] += 61.0
    after_window = _asgi_request(clocked_app, "GET", "/atlas/v1/reports", headers=AUTH_A)
    assert after_window.status_code == 200


def test_a1_4_synthetic_in_process_microbenchmark_observations() -> None:
    app, _ = _build_app()
    endpoints = [
        ("GET", "/atlas/healthz", None, {}),
        ("GET", "/atlas/v1/reports", None, AUTH_A),
        ("GET", "/atlas/v1/reports/ver-2026-11-002/metrics", None, AUTH_A),
        ("GET", "/atlas/v1/reports/ver-2026-11-002/evidence-capsule", None, AUTH_A),
        (
            "GET",
            "/atlas/v1/compare",
            {"left": "ver-2026-11-001", "right": "ver-2026-11-002"},
            AUTH_A,
        ),
        ("GET", "/atlas/v1/incidents", None, AUTH_A),
        ("GET", "/atlas/v1/incidents/inc-2026-12-001", None, AUTH_A),
        ("GET", "/atlas/v1/telemetry", None, AUTH_A),
        ("GET", "/atlas/ui", None, AUTH_A),
        ("GET", "/atlas/ui/reports/ver-2026-11-002", None, AUTH_A),
        ("GET", "/atlas/ui/reports/ver-2026-11-002/trace", None, AUTH_A),
        (
            "GET",
            "/atlas/ui/compare",
            {"left": "ver-2026-11-001", "right": "ver-2026-11-002"},
            AUTH_A,
        ),
        ("GET", "/atlas/ui/incidents/inc-2026-12-001", None, AUTH_A),
    ]
    samples: dict[str, list[float]] = {}
    n = 25
    for method, path, params, headers in endpoints:
        timings: list[float] = []
        for _ in range(n):
            started = time.perf_counter()
            response = _asgi_request(app, method, path, headers=headers, params=params)
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            assert response.status_code == 200, (path, response.status_code)
            timings.append(elapsed_ms)
        timings.sort()
        p50 = timings[math.ceil(0.50 * n) - 1]
        p95 = timings[math.ceil(0.95 * n) - 1]
        label = path if not params else f"{path}?left=ver-2026-11-001&right=ver-2026-11-002"
        samples[label] = [round(p50, 3), round(p95, 3)]
    print("A1_4_MICROBENCHMARK " + json.dumps(samples, sort_keys=True))
    assert len(samples) == len(endpoints)
    for label, (p50, p95) in samples.items():
        assert p50 >= 0 and p95 >= p50, label


# --- WAVE-13 FIX1 failing-first hardening probes -----------------------------


def test_fix1_m1_rate_limit_canonical_token_anon_ip_and_bounded_buckets() -> None:
    clock_now = [1000.0]
    app, _ = _build_app(rate_limit_requests=2, clock=lambda: clock_now[0])
    variants = (
        "Bearer tok-tenant-a",
        "bearer  tok-tenant-a",
        "Bearer tok-tenant-a ",
        "BEARER\ttok-tenant-a",
    )
    statuses = [
        _asgi_request(
            app, "GET", "/atlas/v1/reports", headers={"Authorization": variant}
        ).status_code
        for variant in variants
    ]
    assert statuses == [200, 200, 429, 429]
    assert len(app.state.rate_limiter._buckets) == 1

    invalid_app, _ = _build_app(rate_limit_requests=2, clock=lambda: clock_now[0])
    invalid_statuses = [
        _asgi_request(
            invalid_app,
            "GET",
            "/atlas/v1/reports",
            headers={"Authorization": f"Bearer fake-{index}"},
        ).status_code
        for index in range(3)
    ]
    assert invalid_statuses == [401, 401, 429]
    assert len(invalid_app.state.anon_rate_limiter._buckets) == 1

    bounded = _SlidingWindowLimiter(
        max_requests=2, window_seconds=60.0, clock=lambda: 2000.0, max_buckets=2
    )
    for key in ("a", "b", "c", "d"):
        assert bounded.allow(key)[0] is True
    assert len(bounded._buckets) <= 2
    assert "a" not in bounded._buckets


def test_fix1_m1_m2_m3_query_duplicates_healthz_and_current_pointer_checks() -> None:
    app, _ = _build_app()
    for query in ("TENANT_ID=" + TENANT_B, "Tenant_Id=" + TENANT_B):
        response = _asgi_request(app, "GET", f"/atlas/v1/reports?{query}", headers=AUTH_A)
        assert response.status_code == 400
        assert response.json() == {"detail": {"code": "tenant_override_rejected"}}

    for path in (
        "/atlas/v1/reports?limit=999&limit=5",
        "/atlas/v1/reports?limit=5&limit=999",
    ):
        response = _asgi_request(app, "GET", path, headers=AUTH_A)
        assert response.status_code == 400
        assert response.json() == {"detail": {"code": "invalid_limit"}}

    health_spoof = _asgi_request(app, "GET", "/atlas/healthz", headers={"X-Tenant-Id": TENANT_B})
    assert health_spoof.status_code == 400
    assert health_spoof.json() == {"detail": {"code": "tenant_override_rejected"}}
    health_query = _asgi_request(app, "GET", f"/atlas/healthz?tenant_id={TENANT_B}")
    assert health_query.status_code == 400
    clocked_health_app, _ = _build_app(rate_limit_requests=2, clock=lambda: 10.0)
    health_statuses = [
        _asgi_request(clocked_health_app, "GET", "/atlas/healthz").status_code for _ in range(3)
    ]
    assert health_statuses == [200, 200, 429]

    store = _build_store()

    class ForgedCurrentClient(FixtureVerificationClient):
        def __init__(self, auth_scope: AuthScope, backing: SyntheticStore, forged: dict) -> None:
            super().__init__(auth_scope, backing)
            self._forged = forged

        def get_current_report(self, **_: Any) -> dict[str, Any]:
            return copy.deepcopy(self._forged)

    for forged in (
        {**build_report(), "tenant_id": TENANT_B},
        {**build_report(), "origin": "PRODUCTION"},
    ):

        def forge_factory(
            scope: AuthScope, forged_payload: dict[str, Any] = forged
        ) -> FixtureVerificationClient:
            return ForgedCurrentClient(scope, store, forged_payload)

        forged_app = create_atlas_app(
            client_factory=forge_factory,
            auth_config=make_auth_config(tokens={"tok-tenant-a": TENANT_A}),
        )
        response = _asgi_request(
            forged_app,
            "GET",
            "/atlas/v1/reports/ver-2026-11-002/metrics",
            headers=AUTH_A,
        )
        assert response.status_code == 502, (forged, response.status_code)
        assert response.json() == {"detail": {"code": "upstream_payload_error"}}


def test_fix1_m2_incident_and_coverage_identity_fail_closed() -> None:
    incident = build_incident()
    with pytest.raises(MartPayloadError):
        project_incident_non_billing({**incident, "tenant_id": TENANT_B}, tenant_id=TENANT_A)
    with pytest.raises(MartPayloadError):
        project_incident_non_billing({**incident, "tenant_id": None}, tenant_id=TENANT_A)
    matching = project_incident_non_billing({**incident, "tenant_id": TENANT_A}, tenant_id=TENANT_A)
    assert matching["tenant_id"] == TENANT_A

    report = build_report()
    coverage = build_coverage(report)
    detail = build_detail(report, coverage)
    foreign_summary = {**coverage, "tenant_id": TENANT_B}
    with pytest.raises(MartPayloadError):
        build_report_metrics(
            build_detail(report, foreign_summary),
            foreign_summary,
            tenant_id=TENANT_A,
            current_report_version_id=report["report_version_id"],
        )
    valid_with_tenant = {**coverage, "tenant_id": TENANT_A}
    doc = build_report_metrics(
        detail,
        valid_with_tenant,
        tenant_id=TENANT_A,
        current_report_version_id=report["report_version_id"],
    )
    assert doc["binding_key"]["tenant_id"] == TENANT_A

    for identity_key in (
        "report_version_id",
        "run_id",
        "scope",
        "billing_period_id",
        "origin",
        "source_manifest_sha256",
    ):
        partial = copy.deepcopy(coverage)
        del partial[identity_key]
        with pytest.raises(MartPayloadError):
            build_report_metrics(
                detail,
                partial,
                tenant_id=TENANT_A,
                current_report_version_id=report["report_version_id"],
            )

    store = SyntheticStore()
    good_report = build_report(report_version_id="ver-2026-11-001")
    store.add_report(good_report, build_coverage(good_report))
    foreign_incident = {**build_incident(incident_id="inc-foreign-tenant"), "tenant_id": TENANT_B}
    matching_incident = {
        **build_incident(incident_id="inc-matching-tenant"),
        "tenant_id": TENANT_A,
    }
    store.add_incident(TENANT_A, foreign_incident)
    store.add_incident(TENANT_A, matching_incident)
    app, _ = _build_app(store)
    listing = _asgi_request(app, "GET", "/atlas/v1/incidents", headers=AUTH_A)
    assert listing.status_code == 200
    ids = [item["incident_id"] for item in listing.json()["items"]]
    assert ids == ["inc-matching-tenant"]
    foreign_read = _asgi_request(
        app, "GET", "/atlas/v1/incidents/inc-foreign-tenant", headers=AUTH_A
    )
    assert foreign_read.status_code == 404


def test_fix1_m4_unsafe_path_segments_return_400_with_real_client() -> None:
    store = _build_store()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"ok": True, "path": request.url.path})

    app = create_atlas_app(
        client_factory=lambda scope: VerificationApiClient(
            "http://verify.test",
            bearer_token=scope.bearer_token or "tok-tenant-a",
            transport=httpx.MockTransport(handler),
        ),
        auth_config=make_auth_config(tokens={"tok-tenant-a": TENANT_A}),
    )
    for path in (
        "/atlas/v1/reports/a..b/metrics",
        "/atlas/v1/reports/a..b/evidence-capsule",
        "/atlas/v1/incidents/a..b",
    ):
        response = _asgi_request(app, "GET", path, headers=AUTH_A)
        assert response.status_code == 400, (path, response.status_code)
        assert response.json() == {"detail": {"code": "invalid_identifier"}}
    assert store is not None


def test_fix1_m6_evidence_graph_identity_lineage_none_coverage_and_secret_refs() -> None:
    report = build_report()
    coverage = build_coverage(report)
    detail = build_detail(report, coverage, previous_report_version_id="ver-previous")
    capsule = build_evidence_capsule(
        detail,
        coverage,
        tenant_id=TENANT_A,
        current_report_version_id=report["report_version_id"],
    )
    assert capsule["previous_report_version_id"] == "ver-previous"

    forged_manifest = copy.deepcopy(capsule)
    forged_manifest["source_refs"][0]["source_manifest_sha256"] = "f" * 64
    with pytest.raises(EvidenceIntegrityError):
        verify_evidence_capsule_integrity(forged_manifest, expected_tenant_id=TENANT_A)

    forged_scope = copy.deepcopy(capsule)
    forged_scope["source_refs"][0]["scope"] = "forged-scope"
    with pytest.raises(EvidenceIntegrityError):
        verify_evidence_capsule_integrity(forged_scope, expected_tenant_id=TENANT_A)

    forged_pointer = copy.deepcopy(capsule)
    pointer = next(
        node for node in forged_pointer["nodes"] if node["node_type"] == "POINTER_LINEAGE"
    )
    pointer["previous_report_version_id"] = "ver-forged"
    with pytest.raises(EvidenceIntegrityError):
        verify_evidence_capsule_integrity(forged_pointer, expected_tenant_id=TENANT_A)

    secret_ref = "sk-or-v1-secret12345678"
    detail_secret = build_detail(build_report(source_refs=[secret_ref, SHA_B]), coverage)
    secret_capsule = build_evidence_capsule(
        detail_secret,
        coverage,
        tenant_id=TENANT_A,
        current_report_version_id=report["report_version_id"],
    )
    assert secret_ref not in json.dumps(secret_capsule)
    assert verify_evidence_capsule_integrity(secret_capsule, expected_tenant_id=TENANT_A) is True

    forged_secret = copy.deepcopy(capsule)
    forged_secret["source_refs"][0]["source_ref"] = secret_ref
    node = next(item for item in forged_secret["nodes"] if item["node_type"] == "SOURCE_REF")
    node["source_ref"] = secret_ref
    with pytest.raises(EvidenceIntegrityError):
        verify_evidence_capsule_integrity(forged_secret, expected_tenant_id=TENANT_A)

    with pytest.raises((MartPayloadError, EvidenceIntegrityError)):
        build_evidence_capsule(
            build_detail(report, None),
            None,
            tenant_id=TENANT_A,
            current_report_version_id=report["report_version_id"],
        )


def test_fix1_m7_mart_edge_hardening_and_immutability() -> None:
    fields = {
        "tenant_id": TENANT_A,
        "report_version_id": "ver-2026-11-001",
        "source_manifest_sha256": SHA_A,
        "run_id": "run-2026-11-001",
        "scope": SCOPE,
        "billing_period_id": PERIOD,
        "origin": ORIGIN,
    }
    for field_name, bad in (
        ("tenant_id", "tenant\x00a"),
        ("run_id", "run\x07id"),
        ("scope", "scope\x7f"),
    ):
        candidate = dict(fields)
        candidate[field_name] = bad
        with pytest.raises((BindingKeyError, ValueError)):
            BindingKey(**candidate)

    for bad_money in (
        "1_000.00",
        "1e-2",
        "-0.05",
        "+0.02",
        "1234567890123.00",
        "0.05\x00",
        "-0.00",
    ):
        report = build_report(spend=bad_money)
        coverage = build_coverage(report)
        with pytest.raises((MartPayloadError, ValueError)):
            build_report_metrics(
                build_detail(report, coverage),
                coverage,
                tenant_id=TENANT_A,
                current_report_version_id=report["report_version_id"],
            )
        report_charge = build_report(charge=bad_money)
        charge_cov = build_coverage(report_charge)
        with pytest.raises((MartPayloadError, ValueError)):
            build_report_metrics(
                build_detail(report_charge, charge_cov),
                charge_cov,
                tenant_id=TENANT_A,
                current_report_version_id=report_charge["report_version_id"],
            )

    report = build_report()
    incomplete_cov = build_coverage(
        report,
        evidence_state="INCOMPLETE",
        comparison_status="EQUAL",
        coverage_passed=True,
    )
    doc_incomplete = build_report_metrics(
        build_detail(report, incomplete_cov),
        incomplete_cov,
        tenant_id=TENANT_A,
        current_report_version_id=report["report_version_id"],
    )
    assert doc_incomplete["published_eligible"] is False
    assert doc_incomplete["metrics"]["report.spend_vs_invoice_discrepancy_usd"]["state"] == (
        "UNKNOWN"
    )
    missing_cov_doc = build_report_metrics(
        build_detail(report, None),
        None,
        tenant_id=TENANT_A,
        current_report_version_id=report["report_version_id"],
    )
    assert missing_cov_doc["published_eligible"] is False

    mart = AtlasKpiMart()
    stored = mart.put_report(
        build_detail(report, coverage),
        coverage,
        tenant_id=TENANT_A,
        current_report_version_id=report["report_version_id"],
    )
    assert stored["evidence_state"] == "COMPLETE"
    pending_cov = build_coverage(report, evidence_state="PENDING")
    with pytest.raises(MartPayloadError):
        mart.put_report(
            build_detail(report, pending_cov),
            pending_cov,
            tenant_id=TENANT_A,
            current_report_version_id=report["report_version_id"],
        )
    cached = mart.get_report(
        TENANT_A,
        report["report_version_id"],
        SHA_A,
        current_report_version_id=report["report_version_id"],
    )
    assert cached is not None
    assert cached["evidence_state"] == "COMPLETE"

    left = build_report_metrics(
        build_detail(report, coverage),
        coverage,
        tenant_id=TENANT_A,
        current_report_version_id=report["report_version_id"],
    )
    for variant_report in (
        build_report(origin="PRODUCTION"),
        build_report(billing_period_id="2026-12-01_UTC"),
    ):
        variant_cov = build_coverage(variant_report)
        right = build_report_metrics(
            build_detail(variant_report, variant_cov),
            variant_cov,
            tenant_id=TENANT_A,
            current_report_version_id=variant_report["report_version_id"],
        )
        with pytest.raises(MartPayloadError):
            mart.compare_report_versions(left, right)
    scoped_report = build_report()
    scoped_cov = build_coverage(scoped_report)
    right_scope_cov = {**scoped_cov, "scope": "other-scope"}
    right_scope = build_report_metrics(
        build_detail(scoped_report, right_scope_cov, scope="other-scope"),
        right_scope_cov,
        tenant_id=TENANT_A,
        current_report_version_id=scoped_report["report_version_id"],
    )
    with pytest.raises(MartPayloadError):
        mart.compare_report_versions(left, right_scope)
