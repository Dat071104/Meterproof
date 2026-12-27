# U0.1 — Adoption Persona, JTBD & Interview Screener

**Milestone:** U0 · **Subphase:** U0.1 · **Gate:** UG0 · **Status:** `IN_PROGRESS` (specification only; UG0 unsigned `PENDING_OWNER_SIGNOFF`)

**Needs-validation posture:** U0.2 remains `NOT_STARTED` — awaiting real external interviews. No interviews have been conducted; zero fabricated interviews, quotes, counts, or testimonials exist in this document.

## 1. Demand honesty boundary

HYPOTHESIS (UNVALIDATED — awaiting U0.2 real interviews) — Every persona trait, JTBD statement, pain claim, workaround claim, willingness-to-use/pay claim, and adoption statement in the demand sections below is an unvalidated hypothesis. No statement here is a finding of actual demand.

HYPOTHESIS (UNVALIDATED — awaiting U0.2 real interviews) — No interviews have been conducted, no participant was contacted, and zero participants, quotes, incident records, counts, testimonials, or user evidence are recorded. U0.2 stays `NOT_STARTED` until real interviews are performed with explicit consent under `U0_3_ADOPTION_MEASUREMENT_AND_PRIVACY.md`.

## 2. Target operational persona

HYPOTHESIS (UNVALIDATED — awaiting U0.2 real interviews) — The single target operational persona is the **AI application engineer** who owns or reviews production LLM usage; this is to be tested, not presumed.

| Attribute | Hypothesis |
|---|---|
| HYPOTHESIS (UNVALIDATED — awaiting U0.2 real interviews) — Role / ownership | Individual contributor or tech lead building application code that calls hosted LLM APIs (chat/completions, streaming, retries, timeouts, fallbacks across models); shares on-call or cost review duties for those features. |
| HYPOTHESIS (UNVALIDATED — awaiting U0.2 real interviews) — Organization stage | Small to mid-size product company running real customer traffic on a hosted model provider; the monthly provider invoice is a real line item reviewed by engineering and finance. |
| HYPOTHESIS (UNVALIDATED — awaiting U0.2 real interviews) — Daily tools | Application logs / structured request logs, provider usage/generation dashboard exports, provider billing/invoice CSV, spreadsheets, ad-hoc SQL/notebooks, log-search/observability tools, and possibly an LLM observability or cost dashboard. |
| HYPOTHESIS (UNVALIDATED — awaiting U0.2 real interviews) — Trigger moment | End-of-month or quarter invoice review, a customer billing question, a cost-spike alert, or a failed status-page incident where retries/timeouts are suspected of causing a mismatch between app logs, provider billing, and customer charges. |
| HYPOTHESIS (UNVALIDATED — awaiting U0.2 real interviews) — Accountable outcome | Explaining actual provider spend versus billed customer usage and invoice for a declared billing period/scope without dropping unresolved attempts or guessing. |
| HYPOTHESIS (UNVALIDATED — awaiting U0.2 real interviews) — What they do not want | Learning a new streaming platform, deploying a cluster, or handing raw prompts/completions/API keys to a third-party AI product; they want a deterministic, versioned, read-only audit defensible to finance and follow-up questions. |
| HYPOTHESIS (UNVALIDATED — awaiting U0.2 real interviews) — Failure they fear most | A confident report or AI summary that collapses retries by logical request, prices unresolved timeouts as zero, or labels an incomplete period as verified, leading to under-billing, over-claiming, or misreporting to finance. |

## 3. Job-to-be-done (JTBD)

HYPOTHESIS (UNVALIDATED — awaiting U0.2 real interviews) — Primary JTBD: when a production LLM-backed feature encounters retries, timeouts, failed or missing provider generation records, and month-end billing review arrives, the engineer wants to produce a repeatable, evidence-backed, versioned reconciliation of one declared scope and billing period that separates confirmed provider spend, billable logical requests, customer charges, invoice amounts, and unresolved/unknown attempts, so they can explain real spend and billing accurately without guessing, silently zeroing unknowns, or labeling incomplete coverage as verified.

