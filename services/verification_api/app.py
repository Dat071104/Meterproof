"""Versioned read-only verification API and escaped HTML demo UI."""

from __future__ import annotations

import logging
import os
import time
from typing import Annotated, Any

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Request, Response, Security
from fastapi.openapi.utils import get_openapi
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from starlette.middleware.base import RequestResponseEndpoint

from core.observability.logging import configure_json_logging
from core.observability.metrics import (
    UNMATCHED_ROUTE,
    VERIFICATION_ROUTE_TEMPLATES,
    resolve_asgi_route_template,
)
from services.verification_api.auth import (
    AuthenticationError,
    ReadClientRegistryError,
    ReadContext,
    authenticate_read_bearer,
)
from services.verification_api.html import (
    TOPOLOGY_DISCLOSURE,
    render_coverage_limits_page,
    render_error_page,
    render_incident_detail_page,
    render_incidents_page,
    render_report_detail_page,
    render_reports_page,
)
from services.verification_api.limits import (
    InvalidContentLengthError,
    RequestTooLargeError,
    SlidingWindowRateLimiter,
    read_bounded_body,
)
from services.verification_api.metrics import (
    create_verification_metrics,
    maybe_persist_verification_metrics,
)
from services.verification_api.storage import (
    ReadDatabaseConfigError,
    check_readiness,
    get_approved_incident,
    get_current_report,
    get_published_report_detail,
    get_report_coverage_summary,
    list_approved_incidents,
    list_published_reports,
    verify_public_demo_tenant,
)

logger = logging.getLogger(__name__)
_BEARER = HTTPBearer(auto_error=False)
_CSP_HEADER = (
    "default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _float_env(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _security_headers(response: Response) -> Response:
    response.headers.setdefault("Content-Security-Policy", _CSP_HEADER)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    return response


def _client_host(request: Request) -> str:
    return request.client.host if request.client is not None else "unknown"


def _resolve_auth_rate_key(request: Request) -> str | None:
    raw_auth = request.headers.get("authorization")
    if raw_auth is None:
        return None
    try:
        client, digest_prefix = authenticate_read_bearer(
            raw_auth,
            os.getenv("METERPROOF_VERIFICATION_API_CLIENTS_FILE"),
        )
    except (AuthenticationError, ReadClientRegistryError):
        return None
    return f"client:{client.tenant_id}:{digest_prefix}"


def current_read_context(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Security(_BEARER)],
) -> ReadContext:
    del credentials
    raw_auth = request.headers.get("authorization")
    if raw_auth is not None:
        try:
            client, digest_prefix = authenticate_read_bearer(
                raw_auth,
                os.getenv("METERPROOF_VERIFICATION_API_CLIENTS_FILE"),
            )
        except AuthenticationError:
            raise HTTPException(
                status_code=401,
                detail={"code": "unauthorized"},
                headers={"WWW-Authenticate": "Bearer"},
            ) from None
        except ReadClientRegistryError:
            logger.error("verification_client_registry_unavailable")
            raise HTTPException(
                status_code=503,
                detail={"code": "read_client_registry_unavailable"},
            ) from None
        return ReadContext(
            tenant_id=client.tenant_id,
            anonymous=False,
            origin_filter=None,
            client_key=f"token:{digest_prefix}",
        )

    demo_tenant = (os.getenv("METERPROOF_PUBLIC_DEMO_TENANT") or "").strip()
    if not demo_tenant:
        raise HTTPException(status_code=404, detail={"code": "not_found"})
    try:
        allowed = verify_public_demo_tenant(demo_tenant)
    except (psycopg.Error, ReadDatabaseConfigError) as exc:
        logger.error("verification_demo_check_failed error_class=%s", type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail={"code": "read_storage_unavailable"},
        ) from None
    if not allowed:
        raise HTTPException(status_code=404, detail={"code": "not_found"})

    host = _client_host(request)
    return ReadContext(
        tenant_id=demo_tenant,
        anonymous=True,
        origin_filter="SYNTHETIC",
        client_key=f"anon:{host}",
    )


def _wants_html(request: Request) -> bool:
    path = request.url.path
    return path == "/" or path == "/ui" or path.startswith("/ui/")


