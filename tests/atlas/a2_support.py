"""Offline spies and synthetic builders for Atlas A2 tests."""

from __future__ import annotations

import copy
import hashlib
from typing import Any

import httpx

from products.atlas.auth import AuthScope
from products.atlas.errors import AtlasApiNotFoundError
from tests.atlas.support import (
    ORIGIN,
    PERIOD,
    SCOPE,
    SHA_A,
    TENANT_A,
    TENANT_B,
    FixtureVerificationClient,
    SyntheticStore,
    build_incident,
    build_report,
)


class ApiSpyTransport(httpx.BaseTransport):
    """Synthetic verification_api transport with call recording and failure modes."""

    def __init__(
        self,
        store: SyntheticStore,
        *,
        tokens: dict[str, str] | None = None,
    ) -> None:
        self.store = store
        self.tokens = tokens or {"tok-tenant-a": TENANT_A, "tok-tenant-b": TENANT_B}
        self.calls: list[dict[str, Any]] = []
        self.mode: str | None = None

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(
            {
                "method": request.method,
                "path": request.url.path,
                "params": dict(request.url.params),
                "url": str(request.url),
            }
        )
        if self.mode == "timeout":
            raise httpx.ReadTimeout("simulated timeout", request=request)
        if self.mode == "500":
            return httpx.Response(
                500,
                json={
                    "detail": {
                        "code": "internal_error",
                        "trace": "sk-or-v1-SENTINEL-500 Bearer tok-tenant-a",
                    }
                },
            )
        if self.mode == "429":
            return httpx.Response(
                429,
                json={"detail": {"code": "rate_limited"}},
                headers={"Retry-After": "1"},
            )
        if self.mode == "badjson":
            return httpx.Response(200, content=b"not-json-body")
        if self.mode == "400":
            return httpx.Response(400, json={"detail": {"code": "bad_request"}})
        authorization = request.headers.get("Authorization", "")
        if not authorization.startswith("Bearer "):
            return httpx.Response(401, json={"detail": {"code": "unauthorized"}})
        token = authorization[len("Bearer ") :]
        tenant = self.tokens.get(token)
        if tenant is None:
            return httpx.Response(401, json={"detail": {"code": "unauthorized"}})
        scope = AuthScope(tenant_id=tenant, bearer_token=token)
        fake = FixtureVerificationClient(scope, self.store)
        path = request.url.path.rstrip("/") or "/"
        params = request.url.params
        try:
            if request.method != "GET":
                return httpx.Response(405, json={"detail": {"code": "method_not_allowed"}})
            if path == "/v1/reports":
                data: Any = fake.list_reports(
                    scope=params.get("scope"),
                    billing_period_id=params.get("billing_period_id"),
                    origin=params.get("origin"),
                )
            elif path == "/v1/reports/current":
                data = fake.get_current_report(
                    scope=params.get("scope", ""),
                    billing_period_id=params.get("billing_period_id", ""),
                    origin=params.get("origin", ""),
                )
            elif path == "/v1/incidents":
                data = fake.list_incidents()
            elif path == "/v1/coverage-and-limits":
                data = fake.coverage_and_limits()
            elif path.startswith("/v1/reports/"):
                remainder = path[len("/v1/reports/") :]
                parts = remainder.split("/")
                version_id = parts[0]
                if len(parts) == 1:
                    data = fake.get_published_report(version_id)
                elif len(parts) == 2 and parts[1] == "detail":
                    data = fake.get_report_detail(version_id)
                elif len(parts) == 2 and parts[1] == "coverage":
                    data = fake.get_report_coverage(version_id)
                else:
                    return httpx.Response(404, json={"detail": {"code": "not_found"}})
            elif path.startswith("/v1/incidents/"):
                incident_id = path[len("/v1/incidents/") :]
                data = fake.get_incident(incident_id)
            else:
                return httpx.Response(404, json={"detail": {"code": "not_found"}})
        except AtlasApiNotFoundError:
            return httpx.Response(404, json={"detail": {"code": "not_found"}})
        return httpx.Response(200, json=copy.deepcopy(data))


def build_a2_store() -> SyntheticStore:
    store = SyntheticStore()
    report = build_report(report_version_id="ver-2026-11-002")
    store.add_report(
        report,
        {
            "report_version_id": "ver-2026-11-002",
            "run_id": "run-2026-11-002",
            "scope": SCOPE,
            "billing_period_id": PERIOD,
            "origin": ORIGIN,
            "source_manifest_sha256": SHA_A,
            "comparison_status": "EQUAL",
            "business_verdict": "VERIFIED",
            "coverage_passed": True,
            "unresolved_count": 0,
            "exclusion_count": 1,
            "receipt_count": 3,
            "evidence_state": "COMPLETE",
            "profile_disclosure": "SYNTHETIC_LOCAL_ONLY",
            "created_at": "2026-12-01T00:00:00+00:00",
        },
        run_id="run-2026-11-002",
        is_current=True,
    )
    historical = build_report(
        report_version_id="ver-2026-11-001",
        published_at="2026-11-20T12:00:00Z",
        invoice=None,
    )
    store.add_report(
        historical,
        {
            "report_version_id": "ver-2026-11-001",
            "run_id": "run-2026-11-001",
            "scope": SCOPE,
            "billing_period_id": PERIOD,
            "origin": ORIGIN,
            "source_manifest_sha256": SHA_A,
            "comparison_status": "EQUAL",
            "business_verdict": "VERIFIED",
            "coverage_passed": True,
            "unresolved_count": 0,
            "exclusion_count": 1,
            "receipt_count": 2,
            "evidence_state": "COMPLETE",
            "profile_disclosure": "SYNTHETIC_LOCAL_ONLY",
            "created_at": "2026-11-21T00:00:00+00:00",
        },
        run_id="run-2026-11-001",
        is_current=False,
    )
    foreign = build_report(
        tenant_id=TENANT_B,
        report_version_id="ver-foreign-001",
        manifest_sha256="e" * 64,
    )
    store.add_report(foreign, None, run_id="run-foreign-001")
    store.add_incident(TENANT_A, build_incident(incident_id="inc-2026-12-001"))
    store.add_incident(TENANT_B, build_incident(incident_id="inc-foreign-001"))
    return store


def make_chunk(
    *,
    chunk_id: str,
    text: str,
    tenant_id: str = TENANT_A,
    source_type: str = "RUNBOOK",
    version_id: str = "doc-runbook-v1",
    source_manifest_sha256: str = SHA_A,
    stable_source_ref: str | None = None,
    content_sha256: str | None = None,
    origin: str = ORIGIN,
) -> dict[str, Any]:
    computed = (
        content_sha256
        if content_sha256 is not None
        else hashlib.sha256(text.encode("utf-8")).hexdigest()
    )
    return {
        "tenant_id": tenant_id,
        "source_type": source_type,
        "version_id": version_id,
        "source_manifest_sha256": source_manifest_sha256,
        "chunk_id": chunk_id,
        "stable_source_ref": stable_source_ref or f"{source_type}:{version_id}:{chunk_id}",
        "content_sha256": computed,
        "origin": origin,
        "text": text,
    }