> HYPOTHESIS (UNVALIDATED — awaiting U0.2 real interviews) — Supporting outcome: "I can tell which retries were billed once versus multiple times, and which timeouts remain `UNDETERMINED`."

> HYPOTHESIS (UNVALIDATED — awaiting U0.2 real interviews) — Supporting outcome: "I can hand finance a versioned report with explicit coverage and exclusions rather than a spreadsheet someone cannot re-run."

> HYPOTHESIS (UNVALIDATED — awaiting U0.2 real interviews) — Supporting outcome: "I can ask an AI analyst a plain-language question about a published report and get cited values from that exact immutable version, or an honest abstention."

> HYPOTHESIS (UNVALIDATED — awaiting U0.2 real interviews) — Supporting outcome: "Nothing sensitive (prompts, completions, API keys, customer identifiers) leaves my environment."

- HYPOTHESIS (UNVALIDATED — awaiting U0.2 real interviews) — Anti-JTBD (out of scope): automated provider management, making payments, changing provider settings, certifying financial statements, or replacing accounting systems are assumed unwanted rather than expected; this assumption must be tested in U0.2.

## 4. Current tools and alternatives matrix

HYPOTHESIS (UNVALIDATED — awaiting U0.2 real interviews) — Tool categories and their assumed fit below are hypotheses to test in U0.2; product names are category examples, not proven vendor claims or measured gaps.

| Alternative / tool category | How the engineer uses it today (hypothesis) | What it is assumed to do well | Where it is assumed to break for retries / timeouts / reconciliation | Data access / privacy implication | Cost model (hypothesis) | Evidence to collect in U0.2 |
|---|---|---|---|---|---|---|
| HYPOTHESIS (UNVALIDATED — awaiting U0.2 real interviews) — Provider usage & billing dashboards / exports | Download monthly usage, generation, or billing exports and spot-check spikes. | Authoritative for provider-side aggregate spend by model/key. | No app-side logical request view; retries/timeouts may be missing generation IDs or unlinked to app attempts; exports may be partial or late; timezone/window mismatches. | Provider-hosted; exports contain usage metadata. | Included with provider account. | Which exports, fields, formats, timezone; last export date; sample of missing/unlinked rows. |
| HYPOTHESIS (UNVALIDATED — awaiting U0.2 real interviews) — Provider invoice / finance billing CSV | Compare invoice total against internal cost estimates or spreadsheets. | Contractual bill total and invoice lines. | Invoice period boundaries may not match app periods; partial lines; aggregate-only; no link to individual app attempts. | Shared with finance/accounting. | Already paid for. | Invoice-to-usage reconciliation steps; where discrepancies arose. |
| HYPOTHESIS (UNVALIDATED — awaiting U0.2 real interviews) — Spreadsheets / pivot tables | Manually join app log export, usage export, and billing export; compute retries and totals. | Accessible; no engineering setup; finance-friendly. | Collapses retries by request ID; float/rounding drift; drops unresolved timeouts or treats them as zero; stale copies; not reproducible or versioned. | Local/shared; manual copy of potentially sensitive data. | Engineer time plus finance review time. | Actual reconciliation hours and number of rework loops in a past period. |
| HYPOTHESIS (UNVALIDATED — awaiting U0.2 real interviews) — Ad-hoc SQL / notebooks / one-off Python scripts | Query app DB/log store and join provider exports to compute spend/usage. | Flexible; can preserve attempt-level granularity if written carefully. | Non-reproducible and undocumented; timezone/half-open boundary bugs; missing generation IDs dropped or inner-joined away; no shared versioned artifact. | Accesses production DB/exports directly; script sprawl. | Engineering time to write and maintain. | Existing script/query snippets (sanitized); time spent; known bug cases. |
| HYPOTHESIS (UNVALIDATED — awaiting U0.2 real interviews) — App log search / observability / APM | Search timeouts, retries, and status codes around cost spikes. | Good at request-level debugging and counting attempts in app logs. | App-observed success is not provider billing evidence; no provider invoice join; retention windows; no billing-period reconciliation output. | Production telemetry; may contain PII. | Existing observability spend. | Retention window; whether attempt IDs and logical request IDs exist; past incident investigation time. |
| HYPOTHESIS (UNVALIDATED — awaiting U0.2 real interviews) — LLM observability / cost dashboards | Track token usage and estimated cost per request/feature; dashboards. | Real-time cost visibility and request traces. | Cost estimates may not match provider invoice; retry handling depends on instrumentation; not an audit of confirmed provider receipts or invoice. | Third-party or self-hosted telemetry; privacy review needed. | Subscription or self-host spend. | Whether the tool's numbers matched invoice; gaps found during a past discrepancy. |
| HYPOTHESIS (UNVALIDATED — awaiting U0.2 real interviews) — Finance/accounting ERP reconciliation | Finance compares invoice to budget or customer billing export. | Authoritative for accounting. | Cannot see app retries/timeouts or unlinked provider spend; finance asks engineering for explanations. | Enterprise finance systems. | Existing finance tooling. | The exact questions finance asked engineering after a past invoice. |
| HYPOTHESIS (UNVALIDATED — awaiting U0.2 real interviews) — Provider support escalation | Contact provider support to explain missing generation or charges. | Provider can sometimes explain a specific charge. | Slow, manual, no structured audit trail, not repeatable monthly. | Provider support portal. | Engineer time plus delay. | Past support tickets and resolution time. |
| HYPOTHESIS (UNVALIDATED — awaiting U0.2 real interviews) — Do nothing / trust headline dashboard number | Accept provider dashboard or rough estimate as truth. | Zero effort. | Retries undercounted, unknown attempts silently zeroed, incomplete windows undetected, no defensible evidence when challenged. | None. | Zero visible cost; hidden reconciliation risk. | Whether any prior period was materially misstated and discovered later. |

