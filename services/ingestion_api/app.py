"""Private FastAPI boundary for authenticated, idempotent source receipts."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from pathlib import Path
from typing import Annotated, Any

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Request, Security
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from core.observability.logging import configure_json_logging
from core.observability.metrics import (
    INGESTION_ROUTE_TEMPLATES,
    UNMATCHED_ROUTE,
    resolve_asgi_route_template,
)
from services.ingestion_api.auth import (
    APIClient,
    AuthenticationError,
    ClientRegistryError,
    authenticate,
    authenticate_with_digest,
)
from services.ingestion_api.contracts import ReceiptValidationError, validate_source_receipt
from services.ingestion_api.generation_guard import GenerationAttemptConflict
from services.ingestion_api.hardening import (
    IngestionRateLimiter,
    InvalidContentLengthError,
    InvalidControlCharactersError,
    InvalidJsonPayloadError,
    JsonDepthExceededError,
    RequestTooLargeError,
    parse_bounded_json,
    read_bounded_body,
)
from services.ingestion_api.metrics import (
    create_ingestion_metrics,
    maybe_persist_ingestion_metrics,
)
from services.ingestion_api.storage import (
    IngestResult,
    MissingProviderAttempt,
    ReceiptConflict,
    StorageInvariantError,
    get_receipt,
    ingest_receipt,
)

logger = logging.getLogger(__name__)
_BEARER = HTTPBearer(auto_error=False)
_ROOT = Path(__file__).resolve().parents[2]
_SCHEMA_PATH = _ROOT / "contracts" / "jsonschema" / "source_receipt.v1.schema.json"


def _receipt_schema() -> dict[str, Any]:
    return json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))


def _test_fault(name: str) -> bool:
    if os.getenv("METERPROOF_TEST_MODE") != "1":
        return False
    return os.getenv("METERPROOF_FAULT") == name


def current_client(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Security(_BEARER)],
) -> APIClient:
    del credentials
    authorization = request.headers.get("authorization")
    try:
        return authenticate(authorization, os.getenv("METERPROOF_API_CLIENTS_FILE"))
    except AuthenticationError:
        raise HTTPException(
            status_code=401,
            detail={"code": "unauthorized"},
            headers={"WWW-Authenticate": "Bearer"},
        ) from None
    except ClientRegistryError:
        logger.error("api_client_registry_unavailable")
        raise HTTPException(
            status_code=503,
            detail={"code": "api_client_registry_unavailable"},
        ) from None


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


def _client_host(request: Request) -> str:
    return request.client.host if request.client is not None else "unknown"


def _resolve_auth_rate_key(request: Request) -> str | None:
    raw_auth = request.headers.get("authorization")
    if raw_auth is None:
        return None
    try:
        client, digest_prefix = authenticate_with_digest(
            raw_auth, os.getenv("METERPROOF_API_CLIENTS_FILE")
        )
    except (AuthenticationError, ClientRegistryError):
        return None
    return f"client:{client.tenant_id}:{digest_prefix}"


def create_app() -> FastAPI:
    if os.getenv("METERPROOF_JSON_LOGS") == "1":
        configure_json_logging(logger, service="ingestion_api")
    app = FastAPI(title="METERPROOF private ingestion API", version="1.0.0")
    max_body_bytes = _int_env("METERPROOF_INGESTION_MAX_REQUEST_BYTES", 65536)
    max_json_depth = _int_env("METERPROOF_INGESTION_MAX_JSON_DEPTH", 16)
    max_requests = _int_env("METERPROOF_INGESTION_RATE_LIMIT_REQUESTS", 200)
    window_seconds = _float_env("METERPROOF_INGESTION_RATE_LIMIT_WINDOW_SECONDS", 60.0)
    auth_limiter = IngestionRateLimiter(
        max_requests=max_requests,
        window_seconds=window_seconds,
        max_buckets=_int_env("METERPROOF_INGESTION_AUTH_RATE_LIMIT_MAX_BUCKETS", 4096),
    )
    unauth_limiter = IngestionRateLimiter(
        max_requests=max_requests,
        window_seconds=window_seconds,
        max_buckets=_int_env("METERPROOF_INGESTION_UNAUTH_RATE_LIMIT_MAX_BUCKETS", 1024),
    )
    metrics = create_ingestion_metrics()
    app.state.auth_limiter = auth_limiter
    app.state.unauth_limiter = unauth_limiter
    app.state.metrics = metrics
    app.state.allowed_routes = INGESTION_ROUTE_TEMPLATES

    def _observe(request: Request, response: Any, started: float) -> Any:
        elapsed = time.monotonic() - started
        route = resolve_asgi_route_template(app, request, allowed_routes=app.state.allowed_routes)
        metrics.observe(
            method=request.method,
            route=route,
            status_code=getattr(response, "status_code", 500),
            duration_seconds=elapsed,
        )
        maybe_persist_ingestion_metrics(metrics)
        logger.info(
            "ingestion_request_completed",
            extra={
                "event": "http_request",
                "method": request.method,
                "route": route,
                "status_code": getattr(response, "status_code", 500),
                "duration_ms": round(elapsed * 1000.0, 3),
            },
        )
        return response

    @app.middleware("http")
    async def hardening_guards_middleware(request: Request, call_next: Any) -> Any:
        started = time.monotonic()
        if request.url.path != "/healthz":
            auth_key = _resolve_auth_rate_key(request)
            if auth_key is not None:
                allowed, retry_after = auth_limiter.allow(auth_key)
            else:
                allowed, retry_after = unauth_limiter.allow(f"ip:{_client_host(request)}")
            if not allowed:
                return _observe(
                    request,
                    JSONResponse(
                        status_code=429,
                        content={"detail": {"code": "rate_limit_exceeded"}},
                        headers={"Retry-After": str(retry_after)},
                    ),
                    started,
                )
        if request.method == "POST":
            try:
                raw_body = await read_bounded_body(request, max_bytes=max_body_bytes)
                parse_bounded_json(raw_body, max_depth=max_json_depth)
            except RequestTooLargeError:
                return _observe(
                    request,
                    JSONResponse(
                        status_code=413,
                        content={"detail": {"code": "request_too_large"}},
                    ),
                    started,
                )
            except InvalidContentLengthError:
                return _observe(
                    request,
                    JSONResponse(
                        status_code=400,
                        content={"detail": {"code": "invalid_content_length"}},
                    ),
                    started,
                )
            except JsonDepthExceededError:
                return _observe(
                    request,
                    JSONResponse(
                        status_code=422,
                        content={"detail": {"code": "json_depth_exceeded"}},
                    ),
                    started,
                )
            except InvalidControlCharactersError:
                return _observe(
                    request,
                    JSONResponse(
                        status_code=422,
                        content={"detail": {"code": "invalid_control_characters"}},
                    ),
                    started,
                )
            except InvalidJsonPayloadError:
                return _observe(
                    request,
                    JSONResponse(
                        status_code=422,
                        content={"detail": {"code": "invalid_json_payload"}},
                    ),
                    started,
                )
            # Re-seed Starlette's cached body so downstream FastAPI route receives identical bytes.
            request._body = raw_body
        try:
            response = await call_next(request)
        except Exception:
            route = resolve_asgi_route_template(
                app, request, allowed_routes=app.state.allowed_routes
            )
            metrics.observe(
                method=request.method,
                route=route,
                status_code=500,
                duration_seconds=time.monotonic() - started,
            )
            maybe_persist_ingestion_metrics(metrics)
            raise
        return _observe(request, response, started)

    @app.get("/healthz", tags=["health"])
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.post(
        "/v1/source-receipts",
        tags=["source receipts"],
        responses={
            200: {"description": "Idempotent duplicate; existing receipt returned."},
            201: {"description": "Receipt and outbox event committed."},
            401: {"description": "Bearer token is missing or invalid."},
            403: {"description": "Receipt tenant does not match authenticated tenant."},
            409: {"description": "Source event identity conflicts with persisted content."},
            422: {"description": "Receipt is invalid or requires the invoice CSV adapter."},
            503: {"description": "API client registry or database is unavailable."},
        },
    )
    def create_source_receipt(
        receipt: dict[str, Any],
        client: Annotated[APIClient, Depends(current_client)],
    ) -> JSONResponse:
        try:
            validate_source_receipt(receipt)
        except ReceiptValidationError:
            return JSONResponse(
                status_code=422,
                content={"detail": {"code": "invalid_source_receipt_v1"}},
            )

        if receipt["tenant_id"] != client.tenant_id:
            raise HTTPException(status_code=403, detail={"code": "tenant_mismatch"})

        if receipt.get("provider_generation_id") is not None and client.provider_binding is None:
            raise HTTPException(
                status_code=422,
                detail={"code": "provider_binding_required_for_generation"},
            )

        if receipt["source_kind"] == "INVOICE":
            raise HTTPException(
                status_code=422,
                detail={"code": "invoice_csv_import_required"},
            )

        try:
            result: IngestResult = ingest_receipt(receipt, client)
        except GenerationAttemptConflict:
            raise HTTPException(
                status_code=409, detail={"code": "PROVIDER_GENERATION_ATTEMPT_CONFLICT"}
            ) from None
        except ReceiptConflict:
            logger.info(
                "receipt_conflict tenant_id=%s source_kind=%s source_event_id_sha256=%s source_event_id_length=%s",
                client.tenant_id,
                receipt["source_kind"],
                hashlib.sha256(receipt["source_event_id"].encode("utf-8")).hexdigest()[:16],
                len(receipt["source_event_id"]),
            )
            raise HTTPException(status_code=409, detail={"code": "source_event_conflict"}) from None
        except MissingProviderAttempt:
            raise HTTPException(
                status_code=422,
                detail={"code": "linked_provider_attempt_not_found"},
            ) from None
        except ValueError:
            raise HTTPException(
                status_code=422,
                detail={"code": "unsupported_source_receipt"},
            ) from None
        except (psycopg.Error, StorageInvariantError) as exc:
            logger.error("receipt_ingest_failed error_class=%s", type(exc).__name__)
            raise HTTPException(
                status_code=503,
                detail={"code": "receipt_storage_unavailable"},
            ) from None

        if _test_fault("crash_after_commit"):
            os._exit(86)

        return JSONResponse(
            status_code=200 if result.duplicate else 201,
            content={"source_receipt_id": result.source_receipt_id},
        )

    @app.get(
        "/v1/source-receipts/{source_receipt_id}",
        tags=["source receipts"],
        responses={
            401: {"description": "Bearer token is missing or invalid."},
            404: {"description": "Receipt does not exist in the authenticated tenant."},
            503: {"description": "API client registry or database is unavailable."},
        },
    )
    def read_source_receipt(
        source_receipt_id: str,
        client: Annotated[APIClient, Depends(current_client)],
    ) -> dict[str, Any]:
        try:
            receipt = get_receipt(client.tenant_id, source_receipt_id)
        except psycopg.Error as exc:
            logger.error("receipt_read_failed error_class=%s", type(exc).__name__)
            raise HTTPException(
                status_code=503,
                detail={"code": "receipt_storage_unavailable"},
            ) from None
        if receipt is None:
            raise HTTPException(status_code=404, detail={"code": "receipt_not_found"})
        return receipt

    def openapi() -> dict[str, Any]:
        if app.openapi_schema is not None:
            return app.openapi_schema
        document = get_openapi(
            title=app.title,
            version=app.version,
            routes=app.routes,
        )
        operation = document["paths"]["/v1/source-receipts"]["post"]
        operation["requestBody"]["content"]["application/json"]["schema"] = _receipt_schema()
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
