# A0.2 — Atlas KPI & Analytics Catalogue

**Milestone:** A0 · **Subphase:** A0.2 · **Gate:** AG0 · **Status:** `IN_PROGRESS` (A0 specification; AG0 unsigned `PENDING_OWNER_SIGNOFF`)

**Scope:** Every KPI served to Atlas is a read-only derived view of immutable published artifacts. The LLM never computes, mutates, extrapolates, or upgrades a metric. This catalogue defines the binding key, the global `UNKNOWN` semantics, the separation between v1-available metrics and metrics that are `NOT_PROJECTED_IN_V1`, and the A1 governed-mart plan plus cross-version/cross-scope isolation tests.

## 1. Binding key and non-negotiable rules

**Binding key for every metric row:**

```text
(tenant_id, report_version_id, source_manifest_sha256, run_id, scope, billing_period_id, origin)
```

Rules:

1. No metric may be served without all binding fields. A missing binding field is a tool error (`TOOL_ERROR`), never a defaulted or inferred value.
2. No metric may be mutated or recomputed by an LLM. `business_verdict` is read from the persisted report, never computed or upgraded by Atlas.
3. One metric call binds to exactly one report version and one declared scope. Cross-version and cross-scope mixing is forbidden; comparison output, if any, must carry both underlying values, both binding keys, and an explicit disclosure.
4. `VERIFIED` is scoped only. `business_verdict` from a published report applies only to its declared scope and coverage note.
5. `NOT_COMPARABLE` is not a mismatch. It is never presented as a discrepancy, error, or overcharge.
6. Unknown is never zero, never an empty string, and never silently omitted. `invoice_amount_usd = null` means unknown invoice, **not** `$0.00`.

## 2. Global `UNKNOWN` semantics

Missing, unavailable, unresolved, comparability-failed, or unprojected evidence yields an explicit unknown state. The JSON representation is:

```json
{"value": null, "state": "UNKNOWN", "unknown_reason": "<enum>"}
```

A known value uses:

```json
{"value": "<decimal string>", "state": "KNOWN", "unit": "USD|COUNT|RATIO|ENUM"}
```

For `ENUM` metrics the value is the persisted enum string; for `USD` and `RATIO` the value is a decimal string (never a binary float). `unknown_reason` is drawn from this closed enum:

- `NO_EVIDENCE`
- `NOT_IN_REPORT_VERSION`
- `NOT_COMPARABLE`
- `UNRESOLVED_ATTRIBUTION`
- `INCOMPLETE_COVERAGE`
- `INVOICE_ABSENT`
- `SOURCE_NOT_PROJECTED_IN_V1`
- `TOOL_ERROR`

No metric may replace an unknown with `0`, `"0.00"`, `""`, `null` without state, or a narrative guess.

## 3. Metric catalogue