HYPOTHESIS (UNVALIDATED — awaiting U0.2 real interviews) — Perceived gap statement for METERPROOF: none of the listed alternatives is assumed to combine attempt-level retry preservation, confirmed-versus-unknown provider receipts, policy-versioned billable units/customer charge, invoice period alignment, explicit coverage/exclusion reporting, and a versioned read-only report with evidence citations in one local workflow. Only U0.2 interviews can validate whether this gap is real and recurring.

## 5. Structured interview screener (for U0.2 execution — not yet conducted)

**Purpose:** collect real past incidents, observed workflows, and observed costs — not hypothetical desirability ratings. Do not ask "would you use this?" as a primary question; anchor every question on a specific past period/incident and artifacts the participant actually produced. U0.2 is `NOT_STARTED`; this screener has not been administered to anyone.

**Screening criteria (to apply before scheduling a full interview):**

- Qualify if: within the last 12 months, the participant operated a production application making paid hosted-LLM API calls and personally participated in reconciling or explaining provider usage/billing/invoice versus app logs or customer billing.
- Deprioritize/exit if: no production LLM billing in the last 12 months, student/learning project only, or vendor/sales role with no operational billing experience. Record as screened-out; do not count toward U0.2 total.
- Consent and privacy: record explicit opt-in consent for anonymized notes only; do not request real API keys, raw prompts, completions, customer PII, or raw invoice files with personal data; participants may redact IDs; no audio/recording without separate consent; store anonymized notes per U0.3 privacy defaults.
- Format: 30–45 minutes; questions 1–2 confirm qualification; questions 3–10 capture past behavior. Probe for dates, artifacts shown, numbers observed, time spent, and who else was involved. No pitch or feature demo before question 10.

### 10-question past-incident screener

