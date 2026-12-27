# Atlas A5.1 — Unified Read-Only UX & E2E Interaction Traces

**Status:** `IN_PROGRESS` (unsigned `AG5` `PENDING_OWNER_SIGNOFF`). All verification is offline `SYNTHETIC`, `USD 0`, zero Docker containers, zero network/API/LLM/cloud calls, no `.env`/key reads, no new dependencies.

## Navigation graph

Every read-only HTML page renders a consistent top navigation bar:

- `/atlas/ui` — Overview (always present)
- `/atlas/ui/investigate` — AI Investigation (only when `analyst_enabled=True`)
- Report detail and trace pages add cross-links:
  - Governed KPI Mart `/atlas/ui/reports/{quoted_report_version_id}`
  - Evidence Capsule `/atlas/ui/reports/{quoted_report_version_id}/trace`
  - Core Read API Reference `/v1/reports/{report_version_id}` shown as a relative read-only upstream path (never an external URL)
  - when analyst is attached, a curated GET deep-link `/atlas/ui/investigate?question=...&report_version_id={id}&metric_key=report.known_provider_spend_usd`
- Incident detail adds `/atlas/ui/incidents/{quoted_incident_id}/draft` and `/atlas/ui/investigate?incident_id={quoted_incident_id}&question=...` when an analyst is attached.
- Metric rows carry deterministic escaped anchors `id="metric-{safe_anchor(metric_key)}"`; trace source references carry `id="source-ref-{index}"`.
- Every page displays an explicit read-only caveat strip with `origin`, `scope`, `source_manifest_sha256`, `report_version_id` or `incident_id`, `pointer_status`, `stale_warning`, `evidence_state`, `coverage_passed`, and the statement:
  `READ-ONLY — Core is sole authoritative verifier; Atlas cannot alter financial state`.

## Routes