| Metric key | Definition | Unit / precision | Source (read-only) | Available in v1 read model today? | Unknown / edge rule | Forbidden use |
|---|---|---|---|---|---|---|
| `report.business_verdict` | Persisted scoped verdict of this version | enum | `v_published_reports.business_verdict` | Yes (`VERIFIED` only for published reports) | Must be quoted with `scope` + `coverage_note`; incidents never contribute | "Globally verified" or extrapolating to other scopes |
| `report.comparison_status` | Independent comparator result for published scope | enum `EQUAL` (published) / `DIFFERENT`/`NOT_COMPARABLE`/`ERROR` (approved incidents only) | `v_published_scope_summaries.comparison_status` / approved incident | Yes | `NOT_COMPARABLE` is not mismatch | Calling `NOT_COMPARABLE` a discrepancy |
| `report.coverage_passed` + `evidence_state` | Whether declared source coverage passed | bool + enum | `v_published_scope_summaries` | Yes (published = `true`/`COMPLETE`) | Any non-published state disclosed as `INCOMPLETE`/`UNDETERMINED` | Implying full provider completeness |
| `report.known_provider_spend_usd` | Confirmed provider spend in USD for the version's scope/period | Decimal string, 12 dp, USD | `v_published_reports.known_provider_spend_usd` (wire `.12f`) | Yes | Only confirmed amounts; unresolved/timeout attempts excluded from the sum and disclosed via unknown count | Treating as total provider liability or adding estimated prices |
| `report.customer_charge_usd` | Policy-derived customer charge | Decimal string, 2 dp, USD | `v_published_reports.customer_charge_usd` (wire `.2f`) | Yes | Always tied to pinned policy/version | Presenting as invoice amount |
| `report.invoice_amount_usd` | Observed invoice amount | Decimal string, 12 dp, USD or `null` | `v_published_reports.invoice_amount_usd` | Yes (nullable) | `null` → `UNKNOWN` / `INVOICE_ABSENT`, never `0.00` | Treating absence as zero or as overcharge |
| `report.spend_vs_invoice_discrepancy_usd` | Deterministic difference between comparable observed invoice total and confirmed provider spend, only when both operands are known and policy/invoice version match | Decimal string, USD | Deterministic tool over `report_versions` fields (server-side Decimal arithmetic) | Derivable — must be computed by typed tool, not LLM | If either operand unknown/null → `UNKNOWN` / `NOT_COMPARABLE`; never default-zero; if invoice lines mismatch/partial, state `INCOMPLETE_COVERAGE`; result is **not** a verdict and not proof of overbilling | Presenting as refund/overcharge verdict or root cause |
| `report.coverage.unresolved_count` | Count of unresolved items in the version's scope summary | Integer ≥ 0 | `v_published_scope_summaries.unresolved_count` | Yes | Written reports must be `0`; absent version → `NO_EVIDENCE` | Interpreting unresolved as zero cost |
| `report.coverage.exclusion_count` | Count of disclosed exclusions | Integer ≥ 0 | `v_published_scope_summaries.exclusion_count` | Yes | `0` is a valid known value here, distinct from missing | Hiding exclusions in a summary |
| `report.coverage.receipt_count` | Count of receipts in covered scope | Integer ≥ 0 | `v_published_scope_summaries.receipt_count` | Yes | Absent version → `NO_EVIDENCE` | Equating with provider-generation count |
| `report.billable_units` | Policy-versioned number of distinct `logical_request_id` with at least one `APP_OBSERVED_SUCCESS` (`DOMAIN_SPEC_v1`) | Integer ≥ 0 | **Not stored in v1 `report_versions`**; requires version-bound governed projection/mart | **No — `NOT_PROJECTED_IN_V1`** | If projection not available for the version → `null` + `UNKNOWN` / `NOT_PROJECTED_IN_V1`; never blended or estimated | Multiplying by price in LLM; substituting request count for billable units |
| `report.usage.request_intents` | Count of `REQUEST_INTENT` records in scope | Integer ≥ 0 | Version-bound governed projection | No (`NOT_PROJECTED_IN_V1`) | Not an attempt; excluded from billable count | Counting as provider attempts |
| `report.usage.provider_attempts` | Count of distinct `provider_attempt_id` attempts (retries preserved) | Integer ≥ 0 | Version-bound governed projection | No (`NOT_PROJECTED_IN_V1`) | Never collapse retries by `logical_request_id` | Using attempts as billable units |
| `report.retry_rate` | Deterministic ratio over attempts/logical requests with documented approved numerator/denominator counts attached | Decimal ratio | Version-bound governed projection | No (`NOT_PROJECTED_IN_V1`) | Denominator `0` or missing projection → `UNKNOWN` (undefined, not `0`) | Ranking engineers/models without scope context |
| `report.unknown_rate` | Unresolved/undetermined attempts ÷ total attempts in scope, with numerator and denominator | Decimal ratio | Version-bound governed projection | No (`NOT_PROJECTED_IN_V1`) | Denominator `0` or missing counts → `UNKNOWN`; timeout with no attributable provider generation is not 0 cost and not 0 unknown | Reporting unknown as zero |
| `report.unknown_count` | Count of attempts/records with no attributable provider evidence (`UNDETERMINED`) | Integer ≥ 0 | Version-bound governed projection | No (`NOT_PROJECTED_IN_V1`) | Missing segment → `INCOMPLETE`, not `0` | Implying the provider did not bill |
| `report.confirmed_provider_spend_breakdown` | Confirmed spend split by provider/model for the exact version scope | Decimal USD by dimension | Version-bound governed projection | No (only total in v1) | Unlinked spend disclosed separately; unresolved excluded | Extrapolating totals to missing provider records |
| `report.unlinked_spend_usd` | Confirmed provider spend not linked to any app attempt/invoice line | Decimal USD | Version-bound governed projection | No (`NOT_PROJECTED_IN_V1`) | Present-but-unlinked must be disclosed; absence of evidence → `UNKNOWN` | Assigning to a best-guess request |
| `incident.non_billing_summary` | Approved sanitized incident facts (affected keys, coverage reasons, diff digest) | Structured object | `v_approved_incidents` | Yes | Always carries `UNPUBLISHED_NON_BILLING_EVIDENCE`, `published_eligible=false`; never a report metric | Aggregating into customer charge/spend KPIs or a published report |