1. **Qualification and context:** Describe the production AI feature(s) you operated over the last 12 months — what model provider(s) you call, roughly what monthly call volume and spend, and what your role was in reviewing provider usage or invoices. *(Confirm production traffic and billing involvement in the last 12 months.)*
2. **Stack and identifiers:** In your app logs, what identifiers exist per request and per outbound attempt (for example, logical request ID, retry/attempt ID, provider generation/request ID, status/outcome, timestamps/timezone)? Which are reliably populated on retries and timeouts? *(Ask for a sanitized schema or redacted log sample shown on screen.)*
3. **Last real reconciliation incident:** Tell me about the most recent time your app-side usage, provider usage/billing, or customer charges/invoice did not line up. Walk me through what happened step by step, how you discovered it, and what you did first. *(Anchor: specific date/period; ask what the observed numbers were.)*
4. **Retries and timeouts in that incident:** In that incident, what happened with retries and timeouts? How did you count attempts versus logical requests, and what did you do with attempts that had no matching provider record or generation ID? *(Probe the actual method used and whether unknown attempts were included, excluded, or treated as zero.)*
5. **Artifacts and manual steps:** Show me (sanitized) the actual files/tools you used for that reconciliation — exports, spreadsheets, queries, scripts, or dashboards. How much time did each step take, and who else touched it? *(Observed cost: hours, people, rework cycles; request a redacted artifact.)*
6. **Where the process broke:** In that incident, where exactly did existing tools or the process fail or force a judgment call (for example missing generation ID, half-open timezone boundary, rounding difference, partial export window, unlinked spend, late invoice line)? What did you conclude and what was the final impact? *(Observed failure and cost, not opinion.)*
7. **Cost of the incident and frequency:** What did that incident cost in engineering time, finance follow-up, customer impact, or unrecovered/mis-billed dollars? How many similar incidents happened in the last 12 months, and what did each cost? *(Ask for concrete counts/amounts observed, with participant estimates labeled as estimates.)*
8. **Trust, evidence, and privacy constraints:** When you had to explain those numbers to finance, a customer, or leadership, what evidence did they ask for that you could not produce? What data must never leave your machine or be sent to a third-party service (prompts, completions, keys, customer identifiers, invoice files)? *(Past actual requests and observed privacy blockers, not hypothetical preferences.)*
9. **Alternatives tried or abandoned:** What tools, scripts, or workarounds have you already tried for this problem (including spreadsheets, SQL/notebooks, observability/cost tools, provider support tickets), and why did you keep, change, or abandon each? *(Observed switching behavior and actual time/money spent, not "would you use X".)*
10. **Last real audit/report need and current state:** When was the last time you had to hand someone a report of usage, provider spend, customer charge, or invoice reconciliation for a specific period? What format did they require, what was it used for, and what is your process today if the same month-end review happens next week? *(Observed artifact and current workaround; only here may the interviewer briefly note the proposed problem area without pitching features or asking desirability.)*

## 6. Per-interview capture sheet (empty — to fill only during real U0.2 interviews)

**No rows are filled in this document.** This sheet is a template for real U0.2 sessions only.

| Participant code | Qualification evidence | Incident date / period | Scope / volume (redacted as needed) | Observed tools | Observed time spent | Observed monetary discrepancy (if any) | Unknown / retry handling observed | Artifacts offered | Follow-up permission | Screening outcome |
|---|---|---|---|---|---|---|---|---|---|---|
| _(empty — no interviews conducted)_ | | | | | | | | | | |

**U0.2 continuation note:** after 8–12 real interviews (or an earlier stop if evidence is clearly negative), U0.2 must record evidence state honestly. If fewer than three observed real recurring pain cases exist, the wedge/packaging/domain must be reconsidered rather than rationalized. Never count GitHub stars, views, downloads, or duplicates as users (`U0.3`).

## 7. Known limitations and what this document does not claim

- No interviews have been conducted; zero participants, quotes, testimonials, incident counts, or costs are recorded. U0.2 remains `NOT_STARTED`.
- This document does not assert vendor capabilities, fees, or feature gaps as facts; those are hypotheses for participants to confirm or refute with their own observed tools.
- The U0.1 evidence receipt (`docs/gates/UG0/U0.1_receipt.md`) is unsigned `IN_PROGRESS`; UG0 cannot pass while U0.2 is unexecuted.
