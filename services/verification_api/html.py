"""Escaped plain-HTML templates for the P6.1 read-only verification demo UI."""

from __future__ import annotations

import html
from typing import Any
from urllib.parse import quote

TOPOLOGY_DISCLOSURE = "local demo; no public deployment; Flink lab on demand"


def _esc(value: object) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _page_shell(title: str, body_html: str, *, origin_label: str) -> str:
    return (
        "<!doctype html>\n"
        '<html lang="en">\n<head>\n'
        '<meta charset="utf-8">\n'
        f"<title>{_esc(title)} — METERPROOF Read-Only Verification Demo</title>\n"
        "<style>"
        "body{font-family:system-ui,sans-serif;max-width:960px;margin:2rem auto;padding:0 1rem;line-height:1.5;color:#111}"
        ".banner{background:#f3f4f6;border-left:4px solid #1d4ed8;padding:0.75rem 1rem;margin-bottom:1rem}"
        ".warn{background:#fef3c7;border-left:4px solid #b45309;padding:0.75rem 1rem;margin-bottom:1rem}"
        "nav a{margin-right:1rem} table{border-collapse:collapse;width:100%;margin:1rem 0}"
        "th,td{border:1px solid #d1d5db;padding:0.45rem 0.6rem;text-align:left;vertical-align:top}"
        "code{background:#f3f4f6;padding:0.1rem 0.3rem;border-radius:3px}"
        "</style>\n</head>\n<body>\n"
        '<div class="banner">'
        "<strong>READ-ONLY VERIFICATION SURFACE</strong> · "
        f"Origin scope: <code>{_esc(origin_label)}</code> · "
        f"Topology: {_esc(TOPOLOGY_DISCLOSURE)}"
        "</div>\n"
        "<nav>"
        '<a href="/ui">Published Reports</a>'
        '<a href="/ui/incidents">Incident Explorer</a>'
        '<a href="/ui/coverage">Coverage &amp; Limits</a>'
        "</nav>\n"
        f"{body_html}\n"
        "</body>\n</html>\n"
    )


def render_reports_page(
    *,
    tenant_id: str,
    anonymous: bool,
    items: list[dict[str, Any]],
) -> str:
    origin_label = "SYNTHETIC" if anonymous else "TENANT_SCOPED"
    rows_html: list[str] = []
    for item in items:
        rep = item["report"]
        ver_id = str(rep["report_version_id"])
        ver_href = f"/ui/reports/{quote(ver_id, safe='')}"
        current_badge = "CURRENT" if item["is_current"] else "HISTORICAL"
        prev_id = item.get("previous_report_version_id")
        prev_html = (
            f'<a href="/ui/reports/{quote(str(prev_id), safe="")}"><code>{_esc(prev_id)}</code></a>'
            if prev_id
            else "<em>none</em>"
        )
        rows_html.append(
            "<tr>"
            f'<td><a href="{ver_href}"><code>{_esc(ver_id)}</code></a></td>'
            f"<td>{_esc(item['scope'])}</td>"
            f"<td>{_esc(rep['billing_period_id'])}</td>"
            f"<td><code>{_esc(rep['origin'])}</code></td>"
            f"<td><code>{_esc(rep['business_verdict'])}</code> ({_esc(current_badge)})</td>"
            f"<td>${_esc(rep['customer_charge_usd'])}</td>"
            f"<td>{prev_html}</td>"
            "</tr>"
        )
    table_body = (
        "\n".join(rows_html)
        if rows_html
        else '<tr><td colspan="7">No published reports in this scope.</td></tr>'
    )
    body = (
        f"<h1>Published Reports — {_esc(tenant_id)}</h1>"
        "<p>Only Core-admitted, immutable <code>VERIFIED</code> report versions are shown here.</p>"
        "<table><thead><tr>"
        "<th>Report Version</th><th>Scope</th><th>Period</th><th>Origin</th>"
        "<th>Status</th><th>Customer Charge (USD)</th><th>Previous Version</th>"
        "</tr></thead><tbody>"
        f"{table_body}"
        "</tbody></table>"
    )
    return _page_shell("Published Reports", body, origin_label=origin_label)


