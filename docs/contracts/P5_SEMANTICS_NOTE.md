# P5 semantics note — partial, blocked on admission-time clarification

Authority: DOMAIN_SPEC_v1.md, P4_STREAM_ADDENDUM.md, WAVE-07A D5 and
Amendment 1. This note does not introduce a new business rule. P5.2 has not
started acceptance; the manual reference and its exact serialized fact
vocabulary remain to be completed after the question below is resolved.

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

## Unsettled admission-time edge — D5 STOP

The new local source population has historical first-observed times in November,
but was actually admitted by the server on December 4 after the declared
`as_known_at = 2026-12-04T00:00:00Z`. The sealed snapshot explicitly contains
these admissions. SQL and oracle include all three receipts; the accepted G4
Java artifact excludes them because it checks both first-observed and admitted
timestamps against `as_known_at`.

DOMAIN_SPEC_v1 §D3 explicitly constrains first-observed time. The P4 addendum
requires admitted receipts/revisions but does not specify whether admission is
evaluated at the sealed database snapshot or at the historical knowledge instant.
The D5 cross-period truth table presupposes admitted evidence and does not settle
this question. No new admission cutoff is selected here.

Advisor must clarify whether a receipt present/admitted in the sealed snapshot,
with `first_observed_at <= as_known_at < admitted_at`, belongs in the computation.
If exclusion is intended and requires a frozen replay change, amend the work
order before changing it. If inclusion is intended, authorize the written
clarification before Java correction and its mandatory regressions. Merely moving
the fixture cut forward would avoid this case without resolving the observed
disagreement.

Executed evidence: external `wave07/p51-admission-time-semantic-stop.json`,
`wave07/p44-d85d05072a/p44-run-9556723aac71/p5-verification.json` and its complete
failure slice. Code `0cc7863299b9533882e8cc0a8c041d56d272cb36`; JAR remains
`d2e05ee64e88af731d9585824a296fb7945fe10d634a71e3ba5b3b8f1c9e7d88`.
Observed `DIFFERENT/UNDETERMINED`, validated transport proof, completed checkpoint
2, actual publisher refusal, zero report versions and unchanged pointer 0.

RESUME_POINT: advisor settles this admission-time edge, executor rechecks live
Git/resources, then completes P5.1 acceptance and P5.2 manual parity before
mutations. No Java behavior correction, parity acceptance or gate approval is
claimed by this partial note.
