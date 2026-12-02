from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import jsonschema  # type: ignore[import-untyped]
import pytest

from services.spike_app.provider_evidence import (
    build_provider_evidence,
    generation_evidence_id,
    unknown_lookup_record,
    unknown_timeout_record,
)

ROOT = Path(__file__).resolve().parents[2]
SOURCE_RECEIPT_SCHEMA = json.loads(
    (ROOT / "contracts" / "jsonschema" / "source_receipt.v1.schema.json").read_text(
        encoding="utf-8"
    )
)
VALIDATOR = jsonschema.validators.validator_for(SOURCE_RECEIPT_SCHEMA)(
    SOURCE_RECEIPT_SCHEMA,
    format_checker=jsonschema.FormatChecker(),
)


def build_record(metadata: dict[str, object]) -> dict[str, Any]:
    return build_provider_evidence(
        metadata,
        generation_id="gen-1795242639-testGeneration01",
        logical_request_id="logical-1",
        provider_attempt_id="attempt-1",
        occurred_at_fallback="2026-11-21T07:00:00Z",
        observed_at="2026-11-21T07:00:01Z",
        app_model="provider/model:free",
    )


def test_numeric_generation_total_cost_creates_valid_billed_receipt() -> None:
    record = build_record(
        {
            "id": "gen-1795242639-testGeneration01",
            "model": "provider/model:free",
            "provider_name": "Provider",
            "tokens_prompt": 23,
            "tokens_completion": 16,
            "native_tokens_prompt": 23,
            "native_tokens_completion": 16,
            "total_cost": Decimal("0.0000"),
            "finish_reason": "stop",
            "cancelled": False,
            "latency": Decimal("1.25"),
            "generation_time": Decimal("0.75"),
            "created_at": "2026-11-21T06:30:59.700000+00:00",
        }
    )

    receipt = record["source_receipt"]
    assert isinstance(receipt, dict)
    VALIDATOR.validate(receipt)
    assert receipt["outcome"] == "PROVIDER_CONFIRMED_BILLED"
    assert receipt["known_provider_cost_usd"] == "0.0000"
    assert receipt["provider_amount_evidence_id"] == generation_evidence_id(
        "gen-1795242639-testGeneration01"
    )
    assert record["metadata"]["created_at_source"] == "generation_metadata.created_at"


def test_absent_total_cost_is_not_billed_and_has_no_amount_evidence() -> None:
    record = build_record({"model": "provider/model:free", "created_at": "2026-11-21T06:30:59Z"})

    receipt = record["source_receipt"]
    assert isinstance(receipt, dict)
    VALIDATOR.validate(receipt)
    assert receipt["outcome"] == "PROVIDER_CONFIRMED_NOT_BILLED"
    assert receipt["known_provider_cost_usd"] is None
    assert receipt["provider_amount_evidence_id"] is None
    assert record["not_billed_signal"] == "total_cost_absent"


@pytest.mark.parametrize(
    ("invalid_cost", "error_type"),
    [
        (None, TypeError),
        ("0", TypeError),
        (True, TypeError),
        (0.01, TypeError),
        (Decimal("NaN"), ValueError),
        (Decimal("-0.01"), ValueError),
    ],
)
def test_present_non_json_numeric_total_cost_is_rejected(
    invalid_cost: object, error_type: type[Exception]
) -> None:
    with pytest.raises(error_type, match="total_cost"):
        build_record({"total_cost": invalid_cost})


def test_n_p1_c_w3_d6_never_uses_aggregate_usage_for_attempt_cost() -> None:
    record = build_record(
        {"total_cost": Decimal(0), "usage": Decimal("9.99"), "created_at": "2026-11-21T06:30:59Z"}
    )

    receipt = record["source_receipt"]
    assert isinstance(receipt, dict)
    VALIDATOR.validate(receipt)
    assert receipt["known_provider_cost_usd"] == "0"
    assert "usage" not in record["metadata"]
    assert "external_user" not in record["metadata"]
    assert "user_agent" not in record["metadata"]


def test_timeout_unknown_remains_undetermined_and_never_zero() -> None:
    unknown = unknown_timeout_record(
        {
            "outcome": "UNKNOWN_PROVIDER_OUTCOME",
            "source_receipt": {
                "logical_request_id": "logical-timeout",
                "provider_attempt_id": "attempt-timeout",
                "provider_generation_id": None,
            },
        }
    )

    assert unknown["resolution"] == "UNDETERMINED"
    assert unknown["known_provider_cost_usd"] is None
    assert unknown["reason_code"] == "timeout_without_documented_generation_id"


def test_l5_not_found_is_unlinked_and_not_assigned_zero_cost() -> None:
    unknown = unknown_lookup_record(
        case_id="L5",
        generation_id="gen-0000000000-meterproof-l5-20261121",
        logical_request_id=None,
        provider_attempt_id=None,
        reason_code="metadata_not_found_after_four_tries",
    )

    assert unknown["resolution"] == "UNDETERMINED"
    assert unknown["known_provider_cost_usd"] is None
    assert unknown["logical_request_id"] is None
    assert unknown["provider_attempt_id"] is None