def render_report_detail_page(
    *,
    detail: dict[str, Any],
    anonymous: bool,
) -> str:
    rep = detail["report"]
    origin_label = str(rep["origin"])
    prev_id = detail.get("previous_report_version_id")
    prev_html = (
        f'<a href="/ui/reports/{quote(str(prev_id), safe="")}"><code>{_esc(prev_id)}</code></a>'
        if prev_id
        else "none (initial published version)"
    )
    summary = detail.get("coverage_summary")
    if summary:
        summary_html = (
            "<h2>Approved Scope &amp; Coverage Summary</h2>"
            "<table><tbody>"
            f"<tr><th>Evidence State</th><td><code>{_esc(summary['evidence_state'])}</code></td></tr>"
            f"<tr><th>Comparison Status</th><td><code>{_esc(summary['comparison_status'])}</code></td></tr>"
            f"<tr><th>Coverage Passed</th><td>{_esc(summary['coverage_passed'])}</td></tr>"
            f"<tr><th>Receipt Count</th><td>{_esc(summary['receipt_count'])}</td></tr>"
            f"<tr><th>Exclusion Count</th><td>{_esc(summary['exclusion_count'])}</td></tr>"
            f"<tr><th>Profile Disclosure</th><td>{_esc(summary['profile_disclosure'])}</td></tr>"
            "</tbody></table>"
        )
    else:
        summary_html = "<p>No separate scope summary record attached to this version.</p>"

    body = (
        f"<h1>Report Version <code>{_esc(rep['report_version_id'])}</code></h1>"
        '<div class="banner">'
        "<strong>IMMUTABLE REPORT VERSION:</strong> Historical report versions cannot be edited; "
        f"pointer status: <strong>{'CURRENT' if detail['is_current'] else 'HISTORICAL'}</strong>"
        f" (pointer version {_esc(detail.get('current_pointer_version'))}). "
        f"Previous version: {prev_html}."
        "</div>"
        "<table><tbody>"
        f"<tr><th>Tenant</th><td><code>{_esc(rep['tenant_id'])}</code></td></tr>"
        f"<tr><th>Scope</th><td>{_esc(detail['scope'])}</td></tr>"
        f"<tr><th>Origin</th><td><code>{_esc(rep['origin'])}</code></td></tr>"
        f"<tr><th>Billing Period</th><td>{_esc(rep['billing_period_id'])}</td></tr>"
        f"<tr><th>Business Verdict</th><td><code>{_esc(rep['business_verdict'])}</code></td></tr>"
        f"<tr><th>Source Manifest SHA-256</th><td><code>{_esc(rep['source_manifest_sha256'])}</code></td></tr>"
        f"<tr><th>Published At</th><td>{_esc(rep['published_at'])}</td></tr>"
        f"<tr><th>Known Provider Spend (USD)</th><td>{_esc(rep['known_provider_spend_usd'])}</td></tr>"
        f"<tr><th>Customer Charge (USD)</th><td>{_esc(rep['customer_charge_usd'])}</td></tr>"
        f"<tr><th>Invoice Amount (USD)</th><td>{_esc(rep['invoice_amount_usd'])}</td></tr>"
        f"<tr><th>Coverage Note</th><td>{_esc(rep['coverage_note'])}</td></tr>"
        "</tbody></table>"
        f"{summary_html}"
        f'<p><a href="/v1/reports/{quote(str(rep["report_version_id"]), safe="")}">View canonical v1 JSON</a></p>'
    )
    if anonymous:
        body += "<p><em>Anonymous demo session: restricted to SYNTHETIC origin.</em></p>"
    return _page_shell(f"Report {rep['report_version_id']}", body, origin_label=origin_label)


def render_incidents_page(
    *,
    tenant_id: str,
    incidents: list[dict[str, Any]],
) -> str:
    rows_html: list[str] = []
    for inc in incidents:
        inc_id = str(inc["incident_id"])
        href = f"/ui/incidents/{quote(inc_id, safe='')}"
        rows_html.append(
            "<tr>"
            f'<td><a href="{href}"><code>{_esc(inc_id)}</code></a></td>'
            f"<td>{_esc(inc['scope'])}</td>"
            f"<td><code>{_esc(inc['origin'])}</code></td>"
            f"<td><code>{_esc(inc['comparison_status'])}</code></td>"
            f"<td><code>{_esc(inc['business_verdict'])}</code></td>"
            f"<td><code>{_esc(', '.join(inc['affected_business_keys']))}</code></td>"
            "</tr>"
        )
    table_body = (
        "\n".join(rows_html)
        if rows_html
        else '<tr><td colspan="6">No approved incident projections in this scope.</td></tr>'
    )
    body = (
        f"<h1>Sanitized Incident Explorer — {_esc(tenant_id)}</h1>"
        '<div class="warn">'
        "<strong>UNPUBLISHED / NON-BILLING EVIDENCE:</strong> Operator-approved diagnostic summaries only. "
        "These items did not pass publication eligibility and never confer billing or pointer changes."
        "</div>"
        "<table><thead><tr>"
        "<th>Incident ID</th><th>Scope</th><th>Origin</th>"
        "<th>Comparison Status</th><th>Business Verdict</th><th>Affected Business Keys</th>"
        "</tr></thead><tbody>"
        f"{table_body}"
        "</tbody></table>"
    )
    return _page_shell("Incident Explorer", body, origin_label="NON_BILLING_DIAGNOSTIC")


