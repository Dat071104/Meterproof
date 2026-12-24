# Incident Walkthrough — MP-004 and Reconciliation Taxonomy

**Scope:** `SYNTHETIC` local Docker Compose reproduction (`USD 0`, loopback `StubOpenRouterServer`); no real prompts, provider accounts, keys, or personal data. Evidence base: `docs/gates/G5/MP-004/` (`trace.md`, `hashes.json`, `facts_and_digests.json`, `diff_and_slice.json`, `REVIEWER_REPLAY.md`), `docs/gates/G5/G5_GATE_RECEIPT.md`, `docs/gates/G5/P5.4_receipt.md`, and the executed confirmatory cohort in `docs/benchmark/RESULTS.md` / `docs/benchmark/results.v1.json`.

## 1. The Incident in One Sentence

A customer request was retried after the app lost the first response. The provider billed both attempts, the app's provider receipt was delivered twice, and a later provider metadata correction arrived after the first report was sealed. The system had to avoid double-charging the customer, keep the earlier published report byte-immutable while admitting the late correction as a new child cut, block a SQL pricing regression that double-charged the retry, and keep a separate genuine timeout `UNDETERMINED` instead of guessing `$0.00`.

## 2. Executed Stages (`MP-004`, two disjoint scopes)

| Stage | Scope | What happened | Observed verdict / action | Executed evidence |
|---:|---|---|---|---|
| 0 | `MP004-TIMEOUT` | Genuine `UNKNOWN_PROVIDER_OUTCOME` timeout with no provider generation ID and a `$0.00` invoice | `EQUAL` / `UNDETERMINED`; `known_provider_spend_usd = 0.000000000000`; `PublicationDenied`; reports `0`, pointer `0`; business digest `c220984e64cbe17d9ec50687e56b22b3909b4a0d0b24f9688adba0a30e83e54a` | `docs/gates/G5/MP-004/facts_and_digests.json` (`scope_b_timeout`), `trace.md` stage 0 |
| 1 | `MP004-BILLED` V0 | Attempt A app response dropped but provider confirmed `$0.012`; duplicate API POST returned HTTP `200` with `worker_applied = false`; Attempt B retry confirmed `$0.008`; invoice `$0.05` | Raw delivery audit `ADMITTED: 6`, `DUPLICATE_DELIVERY: 1` with one canonical effect; `EQUAL` / `VERIFIED`; spend `$0.020` (`0.012 + 0.008`), billable units `1`, customer charge `$0.05`, invoice delta `0`; published V0 at pointer `1`; business digest `a57381af5616e56a02be58d2152b8fdb3dff9c3f1c6e2b95936171c0c67bcbb1` | `P5.4_receipt.md` (Run 1 / Freeze v3 bindings), `facts_and_digests.json` (`scope_a_v0`), `REVIEWER_REPLAY.md` |
| 2 | `MP004-BILLED` late correction | Appended provider metadata revision changed Attempt B to `$0.009` (`first_observed_at = 2026-12-02T00:00:00Z`) after the V0 cut | V0 cut digest and bytes unchanged; child V1 cut admits the late revision; business digest `29e9556626ff04f6dfe1264a7e684f27d7254545ec595af6aad93bb7553256c8` | `facts_and_digests.json` (`scope_a_v1`), `diff_and_slice.json` (`failure_slice`), `trace.md` stages 2–4 |
| 3 | `MP004-BILLED` SQL pricing mutant | Single-path `mp004-sql-pricing` mutant (`patch 16fb3363b5533cabb8ef43ddf0a9f658e6c9122f54dd7e06ef9c558a2ce697df`) double-charged the retried request on the same V1 manifest and fence `1` | SQL-side charge `$0.10` versus Flink/oracle `$0.05`; `comparison_status = DIFFERENT`, `business_verdict = UNDETERMINED`, affected keys exactly `MP004-BILLED.customer_charge_usd` and `MP004-BILLED.invoice_delta`; `PublicationDenied`; V0 untouched, reports `1`, pointer `1`; diff business digest `96150727782b15c55a4355ae704e1c7c0391470cf24d1b74db235df493568517` | `diff_and_slice.json`, `facts_and_digests.json` (`scope_a_mutant`), `trace.md` stage 3 |
| 4 | `MP004-BILLED` V1 restore & CAS | Canonical SQL restored, healthy Flink JAR `cbafb8fa4723f9428c4ed9ef33efd43cce549f7d196295c7e35c22f048e3220f`, independent oracle; stale republish attempted against the same fence | `EQUAL` / `VERIFIED`; spend `$0.021` (`0.012 + 0.009`), units `1`, charge `$0.05`, delta `0`; published V1 at pointer `2`, reports `2`; stale republish raised `StalePublication`; V0 bytes unchanged; business digest `29e9556626ff04f6dfe1264a7e684f27d7254545ec595af6aad93bb7553256c8` | `facts_and_digests.json` (`scope_a_v1`), `P5.4_receipt.md` (freeze reproduction `7e3ccf83...`), `trace.md` stage 4 |

