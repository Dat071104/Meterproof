"""Pure HTML read-only dashboard renderer for Atlas A1.2.

Every dynamic field is escaped with stdlib html.escape; pages carry a strict
Content-Security-Policy meta tag, zero <script>, and zero external resources.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from html import escape as _raw_escape
from typing import Any
from urllib.parse import quote as _url_quote

from products.atlas.mart import (
    CANONICAL_REPORT_METRIC_KEYS,
    NOT_PROJECTED_IN_V1_METRICS,
)
from products.atlas.security import redact_sensitive_text

READ_ONLY_CAVEAT = (
    "READ-ONLY — Core is sole authoritative verifier; Atlas cannot alter financial state"
)
_CURATED_SPEND_QUESTION = "What is the confirmed provider spend for this declared report scope?"
_CURATED_INCIDENT_QUESTION = "Summarize the approved incident for the declared scope."

ATLAS_CSP_HEADER = (
    "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; "
    "form-action 'none'; frame-ancestors 'none'"
)

_MARGIN_NOTE = (
    "Policy-derived customer charge is not measured provider cost; any difference "
    "between them is normal provider/customer margin, and this page asserts no "
    "financial conclusion."
)

_STYLE = (
    "body{font-family:system-ui,-apple-system,Segoe UI,sans-serif;margin:22px;"
    "color:#111827;background:#f8fafc;line-height:1.45}"
    "h1,h2{color:#0f172a}table{border-collapse:collapse;width:100%;margin:10px 0}"
    "th,td{border:1px solid #cbd5e1;padding:5px 8px;text-align:left;vertical-align:top}"
    "code{background:#e2e8f0;padding:1px 4px;border-radius:3px;word-break:break-all}"
    ".banner,.warn{padding:10px 12px;border-radius:6px;margin:10px 0}"
    ".banner{background:#e0f2fe;border:1px solid #7dd3fc}"
    ".warn{background:#fef3c7;border:1px solid #f59e0b}"
    ".unknown{color:#7c2d12;font-weight:600}.note{color:#475569;font-size:.95em}"
    ".nav{padding:8px 12px;background:#0f172a;color:#e2e8f0;border-radius:6px;margin-bottom:12px}"
    ".nav a{color:#93c5fd;margin-right:8px}.nav code{background:#1e293b;color:#e2e8f0}"
)


def _esc(value: Any) -> str:
    return _raw_escape("" if value is None else str(value), quote=True)


def _esc_attr(value: Any) -> str:
    return _raw_escape("" if value is None else str(value), quote=True)


def _safe_text(value: Any) -> str:
    return _esc(redact_sensitive_text("" if value is None else str(value)))


def safe_anchor(value: Any) -> str:
    """Return a deterministic DOM id fragment for metric keys and references."""
    cleaned = re.sub(r"[^A-Za-z0-9]+", "-", str(value or "")).strip("-")
    return cleaned or "unknown"


def _display_value(value: Any) -> str:
    if value is None:
        return "UNKNOWN"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _caveat_strip(
    *,
    origin: Any = None,
    scope: Any = None,
    source_manifest_sha256: Any = None,
    report_version_id: Any = None,
    pointer_status: Any = None,
    stale_warning: Any = None,
    evidence_state: Any = None,
    coverage_passed: Any = None,
    incident_id: Any = None,
) -> str:
    rows = [
        ("origin", origin),
        ("scope", scope),
        ("source_manifest_sha256", source_manifest_sha256),
        ("report_version_id", report_version_id),
        ("incident_id", incident_id),
        ("pointer_status", pointer_status),
        ("stale_warning", stale_warning),
        ("evidence_state", evidence_state),
        ("coverage_passed", coverage_passed),
    ]
    rendered_rows = "".join(
        f"<tr><th>{_esc(label)}</th><td><code>{_esc(_display_value(value))}</code></td></tr>"
        for label, value in rows
        if value is not None or label in {"origin", "pointer_status", "evidence_state"}
    )
    return (
        f'<div class="banner"><strong>{_esc(READ_ONLY_CAVEAT)}</strong>'
        f"<table><tbody>{rendered_rows}</tbody></table></div>"
    )


def _nav_html(
    *,
    analyst_enabled: bool = False,
    report_version_id: str | None = None,
    incident_id: str | None = None,
) -> str:
    links = ['<a href="/atlas/ui">Overview</a>']
    if analyst_enabled:
        links.append('<a href="/atlas/ui/investigate">AI Investigation</a>')
    if report_version_id:
        quoted_rv = _url_quote(report_version_id, safe="")
        links.append(f'<a href="/atlas/ui/reports/{_esc(quoted_rv)}">Governed KPI Mart</a>')
        links.append(f'<a href="/atlas/ui/reports/{_esc(quoted_rv)}/trace">Evidence Capsule</a>')
        links.append(
            "<span>Core Read API Reference (upstream read-only path): "
            f"<code>/v1/reports/{_esc(report_version_id)}</code></span>"
        )
        if analyst_enabled:
            question = _esc(_url_quote(_CURATED_SPEND_QUESTION, safe=""))
            links.append(
                '<a href="/atlas/ui/investigate?question='
                f"{question}&amp;report_version_id={_esc(quoted_rv)}"
                '&amp;metric_key=report.known_provider_spend_usd">Ask AI about this version</a>'
            )
    if incident_id:
        quoted_inc = _url_quote(incident_id, safe="")
        links.append(f'<a href="/atlas/ui/incidents/{_esc(quoted_inc)}">Incident</a>')
        if analyst_enabled:
            links.append(
                f'<a href="/atlas/ui/incidents/{_esc(quoted_inc)}/draft">Incident Draft</a>'
            )
            question = _esc(_url_quote(_CURATED_INCIDENT_QUESTION, safe=""))
            links.append(
                f'<a href="/atlas/ui/investigate?incident_id={_esc(quoted_inc)}'
                f'&amp;question={question}">Investigate incident</a>'
            )
    return '<nav class="nav">' + " | ".join(links) + "</nav>"


def _doc(title: str, body: str) -> str:
    escaped_title = _esc(title)
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<meta http-equiv="Content-Security-Policy" content="{_raw_escape(ATLAS_CSP_HEADER, quote=False)}">'
        f"<title>{escaped_title}</title><style>{_STYLE}</style></head>"
        f"<body>{body}</body></html>"
    )


def _metric_text(key: str, metric: Mapping[str, Any]) -> str:
    if metric.get("state") == "KNOWN":
        value = metric.get("value")
        unit = metric.get("unit")
        if unit == "USD":
            return f"{value} USD"
        if unit == "ENUM":
            return str(value)
        if unit == "BOOL":
            return "true" if value is True else "false"
        return str(value)
    reason = str(metric.get("unknown_reason"))
    if key == "report.invoice_amount_usd" and reason == "INVOICE_ABSENT":
        return "not established — UNKNOWN (INVOICE_ABSENT)"
    return f"UNKNOWN ({reason})"


def _metric_cell_html(key: str, metric: Mapping[str, Any]) -> str:
    text = _metric_text(key, metric)
    if metric.get("state") == "KNOWN":
        return _esc(text)
    return f'<span class="unknown">{_esc(text)}</span>'


def _metrics_table(metrics: Mapping[str, Any]) -> str:
    rows: list[str] = []
    for key in CANONICAL_REPORT_METRIC_KEYS:
        metric = metrics.get(key)
        if not isinstance(metric, Mapping):
            continue
        rows.append(
            f'<tr id="metric-{_esc_attr(safe_anchor(key))}">'
            f"<td><code>{_esc(key)}</code></td><td>{_metric_cell_html(key, metric)}</td>"
            f"<td>{_esc(metric.get('unit'))}</td></tr>"
        )
    return (
        "<table><thead><tr><th>Metric key</th><th>Value / state</th>"
        "<th>Unit</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table>"
    )


def _binding_key_table(binding: Mapping[str, Any]) -> str:
    rows = "".join(
        f"<tr><th>{_esc(field)}</th><td><code>{_esc(binding.get(field))}</code></td></tr>"
        for field in (
            "tenant_id",
            "report_version_id",
            "source_manifest_sha256",
            "run_id",
            "scope",
            "billing_period_id",
            "origin",
        )
    )
    return f"<table><tbody>{rows}</tbody></table>"


def _not_projected_panel() -> str:
    items = "".join(
        f"<li><code>{_esc(key)}</code>: "
        '<span class="unknown">UNKNOWN (SOURCE_NOT_PROJECTED_IN_V1)</span> '
        '<span class="note">denominator not projected in v1; never zero or guessed</span></li>'
        for key in NOT_PROJECTED_IN_V1_METRICS
    )
    return (
        "<h2>NOT_PROJECTED_IN_V1 — explicit unknown denominators</h2>"
        '<p class="note">The following eight metrics are not projected by the v1 read '
        "model. They are shown as explicit unknown values rather than zero or a "
        "narrative estimate.</p>"
        f"<ul>{items}</ul>"
    )


def _pointer_banner(pointer_status: Any, *, stale_warning: Any = None) -> str:
    status = str(pointer_status)
    if status == "CURRENT":
        return f'<div class="banner">Pointer status: <strong>{_esc(status)}</strong></div>'
    stale = (
        '<div class="warn"><strong>STALE VERSION WARNING:</strong> pointer status '
        f"<code>{_esc(status)}</code>; stale_warning=<code>{_esc(bool(stale_warning))}</code>. "
        "This content applies only to its immutable version and declared scope.</div>"
    )
    return stale if status else _esc("")


def _incident_item_html(item: Mapping[str, Any]) -> str:
    raw_incident = item.get("incident")
    incident: Mapping[str, Any] = raw_incident if isinstance(raw_incident, Mapping) else item
    incident_id = str(incident.get("incident_id", ""))
    safe_href = _esc(_url_quote(incident_id, safe=""))
    return (
        f'<li><a href="/atlas/ui/incidents/{safe_href}">'
        f"<code>{_esc(incident_id)}</code></a> — "
        f"<strong>{_esc(item.get('non_billing_label', incident.get('non_billing_label')))}</strong> "
        "published_eligible=false</li>"
    )


def render_overview_page(
    *,
    tenant_id: str,
    anonymous: bool,
    origin_scope: str | None,
    metrics_doc: Mapping[str, Any] | None,
    incidents: Sequence[Mapping[str, Any]],
    reports: Sequence[Mapping[str, Any]],
    analyst_enabled: bool = False,
) -> str:
    scope_label = origin_scope or "ALL_TENANT_ORIGINS"
    raw_binding_doc: Mapping[str, Any] = {}
    if isinstance(metrics_doc, Mapping):
        candidate_binding = metrics_doc.get("binding_key")
        if isinstance(candidate_binding, Mapping):
            raw_binding_doc = candidate_binding
    raw_metrics_doc = metrics_doc.get("metrics") if isinstance(metrics_doc, Mapping) else {}
    overview_metrics: Mapping[str, Any] = (
        raw_metrics_doc if isinstance(raw_metrics_doc, Mapping) else {}
    )
    coverage_metric = overview_metrics.get("report.coverage_passed")
    coverage_value = coverage_metric.get("value") if isinstance(coverage_metric, Mapping) else None
    body: list[str] = [
        _nav_html(analyst_enabled=analyst_enabled),
        (
            f'<div class="banner"><strong>READ-ONLY</strong> Atlas overview — tenant '
            f"<code>{_esc(tenant_id)}</code>, origin scope "
            f"<code>{_esc(scope_label)}</code>, anonymous=<code>{_esc(anonymous)}</code>, "
            "<strong>SYNTHETIC</strong> data only.</div>"
        ),
        _caveat_strip(
            origin=raw_binding_doc.get("origin") or origin_scope,
            scope=raw_binding_doc.get("scope"),
            source_manifest_sha256=raw_binding_doc.get("source_manifest_sha256"),
            report_version_id=raw_binding_doc.get("report_version_id"),
            pointer_status=(
                metrics_doc.get("pointer_status") if isinstance(metrics_doc, Mapping) else None
            ),
            stale_warning=(
                metrics_doc.get("stale_warning") if isinstance(metrics_doc, Mapping) else None
            ),
            evidence_state=(
                metrics_doc.get("evidence_state") if isinstance(metrics_doc, Mapping) else None
            ),
            coverage_passed=coverage_value,
        ),
        "<h1>Atlas governed analytics overview</h1>",
    ]
    if metrics_doc is not None:
        raw_metrics = metrics_doc.get("metrics")
        metrics: Mapping[str, Any] = raw_metrics if isinstance(raw_metrics, Mapping) else {}
        raw_binding = metrics_doc.get("binding_key")
        binding: Mapping[str, Any] = raw_binding if isinstance(raw_binding, Mapping) else {}
        spend = metrics.get("report.known_provider_spend_usd", {})
        charge = metrics.get("report.customer_charge_usd", {})
        invoice = metrics.get("report.invoice_amount_usd", {})
        discrepancy = metrics.get("report.spend_vs_invoice_discrepancy_usd", {})
        body.extend(
            [
                "<h2>Version binding</h2>",
                _binding_key_table(binding),
                _pointer_banner(
                    metrics_doc.get("pointer_status"),
                    stale_warning=metrics_doc.get("stale_warning"),
                ),
                "<h2>Spend vs customer charge</h2>",
                "<table><tbody>",
                (
                    f"<tr><th>Confirmed provider spend (USD)</th><td>"
                    f"{_metric_cell_html('report.known_provider_spend_usd', spend)}</td></tr>"
                ),
                (
                    f"<tr><th>Policy-derived customer charge (USD)</th><td>"
                    f"{_metric_cell_html('report.customer_charge_usd', charge)}</td></tr>"
                ),
                "</tbody></table>",
                f'<p class="note">{_esc(_MARGIN_NOTE)}</p>',
                "<h2>Observed invoice and discrepancy</h2>",
                "<table><tbody>",
                (
                    f"<tr><th>Observed invoice</th><td>"
                    f"{_metric_cell_html('report.invoice_amount_usd', invoice)}</td></tr>"
                ),
                (
                    f"<tr><th>Spend vs invoice discrepancy</th><td>"
                    f"{_metric_cell_html('report.spend_vs_invoice_discrepancy_usd', discrepancy)}</td></tr>"
                ),
                "</tbody></table>",
                "<h2>Coverage counts and disclosure</h2>",
                "<table><tbody>",
                (
                    f"<tr><th>Coverage passed</th><td>"
                    f"{_metric_cell_html('report.coverage_passed', metrics.get('report.coverage_passed', {}))}</td></tr>"
                ),
                f"<tr><th>Evidence state</th><td><code>{_esc(metrics_doc.get('evidence_state'))}</code></td></tr>",
                (
                    f"<tr><th>Unresolved count</th><td>"
                    f"{_metric_cell_html('report.coverage.unresolved_count', metrics.get('report.coverage.unresolved_count', {}))}</td></tr>"
                ),
                (
                    f"<tr><th>Exclusion count</th><td>"
                    f"{_metric_cell_html('report.coverage.exclusion_count', metrics.get('report.coverage.exclusion_count', {}))}</td></tr>"
                ),
                (
                    f"<tr><th>Receipt count</th><td>"
                    f"{_metric_cell_html('report.coverage.receipt_count', metrics.get('report.coverage.receipt_count', {}))}</td></tr>"
                ),
                "</tbody></table>",
            ]
        )
    else:
        body.append("<p>No published report version is available for this scope.</p>")
    body.append(_not_projected_panel())

    incident_items = "".join(_incident_item_html(item) for item in incidents) or (
        "<li>No operator-approved incidents.</li>"
    )
    body.append(
        "<h2>Approved non-billing incidents</h2>"
        '<p class="note">Every item is <code>UNPUBLISHED_NON_BILLING_EVIDENCE</code> '
        "and <code>published_eligible=false</code>; incidents never contribute to report KPIs.</p>"
        f"<ul>{incident_items}</ul>"
    )

    report_items: list[str] = []
    for item in reports:
        version_id = str(
            item.get("report_version_id")
            or (
                item.get("report", {}).get("report_version_id")
                if isinstance(item.get("report"), Mapping)
                else ""
            )
        )
        safe_id = _esc(_url_quote(version_id, safe=""))
        report_items.append(
            f'<li><a href="/atlas/ui/reports/{safe_id}"><code>{_esc(version_id)}</code></a></li>'
        )
    picker = "".join(report_items) or "<li>No report versions available.</li>"
    body.append(
        "<h2>Version comparison picker</h2>"
        f"<ul>{picker}</ul>"
        '<p class="note">Open a report detail page to compare immutable versions side by side.'
        "</p>"
    )
    return _doc("Atlas overview", "".join(body))


def render_report_detail_page(
    *, metrics_doc: Mapping[str, Any], analyst_enabled: bool = False
) -> str:
    binding = metrics_doc.get("binding_key", {})
    version_id = str(binding.get("report_version_id", ""))
    safe_id = _esc(_url_quote(version_id, safe=""))
    metrics = metrics_doc.get("metrics", {})
    pointer_status = metrics_doc.get("pointer_status")
    raw_coverage = metrics.get("report.coverage_passed")
    coverage_value = raw_coverage.get("value") if isinstance(raw_coverage, Mapping) else None
    body: list[str] = [
        _nav_html(analyst_enabled=analyst_enabled, report_version_id=version_id),
        (
            f'<div class="banner"><strong>READ-ONLY</strong> immutable report version '
            f"<code>{_esc(version_id)}</code>.</div>"
        ),
        _caveat_strip(
            origin=binding.get("origin"),
            scope=binding.get("scope"),
            source_manifest_sha256=binding.get("source_manifest_sha256"),
            report_version_id=version_id,
            pointer_status=pointer_status,
            stale_warning=metrics_doc.get("stale_warning"),
            evidence_state=metrics_doc.get("evidence_state"),
            coverage_passed=coverage_value,
        ),
        f"<h1>Report version {_esc(version_id)}</h1>",
        _pointer_banner(pointer_status, stale_warning=metrics_doc.get("stale_warning")),
        "<h2>Binding key</h2>",
        _binding_key_table(binding),
        "<h2>Governed KPI metrics</h2>",
        _metrics_table(metrics),
        "<h2>Coverage, exclusions and unknown disclosure</h2>",
        "<table><tbody>",
        (
            f"<tr><th>Coverage passed</th><td>"
            f"{_metric_cell_html('report.coverage_passed', metrics.get('report.coverage_passed', {}))}</td></tr>"
        ),
        f"<tr><th>Evidence state</th><td><code>{_esc(metrics_doc.get('evidence_state'))}</code></td></tr>",
        (
            f"<tr><th>Unresolved</th><td>"
            f"{_metric_cell_html('report.coverage.unresolved_count', metrics.get('report.coverage.unresolved_count', {}))}</td></tr>"
        ),
        (
            f"<tr><th>Exclusion</th><td>"
            f"{_metric_cell_html('report.coverage.exclusion_count', metrics.get('report.coverage.exclusion_count', {}))}</td></tr>"
        ),
        (
            f"<tr><th>Receipt</th><td>"
            f"{_metric_cell_html('report.coverage.receipt_count', metrics.get('report.coverage.receipt_count', {}))}</td></tr>"
        ),
        "</tbody></table>",
        _not_projected_panel(),
        (
            '<p class="note">Cross-links: '
            f'<a href="/atlas/ui/reports/{safe_id}">Governed KPI Mart</a> · '
            f'<a href="/atlas/ui/reports/{safe_id}/trace">Evidence Capsule</a> · '
            "Core Read API Reference (read-only upstream path): "
            f"<code>/v1/reports/{_esc(version_id)}</code></p>"
        ),
        f'<p><a href="/atlas/ui/reports/{safe_id}/trace">Drill down into the evidence graph</a></p>',
    ]
    return _doc(f"Atlas report {version_id}", "".join(body))


def _comparison_sidebar(
    label: str,
    side: Mapping[str, Any],
    deltas: Mapping[str, Mapping[str, Any]],
) -> str:
    binding = side.get("binding_key", {})
    metrics = side.get("metrics", {})
    rows: list[str] = []
    for key in CANONICAL_REPORT_METRIC_KEYS:
        metric = metrics.get(key)
        if not isinstance(metric, Mapping):
            continue
        delta_html = "—"
        if key in deltas:
            delta_html = _esc(deltas[key].get("delta"))
        rows.append(
            f"<tr><td><code>{_esc(key)}</code></td>"
            f"<td>{_metric_cell_html(key, metric)}</td><td>{delta_html}</td></tr>"
        )
    return (
        f"<h2>{_esc(label)}</h2>"
        + _pointer_banner(side.get("pointer_status"), stale_warning=side.get("stale_warning"))
        + _binding_key_table(binding)
        + "<table><thead><tr><th>Metric key</th><th>Value / state</th>"
        "<th>Exact Decimal delta (right - left)</th></tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table>"
    )


def render_compare_page(*, comparison: Mapping[str, Any], analyst_enabled: bool = False) -> str:
    left = comparison.get("left", {})
    right = comparison.get("right", {})
    deltas = comparison.get("deltas", {})
    if not isinstance(left, Mapping):
        left = {}
    if not isinstance(right, Mapping):
        right = {}
    if not isinstance(deltas, Mapping):
        deltas = {}
    left_binding = left.get("binding_key") if isinstance(left.get("binding_key"), Mapping) else {}
    unavailable = comparison.get("delta_unavailable_metrics", [])
    unavailable_html = (
        ", ".join(f"<code>{_esc(key)}</code>" for key in unavailable) or "<em>none</em>"
    )
    body = (
        _nav_html(analyst_enabled=analyst_enabled)
        + _caveat_strip(
            origin=left_binding.get("origin"),
            scope=left_binding.get("scope"),
            source_manifest_sha256=left_binding.get("source_manifest_sha256"),
            report_version_id=left_binding.get("report_version_id"),
            pointer_status=left.get("pointer_status"),
            stale_warning=left.get("stale_warning"),
            evidence_state=left.get("evidence_state"),
            coverage_passed=(
                left.get("metrics", {}).get("report.coverage_passed", {}).get("value")
                if isinstance(left.get("metrics"), Mapping)
                and isinstance(left.get("metrics", {}).get("report.coverage_passed"), Mapping)
                else None
            ),
        )
        + '<div class="banner"><strong>READ-ONLY EXPLICIT CROSS_VERSION COMPARISON</strong> — '
        "each column applies only to its own immutable report version and declared scope."
        "</div>"
        "<h1>Cross-version comparison</h1>"
        f'<p class="note">{_esc(comparison.get("disclosure"))}</p>'
        f'<p class="note">Delta definition: {_esc(comparison.get("delta_definition"))}</p>'
        f"<div><h2>Side-by-side version detail</h2>{_comparison_sidebar('Left version', left, deltas)}"
        f"{_comparison_sidebar('Right version', right, deltas)}</div>"
        "<h2>Explicit cross-version disclosure</h2>"
        f'<p class="note">{_esc(comparison.get("disclosure"))}</p>'
        "<h2>Metrics without a comparable delta</h2>"
        f"<p>{unavailable_html}</p>"
    )
    return _doc("Atlas cross-version comparison", body)


def render_incident_detail_page(
    *, incident: Mapping[str, Any], analyst_enabled: bool = False
) -> str:
    raw_record = incident.get("incident")
    record: Mapping[str, Any] = raw_record if isinstance(raw_record, Mapping) else incident
    incident_id = str(record.get("incident_id", ""))
    slice_rows = "".join(
        "<tr>"
        f"<td>{_esc(entry.get('case_id'))}</td>"
        f"<td><code>{_esc(entry.get('field'))}</code></td>"
        f"<td><code>{_esc(entry.get('origin'))}</code></td>"
        f"<td>{_esc(entry.get('left_value'))}</td>"
        f"<td>{_esc(entry.get('right_value'))}</td>"
        "</tr>"
        for entry in record.get("sanitized_slice", [])
        if isinstance(entry, Mapping)
    )
    analyst_links = ""
    if analyst_enabled:
        quoted_inc = _url_quote(incident_id, safe="")
        question = _url_quote(_CURATED_INCIDENT_QUESTION, safe="")
        analyst_links = (
            '<p class="note">Read-only analyst links: '
            f'<a href="/atlas/ui/incidents/{_esc(quoted_inc)}/draft">Read-only incident draft</a> · '
            f'<a href="/atlas/ui/investigate?incident_id={_esc(quoted_inc)}'
            f'&amp;question={_esc(question)}">Investigate this incident</a></p>'
        )
    body = (
        _nav_html(analyst_enabled=analyst_enabled, incident_id=incident_id)
        + _caveat_strip(
            origin=record.get("origin"),
            scope=record.get("scope"),
            source_manifest_sha256=record.get("source_manifest_sha256"),
            incident_id=incident_id,
            pointer_status="UNKNOWN",
            evidence_state=record.get("comparison_status"),
            coverage_passed=None,
        )
        + f'<div class="warn"><strong>{_esc(incident.get("non_billing_label", record.get("non_billing_label")))}</strong> '
        "(<code>published_eligible=false</code>). This operator-approved incident summary is "
        "non-billing diagnostic evidence and never a published report.</div>"
        f"<h1>Incident <code>{_esc(incident_id)}</code></h1>"
        f"{analyst_links}"
        "<table><tbody>"
        f"<tr><th>Scope</th><td>{_esc(record.get('scope'))}</td></tr>"
        f"<tr><th>Origin</th><td><code>{_esc(record.get('origin'))}</code></td></tr>"
        f"<tr><th>Comparison status</th><td><code>{_esc(record.get('comparison_status'))}</code></td></tr>"
        f"<tr><th>Business verdict</th><td><code>{_esc(record.get('business_verdict'))}</code></td></tr>"
        f"<tr><th>Diff digest</th><td><code>{_esc(record.get('diff_digest'))}</code></td></tr>"
        f"<tr><th>Affected business keys</th><td><code>"
        f"{_esc(', '.join(str(item) for item in record.get('affected_business_keys', [])))}</code></td></tr>"
        f"<tr><th>Coverage reasons</th><td><code>"
        f"{_esc('; '.join(str(item) for item in record.get('coverage_reasons', [])))}</code></td></tr>"
        f"<tr><th>Redacted references</th><td><code>"
        f"{_esc(', '.join(str(item) for item in record.get('redacted_references', [])))}</code></td></tr>"
        f"<tr><th>Summary note</th><td>{_esc(record.get('summary_note'))}</td></tr>"
        "</tbody></table>"
        "<h2>Sanitized comparison slice</h2>"
        "<table><thead><tr><th>Case</th><th>Field</th><th>Origin</th><th>Left</th>"
        f"<th>Right</th></tr></thead><tbody>{slice_rows}</tbody></table>"
    )
    return _doc(f"Atlas incident {incident_id}", body)


def render_trace_page(*, capsule: Mapping[str, Any], analyst_enabled: bool = False) -> str:
    nodes = capsule.get("nodes", [])
    edges = capsule.get("edges", [])
    source_refs = capsule.get("source_refs", [])
    binding = capsule.get("binding_key", {})

    def nodes_section(node_type: str) -> str:
        rows: list[str] = []
        for node in nodes:
            if not isinstance(node, Mapping) or node.get("node_type") != node_type:
                continue
            details = []
            for key in sorted(node):
                if key in {"node_id", "node_type"}:
                    continue
                details.append(f"<code>{_esc(key)}={_esc(node[key])}</code>")
            rows.append(
                f"<li><code>{_esc(node.get('node_id'))}</code> — " + " ".join(details) + "</li>"
            )
        return f"<h2>{_esc(node_type)} nodes</h2><ul>{''.join(rows)}</ul>"

    edge_rows = "".join(
        f"<tr><td><code>{_esc(edge.get('from_node_id'))}</code></td>"
        f"<td><code>{_esc(edge.get('relation'))}</code></td>"
        f"<td><code>{_esc(edge.get('to_node_id'))}</code></td></tr>"
        for edge in edges
        if isinstance(edge, Mapping)
    )
    ref_rows = "".join(
        f'<tr id="source-ref-{_esc_attr(index)}">'
        f"<td><code>{_esc(ref.get('source_ref'))}</code></td>"
        f"<td><code>{_esc(ref.get('source_kind'))}</code></td>"
        f"<td><code>{_esc(ref.get('source_manifest_sha256'))}</code></td>"
        f"<td><code>{_esc(ref.get('scope'))}</code></td>"
        "</tr>"
        for index, ref in enumerate(source_refs)
        if isinstance(ref, Mapping)
    )
    version_id = binding.get("report_version_id")
    body = (
        _nav_html(analyst_enabled=analyst_enabled, report_version_id=str(version_id or ""))
        + _caveat_strip(
            origin=binding.get("origin"),
            scope=binding.get("scope"),
            source_manifest_sha256=binding.get("source_manifest_sha256"),
            report_version_id=version_id,
            pointer_status=capsule.get("pointer_status"),
            stale_warning=capsule.get("stale_warning"),
            evidence_state=capsule.get("evidence_state"),
            coverage_passed=capsule.get("coverage_passed"),
        )
        + '<div class="banner"><strong>READ-ONLY</strong> evidence graph lineage: '
        "KPI -&gt; REPORT_VERSION -&gt; COVERAGE_CUT -&gt; SOURCE_REF -&gt; POINTER_LINEAGE.</div>"
        f"<h1>Evidence trace for <code>{_esc(version_id)}</code></h1>"
        f'<p class="note">Redaction note: {_esc(capsule.get("redaction_note"))}. '
        f"Pointer status: <code>{_esc(capsule.get('pointer_status'))}</code>. "
        f"Evidence state: <code>{_esc(capsule.get('evidence_state'))}</code>. "
        f"Coverage passed: <code>{_esc(capsule.get('coverage_passed'))}</code>.</p>"
        + _binding_key_table(binding)
        + nodes_section("KPI")
        + nodes_section("REPORT_VERSION")
        + nodes_section("COVERAGE_CUT")
        + nodes_section("SOURCE_REF")
        + nodes_section("POINTER_LINEAGE")
        + "<h2>Directed lineage edges</h2>"
        "<table><thead><tr><th>From</th><th>Relation</th><th>To</th></tr></thead><tbody>"
        + edge_rows
        + "</tbody></table>"
        + "<h2>Sanitized source references</h2>"
        "<table><thead><tr><th>Source ref</th><th>Kind</th><th>Manifest SHA-256</th>"
        "<th>Scope</th></tr></thead><tbody>" + ref_rows + "</tbody></table>"
    )
    return _doc("Atlas evidence trace", body)


def _report_deep_links(report_version_id: Any, metric_key: Any = None) -> str:
    if not isinstance(report_version_id, str) or not report_version_id.strip():
        return ""
    quoted_rv = _url_quote(report_version_id, safe="")
    mart_href = f"/atlas/ui/reports/{quoted_rv}"
    if isinstance(metric_key, str) and metric_key.strip():
        mart_href = f"{mart_href}#metric-{safe_anchor(metric_key)}"
    trace_href = f"/atlas/ui/reports/{quoted_rv}/trace"
    return (
        f'<a href="{_esc(mart_href)}">Governed KPI Mart</a> · '
        f'<a href="{_esc(trace_href)}">Evidence Capsule / Trace</a> · '
        f"<code>/v1/reports/{_esc(report_version_id)}</code> "
        "(upstream Core read-only)"
    )


def _incident_deep_links(incident_id: Any) -> str:
    if not isinstance(incident_id, str) or not incident_id.strip():
        return ""
    quoted_inc = _url_quote(incident_id, safe="")
    return (
        f'<a href="/atlas/ui/incidents/{_esc(quoted_inc)}">Incident</a> · '
        f'<a href="/atlas/ui/incidents/{_esc(quoted_inc)}/draft">Incident draft</a>'
    )


def _resolve_investigate_origin(
    result: Mapping[str, Any] | None, context_map: Mapping[str, Any]
) -> str:
    if isinstance(result, Mapping):
        answer = result.get("answer")
        if isinstance(answer, Mapping):
            citations = answer.get("citations")
            if isinstance(citations, (list, tuple)):
                for citation in citations:
                    if not isinstance(citation, Mapping):
                        continue
                    origin = citation.get("origin")
                    if isinstance(origin, str) and origin.strip():
                        return origin
    for key in ("origin", "scope_origin"):
        value = context_map.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return "UNKNOWN"


def _trace_summary_html(trace: Mapping[str, Any]) -> str:
    node_path = trace.get("node_path", [])
    if isinstance(node_path, (list, tuple)):
        nodes_html = " -&gt; ".join(_safe_text(node) for node in node_path) or "none"
    else:
        nodes_html = _safe_text(node_path)
    tool_rows: list[str] = []
    raw_tool_calls = trace.get("tool_calls", [])
    if isinstance(raw_tool_calls, (list, tuple)):
        for index, call in enumerate(raw_tool_calls):
            if not isinstance(call, Mapping):
                continue
            tool_rows.append(
                "<tr>"
                f"<td>{_esc(index)}</td>"
                f"<td><code>{_safe_text(call.get('tool'))}</code></td>"
                f"<td><code>{_safe_text(call.get('status'))}</code></td>"
                "</tr>"
            )
    tools_html = (
        "<table><thead><tr><th>#</th><th>Tool</th><th>Status</th></tr></thead><tbody>"
        + "".join(tool_rows)
        + "</tbody></table>"
        if tool_rows
        else "<p>No tool calls.</p>"
    )
    return (
        "<h2>Sanitized execution trace summary</h2>"
        f'<p class="note">Node sequence: <code>{nodes_html}</code>. '
        "<code>redacted=true</code> <code>raw_prompts_exposed=false</code> "
        "<code>raw_secrets_exposed=false</code>.</p>"
        f"{tools_html}"
    )


def render_investigate_page(
    *,
    tenant_id: str,
    reports: Sequence[Mapping[str, Any]] = (),
    incidents: Sequence[Mapping[str, Any]] = (),
    result: Mapping[str, Any] | None = None,
    ai_enabled: bool = False,
    analyst_enabled: bool = True,
    context: Mapping[str, Any] | None = None,
) -> str:
    context_map: Mapping[str, Any] = context if isinstance(context, Mapping) else {}
    body: list[str] = [
        _nav_html(analyst_enabled=analyst_enabled),
        _caveat_strip(
            origin=_resolve_investigate_origin(result, context_map),
            scope=context_map.get("scope"),
            report_version_id=context_map.get("report_version_id"),
            incident_id=context_map.get("incident_id"),
            pointer_status=context_map.get("pointer_status"),
            evidence_state=context_map.get("evidence_state"),
            coverage_passed=context_map.get("coverage_passed"),
        ),
        "<h1>Atlas AI Investigation (read-only)</h1>",
    ]
    if result is None:
        body.append(
            f'<p class="note">Tenant <code>{_esc(tenant_id)}</code>. Choose a scoped '
            "report version or approved incident to launch a read-only investigation. "
            "All links are static GET links.</p>"
        )
        report_items: list[str] = []
        for item in reports:
            version_id = str(item.get("report_version_id") or "")
            if not version_id:
                report = item.get("report")
                if isinstance(report, Mapping):
                    version_id = str(report.get("report_version_id") or "")
            if not version_id:
                continue
            quoted_rv = _esc(_url_quote(version_id, safe=""))
            question = _esc(_url_quote(_CURATED_SPEND_QUESTION, safe=""))
            report_items.append(
                f"<li><code>{_esc(version_id)}</code> — "
                f'<a href="/atlas/ui/reports/{quoted_rv}">Governed KPI Mart</a> · '
                f'<a href="/atlas/ui/reports/{quoted_rv}/trace">Evidence Capsule</a> · '
                f'<a href="/atlas/ui/investigate?question={question}'
                f"&amp;report_version_id={quoted_rv}"
                '&amp;metric_key=report.known_provider_spend_usd">Investigate spend</a></li>'
            )
        body.append(
            "<h2>Scoped report versions</h2>"
            f"<ul>{''.join(report_items) or '<li>No report versions available.</li>'}</ul>"
        )
        incident_items: list[str] = []
        for item in incidents:
            raw_incident = item.get("incident")
            incident = raw_incident if isinstance(raw_incident, Mapping) else item
            incident_id = str(incident.get("incident_id") or item.get("incident_id") or "")
            if not incident_id:
                continue
            quoted_inc = _esc(_url_quote(incident_id, safe=""))
            question = _esc(_url_quote(_CURATED_INCIDENT_QUESTION, safe=""))
            incident_items.append(
                f"<li><code>{_esc(incident_id)}</code> — "
                f'<a href="/atlas/ui/incidents/{quoted_inc}">Incident detail</a> · '
                f'<a href="/atlas/ui/incidents/{quoted_inc}/draft">Incident draft</a> · '
                f'<a href="/atlas/ui/investigate?incident_id={quoted_inc}'
                f'&amp;question={question}">Investigate incident</a></li>'
            )
        body.append(
            "<h2>Approved non-billing incidents</h2>"
            f"<ul>{''.join(incident_items) or '<li>No approved incidents available.</li>'}</ul>"
        )
        return _doc("Atlas AI Investigation", "".join(body))

    raw_answer = result.get("answer")
    answer: Mapping[str, Any] = raw_answer if isinstance(raw_answer, Mapping) else {}
    raw_trace = result.get("trace")
    trace: Mapping[str, Any] = raw_trace if isinstance(raw_trace, Mapping) else {}
    raw_status = str(answer.get("status") or "UNKNOWN")
    status_label = {
        "ANSWERED": "GROUNDED",
        "ABSTAINED": "ABSTAINED",
        "REFUSED": "REFUSED",
    }.get(raw_status, raw_status)
    abstention_reason = answer.get("abstention_reason")
    raw_model = answer.get("model")
    model: Mapping[str, Any] = raw_model if isinstance(raw_model, Mapping) else {}
    raw_usage = answer.get("usage")
    usage: Mapping[str, Any] = raw_usage if isinstance(raw_usage, Mapping) else {}
    raw_disclosure = answer.get("disclosure")
    disclosure: Mapping[str, Any] = raw_disclosure if isinstance(raw_disclosure, Mapping) else {}
    usd_cost = _safe_text(str(usage.get("usd_cost") or "0.00"))
    cache_hit = bool(result.get("cache_hit", False))
    body.append(
        "<table><tbody>"
        f"<tr><th>Answer status</th><td><strong>{_esc(status_label)}</strong> "
        f"(<code>answer.status={_safe_text(raw_status)}</code>)</td></tr>"
        f"<tr><th>Abstention reason</th><td><code>abstention_reason={_safe_text(abstention_reason if abstention_reason is not None else 'NONE')}</code></td></tr>"
        f"<tr><th>Mode</th><td><code>ai_enabled={'true' if ai_enabled else 'false'}</code> "
        f"<code>usd_cost={usd_cost}</code> <code>cache_hit={'true' if cache_hit else 'false'}</code></td></tr>"
        f"<tr><th>Model</th><td><code>model_id={_safe_text(model.get('model_id'))}</code></td></tr>"
        "</tbody></table>"
        f'<p id="answer-text"><strong>Answer:</strong> {_safe_text(answer.get("answer_text"))}</p>'
    )
    limitations_raw = disclosure.get("limitations", [])
    limitations = (
        [item for item in limitations_raw if isinstance(item, (str, int, float))]
        if isinstance(limitations_raw, (list, tuple))
        else []
    )
    limitations_html = "".join(f"<li>{_safe_text(item)}</li>" for item in limitations)
    body.append(
        "<h2>Explicit limitations and caveats</h2>"
        f"<ul>{limitations_html or '<li>No limitations list supplied.</li>'}</ul>"
    )

    claims_raw = answer.get("claims", [])
    citations_raw = answer.get("citations", [])
    citations: dict[str, Mapping[str, Any]] = {}
    if isinstance(citations_raw, (list, tuple)):
        for citation in citations_raw:
            if isinstance(citation, Mapping) and isinstance(citation.get("citation_id"), str):
                citations[str(citation["citation_id"])] = citation
    stale_seen = False
    rows: list[str] = []
    row_index = 0
    iteration = list(claims_raw) if isinstance(claims_raw, (list, tuple)) else []
    for claim in iteration:
        if not isinstance(claim, Mapping):
            continue
        citation_ids = claim.get("citation_ids", [])
        resolved_ids = (
            [str(item) for item in citation_ids if isinstance(item, (str, int))]
            if isinstance(citation_ids, (list, tuple))
            else []
        )
        if not resolved_ids:
            resolved_ids = [""]
        for citation_id in resolved_ids:
            citation = citations.get(citation_id, {})
            if not isinstance(citation, Mapping):
                citation = {}
            report_version_id = citation.get("report_version_id")
            metric_key = claim.get("metric_key")
            pointer_status = str(citation.get("pointer_status") or "UNKNOWN")
            pointer_upper = pointer_status.upper()
            published_report_citation = (
                citation.get("source_kind") == "PUBLISHED_REPORT"
                or bool(report_version_id)
                or pointer_upper in {"SUPERSEDED", "NOT_CURRENT_VERSION", "STALE", "ROLLED_BACK"}
            )
            stale = published_report_citation and pointer_upper != "CURRENT"
            claim_incident_id: Any = (
                citation.get("incident_id")
                or claim.get("incident_id")
                or context_map.get("incident_id")
            )
            business_key = (
                citation.get("business_key") or claim.get("business_key") or metric_key or "n/a"
            )
            stale_html = (
                '<div class="warn"><strong>STALE VERSION WARNING:</strong> pointer '
                f"status <code>{_esc(pointer_status)}</code> is not CURRENT; this claim "
                "applies only to its immutable report version and declared scope.</div>"
                if stale
                else ""
            )
            if stale:
                stale_seen = True
            row_index += 1
            report_links = _report_deep_links(report_version_id, metric_key)
            incident_links = _incident_deep_links(claim_incident_id)
            link_fragments = [fragment for fragment in (report_links, incident_links) if fragment]
            deep_links_html = " · ".join(link_fragments) if link_fragments else "—"
            rows.append(
                f'<tr id="claim-{row_index}">'
                f"<td><code>{_safe_text(claim.get('claim_id'))}</code></td>"
                f"<td><code>{_safe_text(claim.get('claim_type'))}</code></td>"
                f"<td><code>{_safe_text(metric_key)}</code></td>"
                f"<td>{_safe_text(claim.get('metric_value'))}</td>"
                f"<td><code>{_safe_text(claim.get('metric_unit'))}</code></td>"
                f"<td><code>{_safe_text(claim.get('source_tool'))}</code></td>"
                f"<td><code>{_safe_text(citation_id)}</code></td>"
                f"<td><code>{_safe_text(report_version_id)}</code></td>"
                f"<td><code>{_safe_text(citation.get('source_manifest_sha256'))}</code></td>"
                f"<td><code>{_safe_text(citation.get('scope'))}</code></td>"
                f"<td><code>{_safe_text(citation.get('origin'))}</code></td>"
                f"<td><code>{_safe_text(pointer_status)}</code></td>"
                f"<td><code>{_safe_text(business_key)}</code></td>"
                f"<td>{deep_links_html}</td>"
                f"<td>{stale_html}</td>"
                "</tr>"
            )
    if stale_seen:
        body.append(
            '<div class="warn"><strong>STALE VERSION WARNING:</strong> one or more '
            "citations are not CURRENT; values apply only to their immutable report "
            "version and declared scope.</div>"
        )
    table = (
        "<h2>Claim-to-evidence drill-down</h2>"
        "<table><thead><tr>"
        "<th>Claim</th><th>claim_type</th><th>metric_key</th><th>metric_value</th>"
        "<th>metric_unit</th><th>source_tool</th><th>citation_id</th>"
        "<th>report_version_id</th><th>source_manifest_sha256</th><th>scope</th>"
        "<th>origin</th><th>pointer_status</th><th>business_key</th><th>Deep links</th>"
        "<th>Stale version warning</th>"
        "</tr></thead><tbody>" + "".join(rows) + "</tbody></table>"
    )
    body.append(table)
    body.append(_trace_summary_html(trace))
    return _doc("Atlas AI Investigation", "".join(body))


def _collect_report_versions(value: Any, found: set[str] | None = None) -> list[str]:
    if found is None:
        found = set()
    if isinstance(value, Mapping):
        candidate = value.get("report_version_id")
        if isinstance(candidate, str) and candidate.strip():
            found.add(candidate)
        for nested in value.values():
            _collect_report_versions(nested, found)
    elif isinstance(value, (list, tuple)):
        for nested in value:
            _collect_report_versions(nested, found)
    return sorted(found)


def render_incident_draft_page(
    *,
    draft: Mapping[str, Any],
    trace: Mapping[str, Any] | None = None,
    analyst_enabled: bool = True,
) -> str:
    incident_id = str(draft.get("incident_id", ""))
    raw_impact = draft.get("impact_scope")
    impact: Mapping[str, Any] = raw_impact if isinstance(raw_impact, Mapping) else {}
    raw_sources = draft.get("sources_and_evidence")
    sources = raw_sources if isinstance(raw_sources, (list, tuple)) else []
    raw_hypotheses = draft.get("root_cause_hypotheses")
    hypotheses = raw_hypotheses if isinstance(raw_hypotheses, (list, tuple)) else []
    raw_timeline = draft.get("timeline")
    timeline = raw_timeline if isinstance(raw_timeline, (list, tuple)) else []
    raw_unknowns = draft.get("unknowns_and_limitations")
    unknowns = raw_unknowns if isinstance(raw_unknowns, (list, tuple)) else []
    raw_known_values = impact.get("known_tool_values")
    known_values = raw_known_values if isinstance(raw_known_values, (list, tuple)) else []
    raw_trace = trace if isinstance(trace, Mapping) else draft.get("trace_export")
    trace_map: Mapping[str, Any] = raw_trace if isinstance(raw_trace, Mapping) else {}
    quoted_inc = _esc(_url_quote(incident_id, safe=""))
    body: list[str] = [
        _nav_html(analyst_enabled=analyst_enabled, incident_id=incident_id),
        _caveat_strip(
            origin=impact.get("origin"),
            scope=impact.get("scope"),
            source_manifest_sha256=impact.get("source_manifest_sha256"),
            incident_id=incident_id,
            pointer_status="UNKNOWN",
            evidence_state=draft.get("non_billing_label"),
            coverage_passed=None,
        ),
        (
            '<div class="warn"><strong>UNPUBLISHED_NON_BILLING_EVIDENCE</strong> — '
            "<code>draft_only=true</code>, <code>published_eligible=false</code>, "
            "<code>not_primary_evidence=true</code>. This read-only draft is not primary "
            "published evidence and never changes financial state.</div>"
        ),
        f"<h1>Incident draft for <code>{_esc(incident_id)}</code></h1>",
        f'<p><a href="/atlas/ui/incidents/{quoted_inc}">Back to incident detail</a></p>',
    ]
    report_versions = _collect_report_versions(draft)
    if report_versions:
        report_links = " · ".join(
            link for link in (_report_deep_links(rv) for rv in report_versions) if link
        )
        if report_links:
            body.append(f"<p>Cited report pages: {report_links}</p>")
    timeline_rows = "".join(
        "<tr>"
        f"<td><code>{_safe_text(event.get('event'))}</code></td>"
        f"<td><code>{_safe_text(event.get('at'))}</code></td>"
        f"<td>{_safe_text(event.get('summary'))}</td>"
        "</tr>"
        for event in timeline
        if isinstance(event, Mapping)
    )
    body.append(
        "<h2>Timeline</h2>"
        "<table><thead><tr><th>Event</th><th>At</th><th>Summary</th></tr></thead><tbody>"
        f"{timeline_rows}</tbody></table>"
    )
    hypothesis_items = "".join(
        "<li><code>"
        + _safe_text(hypothesis.get("hypothesis_id") or "H")
        + "</code> <strong><code>HYPOTHESIS</code></strong> — "
        + _safe_text(hypothesis.get("text"))
        + "</li>"
        for hypothesis in hypotheses
        if isinstance(hypothesis, Mapping)
    )
    body.append(
        "<h2>Root cause hypotheses (HYPOTHESIS only)</h2>"
        f"<ul>{hypothesis_items or '<li>No hypotheses supplied.</li>'}</ul>"
    )
    known_rows = "".join(
        "<tr>"
        f"<td><code>{_safe_text(entry.get('metric_key'))}</code></td>"
        f"<td>{_safe_text(entry.get('value'))}</td>"
        f"<td><code>{_safe_text(entry.get('unit'))}</code></td>"
        f"<td><code>{_safe_text(entry.get('source_tool'))}</code></td>"
        f"<td><code>{_safe_text(entry.get('side'))}</code></td>"
        "</tr>"
        for entry in known_values
        if isinstance(entry, Mapping)
    )
    affected = impact.get("affected_business_keys", [])
    affected_html = (
        ", ".join(_safe_text(item) for item in affected)
        if isinstance(affected, (list, tuple))
        else _safe_text(affected)
    )
    body.append(
        "<h2>Impact scope and exact tool-sourced numbers</h2>"
        "<table><tbody>"
        f"<tr><th>scope</th><td><code>{_safe_text(impact.get('scope'))}</code></td></tr>"
        f"<tr><th>billing_period_id</th><td><code>{_safe_text(impact.get('billing_period_id'))}</code></td></tr>"
        f"<tr><th>origin</th><td><code>{_safe_text(impact.get('origin'))}</code></td></tr>"
        f"<tr><th>source_manifest_sha256</th><td><code>{_safe_text(impact.get('source_manifest_sha256'))}</code></td></tr>"
        f"<tr><th>affected_business_keys</th><td><code>{affected_html}</code></td></tr>"
        "</tbody></table>"
        "<table><thead><tr><th>Tool metric key</th><th>Exact value</th><th>Unit</th>"
        f"<th>Source tool</th><th>Side</th></tr></thead><tbody>{known_rows}</tbody></table>"
    )
    source_rows = "".join(
        "<tr>"
        f"<td><code>{_safe_text(entry.get('source_kind'))}</code></td>"
        f"<td><code>{_safe_text(entry.get('source_ref'))}</code></td>"
        f"<td><code>{_safe_text(entry.get('trust_level'))}</code></td>"
        "</tr>"
        for entry in sources
        if isinstance(entry, Mapping)
    )
    body.append(
        "<h2>Sources and evidence</h2>"
        "<table><thead><tr><th>Kind</th><th>Source ref</th><th>Trust level</th></tr></thead>"
        f"<tbody>{source_rows}</tbody></table>"
    )
    unknown_items = "".join(f"<li>{_safe_text(item)}</li>" for item in unknowns)
    body.append(
        "<h2>Unknowns and limitations</h2>"
        f"<ul>{unknown_items or '<li>No unknowns list supplied.</li>'}</ul>"
    )
    body.append(_trace_summary_html(trace_map))
    return _doc(f"Atlas incident draft {incident_id}", "".join(body))


def render_error_page(*, status_code: int, code: str) -> str:
    body = (
        '<div class="warn"><strong>READ-ONLY</strong> request could not be served.</div>'
        f"<h1>Error {_esc(status_code)}</h1><p><code>{_esc(code)}</code></p>"
    )
    return _doc("Atlas error", body)
