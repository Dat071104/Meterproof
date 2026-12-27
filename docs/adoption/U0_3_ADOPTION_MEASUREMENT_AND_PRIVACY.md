# U0.3 — Adoption Measurement & Privacy Specification

**Milestone:** U0 · **Subphase:** U0.3 · **Gate:** UG0 · **Status:** `IN_PROGRESS` (specification only; UG0 unsigned `PENDING_OWNER_SIGNOFF`)

**Honest posture:** No adoption data has been collected. U0.1 demand statements are unvalidated hypotheses and U0.2 remains `NOT_STARTED` — awaiting real interviews. All metric thresholds and definitions below are specifications to be applied during real U0.2/U0.3 execution, not observed results. No counts, percentages, user numbers, or adoption claims are asserted in this document.

## 1. Measurement principles

- Measure **observed, opt-in behavior** and interview evidence only; never infer adoption from vanity metrics or repository traffic.
- Every metric below requires **explicit consent** and **opt-in** participation from the operator; there is no silent telemetry and no default-on data collection.
- Separate **synthetic/development** activity from **real operator** activity; synthetic runs never count toward adoption.
- Privacy by design: minimize data at collection, store anonymous codes rather than identities where possible, define retention per datum, and publish exactly what is collected.

## 2. Activation definition (opt-in, local, user-confirmed)

**Activation** is defined as the first time a consenting real operator completes all of the following on their own data within a declared reporting window, self-attested or recorded by an explicitly opted-in local instrument:

1. Installs or runs the local Lite workflow from the documented quickstart (without needing to read internal source).
2. Supplies their own provider usage/export data and produces a first versioned report for a declared scope and billing period.
3. Reviews the report's coverage, unknown/`UNDETERMINED` handling, and exclusion list, and saves the report artifact (JSON + HTML) locally.

Activation is a **self-attested, consent-based event**, not a server-side download count. An operator who only installs or opens documentation is **not** activated.

## 3. Retention definition (opt-in, repeat behavior)

**Retention** is defined as an activated, consenting operator producing at least one additional versioned report for a later declared billing period within a stated interval (target to be set only after real interviews; candidates: week-4 or next-month close). Retention requires repeated observed use on real periods; a repeat click, page view, or re-download of the same report does not count.

## 4. What is explicitly not counted as adoption

- GitHub stars are never counted as users, activation, or demand evidence.
- Repository views are never counted as users, activation, or demand evidence.
- CI installs are never counted as users, activation, or demand evidence (CI checks are not operator usage).
- Duplicates (duplicate installs), automated clones, forks, bot traffic, or repeated downloads are never counted as users.
- Documentation reads, issue reactions, and social posts are never counted as users or validated demand.

## 5. Data minimization and privacy rules (explicit prohibitions)

- Raw usage exports containing customer data or personal identifiers are prohibited from being collected for adoption measurement; only the minimum aggregated, anonymized signal with explicit consent may be recorded.
- Raw prompts are never collected, logged, or transmitted for measurement.
- Raw completions are never collected, logged, or transmitted for measurement.
- API keys, bearer tokens, provider credentials, and secrets are never collected, logged, or stored in any metric store, report, trace, or receipt.
- Customer names, emails, invoice numbers, and other personal data are never collected by adoption instrumentation; participants may redact artifacts before sharing.
- Raw provider invoice files are never collected by adoption instrumentation; participants may share redacted summaries with explicit consent.
- Atlas/LLM traces record only sanitized metadata (IDs, hashes, tool names, latencies, token counts, validation result) as specified in `docs/atlas/A0_4_PERFORMANCE_AND_COST_BOUNDARY.md`.

## 6. Consent, opt-in, and retention policy

- **Explicit consent** is required before collecting any interview note, artifact, or adoption metric; consent is recorded as a yes/no with date, scope, and withdrawal instructions. No interview is recorded or counted without opt-in consent.
- Participants may opt out at any time and request deletion; withdrawal never reclassifies prior consent into implied consent.
- Interview notes are stored as anonymized participant codes; recordings require separate explicit consent and are deleted after transcription unless the participant agrees otherwise.
- Adoption signal retention: interview notes and anonymized capture sheets retained until the end of U0/U1 evidence review, then reviewed for deletion; metric aggregates without identifiers may be retained for reporting with the stated purpose. No secrets are ever retained.
- The only repository-visible outputs are anonymized, aggregated summaries explicitly approved for the evidence receipts; raw notes are not committed to the public repo.

## 7. Evidence ledger (empty until real U0.2 execution)

| Metric | Definition | Data source | Consent required | Current state |
|---|---|---|---|---|
| Interviews completed | Count of screened-in real U0.2 interviews using the 10-question past-incident screener | Signed/redacted interview notes | Explicit consent before interview | `NOT_STARTED` — 0 conducted (no fabricated rows) |
| Activation rate | Consenting real operators meeting Section 2 activation / consenting real operators attempted | Opt-in local attestation | Explicit opt-in | Not measured |
| Retention | Consenting activated operators producing a later-period report / activated operators | Opt-in local attestation | Explicit opt-in | Not measured |
| Workflow time saved | Observed minutes for the operator's previous manual reconciliation vs METERPROOF workflow, from U0.2 interviews | Redacted interview notes | Explicit consent | Not measured (hypothesis only) |

**Zero fabricated rows:** this ledger intentionally contains no counts until real U0.2/U0.3 execution. UG0 remains unsigned `IN_PROGRESS`; no adoption claim is permitted before real evidence and an owner-signed UG0 gate receipt.
