# METERPROOF Core v1.0 Release Manifest (Unsigned for Owner G7 Signoff)

**Status:** Release candidate manifest for Core `P0`–`P7` on branch `p7/wave-09-p7`, confirmatory cohort tested source `f59e103496f0be0332b2cd650b612793c6b487bd`. `G0`–`G6` are signed; **G7 is `PENDING_OWNER_SIGNOFF`** and `P7` remains `IN_PROGRESS`. No release tag exists; the proposed tag `core-v1.0.0` is created only by the owner or advisor after G7 signoff.

**Scope:** Core only. Lite, Atlas, and Adoption are not built or released by this manifest; Atlas remains entirely absent from the Core runtime and test surface.

## 1. Signed Gate Ledger (G0–G6) and Pending G7

| Gate | Scope | Receipt status | Owner signoff | Tested source / evidence |
|---|---|---|---|---|
| `G0` | `P0.1`–`P0.4` Core foundation | `PASS` | Dat, `2026-11-21` | Source `aff1b2f8809b8d52349d8452767c3e96428cb4cd`; `docs/gates/G0/G0_GATE_RECEIPT.md` |
| `G1` | `P1.1`–`P1.4` bounded provider spike | `CONDITIONAL_GO` (condition `CLOSED` `2026-12-02`) | Owner-recorded `CONDITIONAL_GO`; condition closed by Dat `2026-12-02` | Bounded `SANDBOX` evidence; `docs/gates/G1/G1_GATE_RECEIPT.md`, `docs/gates/G1/G1C_receipt.md` |
| `G2` | `P2.1`–`P2.4` source/receipt/ingestion contracts | `PASS` | Dat, `2026-12-02` | FIX3 code/execution `f2d6832`; `docs/gates/G2/G2_GATE_RECEIPT.md` |
| `G3` | `P3.1`–`P3.4` temporal replay and publication | `PASS` | Dat, `2026-12-03` | Source `c0ac4dd` / code `4a12ac2`, final source `5c5cd2b`; `docs/gates/G3/G3_GATE_RECEIPT.md` |
| `G4` | `P4.1`–`P4.4` real CDC/Flink candidate evidence | `PASS` | Dat, `2026-12-04` | Source `46c93ff` / recovery code `7dba908` / final JAR `d2e05ee6`; `docs/gates/G4/G4_GATE_RECEIPT.md` |
| `G5` | `P5.1`–`P5.4` differential verifier, mutations and MP-004 | `PASS` | Dat, `2026-12-05` | Source `97a2cc559791801363371f4686f759a756fa4cf0`, Freeze v5 `64e9cdd1b2b4af7d7bbbb3a931f39660fd9a8311`, executable Freeze v3 `2a4a2c70586eb9c881dfd978f98e2f1d527647e3`, healthy JAR `cbafb8fa4723f9428c4ed9ef33efd43cce549f7d196295c7e35c22f048e3220f`; reviewer clean-environment replay executed; `docs/gates/G5/G5_GATE_RECEIPT.md` |
| `G6` | `P6.1`–`P6.4` local demo, observability, security | `PASS` | Dat, `2026-12-08` | Reviewed head `a96de3d12e05450be5ecfd701e9527c5f2237083`; final tested source FIX4 `0a9c38f766246b079b416269b1db6a196e4296b5`; full C3 `202/0/0` at `0f6c0942507a070c6a5c98b67bdcffa84c903965`; `docs/gates/G6/G6_GATE_RECEIPT.md` |
| `G7` | `P7.1`–`P7.4` reproduction package, comparative benchmark, case study, release packet | **`PENDING_OWNER_SIGNOFF`** | **Unsigned; owner decision pending** | `docs/gates/G7/P7.1_receipt.md`, `P7.2_receipt.md`, `P7.3_receipt.md`, `P7.4_receipt.md`, unsigned `docs/gates/G7/G7_GATE_RECEIPT.md`; confirmatory cohort source `f59e103496f0be0332b2cd650b612793c6b487bd` |

**P7 evidence summary (candidate, unsigned):** P7.1 clean-clone reproduction at `8e8b9796adc3cbdc5ea09ea06706861e6babdbd0` passed Tiers A/B/C with `BIT_REPRODUCIBLE` Flink JAR (`7,647` entries) and MP-004 `27/27` capsule equality; P7.2 confirmatory cohort `cohort-v2-run-5` executed `29/29` primary cases on `f59e103496f0be0332b2cd650b612793c6b487bd` (`run_summary.json` SHA-256 `6f3eb6b54217247c9a467c037fe89bf221f59baa53d96aee8c754e135831d947`, `protocol_lock_verified = true`, `C4 diff_count = 0`, `341` resource samples `OOM = false`, `USD 0`), with results in `docs/benchmark/RESULTS.md` and `docs/benchmark/results.v1.json` and the public engineering report `docs/benchmarks/reconciliation_accuracy.md`; P7.3 incident walkthrough in `docs/case_study/INCIDENT_WALKTHROUGH.md`; P7.4 this manifest. G7 remains unsigned; no `PASS` is claimed.

