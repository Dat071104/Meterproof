"""F5/F6 inconsistent coverage and invoice input controls."""

import json
import logging
from pathlib import Path
from typing import Any

import pytest

from core.evidence.adapters.common import AdapterError, ExceptionCode
from core.evidence.adapters.invoice_csv import CSV_COLUMNS, import_invoice_csv
from core.evidence.adapters.openrouter_generation import (
    _reconcile_unknown_attempts,
    import_openrouter_generation_snapshot,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "p1_sandbox"


@pytest.mark.parametrize("invalid", [["attempt"], {"attempt": "id"}, "", None])
@pytest.mark.parametrize("side", ["app", "register"])
def test_f3_rejects_invalid_attempt_id_types_before_set_creation(
    invalid: object, side: str
) -> None:
    app: dict[str, Any] = {
        "observations": [
            {
                "source_receipt": {
                    "provider_attempt_id": "attempt-1",
                    "provider_generation_id": None,
                    "outcome": "APP_OBSERVED_UNKNOWN",
                }
            }
        ]
    }
    register: dict[str, Any] = {
        "unresolved_items": [
            {"provider_attempt_id": "attempt-1", "source_outcome": "UNKNOWN_PROVIDER_OUTCOME"}
        ]
    }
    if side == "app":
        app["observations"][0]["source_receipt"]["provider_attempt_id"] = invalid
    else:
        register["unresolved_items"][0]["provider_attempt_id"] = invalid

    with pytest.raises(AdapterError) as exc:
        _reconcile_unknown_attempts(app, register)
    assert exc.value.code == ExceptionCode.INVALID_SNAPSHOT


@pytest.mark.parametrize(
    "mutation", ["missing-one", "empty-register", "covered-mismatch", "extra-unknown"]
)
def test_f5_reconciles_unknowns_and_covered_ids(tmp_path: Path, mutation: str) -> None:
    unknown = json.loads((FIXTURES / "unknown_register.json").read_text())
    manifest = json.loads((FIXTURES / "coverage_manifest.json").read_text())
    if mutation == "missing-one":
        unknown["unresolved_items"].pop(0)
    elif mutation == "empty-register":
        unknown["unresolved_items"] = []
    elif mutation == "extra-unknown":
        extra = dict(unknown["unresolved_items"][0], provider_attempt_id="not-observed")
        unknown["unresolved_items"].append(extra)
    else:
        manifest["covered_generation_ids"].pop()
    u, m = tmp_path / "unknown.json", tmp_path / "manifest.json"
    u.write_text(json.dumps(unknown), encoding="utf-8")
    m.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(AdapterError) as exc:
        import_openrouter_generation_snapshot(
            FIXTURES / "provider_evidence_snapshot.json",
            app_observations_path=FIXTURES / "p1.1_app_observations.json",
            coverage_manifest_path=m,
            unknown_register_path=u,
            coverage_path=tmp_path / "coverage.json",
        )
    assert exc.value.code == ExceptionCode.INVALID_SNAPSHOT
    assert not (tmp_path / "coverage.json").exists()


def csv_bytes(*, marker: str = "line", timestamp: str = "2026-11-01T00:00:00Z") -> bytes:
    return (
        ",".join(CSV_COLUMNS)
        + "\n"
        + f"{marker},segment,period,{marker},0.05,{timestamp},2026-11-01T00:00:01Z\n"
    ).encode()


@pytest.mark.parametrize(
    ("payload", "expected", "code"),
    [
        (b"\xef\xbb\xbf" + csv_bytes(), ("segment",), ExceptionCode.INVALID_CSV_ENCODING),
        (b"\xff", ("segment",), ExceptionCode.INVALID_CSV_ENCODING),
        (b"bad,header\n", ("segment",), ExceptionCode.INVALID_CSV_HEADER),
        (csv_bytes() + b"bad,row\n", ("segment",), ExceptionCode.INVALID_CSV_ROW),
        (csv_bytes(timestamp="not-a-timestamp"), ("segment",), ExceptionCode.INVALID_TIMESTAMP),
        (csv_bytes(), (), ExceptionCode.INVALID_CSV_ROW),
    ],
)
def test_f6_invoice_negatives(
    tmp_path: Path, payload: bytes, expected: tuple[str, ...], code: ExceptionCode
) -> None:
    source = tmp_path / "invoice.csv"
    source.write_bytes(payload)
    with pytest.raises(AdapterError) as exc:
        import_invoice_csv(
            source,
            tenant_id="test",
            expected_segments=expected,
            coverage_path=tmp_path / "coverage.json",
        )
    assert exc.value.code == code
    assert not (tmp_path / "coverage.json").exists()


def test_f6_invoice_log_excludes_planted_marker(tmp_path: Path, caplog: Any) -> None:
    source = tmp_path / "PLANTED_INVOICE_MARKER.csv"
    source.write_bytes(csv_bytes(marker="PLANTED_INVOICE_MARKER"))
    with caplog.at_level(logging.INFO, logger="core.evidence.adapters.invoice_csv"):
        import_invoice_csv(
            source,
            tenant_id="PLANTED_INVOICE_MARKER",
            expected_segments=("segment",),
            coverage_path=tmp_path / "coverage.json",
        )
    assert caplog.records
    assert "PLANTED_INVOICE_MARKER" not in caplog.text
