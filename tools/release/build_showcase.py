"""Deterministic, offline, static USD 0 showcase generator (WAVE-18A 18.3).

Builds a self-contained static HTML portal strictly outside the repository:
real Lite MP-004 HTML reports, read-only Atlas pages captured in-process via
ASGI transport, the 13-step E2E capstone walkthrough JSON, Core benchmark PNG
charts, and a deterministic SHA-256 manifest. Zero network calls, zero external
CDNs, strict CSP on every HTML page, and zero secrets in output.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import html
import json
import re
import sys
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import quote as url_quote

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Imports below follow the repository-root sys.path setup so the script works
# when invoked directly as `python -B tools/release/build_showcase.py`.
import httpx

from products.atlas.analyst_graph import IncidentAnalyst
from products.atlas.app import create_atlas_app
from products.atlas.auth import AtlasAuthConfig
from products.atlas.cache import VersionedAnswerCache
from products.atlas.capstone_demo import (
    MP004_CAPSTONE_TENANT,
    MP004_CAPSTONE_TOKEN,
    MP004_INCIDENT_TIMEOUT,
    MP004_REPORT_V1,
    _CapstoneFixtureClient,
    run_unified_e2e_walkthrough,
)
from products.atlas.mart import AtlasKpiMart
from products.atlas.openrouter import load_pinned_allowlist
from products.atlas.telemetry import ToolMetricsCollector
from products.atlas.tools import AtlasToolRegistry
from products.lite.playground import SCENARIOS
from products.lite.sdk import audit_local

MANIFEST_NAME = "showcase_manifest.json"
MANIFEST_SCHEMA_VERSION = "meterproof.wave18_showcase_manifest.v1"
TRACE_SHA256 = "b5a465f401bf969e815db51e43988c3ebb28719c388ae7f5e2ace93bf99dec12"
SYNTHETIC_BANNER = "SYNTHETIC DEMO — READ-ONLY — NO PUBLIC BACKEND"
INDEX_BANNER = "SYNTHETIC DEMO — READ-ONLY STATIC SHOWCASE (USD 0/month, NO PUBLIC BACKEND)"
SHOWCASE_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:; "
    "form-action 'none'; base-uri 'none'"
)
SHOWCASE_CSP_META = f'<meta http-equiv="Content-Security-Policy" content="{SHOWCASE_CSP}">'
SPEND_QUESTION = "What is the confirmed provider spend for this declared report scope?"
INCIDENT_QUESTION = "Summarize the approved incident for the declared scope."
CHARTS = (
    "streaming_latency_throughput.png",
    "streaming_backpressure_checkpoint.png",
)
LITE_PAGES: tuple[tuple[str, str, str], ...] = (
    ("mp004-covered-billed", "lite/01_covered_billed.html", "01 — Covered & billed"),
    ("mp004-timeout-unlinked", "lite/02_timeout_unlinked.html", "02 — Timeout (unlinked)"),
    ("mp004-pricing-mismatch", "lite/03_pricing_mismatch.html", "03 — Pricing mismatch"),
    ("mp004-partial-coverage", "lite/04_partial_coverage.html", "04 — Partial coverage"),
)
_CSP_META_RE = re.compile(r'<meta http-equiv="Content-Security-Policy" content="[^"]*">')
_ATLAS_HREF_RE = re.compile(r'href="(/[^"]*)"')
_SOURCE_COMMIT_RE = re.compile(r"^(?:UNSPECIFIED|[0-9a-fA-F]{7,40})$")
_STATIC_LINK_TITLE = 'title="Static read-only snapshot"'
_STATIC_SNAPSHOT_NOTICE = (
    '<div style="background:#fef3c7;border:1px solid #f59e0b;padding:10px 14px;'
    'border-radius:6px;margin:0 0 14px;font-size:.95em">Static read-only snapshot: '
    "navigation links in this offline capture open the static showcase overview or the "
    "investigation page; live Atlas routes are not available.</div>"
)

_BANNER_HTML = (
    '<div style="background:#111827;color:#f9fafb;padding:10px 14px;margin:0 0 14px;'
    'border-radius:6px;font-weight:600">'
    f"{SYNTHETIC_BANNER} — offline static capture; USD 0/month; no public backend."
    "</div>"
)


def ensure_external_out_dir(out_dir: str | Path) -> Path:
    """Resolve and create an output directory strictly outside the repository."""
    resolved = Path(out_dir).expanduser().resolve()
    root_resolved = ROOT.resolve()
    try:
        resolved.relative_to(root_resolved)
    except ValueError:
        pass
    else:
        raise ValueError("showcase output directory must be outside the repository")
    if resolved.exists() and not resolved.is_dir():
        raise ValueError("showcase output path must be a directory")
    resolved.mkdir(parents=True, exist_ok=True)
    return resolved


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _replace_csp_and_inject_banner(html_text: str, *, is_index: bool = False) -> str:
    if len(_CSP_META_RE.findall(html_text)) != 1:
        raise ValueError("captured HTML does not contain exactly one CSP meta tag")
    updated = _CSP_META_RE.sub(SHOWCASE_CSP_META, html_text, count=1)
    banner = _BANNER_HTML
    if is_index:
        banner = (
            '<div style="background:#7c2d12;color:#fff7ed;padding:10px 14px;margin:0 0 10px;'
            f'border-radius:6px;font-weight:700">{INDEX_BANNER}</div>' + banner
        )
    if "<body>" not in updated:
        raise ValueError("captured HTML does not contain a body element")
    return updated.replace("<body>", "<body>" + banner, 1)


def _generate_lite_pages() -> dict[str, bytes]:
    pages: dict[str, bytes] = {}
    for scenario_name, relative_path, _label in LITE_PAGES:
        scenario = SCENARIOS[scenario_name]
        files = scenario["files"]
        partial = tuple(str(item) for item in scenario["partial"])
        with tempfile.TemporaryDirectory(prefix="meterproof-showcase-lite-") as temp_dir:
            base = Path(temp_dir)
            for filename, payload in sorted(files.items()):
                (base / filename).write_bytes(payload)
            result = audit_local(
                base / "app_logs.jsonl",
                base / "provider_records.json",
                base / "policy.json",
                invoice=base / "invoice.csv",
                partial=partial,
                origin="SYNTHETIC",
            )
            html_text = _replace_csp_and_inject_banner(result.to_html())
        pages[relative_path] = html_text.encode("utf-8")
    return pages


def _atlas_app() -> Any:
    auth = AtlasAuthConfig()
    auth.register_token(MP004_CAPSTONE_TOKEN, tenant_id=MP004_CAPSTONE_TENANT)
    mart = AtlasKpiMart()
    telemetry = ToolMetricsCollector()
    registry = AtlasToolRegistry(
        lambda scope: _CapstoneFixtureClient(scope), mart=mart, telemetry=telemetry
    )
    analyst = IncidentAnalyst(
        tool_registry=registry,
        allowlist=load_pinned_allowlist(),
        cache=VersionedAnswerCache(max_entries=32),
        ai_enabled=False,
    )
    return create_atlas_app(
        client_factory=lambda scope: _CapstoneFixtureClient(scope),
        auth_config=auth,
        mart=mart,
        telemetry=telemetry,
        analyst=analyst,
    )


def _static_atlas_target(raw_href: str) -> str:
    path = raw_href.split("#", 1)[0].split("?", 1)[0]
    if path == "/atlas/ui/investigate":
        return "investigate_mp004.html"
    if path.startswith("/atlas/ui/incidents/"):
        if path.endswith("/draft"):
            return "incident_timeout_draft.html"
        return "overview.html"
    if path == "/atlas/ui" or path.startswith("/atlas/ui/reports/"):
        return "overview.html"
    return "../index.html"


def _rewrite_atlas_html(html_text: str) -> str:
    updated = _replace_csp_and_inject_banner(html_text)
    updated = _ATLAS_HREF_RE.sub(
        lambda match: f'href="{_static_atlas_target(match.group(1))}" {_STATIC_LINK_TITLE}',
        updated,
    )
    if _BANNER_HTML in updated:
        updated = updated.replace(_BANNER_HTML, _BANNER_HTML + _STATIC_SNAPSHOT_NOTICE, 1)
    return updated


def _capture_atlas_pages() -> dict[str, str]:
    app = _atlas_app()
    headers = {"Authorization": f"Bearer {MP004_CAPSTONE_TOKEN}"}
    spend_query = (
        f"?question={url_quote(SPEND_QUESTION, safe='')}"
        f"&report_version_id={MP004_REPORT_V1}"
        "&metric_key=report.known_provider_spend_usd"
    )
    draft_query = f"?question={url_quote(INCIDENT_QUESTION, safe='')}"
    paths = {
        "atlas/overview.html": "/atlas/ui",
        "atlas/investigate_mp004.html": f"/atlas/ui/investigate{spend_query}",
        (
            "atlas/incident_timeout_draft.html"
        ): f"/atlas/ui/incidents/{MP004_INCIDENT_TIMEOUT}/draft{draft_query}",
    }

    async def _fetch() -> dict[str, str]:
        captured: dict[str, str] = {}
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://atlas.test"
        ) as client:
            for relative_path, request_path in paths.items():
                response = await client.get(request_path, headers=headers)
                if response.status_code != 200:
                    raise ValueError(f"Atlas showcase capture failed for {relative_path}")
                captured[relative_path] = response.text
        return captured

    return asyncio.run(_fetch())


def _index_html(*, trace_sha256: str, source_commit: str) -> str:
    escaped_trace = html.escape(trace_sha256, quote=True)
    escaped_commit = html.escape(source_commit, quote=True)
    lite_links = "\n".join(
        f'<li><a href="{html.escape(relative, quote=True)}">'
        f"{html.escape(label, quote=True)}</a> — "
        f"<code>{html.escape(scenario, quote=True)}</code></li>"
        for scenario, relative, label in LITE_PAGES
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
{SHOWCASE_CSP_META}
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>METERPROOF — Static SYNTHETIC Showcase</title>
<style>
body {{ font-family: system-ui, -apple-system, "Segoe UI", sans-serif; margin: 24px auto;
       max-width: 1080px; padding: 0 16px; color: #111827; background: #f8fafc; line-height: 1.5; }}
h1, h2, h3 {{ color: #0f172a; }}
code {{ background: #e2e8f0; padding: 1px 5px; border-radius: 3px; word-break: break-all; }}
nav a {{ margin-right: 14px; }}
.card {{ background: #ffffff; border: 1px solid #cbd5e1; border-radius: 8px; padding: 14px 18px;
        margin: 14px 0; }}
.grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 14px; }}
table {{ border-collapse: collapse; width: 100%; margin: 10px 0; background: #ffffff; }}
th, td {{ border: 1px solid #cbd5e1; padding: 6px 9px; text-align: left; vertical-align: top; }}
th {{ background: #e2e8f0; }}
.warn {{ background: #fef3c7; border: 1px solid #f59e0b; border-radius: 6px; padding: 10px 14px; }}
img {{ max-width: 100%; height: auto; border: 1px solid #cbd5e1; border-radius: 6px; }}
.small {{ color: #475569; font-size: 0.92em; }}
</style>
</head>
<body>
<p class="small">{INDEX_BANNER}</p>
<p class="small"><strong>{SYNTHETIC_BANNER}</strong> — every page in this bundle is an offline
static capture of SYNTHETIC data; USD 0/month, no public backend.</p>
<nav>
<a href="#core">Core</a>
<a href="#lite">Lite</a>
<a href="#atlas">Atlas</a>
<a href="#showcase">Live artifacts</a>
<a href="#boundaries">Honest boundaries</a>
</nav>
<h1>METERPROOF — Core + Lite + Atlas static showcase</h1>
<p class="small">Source commit: <code>{escaped_commit}</code> · Origin: <code>SYNTHETIC</code> ·
Network calls: <code>0</code> · Hosting: USD 0/month static files, no public backend.</p>

<div class="grid">
<section class="card" id="core">
<h2>Track 1 — Core (P0–P7)</h2>
<p>Dual-path reconciliation: SQL/dbt batch reference and PostgreSQL 18.7 WAL → Debezium 3.7.1 →
Kafka 4.3.2 → Flink 2.2.1 (Java 17) shadow pipeline, plus an independent pure-Python oracle and
CAS-fenced immutable publication. Gates G0, G2–G7 PASS; G1 HUMAN_CONDITIONAL_GO (condition closed).</p>
<ul>
<li>12/12 Fault Lab rows and 12/12 mutants killed.</li>
<li>29/29 comparative benchmark cases and 3-way parity evidence.</li>
<li>Apicurio Registry 3.4.1 T13 schema-evolution / DLQ isolation evidence.</li>
</ul>
</section>
<section class="card" id="lite">
<h2>Track 2 — Lite (L0–L3)</h2>
<p>Local-only CLI (<code>meterproof audit</code>, <code>convert</code>, <code>gate</code>,
<code>playground</code>, <code>doctor</code>) and typed Python SDK over user-supplied exports.
Tier <code>LITE_LOCAL_EXPORT_ONLY</code>; <code>core_streaming_replay_executed: false</code>;
zero network calls and zero default telemetry; DuckDB with byte-identical SQLite fallback.</p>
<ul>
<li>Four real MP-004 SYNTHETIC HTML reports captured below.</li>
<li>SARIF 2.1.0 + JUnit gate artifacts; CycloneDX 1.5 SBOM; PEP 625/639 reproducible build.</li>
<li>Lite gates LG0, LG2, LG3 PASS (DEC-0042); LG1 HUMAN_CONDITIONAL_GO (L1.4 external user NOT_RUN).</li>
</ul>
</section>
<section class="card" id="atlas">
<h2>Track 3 — Atlas (A0–A5)</h2>
<p>Strictly read-only governed KPI mart (18 canonical metrics), evidence capsule drill-down, and a
bounded 7-node grounded AI Incident Analyst (30/30 golden eval; <code>ai_enabled=false</code>,
<code>usd_cost=0.00</code>). Gates AG0–AG5 PASS (proposed tag <code>atlas-v1.0.0</code>).</p>
<ul>
<li>NI-1..NI-12 Core byte-invariance proof.</li>
<li>13-step deterministic E2E capstone walkthrough:
<code>trace_sha256={escaped_trace}</code>.</li>
<li><code>READ-ONLY — Core is sole authoritative verifier; Atlas cannot alter financial state</code>.</li>
</ul>
</section>
</div>

<section class="card" id="showcase">
<h2>Live captured artifacts</h2>
<h3>Lite MP-004 reports (real local audit outputs)</h3>
<ul>
{lite_links}
</ul>
<h3>Atlas read-only pages &amp; E2E walkthrough (offline ASGI capture)</h3>
<ul>
<li><a href="atlas/overview.html">Atlas overview — reports and incidents</a></li>
<li><a href="atlas/investigate_mp004.html">Atlas grounded investigation — rep-mp004-v1</a></li>
<li><a href="atlas/incident_timeout_draft.html">Atlas timeout incident read-only draft</a>
    (<code>UNPUBLISHED_NON_BILLING_EVIDENCE</code>, <code>draft_only=true</code>)</li>
<li><a href="atlas/capstone_walkthrough.json">13-step deterministic E2E walkthrough JSON</a></li>
</ul>
<h3>Core streaming benchmark charts</h3>
<div class="grid">
<figure>
<img src="assets/streaming_latency_throughput.png" alt="Streaming latency and throughput chart">
<figcaption class="small">Streaming latency and throughput (local lab, SYNTHETIC evidence).</figcaption>
</figure>
<figure>
<img src="assets/streaming_backpressure_checkpoint.png" alt="Streaming backpressure and checkpoint chart">
<figcaption class="small">Backpressure and checkpoint duration (local lab, SYNTHETIC evidence).</figcaption>
</figure>
</div>
</section>

<section class="card" id="boundaries">
<h2>Honest boundaries</h2>
<div class="warn">
<ul>
<li><strong>Lite L3 / LG3:</strong> Signed PASS (DEC-0042, <code>meterproof-lite 0.1.0</code>);
PyPI NOT_PUBLISHED (Trusted Publishing OIDC workflow ready); GitHub Release wheel + SBOM +
checksums published via Owner Go-Live.</li>
<li><strong>Lite L1.4:</strong> external human user NOT_RUN; external median onboarding time UNMEASURED.</li>
<li><strong>Adoption:</strong> U0.2 external interviews NOT_STARTED; U1–U2 NOT_STARTED.</li>
<li><strong>Deployment:</strong> local demo, no public deployment, Flink lab on demand; this bundle is a
static USD 0/month SYNTHETIC read-only capture with no backend and no live data.</li>
<li><strong>AI:</strong> <code>ai_enabled=false</code>, <code>usd_cost=0.00</code>, zero paid
external model calls.</li>
</ul>
</div>
</section>
<p class="small">Generated deterministically offline by <code>tools/release/build_showcase.py</code>.
Architecture: <code>docs/architecture/METERPROOF_CORE_ATLAS_LITE.drawio</code> in the repository.</p>
</body>
</html>
"""