## 2. Cost Ledger (`USD`) and Historical Sandbox Probe Disclosure

| Item | External spend | Evidence | Disclosure / limits |
|---|---:|---|---|
| Historical `G1C` / `G1` `SANDBOX` provider probe | **USD `0.00000099`** | `docs/gates/G1/G1C_receipt.md`, `docs/gates/G1/G1_GATE_RECEIPT.md` | Three paid `SANDBOX` generations (`mistralai/mistral-nemo`, provider-stated USD `3.3e-7` each) under owner cap USD `0.10` and `<= 6` paid requests; final account delta exactly equal; one free control USD `0`; two controls returned HTTP `429`. Initial `G1C` attempt was `BLOCKED` on account authentication with `0` paid/free requests and USD `0`; a later preflight stopped before chat dispatch when the conservative estimate exceeded USD `0.02` (`USD 0` dispatched). Earlier `G1` spike recorded provider-stated metadata for nine linked generations with account delta zero only for sessions with readings and two early `401` sessions with unknown deltas. `SANDBOX` synthetic prompts only, spike-runner linkage only, not Core-ingested receipts; no account-wide coverage claim; no key retained in the repo. |
| Local Docker / lab / P0–P7 execution (including `WAVE-09` and `cohort-v2-run-5`) | **USD `0`** | `docs/gates/G0`–`G6`, `docs/benchmark/RESULTS.md`, `docs/gates/G7/P7.2_receipt.md` | Local containerized runs only; pinned local images; no cloud provisioning; no new image pulls in P7; free/local coding lanes; containerized Maven builds offline after bootstrap. |
| Paid AI/API calls in Core runtime or P7 benchmark | **USD `0`** | `docs/gates/G5/MP-004/README.md`, `docs/gates/G6/P6.4_receipt.md` | Loopback `StubOpenRouterServer` for synthetic provider traffic; no live external provider/API call in P7; no `openrouter.env` or key read. |
| Cloud infrastructure | **USD `0`** | `docs/gates/G6`, `docs/gates/G7` | No cloud resource provisioned, deployed, or left running. Cloud account memory is deferred and unused. |
| Local hardware and electricity | Excluded | — | Not an external spend; excluded from cost accounting. |

**Total external provider/infrastructure spend across the project: USD `0.00000099` (historical `SANDBOX` probe only).** No other external spend exists or remains committed; all lab/demo resources were torn down project-only and unrelated `dataforge-*` containers remained untouched.

## 3. Data Provenance Separation (`SYNTHETIC` / `SANDBOX` / `PILOT` / `PRODUCTION`)

| Origin | What exists | Scope and location | Limits / non-claims |
|---|---|---|---|
| `SYNTHETIC` | Primary development, fault-injection, security, recovery, MP-004 capsule, and **all 29 confirmatory benchmark cases** plus `75` inventoried items | Local Docker Compose, fixtures and generated events; `docs/gates/G4`–`G6`, `docs/benchmark/labels.v2.json`, `docs/benchmark/results.v1.json` | Small fixed lab corpus (`n = 29` primary families), author-constructed faults, baseline reconstructions; no real customer/provider data; no population-wide accuracy claim. |
| `SANDBOX` | Historical `P1`/`G1` bounded provider observations and `G1C` paid/free probe metadata; historical `P3`/`G4` sandbox imports cited by hash | `docs/gates/G1`, `docs/gates/G1/G1C_receipt.md`, historical receipts | Bounded spike evidence only; synthetic prompts; not Core-ingested provider receipts; no real-invoice agreement or account-wide coverage claim. |
| `PILOT` | None | No pilot data exists or was acquired | `NOT_RUN`; no pilot claim is made. |
| `PRODUCTION` | None | No production data, deployment, customer data, or live provider account data exists in this repository | `NOT_RUN`; local demo only; no public deployment; `real-scope-arm = NOT_RUN` per Decision D2. |

## 4. Core-without-Atlas Isolation

