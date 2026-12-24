"""Offline unit controls for P5.4 MP-004 deterministic fixtures and R8 digest rules."""

from __future__ import annotations

import json
from pathlib import Path

from core.comparator import canonical_sha256
from services.ingestion_api.contracts import validate_source_receipt
from tools.meterproof.p5_mp004 import (
    FIXTURE_PATH,
    canonical_report_business_view,
    compare_clean_reproductions,
    load_fixture,
)


def test_mp004_fixture_receipts_validate_and_scopes_disjoint() -> None:
    fixture = load_fixture(FIXTURE_PATH)
    assert fixture["origin"] == "SYNTHETIC"
    sa = fixture["covered_billed"]
    sb = fixture["genuine_timeout"]
    assert sa["tenant_id"] != sb["tenant_id"]
    assert sa["case_id"] != sb["case_id"]

    sa_ids = {item["body"]["source_receipt_id"] for item in sa["receipts_v0"]}
    sa_ids.add(sa["late_correction"]["body"]["source_receipt_id"])
    sb_ids = {item["body"]["source_receipt_id"] for item in sb["receipts"]}
    assert sa_ids.isdisjoint(sb_ids)

    for item in [*sa["receipts_v0"], sa["late_correction"], *sb["receipts"]]:
        validate_source_receipt(item["body"])
        assert item["body"]["origin"] == "SYNTHETIC"

    # Attempt A dropped app response never uses stub's generation header as evidence.
    app_a = next(
        item["body"] for item in sa["receipts_v0"] if item["role"] == "attempt_a_dropped_response"
    )
    assert app_a["outcome"] == "UNKNOWN_PROVIDER_OUTCOME"
    assert app_a["provider_generation_id"] is None

    # Scope (b) genuine timeout has no generation ID and zero fake spend.
    app_timeout = next(
        item["body"] for item in sb["receipts"] if item["role"] == "timeout_unknown_outcome"
    )
    assert app_timeout["outcome"] == "UNKNOWN_PROVIDER_OUTCOME"
    assert app_timeout["provider_generation_id"] is None
    assert sb["expected_facts"]["known_provider_spend_usd"] == "0.000000000000"
    assert sb["expected_facts"]["unresolved_items"]


def test_mp004_report_business_view_excludes_only_declared_runtime_fields() -> None:
    base = {
        "schema_version": "1",
        "report_version_id": "rep-1",
        "tenant_id": "t1",
        "origin": "SYNTHETIC",
        "source_manifest_sha256": "a" * 64,
        "published_at": "2026-12-04T00:00:00Z",
        "billing_period_id": "2026-11-01_UTC",
        "business_verdict": "VERIFIED",
        "coverage_note": "Verified only for the declared sealed scope; SQL vs independent test oracle.",
        "source_refs": ["a" * 64],
        "read_only": True,
        "known_provider_spend_usd": "0.020000000000",
        "customer_charge_usd": "0.05",
        "invoice_amount_usd": "0.050000000000",
    }
    replay = {
        **base,
        "report_version_id": "rep-2",
        "source_manifest_sha256": "b" * 64,
        "published_at": "2026-12-04T01:00:00Z",
        "source_refs": ["b" * 64],
    }
    assert canonical_sha256(canonical_report_business_view(base)) == canonical_sha256(
        canonical_report_business_view(replay)
    )
    altered = {**replay, "known_provider_spend_usd": "0.021000000000"}
    assert canonical_sha256(canonical_report_business_view(base)) != canonical_sha256(
        canonical_report_business_view(altered)
    )


def test_mp004_reproduction_comparator_rejects_differing_facts() -> None:
    sample = {
        "scope_a_covered": {
            "v0": {
                "business_facts": {"billable_units": 1},
                "business_digest": "d1",
                "report_business_view": {"customer_charge_usd": "0.05"},
            },
            "mutant": {"affected_business_keys": ["k"], "diff_business_digest": "dm"},
            "v1": {
                "business_facts": {"billable_units": 1},
                "business_digest": "d2",
                "report_business_view": {"customer_charge_usd": "0.05"},
            },
        },
        "scope_b_timeout": {"business_facts": {"billable_units": 0}, "business_digest": "dt"},
    }
    assert compare_clean_reproductions(sample, json.loads(json.dumps(sample)))["equal"] is True
    changed = json.loads(json.dumps(sample))
    changed["scope_a_covered"]["v1"]["business_facts"]["billable_units"] = 2
    try:
        compare_clean_reproductions(sample, changed)
    except RuntimeError as exc:
        assert "v1_facts" in str(exc)
    else:
        raise AssertionError("expected business fact mismatch rejection")


def test_mp004_fixture_path_contains_no_tokens_or_secrets() -> None:
    text = Path(FIXTURE_PATH).read_text(encoding="utf-8")
    assert "sk-or-" not in text
    assert "Bearer " not in text
