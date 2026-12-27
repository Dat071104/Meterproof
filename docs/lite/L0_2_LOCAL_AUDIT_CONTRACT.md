# L0.2 — Local Audit Contract and CLI UX Specification (Lite)

**Status:** IN_PROGRESS — specification and schema evidence complete; advisor review and LG0 owner signoff pending
**Milestone / Gate:** L0 / LG0
**Schema:** `contracts/jsonschema/lite_audit_report.v1.schema.json` (`meterproof.lite_audit_report.v1`)
**Implementation boundary:** L0 defines contracts and report shape only. The CLI command and local audit engine are
implemented in `L1`; nothing here claims an executable CLI already exists.

## Versioned local input adapter contracts

All local inputs are files supplied by the user. Adapters are versioned and fail closed with exit `4` on an unknown
version, missing required field, unsupported currency, unsupported rounding, ambiguous local timestamp, malformed
money string, negative/credit amount, or duplicate identity with conflicting content. No adapter reads a network URL,
provider management key, or remote API. Every timestamp field requires an RFC 3339 value with an explicit offset; a
naive or ambiguous local timestamp exits `4`. An empty CSV cell means the field is absent for every optional field; an
empty required cell is a missing required field and exits `4`.

| Adapter contract | Input format(s) | Required fields (canonical names) | Optional / mapped fields | Fail-closed conditions |
|---|---|---|---|---|
| `app_logs.v1` | JSONL one-object-per-line or CSV with header | `schema_version` = `app_logs.v1`, `source_receipt_id`, `source_event_id`, `logical_request_id`, `occurred_at` (RFC 3339 with offset), `timezone`, `outcome` (`REQUEST_INTENT`, `APP_OBSERVED_SUCCESS`, `APP_OBSERVED_FAILURE`, or `UNKNOWN_PROVIDER_OUTCOME`), `provider`, `model`; `provider_attempt_id` is required for every outcome except `REQUEST_INTENT` | `provider_generation_id` (correlation hint only), `provider_attempt_id` on `REQUEST_INTENT`, `http_status`, `latency_ms` | Duplicate `source_event_id` with different content (ignoring `source_receipt_id`), one `source_receipt_id` with two different `source_event_id` values, missing attempt ID on a non-intent outcome, unknown outcome, missing timezone/offset, invalid `http_status` (`missing`, `null`, or `""` means absent; any other value outside `100`–`599` exits `4`), malformed JSON/CSV or invalid field types |
| `provider_records.v1` | JSON array/envelope or CSV with header | `schema_version` = `provider_records.v1`, `source_receipt_id`, `provider_generation_id`, `provider`, `model`, `observed_at` (RFC 3339 with offset), `outcome` (`PROVIDER_CONFIRMED_BILLED` or `PROVIDER_CONFIRMED_NOT_BILLED`); `provider_cost_usd` is required non-null for `PROVIDER_CONFIRMED_BILLED` and must be absent or `null` for `PROVIDER_CONFIRMED_NOT_BILLED` | `provider_attempt_id` (explicit app linkage; empty cell means absent), usage token counts (integer; empty cell means absent), `currency` = `USD` | Missing generation ID, missing/ambiguous `observed_at` offset, billed record missing cost, not-billed record carrying cost, negative/invalid cost, non-USD currency, float money, duplicate `source_receipt_id` with different content, same `provider_generation_id` with differing outcome, cost, `provider`, or `model` (provider corrections are unsupported in v1; usage token counts are not compared; equal records merge per the generation rule below) |
| `invoice_export.v1` | CSV with header | `schema_version` = `invoice_export.v1`, `invoice_id`, `invoice_line_id`, `period_start`, `period_end`, `timezone`, `currency` = `USD`, `invoice_amount` (fixed-point USD string) | `line_amount`, `provider_generation_id`, `provider`, `model` | Unknown line identity, duplicate line identity with different content, non-USD currency, float money, missing/invalid/ambiguous period timestamp or timezone, differing `invoice_amount` values within one `invoice_id` |
| `policy.v1` | JSON object | `schema_version` = `policy.v1`, `policy_version`, `currency` = `USD`, `unit_price` (fixed-point USD string), `rounding` = `ROUND_HALF_EVEN`, `period_start`, `period_end` (RFC 3339 with offset, `period_start < period_end`), `timezone` (IANA name) | `billing_period_id`, `effective_from`, `effective_to`, `description` | Unknown rounding (only `ROUND_HALF_EVEN` is accepted), unknown currency, float or negative money, missing policy version, ambiguous/unknown timezone, invalid period order, `effective_from`/`effective_to` (when present) not covering `[period_start, period_end)` |

`REQUEST_INTENT` rows are valid app-log records only to establish pre-dispatch intent. They are excluded from attempt
population, counted in `inputs[].rows_excluded`, and disclosed in `coverage.exclusions`; a missing attempt ID on
`REQUEST_INTENT` is accepted.

Input money uses the Core D5 fixed-point representation `^(0|[1-9][0-9]{0,11})(\.[0-9]{1,12})?$` (no sign, no
leading-zero integer padding, at most 12 integer and 12 fractional digits). Negative amounts or credits are
unsupported in v1 and exit `4`; binary floats and exponent strings exit `4`.

## Money, policy and billing calculation

- `totals.currency` is required and const `USD`; `policy.currency` and input currency fields are `USD`.
- Report output scale is canonical: `customer_charge` has 2 fractional digits (`"0.05"`); every other report
  amount (`known_provider_spend`, `unattributed_provider_spend`, `invoice_amount`) has 12 fractional digits
  (`"0.020000000000"`). Arithmetic uses `Decimal`, never binary float.
- `policy_version` is a required non-blank report field pinned to `policy.v1.policy_version`.
- `totals.billable_units` is a required nullable integer `>= 0`: the number of distinct in-period
  `logical_request_id` values with at least one `APP_OBSERVED_SUCCESS` attempt; a logical request contributes at
  most one unit. `billable_units` and `customer_charge` are both `null` or both non-null; `app_logs_covered: true`
  requires both non-null.
- `customer_charge = billable_units × policy.unit_price`, rounded once on the total to `0.01` (2 decimals) using
  `policy.rounding`; rounded per line/request is not allowed. `policy.v1.rounding` accepts only `ROUND_HALF_EVEN`,
  like Core v1; any other value or a missing value exits `4`. Token-based customer pricing is unsupported in v1.
