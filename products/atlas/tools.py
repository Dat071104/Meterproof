"""Closed allowlist of four typed read-only Atlas tools (A2.1)."""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from products.atlas.auth import AuthScope
from products.atlas.boundary import ALLOWED_ATLAS_TOOLS
from products.atlas.client import validate_path_segment
from products.atlas.errors import (
    AtlasApiAuthError,
    AtlasApiError,
    AtlasApiNotFoundError,
    AtlasApiRateLimitedError,
    AtlasApiRequestError,
    AtlasApiTimeoutError,
    AtlasApiTransientError,
    AtlasUnsafeRequestError,
)
from products.atlas.evidence_graph import (
    EvidenceIntegrityError,
    build_evidence_capsule,
    verify_evidence_capsule_integrity,
)
from products.atlas.mart import (
    ALLOWED_ORIGINS,
    CANONICAL_REPORT_METRIC_KEYS,
    AtlasKpiMart,
    BindingKey,
    BindingKeyError,
    MartPayloadError,
    build_report_metrics,
    project_incident_non_billing,
)
from products.atlas.telemetry import ToolBudgetPolicy, ToolMetricsCollector


class ForbiddenToolError(ValueError):
    """The requested tool name is not in the closed four-tool allowlist."""


@dataclass
class ToolResult:
    """Typed result of one allowlisted read-only tool invocation."""

    tool_name: str
    status: str
    binding_key: dict[str, Any] | None = None
    incident_id: str | None = None
    pointer_status: str | None = None
    data: Any = None
    error_code: str | None = None


def _origin_permitted(scope: AuthScope, origin: Any) -> bool:
    if not isinstance(origin, str) or origin not in ALLOWED_ORIGINS:
        return False
    if scope.origin_filter is not None and origin != scope.origin_filter:
        return False
    return not (scope.anonymous and origin != "SYNTHETIC")


def _validate_scope(scope: Any) -> AuthScope:
    if not isinstance(scope, AuthScope):
        raise TypeError("auth_scope must be an AuthScope")
    return scope


def _closed_params(
    params: Any, *, required: set[str], optional: set[str] | None = None
) -> dict[str, Any]:
    if not isinstance(params, Mapping):
        raise TypeError("params must be a mapping")
    if "tenant_id" in params:
        raise ValueError("tenant_id must never be supplied by untrusted params")
    allowed = required | (optional or set())
    if not required.issubset(params):
        raise ValueError("missing required typed arguments")
    if set(params) - allowed:
        raise ValueError("unexpected typed arguments")
    cleaned: dict[str, Any] = {}
    for key in set(params):
        value = params[key]
        if not isinstance(value, str) or not value.strip() or "\n" in value or "\r" in value:
            raise ValueError(f"{key} must be a non-blank single-line string")
        cleaned[key] = value
    return cleaned


