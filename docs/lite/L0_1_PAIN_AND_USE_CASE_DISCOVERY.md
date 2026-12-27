# L0.1 — Pain and Use-Case Discovery (Lite)

**Status:** IN_PROGRESS — specification evidence complete; advisor review and LG0 owner signoff pending
**Milestone / Gate:** L0 / LG0
**Inputs reviewed:** `docs/milestones/lite/L0.md`, `docs/contracts/DOMAIN_AND_EVIDENCE_CONTRACT.md`, `docs/architecture/ARCHITECTURE_DECISIONS.md`, `docs/architecture/REPOSITORY_STRUCTURE.md`, and signed Core receipts under `docs/gates/G0`–`docs/gates/G7`.

## Demand honesty boundary

Every persona, market-demand, willingness-to-use, willingness-to-pay, or adoption statement below is tagged
`HYPOTHESIS (UNVALIDATED — awaiting U0 interviews)`. This document contains **no** user interview results,
testimonials, customer quotes, adoption counts, or revenue claims; none were collected for L0.1. Demand
validation is deferred to Track Adoption `U0` after this specification stage. The only proven inputs at L0.1
are the signed Core `G0`–`G7` technical receipts and the local export contract design described here.

## Target operational personas

### Persona A — Indie AI app developer

`HYPOTHESIS (UNVALIDATED — awaiting U0 interviews)`: an individual developer or tiny team runs an AI app
that calls one hosted model provider, keeps app request logs locally, and downloads occasional provider
usage/generation exports and a billing CSV. Their assumed pain is not knowing whether retries, failed
responses, or missing provider generation records make local usage and provider cost disagree. Their
assumed task is a one-command local audit that needs no cluster, account, or cloud deployment.

### Persona B — Early-stage backend / data engineer

`HYPOTHESIS (UNVALIDATED — awaiting U0 interviews)`: an engineer inherits app logs, provider exports, and
invoice files in mixed JSONL/CSV shapes and must reconcile known provider spend, billable logical requests,
and invoice amounts for a declared period. Their assumed pain is ad-hoc spreadsheet/SQL reconciliation that
collapses retries by logical request, drops unresolved timeouts, mishandles half-open UTC/local boundaries,
or rounds money inconsistently. Their assumed task is a repeatable local audit that emits a versioned JSON
report plus a readable HTML artifact with explicit coverage and exclusions.

### Persona C — FinOps / billing auditor using local exports

`HYPOTHESIS (UNVALIDATED — awaiting U0 interviews)`: a finance-facing reviewer receives exported billing
rows and provider usage files, but has no access to the application database or streaming platform. Their
assumed pain is distinguishing a genuine mismatch from incomplete exports, unlinked provider spend, or a
known timeout whose provider outcome cannot be attributed. Their assumed task is a local report that keeps
unlinked timeouts `UNDETERMINED`, never treats missing provider attribution as zero cost, and states its
weakened guarantees relative to Core.

## Interview guide (for U0; not yet executed)

`HYPOTHESIS (UNVALIDATED — awaiting U0 interviews)` — these are planned questions only, with no invented
answers or counts.

1. Which files can you export today (app logs, provider usage/generation records, invoice/billing CSV), and
   in what formats and timezone?
2. What event identifiers exist in each file, especially `logical_request_id`, `provider_attempt_id`, and
   `provider_generation_id`?
3. How do you currently reconcile provider spend, customer charges, and invoice amounts, and where does that
   process break on retries or timeouts?
4. What makes a local audit trustworthy enough to use, and which guarantees must be visibly marked weaker
   than a full streaming/CDC system?
5. What must never leave your machine (prompts, completions, API keys, customer identifiers)?
6. What report format (JSON, HTML, CI artifact) and exit behavior would fit your workflow?
7. Which export adapters would you use first, and what shapes are unsupported today?
8. What would make you abandon the tool during a first run?

## Local input files and field mapping

These are target local inputs for the Lite contract in `L0.2`, not claims that adapters already exist.
All money fields are fixed-point Decimal/USD strings at the adapter boundary; no binary float is accepted.

| Local input | Supported formats | Contract version | Field mapping to core evidence concepts | Coverage / limit notes |
|---|---|---|---|---|
| App request logs | JSONL (one object per line) or CSV header row | `app_logs.v1` | `logical_request_id` -> stable business action; `provider_attempt_id` -> new per outbound attempt (absent only on `REQUEST_INTENT`, which is accepted, excluded and counted); `source_event_id` -> app dedup key (a redelivery may change `source_receipt_id`, so content is compared without it; identical content counts once, different content or one `source_receipt_id` with two `source_event_id` values exits `4`); `source_receipt_id` -> persisted observation identity; `occurred_at` + UTC offset/timezone -> event time; `outcome` -> app-observed status; optional `provider_generation_id` is a correlation hint only; `REQUEST_INTENT` rows never participate in linking | One row per actual attempt; never collapse attempts by logical request; app-observed success is not provider billing evidence |
| Provider generation/usage exports | JSON (array or envelope) or CSV | `provider_records.v1` | `provider_generation_id` -> provider identity; `source_receipt_id` -> provider dedup key then same-generation merge (earliest `observed_at`, ties by smallest `source_receipt_id`; differing outcome, cost, `provider` or `model` exits `4`; usage token counts are not compared); optional `provider_attempt_id` -> app linkage; `provider` / `model` -> provider and model; `observed_at` (RFC 3339 with offset) -> observation time; `provider_cost_usd` (string, required for `PROVIDER_CONFIRMED_BILLED`, absent/null for `PROVIDER_CONFIRMED_NOT_BILLED` which contributes confirmed zero) -> known provider charge; `outcome` -> confirmed billed / not billed if positively supported | Missing `provider_generation_id` or unlinked timeout cannot be resolved from an aggregate; unknown attempts remain unresolved, never zero |
| Billing / invoice export | CSV with header row | `invoice_export.v1` | `invoice_id`, `invoice_line_id` -> invoice references and line dedup key (identical duplicate line counts once, different content exits `4`); `period_start` / `period_end` + `timezone` -> declaration of half-open `[start, end)`; only an invoice whose period start/end are the same instants as the policy's belongs to the audit period (wholly out-of-period invoices are excluded, counted and disclosed; no matching invoice or an overlapping non-matching invoice makes coverage incomplete); `currency` = `USD`; `line_amount` / `invoice_amount` (string) -> observed invoice amounts (line amounts all-or-none and must sum to the invoice total); optional `provider_generation_id` -> provider linkage | Partial invoice lines/windows, overlapping non-matching or no matching period, or line-total mismatch mark coverage incomplete; observed invoice amount is not the policy-derived customer charge |
| Local pricing policy | JSON object | `policy.v1` | `policy_version` -> pinned human policy identity; `currency` = `USD`; `unit_price` (string) -> per-unit price; `rounding` -> `ROUND_HALF_EVEN` only (Core v1 policy; any other value or missing value exits `4`); `timezone` and required `period_start` / `period_end` (with optional `billing_period_id`) -> period context; `effective_from` / `effective_to` -> policy validity that must cover the period | Policy contains no provider management key or API secret; unsupported rounding/currency/schema version fails closed |