- `known_provider_spend` sums distinct confirmed-billed provider generations once each; it never counts by logical
  request or app attempt after linkage. `PROVIDER_CONFIRMED_NOT_BILLED` contributes a confirmed zero, not unknown
  spend. `unattributed_provider_spend` is the subset of `known_provider_spend` from billed records without a valid
  linked in-period attempt; it is `null` exactly when `known_provider_spend` is `null`.
- `invoice_amount` is observed, not policy-computed. An invoice belongs to the audit period only when its
  `period_start` and `period_end` are the same instants as the policy's `period_start` and `period_end`.
  `invoice_amount` counts once per distinct matching `invoice_id`, summed across matching invoices in the
  declared period. In a file with several invoices, those that lie entirely outside the period are excluded,
  counted and disclosed; the rest decide coverage. No matching invoice, or any invoice that overlaps the period
  without matching it, makes `invoice_covered: false`, `invoice_amount: null`, and `INCOMPLETE`. If any row of an
  invoice has `line_amount`, every row of that invoice must have `line_amount`, and their sum must equal
  `invoice_amount`; otherwise `invoice_covered: false`, `invoice_amount: null`, `INCOMPLETE`. Differing
  `invoice_amount` values within one `invoice_id` exit `4`.
- Provider spend differing from `customer_charge` is normal provider/customer margin, not `MISMATCH`. `MISMATCH` is
  only an observed invoice amount differing from `customer_charge`.

## Audit period, population, coverage and exclusions

- The audit period is half-open `[period.start, period.end)`, expressed with an RFC 3339 offset; the declared IANA
  `period.timezone` names the business timezone. `policy.v1` requires matching `period_start`, `period_end`, and
  `timezone`; `period_start < period_end`. If `effective_from` or `effective_to` is present, the effective window
  must cover the full declared period, else exit `4`.
- Link resolution runs against every valid non-`REQUEST_INTENT` app row in the file before period filtering, for
  both attempt-ID and generation-hint matching. `REQUEST_INTENT` rows never take part in linking. An app
  attempt's period comes from the `occurred_at` of its effective (post-coalescing) row, earliest if several agree;
  app-log population uses that `occurred_at` in `[start, end)`. "Absent" for a provider `provider_attempt_id`
  means absent from the whole app log (no `REQUEST_INTENT` row is a linking participant), not merely from the
  in-period subset.
- Provider records linked to an in-period attempt are included regardless of `observed_at` (late confirmation).
  Provider records linked to an out-of-period attempt are excluded, counted in `rows_excluded`, disclosed in
  `coverage.exclusions`, and produce no finding and no spend. Unlinked provider records observed outside
  `[start, end)` are excluded the same way. A conflicted generation is in the population when any claiming
  attempt found in the log is in-period; when no claiming attempt is in the log, when its observation time (the
  earliest merged `observed_at`) is in-period. Otherwise the conflicted generation is excluded without a finding,
  counted in `rows_excluded`, and disclosed in `coverage.exclusions`.
- An invoice belongs to the audit period only when its `period_start` and `period_end` are the same instants as
  the policy's. In a file with several invoices, invoices that lie entirely outside the period are excluded,
  counted in `rows_excluded`, and disclosed in `coverage.exclusions`; the remaining invoices decide coverage. No
  matching invoice, or any invoice that overlaps the period without matching it, gives `invoice_supplied: true`,
  `invoice_covered: false`, `invoice_amount: null`, and `INCOMPLETE`.
- Every excluded row is counted in `inputs[].rows_excluded` and its reason is disclosed in `coverage.exclusions`.
  Ignored duplicate rows (`duplicate_ignored`) count in `rows_excluded`; `REQUEST_INTENT` rows also count there. A
  missing link is not an exclusion by itself; it is a finding with its coverage consequences below.
- `app_logs_covered` / `provider_records_covered` are `true` when the corresponding file has at least one usable
  in-population row and the user did not declare it partial via repeatable CLI option
  `--partial app-logs|provider-records|invoice`. Header-only or no usable in-population row makes that source
  uncovered, its source totals `null` (`billable_units` + `customer_charge` for app logs; `known_provider_spend` +
  `unattributed_provider_spend` for provider records), and yields `INCOMPLETE`. A missing link does not change
  `app_logs_covered` or `provider_records_covered`.
- `invoice_supplied` is `false` only when `--invoice` was omitted; it requires `invoice_covered: false`,
  `invoice_amount: null`, and at least one exclusion entry stating no invoice was supplied. Supplying a header-only
  invoice, a partial invoice, no matching invoice, an invoice that overlaps the period without matching it, or
  failing the line-sum rule also makes `invoice_covered: false`, `invoice_amount: null`, and `INCOMPLETE`.
  `--partial invoice` without `--invoice` exits `4`.
- Lite cannot detect an undeclared truncated export or missing rows the user never disclosed. Every report's
  `weakened_guarantees_notice` and the limitations section must state that limit.
- Schema limit: JSON Schema cannot distinguish a real zero subtotal from a wrongly emitted zero, nor distinguish an
  empty file from a declared-partial file with valid zero rows using coverage booleans alone. L1.2 adapter tests
  must cover both cases; the schema enforces only the declared nullable/coverage pairing.

## Order of operations

The local audit pipeline is one fixed numbered order; no step may be reordered without changing the contract:

1. Parse and validate each supplied adapter file.
2. Deduplicate rows by the source identity keys below.
3. Normalise `APP_OBSERVED_FAILURE` rows without `http_status` and without `provider_generation_id` to
   `UNKNOWN_PROVIDER_OUTCOME`.
4. Coalesce app rows per `provider_attempt_id`: a known outcome (`APP_OBSERVED_SUCCESS` or `APP_OBSERVED_FAILURE`)
   supersedes `UNKNOWN_PROVIDER_OUTCOME`; duplicate agreeing known rows coalesce to one effective outcome; remaining
   success plus failure for one attempt, or differing `logical_request_id` values for one attempt, exits `4`. The
   effective row's `occurred_at` defines the attempt's period, earliest if several agree.
5. Merge provider records sharing one `provider_generation_id` by the generation rule below, keeping the earliest
   `observed_at` as the generation's observation time (ties by smallest `source_receipt_id`).
6. Resolve links against every valid non-`REQUEST_INTENT` app row in the file before period filtering, using the
   linkage precedence below.
7. Filter app attempts, provider records and invoices by the audit period; wholly out-of-period invoices are
   excluded, while an overlapping non-matching invoice or no matching invoice makes invoice coverage fail.
