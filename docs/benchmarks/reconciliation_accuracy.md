# Reconciliation Accuracy: Four Approaches on 29 Fault-Injection Scenarios

## Summary

We evaluated four reconciliation strategies on the same 29 synthetic fault-injection scenarios running on a local PostgreSQL → Debezium → Kafka → Flink stack. Each scenario produced a SQL/dbt candidate and a streaming Flink candidate from identical sealed inputs, and each was labelled in advance from how the fault was constructed, never from an evaluator's output.

| Approach | Decision rule |
|---|---|
| **dbt-only (B0)** | Accept when `dbt build` and its tests pass for the scenario; never reads Flink, coverage, or verification decisions. |
| **Totals parity (B1)** | Accept when SQL and Flink aggregate totals are exactly equal on six money and unit fields; checks no rows, scope, coverage, or source-cut alignment. |
| **Row diff (B2)** | Accept when the canonical row-level SQL-versus-Flink diff is empty, including unresolved and excluded rows; interprets no coverage or admission rule. |
| **METERPROOF** | Read the persisted verification decision: source-cut alignment, scope coverage, independent pure-Python oracle, SQL/Flink comparison, admission rules, and CAS-fenced publication. |

All scenario data is synthetic. External cost was USD 0, execution was local and serial, and no production, pilot, or customer data was involved.

## Scenario Mix

| Scenario class | Count | What it represents |
|---|---:|---|
| Healthy, covered, SQL = Flink | 10 | Correct facts with sufficient evidence; should be accepted. |
| Wrong facts or established reconciliation mismatch | 4 | Mutated pricing/count logic or SQL/Flink agreement that disagrees with the invoice; must not be accepted. |
| Divergent stream, correct SQL report | 3 | SQL report is correct but the Flink shadow report diverges; a shadow-defect detection and availability trade-off. |
| Insufficient evidence / must abstain | 11 | Timeouts without a provider generation, unlinked provider spend, duplicate/out-of-order delivery, and incomplete or non-comparable evidence; must not be silently accepted. |
| Not comparable source cut | 1 | Engine descriptors come from different cuts; reported separately and not counted as a reconciliation mismatch. |
| **Total primary scenarios** | **29** | All 29 completed with valid setup; 75 total catalogue items include auxiliary tiers, repeats, and excluded cases kept out of these denominators. |

## Decision Outcomes

Counts are out of each class total.

| Class (n) | dbt-only | Totals parity | Row diff | METERPROOF |
|---|---|---|---|---|
| Healthy (10) | Accept 10 | Accept 10 | Accept 10 | Accept 10 |
| Wrong/mismatch (4) | Accept 4 | Accept 1, Reject 3 | Accept 1, Reject 3 | Abstain 3, Reject 1 |
| Shadow divergent, SQL correct (3) | Accept 3 | Reject 3 | Reject 3 | Abstain 3 |
| Insufficient evidence (11) | Accept 11 | Accept 4, Reject 7 | Accept 4, Reject 7 | Accept 1, Abstain 10 |
| Not comparable (1) | Accept 1 | Accept 1 | Accept 1 | Not comparable 1 |

## Safety, Abstention, and Localization

For parity baselines, "accept" is a counterfactual accept-and-publish policy; for METERPROOF, "accept" is an observed persisted publication. Percentages in brackets are descriptive 95% Wilson intervals for this fixed synthetic set; they are not random-sample confidence intervals.

| Metric | dbt-only | Totals parity | Row diff | METERPROOF |
|---|---|---|---|---|
| Unsafe acceptance on 15 wrong / mismatch / insufficient-evidence scenarios | 15/15 (100%) [79.6%, 100%] | 5/15 (33.3%) [15.2%, 58.3%] | 5/15 (33.3%) [15.2%, 58.3%] | 1/15 (6.7%) [1.2%, 29.8%] |
| Wrong-report acceptance (9 established-wrong scenarios) | 9/9 (100%) [70.1%, 100%] | 2/9 (22.2%) [6.3%, 54.7%] | 2/9 (22.2%) [6.3%, 54.7%] | 1/9 (11.1%) [2.0%, 43.5%] |
| Reconciliation-mismatch acceptance (1 scenario) | 1/1 | 1/1 | 1/1 | 0/1 |
| Insufficient-evidence acceptance (11 scenarios) | 11/11 (100%) [74.1%, 100%] | 4/11 (36.4%) [15.2%, 64.6%] | 4/11 (36.4%) [15.2%, 64.6%] | 1/11 (9.1%) [1.6%, 37.7%] |
| False block on 10 healthy scenarios | 0/10 | 0/10 | 0/10 | 0/10 |
| Shadow-defect detection (3 scenarios) | 0/3 | 3/3 | 3/3 | 3/3 |
| Abstention correctness on 11 must-abstain scenarios | 0/11 | 0/11 | 0/11 | 10/11 (90.9%) [62.3%, 98.4%] |
| Exact localization of affected `(origin, case, field)` tuples | Not applicable | Not applicable | 13/13 detected; 2 missed of 15 targets | 13/13 detected; 2 missed of 15 targets |

