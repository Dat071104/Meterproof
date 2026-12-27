"""Fixture and structural contract tests for the Lite local audit report schema (L0.2)."""

from __future__ import annotations

import json

import pytest
from jsonschema import Draft202012Validator  # type: ignore[import-untyped]

from tests.contracts.lite_audit_report_helpers import (
    FIXTURES,
    load_json,
    schema,
    schema_errors,
    validator,
)

WORKED_EXAMPLE_FIXTURES = (
    "valid_verified_local_scope.json",
    "valid_undetermined_timeout.json",
    "valid_invoice_difference_plus_timeout.json",
    "valid_orphan_billed_record.json",
    "valid_verified_without_invoice.json",
    "valid_incomplete_partial_invoice.json",
    "valid_out_of_period_link_excluded.json",
    "valid_same_generation_duplicate.json",
    "valid_cross_mechanism_conflict.json",
    "valid_statusless_failure_then_success.json",
)

ALL_VALID_FIXTURES = (*WORKED_EXAMPLE_FIXTURES, "valid_mismatch.json")


def test_lite_report_schema_is_valid_draft_2020_12() -> None:
    Draft202012Validator.check_schema(schema())


@pytest.mark.parametrize("fixture_name", ALL_VALID_FIXTURES)
def test_valid_lite_report_fixtures_validate(fixture_name: str) -> None:
    instance = load_json(FIXTURES / fixture_name)
    validator().validate(instance)


def test_every_valid_fixture_is_covered_by_validation_list() -> None:
    on_disk = sorted(path.name for path in FIXTURES.glob("valid_*.json"))
    assert sorted(ALL_VALID_FIXTURES) == on_disk


def test_worked_example_fixtures_exist_and_use_synthetic_origin() -> None:
    for fixture_name in WORKED_EXAMPLE_FIXTURES:
        fixture = load_json(FIXTURES / fixture_name)
        assert fixture["origin"] == "SYNTHETIC"
        assert fixture["schema_version"] == "meterproof.lite_audit_report.v1"
        assert fixture["guarantee_tier"] == "LITE_LOCAL_EXPORT_ONLY"
        assert fixture["core_streaming_replay_executed"] is False


def test_worked_example_verdicts_and_exit_mapping() -> None:
    expected = {
        "valid_verified_local_scope.json": ("VERIFIED_LOCAL_SCOPE", 0),
        "valid_undetermined_timeout.json": ("UNDETERMINED", 3),
        "valid_invoice_difference_plus_timeout.json": ("UNDETERMINED", 3),
        "valid_orphan_billed_record.json": ("UNDETERMINED", 3),
        "valid_verified_without_invoice.json": ("VERIFIED_LOCAL_SCOPE", 0),
        "valid_incomplete_partial_invoice.json": ("INCOMPLETE", 3),
        "valid_out_of_period_link_excluded.json": ("VERIFIED_LOCAL_SCOPE", 0),
        "valid_same_generation_duplicate.json": ("VERIFIED_LOCAL_SCOPE", 0),
        "valid_cross_mechanism_conflict.json": ("UNDETERMINED", 3),
        "valid_statusless_failure_then_success.json": ("VERIFIED_LOCAL_SCOPE", 0),
        "valid_mismatch.json": ("MISMATCH", 2),
    }
    exit_by_verdict = {
        "VERIFIED_LOCAL_SCOPE": 0,
        "MISMATCH": 2,
        "INCOMPLETE": 3,
        "UNDETERMINED": 3,
    }
    for fixture_name, (verdict, exit_code) in expected.items():
        fixture = load_json(FIXTURES / fixture_name)
        assert fixture["business_verdict"] == verdict
        assert exit_by_verdict[verdict] == exit_code
        assert schema_errors(fixture) == []


def test_schema_enforces_lite_boundary_constants() -> None:
    doc = schema()
    properties = doc["properties"]
    assert properties["schema_version"]["const"] == "meterproof.lite_audit_report.v1"
    assert properties["guarantee_tier"]["const"] == "LITE_LOCAL_EXPORT_ONLY"
    assert properties["core_streaming_replay_executed"]["const"] is False
    assert doc["additionalProperties"] is False
    assert doc["$defs"]["fixed_point_usd_string"]["pattern"] == (
        "^(0|[1-9][0-9]{0,11})(\\.[0-9]{1,12})?$"
    )


def test_required_top_level_fields_match_frozen_contract() -> None:
    properties = schema()["properties"]
    for name in (
        "schema_version",
        "guarantee_tier",
        "core_streaming_replay_executed",
        "origin",
        "generator_version",
        "period",
        "policy_version",
        "coverage",
        "totals",
        "business_verdict",
        "findings",
        "inputs",
        "weakened_guarantees_notice",
    ):
        assert name in properties


def test_fixture_json_contains_no_file_paths_or_timestamps() -> None:
    for fixture_name in ALL_VALID_FIXTURES:
        raw = json.dumps(load_json(FIXTURES / fixture_name), sort_keys=True)
        assert "C:/" not in raw
        assert "C:\\\\" not in raw
        assert "generated_at" not in raw
        assert "timestamp" not in raw