- `products/` contains only two architecture-boundary documents (`products/lite/ARCHITECTURE_BOUNDARY.md`, `products/atlas/ARCHITECTURE_BOUNDARY.md`); there is no Atlas code, runtime, database table, API surface, or LLM call in the repository.
- An AST import scan of `core/`, `services/`, `pipelines/`, `independent_oracle/`, and `tools/meterproof/` finds **zero imports from `products/`**. Core verification, comparison, admission, publication, local demo, and benchmark paths execute without Atlas.
- Core scientific meaning is independent and retained: SQL/dbt reference, real Debezium/Kafka/Flink path, and independent pure-Python oracle remain separate; no shared reducer shortcut; persisted decisions and CAS publication are Core-owned. If Atlas is later built, it may only consume read-only views/versioned APIs under least privilege and strict tool allowlisting, and may never alter Core hashes or verdicts.
- Atlas grounding/abstain evidence is not claimed here; no LLM call is part of Core v1.0.

## 5. Frozen Public Guarantee Surface

This is the frozen public guarantee boundary for the Core `v1.0.0` release candidate (effective only if the owner signs G7 `PASS`). Each guarantee is scoped to its enforcing tests/receipts; anything not listed is not guaranteed.

### 5.1 Guarantees

| # | Guarantee | Scope | Enforcing tests / evidence |
|---:|---|---|---|
| 1 | `VERIFIED` is emitted only inside an explicitly declared, aligned sealed scope with sufficient evidence and matched SQL/dbt, Flink, and independent oracle facts; `VERIFIED` is never global completeness | Core verification and publication | `INV-01`–`INV-09`, `docs/contracts/DOMAIN_AND_EVIDENCE_CONTRACT.md`; `docs/gates/G5/G5_GATE_RECEIPT.md`; `docs/gates/G6/G6_GATE_RECEIPT.md`; `cohort-v2-run-5` `10/10` covered `SHOULD_VERIFY` accepted and `0/10` false blocks |
| 2 | Unknowns stay explicit: unattributable timeout → `UNDETERMINED`; missing known segment → `INCOMPLETE`; mismatched source cut/descriptor → `NOT_COMPARABLE` (never silently `VERIFIED` or counted as a parity mismatch); publication is denied unless eligible | Core verification and admission | `INV-04`, `INV-06`, `INV-07`; `docs/gates/G5/T05_receipt.md`, `T08_receipt.md`, `MP-004/trace.md`; `docs/gates/G5/P5.4_receipt.md`; `cohort-v2-run-5` `0/1` reconciliation-mismatch accept and `0/1` `NOT_COMPARABLE` accept for METERPROOF |
| 3 | Differential verification detects injected SQL, Flink, and comparator/oracle faults with exact key localization and blocks publication (`12/12` independent mutants killed per frozen G5 metrics: `8` engine + `4` oracle meta-mutants) | Finite frozen mutation/case catalog | `docs/gates/G5/G5_GATE_RECEIPT.md` (§ metrics), `T06_receipt.md` (`4/4`), `T07_receipt.md` (`3/3`), `MP-004/diff_and_slice.json` (`mp004-sql-pricing` exact `2` keys); benchmark METERPROOF `13/13` detected-case localization |
| 4 | Report versions and pointer updates are immutable and CAS-fenced; stale publication is refused; rollback does not rewrite published bytes | Core publication | `INV-08`; `docs/gates/G5/MP-004/facts_and_digests.json` (`stale_republish_refused = true`, `v0_bytes_unchanged = true`, pointer `1 -> 2`); `docs/gates/G6/P6.4_receipt.md` (application rollback leaves report pointer/history unchanged) |
| 5 | Source cut, observation window, origin, coverage, and exceptions are explicit and persisted with decisions and reports | Core evidence and read model | `INV-06`; `docs/contracts/DOMAIN_AND_EVIDENCE_CONTRACT.md`; `docs/gates/G3`, `G5`, `G6`; `results.v1.json` per-case provenance bindings |
| 6 | Local demo is a read-only authenticated/RLS-bounded surface for `SYNTHETIC` reports; writes go only through Core-owned paths; secrets and tenant data are not exposed through read routes | Local demo only | `INV-10`; `docs/gates/G6/P6.1_receipt.md`, `P6.3_receipt.md`; `docs/security/SECURITY_MATRIX.md`; `tests/security/test_p6_hardening.py` in CI-path offline suite |
| 7 | Reproduction package and evidence are independently checkable: bit-reproducible clean-built Flink JAR, clean-clone Tiers A/B/C, bit-identical MP-004 capsule (`27/27`), machine-checkable evidence index | Clean-clone reproduction package | `docs/REPRODUCE.md`; `docs/gates/G7/P7.1_receipt.md`; `docs/evidence/evidence_index.v1.json` + `docs/evidence/TEST_EVIDENCE_INDEX.md`; `tools/meterproof/p7_evidence_index.py validate` |
| 8 | Benchmark claims are limited to the declared 29-case `SYNTHETIC` confirmatory cohort and exact measured numerators/denominators, intervals, per-case outcomes, and timings | Published benchmark report | `docs/benchmark/PROTOCOL_v2.md`, `docs/benchmark/RESULTS.md`, `docs/benchmark/results.v1.json`, `docs/benchmarks/reconciliation_accuracy.md`, `docs/gates/G7/P7.2_receipt.md` |