All routes inherit the existing `read_only_guard_middleware` guarantees (`405` + `Allow: GET` for non-GET, strict CSP header and meta tag, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store`, `413` bounds, `429` + `Retry-After`, server-side `AuthScope`, case-insensitive tenant override `400`):

| Route | Attached when | Behavior |
|---|---|---|
| `GET /atlas/ui/investigate` | `analyst is not None` | Static GET-link launcher when no `question`/`q`; otherwise runs `analyst.execute` read-only and renders answer status (`GROUNDED`/`ABSTAINED`/`REFUSED`), answer text, `ai_enabled`, `model_id`, `usd_cost`, `cache_hit`, limitations, claim-to-evidence drill-down, and sanitized execution trace summary. |
| `GET /atlas/ui/incidents/{incident_id}/draft` | `analyst is not None` | Calls `analyst.draft_incident` read-only and renders `UNPUBLISHED_NON_BILLING_EVIDENCE`, `draft_only=true`, `published_eligible=false`, `not_primary_evidence=true`, timeline, HYPOTHESIS-only root causes, exact tool-sourced numbers, impact scope, unknowns, and links back to the incident and cited report/trace pages. |

Query validation for `/atlas/ui/investigate` mirrors `/atlas/v1/analyst/answer`: single-value `question`/`q` with no dual `question`+`q`, no NUL/`\r`/`\n` control characters, non-blank, `len <= 1000`; duplicate query parameters for `report_version_id`/`metric_key`/`incident_id`/`left`/`right` are rejected (`400`); `_validate_identifier` for `report_version_id`/`incident_id`, `_validate_filter` for `metric_key`. Draft routes reject blank/whitespace-only, overlong, control-character, or duplicate `question` parameters (`400 invalid_question`).

## Deep-link contract

Claim-to-evidence rows render escaped relative links from each AI claim and resolved citation to:

- Governed KPI Mart `/atlas/ui/reports/{quoted_rv}` (plus `#metric-{safe_anchor(metric_key)}` when a metric key is present)
- Evidence Capsule `/atlas/ui/reports/{quoted_rv}/trace`
- Core Read Verification Report reference rendered as a non-clickable `<code>/v1/reports/{id}</code> (upstream Core read-only) path reference — never a broken Atlas-relative `href`
- Incident detail and draft `/atlas/ui/incidents/{quoted_inc}` and `/atlas/ui/incidents/{quoted_inc}/draft` when `incident_id` is present

Report links attach only to claims whose own citation carries `report_version_id` (never from cross-context query parameters). If a `PUBLISHED_REPORT` citation's `pointer_status` is not `CURRENT`, a prominent `STALE VERSION WARNING` banner is rendered for the row and page; approved non-billing incident citations (`APPROVED_INCIDENT`, `pointer_status=UNKNOWN`) never render a spurious stale warning.

## Unified E2E walkthrough (`products/atlas/capstone_demo.py`)

`run_unified_e2e_walkthrough()` mounts the Atlas app over `httpx.ASGITransport` (offline, in-process) and records 13 sanitized HTTP steps: overview → report V1 KPI mart → cross-version compare V0 vs V1 → AI grounded investigation on V1 spend → follow the exact emitted deep-link to `/atlas/ui/reports/rep-mp004-v1` (preserving `#metric-...` and asserting the anchor `id` exists in the fetched HTML) → follow emitted trace link → evidence capsule manifest/version equality → blocked mutant incident detail → AI read-only incident draft → stale V0 investigation warning → timeout incident abstention (`NO_EVIDENCE`) → read-only timeout incident draft (`UNKNOWN_PROVIDER_OUTCOME`) → write-method `405` control.

Each step records `step_id`, `method`, `path`, `status_code`, `content_type`, `body_sha256`, and `verified_assertions`. No raw secrets or prompts are recorded.

- Deterministic trace digest observed at offline `SYNTHETIC` verification: `trace_sha256=b5a465f401bf969e815db51e43988c3ebb28719c388ae7f5e2ace93bf99dec12`.
- `AI_ENABLED=false` deterministic default, `usd_cost="0.00"`, timeout incident `ABSTAINED` (`NO_EVIDENCE`) and never inferred as verified zero, stale V0 investigation shows `NOT_CURRENT_VERSION` with `STALE VERSION WARNING`.
- Frozen `atlas_answer.v1` `abstention_reason` enum constraint: `NO_EVIDENCE` is used for the unattributable timeout `UNDETERMINED` provider outcome (message: "Atlas abstains because the approved incident summary reports an undetermined provider outcome (no attributable provider generation); no financial state is inferred."), while `NOT_COMPARABLE` is reserved strictly for `comparison_status == "NOT_COMPARABLE"` source-cut comparability failures.

## Phase 0 n2 and WAVE-16 FIX1 policy hardening

`products/atlas/policy.py` normalizes all C0/C1 control characters (`\x00`–`\x1f`, `\x7f`–`\x9f`) and Unicode NEL/line/paragraph separators (`\u0085`, `\u2028`, `\u2029`) to a single space so word boundaries are preserved (`confirm\x00refund` → `confirm refund`, `confirm\u0085refund` → `confirm refund`) while invisible formatting/bidi/zero-width/soft-hyphen Cf characters are still deleted (`re\u00adfund` → `refund`, `o\u200bvercharge` → `overcharge`, `t\u00adax` → `tax`) and remain refused with zero model/tool calls. Unicode hyphens/dashes (`\u2010`–`\u2014`, `\u2212`) plus `_` and `.` between `over` and `charg`/`bill` are treated as separators in linear time, and NBSP (`\u00a0`) after/before a number is matched via `\s+` (e.g. `0.05\u00a0million` is rejected as an unauthorized multiplier). Benign words (`overall charge`, `coverage`, `recovery`, `overage`) have zero false positives.

- **Honest limitation (m1):** fullwidth/Cyrillic homoglyphs (e.g. `\uff52\uff45\uff46\uff55\uff4e\uff44`, `r\u0435fund`) remain a deterministic-regex limitation; NFKC normalization is intentionally not applied globally to avoid altering numeric token detection.

## Tests and negative controls

`tests/atlas/test_a5_unified_ux.py` covers navigation, caveat strips, anchors, claim-to-evidence views, launcher, E2E walkthrough, and negative controls:

- All write methods (`POST`/`PUT`/`PATCH`/`DELETE`/`HEAD`/`TRACE`) on the new UI routes return `405` + `Allow: GET`.
- Every HTML page carries the strict CSP meta/header and zero `<script>`, zero `<form>`, zero `http://`/`https://` external URLs.
- XSS payloads in `question`, `report_version_id`, fixture results, and draft fields are escaped.
- Spoofed `X-Tenant-ID`/`tenant_id`/`TENANT_ID` → `400`; cross-tenant report/incident → `404`; invalid/overlong/duplicate/control query inputs → `400`; rate burst → `429` + `Retry-After`.
- Secret sentinel query/fixture never appears in HTML, JSON, telemetry, or E2E traces.
- `AI_ENABLED=false` deterministic mode, `usd_cost="0.00"`, stale V0 warning, timeout `ABSTAINED`.

## Honest limitations

- All evidence is offline, `SYNTHETIC`, in-process ASGI verification; no live Core database, Docker, network, cloud, or LLM call ran.
- `NI-11` multi-container Docker Compose drills remain `NOT_RUN`.
- The HTML UX is a local read-only evidence aid, not a production UI, SLA, or financial determination.
- `A5` remains `IN_PROGRESS`; `AG5` remains unsigned `PENDING_OWNER_SIGNOFF`; no tag was created.