8. Decide coverage flags, exclusions and `unlinked_timeouts_count`.
9. Compute totals.
10. Emit findings and choose the verdict and exit code by the deterministic precedence below.

Therefore a statusless `APP_OBSERVED_FAILURE` followed by an `APP_OBSERVED_SUCCESS` for the same attempt normalises
first, coalesces to a success superseding the unknown outcome, and is a success with an `outcome_normalized` INFO
finding, not a success-versus-failure exit `4`.

## Identity, linkage, duplicate and normalization rules

Identity meanings follow `docs/contracts/DOMAIN_AND_EVIDENCE_CONTRACT.md`: `logical_request_id` is stable across
retries; `provider_attempt_id` is new per actual outbound attempt; `provider_generation_id` is provider-issued and
maps to at most one attempt; `source_receipt_id` and `source_event_id` remain source-owned evidence links.

### Source identity keys and duplicates

- `app_logs.v1` uses `source_event_id` as its source identity key. A redelivery may carry a new
  `source_receipt_id`, so compare content without that field. Rows with the same `source_event_id` and identical
  content count once and emit `duplicate_ignored` (`INFO`); the same `source_event_id` with different content exits
  `4`. One `source_receipt_id` appearing with two different `source_event_id` values exits `4` even if other fields
  agree.
- `provider_records.v1` uses `source_receipt_id` as its source identity key, then applies the same-generation rule
  below. The same `source_receipt_id` with identical content counts once and emits `duplicate_ignored` (`INFO`); the
  same `source_receipt_id` with different content exits `4`.
- `invoice_export.v1` uses `(invoice_id, invoice_line_id)` as its source identity key. Identical content counts once
  and emits `duplicate_ignored` (`INFO`); different content on the same line identity exits `4`.
- Identical content counts once with `duplicate_ignored` and the ignored duplicate row counts in `rows_excluded`;
  different content exits `4` for every adapter.

### Same-generation merging (`provider_records.v1`)

- Several records with the same `provider_generation_id`: if outcome, cost, `provider`, or `model` differs, exit `4`
  (provider corrections are unsupported in v1); usage token counts are not compared. Otherwise the generation's
  cost counts once.
- Merged records of one generation, agreeing or conflicting, keep the earliest `observed_at` as the generation's
  observation time. When `observed_at` ties, and whenever one record must be chosen or kept, choose the smallest
  `source_receipt_id`.
- When the attempt IDs are equal, or `provider_attempt_id` is present in only some of the records, keep one record
  using the known attempt ID (if any), resolving ties by the smallest `source_receipt_id`, and emit
  `duplicate_ignored` (`INFO`) for each collapsed record.
- When two records for the same generation carry two different non-null `provider_attempt_id` values, make no link
  and emit `conflicting_link` (`WARNING`); if billed, the cost still counts once in `known_provider_spend` and also
  in `unattributed_provider_spend` with its `unattributed_provider_spend` finding, yielding `UNDETERMINED`.
- On a conflict the generation is still one population record; every extra record collapsed into it counts in
  `rows_excluded`. The `source_ids` of conflict findings list every contributing `source_receipt_id` plus the
  `provider_generation_id`. Each collapsed extra record for one generation counts in `rows_excluded`
  (`provider`/`model` differences exit `4`; usage token counts are not compared).

### Linkage precedence

`REQUEST_INTENT` rows never take part in linking; their optional `provider_attempt_id` and generation hints are not
claims or eligible matches.

1. Match a provider record to an app attempt by non-null `provider_attempt_id` first, resolving against every valid
   non-`REQUEST_INTENT` app row in the file before period filtering. If that attempt exists but is out-of-period,
   the provider record is linked to an out-of-period attempt and is excluded. If the attempt ID is absent from the
   whole app log, no link is made; if its `provider_generation_id` is hinted by a real app attempt, that is a claim
   by two attempts under rule 3.
2. Use `provider_generation_id` only when the provider record has no `provider_attempt_id`: link it to the single
   app attempt whose correlation hint equals that generation ID, again resolving against every valid
   non-`REQUEST_INTENT` app row before period filtering. A generation links to at most one attempt. A matching
   attempt that is out-of-period makes the provider record linked-out-of-period and excluded. No app attempt
   hinting that generation is a no-generation-hint match; more than one hinting attempt is a claim by two attempts
   under rule 3.
3. A generation is "claimed by two attempts" whenever more than one distinct attempt claims it by any combination
   of app correlation hints and explicit `provider_attempt_id` values on provider records. This includes an app
   hint on one attempt colliding with an explicit `provider_attempt_id` for another attempt, an explicit
   `provider_attempt_id` absent from the log whose generation is hinted by a real attempt, and two different
   non-null provider attempt IDs on records sharing one generation. An app hint contradicts its attempt only when
   none of the generations explicitly linked to that attempt equals the hint; if one does, all of them link and
   `multiple_generations` applies. In contradiction or conflict cases no link is made; a billed cost is still
   known once in `known_provider_spend` but is unattributed, emitting `conflicting_link` (`WARNING`) plus
   `unattributed_provider_spend` (`WARNING`) when billed, and `UNDETERMINED`. Attempts left without a link follow
   the normal unlinked rules.
4. A provider `provider_attempt_id` absent from the whole app log yields no link unless rule 3 applies because a
   real attempt hints its generation; a billed record is unattributed provider spend and `UNDETERMINED`, while a
   not-billed record is `unlinked_not_billed` (`INFO`) only.
5. Attempts are never linked by timing, aggregate amount, model, or provider name.
6. Several distinct provider generations linked to one attempt sum each billed generation once; emit
   `multiple_generations` (`WARNING`) and make the spend scope `UNDETERMINED`.

### Outcome normalization and app-row coalescing

- Several app rows for one attempt: a known outcome (`APP_OBSERVED_SUCCESS` or `APP_OBSERVED_FAILURE`) supersedes
  `UNKNOWN_PROVIDER_OUTCOME`; duplicate agreeing known rows coalesce to one effective outcome. Both success and
  failure rows remaining for one attempt after normalization, or differing `logical_request_id` values for one
  attempt, exit `4`.
- An `APP_OBSERVED_FAILURE` with no `http_status` (`missing`, `null`, or `""`) and no `provider_generation_id` is
  normalized conservatively to `UNKNOWN_PROVIDER_OUTCOME` and disclosed with one `outcome_normalized` (`INFO`)
  finding per attempt, listing its `provider_attempt_id` plus every contributing `source_event_id`.