## Taxonomy — why local AI usage and billing audits fail

| Failure mode | What happens in naive local analysis | Required Lite treatment |
|---|---|---|
| Timeout/retry cardinality collapse | Retries are grouped by `logical_request_id`, so multiple `provider_attempt_id` attempts become one row; provider charges are undercounted or app failures are hidden. | Preserve one record per `provider_attempt_id`; keep logical request separate; apply retry-aware identity rules from the domain contract. |
| Missing `provider_generation_id` | An app timeout without a provider ID is dropped from cost totals or silently priced as zero. | Keep the attempt explicitly unresolved; a genuine timeout without attributable generation remains `UNDETERMINED`, never zero-cost. |
| Half-even rounding drift | Binary floats or inconsistent rounding produce cent-level differences when multiplying policy price by billable units. | Use Decimal/fixed-point strings, `ROUND_HALF_EVEN` only (v1 policy), pinned policy version, and USD; never binary float arithmetic. |
| Timezone half-open `[start, end)` drift | Local-time strings or inclusive end boundaries pull in records from the next period or drop records at midnight. | Require explicit timezone and half-open `[start, end)` period declaration; reject records outside the declared window or record exclusions. |
| Partial export windows | An export starts after the period start or omits a source segment, but the report still says verified. | Record `app_logs_covered`, `provider_records_covered`, `invoice_supplied`, `invoice_covered`, and `exclusions`; a missing known mandatory segment yields `INCOMPLETE`, not `VERIFIED_LOCAL_SCOPE`. An unsupplied optional invoice is recorded as `invoice_supplied: false` with a no-invoice exclusion and permits `VERIFIED_LOCAL_SCOPE` for app-log, provider and policy checks only. |
| Unlinked provider spend | Provider spend appears without a matching app attempt or invoice line (or vice versa) and is forced onto a best guess. | Report unlinked spend explicitly; existence of unlinked timeouts or unresolved linkage blocks `VERIFIED_LOCAL_SCOPE` (schema conditional enforces non-verified verdict). |

## Proven technical feasibility vs unvalidated market demand

| Dimension | Status at L0.1 | Evidence / deferral |
|---|---|---|
| Core technical feasibility | **PROVEN within signed Core scope** | Signed Core receipts `G0` (`docs/gates/G0/G0_GATE_RECEIPT.md`), `G1` conditional-go record (`docs/gates/G1/G1_GATE_RECEIPT.md`), `G2`–`G6` signed `PASS`, and `G7` signed `PASS` on 2026-12-24 (`docs/gates/G7/G7_GATE_RECEIPT.md`, `DEC-0036`) demonstrate real PostgreSQL WAL/CDC -> Kafka -> Flink differential replay, independent SQL/dbt and pure-Python oracle, temporal replay, CAS publication, fault matrix, and honest evidence receipts. |
| Lite local-export technical feasibility | **PROVEN only at specification/contract/scaffold level for L0** | This wave defines the local audit contract, typed `lite_audit_report.v1` schema, ADR-009 packaging/security design, and AST import-boundary scaffold. Actual CLI/audit engine execution belongs to `L1`–`L3` and is not claimed here. |
| User demand, adoption, and willingness to pay | `HYPOTHESIS (UNVALIDATED — awaiting U0 interviews)` | Persona pains, file availability, workflow fit, and value propositions above are `HYPOTHESIS (UNVALIDATED — awaiting U0 interviews)`. No interviews, testimonials, activation counts, or repeat-use numbers exist in this repository for Lite. |
| Guarantee transfer from Core to Lite | **Explicitly not transferred** | Core's streaming replay, WAL/CDC, Flink checkpoints, CAS publication, and oracle evidence do not prove Lite performs them. Lite operates only on user-supplied local exports with weakened guarantees documented in `L0.2` and `INV-11`. |

## L0.1 completion boundary and limitations

- This document separates proven Core feasibility from unvalidated Lite demand and marks every demand/market
  assumption with `HYPOTHESIS (UNVALIDATED — awaiting U0 interviews)`.
- No user interviews were conducted in L0.1; no adoption, pricing, or market-size claim is made.
- Input field mappings are design targets for the versioned adapters; adapter implementation and fixture-backed
  compatibility tests are scheduled for `L2.1` and the local CLI/engine for `L1`.
