"""Unknown-is-not-zero tests in JSON and HTML for Lite L1.2/L1.3."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from products.lite.engine import audit_files
from products.lite.render_html import render_html
from products.lite.report import to_json_bytes
from tests.lite.support import (
    INVOICE_HEADER,
    app_header,
    app_row,
    invoice_row,
    policy,
    provider_header,
    provider_row,
    write_csv,
    write_json,
    write_text,
)


def _run(
    tmp_path: Path,
    apps: list[dict[str, Any]] | None,
    providers: list[dict[str, Any]] | None,
    invoices: list[dict[str, Any]] | None,
    *,
    app_text: str | None = None,
    provider_text: str | None = None,
    invoice_text: str | None = None,
    partial: tuple[str, ...] = (),
) -> dict[str, Any]:
    if app_text is not None:
        app_path = write_text(tmp_path, "app.csv", app_text)
    else:
        app_path = write_csv(tmp_path, "app.csv", app_header(), apps or [])
    if provider_text is not None:
        provider_path = write_text(tmp_path, "provider.csv", provider_text)
    else:
        provider_path = write_csv(tmp_path, "provider.csv", provider_header(), providers or [])
    policy_path = write_json(tmp_path, "policy.json", policy())
    invoice_path = None
    if invoice_text is not None:
        invoice_path = write_text(tmp_path, "invoice.csv", invoice_text)
    elif invoices is not None:
        invoice_path = write_csv(tmp_path, "invoice.csv", INVOICE_HEADER, invoices)
    report, _ = audit_files(
        app_logs_path=app_path,
        provider_records_path=provider_path,
        policy_path=policy_path,
        invoice_path=invoice_path,
        partial=partial,
        origin="SYNTHETIC",
        store_backend="duckdb",
    )
    return report


def test_observed_zero_is_zero_not_not_established(tmp_path: Path) -> None:
    report = _run(
        tmp_path,
        apps=[
            app_row(
                outcome="APP_OBSERVED_FAILURE",
                http_status=500,
                provider_attempt_id="att-1",
            )
        ],
        providers=[
            provider_row(
                outcome="PROVIDER_CONFIRMED_NOT_BILLED",
                provider_cost_usd=None,
                provider_attempt_id="att-1",
            )
        ],
        invoices=[invoice_row(invoice_amount="0.00")],
    )
    assert report["business_verdict"] == "VERIFIED_LOCAL_SCOPE"
    assert report["totals"]["known_provider_spend"] == "0.000000000000"
    assert report["totals"]["unattributed_provider_spend"] == "0.000000000000"
    assert report["totals"]["billable_units"] == 0
    assert report["totals"]["customer_charge"] == "0.00"
    assert report["totals"]["invoice_amount"] == "0.000000000000"
    html_text = render_html(report).decode("utf-8")
    assert "<td>0</td>" in html_text
    assert "not established" not in html_text


def test_absent_sources_are_null_and_not_established(tmp_path: Path) -> None:
    report = _run(
        tmp_path,
        None,
        None,
        None,
        app_text=",".join(app_header()) + "\n",
        provider_text=",".join(provider_header()) + "\n",
        invoice_text=",".join(INVOICE_HEADER) + "\n",
    )
    assert report["business_verdict"] == "INCOMPLETE"
    assert report["coverage"]["app_logs_covered"] is False
    assert report["coverage"]["provider_records_covered"] is False
    assert report["coverage"]["invoice_covered"] is False
    assert report["totals"]["known_provider_spend"] is None
    assert report["totals"]["unattributed_provider_spend"] is None
    assert report["totals"]["billable_units"] is None
    assert report["totals"]["customer_charge"] is None
    assert report["totals"]["invoice_amount"] is None
    json_text = to_json_bytes(report).decode("utf-8")
    assert '"known_provider_spend": null' in json_text
    assert '"customer_charge": null' in json_text
    html_text = render_html(report).decode("utf-8")
    assert html_text.count("not established") >= 5
    assert "0.000000000000" not in html_text
    assert "0.00" not in html_text
    assert any("App-log" in item for item in report["coverage"]["exclusions"])
    assert any("Provider" in item for item in report["coverage"]["exclusions"])
    assert any("No invoice matched" in item for item in report["coverage"]["exclusions"])


def test_partial_source_with_valid_rows_is_distinguishable_from_absent(
    tmp_path: Path,
) -> None:
    report = _run(
        tmp_path,
        apps=[app_row()],
        providers=[provider_row()],
        invoices=[invoice_row()],
        partial=("app-logs", "provider-records", "invoice"),
    )
    assert report["business_verdict"] == "INCOMPLETE"
    assert report["coverage"]["app_logs_covered"] is False
    assert report["coverage"]["provider_records_covered"] is False
    assert report["coverage"]["invoice_covered"] is False
    # Partial app/provider with rows keep computed partial totals; invoice is null.
    assert report["totals"]["billable_units"] == 1
    assert report["totals"]["customer_charge"] == "0.05"
    assert report["totals"]["known_provider_spend"] == "0.012000000000"
    assert report["totals"]["unattributed_provider_spend"] == "0.000000000000"
    assert report["totals"]["invoice_amount"] is None
    html_text = render_html(report).decode("utf-8")
    assert "not established" in html_text
    assert "0.012" in html_text
    assert "0.05" in html_text


def test_empty_file_and_header_only_zero_rows_are_uncovered_not_bogus_zero(
    tmp_path: Path,
) -> None:
    report = _run(
        tmp_path,
        None,
        None,
        None,
        app_text="",
        provider_text="",
        invoice_text="",
    )
    assert report["coverage"]["app_logs_covered"] is False
    assert report["coverage"]["provider_records_covered"] is False
    assert report["coverage"]["invoice_covered"] is False
    assert report["totals"]["known_provider_spend"] is None
    assert report["totals"]["customer_charge"] is None
    assert report["totals"]["invoice_amount"] is None
    inputs = {item["role"]: item for item in report["inputs"]}
    assert inputs["app_logs"]["rows_accepted"] == 0
    assert inputs["app_logs"]["rows_excluded"] == 0