### Timeout and unlinked semantics (D4)

- An app attempt is **linked** when a provider record matches it under linkage precedence; otherwise it is
  unlinked.
- `coverage.unlinked_timeouts_count` is the number of **distinct** in-period `provider_attempt_id` values whose
  effective outcome is `UNKNOWN_PROVIDER_OUTCOME` (including normalized failures) and that are not linked to any
  provider record.
- Unlinked `UNKNOWN_PROVIDER_OUTCOME` attempts are never priced as zero and contribute nothing to
  `known_provider_spend`. `unlinked_timeouts_count >= 1` permits only `INCOMPLETE` or `UNDETERMINED`, requires one
  `unlinked_timeout` (`WARNING`) finding per unlinked attempt listing `provider_attempt_id` plus every
  contributing `source_event_id`, and never contributes a confirmed zero.
- An unlinked in-period attempt with effective outcome `APP_OBSERVED_SUCCESS` or `APP_OBSERVED_FAILURE` is not a
  timeout: it yields one `unlinked_attempt` (`WARNING`) finding per attempt listing `provider_attempt_id` plus
  every contributing `source_event_id`, is never priced as zero cost, and blocks a final verdict.
- `PROVIDER_CONFIRMED_NOT_BILLED` is positive evidence of a confirmed zero and contributes zero spend. An unlinked
  provider-only `PROVIDER_CONFIRMED_NOT_BILLED` record with no conflicting link emits `unlinked_not_billed` (`INFO`)
  only and does not make the scope undetermined by itself.

### Decision table for linkage and provider outcomes

Every row is a contract requirement for L1.2 tests; L0 specifies it and does not execute it. `REQUEST_INTENT` rows
are never attempts and never take part in linking, claims, or population.

| Situation | Link / spend contribution | Required finding | Verdict effect |
|---|---|---|---|
| In-period attempt linked to one or more `PROVIDER_CONFIRMED_BILLED` generations | Link established; each distinct generation's cost counts once in `known_provider_spend`; not unattributed | None, unless distinct generations for one attempt emit `multiple_generations` (`WARNING`); an app hint matching any explicitly linked generation does not contradict the attempt | Normal `VERIFIED_LOCAL_SCOPE` eligibility absent other findings; multiple generations -> `UNDETERMINED` |
| In-period attempt linked to `PROVIDER_CONFIRMED_NOT_BILLED` | Link established; contributes confirmed `0` | None | No unlinked/timeout block |
| Provider record linked (by attempt ID or unique generation hint) to an out-of-period attempt | Excluded from population; counted in `rows_excluded` and disclosed in `coverage.exclusions`; no spend contribution | None | No finding; attempt itself is out-of-period and excluded |
| Conflicted generation with any claiming attempt found in the log in-period | Still one population record; extra records count in `rows_excluded`; billed cost counts once in `known_provider_spend` and in `unattributed_provider_spend` | `conflicting_link` (`WARNING`), plus `unattributed_provider_spend` (`WARNING`) when billed; `source_ids` list every contributing `source_receipt_id` plus the generation ID | `UNDETERMINED` (or higher-precedence `INCOMPLETE`) |
| Conflicted generation with no in-period claiming attempt (including none found in the log) and observation time (earliest merged `observed_at`) outside the period | Excluded without a finding; counted in `rows_excluded` and disclosed in `coverage.exclusions` | None | No block |
| Unlinked `UNKNOWN_PROVIDER_OUTCOME` or normalized failure without status/generation | No link; `unlinked_timeouts_count` increments per distinct attempt; not priced as zero | One `unlinked_timeout` (`WARNING`) per attempt listing `provider_attempt_id` plus every contributing `source_event_id`; plus `outcome_normalized` (`INFO`) when normalized | Only `UNDETERMINED` or higher-precedence `INCOMPLETE` |
| Unlinked `APP_OBSERVED_SUCCESS` or effective `APP_OBSERVED_FAILURE` | No link; never priced as zero | One `unlinked_attempt` (`WARNING`) per attempt listing `provider_attempt_id` plus every contributing `source_event_id` | Cannot be `VERIFIED_LOCAL_SCOPE` or `MISMATCH` |
| Provider-only billed record with no attempt ID and no generation hint match (observed in period) | No link; cost counts once in `known_provider_spend` and in `unattributed_provider_spend` | `unattributed_provider_spend` (`WARNING`) | `UNDETERMINED` (or higher-precedence `INCOMPLETE`) |
| Provider-only not-billed record with no conflicting link | No link; contributes confirmed `0` | `unlinked_not_billed` (`INFO`) | No block by itself |
| Generation claimed by two attempts (hint-hint, hint-explicit, an explicit attempt ID absent from the log whose generation is hinted by a real attempt, or two explicit attempt IDs), or app hint contradicts an attempt because none of its explicitly linked generations equals the hint | No link by guess; billed cost still counts once in `known_provider_spend`; billed record also contributes to `unattributed_provider_spend` | `conflicting_link` (`WARNING`); billed record also carries `unattributed_provider_spend` (`WARNING`); `source_ids` list every contributing `source_receipt_id` plus the generation ID | `UNDETERMINED` (or higher-precedence `INCOMPLETE`) |
| Provider `provider_attempt_id` absent from the whole app log and its generation is not hinted by a real attempt | No link; billed cost counts once in `known_provider_spend` and `unattributed_provider_spend`; a not-billed row contributes confirmed zero | `unattributed_provider_spend` (`WARNING`) when billed; `unlinked_not_billed` (`INFO`) only when not billed with no other conflict | `UNDETERMINED` when billed (or higher-precedence `INCOMPLETE`); no block for not-billed only |
| Same provider generation repeated with equal outcome/cost and equal or partly-present equal attempt IDs | Counts once; one record uses the known attempt ID (ties by smallest `source_receipt_id`); extra row counts in `rows_excluded`; `provider`/`model` must agree and usage token counts are not compared | `duplicate_ignored` (`INFO`) | No block |
| Same provider generation repeated with equal outcome/cost but two different non-null attempt IDs | Count once; no link; billed cost also unattributed; extra row counts in `rows_excluded` | `conflicting_link` (`WARNING`), plus `unattributed_provider_spend` (`WARNING`) when billed; `source_ids` list every contributing `source_receipt_id` plus the generation ID | `UNDETERMINED` (or higher-precedence `INCOMPLETE`) |
| Same provider generation repeated with differing outcome/cost/`provider`/`model`, or duplicate source identity with different content | No merge; invalid input | Exit `4` contract error | No report |

