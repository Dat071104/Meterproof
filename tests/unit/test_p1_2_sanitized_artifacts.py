from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import jsonschema  # type: ignore[import-untyped]

ROOT = Path(__file__).resolve().parents[2]
FIXTURE_DIR = ROOT / "tests" / "fixtures" / "p1_sandbox"
MANIFEST = FIXTURE_DIR / "MANIFEST.sha256"
SCHEMA_PATH = ROOT / "contracts" / "jsonschema" / "source_receipt.v1.schema.json"
FORBIDDEN_METADATA_FIELDS = {
    "app_id",
    "external_user",
    "http_referer",
    "provider_responses",
    "request_id",
    "session_id",
    "usage",
    "user_agent",
    "workspace_id",
}


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(value, dict)
    return value


def test_p1_2_provider_artifacts_are_sanitized_and_schema_valid() -> None:
    snapshot = read_json(FIXTURE_DIR / "provider_evidence_snapshot.json")
    coverage = read_json(FIXTURE_DIR / "coverage_manifest.json")
    unknowns = read_json(FIXTURE_DIR / "unknown_register.json")
    schema = read_json(SCHEMA_PATH)
    validator_type = jsonschema.validators.validator_for(schema)
    validator = validator_type(schema, format_checker=jsonschema.FormatChecker())

    assert snapshot["origin"] == coverage["origin"] == unknowns["origin"] == "SANDBOX"
    assert (
        snapshot["redaction_status"]
        == coverage["redaction_status"]
        == unknowns["redaction_status"]
        == "SANITIZED"
    )
    assert snapshot["documentation_url"].startswith("https://openrouter.ai/docs/")
    assert snapshot["documentation_read_date"] == "2026-11-21"
    assert len(snapshot["records"]) == 9
    assert len(snapshot["looked_up_generation_ids"]) == 10
    assert all(record["known_provider_cost_usd"] == "0" for record in snapshot["records"])

    for record in snapshot["records"]:
        validator.validate(record["source_receipt"])
        assert record["source_receipt"]["source_kind"] == "PROVIDER"
        assert (
            record["source_receipt"]["provider_generation_id"] == record["provider_generation_id"]
        )
        assert record["source_receipt"]["provider_attempt_id"] == record["provider_attempt_id"]
        assert FORBIDDEN_METADATA_FIELDS.isdisjoint(record["metadata"])

    unresolved = unknowns["unresolved_items"]
    assert len(unresolved) == 4
    assert sum(item["case_id"] == "L3" for item in unresolved) == 3
    assert sum(item["case_id"] == "L5" for item in unresolved) == 1
    assert all(item["resolution"] == "UNDETERMINED" for item in unresolved)
    assert all(item["known_provider_cost_usd"] is None for item in unresolved)
    assert coverage["not_covered"]
    assert coverage["billing_period_id"] == "2026-11-01_UTC"

    manifest_entries = {
        parts[1]: parts[0]
        for line in MANIFEST.read_text(encoding="utf-8").splitlines()
        if len(parts := line.split("  ", maxsplit=1)) == 2
    }
    for name in (
        "p1.1_app_observations.json",
        "provider_evidence_snapshot.json",
        "coverage_manifest.json",
        "unknown_register.json",
    ):
        actual_hash = hashlib.sha256((FIXTURE_DIR / name).read_bytes()).hexdigest()
        assert manifest_entries[name] == actual_hash
