# P5 semantics note — in progress, admission rule clarified

Authority: DOMAIN_SPEC_v1.md, P4_STREAM_ADDENDUM.md, WAVE-07A D5 and
Amendments 1 and 2. This note does not introduce a new business rule. Manual
reference/parity acceptance remains pending.

Confirmed written semantics:

- Money periods are half-open `[start,end)`; knowledge uses immutable
  `first_observed_at <= as_known_at`.
- Select the latest admitted provider revision by `(first_observed_at,
  revision_number)` before period attribution/filtering. Superseded evidence
  cannot resolve an obligation or contribute spend.
- Linked provider spend follows the earliest admitted APP anchor ordered by
  `(occurred_at, first_observed_at, source_receipt_id)`.
- `UNKNOWN_PROVIDER_OUTCOME` remains an unresolved timeout obligation without
  attributable provider evidence. `UNLINKED_PROVIDER_EVIDENCE` remains
  unattributed evidence; neither implies zero cost or a verified spend scope.
- Ordinary money-period filtering is not an incompleteness exclusion. Preserve
  actual source exclusions separately from unresolved obligations.
- Distinct billed generations contribute separately to spend; a successful
  logical request contributes at most one charge unit. Use Decimal/fixed point
  and round the final customer-charge total once with `ROUND_HALF_EVEN`.

The advisor-approved D5 truth table for UNKNOWN attempt X in the money period
and latest provider revision R outside that period remains authoritative:

| Correlation | Resolution and attribution |
|---|---|
| R explicitly links to X by attempt identity | X resolved; R spend follows the in-period admitted APP anchor. |
| Same provider account and generation correlation | Same resolution and anchor attribution. |
| No correlation | X stays UNKNOWN; R stays unlinked in R's own period; R cannot clear X. |
| Superseded revision | Cannot resolve X or count as spend; use only the latest admitted revision. |

## Admission-time rule ? Amendment 2 (INCLUSION)

Sealed-manifest membership and `first_observed_at <= as_known_at` define
membership. Admission means admitted in the sealed snapshot, not admitted before
the historical knowledge instant. `admitted_at` is retained as required provenance
but is not another cutoff. An admission-time cutoff would require a new v2 rule,
ADR and owner authorization; it is outside this wave.

Thus `first_observed_at <= as_known_at < admitted_at` belongs in the computation
when the receipt is admitted in the sealed snapshot. The seal time and bundle
digest are part of the source-cut identity. Reproducibility is per sealed bundle,
not `as_known_at` alone.

Historical failing-before evidence stays external:
`wave07/p51-admission-time-semantic-stop.json`, tested code `0cc7863`, unchanged
G4 JAR `d2e05ee64e88af731d9585824a296fb7945fe10d634a71e3ba5b3b8f1c9e7d88`.
The original live cut must not be moved to hide this case. New healthy P5 Java
runs and mandatory D5 regressions remain required.

## Canonical diagnostic facts for the manual reference

Arrays are sorted sets of strings. Preserve the existing v1 timeout and exclusion
wording; do not erase differing facts in the comparator:

- No generation correlation: `<attempt>: UNKNOWN_PROVIDER_OUTCOME with no linked provider receipt`.
- Unresolved generation hint: `<attempt>: UNKNOWN_PROVIDER_OUTCOME with provider_generation_id <generation> but no linked provider receipt; cost is not inferred`.
- Unlinked admitted provider evidence in its money-period scope: `UNLINKED_PROVIDER_EVIDENCE: provider <provider>, account <account>, generation <generation>`.
- A late knowledge exclusion: `<source_event_id>: first_observed_at <observed> is after source cut <cut>`.
- Explicit caller/source exclusions remain exactly as declared. Ordinary money-period filtering adds no exclusion.

The unlinked item names a known source and account-qualified generation; it does
not assign it to a logical request. Both billed and explicitly not-billed
uncorrelated evidence stay unlinked. Superseded records contribute neither these
items nor resolved-attempt identities. Compare full facts without translation.

## Customer-success period versus provider-anchor period

DOMAIN_SPEC D3/D6 and the existing P3 exact-boundary regression distinguish the
two quantities. Provider spend uses the admitted APP anchor. Customer units use
APP_OBSERVED_SUCCESS receipts whose own occurred_at lies in the money period,
counting each logical request at most once in that period. An earlier intent or
observation does not move a later successful APP observation into another charge
period. The strengthened manual cross-period case therefore has November spend
0 but November unit 1 and charge .05. The initial strengthened-case answer of
unit 0 was incorrect; it and the failing P3 regression remain recorded externally.

## Presentation profiles

- The unpinned legacy branch of `independent_oracle` survives only for offline P1-fixture replay (`tests/unit/test_oracle_replay.py` and P1 contract fixtures).
- The pinned profile is canonical for P4+.
- Business values are identical across the two profiles; only diagnostic presentation formatting differs (`counted_invoice_source_event_ids` present as `[]` when invoice scope is excluded, and P5 diagnostic wording versus legacy P1 timeout wording).
