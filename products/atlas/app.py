"""Scoped read-only FastAPI service for Atlas A1.4 (and A2 integration hooks)."""

from __future__ import annotations

import hashlib
import math
import re
import time
from collections import OrderedDict, deque
from collections.abc import Callable, Mapping
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from starlette.middleware.base import RequestResponseEndpoint

from products.atlas.analyst_graph import (
    IncidentNotFoundError,
    IncidentUpstreamError,
    QuestionValidationError,
)
from products.atlas.auth import AtlasAuthConfig, AuthScope
from products.atlas.dashboard import (
    ATLAS_CSP_HEADER,
    render_compare_page,
    render_error_page,
    render_incident_detail_page,
    render_incident_draft_page,
    render_investigate_page,
    render_overview_page,
    render_report_detail_page,
    render_trace_page,
)
from products.atlas.errors import (
    AtlasApiAuthError,
    AtlasApiNotFoundError,
    AtlasApiRateLimitedError,
    AtlasApiRequestError,
    AtlasApiTransientError,
    AtlasAuthError,
    AtlasUnsafeRequestError,
)
from products.atlas.evidence_graph import (
    EvidenceIntegrityError,
    build_evidence_capsule,
    verify_evidence_capsule_integrity,
)
from products.atlas.mart import (
    ALLOWED_ORIGINS,
    AtlasKpiMart,
    MartPayloadError,
    build_report_metrics,
    project_incident_non_billing,
)
from products.atlas.telemetry import ToolMetricsCollector

_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
_FILTER_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
_LIMIT_RE = re.compile(r"^[0-9]{1,3}$")
_NON_BILLING_LABEL = "UNPUBLISHED_NON_BILLING_EVIDENCE"