## Verdict precedence, findings and exit codes

Verdict precedence is total: `exit 4` contract error > `INCOMPLETE` > `UNDETERMINED` > `MISMATCH` >
`VERIFIED_LOCAL_SCOPE`. All underlying findings are still emitted when a stronger blocker wins, so an
`invoice_difference` remains visible under `INCOMPLETE`/`UNDETERMINED` when both `app_logs_covered` and
`invoice_covered` are `true`.

- `VERIFIED_LOCAL_SCOPE` requires `app_logs_covered: true`, `provider_records_covered: true`,
  `invoice_supplied` true with `invoice_covered: true` or `invoice_supplied: false` with a no-invoice exclusion,
  `unlinked_timeouts_count: 0`, and only `INFO` findings.
- `MISMATCH` means only that the observed invoice amount differs from `customer_charge`. It requires all four
  coverage flags (`app_logs_covered`, `provider_records_covered`, `invoice_supplied`, `invoice_covered`) `true`,
  `unlinked_timeouts_count: 0`, and at least one `invoice_difference` finding; no warning finding may co-occur with
  a final `MISMATCH`. Provider spend versus customer charge is normal margin.
- `invoice_difference` is emitted only when both `app_logs_covered` and `invoice_covered` are `true`; a covered
  invoice differing from a partial or uncovered app-log charge emits no `invoice_difference` finding.
- `INCOMPLETE` requires at least one of: `app_logs_covered: false`, `provider_records_covered: false`, or
  `invoice_supplied: true` with `invoice_covered: false`; it also requires a `coverage_gap` finding and at least
  one `coverage.exclusions` entry. Any such coverage gap forces `INCOMPLETE` over other verdicts.
- `UNDETERMINED` requires a `WARNING` finding other than `coverage_gap` (for example `unlinked_timeout`,
  `unlinked_attempt`, `unattributed_provider_spend`, `conflicting_link`, or `multiple_generations`).
- `unlinked_timeouts_count >= 1` permits only `INCOMPLETE` or `UNDETERMINED` and requires an `unlinked_timeout`
  finding regardless of any invoice difference.
- `INFO` findings (`outcome_normalized`, `duplicate_ignored`, `unlinked_not_billed`) are emitted only when the
  affected effective record or generation is in the audit population; rows excluded by period filtering are
  disclosed in `coverage.exclusions` with no `INFO` finding.
- For `INCOMPLETE`, all applicable findings are emitted, including any `invoice_difference` when both coverage
  flags are true and timeout/attribution warnings.

Each finding requires non-blank `finding_id`, `category`, `severity`, `summary`, `suggestion`, and a non-empty
`source_ids` array of non-blank IDs. `source_ids` values are unique and sorted. Source identity values follow the
finding class:

- App findings (`unlinked_timeout`, `unlinked_attempt`, `outcome_normalized`, app `duplicate_ignored`):
  `unlinked_timeout`, `unlinked_attempt` and `outcome_normalized` emit one finding per attempt listing the
  `provider_attempt_id` plus every contributing `source_event_id`; app `duplicate_ignored` lists the
  `provider_attempt_id` plus the duplicate row's `source_event_id`. If the affected app row has no attempt ID,
  list only its `source_event_id`.
- Provider findings (`unattributed_provider_spend`, `conflicting_link`, `multiple_generations`,
  `unlinked_not_billed`, provider `duplicate_ignored`): the relevant `source_receipt_id` plus the
  `provider_generation_id`. A conflict finding for one generation lists every contributing `source_receipt_id`
  plus the `provider_generation_id`; an agreeing duplicate merge lists the ignored row's `source_receipt_id` plus
  the `provider_generation_id`.
- Invoice findings (`invoice_difference`, invoice `duplicate_ignored`): `invoice_id`, plus `invoice_line_id` when a
  specific line is at fault (for example a duplicate line identity); an invoice-total difference cites `invoice_id`.
- Rowless `coverage_gap`: the input role name (`app_logs`, `provider_records`, or `invoice`).

Category fixes severity:

| Severity | Categories |
|---|---|
| `ERROR` | `invoice_difference` |
| `WARNING` | `unlinked_timeout`, `unlinked_attempt`, `unattributed_provider_spend`, `conflicting_link`, `multiple_generations`, `coverage_gap` |
| `INFO` | `outcome_normalized`, `duplicate_ignored`, `unlinked_not_billed` |

Deterministic exit codes:

| Exit code | Condition | Meaning |
|---|---|---|
| `0` | `business_verdict == VERIFIED_LOCAL_SCOPE` | Local checks pass only within the declared covered local export scope; all coverage and finding requirements above hold. |
| `2` | `business_verdict == MISMATCH` | Covered local evidence shows invoice amount differing from policy-derived customer charge; requires `invoice_difference`. |
| `3` | `business_verdict == INCOMPLETE` or `UNDETERMINED` | Known mandatory segment/export space missing or partial (`INCOMPLETE`), or available evidence cannot resolve attribution/coverage/timeout (`UNDETERMINED`). |
| `4` | Input/contract error before a business verdict | Missing/unreadable file, unsupported version/currency/rounding, malformed JSON/CSV, invalid money/negative credit/timezone/period, duplicate conflicting identity/content/provider generation, line conflict, or output-path error. |

## CLI command surface

Target command surface for `L1` (specified here, implemented later):

```text
meterproof audit --app-logs <path> --provider-records <path> --policy <path> \
  [--invoice <path>] [--partial app-logs|provider-records|invoice]... \
  [--origin USER_LOCAL_EXPORT|SANDBOX|SYNTHETIC] \
  [--output-json <path>] [--output-html <path>]
```

