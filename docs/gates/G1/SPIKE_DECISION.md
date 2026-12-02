# SPIKE_DECISION — owner CONDITIONAL_GO recorded

| Field | Observed value |
|---|---|
| Gate | G1 / P1.5 owner decision recorded |
| Status | CONDITIONAL_GO recorded from owner chat; advisor review pending; this is not a G1 PASS. |
| Source state | P1.1–P1.4 checkpointed on branch `p1/wave-03-p1.1-g1`; P1.4 close commit `78c5fcd`; G0 signed PASS on `main` at `26bb764`. |
| Request use | 47 / 150 calls used; no provider request in P1.4. |
| Observed provider cost | Nine linked P1.1 generations each returned metadata with `total_cost` 0. No non-zero provider cost was observed. The two early 401 sessions have unknown usage deltas, so this is not a claim that total account spend across every attempt was zero. |
| Owner decision | CONDITIONAL_GO — see the verbatim decision below |

## Bounded real-provider scope observed

- P1.1 L1–L4 produced nine successful chat completions with documented generation IDs from `X-Generation-Id`, linked to `logical_request_id` and `provider_attempt_id`. Two L2 logical requests each have two distinct attempts; two L4 stream cuts were captured.
- P1.2 retrieved metadata for all nine captured generation IDs; each provider-stated `total_cost` was exact zero. L5 returned 404 four times and remains unresolved.
- Three L3 timeout attempts remain `UNKNOWN_PROVIDER_OUTCOME` with no documented generation ID or provider receipt. Their potential cost is not inferred as zero or billed.
- P1.3 and P1.4 exercise only the frozen SANDBOX/SYNTHETIC fixtures. F3 is synthetic and is not a real invoice. P1.4 proves reducer agreement only for those single-tenant fixture cases.

## Cost, usage, and budget

P1.1 and P1.2 successful live sessions each recorded key usage `0.252502529` before and after; both observed deltas were zero. The first two preflight sessions returned HTTP 401 before readings were available. Their deltas remain **UNDETERMINED** and cannot be counted as zero. Request use is 47/150. Provider calls remained within the USD 0/free-only authorization; no P1.4 provider calls occurred.

No paid run or owner export with non-zero provider cost has been observed. A concrete candidate condition for CONDITIONAL_GO is: `non-zero provider cost evidence (paid run or owner export) before P3; conditions do not block P2`.

## P1.4 mutation evidence

- M1 per-attempt billing: DIFFERENT on `billable_units` and `customer_charge_usd`; business verdict UNDETERMINED.
- M2 duplicate `source_event_id`: both reducers dedupe; EQUAL and both digests match baseline.
- M3 late correction: both exclude it and list it in `source_exclusions`; EQUAL.
- M4 repeated manifest: identical combined digest; changed manifest SHA returns NOT_COMPARABLE, never MISMATCH.
- M5 AST import guard: a temporary `pipelines.*` import is rejected; the actual Oracle scan passes.

Evidence: `docs/gates/G1/P1.4_receipt.md`, `tests/unit/test_oracle_import_guard.py`, and `tests/unit/test_p1_spike.py`.

## Owner options — evidence for and against

| Option | Evidence supporting the option | Evidence against / limitation |
|---|---|---|
| HUMAN_GO | Documented generation-ID correlation; successful P1.1/P1.2 key readings unchanged; timeout is explicitly unknown; P1.4 independent reducers agree on all five frozen candidates and catch M1–M5. | No non-zero provider cost evidence; three L3 unknowns; L5 has no provider record; F3 is synthetic; two 401 sessions lack usage readings; broader tenant collisions were not exercised. |
| CONDITIONAL_GO | The technical correlation path is demonstrated on bounded free-tier observations. The owner can condition later P3 work on a paid run or owner export before P3 while allowing P2. | The two 401 sessions have no before/after readings, so Amendment 01 A1-5(e) is not met and no executor pre-decision applies. No non-zero provider cost is present. |
| NO_GO / pivot to owner-export CLI | An owner-export path avoids dependence on provider-side generation lookup and could resolve unknown usage from an export if the owner supplies one. | Current live results demonstrate documented generation correlation and a successful free-only lookup path; no evidence shows that the pivot is required for the bounded correlation objective. |

The table is an evidence summary only. It does not recommend or select an option.

## Decision field

G1 DECISION: CONDITIONAL_GO; conditions: non-zero provider cost evidence (paid run or owner export) before P3; conditions do not block P2
