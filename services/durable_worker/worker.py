"""Persistent PostgreSQL outbox worker with leases, retries and a bounded DLQ."""

from __future__ import annotations

import argparse
import hashlib
import logging
import os
import socket
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import psycopg

from services.durable_worker.normalizer import normalize_outbox_event

logger = logging.getLogger(__name__)
_DEFAULT_DATABASE_URL = (
    "postgresql+psycopg://meterproof_local:meterproof_local_only@127.0.0.1:54329/meterproof"
)
MAX_ATTEMPTS = 5
BASE_BACKOFF_SECONDS = 2
MAX_BACKOFF_SECONDS = 60


@dataclass(frozen=True)
class LeasedEvent:
    tenant_id: str
    source_kind: str
    source_event_id: str
    job_id: str
    worker_id: str
    fencing_token: int
    attempt_count: int
    payload: Any
    payload_sha256: str


class LeaseLost(Exception):
    """A worker no longer owns the lease and may not ack the event."""


def _database_url() -> str:
    value = os.getenv("METERPROOF_DATABASE_URL", _DEFAULT_DATABASE_URL)
    return value.replace("postgresql+psycopg://", "postgresql://", 1)


def retry_delay_seconds(attempt_count: int) -> int:
    return min(BASE_BACKOFF_SECONDS * (2 ** max(0, attempt_count - 1)), MAX_BACKOFF_SECONDS)


def _lease_seconds() -> float:
    if os.getenv("METERPROOF_TEST_MODE") == "1":
        try:
            return max(0.1, float(os.getenv("METERPROOF_WORKER_LEASE_SECONDS", "1")))
        except ValueError:
            return 1.0
    return 30.0


def _test_fault(name: str) -> bool:
    if os.getenv("METERPROOF_TEST_MODE") != "1":
        return False
    return os.getenv("METERPROOF_FAULT") == name


def _claim_event(
    *,
    worker_id: str,
    tenant_id: str | None,
    source_kind: str | None,
    source_event_id: str | None,
) -> LeasedEvent | None:
    filters: list[str] = []
    parameters: list[str] = []
    if tenant_id is not None:
        filters.append("event.tenant_id = %s")
        parameters.append(tenant_id)
    if source_kind is not None:
        filters.append("event.source_kind = %s")
        parameters.append(source_kind)
    if source_event_id is not None:
        filters.append("event.source_event_id = %s")
        parameters.append(source_event_id)
    filter_sql = " AND " + " AND ".join(filters) if filters else ""

    with psycopg.connect(_database_url()) as connection:
        row = connection.execute(
            "SELECT event.tenant_id, event.source_kind, event.source_event_id, "
            "event.attempt_count, event.payload, event.payload_sha256 "
            "FROM meterproof.outbox_events AS event "
            "LEFT JOIN meterproof.job_leases AS lease "
            "ON lease.tenant_id = event.tenant_id "
            "AND lease.source_kind = event.source_kind "
            "AND lease.source_event_id = event.source_event_id "
            "WHERE event.status IN ('PENDING', 'LEASED') "
            "AND event.available_at <= now() "
            "AND (lease.job_id IS NULL OR lease.expires_at <= now())"
            + filter_sql
            + " ORDER BY event.created_at, event.tenant_id, event.source_kind, event.source_event_id "
            "LIMIT 1 FOR UPDATE OF event SKIP LOCKED",
            parameters,
        ).fetchone()
        if row is None:
            return None

        tenant_id_value, source_kind_value, event_id, prior_attempts, payload, payload_sha = row
        job_id = f"{source_kind_value}:{event_id}"
        if prior_attempts >= MAX_ATTEMPTS:
            connection.execute(
                "UPDATE meterproof.outbox_events SET status = 'DEAD', error_class = %s "
                "WHERE tenant_id = %s AND source_kind = %s AND source_event_id = %s",
                (
                    "MaxAttemptsExceeded",
                    tenant_id_value,
                    source_kind_value,
                    event_id,
                ),
            )
            connection.execute(
                "DELETE FROM meterproof.job_leases WHERE tenant_id = %s AND job_id = %s",
                (tenant_id_value, job_id),
            )
            logger.warning(
                "outbox_event_failed tenant_id=%s source_kind=%s source_event_id_sha256=%s source_event_id_length=%s "
                "attempt=%s error_class=MaxAttemptsExceeded status=DEAD",
                tenant_id_value,
                source_kind_value,
                hashlib.sha256(event_id.encode("utf-8")).hexdigest()[:16],
                len(event_id),
                prior_attempts,
            )
            return None
        previous_lease = connection.execute(
            "SELECT fencing_token FROM meterproof.job_leases WHERE tenant_id = %s AND job_id = %s",
            (tenant_id_value, job_id),
        ).fetchone()
        fencing_token = 1 if previous_lease is None else previous_lease[0] + 1
        lease_until = datetime.now(UTC) + timedelta(seconds=_lease_seconds())
        connection.execute(
            "INSERT INTO meterproof.job_leases "
            "(tenant_id, job_id, source_kind, source_event_id, lease_owner, fencing_token, expires_at) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (tenant_id, job_id) DO UPDATE SET "
            "lease_owner = EXCLUDED.lease_owner, fencing_token = EXCLUDED.fencing_token, "
            "expires_at = EXCLUDED.expires_at",
            (
                tenant_id_value,
                job_id,
                source_kind_value,
                event_id,
                worker_id,
                fencing_token,
                lease_until,
            ),
        )
        attempt_count = prior_attempts + 1
        connection.execute(
            "UPDATE meterproof.outbox_events "
            "SET status = 'LEASED', attempt_count = %s "
            "WHERE tenant_id = %s AND source_kind = %s AND source_event_id = %s",
            (attempt_count, tenant_id_value, source_kind_value, event_id),
        )
    return LeasedEvent(
        tenant_id_value,
        source_kind_value,
        event_id,
        job_id,
        worker_id,
        fencing_token,
        attempt_count,
        payload,
        payload_sha,
    )