def render_incident_detail_page(*, incident: dict[str, Any]) -> str:
    slice_rows: list[str] = []
    for entry in incident.get("sanitized_slice", []):
        slice_rows.append(
            "<tr>"
            f"<td>{_esc(entry.get('case_id'))}</td>"
            f"<td><code>{_esc(entry.get('field'))}</code></td>"
            f"<td><code>{_esc(entry.get('origin'))}</code></td>"
            f"<td>{_esc(entry.get('left_value'))}</td>"
            f"<td>{_esc(entry.get('right_value'))}</td>"
            "</tr>"
        )
    slice_html = (
        "<table><thead><tr><th>Case</th><th>Field</th><th>Origin</th><th>Left</th><th>Right</th></tr></thead><tbody>"
        + (
            "\n".join(slice_rows)
            if slice_rows
            else '<tr><td colspan="5">No sanitized diff slice rows.</td></tr>'
        )
        + "</tbody></table>"
    )
    body = (
        f"<h1>Incident <code>{_esc(incident['incident_id'])}</code></h1>"
        '<div class="warn">'
        f"<strong>{_esc(incident['non_billing_label'])}</strong> (published_eligible=false). "
        "Raw payloads, prompts, provider keys, and local paths are omitted."
        "</div>"
        "<table><tbody>"
        f"<tr><th>Scope</th><td>{_esc(incident['scope'])}</td></tr>"
        f"<tr><th>Origin</th><td><code>{_esc(incident['origin'])}</code></td></tr>"
        f"<tr><th>Billing Period</th><td>{_esc(incident['billing_period_id'])}</td></tr>"
        f"<tr><th>Source Manifest SHA-256</th><td><code>{_esc(incident['source_manifest_sha256'])}</code></td></tr>"
        f"<tr><th>Comparison Status</th><td><code>{_esc(incident['comparison_status'])}</code></td></tr>"
        f"<tr><th>Business Verdict</th><td><code>{_esc(incident['business_verdict'])}</code></td></tr>"
        f"<tr><th>Diff Digest</th><td><code>{_esc(incident.get('diff_digest'))}</code></td></tr>"
        f"<tr><th>Affected Business Keys</th><td><code>{_esc(', '.join(incident['affected_business_keys']))}</code></td></tr>"
        f"<tr><th>Coverage Reasons</th><td>{_esc(', '.join(incident['coverage_reasons']))}</td></tr>"
        f"<tr><th>Redacted References</th><td><code>{_esc(', '.join(incident['redacted_references']))}</code></td></tr>"
        f"<tr><th>Summary Note</th><td>{_esc(incident['summary_note'])}</td></tr>"
        "</tbody></table>"
        "<h2>Sanitized Comparison Slice</h2>"
        f"{slice_html}"
    )
    return _page_shell(
        f"Incident {incident['incident_id']}", body, origin_label=str(incident["origin"])
    )


def render_coverage_limits_page(*, tenant_id: str, anonymous: bool) -> str:
    body = (
        f"<h1>Coverage &amp; Profile Limits — {_esc(tenant_id)}</h1>"
        '<div class="banner">'
        "<strong>Origin &amp; Topology Disclosure:</strong> Data origin is <code>SYNTHETIC</code> "
        f"(demo session anonymous={_esc(anonymous)}). Deployment profile: "
        f"<strong>{_esc(TOPOLOGY_DISCLOSURE)}</strong> (ADR-004)."
        "</div>"
        "<ul>"
        "<li><strong>Scoped verification only:</strong> <code>VERIFIED</code> applies strictly to the declared sealed source cut and scope, never global completeness.</li>"
        "<li><strong>ADR-004 two-profile boundary:</strong> This read-only demo surface serves pre-published immutable SQL/dbt-verified reports; continuous Flink streaming parity is not assumed running unless separately executed and receipted in the on-demand local lab.</li>"
        "<li><strong>Non-claims:</strong> No production-ready, uptime/availability, end-to-end exactly-once, provider completeness, or money-saved claim is made.</li>"
        "<li><strong>Zero billing authority:</strong> This service connects as least-privilege <code>meterproof_read</code> on security-barrier views and cannot write Core tables or move pointers.</li>"
        "</ul>"
    )
    return _page_shell("Coverage & Limits", body, origin_label="SYNTHETIC")


def render_error_page(*, status_code: int, code: str) -> str:
    body = (
        f"<h1>HTTP {_esc(status_code)}</h1>"
        f"<p>Request cannot be completed (<code>{_esc(code)}</code>).</p>"
    )
    return _page_shell(f"Error {status_code}", body, origin_label="UNAVAILABLE")
