"""Atomic receipt/outbox persistence using the existing P2.1 schema."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from services.ingestion_api.auth import APIClient
from services.ingestion_api.contracts import canonical_payload_sha256
from services.ingestion_api.generation_guard import guard_generation_link

_DEFAULT_DATABASE_URL = (
    "postgresql+psycopg://meterproof_local:meterproof_local_only@127.0.0.1:54329/meterproof"
)


class ReceiptConflict(Exception):
    """An event identity already exists with different content or binding."""


class ProviderGenerationObserved(Exception):
    """P2 admits a single canonical provider receipt per generation."""


class MissingProviderAttempt(Exception):
    """A linked provider receipt refers to no app-owned attempt in this tenant."""


class StorageInvariantError(Exception):
    """Persisted event rows do not satisfy their durable identity contract."""


@dataclass(frozen=True)
class IngestResult:
    source_receipt_id: str
    duplicate: bool


def _database_url(database_url: str | None = None) -> str:
    value = database_url or os.getenv("METERPROOF_DATABASE_URL") or _DEFAULT_DATABASE_URL
    return value.replace("postgresql+psycopg://", "postgresql://", 1)


def _binding_values(client: APIClient) -> tuple[str | None, str | None]:
    binding = client.provider_binding
    if binding is None:
        return None, None
    return binding.provider_id, binding.provider_account_ref


def _same_binding(
    left_provider_id: str | None,
    left_account_ref: str | None,
    right_provider_id: str | None,
    right_account_ref: str | None,
) -> bool:
    return (left_provider_id, left_account_ref) == (right_provider_id, right_account_ref)


def _ensure_request_intent(
    connection: psycopg.Connection[Any],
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
        raise ReceiptConflict


def _ensure_app_attempt(
    connection: psycopg.Connection[Any],
    *,
    tenant_id: str,
    logical_request_id: str,
    provider_attempt_id: str,
    provider_id: str | None,
    provider_account_ref: str | None,
    provider_generation_id: str | None,
) -> None:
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
        or not _same_binding(row[1], row[2], provider_id, provider_account_ref)
    ):
        raise ReceiptConflict


def _require_linked_attempt(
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
        raise MissingProviderAttempt
    if row[1] is None and row[2] is None:
        return
    if not _same_binding(row[1], row[2], provider_id, provider_account_ref):
        raise ReceiptConflict


def ingest_receipt(receipt: dict[str, Any], client: APIClient) -> IngestResult:
    source_kind = receipt["source_kind"]
    if source_kind not in {"APP", "PROVIDER"}:
        raise ValueError("invoice receipts are owned by the CSV importer")

    tenant_id = client.tenant_id
    source_event_id = receipt["source_event_id"]
    source_receipt_id = receipt["source_receipt_id"]
    logical_request_id = receipt.get("logical_request_id")
    provider_attempt_id = receipt.get("provider_attempt_id")
    provider_generation_id = receipt.get("provider_generation_id")
    provider_id, provider_account_ref = _binding_values(client)
    payload_sha256 = canonical_payload_sha256(receipt)

    if provider_generation_id is not None and provider_id is None:
        raise ValueError("provider binding is required for a generation identity")

    aggregate_id = (
        str(logical_request_id)
        if source_kind == "APP" and logical_request_id is not None
        else str(source_event_id)
    )
    payload = Jsonb(receipt)

    try:
        with psycopg.connect(_database_url()) as connection:
            inserted = connection.execute(
                "INSERT INTO meterproof.outbox_events "
                "(tenant_id, source_kind, source_event_id, aggregate_id, event_type, payload, payload_sha256) "
                "VALUES (%s, %s, %s, %s, 'source.received', %s, %s) "
                "ON CONFLICT (tenant_id, source_kind, source_event_id) DO NOTHING "
                "RETURNING source_event_id",
                (
                    tenant_id,
                    source_kind,
                    source_event_id,
                    aggregate_id,
                    payload,
                    payload_sha256,
                ),
            ).fetchone()

            if inserted is None:
                existing = connection.execute(
                    "SELECT source_receipt_id, payload_sha256, provider_id, provider_account_ref "
                    "FROM meterproof.source_receipts "
                    "WHERE tenant_id = %s AND source_kind = %s AND source_event_id = %s",
                    (tenant_id, source_kind, source_event_id),
                ).fetchone()
                if existing is None:
                    raise StorageInvariantError
                if existing[1] != payload_sha256 or not _same_binding(
                    existing[2], existing[3], provider_id, provider_account_ref
                ):
                    raise ReceiptConflict
                return IngestResult(existing[0], duplicate=True)

            guard_generation_link(
                connection,
                tenant_id=tenant_id,
                provider_attempt_id=provider_attempt_id,
                provider_id=provider_id,
                provider_account_ref=provider_account_ref,
                provider_generation_id=provider_generation_id,
            )
            if (
                source_kind == "PROVIDER"
                and connection.execute(
                    "SELECT 1 FROM meterproof.source_receipts WHERE source_kind='PROVIDER' "
                    "AND provider_id=%s AND provider_account_ref=%s AND provider_generation_id=%s",
                    (provider_id, provider_account_ref, provider_generation_id),
                ).fetchone()
                is not None
            ):
                raise ProviderGenerationObserved

            if source_kind == "APP" and logical_request_id is not None:
                _ensure_request_intent(
                    connection,
                    tenant_id,
                    logical_request_id,
                    receipt["origin"],
                )

            if source_kind == "APP" and provider_attempt_id is not None:
                if not isinstance(logical_request_id, str):
                    raise ReceiptConflict
                _ensure_app_attempt(
                    connection,
                    tenant_id=tenant_id,
                    logical_request_id=logical_request_id,
                    provider_attempt_id=provider_attempt_id,
                    provider_id=provider_id,
                    provider_account_ref=provider_account_ref,
                    provider_generation_id=provider_generation_id,
                )
            elif source_kind == "PROVIDER" and provider_attempt_id is not None:
                if not isinstance(logical_request_id, str):
                    raise ReceiptConflict
                _require_linked_attempt(
                    connection,
                    tenant_id=tenant_id,
                    logical_request_id=logical_request_id,
                    provider_attempt_id=provider_attempt_id,
                    provider_id=provider_id,
                    provider_account_ref=provider_account_ref,
                )

            connection.execute(
                "INSERT INTO meterproof.source_receipts "
                "(tenant_id, source_receipt_id, schema_version, source_event_id, payload_sha256, origin, "
                "source_kind, logical_request_id, provider_attempt_id, provider_generation_id, occurred_at, "
                "source_committed_at, first_observed_at, outcome, known_provider_cost_usd, "
                "provider_amount_evidence_id, billing_period_id, source_reference, redaction_status, "
                "invoice_amount_usd, provider_id, provider_account_ref) "
                "VALUES (%s, %s, '1', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    tenant_id,
                    source_receipt_id,
                    source_event_id,
                    payload_sha256,
                    receipt["origin"],
                    source_kind,
                    logical_request_id,
                    provider_attempt_id,
                    provider_generation_id,
                    receipt["occurred_at"],
                    receipt.get("source_committed_at"),
                    receipt["first_observed_at"],
                    receipt["outcome"],
                    receipt.get("known_provider_cost_usd"),
                    receipt.get("provider_amount_evidence_id"),
                    receipt.get("billing_period_id"),
                    receipt.get("source_reference"),
                    receipt.get("redaction_status", "RESTRICTED"),
                    receipt.get("invoice_amount_usd"),
                    provider_id,
                    provider_account_ref,
                ),
            )
    except psycopg.errors.UniqueViolation as exc:
        if exc.diag.constraint_name == "uq_source_receipt_provider_generation":
            raise ProviderGenerationObserved from None
        if exc.diag.constraint_name == "ck_receipt_generation_attempt_link":
            from services.ingestion_api.generation_guard import GenerationAttemptConflict

            raise GenerationAttemptConflict from None
        raise ReceiptConflict from None

    return IngestResult(source_receipt_id, duplicate=False)


def get_receipt(tenant_id: str, source_receipt_id: str) -> dict[str, Any] | None:
    with psycopg.connect(_database_url()) as connection:
        row = connection.execute(
            "SELECT event.payload "
            "FROM meterproof.source_receipts AS receipt "
            "JOIN meterproof.outbox_events AS event "
            "ON event.tenant_id = receipt.tenant_id "
            "AND event.source_kind = receipt.source_kind "
            "AND event.source_event_id = receipt.source_event_id "
            "WHERE receipt.tenant_id = %s AND receipt.source_receipt_id = %s",
            (tenant_id, source_receipt_id),
        ).fetchone()
    return None if row is None else row[0]