def build_showcase(out_dir: str | Path, *, source_commit: str = "UNSPECIFIED") -> dict[str, Any]:
    """Generate the static showcase into an external directory and return the manifest."""
    if not isinstance(source_commit, str) or not _SOURCE_COMMIT_RE.fullmatch(source_commit):
        raise ValueError("source_commit must be UNSPECIFIED or a 7-40 character hex commit SHA")
    resolved_out = ensure_external_out_dir(out_dir)
    generated: dict[str, bytes] = {}
    generated.update(_generate_lite_pages())

    atlas_pages = _capture_atlas_pages()
    for relative_path, html_text in sorted(atlas_pages.items()):
        generated[relative_path] = _rewrite_atlas_html(html_text).encode("utf-8")

    walkthrough = run_unified_e2e_walkthrough()
    trace_sha256 = str(walkthrough["trace_sha256"])
    if trace_sha256 != TRACE_SHA256:
        raise ValueError("capstone walkthrough trace_sha256 does not match expected constant")
    generated["atlas/capstone_walkthrough.json"] = (
        json.dumps(walkthrough, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")

    for chart in CHARTS:
        source_chart = ROOT / "docs" / "benchmarks" / "assets" / chart
        generated[f"assets/{chart}"] = source_chart.read_bytes()

    generated["index.html"] = _index_html(
        trace_sha256=trace_sha256, source_commit=source_commit
    ).encode("utf-8")

    files_inventory = [
        {
            "path": relative_path,
            "sha256": _sha256_hex(payload),
            "bytes": len(payload),
        }
        for relative_path, payload in sorted(generated.items())
    ]
    manifest = {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "origin": "SYNTHETIC",
        "static_only": True,
        "network_calls_made": 0,
        "usd_cost": "0.00",
        "source_commit": source_commit,
        "trace_sha256": trace_sha256,
        "files": files_inventory,
    }
    manifest_bytes = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")

    for relative_path, payload in sorted(generated.items()):
        target = resolved_out / Path(*relative_path.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(payload)
    (resolved_out / MANIFEST_NAME).write_bytes(manifest_bytes)
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build deterministic offline static showcase")
    parser.add_argument("--out-dir", required=True, help="External output directory")
    parser.add_argument("--source-commit", default="UNSPECIFIED", help="Source commit label")
    args = parser.parse_args(argv)
    try:
        build_showcase(args.out_dir, source_commit=str(args.source_commit))
    except ValueError as exc:
        print(f"build_showcase: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