| Option | Required | Meaning |
|---|---|---|
| `--app-logs <path>` | yes | Local `app_logs.v1` JSONL/CSV export |
| `--provider-records <path>` | yes | Local `provider_records.v1` JSON/CSV export |
| `--policy <path>` | yes | Local `policy.v1` JSON pricing/rounding/period policy |
| `--invoice <path>` | no | Local `invoice_export.v1` CSV; omitted sets `invoice_supplied: false`, `invoice_covered: false`, `invoice_amount: null` and requires a no-invoice exclusion |
| `--partial app-logs\|provider-records\|invoice` | no, repeatable | User declaration that an export is partial; forces that source's coverage flag to `false`, requires a corresponding exclusion entry, and yields `INCOMPLETE`; header-only/no usable rows additionally force that source's totals to `null`; `--partial invoice` without `--invoice` exits `4` |
| `--origin <value>` | no | Provenance label; default `USER_LOCAL_EXPORT`; allowed `USER_LOCAL_EXPORT`, `SANDBOX`, `SYNTHETIC` |
| `--output-json <path>` | no | Write deterministic schema-validated `meterproof.lite_audit_report.v1` JSON |
| `--output-html <path>` | no | Write deterministic escaped local HTML report with CSP meta header |

The command performs local file I/O only: no network call, no Docker requirement, no provider API call, no secret
read. On contract/input error (exit `4`) it must not write a report that claims a verdict; diagnostics go to stderr
without echoing raw prompts, secrets, raw record dumps, or unmasked sensitive fields.

## CLI UX examples (target behavior for L1)

```text
# Minimal local audit with JSON + HTML artifacts and a complete invoice
meterproof audit \
  --app-logs ./exports/app_logs.jsonl \
  --provider-records ./exports/provider_usage.csv \
  --policy ./policy.json \
  --invoice ./exports/invoice.csv \
  --output-json ./out/lite_report.json \
  --output-html ./out/lite_report.html
# -> exit 0 when declared local coverage is complete, invoice_supplied/invoice_covered are true,
#    no unlinked timeouts, only INFO findings at most, and invoice matches customer_charge.

# Audit without an invoice export (app-log, provider and policy checks only)
meterproof audit \
  --app-logs ./exports/app_logs.jsonl \
  --provider-records ./exports/provider_usage.csv \
  --policy ./policy.json \
  --output-json ./out/lite_report.json
# -> exit 0 only when app-log/provider coverage is complete and no non-INFO finding exists;
#    invoice_supplied=false, invoice_covered=false, invoice_amount=null, and exclusions contains no-invoice entry.

# Partial invoice export supplied
meterproof audit --app-logs ./app.jsonl --provider-records ./provider.csv \
  --policy ./policy.json --invoice ./invoice_partial.csv --partial invoice
# -> exit 3; business_verdict=INCOMPLETE; invoice_supplied=true, invoice_covered=false,
#    invoice_amount=null, coverage_gap finding, and exclusions names the partial invoice coverage.

# Same inputs with a covered invoice difference
meterproof audit --app-logs ./app.jsonl --provider-records ./provider.csv \
  --policy ./policy.json --invoice ./invoice.csv
# -> exit 2; business_verdict=MISMATCH; findings include invoice_difference ERROR with source_ids.

# A timeout attempt with no attributable provider generation
meterproof audit --app-logs ./app.jsonl --provider-records ./provider.csv --policy ./policy.json \
  --invoice ./invoice.csv
# -> exit 3; business_verdict=UNDETERMINED; coverage.unlinked_timeouts_count >= 1;
#    unlinked_timeout finding present; timeout is never priced as zero.

# Wrong or unsupported input version / negative credit
meterproof audit --app-logs ./app_v2.jsonl --provider-records ./provider.csv --policy ./policy.json
# -> exit 4; diagnostic names unsupported schema_version; no verdict report written.
```

## Report contract — `meterproof.lite_audit_report.v1`

`contracts/jsonschema/lite_audit_report.v1.schema.json` is a Draft 2020-12 JSON Schema with
`additionalProperties: false` and required top-level fields:

- `schema_version`: const `meterproof.lite_audit_report.v1`
- `guarantee_tier`: const `LITE_LOCAL_EXPORT_ONLY`
- `core_streaming_replay_executed`: const `false`
- `origin`: `USER_LOCAL_EXPORT` | `SANDBOX` | `SYNTHETIC`
- `generator_version`: non-blank string, no timestamp or file path
- `period`: explicit IANA `timezone`, RFC 3339 offset `start`, `end`, and `boundary` const `[start, end)`
- `policy_version`: required non-blank string
- `coverage`: `app_logs_covered`, `provider_records_covered`, `invoice_supplied`, `invoice_covered`,
  `unlinked_timeouts_count` (integer `>= 0`), and `exclusions` (array of non-blank strings)
- `totals`: required `currency` const `USD`, nullable 12-decimal `known_provider_spend`,
  nullable 12-decimal `unattributed_provider_spend`, nullable 2-decimal `customer_charge`, nullable integer
  `billable_units >= 0`, and nullable 12-decimal `invoice_amount`. `null` means "not established"; exact canonical
  strings such as `"0.000000000000"` / `"0.00"` mean observed zero. Numeric floats and negative money are rejected.
  - `invoice_covered: true` requires non-null `invoice_amount`; `false` requires `null`.
  - `provider_records_covered: true` requires non-null `known_provider_spend`; `false` permits a known partial
    string or `null`. `known_provider_spend` and `unattributed_provider_spend` are both `null` or both non-null.
  - `app_logs_covered: true` requires non-null `billable_units` and `customer_charge`; `billable_units` and
    `customer_charge` are both `null` or both non-null.
- `business_verdict`: `VERIFIED_LOCAL_SCOPE` | `MISMATCH` | `INCOMPLETE` | `UNDETERMINED`
- `findings`: array of objects requiring non-blank `finding_id`, `category`, `severity`, `summary`, `suggestion`,
  and non-empty `source_ids` of non-blank strings; category/severity pairing is schema-enforced.
- `inputs`: array with exactly one entry per required role `app_logs`, `provider_records`, `policy` and, exactly when
  `invoice_supplied: true`, `invoice` (three entries otherwise). Each entry has only `role`, 64-lowercase-hex
  `sha256`, `rows_accepted >= 0`, and `rows_excluded >= 0`; no paths and no timestamp, so output is deterministic.
- `weakened_guarantees_notice`: mandatory non-blank text that includes the undeclared-truncated-export limitation
  and the weakened-guarantees disclaimer.