def _apply_side_effect(event: LeasedEvent) -> None:
    with psycopg.connect(_database_url()) as connection:
        normalize_outbox_event(
            connection,
            tenant_id=event.tenant_id,
            source_kind=event.source_kind,
            source_event_id=event.source_event_id,
            outbox_payload=event.payload,
            outbox_payload_sha256=event.payload_sha256,
        )


def _owns_lease(connection: psycopg.Connection[Any], event: LeasedEvent) -> bool:
    outbox = connection.execute(
        "SELECT status FROM meterproof.outbox_events "
        "WHERE tenant_id = %s AND source_kind = %s AND source_event_id = %s FOR UPDATE",
        (event.tenant_id, event.source_kind, event.source_event_id),
    ).fetchone()
    if outbox is None or outbox[0] != "LEASED":
        return False
    row = connection.execute(
        "SELECT fencing_token FROM meterproof.job_leases "
        "WHERE tenant_id = %s AND job_id = %s AND lease_owner = %s FOR UPDATE",
        (event.tenant_id, event.job_id, event.worker_id),
    ).fetchone()
    return row is not None and row[0] == event.fencing_token


def _ack_event(event: LeasedEvent) -> None:
    with psycopg.connect(_database_url()) as connection:
        if not _owns_lease(connection, event):
            raise LeaseLost
        connection.execute(
            "UPDATE meterproof.outbox_events "
            "SET status = 'DONE', processed_at = now(), error_class = NULL "
            "WHERE tenant_id = %s AND source_kind = %s AND source_event_id = %s "
            "AND status = 'LEASED'",
            (event.tenant_id, event.source_kind, event.source_event_id),
        )
        connection.execute(
            "DELETE FROM meterproof.job_leases WHERE tenant_id = %s AND job_id = %s",
            (event.tenant_id, event.job_id),
        )


