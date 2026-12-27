"""Synthetic fixtures and in-memory verification_api stand-in for Atlas tests.

All fixture data is SYNTHETIC. Offline only; no database, Docker, network,
or paid API calls are made by this module.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from products.atlas.auth import AuthScope
from products.atlas.errors import AtlasApiNotFoundError

SHA_A = "a" * 64
SHA_B = "b" * 64
SHA_C = "c" * 64
SHA_D = "d" * 64

TENANT_A = "tenant-synthetic-a"
TENANT_B = "tenant-synthetic-b"
TENANT_DEMO = "tenant-demo-synthetic"

SCOPE = "synthetic-scope"
PERIOD = "2026-11-01_UTC"
ORIGIN = "SYNTHETIC"


def build_report(
    *,
    tenant_id: str = TENANT_A,
    report_version_id: str = "ver-2026-11-001",
    origin: str = ORIGIN,
    manifest_sha256: str = SHA_A,
    billing_period_id: str = PERIOD,
    published_at: str = "2026-11-30T12:00:00Z",
    business_verdict: str = "VERIFIED",
    spend: str = "0.021000000000",
    charge: str = "0.05",
    invoice: str | None = "0.08",
    source_refs: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "schema_version": "1",
        "report_version_id": report_version_id,
        "tenant_id": tenant_id,
        "origin": origin,
        "source_manifest_sha256": manifest_sha256,
        "published_at": published_at,
        "billing_period_id": billing_period_id,
        "business_verdict": business_verdict,
        "coverage_note": "Declared synthetic scope is covered with explicit exclusions.",
        "source_refs": list(source_refs) if source_refs is not None else [SHA_B],
        "read_only": True,
        "known_provider_spend_usd": spend,
        "customer_charge_usd": charge,
        "invoice_amount_usd": invoice,
    }


def build_coverage(
    report: dict[str, Any],
    *,
    run_id: str = "run-2026-11-001",
    scope: str = SCOPE,
    comparison_status: str = "EQUAL",
    coverage_passed: bool = True,
    unresolved_count: int = 0,
    exclusion_count: int = 1,
    receipt_count: int = 3,
    evidence_state: str = "COMPLETE",
    profile_disclosure: str = "SYNTHETIC_LOCAL_ONLY",
) -> dict[str, Any]:
    return {
        "report_version_id": report["report_version_id"],
        "run_id": run_id,
        "scope": scope,
        "billing_period_id": report["billing_period_id"],
        "origin": report["origin"],
        "source_manifest_sha256": report["source_manifest_sha256"],
        "comparison_status": comparison_status,
        "business_verdict": report["business_verdict"],
        "coverage_passed": coverage_passed,
        "unresolved_count": unresolved_count,
        "exclusion_count": exclusion_count,
        "receipt_count": receipt_count,
        "evidence_state": evidence_state,
        "profile_disclosure": profile_disclosure,
        "created_at": "2026-12-01T00:00:00+00:00",
    }


def build_detail(
    report: dict[str, Any],
    coverage: dict[str, Any] | None,
    *,
    run_id: str = "run-2026-11-001",
    scope: str = SCOPE,
    is_current: bool = True,
    current_pointer_version: int | None = 1,
    previous_report_version_id: str | None = None,
    movement_kind: str = "INITIAL",
) -> dict[str, Any]:
    return {
        "report": copy.deepcopy(report),
        "scope": scope,
        "run_id": run_id,
        "is_current": is_current,
        "current_pointer_version": current_pointer_version,
        "previous_report_version_id": previous_report_version_id,
        "movement_kind": movement_kind,
        "coverage_summary": copy.deepcopy(coverage),
    }


def build_incident(
    *,
    incident_id: str = "inc-2026-12-001",
    origin: str = ORIGIN,
    scope: str = "synthetic-incident-scope",
    comparison_status: str = "DIFFERENT",
    business_verdict: str = "INCOMPLETE",
) -> dict[str, Any]:
    return {
        "incident_id": incident_id,
        "run_id": "run-incident-001",
        "scope": scope,
        "billing_period_id": PERIOD,
        "origin": origin,
        "source_manifest_sha256": SHA_C,
        "comparison_status": comparison_status,
        "business_verdict": business_verdict,
        "published_eligible": False,
        "non_billing_label": "UNPUBLISHED_NON_BILLING_EVIDENCE",
        "approved_by": "operator-synthetic",
        "approved_at": "2026-12-01T00:00:00+00:00",
        "affected_business_keys": ["known_provider_spend_usd", "customer_charge_usd"],
        "coverage_reasons": ["One or more allowlisted business fields differ."],
        "diff_digest": SHA_C,
        "sanitized_slice": [
            {
                "case_id": "case-1",
                "field": "customer_charge_usd",
                "origin": origin,
                "left_value": "0.05",
                "right_value": "0.06",
            }
        ],
        "redacted_references": ["PROVIDER:sha256:" + "d" * 16],
        "summary_note": "One or more allowlisted business fields differ.",
        "created_at": "2026-12-01T00:00:01+00:00",
    }


@dataclass
class SyntheticStore:
    """In-memory SYNTHETIC verification_api records keyed by tenant."""

    reports: dict[str, dict[str, dict[str, Any]]] = field(default_factory=dict)
    details: dict[str, dict[str, dict[str, Any]]] = field(default_factory=dict)
    coverages: dict[str, dict[str, dict[str, Any]]] = field(default_factory=dict)
    pointers: dict[tuple[str, str, str, str], str] = field(default_factory=dict)
    pointer_versions: dict[tuple[str, str, str, str], int] = field(default_factory=dict)
    incidents: dict[str, dict[str, dict[str, Any]]] = field(default_factory=dict)

    def add_report(
        self,
        report: dict[str, Any],
        coverage: dict[str, Any] | None,
        *,
        run_id: str = "run-2026-11-001",
        scope: str = SCOPE,
        is_current: bool = True,
        previous_report_version_id: str | None = None,
    ) -> dict[str, Any]:
        tenant_id = report["tenant_id"]
        version_id = report["report_version_id"]
        detail = build_detail(
            report,
            coverage,
            run_id=run_id,
            scope=scope,
            is_current=is_current,
            previous_report_version_id=previous_report_version_id,
        )
        self.reports.setdefault(tenant_id, {})[version_id] = copy.deepcopy(report)
        self.details.setdefault(tenant_id, {})[version_id] = detail
        if coverage is not None:
            self.coverages.setdefault(tenant_id, {})[version_id] = copy.deepcopy(coverage)
        pointer_key = (
            tenant_id,
            scope,
            report["billing_period_id"],
            report["origin"],
        )
        if is_current or pointer_key not in self.pointers:
            self.pointers[pointer_key] = version_id
            self.pointer_versions[pointer_key] = 1
        return detail

    def set_pointer(
        self,
        *,
        tenant_id: str,
        scope: str,
        billing_period_id: str,
        origin: str,
        report_version_id: str,
        pointer_version: int,
    ) -> None:
        key = (tenant_id, scope, billing_period_id, origin)
        self.pointers[key] = report_version_id
        self.pointer_versions[key] = pointer_version

    def add_incident(self, tenant_id: str, incident: dict[str, Any]) -> None:
        self.incidents.setdefault(tenant_id, {})[incident["incident_id"]] = copy.deepcopy(incident)


class FixtureVerificationClient:
    """Offline stand-in for VerificationApiClient scoped to one AuthScope."""

    def __init__(self, auth_scope: AuthScope, store: SyntheticStore) -> None:
        self._scope = auth_scope
        self._store = store

    @property
    def tenant_id(self) -> str:
        return self._scope.tenant_id

    def _origin_allowed(self, origin: str) -> bool:
        return not (self._scope.origin_filter is not None and origin != self._scope.origin_filter)

    def _current_version_id(
        self, *, scope: str, billing_period_id: str, origin: str
    ) -> tuple[str | None, int | None]:
        key = (self._scope.tenant_id, scope, billing_period_id, origin)
        return self._store.pointers.get(key), self._store.pointer_versions.get(key)

    def list_reports(
        self,
        *,
        scope: str | None = None,
        billing_period_id: str | None = None,
        origin: str | None = None,
    ) -> dict[str, Any]:
        if origin is not None and not self._origin_allowed(origin):
            return {
                "read_only": True,
                "anonymous": self._scope.anonymous,
                "origin_scope": self._scope.origin_filter or "ALL_TENANT_ORIGINS",
                "items": [],
            }
        items: list[dict[str, Any]] = []
        for version_id, detail in self._store.details.get(self.transaction_tenant, {}).items():
            report = detail["report"]
            if origin is not None and report["origin"] != origin:
                continue
            if not self._origin_allowed(report["origin"]):
                continue
            if scope is not None and detail["scope"] != scope:
                continue
            if billing_period_id is not None and report["billing_period_id"] != billing_period_id:
                continue
            current_id, pointer_version = self._current_version_id(
                scope=detail["scope"],
                billing_period_id=report["billing_period_id"],
                origin=report["origin"],
            )
            coverage = self._store.coverages.get(self._scope.tenant_id, {}).get(version_id)
            summary = None
            if coverage is not None:
                summary = {
                    "evidence_state": coverage["evidence_state"],
                    "coverage_passed": coverage["coverage_passed"],
                    "exclusion_count": coverage["exclusion_count"],
                    "receipt_count": coverage["receipt_count"],
                    "profile_disclosure": coverage["profile_disclosure"],
                }
            items.append(
                {
                    "report": copy.deepcopy(report),
                    "scope": detail["scope"],
                    "run_id": detail["run_id"],
                    "is_current": current_id == version_id,
                    "current_pointer_version": pointer_version,
                    "previous_report_version_id": detail["previous_report_version_id"],
                    "movement_kind": detail["movement_kind"],
                    "coverage_summary": summary,
                }
            )
        items.sort(
            key=lambda item: (
                item["report"]["published_at"],
                item["report"]["report_version_id"],
            ),
            reverse=True,
        )
        return {
            "read_only": True,
            "anonymous": self._scope.anonymous,
            "origin_scope": self._scope.origin_filter or "ALL_TENANT_ORIGINS",
            "items": items,
        }

    @property
    def transaction_tenant(self) -> str:
        return self._scope.tenant_id

    def get_current_report(
        self, *, scope: str, billing_period_id: str, origin: str
    ) -> dict[str, Any]:
        if not self._origin_allowed(origin):
            raise AtlasApiNotFoundError("report_not_found")
        current_id, _ = self._current_version_id(
            scope=scope, billing_period_id=billing_period_id, origin=origin
        )
        if current_id is None:
            raise AtlasApiNotFoundError("report_not_found")
        report = self._store.reports.get(self._scope.tenant_id, {}).get(current_id)
        if report is None:
            raise AtlasApiNotFoundError("report_not_found")
        return copy.deepcopy(report)

    def get_published_report(self, report_version_id: str) -> dict[str, Any]:
        report = self._store.reports.get(self._scope.tenant_id, {}).get(report_version_id)
        if report is None or not self._origin_allowed(report["origin"]):
            raise AtlasApiNotFoundError("report_not_found")
        return copy.deepcopy(report)

    def get_report_detail(self, report_version_id: str) -> dict[str, Any]:
        detail = self._store.details.get(self._scope.tenant_id, {}).get(report_version_id)
        if detail is None or not self._origin_allowed(detail["report"]["origin"]):
            raise AtlasApiNotFoundError("report_not_found")
        current_id, pointer_version = self._current_version_id(
            scope=detail["scope"],
            billing_period_id=detail["report"]["billing_period_id"],
            origin=detail["report"]["origin"],
        )
        result = copy.deepcopy(detail)
        result["is_current"] = current_id == report_version_id
        result["current_pointer_version"] = pointer_version
        return result

    def get_report_coverage(self, report_version_id: str) -> dict[str, Any]:
        coverage = self._store.coverages.get(self._scope.tenant_id, {}).get(report_version_id)
        if coverage is None or not self._origin_allowed(coverage["origin"]):
            raise AtlasApiNotFoundError("coverage_summary_not_found")
        return copy.deepcopy(coverage)

    def list_incidents(self) -> dict[str, Any]:
        items = [
            copy.deepcopy(incident)
            for incident in self._store.incidents.get(self._scope.tenant_id, {}).values()
            if self._origin_allowed(incident["origin"])
        ]
        return {
            "read_only": True,
            "non_billing_label": "UNPUBLISHED_NON_BILLING_EVIDENCE",
            "items": items,
        }

    def get_incident(self, incident_id: str) -> dict[str, Any]:
        incident = self._store.incidents.get(self._scope.tenant_id, {}).get(incident_id)
        if incident is None or not self._origin_allowed(incident["origin"]):
            raise AtlasApiNotFoundError("incident_not_found")
        return copy.deepcopy(incident)

    def coverage_and_limits(self) -> dict[str, Any]:
        return {
            "read_only": True,
            "tenant_id": self._scope.tenant_id,
            "anonymous": self._scope.anonymous,
            "origin": "SYNTHETIC",
            "deployment_mode": "local_demo",
            "public_deployment": False,
        }

    def close(self) -> None:
        return None


def make_auth_config(
    *, tokens: dict[str, str] | None = None, public_demo_tenant: str | None = None
) -> Any:
    from products.atlas.auth import AtlasAuthConfig

    config = AtlasAuthConfig(public_demo_tenant=public_demo_tenant)
    for token, tenant_id in (tokens or {}).items():
        config.register_token(token, tenant_id=tenant_id)
    return config
