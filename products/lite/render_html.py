"""Deterministic, strictly escaped local HTML renderer for Lite reports (L1.3/FIX3)."""

from __future__ import annotations

import html
from typing import Any

CSP = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"

_STYLE = """
body { font-family: sans-serif; margin: 2rem; color: #1f2937; background: #ffffff; line-height: 1.45; }
h1, h2 { color: #111827; }
h2 { margin-top: 1.5rem; }
table { border-collapse: collapse; width: 100%; margin: 0.75rem 0 1.5rem; table-layout: auto; }
th, td { border: 1px solid #d1d5db; padding: 0.45rem 0.55rem; text-align: left; vertical-align: top; word-break: break-word; }
th { background: #f3f4f6; }
.schema { color: #6b7280; font-size: 0.82em; font-weight: normal; }
.verdict { border: 1px solid #9ca3af; padding: 0.9rem; background: #f9fafb; border-radius: 0.35rem; }
.verdict-title { font-size: 1.25rem; font-weight: bold; margin: 0 0 0.4rem; }
.next-step { border-left: 4px solid #6b7280; padding: 0.45rem 0.7rem; background: #f3f4f6; }
.severity-ERROR { color: #991b1b; font-weight: bold; }
.severity-WARNING { color: #92400e; font-weight: bold; }
.severity-INFO { color: #1e40af; }
.notice { border: 1px solid #9ca3af; padding: 0.75rem; background: #f9fafb; }
.margin-note { color: #374151; font-size: 0.95em; }
@media (max-width: 40rem) {
  body { margin: 1rem; }
  table, thead, tbody, th, td, tr { display: block; }
  thead { display: none; }
  tr { border: 1px solid #d1d5db; margin-bottom: 0.75rem; }
  th, td { border: none; border-bottom: 1px solid #e5e7eb; }
  td::before { content: attr(data-label) ": "; font-weight: bold; }
}
@media print {
  body { margin: 0.5in; font-size: 10pt; }
  .verdict { border: 1px solid #000000; background: #ffffff; }
  a { text-decoration: none; color: inherit; }
}
"""

_VERDICT = {
    "VERIFIED_LOCAL_SCOPE": {
        "title": "Local checks agree for this period",
        "meaning": "The supplied files agree for this audit period within the declared local scope.",
        "next": "Keep this report with your exports; no action is required for the declared local scope.",
        "exit": "0",
        "exit_text": "local checks passed for the supplied files",
    },
    "MISMATCH": {
        "title": "Invoice differs from the customer charge",
        "meaning": "The supplied invoice amount differs from the customer charge for this audit period.",
        "next": "Compare the invoice amount with the customer charge and review the finding below.",
        "exit": "2",
        "exit_text": "covered local evidence shows an invoice difference",
    },
    "INCOMPLETE": {
        "title": "Evidence is incomplete",
        "meaning": "Some required evidence is missing or incomplete for this audit period.",
        "next": "Obtain the missing or complete export for the declared period and run the audit again.",
        "exit": "3",
        "exit_text": "required local coverage is not established",
    },
    "UNDETERMINED": {
        "title": "Some charges or timeouts are unresolved",
        "meaning": "Some provider charges or timeouts could not be attributed from the supplied files.",
        "next": "Review the warnings below and obtain provider-side evidence for unresolved attempts or charges.",
        "exit": "3",
        "exit_text": "available local evidence cannot resolve attribution",
    },
}

_SEVERITY_LABEL = {"ERROR": "Error", "WARNING": "Warning", "INFO": "Info"}
_SEVERITY_RANK = {"ERROR": 0, "WARNING": 1, "INFO": 2}


