"""Exact input builders sourced from frozen P5 T02 and MP-004 fixtures."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

_PERIOD = {
    "billing_period_id": "2026-11-01_UTC",
    "start": "2026-11-01T00:00:00Z",
    "end": "2026-12-01T00:00:00Z",
    "time_zone": "UTC",
}


def build_t02_input(*, tenant_id: str) -> dict[str, Any]:
    """Mirror only T02's frozen six receipt inputs and one invoice row (p5_tmatrix_live.py:247-410)."""
    logical = f"{tenant_id}-req"
    prefix = {
        "schema_version": "1",
        "origin": "SYNTHETIC",
        "tenant_id": tenant_id,
        "logical_request_id": logical,
        "redaction_status": "SANITIZED",
    }
    receipts = [
        {
            **prefix,
            "source_receipt_id": f"{tenant_id}-intent",
            "source_event_id": f"{tenant_id}-evt-intent",
            "source_kind": "APP",
            "occurred_at": "2026-11-15T10:00:00Z",
            "first_observed_at": "2026-11-15T10:00:01Z",
            "outcome": "REQUEST_INTENT",
        },
        {
            **prefix,
            "source_receipt_id": f"{tenant_id}-app-1",
            "source_event_id": f"{tenant_id}-evt-app-1",
            "source_kind": "APP",
            "provider_attempt_id": f"{tenant_id}-att-1",
            "provider_generation_id": f"{tenant_id}-gen-1",
            "occurred_at": "2026-11-15T10:00:02Z",
            "first_observed_at": "2026-11-15T10:00:03Z",
            "outcome": "APP_OBSERVED_SUCCESS",
        },
        {
            **prefix,
            "source_receipt_id": f"{tenant_id}-prov-1",
            "source_event_id": f"{tenant_id}-evt-prov-1",
            "source_kind": "PROVIDER",
            "provider_attempt_id": f"{tenant_id}-att-1",
            "provider_generation_id": f"{tenant_id}-gen-1",
            "occurred_at": "2026-11-15T10:00:04Z",
            "first_observed_at": "2026-11-15T10:00:05Z",
            "outcome": "PROVIDER_CONFIRMED_BILLED",
            "known_provider_cost_usd": "0.012000000000",
            "provider_amount_evidence_id": f"{tenant_id}-amt-1",
        },
        {
            **prefix,
            "source_receipt_id": f"{tenant_id}-app-2",
            "source_event_id": f"{tenant_id}-evt-app-2",
            "source_kind": "APP",
            "provider_attempt_id": f"{tenant_id}-att-2",
            "provider_generation_id": f"{tenant_id}-gen-2",
            "occurred_at": "2026-11-15T10:00:06Z",
            "first_observed_at": "2026-11-15T10:00:07Z",
            "outcome": "APP_OBSERVED_SUCCESS",
        },
        {
            **prefix,
            "source_receipt_id": f"{tenant_id}-prov-2",
            "source_event_id": f"{tenant_id}-evt-prov-2",
            "source_kind": "PROVIDER",
            "provider_attempt_id": f"{tenant_id}-att-2",
            "provider_generation_id": f"{tenant_id}-gen-2",
            "occurred_at": "2026-11-15T10:00:08Z",
            "first_observed_at": "2026-11-15T10:00:09Z",
            "outcome": "PROVIDER_CONFIRMED_BILLED",
            "known_provider_cost_usd": "0.008000000000",
            "provider_amount_evidence_id": f"{tenant_id}-amt-2",
        },
    ]
    invoice = {
        "invoice_import_id": f"{tenant_id}-imp",
        "expected_segments": ["t02-seg-1"],
        "import_first_observed_at": "2026-11-15T10:00:11Z",
        "rows": [
            {
                "invoice_line_id": f"{tenant_id}-line",
                "segment_id": "t02-seg-1",
                "billing_period_id": _PERIOD["billing_period_id"],
                "source_reference": f"{tenant_id}-ref",
                "invoice_amount_usd": "0.05",
                "occurred_at": "2026-11-15T10:00:10Z",
                "first_observed_at": "2026-11-15T10:00:11Z",
            }
        ],
    }
    return {
        "tenant_id": tenant_id,
        "scope": "T02-TWO-ATTEMPTS",
        "receipts": receipts,
        "invoice": invoice,
        "period": dict(_PERIOD),
        "as_known_at": "2026-12-01T00:00:00Z",
        "policy_version": "t02-v1",
        "unit_price_usd": "0.05",
        "expected_facts": {
            "billable_units": 1,
            "known_provider_spend_usd": "0.020000000000",
            "customer_charge_usd": "0.05",
            "provider_generation_ids_counted": [
                f"{tenant_id}-gen-1",
                f"{tenant_id}-gen-2",
            ],
        },
    }


