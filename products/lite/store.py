"""Local in-memory stores for METERPROOF Lite (DuckDB primary, SQLite fallback)."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from typing import Any

from .adapters import AppRow, InvoiceRow, ProviderRow

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def to_us(value: datetime) -> int:
    """Convert an aware datetime to integer UTC microseconds."""
    delta = value.astimezone(UTC) - _EPOCH
    return (delta.days * 86_400 + delta.seconds) * 1_000_000 + delta.microseconds


class Store:
    """Small parameterized SQL wrapper over DuckDB or stdlib sqlite3."""

    def __init__(self, backend: str, connection: Any) -> None:
        self.backend = backend
        self._con = connection
        self._init_schema()

    def _init_schema(self) -> None:
        statements = [
            """CREATE TABLE app_raw (
                row_id BIGINT, source_receipt_id VARCHAR, source_event_id VARCHAR,
                logical_request_id VARCHAR, occurred_us BIGINT, timezone VARCHAR,
                outcome VARCHAR, provider VARCHAR, model VARCHAR,
                provider_attempt_id VARCHAR, provider_generation_id VARCHAR,
                http_status BIGINT, latency_ms BIGINT, content_key VARCHAR)""",
            """CREATE TABLE provider_raw (
                row_id BIGINT, source_receipt_id VARCHAR, provider_generation_id VARCHAR,
                provider VARCHAR, model VARCHAR, observed_us BIGINT, outcome VARCHAR,
                cost_text VARCHAR, provider_attempt_id VARCHAR, currency VARCHAR,
                content_key VARCHAR)""",
            """CREATE TABLE invoice_raw (
                row_id BIGINT, invoice_id VARCHAR, invoice_line_id VARCHAR,
                period_start_us BIGINT, period_end_us BIGINT,
                period_start_text VARCHAR, period_end_text VARCHAR, timezone VARCHAR,
                currency VARCHAR, invoice_amount_text VARCHAR, line_amount_text VARCHAR,
                provider_generation_id VARCHAR, provider VARCHAR, model VARCHAR,
                content_key VARCHAR)""",
            """CREATE TABLE attempts (
                attempt_id VARCHAR, logical_request_id VARCHAR, effective_outcome VARCHAR,
                occurred_us BIGINT, in_period BIGINT, hint_generations VARCHAR)""",
            """CREATE TABLE generations (
                generation_id VARCHAR, outcome VARCHAR, cost_text VARCHAR,
                observed_us BIGINT, kept_receipt VARCHAR, in_population BIGINT,
                unattributed BIGINT, conflict BIGINT)""",
        ]
        for statement in statements:
            self._con.execute(statement)

    def close(self) -> None:
        close = getattr(self._con, "close", None)
        if close is not None:
            close()

    def query(self, sql: str, params: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
        cursor = self._con.execute(sql, params)
        rows = cursor.fetchall()
        return [tuple(row) for row in rows]

    def _insert_many(self, table: str, columns: list[str], rows: list[tuple[Any, ...]]) -> None:
        if not rows:
            return
        if self.backend == "duckdb":
            import duckdb  # type: ignore[import-not-found]

            with duckdb.appender(table, connection=self._con) as appender:
                appender.append_rows(rows)
            return
        placeholders = "(" + ",".join("?" for _ in columns) + ")"
        chunk_size = 250
        col_sql = ",".join(columns)
        for start in range(0, len(rows), chunk_size):
            chunk = rows[start : start + chunk_size]
            values = ",".join(placeholders for _ in chunk)
            params: list[Any] = [value for row in chunk for value in row]
            self._con.execute(f"INSERT INTO {table} ({col_sql}) VALUES {values}", params)

    def stage_app(self, rows: list[AppRow]) -> None:
        params = [
            (
                index,
                row.source_receipt_id,
                row.source_event_id,
                row.logical_request_id,
                to_us(row.occurred_at),
                row.timezone,
                row.outcome,
                row.provider,
                row.model,
                row.provider_attempt_id,
                row.provider_generation_id,
                row.http_status,
                row.latency_ms,
                row.content_key(),
            )
            for index, row in enumerate(rows, start=1)
        ]
        self._insert_many(
            "app_raw",
            [
                "row_id",
                "source_receipt_id",
                "source_event_id",
                "logical_request_id",
                "occurred_us",
                "timezone",
                "outcome",
                "provider",
                "model",
                "provider_attempt_id",
                "provider_generation_id",
                "http_status",
                "latency_ms",
                "content_key",
            ],
            params,
        )

    def stage_provider(self, rows: list[ProviderRow]) -> None:
        params = [
            (
                index,
                row.source_receipt_id,
                row.provider_generation_id,
                row.provider,
                row.model,
                to_us(row.observed_at),
                row.outcome,
                row.provider_cost_usd,
                row.provider_attempt_id,
                row.currency,
                row.content_key(),
            )
            for index, row in enumerate(rows, start=1)
        ]
        self._insert_many(
            "provider_raw",
            [
                "row_id",
                "source_receipt_id",
                "provider_generation_id",
                "provider",
                "model",
                "observed_us",
                "outcome",
                "cost_text",
                "provider_attempt_id",
                "currency",
                "content_key",
            ],
            params,
        )

    def stage_invoice(self, rows: list[InvoiceRow]) -> None:
        params = [
            (
                index,
                row.invoice_id,
                row.invoice_line_id,
                to_us(row.period_start),
                to_us(row.period_end),
                row.period_start_text,
                row.period_end_text,
                row.timezone,
                row.currency,
                row.invoice_amount,
                row.line_amount,
                row.provider_generation_id,
                row.provider,
                row.model,
                row.content_key(),
            )
            for index, row in enumerate(rows, start=1)
        ]
        self._insert_many(
            "invoice_raw",
            [
                "row_id",
                "invoice_id",
                "invoice_line_id",
                "period_start_us",
                "period_end_us",
                "period_start_text",
                "period_end_text",
                "timezone",
                "currency",
                "invoice_amount_text",
                "line_amount_text",
                "provider_generation_id",
                "provider",
                "model",
                "content_key",
            ],
            params,
        )

    def stage_attempts(self, rows: list[tuple[Any, ...]]) -> None:
        self._insert_many(
            "attempts",
            [
                "attempt_id",
                "logical_request_id",
                "effective_outcome",
                "occurred_us",
                "in_period",
                "hint_generations",
            ],
            rows,
        )

    def stage_generations(self, rows: list[tuple[Any, ...]]) -> None:
        self._insert_many(
            "generations",
            [
                "generation_id",
                "outcome",
                "cost_text",
                "observed_us",
                "kept_receipt",
                "in_population",
                "unattributed",
                "conflict",
            ],
            rows,
        )


def open_store(backend: str = "auto") -> Store:
    """Open DuckDB when importable, otherwise fall back to stdlib sqlite3."""
    if backend not in ("auto", "duckdb", "sqlite"):
        raise ValueError(f"unknown store backend: {backend}")
    con: Any
    if backend in ("auto", "duckdb"):
        try:
            import duckdb  # type: ignore[import-not-found]
        except ImportError:
            if backend == "duckdb":
                raise
        else:
            con = duckdb.connect(":memory:")
            con.execute("SET enable_external_access = false")
            con.execute("SET autoload_known_extensions = false")
            con.execute("SET autoinstall_known_extensions = false")
            con.execute("SET threads = 1")
            return Store("duckdb", con)
    con = sqlite3.connect(":memory:")
    return Store("sqlite", con)