### v1-available vs `NOT_PROJECTED_IN_V1`

- **v1-available (from existing published report/scope projections or a deterministic typed tool):** `report.business_verdict`, `report.comparison_status`, `report.coverage_passed` + `evidence_state`, `report.known_provider_spend_usd`, `report.customer_charge_usd`, `report.invoice_amount_usd`, `report.spend_vs_invoice_discrepancy_usd` (derived by typed tool only), the three coverage counts, and `incident.non_billing_summary`.
- **`NOT_PROJECTED_IN_V1` (must return `UNKNOWN` / `SOURCE_NOT_PROJECTED_IN_V1` until a version-bound governed projection exists):** `report.billable_units`, `report.usage.request_intents`, `report.usage.provider_attempts`, `report.retry_rate`, `report.unknown_rate`, `report.unknown_count`, `report.confirmed_provider_spend_breakdown`, `report.unlinked_spend_usd`.

`report_versions` stores totals and scope metadata but does not store per-version `billable_units`, attempt/retry counts, or confirmed-provider-spend breakdown. Those values must not be guessed from aggregate columns or from another report version.

## 4. A1 governed-mart plan

1. **Version-keyed immutable projection (`metric_projection_v1`):** compute deterministically from the published `report_versions` row plus its `run_id` / `source_manifest_sha256`, and from the version's sealed scope evidence. Candidate implementation: a version-bound dbt mart `mart_atlas_report_kpis_v1` under `pipelines/dbt/models/marts/`, or a pure deterministic server-side metric module in the read service if the dbt profile is unavailable in API+DB profiles (ADR-007). Whichever path is chosen, both must produce identical Decimal strings from the same fixtures.
2. **No mutation of existing Core tables/views:** expose the projection through a new security-barrier view owned by `meterproof_view_owner` and granted `SELECT` only to `meterproof_read`, or serve it through the planned `GET /v1/reports/{report_version_id}/metrics` route using the same pure projection. The LLM never calculates arithmetic.
3. **Unknown-first projection:** rows exist only for values that are provably known for that exact `(tenant_id, report_version_id, source_manifest_sha256, run_id, scope, billing_period_id, origin)`. For every metric without sufficient projected evidence, the response explicitly carries `value: null`, `state: "UNKNOWN"`, and the matching `unknown_reason`.
4. **Proof of parity:** each metric requires a fixture with input, expected, and observed values, plus unknown fixtures: null invoice (`INVOICE_ABSENT`), missing projection (`SOURCE_NOT_PROJECTED_IN_V1`), `NOT_COMPARABLE`, and zero denominator (`UNKNOWN`, not `0`).
5. **Isolation tests (required in A1/A2):**
   - **Cross-version isolation:** a metric fetched for version A is never returned when asking for version B; differing `source_manifest_sha256` or `run_id` for the same scope/period yields a distinct key and no blending.
   - **Cross-scope isolation:** different `tenant_id`, `scope`, `billing_period_id`, or `origin` never leaks; mismatched tenant returns not-found/denied; mixed-scope aggregation is rejected.
   - **Decimal discipline:** all JSON assertions compare exact Decimal/decimal-string values, never binary float drift.
   - **Incident isolation:** `incident.non_billing_summary` never appears as a report metric and never contributes to spend, customer charge, or invoice KPIs.
6. **Receipt:** evidence, commands, Git SHA, expected/observed, negative controls, and limitations will be stored in `docs/gates/AG0/A0.2_receipt.md` (unsigned in A0; implementation evidence belongs to A1/A2).

## 5. Current evidence and limitations (A0.2)

- This document is the A0.2 catalogue and governed-mart plan. No mart, view, endpoint, or metric projection is implemented in A0; `pipelines/` and `services/` remain untouched.
- The only executed A0 checks are static/document checks and the schema/fixtures prepared for A0.3; runtime metric fixtures and governed-mart parity tests are pending A1/A2 implementation.
- No performance, latency, or accuracy claim is made here. No numerical target is a measured result.
