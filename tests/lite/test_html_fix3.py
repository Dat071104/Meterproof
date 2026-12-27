"""WAVE-11 FIX3 N10 HTML usability tests."""

from __future__ import annotations

from typing import Any

import pytest

from products.lite.render_html import render_html


def _report(verdict: str, *, findings: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {
        "schema_version": "meterproof.lite_audit_report.v1",
        "guarantee_tier": "LITE_LOCAL_EXPORT_ONLY",
        "core_streaming_replay_executed": False,
        "origin": "SYNTHETIC",
        "generator_version": "meterproof-lite/0.1.0-dev",
        "period": {
            "start": "2026-12-01T00:00:00Z",
            "end": "2026-12-02T00:00:00Z",
            "timezone": "UTC",
            "boundary": "[start, end)",
        },
        "policy_version": "demo-v1",
        "coverage": {
            "app_logs_covered": True,
            "provider_records_covered": True,
            "invoice_supplied": True,
            "invoice_covered": verdict in ("VERIFIED_LOCAL_SCOPE", "MISMATCH"),
            "unlinked_timeouts_count": 1 if verdict == "UNDETERMINED" else 0,
            "exclusions": []
            if verdict in ("VERIFIED_LOCAL_SCOPE", "MISMATCH")
            else ["Excluded row."],
        },
        "totals": {
            "currency": "USD",
            "known_provider_spend": "0.012000000000",
            "unattributed_provider_spend": "0.000000000000",
            "customer_charge": "0.05",
            "billable_units": 1,
            "invoice_amount": "0.060000000000" if verdict == "MISMATCH" else "0.050000000000",
        },
        "business_verdict": verdict,
        "findings": findings
        if findings is not None
        else [
            {
                "finding_id": "F-INFO-1",
                "category": "duplicate_ignored",
                "severity": "INFO",
                "summary": "Duplicate row ignored.",
                "source_ids": ["evt-dup"],
                "suggestion": "Export one canonical row.",
            },
            {
                "finding_id": "F-INVOICE-1",
                "category": "invoice_difference",
                "severity": "ERROR",
                "summary": "Invoice differs.",
                "source_ids": ["inv-1"],
                "suggestion": "Review the invoice difference.",
            },
            {
                "finding_id": "F-TIMEOUT-1",
                "category": "unlinked_timeout",
                "severity": "WARNING",
                "summary": "Timeout unresolved.",
                "source_ids": ["att-1"],
                "suggestion": "Obtain provider evidence.",
            },
        ],
        "inputs": [
            {"role": "app_logs", "sha256": "a" * 64, "rows_accepted": 1, "rows_excluded": 0},
            {
                "role": "provider_records",
                "sha256": "b" * 64,
                "rows_accepted": 1,
                "rows_excluded": 0,
            },
            {"role": "policy", "sha256": "c" * 64, "rows_accepted": 1, "rows_excluded": 0},
            {"role": "invoice", "sha256": "d" * 64, "rows_accepted": 1, "rows_excluded": 0},
        ],
        "weakened_guarantees_notice": (
            "Lite analyzes user-supplied local exports only; it cannot detect an undeclared "
            "truncated export, does not execute Kafka/Flink streaming replay, verify WAL/CDC, "
            "provide CAS publication, or establish provider completeness."
        ),
    }


@pytest.mark.parametrize(
    ("verdict", "sentence", "exit_code"),
    [
        (
            "VERIFIED_LOCAL_SCOPE",
            "The supplied files agree for this audit period within the declared local scope.",
            "0",
        ),
        (
            "MISMATCH",
            "The supplied invoice amount differs from the customer charge for this audit period.",
            "2",
        ),
        (
            "INCOMPLETE",
            "Some required evidence is missing or incomplete for this audit period.",
            "3",
        ),
        (
            "UNDETERMINED",
            "Some provider charges or timeouts could not be attributed from the supplied files.",
            "3",
        ),
    ],
)
def test_n10_verdict_sentences_exit_and_section_order(
    verdict: str, sentence: str, exit_code: str
) -> None:
    html_text = render_html(_report(verdict)).decode("utf-8")
    assert sentence in html_text
    assert f"Exit code {exit_code}:" in html_text
    positions = [
        html_text.index("What this result means"),
        html_text.index("What to do next"),
        html_text.index("Findings, most severe first"),
        html_text.index("Amounts (USD)"),
        html_text.index("Coverage and exclusions"),
        html_text.index("Technical details"),
    ]
    assert positions == sorted(positions)
    assert "business_verdict" in html_text
    assert "excludes the end instant" in html_text
    assert "normal provider/customer margin" in html_text
    assert "not a mismatch" in html_text


def test_n10_findings_sorted_most_severe_first() -> None:
    html_text = render_html(_report("UNDETERMINED")).decode("utf-8")
    error_pos = html_text.index("F-INVOICE-1")
    warning_pos = html_text.index("F-TIMEOUT-1")
    info_pos = html_text.index("F-INFO-1")
    assert error_pos < warning_pos < info_pos


def test_n10_amounts_trimmed_only_and_null_not_established() -> None:
    html_text = render_html(_report("VERIFIED_LOCAL_SCOPE")).decode("utf-8")
    assert "0.012" in html_text
    assert "0.012000000000" not in html_text
    assert "0.000000000000" not in html_text
    assert "<td>0</td>" in html_text
    null_report = _report("INCOMPLETE")
    null_report["totals"]["known_provider_spend"] = None
    null_report["totals"]["unattributed_provider_spend"] = None
    null_report["totals"]["customer_charge"] = None
    null_report["totals"]["billable_units"] = None
    null_report["totals"]["invoice_amount"] = None
    null_html = render_html(null_report).decode("utf-8")
    assert null_html.count("not established") >= 5
    assert "0.000000000000" not in null_html


def test_n10_dynamic_amounts_are_escaped() -> None:
    report = _report("VERIFIED_LOCAL_SCOPE")
    payload = "<script>alert(1)</script>"
    for key in (
        "known_provider_spend",
        "unattributed_provider_spend",
        "customer_charge",
        "invoice_amount",
    ):
        report["totals"][key] = payload
    html_text = render_html(report).decode("utf-8")
    assert "<script>alert(1)</script>" not in html_text
    assert html_text.count("&lt;script&gt;alert(1)&lt;/script&gt;") >= 4