class _SlidingWindowLimiter:
    def __init__(
        self,
        *,
        max_requests: int,
        window_seconds: float,
        clock: Callable[[], float],
        max_buckets: int = 4096,
    ) -> None:
        if max_requests < 1 or window_seconds <= 0:
            raise ValueError("rate limiter requires max_requests >= 1 and window > 0")
        if isinstance(max_buckets, bool) or not isinstance(max_buckets, int) or max_buckets < 1:
            raise ValueError("rate limiter max_buckets must be an integer >= 1")
        self._max_requests = max_requests
        self._window_seconds = window_seconds
        self._clock = clock
        self._max_buckets = max_buckets
        self._buckets: OrderedDict[str, deque[float]] = OrderedDict()

    def _evict_if_needed(self, cutoff: float) -> None:
        if len(self._buckets) < self._max_buckets:
            return
        for key in list(self._buckets):
            bucket = self._buckets[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if not bucket:
                del self._buckets[key]
            if len(self._buckets) < self._max_buckets:
                return
        while len(self._buckets) >= self._max_buckets:
            self._buckets.popitem(last=False)

    def allow(self, key: str) -> tuple[bool, int]:
        now = self._clock()
        cutoff = now - self._window_seconds
        bucket = self._buckets.get(key)
        if bucket is None:
            self._evict_if_needed(cutoff)
            bucket = deque()
            self._buckets[key] = bucket
        else:
            self._buckets.move_to_end(key)
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= self._max_requests:
            oldest = bucket[0]
            retry_after = max(1, math.ceil(oldest + self._window_seconds - now))
            return False, retry_after
        bucket.append(now)
        return True, 0


def _security_headers[ResponseT: Response](response: ResponseT) -> ResponseT:
    response.headers.setdefault("Content-Security-Policy", ATLAS_CSP_HEADER)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Cache-Control", "no-store")
    return response


def _json_error(
    status_code: int, code: str, *, headers: dict[str, str] | None = None
) -> JSONResponse:
    return _security_headers(
        JSONResponse(
            status_code=status_code,
            content={"detail": {"code": code}},
            headers=headers,
        )
    )


def _validate_identifier(value: str | None, *, code: str = "invalid_identifier") -> str:
    if (
        not isinstance(value, str)
        or _ID_RE.fullmatch(value) is None
        or value in {".", ".."}
        or ".." in value
    ):
        raise HTTPException(status_code=400, detail={"code": code})
    return value


def _validate_filter(value: str | None, *, name: str) -> str | None:
    if value is None:
        return None
    if (
        not isinstance(value, str)
        or _FILTER_RE.fullmatch(value) is None
        or value in {".", ".."}
        or ".." in value
    ):
        raise HTTPException(status_code=400, detail={"code": f"invalid_{name}"})
    return value


def _parse_limit(request: Request, *, default: int = 50) -> int:
    values = request.query_params.getlist("limit")
    if not values:
        return default
    if len(values) != 1:
        raise HTTPException(status_code=400, detail={"code": "invalid_limit"})
    raw = values[0]
    if _LIMIT_RE.fullmatch(raw) is None:
        raise HTTPException(status_code=400, detail={"code": "invalid_limit"})
    limit = int(raw)
    if limit < 1 or limit > 100:
        raise HTTPException(status_code=400, detail={"code": "invalid_limit"})
    return limit


def _tenant_override_present(request: Request) -> bool:
    if "x-tenant-id" in request.headers:
        return True
    return any(key.lower() == "tenant_id" for key in request.query_params)


def _single_query_value(request: Request, name: str, *, code: str) -> str | None:
    values = request.query_params.getlist(name)
    if not values:
        return None
    if len(values) != 1:
        raise HTTPException(status_code=400, detail={"code": code})
    return values[0]


def _invalid_question() -> HTTPException:
    return HTTPException(status_code=400, detail={"code": "invalid_question"})


def _resolve_question(request: Request, *, allow_q_alias: bool, required: bool) -> str | None:
    question_values = request.query_params.getlist("question")
    q_values = request.query_params.getlist("q") if allow_q_alias else []
    if question_values and q_values:
        raise _invalid_question()
    if len(question_values) > 1 or len(q_values) > 1:
        raise _invalid_question()
    values = question_values or q_values
    if not values:
        if required:
            raise _invalid_question()
        return None
    question = values[0]
    if (
        not question.strip()
        or len(question) > 1000
        or "\x00" in question
        or "\n" in question
        or "\r" in question
    ):
        raise _invalid_question()
    return question


def _require_compare_ids(request: Request) -> tuple[str, str]:
    left = _single_query_value(request, "left", code="invalid_identifier")
    right = _single_query_value(request, "right", code="invalid_identifier")
    if left is None or right is None:
        raise HTTPException(status_code=400, detail={"code": "missing_comparison_ids"})
    return _validate_identifier(left), _validate_identifier(right)


def _origin_permitted(scope: AuthScope, origin: Any) -> bool:
    if not isinstance(origin, str) or origin not in ALLOWED_ORIGINS:
        return False
    if scope.origin_filter is not None and origin != scope.origin_filter:
        return False
    return not (scope.anonymous and origin != "SYNTHETIC")


def _upstream_failure(exc: Exception) -> HTTPException:
    if isinstance(exc, AtlasUnsafeRequestError):
        return HTTPException(status_code=400, detail={"code": "invalid_identifier"})
    if isinstance(exc, AtlasApiNotFoundError):
        return HTTPException(status_code=404, detail={"code": "not_found"})
    if isinstance(exc, (AtlasApiRateLimitedError,)):
        return HTTPException(status_code=429, detail={"code": "upstream_rate_limited"})
    if isinstance(exc, (AtlasApiAuthError, AtlasApiTransientError)):
        return HTTPException(status_code=503, detail={"code": "read_storage_unavailable"})
    if isinstance(exc, AtlasApiRequestError):
        return HTTPException(status_code=502, detail={"code": "upstream_request_error"})
    return HTTPException(status_code=502, detail={"code": "upstream_error"})


def _client_close(client: Any) -> None:
    close = getattr(client, "close", None)
    if callable(close):
        close()


def create_atlas_app(
    *,
    client_factory: Callable[[AuthScope], Any],
    auth_config: AtlasAuthConfig,
    mart: AtlasKpiMart | None = None,
    retrieval: Any = None,
    telemetry: Any = None,
    analyst: Any = None,
    rate_limit_requests: int = 60,
    rate_limit_window_seconds: float = 60.0,
    max_request_bytes: int = 16384,
    clock: Callable[[], float] | None = None,
) -> FastAPI:
    """Build the read-only Atlas FastAPI app with strict server-side auth and limits."""
    if not callable(client_factory):
        raise TypeError("client_factory must be callable")
    if not isinstance(auth_config, AtlasAuthConfig):
        raise TypeError("auth_config must be an AtlasAuthConfig")
    if max_request_bytes <= 0:
        raise ValueError("max_request_bytes must be positive")
    clock_fn = clock or time.monotonic
    kpi_mart = mart or AtlasKpiMart()
    resolved_telemetry = telemetry if telemetry is not None else ToolMetricsCollector()
    limiter = _SlidingWindowLimiter(
        max_requests=rate_limit_requests,
        window_seconds=rate_limit_window_seconds,
        clock=clock_fn,
        max_buckets=4096,
    )
    anon_limiter = _SlidingWindowLimiter(
        max_requests=rate_limit_requests,
        window_seconds=rate_limit_window_seconds,
        clock=clock_fn,
        max_buckets=1024,
    )
    app = FastAPI(
        title="METERPROOF Atlas read-only API",
        version="1.0.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.auth_config = auth_config
    app.state.mart = kpi_mart
    app.state.retrieval = retrieval
    app.state.telemetry = resolved_telemetry
    app.state.analyst = analyst
    app.state.rate_limiter = limiter
    app.state.anon_rate_limiter = anon_limiter

    def _scope(request: Request) -> AuthScope:
        scope = getattr(request.state, "auth_scope", None)
        if not isinstance(scope, AuthScope):
            raise HTTPException(status_code=401, detail={"code": "unauthorized"})
        return scope

    def _client(scope: AuthScope) -> Any:
        try:
            return client_factory(scope)
        except Exception as exc:  # noqa: BLE001 - sanitized upstream boundary
            raise _upstream_failure(exc) from None

    def _allowed_origin_or_400(scope: AuthScope, origin: str | None) -> str | None:
        if origin is not None:
            if origin not in ALLOWED_ORIGINS:
                raise HTTPException(status_code=400, detail={"code": "invalid_origin"})
            if scope.origin_filter is not None and origin != scope.origin_filter:
                raise HTTPException(status_code=400, detail={"code": "origin_scope_forbidden"})
            if scope.anonymous and origin != "SYNTHETIC":
                raise HTTPException(status_code=400, detail={"code": "origin_scope_forbidden"})
            return origin
        if scope.origin_filter is not None:
            return scope.origin_filter
        return None

    def _list_report_items(
        client: Any,
        scope: AuthScope,
        *,
        scope_filter: str | None,
        billing_period_id: str | None,
        origin: str | None,
    ) -> list[dict[str, Any]]:
        try:
            response = client.list_reports(
                scope=scope_filter,
                billing_period_id=billing_period_id,
                origin=origin,
            )
        except (
            AtlasApiNotFoundError,
            AtlasApiAuthError,
            AtlasApiRateLimitedError,
            AtlasApiTransientError,
            AtlasApiRequestError,
            AtlasUnsafeRequestError,
        ) as exc:
            raise _upstream_failure(exc) from None
        if not isinstance(response, Mapping):
            raise HTTPException(status_code=502, detail={"code": "upstream_payload_error"})
        raw_items = response.get("items", [])
        if not isinstance(raw_items, list):
            raise HTTPException(status_code=502, detail={"code": "upstream_payload_error"})
        items: list[dict[str, Any]] = []
        for item in raw_items:
            if not isinstance(item, Mapping):
                continue
            report = item.get("report")
            if not isinstance(report, Mapping):
                continue
            if report.get("tenant_id") != scope.tenant_id:
                continue
            if not _origin_permitted(scope, report.get("origin")):
                continue
            is_current = bool(item.get("is_current"))
            pointer_version = item.get("current_pointer_version")
            if is_current:
                pointer_status = "CURRENT"
            elif pointer_version is not None:
                pointer_status = "NOT_CURRENT_VERSION"
            else:
                pointer_status = "UNKNOWN_POINTER_STATUS"
            items.append(
                {
                    "report_version_id": report.get("report_version_id"),
                    "tenant_id": scope.tenant_id,
                    "origin": report.get("origin"),
                    "scope": item.get("scope"),
                    "run_id": item.get("run_id"),
                    "billing_period_id": report.get("billing_period_id"),
                    "source_manifest_sha256": report.get("source_manifest_sha256"),
                    "published_at": report.get("published_at"),
                    "business_verdict": report.get("business_verdict"),
                    "pointer_status": pointer_status,
                    "stale_warning": pointer_status != "CURRENT",
                    "is_current": pointer_status == "CURRENT",
                    "current_pointer_version": pointer_version,
                    "previous_report_version_id": item.get("previous_report_version_id"),
                    "coverage_summary": item.get("coverage_summary"),
                }
            )
        return items

    def _load_report_bundle(
        client: Any,
        scope: AuthScope,
        report_version_id: str,
    ) -> tuple[dict[str, Any], dict[str, Any], Mapping[str, Any] | None, str | None]:
        """Fetch detail/coverage/current and build/refresh the governed metrics document."""
        requested_id = _validate_identifier(report_version_id)
        try:
            detail = client.get_report_detail(requested_id)
        except (
            AtlasApiNotFoundError,
            AtlasApiAuthError,
            AtlasApiRateLimitedError,
            AtlasApiTransientError,
            AtlasApiRequestError,
            AtlasUnsafeRequestError,
        ) as exc:
            raise _upstream_failure(exc) from None
        if not isinstance(detail, Mapping):
            raise HTTPException(status_code=502, detail={"code": "upstream_payload_error"})
        report = detail.get("report")
        if not isinstance(report, Mapping):
            raise HTTPException(status_code=502, detail={"code": "upstream_payload_error"})
        if report.get("report_version_id") != requested_id:
            raise HTTPException(status_code=502, detail={"code": "upstream_payload_error"})
        if report.get("tenant_id") != scope.tenant_id:
            raise HTTPException(status_code=404, detail={"code": "report_not_found"})
        if not _origin_permitted(scope, report.get("origin")):
            raise HTTPException(status_code=404, detail={"code": "report_not_found"})
        try:
            coverage: Mapping[str, Any] | None = client.get_report_coverage(requested_id)
        except AtlasApiNotFoundError:
            coverage = None
        except AtlasUnsafeRequestError as exc:
            raise _upstream_failure(exc) from None
        except (
            AtlasApiAuthError,
            AtlasApiRateLimitedError,
            AtlasApiTransientError,
            AtlasApiRequestError,
        ) as exc:
            raise _upstream_failure(exc) from None
        if coverage is not None and not isinstance(coverage, Mapping):
            raise HTTPException(status_code=502, detail={"code": "upstream_payload_error"})
        current_id: str | None = None
        try:
            current_report = client.get_current_report(
                scope=str(detail.get("scope", "")),
                billing_period_id=str(report.get("billing_period_id", "")),
                origin=str(report.get("origin", "")),
            )
        except AtlasApiNotFoundError:
            current_report = None
        except AtlasUnsafeRequestError as exc:
            raise _upstream_failure(exc) from None
        except (
            AtlasApiAuthError,
            AtlasApiRateLimitedError,
            AtlasApiTransientError,
            AtlasApiRequestError,
        ):
            current_report = None
        if isinstance(current_report, Mapping):
            if "tenant_id" in current_report and current_report.get("tenant_id") != scope.tenant_id:
                raise HTTPException(status_code=502, detail={"code": "upstream_payload_error"})
            if "origin" in current_report and (
                current_report.get("origin") != report.get("origin")
                or not _origin_permitted(scope, current_report.get("origin"))
            ):
                raise HTTPException(status_code=502, detail={"code": "upstream_payload_error"})
            value = current_report.get("report_version_id")
            if isinstance(value, str) and value:
                current_id = value
        manifest = report.get("source_manifest_sha256")
        if not isinstance(manifest, str):
            raise HTTPException(status_code=502, detail={"code": "upstream_payload_error"})
        cached = kpi_mart.get_report(
            scope.tenant_id,
            requested_id,
            manifest,
            current_report_version_id=current_id,
        )
        try:
            if cached is not None and cached.get("evidence_state") == "COMPLETE":
                document = cached
            else:
                document = build_report_metrics(
                    detail,
                    coverage,
                    tenant_id=scope.tenant_id,
                    current_report_version_id=current_id,
                )
                if document["evidence_state"] == "COMPLETE":
                    document = kpi_mart.put_report(
                        detail,
                        coverage,
                        tenant_id=scope.tenant_id,
                        current_report_version_id=current_id,
                    )
        except (MartPayloadError, ValueError):
            raise HTTPException(
                status_code=502, detail={"code": "upstream_payload_error"}
            ) from None
        return document, dict(detail), coverage, current_id

    @app.middleware("http")
    async def read_only_guard_middleware(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        if request.method != "GET":
            return _json_error(405, "method_not_allowed", headers={"Allow": "GET"})
        target_bytes = len(request.url.path.encode("utf-8")) + len(
            request.url.query.encode("utf-8")
        )
        if target_bytes > max_request_bytes:
            return _json_error(413, "request_too_large")
        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                parsed_length = int(content_length)
            except ValueError:
                return _json_error(400, "invalid_content_length")
            if parsed_length < 0:
                return _json_error(400, "invalid_content_length")
            if parsed_length > max_request_bytes:
                return _json_error(413, "request_too_large")
        try:
            raw_body = await request.body()
        except Exception:  # noqa: BLE001 - malformed client body
            return _json_error(400, "invalid_request_body")
        if len(raw_body) > max_request_bytes:
            return _json_error(413, "request_too_large")

        client_ip = request.client.host if request.client else "unknown"
        if request.url.path == "/atlas/healthz":
            if _tenant_override_present(request):
                return _json_error(400, "tenant_override_rejected")
            allowed, retry_after = anon_limiter.allow(f"anon:{client_ip}")
            if not allowed:
                return _json_error(
                    429, "rate_limit_exceeded", headers={"Retry-After": str(retry_after)}
                )
        else:
            authorization = request.headers.get("authorization")
            scope: AuthScope | None = None
            auth_error: AtlasAuthError | None = None
            try:
                scope = auth_config.resolve(authorization)
            except AtlasAuthError as exc:
                auth_error = exc
            if scope is not None and not scope.anonymous and scope.bearer_token is not None:
                token_digest = hashlib.sha256(
                    scope.bearer_token.strip().encode("utf-8")
                ).hexdigest()
                allowed, retry_after = limiter.allow(token_digest)
            else:
                allowed, retry_after = anon_limiter.allow(f"anon:{client_ip}")
            if not allowed:
                return _json_error(
                    429, "rate_limit_exceeded", headers={"Retry-After": str(retry_after)}
                )
            if _tenant_override_present(request):
                return _json_error(400, "tenant_override_rejected")
            if auth_error is not None or scope is None:
                status_code = auth_error.status_code if auth_error is not None else 401
                return _json_error(
                    status_code,
                    "unauthorized",
                    headers={"WWW-Authenticate": "Bearer"},
                )
            request.state.auth_scope = scope
        try:
            response = await call_next(request)
        except HTTPException:
            raise
        except Exception as exc:  # noqa: BLE001 - sanitized top-level error boundary
            del exc
            response = JSONResponse(status_code=500, content={"detail": {"code": "internal_error"}})
        return _security_headers(response)

    @app.exception_handler(HTTPException)
    async def sanitized_http_exception(request: Request, exc: HTTPException) -> Response:
        detail = exc.detail if isinstance(exc.detail, dict) else {"code": "request_error"}
        code = str(detail.get("code", "request_error"))
        headers = dict(exc.headers or {})
        if request.url.path.startswith("/atlas/ui"):
            response: Response = HTMLResponse(
                status_code=exc.status_code,
                content=render_error_page(status_code=exc.status_code, code=code),
                headers=headers,
            )
        else:
            response = JSONResponse(
                status_code=exc.status_code,
                content={"detail": {"code": code}},
                headers=headers,
            )
        return _security_headers(response)

    @app.get("/atlas/healthz")
    def healthz() -> dict[str, Any]:
        return {
            "status": "ok",
            "service": "atlas",
            "read_only": True,
            "ai_enabled": bool(getattr(analyst, "ai_enabled", False)),
            "usd_cost": "0.00",
        }

    @app.get("/atlas/v1/reports")
    def list_reports(request: Request) -> dict[str, Any]:
        scope = _scope(request)
        scope_filter = _validate_filter(request.query_params.get("scope"), name="scope")
        billing_filter = _validate_filter(
            request.query_params.get("billing_period_id"), name="billing_period_id"
        )
        raw_origin = request.query_params.get("origin")
        origin_filter = _allowed_origin_or_400(scope, raw_origin)
        limit = _parse_limit(request)
        client = _client(scope)
        try:
            items = _list_report_items(
                client,
                scope,
                scope_filter=scope_filter,
                billing_period_id=billing_filter,
                origin=origin_filter,
            )
        finally:
            _client_close(client)
        return {
            "read_only": True,
            "tenant_id": scope.tenant_id,
            "anonymous": scope.anonymous,
            "origin_scope": scope.origin_filter or "ALL_TENANT_ORIGINS",
            "limit": limit,
            "total_items": len(items),
            "items": items[:limit],
        }

    @app.get("/atlas/v1/reports/{report_version_id}/metrics")
    def report_metrics(report_version_id: str, request: Request) -> dict[str, Any]:
        scope = _scope(request)
        client = _client(scope)
        try:
            document, _detail, _coverage, _current_id = _load_report_bundle(
                client, scope, report_version_id
            )
        finally:
            _client_close(client)
        return document

    @app.get("/atlas/v1/reports/{report_version_id}/evidence-capsule")
    def report_evidence_capsule(report_version_id: str, request: Request) -> dict[str, Any]:
        scope = _scope(request)
        client = _client(scope)
        try:
            document, detail, coverage, current_id = _load_report_bundle(
                client, scope, report_version_id
            )
            try:
                capsule = build_evidence_capsule(
                    detail,
                    coverage,
                    tenant_id=scope.tenant_id,
                    current_report_version_id=current_id,
                )
                verify_evidence_capsule_integrity(capsule, expected_tenant_id=scope.tenant_id)
            except (EvidenceIntegrityError, MartPayloadError, ValueError):
                raise HTTPException(
                    status_code=502, detail={"code": "upstream_payload_error"}
                ) from None
            if capsule["binding_key"] != document["binding_key"]:
                raise HTTPException(status_code=502, detail={"code": "upstream_payload_error"})
        finally:
            _client_close(client)
        return capsule

    def _compare_documents(request: Request, scope: AuthScope) -> dict[str, Any]:
        left, right = _require_compare_ids(request)
        client = _client(scope)
        try:
            left_doc, _ld, _lc, _lcur = _load_report_bundle(client, scope, left)
            right_doc, _rd, _rc, _rcur = _load_report_bundle(client, scope, right)
        finally:
            _client_close(client)
        try:
            return kpi_mart.compare_report_versions(left_doc, right_doc)
        except ValueError:
            raise HTTPException(
                status_code=400, detail={"code": "comparison_not_allowed"}
            ) from None

    @app.get("/atlas/v1/compare")
    def compare_reports(request: Request) -> dict[str, Any]:
        scope = _scope(request)
        if request.query_params.get("left") is None or request.query_params.get("right") is None:
            raise HTTPException(status_code=400, detail={"code": "missing_comparison_ids"})
        return _compare_documents(request, scope)

    @app.get("/atlas/v1/incidents")
    def list_incidents(request: Request) -> dict[str, Any]:
        scope = _scope(request)
        client = _client(scope)
        try:
            try:
                response = client.list_incidents()
            except (
                AtlasApiNotFoundError,
                AtlasApiAuthError,
                AtlasApiRateLimitedError,
                AtlasApiTransientError,
                AtlasApiRequestError,
                AtlasUnsafeRequestError,
            ) as exc:
                raise _upstream_failure(exc) from None
        finally:
            _client_close(client)
        if not isinstance(response, Mapping):
            raise HTTPException(status_code=502, detail={"code": "upstream_payload_error"})
        raw_items = response.get("items", [])
        if not isinstance(raw_items, list):
            raise HTTPException(status_code=502, detail={"code": "upstream_payload_error"})
        items: list[dict[str, Any]] = []
        for raw in raw_items:
            if not isinstance(raw, Mapping):
                continue
            if "tenant_id" in raw and raw.get("tenant_id") != scope.tenant_id:
                continue
            if not _origin_permitted(scope, raw.get("origin")):
                continue
            try:
                projected = project_incident_non_billing(raw, tenant_id=scope.tenant_id)
            except MartPayloadError:
                raise HTTPException(
                    status_code=502, detail={"code": "upstream_payload_error"}
                ) from None
            items.append(projected)
        return {
            "read_only": True,
            "non_billing_label": _NON_BILLING_LABEL,
            "items": items,
        }

    def _load_incident(client: Any, scope: AuthScope, incident_id: str) -> dict[str, Any]:
        validated = _validate_identifier(incident_id)
        try:
            raw = client.get_incident(validated)
        except (
            AtlasApiNotFoundError,
            AtlasApiAuthError,
            AtlasApiRateLimitedError,
            AtlasApiTransientError,
            AtlasApiRequestError,
            AtlasUnsafeRequestError,
        ) as exc:
            raise _upstream_failure(exc) from None
        if not isinstance(raw, Mapping):
            raise HTTPException(status_code=502, detail={"code": "upstream_payload_error"})
        if "tenant_id" in raw and raw.get("tenant_id") != scope.tenant_id:
            raise HTTPException(status_code=404, detail={"code": "incident_not_found"})
        if not _origin_permitted(scope, raw.get("origin")):
            raise HTTPException(status_code=404, detail={"code": "incident_not_found"})
        try:
            return project_incident_non_billing(raw, tenant_id=scope.tenant_id)
        except MartPayloadError:
            raise HTTPException(
                status_code=502, detail={"code": "upstream_payload_error"}
            ) from None

    @app.get("/atlas/v1/incidents/{incident_id}")
    def read_incident(incident_id: str, request: Request) -> dict[str, Any]:
        scope = _scope(request)
        client = _client(scope)
        try:
            return _load_incident(client, scope, incident_id)
        finally:
            _client_close(client)

    @app.get("/atlas/v1/telemetry")
    def tool_telemetry(request: Request) -> dict[str, Any]:
        _scope(request)
        return {"read_only": True, "telemetry": resolved_telemetry.snapshot()}

    if analyst is not None:

        @app.get("/atlas/v1/analyst/answer")
        def analyst_answer(request: Request) -> dict[str, Any]:
            scope = _scope(request)
            question = _resolve_question(request, allow_q_alias=True, required=True)
            assert question is not None
            context: dict[str, Any] = {}
            report_version_id = _single_query_value(
                request, "report_version_id", code="invalid_identifier"
            )
            if report_version_id is not None:
                context["report_version_id"] = _validate_identifier(report_version_id)
            metric_key = _single_query_value(request, "metric_key", code="invalid_metric_key")
            if metric_key is not None:
                context["metric_key"] = _validate_filter(metric_key, name="metric_key")
            incident_id = _single_query_value(request, "incident_id", code="invalid_identifier")
            if incident_id is not None:
                context["incident_id"] = _validate_identifier(incident_id)
            try:
                result = analyst.execute(
                    question,
                    auth_scope=scope,
                    context=context,
                    request_id=request.headers.get("x-request-id"),
                )
            except QuestionValidationError:
                raise HTTPException(status_code=400, detail={"code": "invalid_question"}) from None
            except HTTPException:
                raise
            except Exception:  # noqa: BLE001 - sanitized fail-closed boundary
                raise HTTPException(status_code=502, detail={"code": "analyst_failed"}) from None
            return {
                "read_only": True,
                "ai_enabled": bool(getattr(analyst, "ai_enabled", False)),
                "cache_hit": bool(result.get("cache_hit", False)),
                "answer": result["answer"],
                "trace": result["trace"],
            }

        @app.get("/atlas/v1/incidents/{incident_id}/draft")
        def incident_draft_route(incident_id: str, request: Request) -> dict[str, Any]:
            scope = _scope(request)
            validated_id = _validate_identifier(incident_id, code="invalid_incident_id")
            question = _resolve_question(request, allow_q_alias=False, required=False)
            try:
                result = analyst.draft_incident(
                    validated_id,
                    auth_scope=scope,
                    question=question,
                    request_id=request.headers.get("x-request-id"),
                )
            except IncidentNotFoundError:
                raise HTTPException(
                    status_code=404, detail={"code": "incident_not_found"}
                ) from None
            except IncidentUpstreamError as exc:
                raise HTTPException(
                    status_code=exc.status_code, detail={"code": exc.code}
                ) from None
            except HTTPException:
                raise
            except Exception:  # noqa: BLE001 - sanitized fail-closed boundary
                raise HTTPException(
                    status_code=502, detail={"code": "upstream_payload_error"}
                ) from None
            return {
                "read_only": True,
                "draft_only": True,
                "non_billing_label": _NON_BILLING_LABEL,
                "published_eligible": False,
                "draft": result["draft"],
                "trace": result["trace"],
            }

    # --- Read-only HTML dashboard routes -----------

    @app.get("/atlas/ui", response_class=HTMLResponse)
    def ui_overview(request: Request) -> HTMLResponse:
        scope = _scope(request)
        client = _client(scope)
        try:
            items = _list_report_items(
                client,
                scope,
                scope_filter=None,
                billing_period_id=None,
                origin=scope.origin_filter,
            )
            reports = [
                {
                    "report_version_id": item["report_version_id"],
                    "scope": item["scope"],
                }
                for item in items
            ]
            metrics_doc: dict[str, Any] | None = None
            if items:
                first_id = _validate_identifier(str(items[0]["report_version_id"]))
                metrics_doc, _detail, _coverage, _current_id = _load_report_bundle(
                    client, scope, first_id
                )
            try:
                incidents_response = client.list_incidents()
            except AtlasApiNotFoundError:
                incidents_response = {"items": []}
            except (
                AtlasApiAuthError,
                AtlasApiRateLimitedError,
                AtlasApiTransientError,
                AtlasApiRequestError,
                AtlasUnsafeRequestError,
            ) as exc:
                raise _upstream_failure(exc) from None
            projected_incidents: list[dict[str, Any]] = []
            if isinstance(incidents_response, Mapping):
                raw_incidents = incidents_response.get("items", [])
                if isinstance(raw_incidents, list):
                    for raw in raw_incidents:
                        if not isinstance(raw, Mapping):
                            continue
                        if "tenant_id" in raw and raw.get("tenant_id") != scope.tenant_id:
                            continue
                        if not _origin_permitted(scope, raw.get("origin")):
                            continue
                        try:
                            projected_incidents.append(
                                project_incident_non_billing(raw, tenant_id=scope.tenant_id)
                            )
                        except MartPayloadError:
                            raise HTTPException(
                                status_code=502, detail={"code": "upstream_payload_error"}
                            ) from None
        finally:
            _client_close(client)
        html = render_overview_page(
            tenant_id=scope.tenant_id,
            anonymous=scope.anonymous,
            origin_scope=scope.origin_filter or "ALL_TENANT_ORIGINS",
            metrics_doc=metrics_doc,
            incidents=projected_incidents,
            reports=reports,
            analyst_enabled=analyst is not None,
        )
        return HTMLResponse(content=html)

    @app.get("/atlas/ui/reports/{report_version_id}", response_class=HTMLResponse)
    def ui_report_detail(report_version_id: str, request: Request) -> HTMLResponse:
        scope = _scope(request)
        client = _client(scope)
        try:
            document, _detail, _coverage, _current_id = _load_report_bundle(
                client, scope, report_version_id
            )
        finally:
            _client_close(client)
        return HTMLResponse(
            content=render_report_detail_page(
                metrics_doc=document, analyst_enabled=analyst is not None
            )
        )

    @app.get("/atlas/ui/reports/{report_version_id}/trace", response_class=HTMLResponse)
    def ui_report_trace(report_version_id: str, request: Request) -> HTMLResponse:
        scope = _scope(request)
        client = _client(scope)
        try:
            _document, detail, coverage, current_id = _load_report_bundle(
                client, scope, report_version_id
            )
            try:
                capsule = build_evidence_capsule(
                    detail,
                    coverage,
                    tenant_id=scope.tenant_id,
                    current_report_version_id=current_id,
                )
                verify_evidence_capsule_integrity(capsule, expected_tenant_id=scope.tenant_id)
            except (EvidenceIntegrityError, MartPayloadError, ValueError):
                raise HTTPException(
                    status_code=502, detail={"code": "upstream_payload_error"}
                ) from None
        finally:
            _client_close(client)
        return HTMLResponse(
            content=render_trace_page(capsule=capsule, analyst_enabled=analyst is not None)
        )

    @app.get("/atlas/ui/compare", response_class=HTMLResponse)
    def ui_compare(request: Request) -> HTMLResponse:
        scope = _scope(request)
        if request.query_params.get("left") is None or request.query_params.get("right") is None:
            raise HTTPException(status_code=400, detail={"code": "missing_comparison_ids"})
        comparison = _compare_documents(request, scope)
        return HTMLResponse(
            content=render_compare_page(comparison=comparison, analyst_enabled=analyst is not None)
        )

    @app.get("/atlas/ui/incidents/{incident_id}", response_class=HTMLResponse)
    def ui_incident_detail(incident_id: str, request: Request) -> HTMLResponse:
        scope = _scope(request)
        client = _client(scope)
        try:
            projection = _load_incident(client, scope, incident_id)
        finally:
            _client_close(client)
        return HTMLResponse(
            content=render_incident_detail_page(
                incident=projection, analyst_enabled=analyst is not None
            )
        )

    if analyst is not None:

        @app.get("/atlas/ui/investigate", response_class=HTMLResponse)
        def ui_investigate(request: Request) -> HTMLResponse:
            scope = _scope(request)
            question = _resolve_question(request, allow_q_alias=True, required=False)
            report_version_id = _single_query_value(
                request, "report_version_id", code="invalid_identifier"
            )
            if report_version_id is not None:
                _validate_identifier(report_version_id)
            metric_key = _single_query_value(request, "metric_key", code="invalid_metric_key")
            if metric_key is not None:
                _validate_filter(metric_key, name="metric_key")
            incident_id = _single_query_value(request, "incident_id", code="invalid_identifier")
            if incident_id is not None:
                _validate_identifier(incident_id)
            ai_enabled = bool(getattr(analyst, "ai_enabled", False))
            if question is None:
                client = _client(scope)
                try:
                    items = _list_report_items(
                        client,
                        scope,
                        scope_filter=None,
                        billing_period_id=None,
                        origin=scope.origin_filter,
                    )
                    reports = [
                        {
                            "report_version_id": item.get("report_version_id"),
                            "scope": item.get("scope"),
                            "origin": item.get("origin"),
                        }
                        for item in items
                    ]
                    try:
                        incidents_response = client.list_incidents()
                    except AtlasApiNotFoundError:
                        incidents_response = {"items": []}
                    except (
                        AtlasApiAuthError,
                        AtlasApiRateLimitedError,
                        AtlasApiTransientError,
                        AtlasApiRequestError,
                        AtlasUnsafeRequestError,
                    ) as exc:
                        raise _upstream_failure(exc) from None
                finally:
                    _client_close(client)
                projected_incidents: list[dict[str, Any]] = []
                if isinstance(incidents_response, Mapping):
                    raw_incidents = incidents_response.get("items", [])
                    if isinstance(raw_incidents, list):
                        for raw in raw_incidents:
                            if not isinstance(raw, Mapping):
                                continue
                            if "tenant_id" in raw and raw.get("tenant_id") != scope.tenant_id:
                                continue
                            if not _origin_permitted(scope, raw.get("origin")):
                                continue
                            try:
                                projected_incidents.append(
                                    project_incident_non_billing(raw, tenant_id=scope.tenant_id)
                                )
                            except MartPayloadError:
                                raise HTTPException(
                                    status_code=502, detail={"code": "upstream_payload_error"}
                                ) from None
                html = render_investigate_page(
                    tenant_id=scope.tenant_id,
                    reports=reports,
                    incidents=projected_incidents,
                    ai_enabled=ai_enabled,
                    analyst_enabled=True,
                )
                return HTMLResponse(content=html)
            context: dict[str, Any] = {}
            if report_version_id is not None:
                context["report_version_id"] = report_version_id
            if metric_key is not None:
                context["metric_key"] = metric_key
            if incident_id is not None:
                context["incident_id"] = incident_id
            try:
                result = analyst.execute(
                    question,
                    auth_scope=scope,
                    context=context,
                    request_id=request.headers.get("x-request-id"),
                )
            except QuestionValidationError:
                raise HTTPException(status_code=400, detail={"code": "invalid_question"}) from None
            except HTTPException:
                raise
            except Exception:  # noqa: BLE001 - sanitized fail-closed boundary
                raise HTTPException(status_code=502, detail={"code": "analyst_failed"}) from None
            html = render_investigate_page(
                tenant_id=scope.tenant_id,
                result=result,
                ai_enabled=bool(getattr(analyst, "ai_enabled", False)),
                analyst_enabled=True,
                context=context,
            )
            return HTMLResponse(content=html)

        @app.get("/atlas/ui/incidents/{incident_id}/draft", response_class=HTMLResponse)
        def ui_incident_draft(incident_id: str, request: Request) -> HTMLResponse:
            scope = _scope(request)
            validated_id = _validate_identifier(incident_id, code="invalid_incident_id")
            question = _resolve_question(request, allow_q_alias=False, required=False)
            try:
                result = analyst.draft_incident(
                    validated_id,
                    auth_scope=scope,
                    question=question,
                    request_id=request.headers.get("x-request-id"),
                )
            except IncidentNotFoundError:
                raise HTTPException(
                    status_code=404, detail={"code": "incident_not_found"}
                ) from None
            except IncidentUpstreamError as exc:
                raise HTTPException(
                    status_code=exc.status_code, detail={"code": exc.code}
                ) from None
            except HTTPException:
                raise
            except Exception:  # noqa: BLE001 - sanitized fail-closed boundary
                raise HTTPException(
                    status_code=502, detail={"code": "upstream_payload_error"}
                ) from None
            html = render_incident_draft_page(
                draft=result["draft"], trace=result["trace"], analyst_enabled=True
            )
            return HTMLResponse(content=html)

    return app