### 5.2 Explicit Non-Guarantees

- **No production-ready, uptime, exactly-once, global completeness, or money-saved claim is made.** No SLA, availability percentage, public deployment, or cloud service is offered or implied.
- Transport is at-least-once with idempotent effects; no end-to-end exactly-once delivery guarantee is claimed.
- No provider-source completeness, real-invoice agreement, or account-wide provider coverage is claimed. Historical `SANDBOX` evidence is bounded spike evidence only.
- No universal WAL/disk worst-case bound is claimed; the `256 KiB` checkpoint/query allowance remains an empirical reservation under the signed N1 Option A narrowing, and WAL bounds cover the drill fixture only.
- Backup/restore covers logical DB/report recovery only; crash recovery of a coverage reservation is operator-driven; transport remains at-least-once with idempotent effects.
- Row-Level Security protects against missing predicates in application scope, not against stolen DB credentials; the local demo does not claim resistance to a DB-credential compromise.
- Base-image vulnerability dispositions recorded in `docs/security/BASE_IMAGE_CVE_DISPOSITION.md` remain open/deferred under the owner G6 disposition; no remediation or clean-scan claim is made.
- Lite, Atlas, and Adoption are not delivered or verified by this release candidate; no LLM grounding, non-interference, or production-operation claim applies.
- Benchmark results (`n = 29`, `SYNTHETIC`, author-constructed faults, in-repo baseline reconstructions, one excluded route-infeasible case, one disclosed METERPROOF false acceptance on `t01-duplicate-redelivery`) do not generalize beyond the declared population; no third-party superiority, novelty, or monetary-benefit claim is made.
- Local hardware and electricity are excluded from the USD `0` local cost statement; the only historical external spend is the disclosed `SANDBOX` probe of USD `0.00000099`.

## 6. Release-Candidate Identity and Proposed Tag

| Field | Value |
|---|---|
| Release candidate | Core `v1.0.0` (unsigned candidate; G7 `PENDING_OWNER_SIGNOFF`) |
| Branch | `p7/wave-09-p7` |
| Tested source commit | `f59e103496f0be0332b2cd650b612793c6b487bd` (confirmatory cohort and P7 package base; docs packet pending owner review) |
| Confirmatory cohort binding | Run summary SHA-256 `6f3eb6b54217247c9a467c037fe89bf221f59baa53d96aee8c754e135831d947` (`<EVIDENCE_ROOT>/wave09/09a/p7.2/cohort-v2-run-5/runner/run_summary.json`) |
| Healthy Flink JAR | `cbafb8fa4723f9428c4ed9ef33efd43cce549f7d196295c7e35c22f048e3220f` |
| Evidence index | `docs/evidence/evidence_index.v1.json`, `docs/evidence/TEST_EVIDENCE_INDEX.md` |
| Proposed tag | `core-v1.0.0` — **not created**; owner/advisor creates it only after G7 signoff |
| Gate decision | Owner Dat records `PASS` in `docs/gates/G7/G7_GATE_RECEIPT.md` Owner block; until then `P7 = IN_PROGRESS` and G7 is unsigned |

## 7. Signed-Gate Reconciliation Notes

- `G1` remains `CONDITIONAL_GO` with its condition `CLOSED` on `2026-12-02`; it is not rewritten as `PASS`, consistent with `docs/gates/G1/G1_GATE_RECEIPT.md`.
- `G6` signed `PASS` on `2026-12-08` carries the C1 base-image disposition (4 groups accepted, 4 deferred with remediation triggers; nothing remediated) and the N1 narrowed empirical WAL reservation; those limits remain in force for this Release Candidate.
- The G6 CI-path count in its signoff (`414 passed`) and current offline suite count in `P7.4_receipt.md` reflect their respective tested sources; current counts supersede only the suite size, not G6's signed scope.
- Evidence-index regenerated bindings and local evidence remain owner-local under `<EVIDENCE_ROOT>` with hashes; no absolute host path is included in tracked documentation.
