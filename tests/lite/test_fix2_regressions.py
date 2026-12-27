"""WAVE-11 FIX2 regression tests (M1, M2, M3)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from products.lite.adapters import (
    AuditError,
    parse_app_logs,
    parse_invoice,
    parse_policy,
    parse_provider_records,
)
from products.lite.engine import audit_files
from tests.lite.support import (
    INVOICE_HEADER,
    app_row,
    invoice_row,
    policy,
    provider_header,
    provider_row,
    write_csv,
    write_json,
    write_jsonl,
)


def _run(
    tmp_path: Path,
    *,
    apps: list[dict[str, Any]],
    providers: list[dict[str, Any]],
    invoices: list[dict[str, Any]] | None = None,
    backend: str = "duckdb",
) -> tuple[dict[str, Any], int]:
    app_path = write_jsonl(tmp_path, "app.jsonl", apps)
    provider_path = write_csv(tmp_path, "provider.csv", provider_header(), providers)
    policy_path = write_json(tmp_path, "policy.json", policy())
    invoice_path = None
    if invoices is not None:
        invoice_path = write_csv(tmp_path, "invoice.csv", INVOICE_HEADER, invoices)
    return audit_files(
        app_logs_path=app_path,
        provider_records_path=provider_path,
        policy_path=policy_path,
        invoice_path=invoice_path,
        origin="SYNTHETIC",
        store_backend=backend,
    )


def _findings(report: dict[str, Any], category: str) -> list[dict[str, Any]]:
    return [item for item in report["findings"] if item["category"] == category]


@pytest.mark.parametrize("hinted_present", [False, True])
def test_m1_contradiction_is_per_hint_not_per_attempt(tmp_path: Path, hinted_present: bool) -> None:
    apps = [
        app_row(
            source_receipt_id="r1",
            source_event_id="e1",
            provider_attempt_id="a1",
            provider_generation_id="g0",
        ),
        app_row(
            source_receipt_id="r2",
            source_event_id="e2",
            provider_attempt_id="a1",
            provider_generation_id="g1",
        ),
    ]
    providers = [
        provider_row(
            source_receipt_id="p1",
            provider_generation_id="g1",
            provider_attempt_id="a1",
        )
    ]
    if hinted_present:
        providers.append(
            provider_row(
                source_receipt_id="p0",
                provider_generation_id="g0",
                provider_attempt_id=None,
                provider_cost_usd="0.004",
            )
        )
    report, code = _run(
        tmp_path,
        apps=apps,
        providers=providers,
        invoices=[invoice_row()],
    )
    assert code == 3
    assert report["business_verdict"] == "UNDETERMINED"
    conflicts = _findings(report, "conflicting_link")
    expected_gens = {"g0", "g1"} if hinted_present else {"g1"}
    assert {item["source_ids"][0] for item in conflicts} == expected_gens
    assert "unlinked_attempt" in [item["category"] for item in report["findings"]]
    assert "multiple_generations" not in [item["category"] for item in report["findings"]]


def test_m1_all_hints_explicitly_linked_is_not_contradiction(tmp_path: Path) -> None:
    apps = [
        app_row(
            source_receipt_id="r1",
            source_event_id="e1",
            provider_attempt_id="a1",
            provider_generation_id="g0",
        ),
        app_row(
            source_receipt_id="r2",
            source_event_id="e2",
            provider_attempt_id="a1",
            provider_generation_id="g1",
        ),
    ]
    providers = [
        provider_row(
            source_receipt_id="p0",
            provider_generation_id="g0",
            provider_attempt_id="a1",
        ),
        provider_row(
            source_receipt_id="p1",
            provider_generation_id="g1",
            provider_attempt_id="a1",
        ),
    ]
    report, code = _run(
        tmp_path,
        apps=apps,
        providers=providers,
        invoices=[invoice_row()],
    )
    assert code == 3
    assert report["business_verdict"] == "UNDETERMINED"
    assert _findings(report, "multiple_generations")
    assert not _findings(report, "conflicting_link")


@pytest.mark.parametrize("partly_absent", [False, True])
def test_m2_agreeing_generation_records_emit_duplicate_ignored_even_when_conflicted(
    tmp_path: Path, partly_absent: bool
) -> None:
    apps = [
        app_row(source_receipt_id="r1", source_event_id="e1", provider_attempt_id="a0"),
        app_row(
            source_receipt_id="r2",
            source_event_id="e2",
            logical_request_id="req-2",
            provider_attempt_id="b0",
            provider_generation_id="g1",
        ),
    ]
    providers = [
        provider_row(
            source_receipt_id="p0",
            provider_generation_id="g1",
            provider_attempt_id="a0",
        ),
        provider_row(
            source_receipt_id="p1",
            provider_generation_id="g1",
            provider_attempt_id=None if partly_absent else "a0",
        ),
    ]
    report, code = _run(
        tmp_path,
        apps=apps,
        providers=providers,
        invoices=[invoice_row()],
    )
    assert code == 3
    assert report["business_verdict"] == "UNDETERMINED"
    assert _findings(report, "conflicting_link")
    duplicates = _findings(report, "duplicate_ignored")
    assert any(item["source_ids"] == ["g1", "p1"] for item in duplicates)
    unattributed = _findings(report, "unattributed_provider_spend")
    assert any(item["source_ids"] == ["g1", "p0", "p1"] for item in unattributed)


def test_m2_disagreeing_merge_does_not_emit_duplicate_ignored(tmp_path: Path) -> None:
    apps = [
        app_row(source_receipt_id="r1", source_event_id="e1", provider_attempt_id="a0"),
        app_row(
            source_receipt_id="r2",
            source_event_id="e2",
            logical_request_id="req-2",
            provider_attempt_id="b0",
        ),
    ]
    providers = [
        provider_row(
            source_receipt_id="p0",
            provider_generation_id="g1",
            provider_attempt_id="a0",
        ),
        provider_row(
            source_receipt_id="p1",
            provider_generation_id="g1",
            provider_attempt_id="b0",
        ),
    ]
    report, code = _run(
        tmp_path,
        apps=apps,
        providers=providers,
        invoices=[invoice_row()],
    )
    assert code == 3
    assert _findings(report, "conflicting_link")
    assert not _findings(report, "duplicate_ignored")

    with pytest.raises(AuditError, match="http_status"):
        parse_app_logs(write_jsonl(tmp_path, "app_str.jsonl", [app_row(http_status="200")]))

    csv_path = write_csv(
        tmp_path,
        "app.csv",
        [
            "schema_version",
            "source_receipt_id",
            "source_event_id",
            "logical_request_id",
            "occurred_at",
            "timezone",
            "outcome",
            "provider",
            "model",
            "provider_attempt_id",
            "provider_generation_id",
            "http_status",
            "latency_ms",
        ],
        [app_row(http_status="200", latency_ms="1234")],
    )
    parsed_csv, _ = parse_app_logs(csv_path)
    assert parsed_csv[0].http_status == 200
    assert parsed_csv[0].latency_ms == 1234


def test_m3_ambiguous_minus_zero_offset_rejected_everywhere(tmp_path: Path) -> None:
    policy_bad = policy(period_start="2026-12-01T00:00:00-00:00")
    with pytest.raises(AuditError, match="period_start"):
        parse_policy(write_json(tmp_path, "policy.json", policy_bad))

    policy_effective = policy(effective_from="2026-12-01T00:00:00-00:00")
    with pytest.raises(AuditError, match="effective_from"):
        parse_policy(write_json(tmp_path, "policy_eff.json", policy_effective))

    app_bad = write_jsonl(
        tmp_path,
        "app.jsonl",
        [app_row(occurred_at="2026-12-01T10:00:00-00:00")],
    )
    with pytest.raises(AuditError, match="occurred_at"):
        parse_app_logs(app_bad)

    provider_bad = write_csv(
        tmp_path,
        "provider.csv",
        provider_header(),
        [provider_row(observed_at="2026-12-01T10:00:05-00:00")],
    )
    with pytest.raises(AuditError, match="observed_at"):
        parse_provider_records(provider_bad)

    invoice_bad = write_csv(
        tmp_path,
        "invoice.csv",
        INVOICE_HEADER,
        [invoice_row(period_start="2026-12-01T00:00:00-00:00")],
    )
    with pytest.raises(AuditError, match="period_start"):
        parse_invoice(invoice_bad)

    invoice_end_bad = write_csv(
        tmp_path,
        "invoice_end.csv",
        INVOICE_HEADER,
        [invoice_row(period_end="2026-12-02T00:00:00-00:00")],
    )
    with pytest.raises(AuditError, match="period_end"):
        parse_invoice(invoice_end_bad)
