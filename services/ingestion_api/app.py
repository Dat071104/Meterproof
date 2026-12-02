"""Private FastAPI boundary for authenticated, idempotent source receipts."""

from __future__ import annotations

import hashlib
import json
import logging
import os
from pathlib import Path
from typing import Annotated, Any

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Security
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from services.ingestion_api.auth import (
    APIClient,
    AuthenticationError,
    ClientRegistryError,
    authenticate,
)
from services.ingestion_api.contracts import ReceiptValidationError, validate_source_receipt
from services.ingestion_api.generation_guard import GenerationAttemptConflict
from services.ingestion_api.storage import (
    IngestResult,
    MissingProviderAttempt,
    ProviderGenerationObserved,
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
    credentials: Annotated[HTTPAuthorizationCredentials | None, Security(_BEARER)],
) -> APIClient:
    authorization = (
        f"{credentials.scheme} {credentials.credentials}" if credentials is not None else None
    )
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


def create_app() -> FastAPI:
    app = FastAPI(title="METERPROOF private ingestion API", version="1.0.0")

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
        except (GenerationAttemptConflict, ProviderGenerationObserved) as exc:
            code = (
                "PROVIDER_GENERATION_ATTEMPT_CONFLICT"
                if isinstance(exc, GenerationAttemptConflict)
                else "PROVIDER_GENERATION_ALREADY_OBSERVED"
            )
            raise HTTPException(status_code=409, detail={"code": code}) from None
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
    return app


app = create_app()