Conditional `allOf` / `if` / `then` rules enforce: no-invoice coverage/exclusion/no-invoice input; invoice coverage
amount pairing; coverage-to-total pairing; timeout non-final verdict plus `unlinked_timeout` finding, and any
`unlinked_timeout` finding requires `unlinked_timeouts_count >= 1`; any `invoice_difference` finding requires
`invoice_covered: true` and a non-null `customer_charge` (and L1.2 emits it only when `app_logs_covered` is also
`true`); coverage gap forces `INCOMPLETE` and `INCOMPLETE` requires
a coverage gap condition, `coverage_gap` finding, and exclusion; verified allows only `INFO` findings; undetermined
requires non-`coverage_gap` warning; mismatch requires covered invoice and `invoice_difference` ERROR without
warnings; nonzero unattributed spend requires its warning and non-final verdict; finding severity/category pairing.

Negative controls and worked-example fixtures are in `tests/contracts/test_lite_audit_report_schema.py`,
`test_lite_audit_report_rules.py`, and `test_lite_audit_report_mutations.py`; fixtures are in
`tests/fixtures/contracts/lite_audit_report/`. Additive schema changelog entry is in
`contracts/jsonschema/CHANGELOG.md`; no existing frozen Core v1 schema was changed.

## Worked numeric examples

All examples are `SYNTHETIC` with `policy_version: "demo-v1"`, USD, unit price `0.05`, `ROUND_HALF_EVEN`, UTC
half-open period `2026-12-01T00:00:00Z` to `2026-12-02T00:00:00Z`, and `generator_version:
"meterproof-lite/0.1.0-dev"`. Each report is stored as a schema-valid fixture with full input provenance hashes.
`source_ids` follow the finding-class rules above and are unique and sorted.

| Example / fixture | Inputs (synthetic) | Billable units / customer charge | Known provider spend / unattributed / invoice amount | Findings (severity/category, source_ids) | Verdict / exit |
|---|---|---|---|---|---|
| Two successes for one request — `valid_verified_local_scope.json` | `req-1` has attempts `att-1`, `att-2` both `APP_OBSERVED_SUCCESS`; linked billed `gen-1=0.012`, `gen-2=0.008`; invoice `0.05` | `1` / `"0.05"` | `"0.020000000000"` / `"0.000000000000"` / `"0.050000000000"` | none | `VERIFIED_LOCAL_SCOPE` / `0` |
| Retry after timeout — `valid_undetermined_timeout.json` | `req-2`: timeout `att-A` (`evt-timeout-A`) `UNKNOWN_PROVIDER_OUTCOME` unlinked; retry `att-B` success linked billed `gen-B=0.009`; invoice `0.05` | `1` / `"0.05"` | `"0.009000000000"` / `"0.000000000000"` / `"0.050000000000"` | `WARNING/unlinked_timeout` (`F-TIMEOUT-1`; `["att-A","evt-timeout-A"]`) | `UNDETERMINED` / `3` |
| Invoice difference plus timeout — `valid_invoice_difference_plus_timeout.json` | `req-3`: timeout `att-T` (`evt-timeout-T`) unlinked; success `att-S` linked billed `0.010`; covered invoice `inv-3` `0.06` vs policy `0.05` | `1` / `"0.05"` | `"0.010000000000"` / `"0.000000000000"` / `"0.060000000000"` | `ERROR/invoice_difference` (`F-INVOICE-1`; `["inv-3"]`), `WARNING/unlinked_timeout` (`F-TIMEOUT-1`; `["att-T","evt-timeout-T"]`) | `UNDETERMINED` / `3` |
| Orphan billed record — `valid_orphan_billed_record.json` | `req-4`: success linked billed `gen-4=0.012`; provider-only billed `p-orphan-1`/`gen-orphan-1=0.003` with no attempt link; invoice `0.05` | `1` / `"0.05"` | `"0.015000000000"` / `"0.003000000000"` / `"0.050000000000"` | `WARNING/unattributed_provider_spend` (`F-ORPHAN-1`; `["gen-orphan-1","p-orphan-1"]`) | `UNDETERMINED` / `3` |
| No invoice — `valid_verified_without_invoice.json` | `req-5`: one success linked billed `0.012`; no invoice supplied; no-invoice exclusion | `1` / `"0.05"` | `"0.012000000000"` / `"0.000000000000"` / `null` | none | `VERIFIED_LOCAL_SCOPE` / `0` |
| Partial invoice — `valid_incomplete_partial_invoice.json` | `req-6`: one success linked billed `0.012`; partial invoice supplied, coverage not established; exclusion | `1` / `"0.05"` | `"0.012000000000"` / `"0.000000000000"` / `null` | `WARNING/coverage_gap` (`F-COVERAGE-1`; `["invoice"]`) | `INCOMPLETE` / `3` |
| Mismatch control — `valid_mismatch.json` | `req-1`: success linked billed `0.020`; covered invoice `inv-1` `0.06` vs policy `0.05` | `1` / `"0.05"` | `"0.020000000000"` / `"0.000000000000"` / `"0.060000000000"` | `ERROR/invoice_difference` (`F-INVOICE-1`; `["inv-1"]`) | `MISMATCH` / `2` |
| G1 out-of-period link excluded — `valid_out_of_period_link_excluded.json` | `att-prev` (`occurred_at 2026-11-30T23:59:59Z`) links `p-prev`/`gen-prev=0.010`; both excluded; in-period `att-in` links `gen-in=0.012`; invoice `0.05` | `1` / `"0.05"` | `"0.012000000000"` / `"0.000000000000"` / `"0.050000000000"` | none; app `1/1` and provider `1/1` rows accepted/excluded in `inputs[]` | `VERIFIED_LOCAL_SCOPE` / `0` |
| G4 same generation, several records — `valid_same_generation_duplicate.json` | `req-1` attempt `att-1` (`APP_OBSERVED_SUCCESS`); `p-1` (`att-1`, `gen-1=0.012`) and `p-2` (no attempt ID, `gen-1=0.012`); one record keeps `att-1`, `p-2` ignored; invoice `0.05` | `1` / `"0.05"` | `"0.012000000000"` / `"0.000000000000"` / `"0.050000000000"` | `INFO/duplicate_ignored` (`F-DUP-1`; `["gen-1","p-2"]`) | `VERIFIED_LOCAL_SCOPE` / `0` |
| G5 cross-mechanism claim conflict — `valid_cross_mechanism_conflict.json` | `att-1` (`evt-1`, `req-1`, `APP_OBSERVED_SUCCESS`) hints `gen-1`; `att-2` (`evt-2`, `req-1`, `APP_OBSERVED_SUCCESS`) no hint; `p-1` explicitly targets `att-2` with `gen-1=0.010`; both attempts unlinked, cost unattributed; invoice `0.05` | `1` / `"0.05"` | `"0.010000000000"` / `"0.010000000000"` / `"0.050000000000"` | `WARNING/conflicting_link` (`F-CONFLICT-1`; `["gen-1","p-1"]`), `WARNING/unattributed_provider_spend` (`F-UNATTR-1`; `["gen-1","p-1"]`), `WARNING/unlinked_attempt` (`F-UNLINKED-1`; `["att-1","evt-1"]`), `WARNING/unlinked_attempt` (`F-UNLINKED-2`; `["att-2","evt-2"]`) | `UNDETERMINED` / `3` |
| G6 statusless failure then success — `valid_statusless_failure_then_success.json` | `req-1` attempt `att-1`: row `evt-fail-1` `APP_OBSERVED_FAILURE` with no status/generation normalizes to `UNKNOWN_PROVIDER_OUTCOME`; row `evt-ok-1` `APP_OBSERVED_SUCCESS` supersedes it and links billed `p-1`/`gen-1=0.012`; invoice `0.05` | `1` / `"0.05"` | `"0.012000000000"` / `"0.000000000000"` / `"0.050000000000"` | `INFO/outcome_normalized` (`F-NORM-1`; `["att-1","evt-fail-1"]`) | `VERIFIED_LOCAL_SCOPE` / `0` |