def _record_failure(event: LeasedEvent, error: Exception) -> None:
    error_class = type(error).__name__
    canonical_conflict = (
        isinstance(error, psycopg.errors.UniqueViolation)
        and error.diag.constraint_name == "uq_provider_observation_generation"
    )
    if canonical_conflict:
        error_class = "PROVIDER_GENERATION_ALREADY_OBSERVED"
    dead = canonical_conflict or event.attempt_count >= MAX_ATTEMPTS
    available_at = datetime.now(UTC) + timedelta(
        seconds=0 if dead else retry_delay_seconds(event.attempt_count)
    )
    with psycopg.connect(_database_url()) as connection:
        if not _owns_lease(connection, event):
            raise LeaseLost
        connection.execute(
            "UPDATE meterproof.outbox_events "
            "SET status = %s, available_at = %s, error_class = %s "
            "WHERE tenant_id = %s AND source_kind = %s AND source_event_id = %s "
            "AND status = 'LEASED'",
            (
                "DEAD" if dead else "PENDING",
                available_at,
                error_class,
                event.tenant_id,
                event.source_kind,
                event.source_event_id,
            ),
        )
        connection.execute(
            "DELETE FROM meterproof.job_leases WHERE tenant_id = %s AND job_id = %s",
            (event.tenant_id, event.job_id),
        )
    logger.warning(
        "outbox_event_failed tenant_id=%s source_kind=%s source_event_id_sha256=%s source_event_id_length=%s "
        "attempt=%s error_class=%s status=%s",
        event.tenant_id,
        event.source_kind,
        hashlib.sha256(event.source_event_id.encode("utf-8")).hexdigest()[:16],
        len(event.source_event_id),
        event.attempt_count,
        error_class,
        "DEAD" if dead else "PENDING",
    )


def process_event_once(
    *,
    tenant_id: str | None = None,
    source_kind: str | None = None,
    source_event_id: str | None = None,
    worker_id: str | None = None,
) -> bool:
    selected_worker = worker_id or f"{socket.gethostname()}-{os.getpid()}-{uuid4().hex[:8]}"
    event = _claim_event(
        worker_id=selected_worker,
        tenant_id=tenant_id,
        source_kind=source_kind,
        source_event_id=source_event_id,
    )
    if event is None:
        return False
    try:
        _apply_side_effect(event)
        if _test_fault("crash_after_side_effect"):
            os._exit(87)
        _ack_event(event)
    except LeaseLost:
        logger.warning(
            "outbox_lease_lost tenant_id=%s source_kind=%s source_event_id_sha256=%s source_event_id_length=%s",
            event.tenant_id,
            event.source_kind,
            hashlib.sha256(event.source_event_id.encode("utf-8")).hexdigest()[:16],
            len(event.source_event_id),
        )
    except Exception as exc:  # noqa: BLE001 — failed work must be persisted for retry/DLQ.
        try:
            _record_failure(event, exc)
        except LeaseLost:
            logger.warning(
                "outbox_lease_lost tenant_id=%s source_kind=%s source_event_id_sha256=%s source_event_id_length=%s",
                event.tenant_id,
                event.source_kind,
                hashlib.sha256(event.source_event_id.encode("utf-8")).hexdigest()[:16],
                len(event.source_event_id),
            )
    return True


def run_forever(*, poll_seconds: float = 0.25, worker_id: str | None = None) -> None:
    selected_worker = worker_id or f"{socket.gethostname()}-{os.getpid()}"
    while True:
        if not process_event_once(worker_id=selected_worker):
            time.sleep(poll_seconds)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the PostgreSQL outbox worker")
    parser.add_argument("--once", action="store_true", help="process at most one available event")
    parser.add_argument("--worker-id")
    parser.add_argument("--tenant-id")
    parser.add_argument("--source-kind", choices=("APP", "PROVIDER", "INVOICE"))
    parser.add_argument("--source-event-id")
    args = parser.parse_args()
    selectors = (args.tenant_id, args.source_kind, args.source_event_id)
    if any(value is not None for value in selectors) and os.getenv("METERPROOF_TEST_MODE") != "1":
        parser.error("event selectors are available only in test mode")
    if any(value is not None for value in selectors) and not all(
        value is not None for value in selectors
    ):
        parser.error("all three event selectors are required together")
    if args.once:
        process_event_once(
            tenant_id=args.tenant_id,
            source_kind=args.source_kind,
            source_event_id=args.source_event_id,
            worker_id=args.worker_id,
        )
    else:
        run_forever(worker_id=args.worker_id)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
