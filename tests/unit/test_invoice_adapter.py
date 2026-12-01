from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import jsonschema  # type: ignore[import-untyped]
import pytest

from core.evidence.adapters.common import AdapterError, ExceptionCode
from core.evidence.adapters.invoice_csv import import_invoice_csv

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "p2_invoice"
SCHEMA = json.loads(
    (ROOT / "contracts" / "jsonschema" / "source_receipt.v1.schema.json").read_text(
        encoding="utf-8"
    )
)
VALIDATOR = jsonschema.validators.validator_for(SCHEMA)(
    SCHEMA, format_checker=jsonschema.FormatChecker()
)


def import_csv(
    tmp_path: Path,
    csv_path: Path,
    *,
    expected_segments: tuple[str, ...] = ("invoice-2026-11",),
) -> Any:
    return import_invoice_csv(
        csv_path,
        tenant_id="meterproof-synthetic",
        expected_segments=expected_segments,
        coverage_path=tmp_path / "invoice_coverage.json",
    )


def test_synthetic_f3_invoice_csv_maps_exact_rows_and_coverage(tmp_path: Path) -> None:
    csv_path = FIXTURES / "f3_duplicate_delivery.csv"
    result = import_csv(tmp_path, csv_path)

    assert len(result.receipts) == 2
    first, duplicate = result.receipts
    for receipt in result.receipts:
        VALIDATOR.validate(receipt)
        assert receipt["source_kind"] == "INVOICE"
        assert receipt["origin"] == "SYNTHETIC"
        assert receipt["outcome"] == "INVOICE_OBSERVED"
        assert receipt["invoice_amount_usd"] == "0.05"
        assert "provider_generation_id" not in receipt
    assert first["source_event_id"] == "invoice-event-line-dup"
    assert first["source_receipt_id"] == duplicate["source_receipt_id"]
    assert result.coverage["evidence_state"] == "COMPLETE"
    assert result.coverage["segments"]["expected"] == ["invoice-2026-11"]
    assert result.coverage["segments"]["received"] == ["invoice-2026-11"]
    assert result.coverage["source_timestamps"][0]["occurred_at"] == ("2026-11-30T14:00:00Z")
    assert result.coverage["file_sha256"] == hashlib.sha256(csv_path.read_bytes()).hexdigest()
    assert json.loads((tmp_path / "invoice_coverage.json").read_text()) == result.coverage


def test_known_missing_invoice_segment_is_incomplete(tmp_path: Path) -> None:
    result = import_csv(
        tmp_path,
        FIXTURES / "f3_duplicate_delivery.csv",
        expected_segments=("invoice-2026-11", "invoice-2026-12"),
    )

    assert result.coverage["evidence_state"] == "INCOMPLETE"
    assert result.coverage["segments"]["missing"] == ["invoice-2026-12"]
    assert result.coverage["exclusions"] == [
        {
            "segment_id": "invoice-2026-12",
            "exception_code": ExceptionCode.MISSING_EXPECTED_SEGMENT.value,
            "reason": "Expected source segment was not received.",
        }
    ]


def test_invoice_decimal_spelling_and_late_source_timestamps_are_preserved(
    tmp_path: Path,
) -> None:
    result = import_csv(tmp_path, FIXTURES / "f3_late_line.csv")

    assert result.receipts[0]["invoice_amount_usd"] == "0.05"
    assert result.receipts[1]["invoice_amount_usd"] == "0.02"
    assert result.receipts[1]["first_observed_at"] == "2026-12-03T00:00:00Z"
    late_timestamp = next(
        timestamp
        for timestamp in result.coverage["source_timestamps"]
        if timestamp["source_event_id"] == "invoice-event-line-late"
    )
    assert late_timestamp["first_observed_at"] == "2026-12-03T00:00:00Z"
    assert all(receipt["origin"] == "SYNTHETIC" for receipt in result.receipts)


def test_invoice_decimal_trailing_zero_is_retained(tmp_path: Path) -> None:
    csv_path = tmp_path / "trailing-zero.csv"
    content = (FIXTURES / "f3_wrong_invoice_amount.csv").read_text(encoding="utf-8")
    csv_path.write_text(content.replace(",0.04,", ",0.0400,"), encoding="utf-8")

    result = import_csv(tmp_path, csv_path)

    assert result.receipts[0]["invoice_amount_usd"] == "0.0400"


def test_invalid_invoice_decimal_raises_enumerated_code(tmp_path: Path) -> None:
    csv_path = tmp_path / "invalid.csv"
    content = (FIXTURES / "f3_wrong_invoice_amount.csv").read_text(encoding="utf-8")
    csv_path.write_text(content.replace(",0.04,", ",1e-3,"), encoding="utf-8")

    with pytest.raises(AdapterError) as caught:
        import_csv(tmp_path, csv_path)

    assert caught.value.code is ExceptionCode.INVALID_DECIMAL


def test_coverage_output_cannot_overwrite_invoice_input(tmp_path: Path) -> None:
    csv_path = FIXTURES / "f3_duplicate_delivery.csv"
    original = csv_path.read_bytes()

    with pytest.raises(AdapterError) as caught:
        import_invoice_csv(
            csv_path,
            tenant_id="meterproof-synthetic",
            expected_segments=("invoice-2026-11",),
            coverage_path=csv_path,
        )

    assert caught.value.code is ExceptionCode.COVERAGE_WRITE_FAILED
    assert csv_path.read_bytes() == original