## Weakened guarantees vs Core (INV-11)

The mandatory `weakened_guarantees_notice` and HTML report state that Core evidence is proven only for signed Core
scope and Lite does not inherit those mechanisms.

| Capability / guarantee | Core full stack (signed G0–G7 scope) | Lite local-export analysis (weakened) |
|---|---|---|
| Source ingestion | PostgreSQL WAL logical CDC via Debezium with source cut and snapshot protocol, plus authenticated private writes. | Reads user-supplied local files only (`JSON`/`JSONL`/`CSV`). No WAL/CDC, no database connection, no source-cut proof; cannot detect an undeclared truncated export. |
| Transport / replay | Real Kafka topics/offsets and Debezium -> Kafka delivery evidence. | No Kafka transport or offset vector; local file bytes are the only input evidence. |
| Stream processing | Real Flink keyed state, event-time watermarks, checkpoints, and independent Java implementation. | No Flink job, no checkpoint/watermark verification; deterministic local batch analysis only. |
| Independent comparison / oracle | Independent SQL/dbt, Flink shadow, and pure-Python oracle with mutation detection in Core receipts. | A single local audit implementation over supplied exports; it does not perform Core SQL-vs-Flink differential replay or oracle mutation proof. |
| Publication safety | Immutable report versions and CAS pointer in Core; stale publication refused. | Writes local report files chosen by the user; no Core publication pointer, no CAS guarantee, no immutable global report version. |
| Provider attribution / coverage | Explicit source coverage, observation window, origin, exceptions, and unknown-timeout semantics within declared Core scope. | Explicit local coverage booleans (`app_logs_covered`, `provider_records_covered`, `invoice_supplied`, `invoice_covered`), row counts/hashes, exclusions, origin (`USER_LOCAL_EXPORT`, `SANDBOX`, or `SYNTHETIC`), findings with severity/suggestion, and unlinked timeout count per D4; never claims global provider completeness. |
| Unknown timeout handling | Genuine timeout with no attributable generation is unknown, never inferred free or billed from an aggregate. | Same honesty rule locally: `unlinked_timeouts_count > 0` permits only `INCOMPLETE`/`UNDETERMINED`, requires `unlinked_timeout`, and is never zero-cost. |
| Money and time | Decimal/fixed-point USD, explicit rounding, explicit timezone and half-open `[start, end)`. | Same representation discipline on local adapters/reports: Core D5 fixed-point USD strings with 2/12-digit canonical output scale, declared rounding once on total, explicit timezone, half-open `[start, end)`; schema rejects floats/negatives. |

Core remains the authority for production-style CDC/replay/CAS claims. Lite reports are explicitly tagged
`guarantee_tier: "LITE_LOCAL_EXPORT_ONLY"` and `core_streaming_replay_executed: false` (`const: false`).

## Mandatory L1 checks and limitations

- **Schema-unenforceable mandatory L1.1 checks:** validate `period.start < period.end` (both RFC 3339 with
  offset); validate `period.timezone` and `policy.timezone` are real IANA zone names; validate `policy.period_start/
  period_end` match the audit period and effective window covers it; validate invoice/line sums and distinct
  `invoice_id` consistency; enforce no negative/credit money and `http_status` rules; validate all input adapter
  versions/required fields and `observed_at` offsets; reject `--partial invoice` without `--invoice`.
- **Schema-unenforceable mandatory L1.2 checks:** execute the numbered pipeline order, G1 out-of-period linkage
  exclusion, G3 identity keys, G4 generation merging, G5 cross-mechanism conflicts, G7 `source_ids` values and G8
  finding/coverage invariants; enforce earliest merged `observed_at` and smallest-`source_receipt_id` tie-breaks,
  invoice period-instant membership with wholly-outside exclusion and overlapping/no-match failure, conflicted
  generation population and absent-explicit-attempt claims, one finding per attempt with all contributing event
  IDs, INFO findings only in-population, and `invoice_difference` only when `app_logs_covered` and
  `invoice_covered` are both `true`; validate unique `finding_id` values within a report; compare Decimal
  `invoice_amount` against `customer_charge` to decide `MISMATCH` vs verified; ensure
  `billable_units = distinct in-period logical_request_id with APP_OBSERVED_SUCCESS`; recompute `customer_charge`
  with one final rounding; ensure `unattributed_provider_spend <= known_provider_spend`; ensure provider spend
  differs from customer charge is not treated as mismatch; emit every finding and exclusion deterministically.
- **Schema limit to test in L1.2:** the schema cannot tell a real zero subtotal from a wrongly emitted zero; tests
  must cover observed zero, absent source (`null`), and bogus zero under uncovered/partial coverage.
- This is a specification and schema; no CLI binary, adapter parser, or audit engine is implemented in L0.
- Local reports cannot prove source completeness beyond supplied files, cannot detect an undeclared truncated
  export, and cannot resolve a timeout without attributable provider evidence.
- Token-based customer pricing and historical provider corrections are unsupported in v1 and fail closed or remain
  out of contract rather than being guessed.
- Adapter compatibility for real provider exports remains fixture-backed work for `L2.1`; unsupported shapes must
  fail with actionable exit `4` diagnostics.