def _e(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _trim_amount(value: Any) -> str:
    if value is None:
        return "not established"
    text = str(value)
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text if text not in ("", "-0") else "0"


def _plain_label(plain: str, schema_name: str) -> str:
    return f'{_e(plain)} <small class="schema">{_e(schema_name)}</small>'


def _bool_text(value: Any) -> str:
    return "yes" if value is True else "no"


def render_html(report: dict[str, Any]) -> bytes:
    """Render a fixed-template HTML report with every dynamic value escaped."""
    period = report["period"]
    coverage = report["coverage"]
    totals = report["totals"]
    findings = report["findings"]
    inputs = report["inputs"]
    verdict = str(report["business_verdict"])
    verdict_info = _VERDICT.get(
        verdict,
        {
            "title": "Unrecognised result",
            "meaning": "The result could not be described.",
            "next": "Review the technical details below.",
            "exit": "4",
            "exit_text": "unknown result",
        },
    )

    sorted_findings = sorted(
        enumerate(findings),
        key=lambda pair: (_SEVERITY_RANK.get(str(pair[1]["severity"]), 9), pair[0]),
    )
    findings_rows = []
    for _, finding in sorted_findings:
        severity = str(finding["severity"])
        findings_rows.append(
            "<tr>"
            f'<td data-label="Finding" class="severity-{_e(severity)}">'
            f"{_e(finding['finding_id'])}</td>"
            f'<td data-label="Severity">{_e(_SEVERITY_LABEL.get(severity, severity))} '
            f'<small class="schema">{_e(severity)}</small></td>'
            f'<td data-label="Kind">{_e(finding["category"])}</td>'
            f'<td data-label="What happened">{_e(finding["summary"])}</td>'
            f'<td data-label="Evidence IDs">{_e(", ".join(finding["source_ids"]))}</td>'
            f'<td data-label="What to do">{_e(finding["suggestion"])}</td>'
            "</tr>"
        )
    if not findings_rows:
        findings_rows.append('<tr><td colspan="6">No findings.</td></tr>')

    exclusions_rows = "".join(f"<li>{_e(item)}</li>" for item in coverage["exclusions"])
    if not exclusions_rows:
        exclusions_rows = "<li>None.</li>"

    inputs_rows = []
    for item in inputs:
        inputs_rows.append(
            "<tr>"
            f'<td data-label="Role">{_e(item["role"])}</td>'
            f'<td data-label="SHA-256">{_e(item["sha256"])}</td>'
            f'<td data-label="Rows accepted">{_e(item["rows_accepted"])}</td>'
            f'<td data-label="Rows excluded">{_e(item["rows_excluded"])}</td>'
            "</tr>"
        )

    amount_rows = [
        (
            _plain_label("Provider cost confirmed in supplied records", "known_provider_spend"),
            _e(_trim_amount(totals["known_provider_spend"])),
        ),
        (
            _plain_label("Provider cost not tied to an app attempt", "unattributed_provider_spend"),
            _e(_trim_amount(totals["unattributed_provider_spend"])),
        ),
        (
            _plain_label("Customer charge from policy", "customer_charge"),
            _e(_trim_amount(totals["customer_charge"])),
        ),
        (
            _plain_label("Billable units", "billable_units"),
            "not established" if totals["billable_units"] is None else _e(totals["billable_units"]),
        ),
        (
            _plain_label("Invoice amount", "invoice_amount"),
            _e(_trim_amount(totals["invoice_amount"])),
        ),
    ]
    totals_html = "".join(
        f'<tr><th scope="row">{label}</th><td>{value}</td></tr>' for label, value in amount_rows
    )

    coverage_rows = [
        (
            _plain_label("App logs cover the period", "app_logs_covered"),
            _bool_text(coverage["app_logs_covered"]),
        ),
        (
            _plain_label("Provider records cover the period", "provider_records_covered"),
            _bool_text(coverage["provider_records_covered"]),
        ),
        (
            _plain_label("Invoice was supplied", "invoice_supplied"),
            _bool_text(coverage["invoice_supplied"]),
        ),
        (
            _plain_label("Invoice covers this period", "invoice_covered"),
            _bool_text(coverage["invoice_covered"]),
        ),
        (
            _plain_label("Unlinked timeouts", "unlinked_timeouts_count"),
            _e(coverage["unlinked_timeouts_count"]),
        ),
    ]
    coverage_html = "".join(
        f'<tr><th scope="row">{label}</th><td>{value}</td></tr>' for label, value in coverage_rows
    )

    technical_rows = [
        (_plain_label("Guarantee tier", "guarantee_tier"), _e(report["guarantee_tier"])),
        (
            _plain_label("Core streaming replay executed", "core_streaming_replay_executed"),
            _bool_text(report["core_streaming_replay_executed"]),
        ),
        (_plain_label("Data origin", "origin"), _e(report["origin"])),
        (_plain_label("Generator version", "generator_version"), _e(report["generator_version"])),
        (_plain_label("Policy version", "policy_version"), _e(report["policy_version"])),
        (_plain_label("Period start", "period.start"), _e(period["start"])),
        (_plain_label("Period end", "period.end"), _e(period["end"])),
        (_plain_label("Period timezone", "period.timezone"), _e(period["timezone"])),
        (
            _plain_label("Period boundary (excludes the end instant)", "period.boundary"),
            _e(period["boundary"]),
        ),
    ]
    technical_html = "".join(
        f'<tr><th scope="row">{label}</th><td>{value}</td></tr>' for label, value in technical_rows
    )

    document = (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        f'<meta http-equiv="Content-Security-Policy" content="{CSP}">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        "<title>METERPROOF Lite local audit report</title>\n"
        f"<style>{_STYLE}</style>\n"
        "</head>\n"
        "<body>\n"
        "<h1>METERPROOF Lite local audit report</h1>\n"
        '<section id="result">\n'
        "<h2>What this result means</h2>\n"
        '<div class="verdict">\n'
        f'<p class="verdict-title">{_e(verdict_info["title"])}</p>\n'
        f"<p>{_e(verdict_info['meaning'])}</p>\n"
        f"<p><strong>Exit code {_e(verdict_info['exit'])}:</strong> "
        f"{_e(verdict_info['exit_text'])}. "
        f'<small class="schema">business_verdict: {_e(verdict)}</small></p>\n'
        "</div>\n"
        "<h2>What to do next</h2>\n"
        f'<p class="next-step">{_e(verdict_info["next"])}</p>\n'
        "</section>\n"
        '<section id="findings">\n'
        "<h2>Findings, most severe first</h2>\n"
        "<table>\n"
        '<thead><tr><th>Finding <small class="schema">finding_id</small></th>'
        '<th>Severity <small class="schema">severity</small></th>'
        '<th>Kind <small class="schema">category</small></th>'
        '<th>What happened <small class="schema">summary</small></th>'
        '<th>Evidence IDs <small class="schema">source_ids</small></th>'
        '<th>What to do <small class="schema">suggestion</small></th></tr></thead>\n'
        "<tbody>\n"
        f"{''.join(findings_rows)}\n"
        "</tbody>\n"
        "</table>\n"
        "</section>\n"
        '<section id="amounts">\n'
        "<h2>Amounts (USD)</h2>\n"
        "<table>\n"
        f"{totals_html}\n"
        "</table>\n"
        '<p class="margin-note">Provider cost can differ from the customer charge; that is '
        'normal provider/customer margin and is not a mismatch. "Not established" means the '
        "value could not be determined from the supplied files.</p>\n"
        "</section>\n"
        '<section id="coverage">\n'
        "<h2>Coverage and exclusions</h2>\n"
        "<table>\n"
        f"{coverage_html}\n"
        "</table>\n"
        "<h3>Exclusions</h3>\n"
        f"<ul>{exclusions_rows}</ul>\n"
        "</section>\n"
        '<section id="technical">\n'
        "<h2>Technical details</h2>\n"
        "<table>\n"
        f"{technical_html}\n"
        "</table>\n"
        "<h3>Input provenance</h3>\n"
        "<table>\n"
        '<thead><tr><th>Role <small class="schema">role</small></th>'
        '<th>SHA-256 <small class="schema">sha256</small></th>'
        '<th>Rows accepted <small class="schema">rows_accepted</small></th>'
        '<th>Rows excluded <small class="schema">rows_excluded</small></th></tr></thead>\n'
        "<tbody>\n"
        f"{''.join(inputs_rows)}\n"
        "</tbody>\n"
        "</table>\n"
        "<h3>Weakened guarantees and limitations</h3>\n"
        f'<p class="notice">{_e(report["weakened_guarantees_notice"])}</p>\n'
        "</section>\n"
        "</body>\n"
        "</html>\n"
    )
    return document.encode("utf-8")
