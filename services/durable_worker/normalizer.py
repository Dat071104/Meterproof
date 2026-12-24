"""Idempotent source-receipt normalization from the persisted outbox contract."""

from __future__ import annotations

from typing import Any

import psycopg

from services.ingestion_api.contracts import (
    ReceiptValidationError,
    canonical_payload_sha256,
    validate_source_receipt,
)
from services.ingestion_api.generation_guard import GenerationAttemptConflict, guard_generation_link


class NormalizationError(Exception):
    """An outbox event and its immutable source receipt do not agree."""


def _ensure_request_intent(
    connection: psycopg.Connection[Any],
    *,
    tenant_id: str,
    logical_request_id: str,
    origin: str,
) -> None:
    connection.execute(
        "INSERT INTO meterproof.request_intents (tenant_id, logical_request_id, origin) "
        "VALUES (%s, %s, %s) ON CONFLICT (tenant_id, logical_request_id) DO NOTHING",
        (tenant_id, logical_request_id, origin),
    )
    row = connection.execute(
        "SELECT origin FROM meterproof.request_intents "
        "WHERE tenant_id = %s AND logical_request_id = %s",
        (tenant_id, logical_request_id),
    ).fetchone()
    if row is None or row[0] != origin:
        raise NormalizationError


def _normalize_app_attempt(
    connection: psycopg.Connection[Any],
    *,
    tenant_id: str,
    logical_request_id: str,
    provider_attempt_id: str,
    provider_id: str | None,
    provider_account_ref: str | None,
    provider_generation_id: str | None,
) -> None:
    try:
        guard_generation_link(
            connection,
            tenant_id=tenant_id,
            provider_attempt_id=provider_attempt_id,
            provider_id=provider_id,
            provider_account_ref=provider_account_ref,
            provider_generation_id=provider_generation_id,
        )
    except GenerationAttemptConflict as exc:
        raise NormalizationError from exc
    connection.execute(
        "INSERT INTO meterproof.provider_attempts "
        "(tenant_id, provider_attempt_id, logical_request_id, provider_id, "
        "provider_account_ref, provider_generation_id) "
        "VALUES (%s, %s, %s, %s, %s, %s) "
        "ON CONFLICT (tenant_id, provider_attempt_id) DO NOTHING",
        (
            tenant_id,
            provider_attempt_id,
            logical_request_id,
            provider_id,
            provider_account_ref,
            provider_generation_id,
        ),
    )
    row = connection.execute(
        "SELECT logical_request_id, provider_id, provider_account_ref, provider_generation_id "
        "FROM meterproof.provider_attempts "
        "WHERE tenant_id = %s AND provider_attempt_id = %s",
        (tenant_id, provider_attempt_id),
    ).fetchone()
    if (
        row is None
        or row[0] != logical_request_id
        or (
            row[3] is not None
            and provider_generation_id is not None
            and row[3] != provider_generation_id
        )
        or (row[1], row[2])
        != (
            provider_id,
            provider_account_ref,
        )
    ):
        raise NormalizationError


def _verify_linked_attempt(
    connection: psycopg.Connection[Any],
    *,
    tenant_id: str,
    logical_request_id: str,
    provider_attempt_id: str,
    provider_id: str | None,
    provider_account_ref: str | None,
) -> None:
    row = connection.execute(
        "SELECT logical_request_id, provider_id, provider_account_ref "
        "FROM meterproof.provider_attempts "
        "WHERE tenant_id = %s AND provider_attempt_id = %s",
        (tenant_id, provider_attempt_id),
    ).fetchone()
    if row is None or row[0] != logical_request_id:
        raise NormalizationError
    if row[1] is None and row[2] is None:
        return
    if row != (logical_request_id, provider_id, provider_account_ref):
        raise NormalizationError


def normalize_outbox_event(
    connection: psycopg.Connection[Any],
    *,
    tenant_id: str,
    source_kind: str,
    source_event_id: str,
    outbox_payload: Any,
    outbox_payload_sha256: str,
) -> None:
    row = connection.execute(
        "SELECT source_receipt_id, payload_sha256, origin, logical_request_id, "
        "provider_attempt_id, provider_generation_id, provider_id, provider_account_ref "
        "FROM meterproof.source_receipts "
        "WHERE tenant_id = %s AND source_kind = %s AND source_event_id = %s",
        (tenant_id, source_kind, source_event_id),
    ).fetchone()
    if row is None:
        raise NormalizationError

    (
        source_receipt_id,
        receipt_sha256,
        origin,
        logical_request_id,
        provider_attempt_id,
        provider_generation_id,
        provider_id,
        provider_account_ref,
    ) = row
    if not isinstance(outbox_payload, dict):
        raise NormalizationError
    if "provider_id" in outbox_payload or "provider_account_ref" in outbox_payload:
        raise NormalizationError
    if (
        outbox_payload.get("source_receipt_id") != source_receipt_id
        or outbox_payload.get("source_event_id") != source_event_id
        or outbox_payload.get("source_kind") != source_kind
        or outbox_payload.get("tenant_id") != tenant_id
        or receipt_sha256 != outbox_payload_sha256
    ):
        raise NormalizationError
    try:
        validate_source_receipt(outbox_payload)
    except ReceiptValidationError as exc:
        raise NormalizationError from exc
    if canonical_payload_sha256(outbox_payload) != receipt_sha256:
        raise NormalizationError

    try:
        guard_generation_link(
            connection,
            tenant_id=tenant_id,
            provider_attempt_id=provider_attempt_id,
            provider_id=provider_id,
            provider_account_ref=provider_account_ref,
            provider_generation_id=provider_generation_id,
        )
    except GenerationAttemptConflict as exc:
        raise NormalizationError from exc

    if source_kind == "INVOICE":
        return

    if source_kind == "APP" and logical_request_id is not None:
        _ensure_request_intent(
            connection,
            tenant_id=tenant_id,
            logical_request_id=logical_request_id,
            origin=origin,
        )
        if provider_attempt_id is not None:
            _normalize_app_attempt(
                connection,
                tenant_id=tenant_id,
                logical_request_id=logical_request_id,
                provider_attempt_id=provider_attempt_id,
                provider_id=provider_id,
                provider_account_ref=provider_account_ref,
                provider_generation_id=provider_generation_id,
            )
        return

    if source_kind == "PROVIDER":
        if provider_generation_id is None or provider_id is None or provider_account_ref is None:
            raise NormalizationError
        if provider_attempt_id is not None:
            if logical_request_id is None:
                raise NormalizationError
            _verify_linked_attempt(
                connection,
                tenant_id=tenant_id,
                logical_request_id=logical_request_id,
                provider_attempt_id=provider_attempt_id,
                provider_id=provider_id,
                provider_account_ref=provider_account_ref,
            )
        connection.execute(
            "INSERT INTO meterproof.provider_observations "
            "(tenant_id, source_receipt_id, provider_id, provider_account_ref, provider_generation_id) "
            "VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (tenant_id, source_receipt_id) DO NOTHING",
            (
                tenant_id,
                source_receipt_id,
                provider_id,
                provider_account_ref,
                provider_generation_id,
            ),
        )
        observation = connection.execute(
            "SELECT provider_id, provider_account_ref, provider_generation_id "
            "FROM meterproof.provider_observations "
            "WHERE tenant_id = %s AND source_receipt_id = %s",
            (tenant_id, source_receipt_id),
        ).fetchone()
        if observation != (provider_id, provider_account_ref, provider_generation_id):
            raise NormalizationError
        return

    raise NormalizationError