def create_app() -> FastAPI:
    if os.getenv("METERPROOF_JSON_LOGS") == "1":
        configure_json_logging(logger, service="verification_api")
    app = FastAPI(title="METERPROOF read-only verification API", version="1.0.0")
    max_requests = _int_env("METERPROOF_VERIFICATION_RATE_LIMIT_REQUESTS", 120)
    window_seconds = _float_env("METERPROOF_VERIFICATION_RATE_LIMIT_WINDOW_SECONDS", 60.0)
    auth_limiter = SlidingWindowRateLimiter(
        max_requests=max_requests,
        window_seconds=window_seconds,
        max_buckets=_int_env("METERPROOF_VERIFICATION_AUTH_RATE_LIMIT_MAX_BUCKETS", 4096),
    )
    unauth_limiter = SlidingWindowRateLimiter(
        max_requests=max_requests,
        window_seconds=window_seconds,
        max_buckets=_int_env("METERPROOF_VERIFICATION_UNAUTH_RATE_LIMIT_MAX_BUCKETS", 1024),
    )
    metrics = create_verification_metrics()
    app.state.auth_limiter = auth_limiter
    app.state.unauth_limiter = unauth_limiter
    app.state.metrics = metrics
    app.state.allowed_routes = VERIFICATION_ROUTE_TEMPLATES
    max_request_bytes = _int_env("METERPROOF_VERIFICATION_MAX_REQUEST_BYTES", 16384)

    def _observe_and_headers(request: Request, response: Response, started: float) -> Response:
        elapsed = time.monotonic() - started
        route = resolve_asgi_route_template(app, request, allowed_routes=app.state.allowed_routes)
        metrics.observe(
            method=request.method,
            route=route,
            status_code=response.status_code,
            duration_seconds=elapsed,
        )
        maybe_persist_verification_metrics(metrics)
        logger.info(
            "verification_request_completed",
            extra={
                "event": "http_request",
                "method": request.method,
                "route": route,
                "status_code": response.status_code,
                "duration_ms": round(elapsed * 1000.0, 3),
            },
        )
        return _security_headers(response)

    @app.middleware("http")
    async def read_only_and_guards_middleware(
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        started = time.monotonic()
        if request.method != "GET":
            return _observe_and_headers(
                request,
                JSONResponse(
                    status_code=405,
                    content={"detail": {"code": "method_not_allowed"}},
                    headers={"Allow": "GET"},
                ),
                started,
            )

        raw_target_len = len(request.url.path.encode("utf-8")) + len(
            request.url.query.encode("utf-8")
        )
        if raw_target_len > max_request_bytes:
            return _observe_and_headers(
                request,
                JSONResponse(
                    status_code=413,
                    content={"detail": {"code": "request_too_large"}},
                ),
                started,
            )

        try:
            await read_bounded_body(request, max_bytes=max_request_bytes)
        except RequestTooLargeError:
            return _observe_and_headers(
                request,
                JSONResponse(
                    status_code=413,
                    content={"detail": {"code": "request_too_large"}},
                ),
                started,
            )
        except InvalidContentLengthError:
            return _observe_and_headers(
                request,
                JSONResponse(
                    status_code=400,
                    content={"detail": {"code": "invalid_content_length"}},
                ),
                started,
            )

        if request.url.path not in {"/healthz", "/readyz"}:
            auth_key = _resolve_auth_rate_key(request)
            if auth_key is not None:
                allowed, retry_after = auth_limiter.allow(auth_key)
            else:
                allowed, retry_after = unauth_limiter.allow(f"ip:{_client_host(request)}")
            if not allowed:
                return _observe_and_headers(
                    request,
                    JSONResponse(
                        status_code=429,
                        content={"detail": {"code": "rate_limit_exceeded"}},
                        headers={"Retry-After": str(retry_after)},
                    ),
                    started,
                )

        try:
            response = await call_next(request)
        except Exception as exc:  # noqa: BLE001 - top-level sanitized error boundary
            logger.error("verification_unhandled_error error_class=%s", type(exc).__name__)
            if _wants_html(request):
                return _observe_and_headers(
                    request,
                    HTMLResponse(
                        status_code=500,
                        content=render_error_page(status_code=500, code="internal_error"),
                    ),
                    started,
                )
            return _observe_and_headers(
                request,
                JSONResponse(
                    status_code=500,
                    content={"detail": {"code": "internal_error"}},
                ),
                started,
            )
        return _observe_and_headers(request, response, started)

    @app.exception_handler(HTTPException)
    async def sanitized_http_exception(request: Request, exc: HTTPException) -> Response:
        detail = exc.detail if isinstance(exc.detail, dict) else {"code": "request_error"}
        code = str(detail.get("code", "request_error"))
        headers = dict(exc.headers or {})
        if _wants_html(request):
            return _security_headers(
                HTMLResponse(
                    status_code=exc.status_code,
                    content=render_error_page(status_code=exc.status_code, code=code),
                    headers=headers,
                )
            )
        return _security_headers(
            JSONResponse(
                status_code=exc.status_code, content={"detail": {"code": code}}, headers=headers
            )
        )

    @app.get("/healthz", tags=["health"])
    def healthz() -> dict[str, Any]:
        return {
            "status": "ok",
            "service": "verification_api",
            "read_only": True,
            "release_version": os.getenv("METERPROOF_SERVICE_VERSION", "0.1.0"),
        }

    @app.get(
        "/readyz",
        tags=["health"],
        responses={503: {"description": "Read-only database connectivity check failed."}},
    )
    def readyz() -> dict[str, Any]:
        try:
            check_readiness()
        except (psycopg.Error, ReadDatabaseConfigError) as exc:
            logger.error("verification_readiness_failed error_class=%s", type(exc).__name__)
            raise HTTPException(
                status_code=503,
                detail={"code": "read_storage_unavailable"},
            ) from None
        return {
            "status": "ready",
            "service": "verification_api",
            "read_only": True,
            "release_version": os.getenv("METERPROOF_SERVICE_VERSION", "0.1.0"),
        }

    @app.get(
        "/v1/reports",
        tags=["reports"],
        responses={
            401: {"description": "Invalid bearer credentials."},
            404: {"description": "Anonymous demo disabled or tenant not public_demo."},
            429: {"description": "Rate limit exceeded."},
            503: {"description": "Read registry or database unavailable."},
        },
    )
    def list_reports(
        ctx: Annotated[ReadContext, Depends(current_read_context)],
        scope: str | None = None,
        billing_period_id: str | None = None,
        origin: str | None = None,
    ) -> dict[str, Any]:
        try:
            items = list_published_reports(
                ctx.tenant_id,
                origin_filter=ctx.origin_filter,
                scope=scope,
                billing_period_id=billing_period_id,
                origin=origin,
            )
        except (psycopg.Error, ReadDatabaseConfigError) as exc:
            logger.error("verification_list_reports_failed error_class=%s", type(exc).__name__)
            raise HTTPException(
                status_code=503, detail={"code": "read_storage_unavailable"}
            ) from None
        return {
            "read_only": True,
            "anonymous": ctx.anonymous,
            "origin_scope": ctx.origin_filter or "ALL_TENANT_ORIGINS",
            "items": items,
        }

    @app.get(
        "/v1/reports/current",
        tags=["reports"],
        responses={
            401: {"description": "Invalid bearer credentials."},
            404: {"description": "Current published report pointer not found."},
            503: {"description": "Read registry or database unavailable."},
        },
    )
    def read_current_report(
        scope: str,
        billing_period_id: str,
        origin: str,
        ctx: Annotated[ReadContext, Depends(current_read_context)],
    ) -> dict[str, Any]:
        try:
            report = get_current_report(
                ctx.tenant_id,
                scope=scope,
                billing_period_id=billing_period_id,
                origin=origin,
                origin_filter=ctx.origin_filter,
            )
        except (psycopg.Error, ReadDatabaseConfigError) as exc:
            logger.error("verification_current_report_failed error_class=%s", type(exc).__name__)
            raise HTTPException(
                status_code=503, detail={"code": "read_storage_unavailable"}
            ) from None
        if report is None:
            raise HTTPException(status_code=404, detail={"code": "report_not_found"})
        return report

    @app.get(
        "/v1/reports/{report_version_id}",
        tags=["reports"],
        responses={
            401: {"description": "Invalid bearer credentials."},
            404: {"description": "Report version not found in authorized scope."},
            503: {"description": "Read registry or database unavailable."},
        },
    )
    def read_report_version(
        report_version_id: str,
        ctx: Annotated[ReadContext, Depends(current_read_context)],
    ) -> dict[str, Any]:
        try:
            detail = get_published_report_detail(
                ctx.tenant_id,
                report_version_id,
                origin_filter=ctx.origin_filter,
            )
        except (psycopg.Error, ReadDatabaseConfigError) as exc:
            logger.error("verification_read_report_failed error_class=%s", type(exc).__name__)
            raise HTTPException(
                status_code=503, detail={"code": "read_storage_unavailable"}
            ) from None
        if detail is None:
            raise HTTPException(status_code=404, detail={"code": "report_not_found"})
        return dict(detail["report"])

    @app.get(
        "/v1/reports/{report_version_id}/detail",
        tags=["reports"],
        responses={
            401: {"description": "Invalid bearer credentials."},
            404: {"description": "Report version not found in authorized scope."},
            503: {"description": "Read registry or database unavailable."},
        },
    )
    def read_report_version_detail(
        report_version_id: str,
        ctx: Annotated[ReadContext, Depends(current_read_context)],
    ) -> dict[str, Any]:
        try:
            detail = get_published_report_detail(
                ctx.tenant_id,
                report_version_id,
                origin_filter=ctx.origin_filter,
            )
        except (psycopg.Error, ReadDatabaseConfigError) as exc:
            logger.error("verification_read_detail_failed error_class=%s", type(exc).__name__)
            raise HTTPException(
                status_code=503, detail={"code": "read_storage_unavailable"}
            ) from None
        if detail is None:
            raise HTTPException(status_code=404, detail={"code": "report_not_found"})
        return detail

    @app.get(
        "/v1/reports/{report_version_id}/coverage",
        tags=["reports"],
        responses={
            401: {"description": "Invalid bearer credentials."},
            404: {"description": "Coverage summary not found in authorized scope."},
            503: {"description": "Read registry or database unavailable."},
        },
    )
    def read_report_coverage(
        report_version_id: str,
        ctx: Annotated[ReadContext, Depends(current_read_context)],
    ) -> dict[str, Any]:
        try:
            summary = get_report_coverage_summary(
                ctx.tenant_id,
                report_version_id,
                origin_filter=ctx.origin_filter,
            )
        except (psycopg.Error, ReadDatabaseConfigError) as exc:
            logger.error("verification_read_coverage_failed error_class=%s", type(exc).__name__)
            raise HTTPException(
                status_code=503, detail={"code": "read_storage_unavailable"}
            ) from None
        if summary is None:
            raise HTTPException(status_code=404, detail={"code": "coverage_summary_not_found"})
        return summary

    @app.get(
        "/v1/incidents",
        tags=["incidents"],
        responses={
            401: {"description": "Invalid bearer credentials."},
            404: {"description": "Anonymous demo disabled or tenant not public_demo."},
            503: {"description": "Read registry or database unavailable."},
        },
    )
    def list_incidents(
        ctx: Annotated[ReadContext, Depends(current_read_context)],
    ) -> dict[str, Any]:
        try:
            items = list_approved_incidents(
                ctx.tenant_id,
                origin_filter=ctx.origin_filter,
            )
        except (psycopg.Error, ReadDatabaseConfigError) as exc:
            logger.error("verification_list_incidents_failed error_class=%s", type(exc).__name__)
            raise HTTPException(
                status_code=503, detail={"code": "read_storage_unavailable"}
            ) from None
        return {
            "read_only": True,
            "non_billing_label": "UNPUBLISHED_NON_BILLING_EVIDENCE",
            "items": items,
        }

    @app.get(
        "/v1/incidents/{incident_id}",
        tags=["incidents"],
        responses={
            401: {"description": "Invalid bearer credentials."},
            404: {"description": "Approved incident projection not found in authorized scope."},
            503: {"description": "Read registry or database unavailable."},
        },
    )
    def read_incident(
        incident_id: str,
        ctx: Annotated[ReadContext, Depends(current_read_context)],
    ) -> dict[str, Any]:
        try:
            incident = get_approved_incident(
                ctx.tenant_id,
                incident_id,
                origin_filter=ctx.origin_filter,
            )
        except (psycopg.Error, ReadDatabaseConfigError) as exc:
            logger.error("verification_read_incident_failed error_class=%s", type(exc).__name__)
            raise HTTPException(
                status_code=503, detail={"code": "read_storage_unavailable"}
            ) from None
        if incident is None:
            raise HTTPException(status_code=404, detail={"code": "incident_not_found"})
        return incident

    @app.get("/v1/coverage-and-limits", tags=["limits"])
    def coverage_and_limits(
        ctx: Annotated[ReadContext, Depends(current_read_context)],
    ) -> dict[str, Any]:
        return {
            "read_only": True,
            "tenant_id": ctx.tenant_id,
            "anonymous": ctx.anonymous,
            "origin": "SYNTHETIC",
            "disclosure": TOPOLOGY_DISCLOSURE,
            "deployment_mode": "local_demo",
            "public_deployment": False,
            "flink_lab_mode": "on_demand",
            "limits": [
                "VERIFIED applies strictly to declared sealed scope and origin, never global completeness.",
                "Unlinked timeouts stay UNDETERMINED; missing mandatory segments stay INCOMPLETE.",
                "No production-ready, uptime, exactly-once, provider-completeness, or money-saved claim.",
            ],
        }

    @app.get("/", include_in_schema=False)
    def root_redirect() -> RedirectResponse:
        return RedirectResponse(url="/ui", status_code=307)

    @app.get("/ui", response_class=HTMLResponse, tags=["ui"])
    def ui_reports(ctx: Annotated[ReadContext, Depends(current_read_context)]) -> HTMLResponse:
        try:
            items = list_published_reports(ctx.tenant_id, origin_filter=ctx.origin_filter)
        except (psycopg.Error, ReadDatabaseConfigError) as exc:
            logger.error("verification_ui_reports_failed error_class=%s", type(exc).__name__)
            raise HTTPException(
                status_code=503, detail={"code": "read_storage_unavailable"}
            ) from None
        return HTMLResponse(
            content=render_reports_page(
                tenant_id=ctx.tenant_id,
                anonymous=ctx.anonymous,
                items=items,
            )
        )

    @app.get("/ui/reports/{report_version_id}", response_class=HTMLResponse, tags=["ui"])
    def ui_report_detail(
        report_version_id: str,
        ctx: Annotated[ReadContext, Depends(current_read_context)],
    ) -> HTMLResponse:
        try:
            detail = get_published_report_detail(
                ctx.tenant_id,
                report_version_id,
                origin_filter=ctx.origin_filter,
            )
        except (psycopg.Error, ReadDatabaseConfigError) as exc:
            logger.error("verification_ui_detail_failed error_class=%s", type(exc).__name__)
            raise HTTPException(
                status_code=503, detail={"code": "read_storage_unavailable"}
            ) from None
        if detail is None:
            raise HTTPException(status_code=404, detail={"code": "report_not_found"})
        return HTMLResponse(
            content=render_report_detail_page(detail=detail, anonymous=ctx.anonymous)
        )

    @app.get("/ui/incidents", response_class=HTMLResponse, tags=["ui"])
    def ui_incidents(ctx: Annotated[ReadContext, Depends(current_read_context)]) -> HTMLResponse:
        try:
            incidents = list_approved_incidents(ctx.tenant_id, origin_filter=ctx.origin_filter)
        except (psycopg.Error, ReadDatabaseConfigError) as exc:
            logger.error("verification_ui_incidents_failed error_class=%s", type(exc).__name__)
            raise HTTPException(
                status_code=503, detail={"code": "read_storage_unavailable"}
            ) from None
        return HTMLResponse(
            content=render_incidents_page(tenant_id=ctx.tenant_id, incidents=incidents)
        )

    @app.get("/ui/incidents/{incident_id}", response_class=HTMLResponse, tags=["ui"])
    def ui_incident_detail(
        incident_id: str,
        ctx: Annotated[ReadContext, Depends(current_read_context)],
    ) -> HTMLResponse:
        try:
            incident = get_approved_incident(
                ctx.tenant_id,
                incident_id,
                origin_filter=ctx.origin_filter,
            )
        except (psycopg.Error, ReadDatabaseConfigError) as exc:
            logger.error("verification_ui_incident_failed error_class=%s", type(exc).__name__)
            raise HTTPException(
                status_code=503, detail={"code": "read_storage_unavailable"}
            ) from None
        if incident is None:
            raise HTTPException(status_code=404, detail={"code": "incident_not_found"})
        return HTMLResponse(content=render_incident_detail_page(incident=incident))

    @app.get("/ui/coverage", response_class=HTMLResponse, tags=["ui"])
    def ui_coverage(ctx: Annotated[ReadContext, Depends(current_read_context)]) -> HTMLResponse:
        return HTMLResponse(
            content=render_coverage_limits_page(tenant_id=ctx.tenant_id, anonymous=ctx.anonymous)
        )

    def openapi() -> dict[str, Any]:
        if app.openapi_schema is not None:
            return app.openapi_schema
        document = get_openapi(
            title=app.title,
            version=app.version,
            routes=app.routes,
        )
        app.openapi_schema = document
        return document

    app.openapi = openapi  # type: ignore[method-assign]
    registered_routes = frozenset(
        p for r in app.routes if isinstance((p := getattr(r, "path", None)), str)
    ) | {UNMATCHED_ROUTE}
    app.state.allowed_routes = registered_routes
    metrics.set_allowed_routes(registered_routes)
    return app


app = create_app()