Replay and reproducibility bindings from executed receipts: the clean-built Flink JAR matched the frozen identity across `7,647` ZIP entries (`BIT_REPRODUCIBLE`, SHA-256 `cbafb8fa4723f9428c4ed9ef33efd43cce549f7d196295c7e35c22f048e3220f`); the independent clean-clone Tier C reproduction at `8e8b979` matched `27/27` capsule fields (`equal: true`); and the reviewer clean-environment replay at `97a2cc5` compared `155` business/verdict/count/pointer fields with all equal (`docs/gates/G5/MP-004/REVIEWER_REPLAY.md`, `docs/gates/G7/P7.1_receipt.md`).

## 3. Why Each Guard Matters

- **Idempotent delivery handling:** at-least-once Kafka delivery produced a duplicate provider receipt. The raw delivery audit keeps the duplicate visible (`DUPLICATE_DELIVERY: 1`) while canonical effects stay at one attempt/one billable unit.
- **Source cut and knowledge boundary:** `as_known_at` separates V0 from V1. A late correction becomes a child cut instead of rewriting the earlier published report; V0 bytes and pointer history remain immutable.
- **Two independent engines plus an oracle:** SQL/dbt, Flink Java, and a pure-Python independent oracle produce canonical facts on the same sealed input and scope. In MP-004 the mutant was exposed because SQL `$0.10` disagreed with both Flink and the oracle (`$0.05`).
- **Admission and CAS publication fencing:** a `DIFFERENT`/`UNDETERMINED` decision cannot publish; a stale writer loses the compare-and-swap and receives `StalePublication`; rollback after V1 leaves V0 bytes unchanged.
- **Evidence completeness and unknown-outcome preservation:** an unattributable timeout has no provider cost to infer. Recording `UNDETERMINED` with `PublicationDenied` is the correct result, not a data gap to fill with zero.

## 4. Reconciliation Taxonomy (Verdicts vs Benchmark Classes)

The production decision alphabet separates comparability, evidence sufficiency, engine agreement, business reconciliation, and publication outcome:

| Verdict / status | Meaning | Executed example | Publication |
|---|---|---|---|
| `VERIFIED` | Aligned cut, covered scope, complete evidence, SQL/Flink/oracle equal and balanced against invoice | MP-004 V0 and V1; `t02-two-attempts`; 10 covered `SHOULD_VERIFY` cases | Eligible; observed `PUBLISHED` in benchmark |
| `MISMATCH` | Comparable and sufficiently evidenced, but reconciliation against the invoice establishes a monetary mismatch | `p7-mnv-01-reconciliation-mismatch` (SQL = Flink row-for-row, yet invoice mismatch; METERPROOF `REJECT`) | `DENIED` |
| `INCOMPLETE` | A known segment is missing (for example missing invoice segment); known subtotals retained, missing value never fabricated | Frozen P5 `T08` `incomplete-segment` (`DB_FIXTURE`, `INCOMPLETE`); `p7-ma-01-incomplete-invoice-segment` excluded from full-stack route because the frozen runner requires complete invoice coverage | `DENIED` |
| `UNDETERMINED` | Genuine timeout or unknown provider outcome without attributable generation | MP-004 scope B; P5 `T08` `unknown-timeout`; benchmark `mp004-scope-b-timeout`, `p7-ma-02-unlinked-provider-spend`, `t04-app-first`, four `t06` SQL mutants, three `t07` Flink mutants | `DENIED` |
| `NOT_COMPARABLE` | Source cut, descriptor, LSN, policy, or window differ; never counted as a reconciliation mismatch | P5 `T05`; benchmark `p7-nc-01-cut-mismatch` (METERPROOF `NOT_COMPARABLE`; baselines `ACCEPT`) | `DENIED` |
| `comparison_status = DIFFERENT` + `business_verdict = UNDETERMINED` | Engines disagree, but that disagreement alone is not established as a billing mismatch; defect is detected and publication blocked | MP-004 SQL pricing mutant; benchmark `mp004-scope-a-mutant`, `p7-mnv-02`, `p7-mnv-03`, three `p7-sd` Flink mutants | `DENIED` |

