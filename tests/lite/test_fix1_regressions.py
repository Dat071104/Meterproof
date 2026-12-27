"""WAVE-11 FIX1 regression tests (K1, K2, K3, K4, K7)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from products.lite.adapters import AuditError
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
    write_text,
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


def _categories(report: dict[str, Any]) -> list[str]:
    return [item["category"] for item in report["findings"]]


def _findings(report: dict[str, Any], category: str) -> list[dict[str, Any]]:
    return [item for item in report["findings"] if item["category"] == category]


def test_k1_hint_absent_from_provider_is_contradiction(tmp_path: Path) -> None:
    report, code = _run(
        tmp_path,
        apps=[app_row(provider_attempt_id="a1", provider_generation_id="gen-X")],
        providers=[
            provider_row(
                source_receipt_id="p-1",
                provider_generation_id="gen-1",
                provider_attempt_id="a1",
            )
        ],
        invoices=[invoice_row()],
    )
    assert code == 3
    assert report["business_verdict"] == "UNDETERMINED"
    assert "conflicting_link" in _categories(report)
    assert "unattributed_provider_spend" in _categories(report)
    assert "unlinked_attempt" in _categories(report)
    conflict = _findings(report, "conflicting_link")[0]
    assert conflict["source_ids"] == ["gen-1", "p-1"]
    assert report["totals"]["unattributed_provider_spend"] == "0.012000000000"


def test_k1_hint_present_contradicts_explicit_link_and_conflicts_both(
    tmp_path: Path,
) -> None:
    report, code = _run(
        tmp_path,
        apps=[app_row(provider_attempt_id="a1", provider_generation_id="gen-2")],
        providers=[
            provider_row(
                source_receipt_id="p-1",
                provider_generation_id="gen-1",
                provider_attempt_id="a1",
            ),
            provider_row(
                source_receipt_id="p-2",
                provider_generation_id="gen-2",
                provider_attempt_id=None,
                provider_cost_usd="0.004",
            ),
        ],
        invoices=[invoice_row()],
    )
    assert code == 3
    assert report["business_verdict"] == "UNDETERMINED"
    conflicts = _findings(report, "conflicting_link")
    assert sorted(item["source_ids"][0] for item in conflicts) == ["gen-1", "gen-2"]
    assert len(_findings(report, "unattributed_provider_spend")) == 2
    assert len(_findings(report, "unlinked_attempt")) == 1
    assert report["totals"]["unattributed_provider_spend"] == "0.016000000000"


def test_k1_hint_without_explicit_link_is_not_contradiction(tmp_path: Path) -> None:
    report, code = _run(
        tmp_path,
        apps=[app_row(provider_attempt_id="a1", provider_generation_id="gen-2")],
        providers=[
            provider_row(
                source_receipt_id="p-2",
                provider_generation_id="gen-2",
                provider_attempt_id=None,
                provider_cost_usd="0.004",
            )
        ],
        invoices=[invoice_row()],
    )
    assert code == 0
    assert report["business_verdict"] == "VERIFIED_LOCAL_SCOPE"
    assert report["findings"] == []


def test_k2_conflict_unattributed_lists_every_receipt(tmp_path: Path) -> None:
    report, code = _run(
        tmp_path,
        apps=[
            app_row(
                source_receipt_id="r1",
                source_event_id="e1",
                provider_attempt_id="a1",
                provider_generation_id="gen-1",
            ),
            app_row(
                source_receipt_id="r2",
                source_event_id="e2",
                provider_attempt_id="a2",
            ),
        ],
        providers=[
            provider_row(
                source_receipt_id="p-1",
                provider_generation_id="gen-1",
                provider_attempt_id="a2",
            ),
            provider_row(
                source_receipt_id="p-2",
                provider_generation_id="gen-1",
                provider_attempt_id="a2",
            ),
        ],
        invoices=[invoice_row()],
    )
    assert code == 3
    unattributed = _findings(report, "unattributed_provider_spend")[0]
    assert unattributed["source_ids"] == ["gen-1", "p-1", "p-2"]
    conflict = _findings(report, "conflicting_link")[0]
    assert conflict["source_ids"] == ["gen-1", "p-1", "p-2"]


def test_k2_multiple_generations_source_ids_are_provider_only(tmp_path: Path) -> None:
    report, code = _run(
        tmp_path,
        apps=[app_row(provider_attempt_id="att-1")],
        providers=[
            provider_row(
                source_receipt_id="p-1",
                provider_generation_id="gen-1",
                provider_attempt_id="att-1",
            ),
            provider_row(
                source_receipt_id="p-2",
                provider_generation_id="gen-2",
                provider_attempt_id="att-1",
            ),
        ],
        invoices=[invoice_row()],
    )
    assert code == 3
    finding = _findings(report, "multiple_generations")[0]
    assert finding["source_ids"] == ["gen-1", "gen-2", "p-1", "p-2"]
    assert "att-1" not in finding["source_ids"]


@pytest.mark.parametrize("backend", ["duckdb", "sqlite"])
def test_k3_large_latency_integer_works_on_both_stores(tmp_path: Path, backend: str) -> None:
    report, code = _run(
        tmp_path,
        apps=[app_row(latency_ms=3_000_000_000)],
        providers=[provider_row()],
        invoices=[invoice_row()],
        backend=backend,
    )
    assert code == 0
    assert report["business_verdict"] == "VERIFIED_LOCAL_SCOPE"


def test_k3_large_latency_both_stores_byte_identical(tmp_path: Path) -> None:
    duck, duck_code = _run(
        tmp_path / "duck",
        apps=[app_row(latency_ms=3_000_000_000)],
        providers=[provider_row()],
        invoices=[invoice_row()],
        backend="duckdb",
    )
    sqlite, sqlite_code = _run(
        tmp_path / "sqlite",
        apps=[app_row(latency_ms=3_000_000_000)],
        providers=[provider_row()],
        invoices=[invoice_row()],
        backend="sqlite",
    )
    assert duck_code == sqlite_code == 0
    from products.lite.report import to_json_bytes

    assert to_json_bytes(duck) == to_json_bytes(sqlite)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("latency_ms", 2**63),
        ("latency_ms", -(2**63) - 1),
        ("http_status", "99999999999999999999999999"),
    ],
)
def test_k3_integer_outside_signed_64_bit_is_field_diagnostic(
    tmp_path: Path, field: str, value: Any
) -> None:
    path = write_jsonl(tmp_path, "app.jsonl", [app_row(**{field: value})])
    from products.lite.adapters import parse_app_logs

    with pytest.raises(AuditError) as exc:
        parse_app_logs(path)
    assert field in str(exc.value)


def test_k4_jsonl_split_only_lf_crlf_and_keeps_unicode_separators(
    tmp_path: Path,
) -> None:
    row = app_row(
        source_event_id="evt\u2028line\u2029sep\u0085x",
        provider_attempt_id="a1",
    )
    line = json.dumps(row, ensure_ascii=False, separators=(",", ":"))
    app_path = write_text(tmp_path, "app.jsonl", line + "\r\n")
    provider_path = write_csv(
        tmp_path,
        "provider.csv",
        provider_header(),
        [provider_row(provider_attempt_id="a1")],
    )
    policy_path = write_json(tmp_path, "policy.json", policy())
    invoice_path = write_csv(tmp_path, "invoice.csv", INVOICE_HEADER, [invoice_row()])
    report, code = audit_files(
        app_logs_path=app_path,
        provider_records_path=provider_path,
        policy_path=policy_path,
        invoice_path=invoice_path,
        origin="SYNTHETIC",
        store_backend="duckdb",
    )
    assert code == 0
    assert report["business_verdict"] == "VERIFIED_LOCAL_SCOPE"


def test_k7_invoice_timezone_name_difference_does_not_fail(tmp_path: Path) -> None:
    report, code = _run(
        tmp_path,
        apps=[app_row()],
        providers=[provider_row()],
        invoices=[
            invoice_row(invoice_id="inv-1", invoice_line_id="l1", timezone="UTC"),
            invoice_row(
                invoice_id="inv-1",
                invoice_line_id="l2",
                timezone="Asia/Ho_Chi_Minh",
            ),
        ],
    )
    assert code == 0
    assert report["coverage"]["invoice_covered"] is True


def test_k7_invoice_differing_period_instants_exits_four_implementation_reading(
    tmp_path: Path,
) -> None:
    with pytest.raises(AuditError, match="conflicting invoice period"):
        _run(
            tmp_path,
            apps=[app_row()],
            providers=[provider_row()],
            invoices=[
                invoice_row(invoice_id="inv-1", invoice_line_id="l1"),
                invoice_row(
                    invoice_id="inv-1",
                    invoice_line_id="l2",
                    period_end="2026-12-03T00:00:00Z",
                ),
            ],
        )
