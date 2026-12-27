"""Small synthetic input builders for Lite tests (no production code shared)."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any


def write_text(tmp_path: Path, name: str, text: str) -> str:
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return str(path)


def write_json(tmp_path: Path, name: str, obj: Any) -> str:
    return write_text(tmp_path, name, json.dumps(obj, indent=2) + "\n")


def write_jsonl(tmp_path: Path, name: str, rows: list[dict[str, Any]]) -> str:
    return write_text(
        tmp_path,
        name,
        "".join(json.dumps(row, separators=(",", ":")) + "\n" for row in rows),
    )


def write_csv(
    tmp_path: Path,
    name: str,
    header: list[str],
    rows: list[dict[str, Any]],
) -> str:
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=header, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: "" if row.get(key) is None else row.get(key) for key in header})
    return str(path)


def policy(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "schema_version": "policy.v1",
        "policy_version": "demo-v1",
        "currency": "USD",
        "unit_price": "0.05",
        "rounding": "ROUND_HALF_EVEN",
        "period_start": "2026-12-01T00:00:00Z",
        "period_end": "2026-12-02T00:00:00Z",
        "timezone": "UTC",
    }
    data.update(overrides)
    return data


def app_row(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "schema_version": "app_logs.v1",
        "source_receipt_id": "r-1",
        "source_event_id": "evt-1",
        "logical_request_id": "req-1",
        "occurred_at": "2026-12-01T10:00:00Z",
        "timezone": "UTC",
        "outcome": "APP_OBSERVED_SUCCESS",
        "provider": "synthetic-provider",
        "model": "synthetic-model",
        "provider_attempt_id": "att-1",
    }
    data.update(overrides)
    return data


def provider_row(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "schema_version": "provider_records.v1",
        "source_receipt_id": "p-1",
        "provider_generation_id": "gen-1",
        "provider": "synthetic-provider",
        "model": "synthetic-model",
        "observed_at": "2026-12-01T10:00:05Z",
        "outcome": "PROVIDER_CONFIRMED_BILLED",
        "provider_cost_usd": "0.012",
        "provider_attempt_id": "att-1",
        "currency": "USD",
    }
    data.update(overrides)
    return data


INVOICE_HEADER = [
    "schema_version",
    "invoice_id",
    "invoice_line_id",
    "period_start",
    "period_end",
    "timezone",
    "currency",
    "invoice_amount",
    "line_amount",
]


def invoice_row(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "schema_version": "invoice_export.v1",
        "invoice_id": "inv-1",
        "invoice_line_id": "line-1",
        "period_start": "2026-12-01T00:00:00Z",
        "period_end": "2026-12-02T00:00:00Z",
        "timezone": "UTC",
        "currency": "USD",
        "invoice_amount": "0.05",
    }
    data.update(overrides)
    return data


def provider_header() -> list[str]:
    return [
        "schema_version",
        "source_receipt_id",
        "provider_generation_id",
        "provider",
        "model",
        "observed_at",
        "outcome",
        "provider_cost_usd",
        "provider_attempt_id",
        "currency",
    ]


def app_header() -> list[str]:
    return [
        "schema_version",
        "source_receipt_id",
        "source_event_id",
        "logical_request_id",
        "occurred_at",
        "timezone",
        "outcome",
        "provider",
        "model",
        "provider_attempt_id",
        "provider_generation_id",
        "http_status",
        "latency_ms",
    ]
