from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any

import jsonschema  # type: ignore[import-untyped]
import pytest

from core.evidence.adapters.common import ExceptionCode
from core.evidence.adapters.openrouter_generation import (
    import_openrouter_generation_snapshot,
)

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "p1_sandbox"
SCHEMA = json.loads(
    (ROOT / "contracts" / "jsonschema" / "source_receipt.v1.schema.json").read_text(
        encoding="utf-8"
    )
)
VALIDATOR = jsonschema.validators.validator_for(SCHEMA)(
    SCHEMA, format_checker=jsonschema.FormatChecker()
)


def import_snapshot(
    tmp_path: Path,
    *,
    snapshot_path: Path | None = None,
    app_observations_path: Path | None = None,
    manifest_path: Path | None = None,
) -> Any:
    return import_openrouter_generation_snapshot(
        snapshot_path or FIXTURES / "provider_evidence_snapshot.json",
        app_observations_path=app_observations_path or FIXTURES / "p1.1_app_observations.json",
        coverage_manifest_path=manifest_path or FIXTURES / "coverage_manifest.json",
        unknown_register_path=FIXTURES / "unknown_register.json",
        coverage_path=tmp_path / "provider_coverage.json",
    )


def test_p1_generation_snapshot_maps_to_schema_valid_provider_receipts(
    tmp_path: Path,
) -> None:
    result = import_snapshot(tmp_path)

    assert len(result.receipts) == 9
    for receipt in result.receipts:
        VALIDATOR.validate(receipt)
        assert receipt["source_kind"] == "PROVIDER"
        assert receipt["origin"] == "SANDBOX"
        assert receipt["outcome"] == "PROVIDER_CONFIRMED_BILLED"
        assert receipt["known_provider_cost_usd"] == "0"
        assert receipt["provider_amount_evidence_id"] == receipt["source_receipt_id"]

    assert result.coverage["segments"]["expected"] == result.coverage["segments"]["received"]
    assert result.coverage["evidence_state"] == "UNDETERMINED"
    assert (
        sum(
            item["exception_code"] == ExceptionCode.UNKNOWN_PROVIDER_OUTCOME.value
            for item in result.coverage["exclusions"]
        )
        == 3
    )
    assert any(
        item["exception_code"] == ExceptionCode.PROVIDER_METADATA_NOT_FOUND.value
        for item in result.coverage["exclusions"]
    )
    app_path = FIXTURES / "p1.1_app_observations.json"
    assert result.coverage["supporting_file_sha256"]["app_observations"] == (
        hashlib.sha256(app_path.read_bytes()).hexdigest()
    )
    assert json.loads((tmp_path / "provider_coverage.json").read_text()) == result.coverage


def test_known_missing_generation_segment_is_incomplete(tmp_path: Path) -> None:
    snapshot = json.loads(
        (FIXTURES / "provider_evidence_snapshot.json").read_text(encoding="utf-8")
    )
    manifest = json.loads((FIXTURES / "coverage_manifest.json").read_text())
    missing_id = manifest["covered_generation_ids"].pop()
    snapshot["records"] = [
        record for record in snapshot["records"] if record["provider_generation_id"] != missing_id
    ]
    manifest["covered_observations"]["provider_metadata_records"] = len(snapshot["records"])
    snapshot_path = tmp_path / "provider-snapshot-with-missing-generation.json"
    snapshot_path.write_text(json.dumps(snapshot), encoding="utf-8")
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    result = import_snapshot(
        tmp_path,
        snapshot_path=snapshot_path,
        manifest_path=manifest_path,
    )

    assert result.coverage["evidence_state"] == "INCOMPLETE"
    assert result.coverage["segments"]["missing"] == [missing_id]
    assert manifest["covered_observations"]["linked_p1_1_generation_ids"] == 9
    missing_exclusions = [
        item
        for item in result.coverage["exclusions"]
        if item["exception_code"] == ExceptionCode.MISSING_EXPECTED_SEGMENT.value
    ]
    assert len(missing_exclusions) == 1
    assert missing_exclusions[0]["segment_id"] == missing_id
    l5_exclusion = next(
        item
        for item in result.coverage["exclusions"]
        if item["exception_code"] == ExceptionCode.PROVIDER_METADATA_NOT_FOUND.value
    )
    assert l5_exclusion["provider_generation_id"] == "gen-0000000000-meterproof-l5-20261121"


def test_occurred_at_uses_provider_time_independently_of_app_anchor(tmp_path: Path) -> None:
    app_observations = json.loads(
        (FIXTURES / "p1.1_app_observations.json").read_text(encoding="utf-8")
    )
    snapshot = json.loads(
        (FIXTURES / "provider_evidence_snapshot.json").read_text(encoding="utf-8")
    )
    provider_record = snapshot["records"][0]
    generation_id = provider_record["provider_generation_id"]
    app_receipt = next(
        observation["source_receipt"]
        for observation in app_observations["observations"]
        if observation["source_receipt"]["provider_generation_id"] == generation_id
    )
    provider_created_at = provider_record["metadata"]["created_at"]
    assert app_receipt["occurred_at"] != provider_created_at

    result = import_snapshot(tmp_path)
    receipt = next(
        item for item in result.receipts if item["provider_generation_id"] == generation_id
    )

    from datetime import datetime

    assert datetime.fromisoformat(receipt["occurred_at"]) == datetime.fromisoformat(
        provider_created_at
    )
    assert receipt["occurred_at"] != app_receipt["occurred_at"]


def test_json_float_is_parsed_as_decimal_and_preserves_precision(
    tmp_path: Path,
) -> None:
    snapshot = json.loads(
        (FIXTURES / "provider_evidence_snapshot.json").read_text(encoding="utf-8")
    )
    record = snapshot["records"][0]
    record["metadata"]["total_cost"] = "numeric-cost-placeholder"
    record["known_provider_cost_usd"] = "0.012300"
    record["source_receipt"]["known_provider_cost_usd"] = "0.012300"
    serialized = json.dumps(snapshot)
    serialized = serialized.replace(
        '"total_cost": "numeric-cost-placeholder"',
        '"total_cost": 0.012300',
        1,
    )
    snapshot_path = tmp_path / "numeric-cost-snapshot.json"
    snapshot_path.write_text(serialized, encoding="utf-8")

    result = import_snapshot(tmp_path, snapshot_path=snapshot_path)

    assert result.receipts[0]["known_provider_cost_usd"] == "0.012300"


def test_planted_sensitive_markers_never_reach_logs_or_provider_receipts(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    snapshot = json.loads(
        (FIXTURES / "provider_evidence_snapshot.json").read_text(encoding="utf-8")
    )
    markers = {
        "prompt": "PLANTED_PROMPT_MARKER",
        "completion": "PLANTED_COMPLETION_MARKER",
        "tokens_prompt": "PLANTED_TOKEN_MARKER",
        "tokens_completion": "PLANTED_TOKEN_MARKER",
        "api_key": "PLANTED_KEY_MARKER",
    }
    snapshot["records"][0]["metadata"].update(markers)
    snapshot["records"][0]["api_key"] = markers["api_key"]
    snapshot_path = tmp_path / "planted-markers.json"
    snapshot_path.write_text(json.dumps(snapshot), encoding="utf-8")

    caplog.set_level(logging.INFO)
    result = import_snapshot(tmp_path, snapshot_path=snapshot_path)
    captured = caplog.text + json.dumps(result.receipts)

    for marker in set(markers.values()):
        assert marker not in captured
    assert hashlib.sha256(snapshot_path.read_bytes()).hexdigest() == result.coverage["file_sha256"]
