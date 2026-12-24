"""Exact input builders sourced from frozen P5 T02 and MP-004 fixtures."""

from __future__ import annotations

import copy
import hashlib
import json
import re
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


_MP004_IDENTITY_FIELDS = (
    "source_receipt_id",
    "source_event_id",
    "logical_request_id",
    "provider_attempt_id",
    "provider_generation_id",
    "provider_amount_evidence_id",
)


def namespace_mp004_stage(stage: dict[str, Any], *, tenant_id: str) -> dict[str, Any]:
    """Rename every MP-004 DB identity under one fresh tenant namespace (D-19).

    Mirrors the t02/manual convention: the caller mints a per-preparation
    ``tenant_id`` and every receipt/event/request/attempt/generation,
    invoice import/line/segment/reference, and the provider account ref is
    prefixed with ``tenant_id-``. ``expected_facts`` is renamed equally (as
    in frozen ``namespace_cases``) so it still equals the oracle rows built
    from the namespaced identities, while the scorer's
    ``normalize_fact_tokens`` strips the prefix back to canonical gold.
    The input stage is not mutated.
    """
    prefix = f"{tenant_id}-"
    identities: set[str] = set()
    for item in stage["receipts"]:
        for field in _MP004_IDENTITY_FIELDS:
            value = item["body"].get(field)
            if isinstance(value, str) and value:
                identities.add(value)
    invoice = stage["invoice"]
    identities.add(str(invoice["invoice_import_id"]))
    identities.update(str(segment) for segment in invoice["expected_segments"])
    for row in invoice["rows"]:
        identities.update(
            {str(row["invoice_line_id"]), str(row["segment_id"]), str(row["source_reference"])}
        )
    identities.add(str(stage["provider_binding"]["provider_account_ref"]))
    if stage.get("duplicate_event_id"):
        identities.add(str(stage["duplicate_event_id"]))
    pattern = re.compile("|".join(re.escape(s) for s in sorted(identities, key=len, reverse=True)))

    def rename(value: Any) -> Any:
        if isinstance(value, str):
            return pattern.sub(lambda match: prefix + match.group(), value)
        if isinstance(value, list):
            return [rename(item) for item in value]
        if isinstance(value, dict):
            return {key: rename(item) for key, item in value.items()}
        return value

    namespaced = copy.deepcopy(stage)
    namespaced["tenant_id"] = tenant_id
    for item in namespaced["receipts"]:
        body = item["body"]
        for field in _MP004_IDENTITY_FIELDS:
            value = body.get(field)
            if isinstance(value, str) and value:
                body[field] = prefix + value
        body["tenant_id"] = tenant_id
    namespaced["provider_binding"]["provider_account_ref"] = prefix + str(
        stage["provider_binding"]["provider_account_ref"]
    )
    ns_invoice = namespaced["invoice"]
    ns_invoice["invoice_import_id"] = prefix + str(invoice["invoice_import_id"])
    ns_invoice["expected_segments"] = [
        prefix + str(segment) for segment in invoice["expected_segments"]
    ]
    for row in ns_invoice["rows"]:
        row["invoice_line_id"] = prefix + str(row["invoice_line_id"])
        row["segment_id"] = prefix + str(row["segment_id"])
        row["source_reference"] = prefix + str(row["source_reference"])
    if namespaced.get("duplicate_event_id"):
        namespaced["duplicate_event_id"] = prefix + str(stage["duplicate_event_id"])
    namespaced["expected_facts"] = rename(stage["expected_facts"])
    return namespaced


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
