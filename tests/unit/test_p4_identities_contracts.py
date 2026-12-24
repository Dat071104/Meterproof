"""Offline contract tests for P4.2 CDC transport envelope, strict v1 receipt rejection, and offset vectors."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
ENVELOPE_SCHEMA_PATH = (
    ROOT / "pipelines" / "flink_java" / "contracts" / "cdc_transport_envelope.v1.schema.json"
)
OFFSET_SCHEMA_PATH = (
    ROOT / "pipelines" / "flink_java" / "contracts" / "offset_vector.v1.schema.json"
)


def _sample_envelope(*, payload_overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    from services.ingestion_api.contracts import canonical_payload_sha256

    payload: dict[str, Any] = {
        "schema_version": "1",
        "source_receipt_id": "rcpt-1",
        "source_event_id": "evt-1",
        "origin": "SYNTHETIC",
        "source_kind": "APP",
        "tenant_id": "t-1",
        "logical_request_id": "req-1",
        "provider_attempt_id": "att-1",
        "provider_generation_id": None,
        "occurred_at": "2026-11-10T00:00:00Z",
        "first_observed_at": "2026-11-10T00:00:01Z",
        "outcome": "APP_OBSERVED_SUCCESS",
        "redaction_status": "SANITIZED",
    }
    if payload_overrides:
        payload.update(payload_overrides)
    return {
        "envelope_schema": "meterproof.cdc.transport.v1",
        "source_identity": {
            "tenant_id": "t-1",
            "source_kind": "APP",
            "source_event_id": "evt-1",
            "event_type": "source.received",
            "payload_sha256": canonical_payload_sha256(payload),
            "invoice_import_id": None,
        },
        "debezium": {
            "op": "c",
            "snapshot": "false",
            "lsn": 1000,
            "lsn_provenance": "source.lsn",
            "tx_id": 42,
            "tx_id_provenance": "source.txId",
            "ts_ms": 1796270000000,
        },
        "payload": payload,
    }


def test_p4_contract_schemas_exist_and_reject_bad_receipts() -> None:
    import jsonschema  # type: ignore[import-untyped]

    from tools.meterproof.p4_identities import (
        EnvelopeValidationError,
        OffsetUnavailableError,
        validate_start_offsets_available,
        validate_transport_and_receipt,
    )

    assert ENVELOPE_SCHEMA_PATH.is_file()
    assert OFFSET_SCHEMA_PATH.is_file()
    envelope_schema = json.loads(ENVELOPE_SCHEMA_PATH.read_text(encoding="utf-8"))
    offset_schema = json.loads(OFFSET_SCHEMA_PATH.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(envelope_schema)
    jsonschema.Draft202012Validator.check_schema(offset_schema)

    # Valid transport envelope with an extra extensible transport-envelope field succeeds and audits it.
    extensible = _sample_envelope()
    extensible["transport_debug_trace"] = "trace-1"
    validated = validate_transport_and_receipt(extensible)
    assert validated["ignored_transport_fields"] == ["transport_debug_trace"]
    assert "transport_delivery_id" not in validated["payload"]

    # Strict v1 receipt rejections: unknown receipt field, unknown schema_version, missing required, invalid pair.
    for reason, overrides in (
        ("UNKNOWN_RECEIPT_FIELD", {"unexpected_receipt_field": "bad"}),
        ("UNKNOWN_SCHEMA_VERSION", {"schema_version": "2"}),
        ("INVALID_SOURCE_OUTCOME", {"outcome": "INVOICE_OBSERVED"}),
        ("TRANSPORT_ID_IN_RECEIPT", {"transport_delivery_id": "t:0:1"}),
    ):
        bad = _sample_envelope(payload_overrides=overrides)
        with pytest.raises(EnvelopeValidationError) as exc_info:
            validate_transport_and_receipt(bad)
        assert exc_info.value.reason_code in {reason, "INVALID_SOURCE_RECEIPT"}

    missing = _sample_envelope()
    del missing["payload"]["logical_request_id"]
    with pytest.raises(EnvelopeValidationError):
        validate_transport_and_receipt(missing)

    # Start offset unavailability must fail closed with no earliest/latest fallback.
    with pytest.raises(OffsetUnavailableError):
        validate_start_offsets_available(
            required_starts=[{"topic": "t", "partition": 0, "offset": 2}],
            live_bounds={("t", 0): (5, 10)},
        )
