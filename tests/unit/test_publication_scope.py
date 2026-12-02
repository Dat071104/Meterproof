"""Invoice admission uses the requested case regardless of row order."""

from typing import Any

import pytest

from core.publication.verification import invoice_matches


@pytest.mark.parametrize("reverse", [False, True])
def test_invoice_gate_selects_scope(reverse):
    rows = [
        {
            "case_id": "balanced",
            "origin": "SYNTHETIC",
            "facts": {"invoice_delta": "0.000000000000"},
        },
        {
            "case_id": "unbalanced",
            "origin": "SYNTHETIC",
            "facts": {"invoice_delta": "-0.010000000000"},
        },
    ]
    if reverse:
        rows.reverse()
    assert not invoice_matches(rows, "unbalanced", "SYNTHETIC")
    assert invoice_matches(rows, "balanced", "SYNTHETIC")
    in_scope_null = [
        {
            "case_id": "null-in-scope",
            "origin": "SYNTHETIC",
            "facts": {
                "invoice_amount_usd": None,
                "invoice_delta": None,
                "counted_invoice_source_event_ids": [],
            },
        }
    ]
    assert not invoice_matches(in_scope_null, "null-in-scope", "SYNTHETIC")
    assert not invoice_matches(
        [{"case_id": "null-flag", "origin": "SYNTHETIC", "facts": {"invoice_delta": None}}],
        "null-flag",
        "SYNTHETIC",
        invoice_in_scope=True,
    )
    with pytest.raises(ValueError):
        invoice_matches(rows, "missing", "SYNTHETIC")


@pytest.mark.parametrize(
    "missing", ["source", "provider", "invoice", "unresolved", "exclusions", "correction"]
)
def test_coverage_denies_missing_or_unresolved_scope(missing):
    from core.publication.coverage import evaluate_coverage

    snapshot: dict[str, Any] = {
        "source_manifest": {
            "tenant_id": "synthetic",
            "manifest_sha256": "a" * 64,
            "origin": "SYNTHETIC",
            "candidate_receipt_ids": {"case": ["r"]},
            "receipt_ids": ["r"],
            "source_exclusions": [],
            "external_provider_scope": {
                "missing_generation_ids": [],
                "unknown_attempt_ids": [],
                "unlinked_provider_generation_ids": [],
            },
            "invoice_scope": {
                "import_ids": ["i"],
                "period_import_ids": ["i"],
                "export_sha256_by_import_id": {"i": "hash"},
                "event_ids_by_import_id": {"i": ["event"]},
            },
            "correction_window_policy": "first-observed-at-as-known-at-cut-v1",
        },
        "tables": {
            "source_receipts": [{"source_receipt_id": "r"}],
            "outbox_events": [
                {
                    "invoice_import_id": "i",
                    "source_event_id": "event",
                    "payload": {"source_receipt_id": "r"},
                }
            ],
            "invoice_imports": [{"invoice_import_id": "i", "export_sha256": "hash"}],
        },
    }
    rows: list[dict[str, Any]] = [
        {
            "case_id": "case",
            "origin": "SYNTHETIC",
            "facts": {
                "known_provider_spend_usd": "0.01",
                "customer_charge_usd": "0.05",
                "unresolved_items": [],
                "source_exclusions": [],
            },
        }
    ]
    evidence = {
        "schema": "meterproof.source-coverage.v1",
        "source_kind": "INVOICE",
        "origin": "SYNTHETIC",
        "file_sha256": "hash",
        "source_timestamps": [{"source_event_id": "event"}],
        "evidence_state": "COMPLETE",
        "segments": {"expected": ["segment"], "received": ["segment"], "missing": []},
        "exclusions": [],
    }
    snapshot["source_manifest"]["invoice_scope"]["coverage_by_import_id"] = {"i": evidence}
    snapshot["tables"]["invoice_imports"][0]["coverage_evidence"] = evidence
    assert evaluate_coverage(snapshot, rows, "case")["passed"]
    if missing == "source":
        snapshot["tables"]["source_receipts"] = []
    elif missing == "provider":
        del snapshot["source_manifest"]["external_provider_scope"]["unknown_attempt_ids"]
    elif missing == "invoice":
        snapshot["tables"]["invoice_imports"] = []
    elif missing == "unresolved":
        rows[0]["facts"]["unresolved_items"] = ["UNKNOWN_PROVIDER_OUTCOME"]
    elif missing == "exclusions":
        snapshot["source_manifest"]["source_exclusions"] = ["known missing segment"]
    else:
        snapshot["source_manifest"]["correction_window_policy"] = "unknown"
    assert not evaluate_coverage(snapshot, rows, "case")["passed"]


def test_coverage_denies_undeclared_period_invoice_import():
    from core.publication.coverage import evaluate_coverage

    evidence = {
        "schema": "meterproof.source-coverage.v1",
        "source_kind": "INVOICE",
        "origin": "SYNTHETIC",
        "file_sha256": "hash",
        "source_timestamps": [{"source_event_id": "event"}],
        "evidence_state": "COMPLETE",
        "segments": {"expected": ["segment"], "received": ["segment"], "missing": []},
        "exclusions": [],
    }
    snapshot: dict[str, Any] = {
        "source_manifest": {
            "tenant_id": "synthetic",
            "manifest_sha256": "a" * 64,
            "origin": "SYNTHETIC",
            "candidate_receipt_ids": {"case": ["r"]},
            "receipt_ids": ["r"],
            "source_exclusions": [],
            "external_provider_scope": {
                "missing_generation_ids": [],
                "unknown_attempt_ids": [],
                "unlinked_provider_generation_ids": [],
            },
            "invoice_scope": {
                "import_ids": ["i"],
                "period_import_ids": ["i", "i2"],
                "export_sha256_by_import_id": {"i": "hash"},
                "event_ids_by_import_id": {"i": ["event"]},
                "coverage_by_import_id": {"i": evidence},
            },
            "correction_window_policy": "first-observed-at-as-known-at-cut-v1",
        },
        "tables": {
            "source_receipts": [{"source_receipt_id": "r"}],
            "outbox_events": [
                {
                    "invoice_import_id": "i",
                    "source_event_id": "event",
                    "payload": {"source_receipt_id": "r"},
                }
            ],
            "invoice_imports": [
                {
                    "invoice_import_id": "i",
                    "export_sha256": "hash",
                    "coverage_evidence": evidence,
                }
            ],
        },
    }
    rows = [
        {
            "case_id": "case",
            "origin": "SYNTHETIC",
            "facts": {
                "known_provider_spend_usd": "0.01",
                "customer_charge_usd": "0.05",
                "unresolved_items": [],
                "source_exclusions": [],
            },
        }
    ]
    result = evaluate_coverage(snapshot, rows, "case")
    assert not result["passed"]
    assert "UNDECLARED_INVOICE_IMPORT" in result["unresolved_items"]