class AtlasToolRegistry:
    """Dispatch only the exact four allowlisted typed read-only tools."""

    def __init__(
        self,
        client_factory: Callable[[AuthScope], Any],
        *,
        mart: AtlasKpiMart | None = None,
        telemetry: ToolMetricsCollector | None = None,
        budget_policy: ToolBudgetPolicy | None = None,
    ) -> None:
        if not callable(client_factory):
            raise TypeError("client_factory must be callable")
        self._client_factory = client_factory
        self._mart = mart or AtlasKpiMart()
        self._telemetry = telemetry
        self._budget_policy = budget_policy or ToolBudgetPolicy()
        self._handlers: dict[str, Callable[[Any, AuthScope, dict[str, Any]], ToolResult]] = {
            "get_published_report": self._tool_get_published_report,
            "get_metric": self._tool_get_metric,
            "get_evidence": self._tool_get_evidence,
            "get_incident": self._tool_get_incident,
        }
        if tuple(self._handlers) != ALLOWED_ATLAS_TOOLS:
            raise RuntimeError("tool registry must exactly match ALLOWED_ATLAS_TOOLS")

    @property
    def allowed_tool_names(self) -> tuple[str, ...]:
        return ALLOWED_ATLAS_TOOLS

    def _record(
        self,
        tool_name: str,
        status: str,
        latency_ms: float,
        *,
        error_code: str | None = None,
    ) -> None:
        if self._telemetry is not None:
            self._telemetry.record_call(
                tool_name,
                status,
                latency_ms,
                error_reason=error_code if status != "OK" else None,
            )

    @staticmethod
    def _invalid(tool_name: str) -> ToolResult:
        return ToolResult(
            tool_name=tool_name,
            status="TOOL_ERROR",
            error_code="INVALID_ARGUMENT",
            data=None,
        )

    def _validate_tool_params(
        self, tool_name: str, params: Any
    ) -> tuple[dict[str, str] | None, str | None]:
        try:
            if tool_name == "get_published_report":
                cleaned = _closed_params(
                    params, required={"report_version_id"}, optional={"request_id"}
                )
                validate_path_segment(cleaned["report_version_id"], field_name="report_version_id")
            elif tool_name == "get_metric":
                cleaned = _closed_params(
                    params,
                    required={"report_version_id", "metric_key"},
                    optional={"request_id"},
                )
                validate_path_segment(cleaned["report_version_id"], field_name="report_version_id")
                if cleaned["metric_key"] not in CANONICAL_REPORT_METRIC_KEYS:
                    raise ValueError("metric_key is not a canonical report metric key")
            elif tool_name == "get_evidence":
                cleaned = _closed_params(
                    params, required={"report_version_id"}, optional={"request_id"}
                )
                validate_path_segment(cleaned["report_version_id"], field_name="report_version_id")
            else:
                cleaned = _closed_params(params, required={"incident_id"}, optional={"request_id"})
                validate_path_segment(cleaned["incident_id"], field_name="incident_id")
        except (ValueError, TypeError, AtlasUnsafeRequestError, BindingKeyError):
            return None, None
        request_id = cleaned.pop("request_id", None)
        if request_id is not None and (
            not request_id.strip()
            or len(request_id) > 128
            or " " in request_id
            or "\n" in request_id
            or "\r" in request_id
        ):
            return None, None
        return cleaned, request_id

    def dispatch(
        self,
        tool_name: str,
        *,
        auth_scope: AuthScope,
        params: Mapping[str, Any],
    ) -> ToolResult:
        if not isinstance(tool_name, str) or tool_name not in self._handlers:
            raise ForbiddenToolError("tool name is outside the closed read-only allowlist")
        started = time.perf_counter()
        try:
            scope = _validate_scope(auth_scope)
        except TypeError:
            self._record(tool_name, "TOOL_ERROR", 0.0, error_code="INVALID_ARGUMENT")
            return self._invalid(tool_name)
        cleaned_params, request_id = self._validate_tool_params(tool_name, params)
        if cleaned_params is None:
            self._record(tool_name, "TOOL_ERROR", 0.0, error_code="INVALID_ARGUMENT")
            return self._invalid(tool_name)

        if self._budget_policy.circuit_open():
            if self._telemetry is not None:
                self._telemetry.record_circuit_open()
            self._record(tool_name, "CIRCUIT_OPEN", 0.0, error_code="CIRCUIT_OPEN")
            return ToolResult(tool_name=tool_name, status="CIRCUIT_OPEN", error_code="CIRCUIT_OPEN")

        token_material = scope.bearer_token or "anonymous"
        token_key = hashlib.sha256(token_material.encode("utf-8")).hexdigest()
        rate_allowed, _retry = self._budget_policy.check_token_rate(token_key)
        if not rate_allowed:
            if self._telemetry is not None:
                self._telemetry.record_rate_limit_rejection()
            self._record(tool_name, "RATE_LIMITED", 0.0, error_code="RATE_LIMITED")
            return ToolResult(tool_name=tool_name, status="RATE_LIMITED", error_code="RATE_LIMITED")

        if request_id is not None and not self._budget_policy.allow_request_call(request_id):
            if self._telemetry is not None:
                self._telemetry.record_budget_rejection()
            self._record(tool_name, "TOOL_ERROR", 0.0, error_code="BUDGET_EXCEEDED")
            return ToolResult(
                tool_name=tool_name,
                status="TOOL_ERROR",
                error_code="BUDGET_EXCEEDED",
                data=None,
            )

        result: ToolResult
        try:
            client = self._client_factory(scope)
            try:
                result = self._handlers[tool_name](client, scope, cleaned_params)
            finally:
                close = getattr(client, "close", None)
                if callable(close):
                    close()
            if result.status == "OK" or result.status == "NO_EVIDENCE":
                self._budget_policy.record_success()
            else:
                self._budget_policy.record_failure()
        except AtlasApiNotFoundError:
            self._budget_policy.record_success()
            result = ToolResult(
                tool_name=tool_name, status="NO_EVIDENCE", error_code="NO_EVIDENCE", data=None
            )
        except AtlasApiTimeoutError:
            self._budget_policy.record_failure()
            result = ToolResult(
                tool_name=tool_name, status="TOOL_ERROR", error_code="TIMEOUT", data=None
            )
        except AtlasApiRateLimitedError:
            self._budget_policy.record_failure()
            result = ToolResult(
                tool_name=tool_name,
                status="RATE_LIMITED",
                error_code="UPSTREAM_RATE_LIMITED",
                data=None,
            )
        except AtlasApiTransientError:
            self._budget_policy.record_failure()
            result = ToolResult(
                tool_name=tool_name,
                status="TOOL_ERROR",
                error_code="UPSTREAM_ERROR",
                data=None,
            )
        except (AtlasApiAuthError, AtlasApiRequestError):
            self._budget_policy.record_failure()
            result = ToolResult(
                tool_name=tool_name,
                status="TOOL_ERROR",
                error_code="UPSTREAM_ERROR",
                data=None,
            )
        except (AtlasApiError, MartPayloadError, EvidenceIntegrityError, ValueError):
            self._budget_policy.record_failure()
            result = ToolResult(
                tool_name=tool_name,
                status="TOOL_ERROR",
                error_code="UPSTREAM_PAYLOAD_ERROR",
                data=None,
            )
        except Exception:  # noqa: BLE001 - sanitized fail-closed boundary
            self._budget_policy.record_failure()
            result = ToolResult(
                tool_name=tool_name, status="TOOL_ERROR", error_code="TOOL_ERROR", data=None
            )
        latency_ms = (time.perf_counter() - started) * 1000.0
        self._record(tool_name, result.status, latency_ms, error_code=result.error_code)
        return result

    # --- tool handlers -----------------------------------------------------

    @staticmethod
    def _current_pointer_id(
        client: Any, detail: Mapping[str, Any], report: Mapping[str, Any]
    ) -> str | None:
        try:
            current = client.get_current_report(
                scope=str(detail.get("scope", "")),
                billing_period_id=str(report.get("billing_period_id", "")),
                origin=str(report.get("origin", "")),
            )
        except AtlasApiError:
            return None
        if isinstance(current, Mapping):
            value = current.get("report_version_id")
            if isinstance(value, str) and value:
                return value
        return None

    @staticmethod
    def _binding_text(mapping: Mapping[str, Any], key: str, field_name: str) -> str:
        value = mapping.get(key)
        if not isinstance(value, str) or not value.strip() or "\n" in value or "\r" in value:
            raise MartPayloadError(f"{field_name} must be a non-blank string")
        return value

    @staticmethod
    def _binding_from_detail(detail: Mapping[str, Any], report: Mapping[str, Any]) -> BindingKey:
        return BindingKey(
            tenant_id=AtlasToolRegistry._binding_text(report, "tenant_id", "tenant_id"),
            report_version_id=AtlasToolRegistry._binding_text(
                report, "report_version_id", "report_version_id"
            ),
            source_manifest_sha256=AtlasToolRegistry._binding_text(
                report, "source_manifest_sha256", "source_manifest_sha256"
            ),
            run_id=AtlasToolRegistry._binding_text(detail, "run_id", "run_id"),
            scope=AtlasToolRegistry._binding_text(detail, "scope", "scope"),
            billing_period_id=AtlasToolRegistry._binding_text(
                report, "billing_period_id", "billing_period_id"
            ),
            origin=AtlasToolRegistry._binding_text(report, "origin", "origin"),
        )

    def _load_report(
        self,
        client: Any,
        scope: AuthScope,
        report_version_id: str,
        *,
        include_coverage: bool,
    ) -> tuple[Mapping[str, Any], Mapping[str, Any], Mapping[str, Any] | None, str | None]:
        detail = client.get_report_detail(report_version_id)
        if not isinstance(detail, Mapping) or not isinstance(detail.get("report"), Mapping):
            raise MartPayloadError("malformed report detail")
        report = detail["report"]
        if report.get("report_version_id") != report_version_id:
            raise MartPayloadError("report detail does not match requested report_version_id")
        if not isinstance(report.get("tenant_id"), str) or not report["tenant_id"].strip():
            raise MartPayloadError("report missing tenant_id")
        if report.get("tenant_id") != scope.tenant_id:
            raise AtlasApiNotFoundError("report not found")
        if not isinstance(report.get("origin"), str) or not report["origin"].strip():
            raise MartPayloadError("report missing origin")
        if not _origin_permitted(scope, report.get("origin")):
            raise AtlasApiNotFoundError("report not found")
        coverage: Mapping[str, Any] | None = None
        if include_coverage:
            try:
                coverage = client.get_report_coverage(report_version_id)
            except AtlasApiNotFoundError:
                coverage = None
        current_id = self._current_pointer_id(client, detail, report)
        return detail, report, coverage, current_id

    def _tool_get_published_report(
        self, client: Any, scope: AuthScope, params: dict[str, Any]
    ) -> ToolResult:
        detail, report, _coverage, current_id = self._load_report(
            client, scope, params["report_version_id"], include_coverage=False
        )
        binding = self._binding_from_detail(detail, report)
        binding_dict = binding.to_dict()
        if current_id is None:
            pointer_status = "UNKNOWN_POINTER_STATUS"
        elif current_id == binding.report_version_id:
            pointer_status = "CURRENT"
        else:
            pointer_status = "NOT_CURRENT_VERSION"
        stale_warning = pointer_status != "CURRENT"
        data = {
            "report": dict(report),
            "scope": detail.get("scope"),
            "run_id": detail.get("run_id"),
            "binding_key": binding_dict,
            "pointer_status": pointer_status,
            "stale_warning": stale_warning,
            "source_tool": "get_published_report",
        }
        return ToolResult(
            tool_name="get_published_report",
            status="OK",
            binding_key=binding_dict,
            pointer_status=pointer_status,
            data=data,
        )

    def _tool_get_metric(self, client: Any, scope: AuthScope, params: dict[str, Any]) -> ToolResult:
        detail, report, coverage, current_id = self._load_report(
            client, scope, params["report_version_id"], include_coverage=True
        )
        manifest = report.get("source_manifest_sha256")
        if not isinstance(manifest, str) or not manifest:
            raise MartPayloadError("report missing manifest digest")
        document = build_report_metrics(
            detail,
            coverage,
            tenant_id=scope.tenant_id,
            current_report_version_id=current_id,
        )
        if document["evidence_state"] == "COMPLETE":
            cached = self._mart.get_report(
                scope.tenant_id,
                params["report_version_id"],
                manifest,
                current_report_version_id=current_id,
            )
            if cached is None:
                self._mart.put_report(
                    detail,
                    coverage,
                    tenant_id=scope.tenant_id,
                    current_report_version_id=current_id,
                )
        metric_key = params["metric_key"]
        metric = document["metrics"][metric_key]
        data = {
            **metric,
            "metric_key": metric_key,
            "binding_key": document["binding_key"],
            "pointer_status": document["pointer_status"],
            "stale_warning": document["stale_warning"],
            "source_tool": "get_metric",
        }
        return ToolResult(
            tool_name="get_metric",
            status="OK",
            binding_key=document["binding_key"],
            pointer_status=document["pointer_status"],
            data=data,
        )

    def _tool_get_evidence(
        self, client: Any, scope: AuthScope, params: dict[str, Any]
    ) -> ToolResult:
        detail, _report, coverage, current_id = self._load_report(
            client, scope, params["report_version_id"], include_coverage=True
        )
        capsule = build_evidence_capsule(
            detail,
            coverage,
            tenant_id=scope.tenant_id,
            current_report_version_id=current_id,
        )
        verify_evidence_capsule_integrity(capsule, expected_tenant_id=scope.tenant_id)
        return ToolResult(
            tool_name="get_evidence",
            status="OK",
            binding_key=capsule["binding_key"],
            pointer_status=capsule["pointer_status"],
            data=capsule,
        )

    def _tool_get_incident(
        self, client: Any, scope: AuthScope, params: dict[str, Any]
    ) -> ToolResult:
        incident_id = params["incident_id"]
        raw = client.get_incident(incident_id)
        if not isinstance(raw, Mapping):
            raise MartPayloadError("malformed incident projection")
        if "tenant_id" in raw and raw.get("tenant_id") != scope.tenant_id:
            raise AtlasApiNotFoundError("incident not found")
        if not _origin_permitted(scope, raw.get("origin")):
            raise AtlasApiNotFoundError("incident not found")
        projection = project_incident_non_billing(raw, tenant_id=scope.tenant_id)
        return ToolResult(
            tool_name="get_incident",
            status="OK",
            binding_key=None,
            incident_id=incident_id,
            pointer_status=None,
            data=projection,
        )