def select_mp004_stage(fixture_path: Path, stage: str) -> dict[str, Any]:
    """Select exactly V0 or genuine timeout from the frozen MP-004 fixture."""
    fixture_bytes = fixture_path.read_bytes()
    fixture = json.loads(fixture_bytes)
    if stage == "scope_a_v0":
        source = fixture["covered_billed"]
        return {
            "stage": stage,
            "fixture_sha256": hashlib.sha256(fixture_bytes).hexdigest(),
            "tenant_id": source["tenant_id"],
            "case_id": source["case_id"],
            "provider_binding": dict(source["provider_binding"]),
            "receipts": [dict(item) for item in source["receipts_v0"]],
            "invoice": dict(source["invoice"]),
            "as_known_at": source["v0_as_known_at"],
            "duplicate_event_id": source["duplicate_source_event_id"],
            "expected_facts": dict(source["expected_v0_facts"]),
            "period": dict(fixture["billing_period"]),
            "policy": dict(fixture["price_policy"]),
        }
    if stage == "scope_b_timeout":
        source = fixture["genuine_timeout"]
        return {
            "stage": stage,
            "fixture_sha256": hashlib.sha256(fixture_bytes).hexdigest(),
            "tenant_id": source["tenant_id"],
            "case_id": source["case_id"],
            "provider_binding": dict(source["provider_binding"]),
            "receipts": [dict(item) for item in source["receipts"]],
            "invoice": dict(source["invoice"]),
            "as_known_at": source["as_known_at"],
            "duplicate_event_id": None,
            "expected_facts": dict(source["expected_facts"]),
            "period": dict(fixture["billing_period"]),
            "policy": dict(fixture["price_policy"]),
        }
    raise ValueError(f"Unsupported MP-004 single-stage route {stage!r}")


def _insert_price_policy(
    *, dsn: str, tenant_id: str, policy: dict[str, Any], period: dict[str, Any]
) -> None:
    import psycopg

    with psycopg.connect(dsn) as db:
        db.execute(
            "INSERT INTO meterproof.price_policies(tenant_id,price_policy_version,currency,"
            "unit_price_usd,rounding_mode,effective_from) VALUES (%s,%s,%s,%s,%s,%s) "
            "ON CONFLICT DO NOTHING",
            (
                tenant_id,
                policy["price_policy_version"],
                policy["currency"],
                policy["unit_price_usd"],
                policy["rounding_mode"],
                policy.get("effective_from") or period["start"],
            ),
        )
        db.commit()


def _prepare_receipts_and_invoice(
    *,
    case_dir: Path,
    tenant_id: str,
    receipts: list[dict[str, Any]],
    invoice: dict[str, Any] | None,
    provider_binding: dict[str, str],
    dsn: str,
    period: dict[str, Any],
    price_policy: dict[str, Any],
    invocation_root: Path,
    effective_paths: Mapping[str, str | Path],
) -> list[str]:
    from tools.meterproof.p5_mp004_support import (
        build_ephemeral_clients,
        ingest_invoice_scope,
        make_api_app,
        post_and_drain,
    )

    case_dir.mkdir(parents=True, exist_ok=False)
    clients_file = case_dir / "api-clients.json"
    tokens = build_ephemeral_clients(clients_file, tenant_id, provider_binding)
    app = make_api_app(clients_file)
    from tools.meterproof.p7_bench_routes import (
        current_environment_write_paths,
        validate_invocation_paths,
    )

    validate_invocation_paths(
        allowed_root=invocation_root,
        paths={**effective_paths, **current_environment_write_paths(), "case_source": case_dir},
        allow_existing_owned=True,
    )
    _insert_price_policy(dsn=dsn, tenant_id=tenant_id, policy=price_policy, period=period)
    receipt_ids: list[str] = []
    for item in receipts:
        body = dict(item["body"])
        post_and_drain(app, tokens[item["token_role"]], body)
        receipt_ids.append(str(body["source_receipt_id"]))
    if invoice is not None:
        imported = ingest_invoice_scope(
            dsn=dsn, tenant_id=tenant_id, invoice_spec=invoice, work_dir=case_dir
        )
        receipt_ids.extend(str(row["source_receipt_id"]) for row in imported)
    return receipt_ids