The confirmatory benchmark maps these facets into five pre-registered primary classes (precedence: `NOT_COMPARABLE`, then `MUST_ABSTAIN`, then `MUST_NOT_VERIFY`, then `SHADOW_DIVERGENT_REPORT_CORRECT`, else `SHOULD_VERIFY`):

| Primary class | n | Intent | METERPROOF result (`cohort-v2-run-5`) |
|---|---:|---|---|
| `SHOULD_VERIFY` | 10 | Covered, correct, aligned, balanced | `10/10` `ACCEPT`, `PUBLISHED` |
| `MUST_NOT_VERIFY` | 4 | Wrong SQL facts or established reconciliation mismatch | `3` `ABSTAIN` (`DIFFERENT`), `1` `REJECT` (`MISMATCH`); `4/4` publication denied |
| `SHADOW_DIVERGENT_REPORT_CORRECT` | 3 | SQL correct, Flink diverges | `3/3` `ABSTAIN` with `defect_detected = true`, publication denied |
| `MUST_ABSTAIN` | 11 | Insufficient evidence / unknown outcome / isolated faults | `10/11` `ABSTAIN`, `1/11` `ACCEPT` (disclosed `t01-duplicate-redelivery` failure) |
| `NOT_COMPARABLE` | 1 | Mismatched source cut | `1/1` `NOT_COMPARABLE`, publication denied |

## 5. What the Benchmark Confirms and What It Does Not

Executed `cohort-v2-run-5` evidence (`29/29` primary cases PASSED on source `f59e103496f0be0332b2cd650b612793c6b487bd`; `run_summary.json` SHA-256 `6f3eb6b54217247c9a467c037fe89bf221f59baa53d96aee8c754e135831d947`; `341` resource samples `OOM = false`; C4 `diff_count = 0`; `USD 0`):

- dbt-only `B0` accepted `29/29` (including all `15` unsafe wrong/mismatch/insufficient-evidence cases); totals parity `B1` and row diff `B2` each accepted `5/15` unsafe cases; METERPROOF accepted `1/15` (`t01-duplicate-redelivery`, with observed publication), abstained correctly on `10/11` `MUST_ABSTAIN`, stayed at `0/10` false blocks on `SHOULD_VERIFY`, and localized `13/13` detected wrong/divergent cases (target `15`; missed `t01` and `t04-app-first`).
- The single METERPROOF false acceptance is reported as a scored failure: `t01-duplicate-redelivery` was labelled `MUST_ABSTAIN` (`SOURCE_EXCLUSION:after-cut`, `NOT_ESTABLISHED`), the realized gold score marked captured SQL facts `WRONG`, while idempotent dedup verified the sealed p44 cut. No label repair or post-result exclusion was applied.
- B0–B2 are in-repo reconstructions of baseline approaches, not third-party products. The population is synthetic and small (`n = 29` primary families; `75` total inventoried items), and the fault catalogue was previously studied rather than blinded.
- `p7-ma-01-incomplete-invoice-segment` remains `EXCLUDED_ROUTE_INFEASIBLE`; only auxiliary DB/fixture `T08` covers the missing-segment state.
- Timing (`n = 29`) is descriptive single-host local measurement: artifact evaluation p50/p95 `0.036/0.077 ms` (B0), `0.062/0.184 ms` (B1), `0.216/2.091 ms` (B2), `0.026/0.065 ms` (METERPROOF); persisted Core decision DB lookup `57.156/85.538 ms`; shared case wall `117.024/189.376 s`. Core DB lookup is read latency, not end-to-end verification compute; no speed-superiority claim is made.
- Limits and non-claims: `SYNTHETIC` only; no real, PILOT, or PRODUCTION data; `USD 0` local cost; no provider-source completeness, population-wide accuracy, or monetary-savings claim; `VERIFIED` applies only to the declared covered scope; transport is at-least-once with idempotent effects. G7 remains unsigned (`PENDING_OWNER_SIGNOFF`) and P7 remains `IN_PROGRESS`.
