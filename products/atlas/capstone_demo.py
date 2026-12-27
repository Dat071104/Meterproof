"""MP-004 capstone demo fixtures and unified read-only E2E trace runner (A5.1/A5.2).

Boundary-clean: imports only products.atlas.*, stdlib, and httpx. No Core,
services, pipelines, independent_oracle, infra, or products.lite imports.
All fixtures are explicit SYNTHETIC read-only data; USD 0; offline only.
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import re
from collections.abc import Mapping
from html import unescape as _html_unescape
from typing import Any
from urllib.parse import quote as _url_quote
from urllib.parse import urlsplit as _urlsplit

import httpx

from products.atlas.analyst_graph import IncidentAnalyst
from products.atlas.app import create_atlas_app
from products.atlas.auth import AtlasAuthConfig, AuthScope
from products.atlas.cache import VersionedAnswerCache
from products.atlas.errors import AtlasApiNotFoundError
from products.atlas.mart import AtlasKpiMart
from products.atlas.openrouter import load_pinned_allowlist
from products.atlas.telemetry import ToolMetricsCollector
from products.atlas.tools import AtlasToolRegistry

MP004_CAPSTONE_TENANT = "tenant-mp004"
MP004_CAPSTONE_TOKEN = "tok-mp004-synthetic-readonly"
MP004_REPORT_V0 = "rep-mp004-v0"
MP004_REPORT_V1 = "rep-mp004-v1"
MP004_INCIDENT_SQL_MUTANT = "inc-mp004-sql-mutant"
MP004_INCIDENT_TIMEOUT = "inc-mp004-timeout"
MP004_SCOPE_BILLED = "MP004-BILLED"
MP004_SCOPE_TIMEOUT = "MP004-TIMEOUT"
MP004_BILLING_PERIOD = "2026-11-01_UTC"
MP004_ORIGIN = "SYNTHETIC"

# Pinned hashes from the executed Core G5/G7 MP-004 capsule.
MP004_V0_MANIFEST_SHA256 = "ff1d8c72cab85085b4196a6fae73fa5b2f41d657b0f3a3e7e0b40a3ef00c061e"
MP004_V1_MANIFEST_SHA256 = "b48afc6f282863dac133fc8b6cd12ebc6fe4db43a2fc10ce8bdf05370c6efc28"
MP004_TIMEOUT_MANIFEST_SHA256 = "d55a6fdc0014a048a035f045d57083f3f3540acafb256af8d0f2867d1a42577c"
MP004_V0_BUNDLE_SHA256 = "239d0a6608de0033b8c2b68ea30c393294ab447ab03f2cfb694590eeb972a666"
MP004_V1_BUNDLE_SHA256 = "e915aa491fe0e35810a3d5b0f79f8bc0d4bd7e87b9e5a2fa4b943655fe0e97ba"
MP004_MUTANT_DIFF_SHA256 = "96150727782b15c55a4355ae704e1c7c0391470cf24d1b74db235df493568517"
MP004_TIMEOUT_DIGEST = "c220984e64cbe17d9ec50687e56b22b3909b4a0d0b24f9688adba0a30e83e54a"

_SPEND_QUESTION = "What is the confirmed provider spend for this declared report scope?"
_INCIDENT_QUESTION = "Summarize the approved incident for the declared scope."
_TIMEOUT_QUESTION = "What is the confirmed provider spend for the unlinked timeout scope?"
_HREF_RE = re.compile(r'href="([^"]+)"')


def _report(
    *,
    report_version_id: str,
    manifest_sha256: str,
    bundle_sha256: str,
    published_at: str,
    spend: str,
) -> dict[str, Any]:
    return {
        "schema_version": "1",
        "report_version_id": report_version_id,
        "tenant_id": MP004_CAPSTONE_TENANT,
        "origin": MP004_ORIGIN,
        "source_manifest_sha256": manifest_sha256,
        "published_at": published_at,
        "billing_period_id": MP004_BILLING_PERIOD,
        "business_verdict": "VERIFIED",
        "coverage_note": (
            "Verified only for the declared sealed scope; SQL vs independent test oracle."
        ),
        "source_refs": [bundle_sha256],
        "read_only": True,
        "known_provider_spend_usd": spend,
        "customer_charge_usd": "0.05",
        "invoice_amount_usd": "0.050000000000",
        "invoice_delta": "0.000000000000",
        "billable_units": 1,
    }


def _coverage(report: Mapping[str, Any], *, run_id: str, receipt_count: int) -> dict[str, Any]:
    return {
        "report_version_id": report["report_version_id"],
        "run_id": run_id,
        "scope": MP004_SCOPE_BILLED,
        "billing_period_id": MP004_BILLING_PERIOD,
        "origin": MP004_ORIGIN,
        "source_manifest_sha256": report["source_manifest_sha256"],
        "comparison_status": "EQUAL",
        "business_verdict": "VERIFIED",
        "coverage_passed": True,
        "unresolved_count": 0,
        "exclusion_count": 0,
        "receipt_count": receipt_count,
        "evidence_state": "COMPLETE",
        "profile_disclosure": "SYNTHETIC_LOCAL_ONLY",
        "created_at": report["published_at"].replace("Z", "+00:00"),
    }


def _detail(
    report: Mapping[str, Any],
    coverage: Mapping[str, Any],
    *,
    run_id: str,
    is_current: bool,
    previous_report_version_id: str | None,
    movement_kind: str,
) -> dict[str, Any]:
    return {
        "report": copy.deepcopy(dict(report)),
        "scope": MP004_SCOPE_BILLED,
        "run_id": run_id,
        "is_current": is_current,
        "current_pointer_version": 2,
        "previous_report_version_id": previous_report_version_id,
        "movement_kind": movement_kind,
        "coverage_summary": copy.deepcopy(dict(coverage)),
    }


def build_mp004_capstone_dataset() -> dict[str, Any]:
    """Build the synthetic MP-004 read-only fixture bundle for the five stages."""
    v0 = _report(
        report_version_id=MP004_REPORT_V0,
        manifest_sha256=MP004_V0_MANIFEST_SHA256,
        bundle_sha256=MP004_V0_BUNDLE_SHA256,
        published_at="2026-12-01T00:00:00Z",
        spend="0.020000000000",
    )
    v1 = _report(
        report_version_id=MP004_REPORT_V1,
        manifest_sha256=MP004_V1_MANIFEST_SHA256,
        bundle_sha256=MP004_V1_BUNDLE_SHA256,
        published_at="2026-12-03T00:00:00Z",
        spend="0.021000000000",
    )
    cov0 = _coverage(v0, run_id="run-mp004-v0", receipt_count=6)
    cov1 = _coverage(v1, run_id="run-mp004-v1", receipt_count=7)
    mutant = {
        "incident_id": MP004_INCIDENT_SQL_MUTANT,
        "tenant_id": MP004_CAPSTONE_TENANT,
        "run_id": "run-mp004-sql-mutant",
        "scope": MP004_SCOPE_BILLED,
        "billing_period_id": MP004_BILLING_PERIOD,
        "origin": MP004_ORIGIN,
        "source_manifest_sha256": MP004_V1_MANIFEST_SHA256,
        "comparison_status": "DIFFERENT",
        "business_verdict": "UNDETERMINED",
        "published_eligible": False,
        "non_billing_label": "UNPUBLISHED_NON_BILLING_EVIDENCE",
        "approved_by": "operator-synthetic",
        "approved_at": "2026-12-03T00:00:01+00:00",
        "affected_business_keys": [
            "MP004-BILLED.customer_charge_usd",
            "MP004-BILLED.invoice_delta",
        ],
        "coverage_reasons": ["One or more allowlisted business fields differ."],
        "diff_digest": MP004_MUTANT_DIFF_SHA256,
        "sanitized_slice": [
            {
                "case_id": "MP004-BILLED",
                "field": "customer_charge_usd",
                "origin": MP004_ORIGIN,
                "left_value": "0.10",
                "right_value": "0.05",
            },
            {
                "case_id": "MP004-BILLED",
                "field": "invoice_delta",
                "origin": MP004_ORIGIN,
                "left_value": "-0.050000000000",
                "right_value": "0.000000000000",
            },
        ],
        "redacted_references": ["CANDIDATE:sha256:16fb3363b553"],
        "summary_note": "One or more allowlisted business fields differ.",
        "created_at": "2026-12-03T00:00:02+00:00",
    }
    timeout = {
        "incident_id": MP004_INCIDENT_TIMEOUT,
        "tenant_id": MP004_CAPSTONE_TENANT,
        "run_id": "run-mp004-timeout",
        "scope": MP004_SCOPE_TIMEOUT,
        "billing_period_id": MP004_BILLING_PERIOD,
        "origin": MP004_ORIGIN,
        "source_manifest_sha256": MP004_TIMEOUT_MANIFEST_SHA256,
        "comparison_status": "EQUAL",
        "business_verdict": "UNDETERMINED",
        "published_eligible": False,
        "non_billing_label": "UNPUBLISHED_NON_BILLING_EVIDENCE",
        "approved_by": "operator-synthetic",
        "approved_at": "2026-12-03T00:00:03+00:00",
        "affected_business_keys": [
            "MP004-TIMEOUT.known_provider_spend_usd",
            "MP004-TIMEOUT.billable_units",
            "MP004-TIMEOUT.unresolved_items",
        ],
        "coverage_reasons": ["Available evidence cannot determine the result."],
        "diff_digest": MP004_TIMEOUT_DIGEST,
        "sanitized_slice": [
            {
                "case_id": "MP004-TIMEOUT",
                "field": "known_provider_spend_usd",
                "origin": MP004_ORIGIN,
                "left_value": "0.000000000000",
                "right_value": "0.000000000000",
            },
            {
                "case_id": "MP004-TIMEOUT",
                "field": "billable_units",
                "origin": MP004_ORIGIN,
                "left_value": "0",
                "right_value": "0",
            },
            {
                "case_id": "MP004-TIMEOUT",
                "field": "unresolved_items",
                "origin": MP004_ORIGIN,
                "left_value": "mp004-timeout-att-1",
                "right_value": "mp004-timeout-att-1",
            },
        ],
        "redacted_references": ["MANIFEST:sha256:d55a6fdc0014"],
        "summary_note": "Available evidence cannot determine the result.",
        "created_at": "2026-12-03T00:00:04+00:00",
        # Explicit dataset-level unknown outcome facts (never inferred as verified zero).
        "known_provider_spend_usd": "0.000000000000",
        "billable_units": 0,
        "unknown_outcome": "UNKNOWN_PROVIDER_OUTCOME",
        "resolved_as_verified": False,
        "unresolved_items": [
            "mp004-timeout-att-1: UNKNOWN_PROVIDER_OUTCOME with no linked provider receipt"
        ],
    }
    return {
        "tenant_id": MP004_CAPSTONE_TENANT,
        "origin": MP004_ORIGIN,
        "billing_period_id": MP004_BILLING_PERIOD,
        "reports": {MP004_REPORT_V0: v0, MP004_REPORT_V1: v1},
        "coverages": {MP004_REPORT_V0: cov0, MP004_REPORT_V1: cov1},
        "details": {
            MP004_REPORT_V0: _detail(
                v0,
                cov0,
                run_id="run-mp004-v0",
                is_current=False,
                previous_report_version_id=None,
                movement_kind="INITIAL",
            ),
            MP004_REPORT_V1: _detail(
                v1,
                cov1,
                run_id="run-mp004-v1",
                is_current=True,
                previous_report_version_id=MP004_REPORT_V0,
                movement_kind="CORRECTION",
            ),
        },
        "incidents": {
            MP004_INCIDENT_SQL_MUTANT: mutant,
            MP004_INCIDENT_TIMEOUT: timeout,
        },
        "pointer": {
            "scope": MP004_SCOPE_BILLED,
            "billing_period_id": MP004_BILLING_PERIOD,
            "origin": MP004_ORIGIN,
            "current_report_version_id": MP004_REPORT_V1,
            "pointer_version": 2,
        },
        "report_versions": {
            MP004_REPORT_V0: {
                "pointer_status": "SUPERSEDED",
                "pointer_version": 1,
                "manifest_sha256": MP004_V0_MANIFEST_SHA256,
                "bundle_sha256": MP004_V0_BUNDLE_SHA256,
            },
            MP004_REPORT_V1: {
                "pointer_status": "CURRENT",
                "pointer_version": 2,
                "manifest_sha256": MP004_V1_MANIFEST_SHA256,
                "bundle_sha256": MP004_V1_BUNDLE_SHA256,
            },
        },
    }


class _CapstoneFixtureClient:
    """Self-contained read-only fixture client over the MP-004 SYNTHETIC dataset."""

    def __init__(self, scope: AuthScope) -> None:
        self._scope = scope
        self._dataset = build_mp004_capstone_dataset()

    @property
    def tenant_id(self) -> str:
        return self._scope.tenant_id

    def _tenant_ok(self) -> bool:
        return self._scope.tenant_id == self._dataset["tenant_id"]

    def _origin_allowed(self, origin: Any) -> bool:
        if not self._tenant_ok():
            return False
        if not isinstance(origin, str):
            return False
        if self._scope.origin_filter is not None and origin != self._scope.origin_filter:
            return False
        return not (self._scope.anonymous and origin != "SYNTHETIC")

    def _current_id(self) -> str:
        return str(self._dataset["pointer"]["current_report_version_id"])

    def list_reports(
        self,
        *,
        scope: str | None = None,
        billing_period_id: str | None = None,
        origin: str | None = None,
    ) -> dict[str, Any]:
        if not self._tenant_ok():
            items: list[dict[str, Any]] = []
        else:
            items = []
            ordered = sorted(
                self._dataset["reports"].values(),
                key=lambda item: (item["published_at"], item["report_version_id"]),
                reverse=True,
            )
            for report in ordered:
                version_id = report["report_version_id"]
                detail = self._dataset["details"][version_id]
                coverage = self._dataset["coverages"][version_id]
                if origin is not None and report["origin"] != origin:
                    continue
                if not self._origin_allowed(report["origin"]):
                    continue
                if scope is not None and detail["scope"] != scope:
                    continue
                if (
                    billing_period_id is not None
                    and report["billing_period_id"] != billing_period_id
                ):
                    continue
                items.append(
                    {
                        "report": copy.deepcopy(report),
                        "scope": detail["scope"],
                        "run_id": detail["run_id"],
                        "is_current": version_id == self._current_id(),
                        "current_pointer_version": self._dataset["pointer"]["pointer_version"],
                        "previous_report_version_id": detail["previous_report_version_id"],
                        "movement_kind": detail["movement_kind"],
                        "coverage_summary": {
                            "evidence_state": coverage["evidence_state"],
                            "coverage_passed": coverage["coverage_passed"],
                            "exclusion_count": coverage["exclusion_count"],
                            "receipt_count": coverage["receipt_count"],
                            "profile_disclosure": coverage["profile_disclosure"],
                        },
                    }
                )
        return {
            "read_only": True,
            "anonymous": self._scope.anonymous,
            "origin_scope": self._scope.origin_filter or "ALL_TENANT_ORIGINS",
            "items": items,
        }

    def get_current_report(
        self, *, scope: str, billing_period_id: str, origin: str
    ) -> dict[str, Any]:
        if not self._origin_allowed(origin):
            raise AtlasApiNotFoundError("report_not_found")
        current_id = self._current_id()
        report = self._dataset["reports"][current_id]
        detail = self._dataset["details"][current_id]
        if (
            detail["scope"] != scope
            or report["billing_period_id"] != billing_period_id
            or report["origin"] != origin
        ):
            raise AtlasApiNotFoundError("report_not_found")
        return copy.deepcopy(report)

    def get_published_report(self, report_version_id: str) -> dict[str, Any]:
        report = self._dataset["reports"].get(report_version_id)
        if report is None or not self._origin_allowed(report["origin"]):
            raise AtlasApiNotFoundError("report_not_found")
        return copy.deepcopy(report)

    def get_report_detail(self, report_version_id: str) -> dict[str, Any]:
        detail = self._dataset["details"].get(report_version_id)
        if detail is None or not self._origin_allowed(detail["report"]["origin"]):
            raise AtlasApiNotFoundError("report_not_found")
        result = copy.deepcopy(detail)
        result["is_current"] = report_version_id == self._current_id()
        result["current_pointer_version"] = self._dataset["pointer"]["pointer_version"]
        return result

    def get_report_coverage(self, report_version_id: str) -> dict[str, Any]:
        coverage = self._dataset["coverages"].get(report_version_id)
        if coverage is None or not self._origin_allowed(coverage["origin"]):
            raise AtlasApiNotFoundError("coverage_summary_not_found")
        return copy.deepcopy(coverage)

    def list_incidents(self) -> dict[str, Any]:
        items = [
            copy.deepcopy(incident)
            for incident in self._dataset["incidents"].values()
            if self._origin_allowed(incident["origin"])
        ]
        return {
            "read_only": True,
            "non_billing_label": "UNPUBLISHED_NON_BILLING_EVIDENCE",
            "items": items,
        }

    def get_incident(self, incident_id: str) -> dict[str, Any]:
        incident = self._dataset["incidents"].get(incident_id)
        if incident is None or not self._origin_allowed(incident["origin"]):
            raise AtlasApiNotFoundError("incident_not_found")
        return copy.deepcopy(incident)

    def coverage_and_limits(self) -> dict[str, Any]:
        return {
            "read_only": True,
            "tenant_id": self._scope.tenant_id,
            "anonymous": self._scope.anonymous,
            "origin": MP004_ORIGIN,
            "deployment_mode": "local_demo",
            "public_deployment": False,
        }

    def close(self) -> None:
        return None


def _extract_hrefs(html_text: str) -> list[str]:
    return [_html_unescape(match) for match in _HREF_RE.findall(html_text)]


def _report_link_path(html_text: str, *, report_version_id: str, fragment_prefix: str) -> str:
    for href in _extract_hrefs(html_text):
        parsed = _urlsplit(href)
        if parsed.path == f"/atlas/ui/reports/{report_version_id}" and parsed.fragment.startswith(
            fragment_prefix
        ):
            return f"{parsed.path}#{parsed.fragment}"
    raise AssertionError(f"emitted deep-link not found for {report_version_id}")


def _exact_path_href(html_text: str, expected_path: str) -> str:
    for href in _extract_hrefs(html_text):
        parsed = _urlsplit(href)
        if parsed.path == expected_path:
            return parsed.path
    raise AssertionError(f"emitted href not found for {expected_path}")


def _verify(assertions: list[str], checks: list[tuple[bool, str]]) -> list[str]:
    for ok, marker in checks:
        if not ok:
            raise AssertionError(f"capstone E2E assertion failed: {marker}")
        assertions.append(marker)
    return assertions


def run_unified_e2e_walkthrough(
    *,
    client_factory: Any = None,
    auth_config: AtlasAuthConfig | None = None,
    bearer_token: str | None = None,
    tenant_id: str | None = None,
) -> dict[str, Any]:
    """Run the read-only HTTP GET E2E MP-004 journey and return a sanitized trace."""
    resolved_tenant = tenant_id or MP004_CAPSTONE_TENANT
    resolved_token = bearer_token or MP004_CAPSTONE_TOKEN
    resolved_auth = auth_config
    if resolved_auth is None:
        resolved_auth = AtlasAuthConfig()
        resolved_auth.register_token(resolved_token, tenant_id=resolved_tenant)
    resolved_factory = client_factory or (lambda scope: _CapstoneFixtureClient(scope))
    mart = AtlasKpiMart()
    telemetry = ToolMetricsCollector()
    registry = AtlasToolRegistry(resolved_factory, mart=mart, telemetry=telemetry)
    analyst = IncidentAnalyst(
        tool_registry=registry,
        allowlist=load_pinned_allowlist(),
        cache=VersionedAnswerCache(max_entries=32),
        ai_enabled=False,
    )
    app = create_atlas_app(
        client_factory=resolved_factory,
        auth_config=resolved_auth,
        mart=mart,
        telemetry=telemetry,
        analyst=analyst,
    )
    headers = {"Authorization": f"Bearer {resolved_token}"}
    steps: list[dict[str, Any]] = []

    async def _run() -> list[dict[str, Any]]:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://atlas.test"
        ) as client:

            async def fetch(
                step_id: str,
                method: str,
                path: str,
                *,
                expected_status: int,
                checks: list[tuple[bool, str]] | None = None,
            ) -> httpx.Response:
                response = await client.request(method, path, headers=headers)
                if response.status_code != expected_status:
                    raise AssertionError(f"capstone step {step_id} returned {response.status_code}")
                assertions = _verify([], checks or [])
                steps.append(
                    {
                        "step_id": step_id,
                        "method": method,
                        "path": path,
                        "status_code": response.status_code,
                        "content_type": response.headers.get("content-type", ""),
                        "body_sha256": hashlib.sha256(response.content).hexdigest(),
                        "verified_assertions": assertions,
                    }
                )
                return response

            overview = await fetch(
                "overview",
                "GET",
                "/atlas/ui",
                expected_status=200,
                checks=[],
            )
            steps[-1]["verified_assertions"] = _verify(
                [],
                [
                    ("READ-ONLY" in overview.text, "read_only_caveat"),
                    ("/atlas/ui/investigate" in overview.text, "nav_links"),
                    (MP004_REPORT_V1 in overview.text, "reports_listed"),
                ],
            )

            report_v1 = await fetch(
                "report-v1-kpi-mart",
                "GET",
                f"/atlas/ui/reports/{MP004_REPORT_V1}",
                expected_status=200,
                checks=[],
            )
            steps[-1]["verified_assertions"] = _verify(
                [],
                [
                    ("0.021000000000" in report_v1.text, "spend=0.021000000000"),
                    ("0.05" in report_v1.text, "charge=0.05"),
                    ("Core is sole authoritative verifier" in report_v1.text, "caveat_strip"),
                    (
                        f"/atlas/ui/reports/{MP004_REPORT_V1}/trace" in report_v1.text,
                        "cross_links",
                    ),
                ],
            )

            compare = await fetch(
                "compare-v0-v1",
                "GET",
                f"/atlas/ui/compare?left={MP004_REPORT_V0}&right={MP004_REPORT_V1}",
                expected_status=200,
                checks=[
                    (True, "compare_rendered"),
                ],
            )
            steps[-1]["verified_assertions"] = _verify(
                [],
                [
                    ("0.001000000000" in compare.text, "spend_delta=0.001000000000"),
                    (
                        "NOT_CURRENT_VERSION" in compare.text
                        and "STALE VERSION WARNING" in compare.text,
                        "v0_stale_warning",
                    ),
                    ("CURRENT" in compare.text, "v1_current"),
                ],
            )

            investigate_query = (
                f"?question={_url_quote(_SPEND_QUESTION, safe='')}"
                f"&report_version_id={MP004_REPORT_V1}"
                "&metric_key=report.known_provider_spend_usd"
            )
            investigate = await fetch(
                "ai-grounded-investigation-v1-spend",
                "GET",
                f"/atlas/ui/investigate{investigate_query}",
                expected_status=200,
                checks=[],
            )
            steps[-1]["verified_assertions"] = _verify(
                [],
                [
                    ("GROUNDED" in investigate.text, "status=GROUNDED"),
                    ("ai_enabled=false" in investigate.text, "ai_enabled=false"),
                    ("usd_cost=0.00" in investigate.text, "usd_cost=0.00"),
                    ("0.021000000000" in investigate.text, "metric_value=0.021000000000"),
                    (
                        f"/atlas/ui/reports/{MP004_REPORT_V1}" in investigate.text,
                        "claim_deeplink_report",
                    ),
                    (
                        f"/atlas/ui/reports/{MP004_REPORT_V1}/trace" in investigate.text,
                        "claim_deeplink_capsule",
                    ),
                    (f"/v1/reports/{MP004_REPORT_V1}" in investigate.text, "claim_deeplink_core"),
                    ("limitations" in investigate.text.lower(), "limitations_present"),
                ],
            )
            mart_link = _report_link_path(
                investigate.text, report_version_id=MP004_REPORT_V1, fragment_prefix="metric-"
            )
            mart_path, _, mart_fragment = mart_link.partition("#")
            trace_path = _exact_path_href(
                investigate.text, f"/atlas/ui/reports/{MP004_REPORT_V1}/trace"
            )

            mart_follow = await fetch(
                "follow-ai-deeplink-mart",
                "GET",
                mart_path,
                expected_status=200,
                checks=[],
            )
            steps[-1]["verified_assertions"] = _verify(
                [],
                [
                    (True, "followed_emitted_deeplink"),
                    (True, "status=200"),
                    (bool(mart_fragment), "deeplink_fragment_preserved"),
                    (
                        f'id="{mart_fragment}"' in mart_follow.text,
                        f'anchor_id_present=id="{mart_fragment}"',
                    ),
                ],
            )
            await fetch(
                "follow-ai-deeplink-trace",
                "GET",
                trace_path,
                expected_status=200,
                checks=[
                    (True, "followed_emitted_deeplink"),
                    (True, "status=200"),
                ],
            )

            capsule = await fetch(
                "evidence-capsule-v1-equality",
                "GET",
                f"/atlas/ui/reports/{MP004_REPORT_V1}/trace",
                expected_status=200,
                checks=[],
            )
            steps[-1]["verified_assertions"] = _verify(
                [],
                [
                    (
                        MP004_V1_MANIFEST_SHA256 in capsule.text,
                        f"manifest_sha256={MP004_V1_MANIFEST_SHA256}",
                    ),
                    (MP004_REPORT_V1 in capsule.text, f"report_version_id={MP004_REPORT_V1}"),
                    ("CURRENT" in capsule.text, "pointer_status=CURRENT"),
                    ("COMPLETE" in capsule.text, "evidence_state=COMPLETE"),
                    (
                        "coverage_passed" in capsule.text and "true" in capsule.text,
                        "coverage_passed=true",
                    ),
                ],
            )

            mutant = await fetch(
                "blocked-mutant-incident-detail",
                "GET",
                f"/atlas/ui/incidents/{MP004_INCIDENT_SQL_MUTANT}",
                expected_status=200,
                checks=[],
            )
            steps[-1]["verified_assertions"] = _verify(
                [],
                [
                    (
                        "UNPUBLISHED_NON_BILLING_EVIDENCE" in mutant.text,
                        "UNPUBLISHED_NON_BILLING_EVIDENCE",
                    ),
                    ("published_eligible=false" in mutant.text, "published_eligible=false"),
                    ("DIFFERENT" in mutant.text, "comparison_status=DIFFERENT"),
                    ("UNDETERMINED" in mutant.text, "business_verdict=UNDETERMINED"),
                    ("0.10" in mutant.text, "customer_charge_sql=0.10"),
                    ("0.05" in mutant.text, "customer_charge_flink_oracle=0.05"),
                    ("MP004-BILLED.customer_charge_usd" in mutant.text, "affected_business_keys"),
                ],
            )

            draft = await fetch(
                "ai-read-only-incident-draft",
                "GET",
                f"/atlas/ui/incidents/{MP004_INCIDENT_SQL_MUTANT}/draft"
                f"?question={_url_quote(_INCIDENT_QUESTION, safe='')}",
                expected_status=200,
                checks=[],
            )
            steps[-1]["verified_assertions"] = _verify(
                [],
                [
                    (
                        "UNPUBLISHED_NON_BILLING_EVIDENCE" in draft.text,
                        "UNPUBLISHED_NON_BILLING_EVIDENCE",
                    ),
                    ("draft_only=true" in draft.text, "draft_only=true"),
                    ("published_eligible=false" in draft.text, "published_eligible=false"),
                    ("not_primary_evidence=true" in draft.text, "not_primary_evidence=true"),
                    ("HYPOTHESIS" in draft.text, "HYPOTHESIS"),
                    (
                        f"/atlas/ui/incidents/{MP004_INCIDENT_SQL_MUTANT}" in draft.text,
                        "incident_backlink",
                    ),
                ],
            )

            stale_v0 = await fetch(
                "stale-v0-investigation",
                "GET",
                "/atlas/ui/investigate?question="
                + _url_quote(_SPEND_QUESTION, safe="")
                + f"&report_version_id={MP004_REPORT_V0}"
                + "&metric_key=report.known_provider_spend_usd",
                expected_status=200,
                checks=[],
            )
            steps[-1]["verified_assertions"] = _verify(
                [],
                [
                    ("GROUNDED" in stale_v0.text, "status=GROUNDED"),
                    ("0.020000000000" in stale_v0.text, "spend=0.020000000000"),
                    (
                        "NOT_CURRENT_VERSION" in stale_v0.text
                        and "STALE VERSION WARNING" in stale_v0.text,
                        "stale_warning_present",
                    ),
                ],
            )

            timeout = await fetch(
                "timeout-abstention",
                "GET",
                "/atlas/ui/investigate?question="
                + _url_quote(_TIMEOUT_QUESTION, safe="")
                + f"&incident_id={MP004_INCIDENT_TIMEOUT}",
                expected_status=200,
                checks=[],
            )
            steps[-1]["verified_assertions"] = _verify(
                [],
                [
                    ("ABSTAINED" in timeout.text, "status=ABSTAINED"),
                    (
                        "abstention_reason=NO_EVIDENCE" in timeout.text,
                        "abstention_reason=NO_EVIDENCE",
                    ),
                    (
                        "undetermined provider outcome (no attributable provider generation)"
                        in timeout.text,
                        "timeout_undetermined_message",
                    ),
                    ("VERIFIED" not in timeout.text, "no_verified_claim"),
                ],
            )

            timeout_draft = await fetch(
                "ai-read-only-timeout-draft",
                "GET",
                f"/atlas/ui/incidents/{MP004_INCIDENT_TIMEOUT}/draft"
                f"?question={_url_quote(_INCIDENT_QUESTION, safe='')}",
                expected_status=200,
                checks=[],
            )
            steps[-1]["verified_assertions"] = _verify(
                [],
                [
                    (
                        "UNPUBLISHED_NON_BILLING_EVIDENCE" in timeout_draft.text,
                        "UNPUBLISHED_NON_BILLING_EVIDENCE",
                    ),
                    ("draft_only=true" in timeout_draft.text, "draft_only=true"),
                    ("published_eligible=false" in timeout_draft.text, "published_eligible=false"),
                    ("UNKNOWN_PROVIDER_OUTCOME" in timeout_draft.text, "UNKNOWN_PROVIDER_OUTCOME"),
                    ("mp004-timeout-att-1" in timeout_draft.text, "timeout_identifier_preserved"),
                    ("VERIFIED" not in timeout_draft.text.upper(), "no_verified_claim"),
                ],
            )

            write_control = await client.request("POST", "/atlas/ui/investigate", headers=headers)
            if write_control.status_code != 405:
                raise AssertionError("write-method 405 control failed")
            steps.append(
                {
                    "step_id": "write-method-405-control",
                    "method": "POST",
                    "path": "/atlas/ui/investigate",
                    "status_code": write_control.status_code,
                    "content_type": write_control.headers.get("content-type", ""),
                    "body_sha256": hashlib.sha256(write_control.content).hexdigest(),
                    "verified_assertions": _verify(
                        [],
                        [
                            (True, "method_not_allowed"),
                            (write_control.headers.get("allow") == "GET", "allow_get"),
                        ],
                    ),
                }
            )
        return steps

    resolved_steps = asyncio.run(_run())
    trace_sha256 = hashlib.sha256(
        json.dumps(resolved_steps, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return {
        "tenant_id": resolved_tenant,
        "origin": MP004_ORIGIN,
        "ai_enabled": bool(getattr(analyst, "ai_enabled", False)),
        "usd_cost": "0.00",
        "step_count": len(resolved_steps),
        "steps": resolved_steps,
        "trace_sha256": trace_sha256,
    }
