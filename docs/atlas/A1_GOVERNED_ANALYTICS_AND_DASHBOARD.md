# A1 — Governed Analytics, Read-Only Dashboard, Evidence Graph & Scoped Access

**Milestone:** A1 · **Gate:** AG1 · **Status:** `IN_PROGRESS` (A1.1–A1.4 evidence delivered; AG1 unsigned `PENDING_OWNER_SIGNOFF`)

**Origin:** `SYNTHETIC` fixtures and offline in-process tests only; `USD 0`; zero Docker containers, zero network/cloud/LLM calls, zero Core/Lite edits.

## Delivered artifacts

| Subphase | Implementation | Evidence |
|---|---|---|
| A1.1 Published-read KPI mart | `products/atlas/mart.py` (`BindingKey`, `build_report_metrics`, `AtlasKpiMart`, `compare_report_versions`, `project_incident_non_billing`, `CANONICAL_REPORT_METRIC_KEYS`, `NOT_PROJECTED_IN_V1_METRICS`) | `tests/atlas/test_a1_mart_dashboard_graph_access.py`; `docs/gates/AG1/A1.1_receipt.md` |
| A1.2 Interactive read-only dashboard | `products/atlas/dashboard.py` (pure HTML, `html.escape`, strict CSP meta + header, zero `<script>`, zero external URLs) | dashboard tests in `tests/atlas/test_a1_mart_dashboard_graph_access.py`; `docs/gates/AG1/A1.2_receipt.md` |
| A1.3 Drill-down evidence graph | `products/atlas/evidence_graph.py` (`build_evidence_capsule`, `verify_evidence_capsule_integrity`) + `atlas_evidence_capsule.v1.schema.json` | graph integrity tests in `tests/atlas/test_a1_mart_dashboard_graph_access.py`; `docs/gates/AG1/A1.3_receipt.md` |
| A1.4 Access & performance | `products/atlas/auth.py`, `products/atlas/app.py`, `products/atlas/errors.py` (server-side auth registry, GET-only middleware, strict headers, bounds/rate limits, tenant-spoof rejection, public-demo SYNTHETIC-only) | access/limit tests + in-process microbenchmark in `tests/atlas/test_a1_mart_dashboard_graph_access.py`; `docs/gates/AG1/A1.4_receipt.md` |

## Key invariants preserved

- **Binding key:** every metric row carries all seven fields `(tenant_id, report_version_id, source_manifest_sha256, run_id, scope, billing_period_id, origin)`; missing/blank fields raise `BindingKeyError`.
- **Unknown is not zero:** `invoice_amount_usd = null` returns `{"value": null, "state": "UNKNOWN", "unit": "USD", "unknown_reason": "INVOICE_ABSENT"}`; all eight `NOT_PROJECTED_IN_V1` metrics return `UNKNOWN` / `SOURCE_NOT_PROJECTED_IN_V1` with `value: null`.
- **Exact Decimal arithmetic:** money/ratios use Python `Decimal` with exact string serialization and `.12f`/`.2f` formatting; binary floats are rejected; discrepancy is computed only when both operands are present and comparable, otherwise `INVOICE_ABSENT` or `NOT_COMPARABLE`.
- **Version-keyed no-leak cache:** `AtlasKpiMart` is keyed by `(tenant_id, report_version_id, source_manifest_sha256)`, deep-copies returned documents, and refreshes `pointer_status` (`CURRENT`, `NOT_CURRENT_VERSION`, `UNKNOWN_POINTER_STATUS`) live with `stale_warning = True` whenever non-current, without mutating immutable KPI values.
- **Explicit cross-version disclosure:** `compare_report_versions` returns both binding keys, both metric tables, exact `Decimal` deltas (`right - left`) only where both operands are `KNOWN` and numeric, and an explicit non-verdict/cross-version disclosure. Cross-tenant comparison raises.
- **Incident isolation:** `project_incident_non_billing` always forces `UNPUBLISHED_NON_BILLING_EVIDENCE` and `published_eligible: false`; incidents never enter report KPIs.
- **Dashboard honesty:** invoice absence is rendered `not established — UNKNOWN (INVOICE_ABSENT)`; margin note states policy-derived customer charge is not measured provider cost; no unqualified savings/refund/overcharge claim; all dynamic fields escaped; CSP `default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'`; zero `<script>`.
- **Evidence graph fail-closed:** schema validation + 7-field binding + tenant match on binding/nodes + directed typed edges (`KPI -> REPORT_VERSION -> COVERAGE_CUT -> SOURCE_REF`, `REPORT_VERSION -> POINTER_LINEAGE`) + no dangling/dead/duplicate nodes or edges + capsule `source_refs` allowlist matches `SOURCE_REF` nodes + explicit forbidden raw-field scan (`prompt`, `completion`, `api_key`, `raw_payload`, `invoice_line_raw`).
- **Read-only access:** every route is `GET`-only (non-GET returns `405` + `Allow: GET`); `X-Tenant-Id`/`tenant_id` client override returns `400`; tenant identity resolves only server-side; cross-tenant/missing returns `404`; filter syntax/limit bounds (`1..100`) return `400`; oversized target/body returns `413`; sliding-window rate limit returns `429` + `Retry-After`; public demo is restricted to sanitized `SYNTHETIC` only; bearer tokens never appear in representations/responses.

## Local synthetic microbenchmark observations (A1.4)

In-process ASGI `httpx.ASGITransport` requests against synthetic fixtures, `n = 25` per endpoint, measured with `time.perf_counter()` on the locked Python 3.13.9 environment. **These are local synthetic in-process observations, not a production SLA or latency guarantee.**

| Endpoint | p50 ms | p95 ms |
|---|---:|---:|
| `/atlas/healthz` | 4.752 | 5.375 |
| `/atlas/v1/reports` | 4.537 | 5.939 |
| `/atlas/v1/reports/{id}/metrics` | 4.897 | 5.473 |
| `/atlas/v1/reports/{id}/evidence-capsule` | 25.892 | 36.254 |
| `/atlas/v1/compare?left=...&right=...` | 6.016 | 6.494 |
| `/atlas/v1/incidents` | 4.859 | 6.056 |
| `/atlas/v1/incidents/{id}` | 5.922 | 7.024 |
| `/atlas/v1/telemetry` | 4.914 | 6.839 |
| `/atlas/ui` | 4.919 | 6.148 |
| `/atlas/ui/reports/{id}` | 5.772 | 6.414 |
| `/atlas/ui/reports/{id}/trace` | 25.137 | 26.982 |
| `/atlas/ui/compare?left=...&right=...` | 5.611 | 6.462 |
| `/atlas/ui/incidents/{id}` | 4.753 | 5.676 |

## Limitations

- A1 uses synthetic in-process read payloads and an offline fake client; no real database, Docker, network, or LLM runtime is executed.
- The dashboard is a read-only synthetic evidence aid, not a billing/refund/legal determination and not a production UI/SLA.
- Multi-container non-interference drills `NI-1`..`NI-12` remain planned for A4; A2 provides only an in-process byte-identity check.
- AG1 remains unsigned `PENDING_OWNER_SIGNOFF`; A1 remains `IN_PROGRESS` (never `PASS`).