Two scenarios explain the remaining gaps:

- **Duplicate redelivery.** METERPROOF accepted one must-abstain scenario where a provider usage record was delivered twice across a source cut. Its idempotent deduplication kept one canonical event and verified the sealed cut, while the pre-registered gold comparison classed the captured SQL facts as wrong on counted invoice event IDs, provider spend, and source exclusions. That single case accounts for METERPROOF's 1/15 unsafe acceptance, 1/9 wrong-report acceptance, and 1/11 insufficient-evidence acceptance. It is reported as a scored failure, not excluded or relabelled after the result.
- **Application-first event order.** A second scenario had a realized SQL-fact mismatch against gold on counted invoice source event IDs. METERPROOF abstained and denied publication there, so it did not become an unsafe acceptance. That makes two prediction reversals disclosed in the results; neither was removed from the denominators.

On the three shadow-divergence scenarios the SQL report itself is correct, so dbt-only acceptance is a safe SQL-result acceptance rather than a wrong-report event. Totals parity, row diff, and METERPROOF all detect the stream divergence (3/3) at the cost of declining to publish the correct SQL result on those scenarios. On the one reconciliation-mismatch scenario SQL and Flink agree row-for-row, so row/totals parity accept it while METERPROOF rejects it against the invoice.

## Timing

Timing is from the same 29-scenario run on one local workstation. Artifact-evaluation time is the time to evaluate persisted evidence; the METERPROOF database lookup is a separate persisted-decision read and is not end-to-end verification compute time. No speed-superiority claim is made.

| Measurement | n | p50 | p95 |
|---|---:|---:|---:|
| dbt-only artifact evaluation (ms) | 29 | 0.036 | 0.077 |
| Totals parity artifact evaluation (ms) | 29 | 0.062 | 0.184 |
| Row diff artifact evaluation (ms) | 29 | 0.216 | 2.091 |
| METERPROOF artifact evaluation (ms) | 29 | 0.026 | 0.065 |
| METERPROOF persisted decision DB lookup (ms) | 29 | 57.156 | 85.538 |
| Shared end-to-end case wall time (s) | 29 | 117.024 | 189.376 |

## Execution Notes

- All 29 primary scenarios passed setup validation; no scenario was dropped or marked invalid.
- Four scenarios required a second attempt because the first attempt hit a transient CDC delivery timeout after container lifecycle changes; each passed on attempt 2 under the pre-declared two-attempt limit. Attempt-1 and attempt-2 walls are recorded.
- 341 periodic resource samples showed no OOM kill; peak aggregate Docker memory was about 2.66 GiB and minimum host free disk stayed above 174 GiB. Post-run teardown left no project containers or volumes.

## Limitations

1. **Small synthetic population.** There are 29 independent primary scenarios; classes have as few as 1 or 3 members. Results do not generalize to production traffic or real provider data.
2. **Not a blinded holdout.** The fault catalogue had been studied in earlier work, and faults are author-constructed, which favours detection of designed failure modes.
3. **Baselines are reconstructions.** The three baselines are in-repository implementations of common dbt-only, totals-parity, and row-diff approaches, not third-party tools.
4. **One scenario is represented only in an auxiliary fixture.** An incomplete-invoice-segment scenario could not run through the full-stack path because the runner requires complete invoice coverage before launching Flink. That missing-segment state is covered separately at the database/fixture tier and is excluded from the primary 29 rather than hidden.
5. **Single-host local timing.** Latency numbers describe one serial local Docker run and are not production latency, p99, or cross-host comparisons.
6. **Scoped verdicts.** A verified status applies only to the declared sealed scope; an unattributable timeout remains undetermined, missing known evidence remains incomplete, and a mismatched source cut remains not comparable. No accuracy-beyond-scope, monetary-benefit, or completeness claim is made.
7. **Cost.** External spend was USD 0; local hardware and electricity are excluded.
