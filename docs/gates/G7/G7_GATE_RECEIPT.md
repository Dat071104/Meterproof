# G7 Gate Receipt — P7 Case Study, Measured Comparative Evidence, and Core v1.0 Release Packet

**Gate status: PASS**
**P7 status: PASS**

> Owner Dat formally signed G7 `PASS` on 2026-12-24 after reviewing the executed 29-case confirmatory cohort (`cohort-v2-run-5`), clean-clone reproduction (`8e8b979`), P7.1–P7.4 receipts, and green 4-job GitHub Actions CI (`16d65bf`). Public SemVer release `v1.0.0` was squash-merged to `origin/main` at `efd6a4c` (`https://github.com/Dat071104/Meterproof/releases/tag/v1.0.0`).

## Packet Identity and Binding

| Field | Value |
|---|---|
| Milestone / Gate | `P7` / `G7` |
| Branch / Tested source commit | `p7/wave-09-p7` / `f59e103496f0be0332b2cd650b612793c6b487bd` (confirmatory benchmark source and P7 package base; docs edits remain on disk for Coordinator review) |
| Origin | `SYNTHETIC` primary; historical `SANDBOX` probe disclosed (`USD 0.00000099`); `PILOT` none; `PRODUCTION` none (`NOT_RUN`) |
| Cost | `USD 0` local execution; total historical external provider spend `USD 0.00000099` (`SANDBOX` probe only) |
| Deployment scope | Local demo only; no public deployment; Flink lab on demand |
| P7.1 receipt | `docs/gates/G7/P7.1_receipt.md` SHA-256 `f07de8159ffc2f3c6154c53939654c0b40ca1368bd8b94c28cee6820e3630fb9` (clean-clone reproduction at `8e8b9796adc3cbdc5ea09ea06706861e6babdbd0`) |
| P7.2 receipt | `docs/gates/G7/P7.2_receipt.md` SHA-256 `4967333944b6726569036e01d66552872f58867a3cee98c625037d5ec8c8d339` |
| P7.3 receipt | `docs/gates/G7/P7.3_receipt.md` SHA-256 `d63e7d098837d995e24bee6e65285d09835f55fb4f74e1703ce47868d65a231d` |
| P7.4 receipt | `docs/gates/G7/P7.4_receipt.md` SHA-256 `b02051e82d4e55f7efba415c96c0b93006c50a3685dd1b02997a1dc75a36de39` |
| Confirmatory cohort | `cohort-v2-run-5`, `run_summary.json` SHA-256 `6f3eb6b54217247c9a467c037fe89bf221f59baa53d96aee8c754e135831d947` (`<EVIDENCE_ROOT>/wave09/09a/p7.2/cohort-v2-run-5/runner/run_summary.json`; `mode = CONFIRMATORY_COHORT`; `29/29` primary cases PASSED; `protocol_lock_verified = true`; `C4 diff_count = 0`; `341` samples `OOM = false`) |
| Protocol / label lock | `docs/benchmark/PROTOCOL_v2.md` SHA-256 `2c824a0d262fb6093fa20ef6597e3632767986cde92d772300506b31eca981df`; `docs/benchmark/labels.v2.json` SHA-256 `a548b304cb21c620f9c0db74fee0e987f7bb7510ed3f5c209322a8210db17bc6`; locked protocol file digest `4791da6f190628af880bcada7a5687ab0b865d72e9c8b166e5495864a780c454` (`185` files) |
| Result artifacts | `docs/benchmark/RESULTS.md` SHA-256 `bbc796091a45318267a728a701ddcd943b1f132d6b723d28df0f0e4e7e1c9097`; `docs/benchmark/results.v1.json` SHA-256 `03d0fcb0d93cab6db4251959d1f0c17d75e5c1df9523bfe87e7826af2201a96b`; `docs/benchmarks/reconciliation_accuracy.md` SHA-256 `e2ee2697ea0cc7199f7803d804faf91d09b5b219b444dd624a5c3b2413c0fc9b`; `docs/case_study/INCIDENT_WALKTHROUGH.md` SHA-256 `7b6a1fee782ce75157f63e44bb1a976f5c74622263847365f3965c55d7f63297`; `docs/release/CORE_V1_RELEASE_MANIFEST.md` SHA-256 `a4b6c15cc6a04e4608c7bbf739ff9d288f4c5c5814eec916c578d0e7b840d938` |
| Healthy Flink JAR | `cbafb8fa4723f9428c4ed9ef33efd43cce549f7d196295c7e35c22f048e3220f` |
| Evidence index | `docs/evidence/evidence_index.v1.json` SHA-256 `9e026bace2797e6c8635607f62884c1cc67259eab0422034d1c1610da8afc07f`; `docs/evidence/TEST_EVIDENCE_INDEX.md` SHA-256 `b9499d9e4b8ca7d4152b68457e875844689204d9ecb4caa2be7ae8002474dbb3`; rebuilt at `HEAD` `f59e103496f0be0332b2cd650b612793c6b487bd` (`53` entries) and validated (`passed: true`, `0` errors, `checked_blobs = 53`, `checked_in_repo = 82`, `checked_owner_local = 65`, `checked_tested_refs = 430`) |

## P7 Subphase Crosswalk

| Subphase | Evidence | Expected / observed | Negative control / limit | Status / gate posture |
|---|---|---|---|---|
| P7.1 Reproducible architecture package | `docs/gates/G7/P7.1_receipt.md`; `docs/REPRODUCE.md`; `docs/evidence/evidence_index.v1.json`; `docs/evidence/TEST_EVIDENCE_INDEX.md`; clean-clone at `8e8b9796adc3cbdc5ea09ea06706861e6babdbd0` | Independent clean-clone Tiers A (`8/8`, `673 passed`), B (`10/10`, `969.373 s`, `verify-docs diff_count = 0`), C (`1336.761 s`, JAR `BIT_REPRODUCIBLE` `7,647` entries, MP-004 capsule `27/27` equal), C4 `0`, `OOM = false`, `USD 0`; observed equal | Causal negative controls for integrity, evidence-index tamper/missing-local, schema-inventory diff, reproduction timeout/overwrite; no public guarantee beyond declared scope | Evidence complete at L9 `8e8b979`; receipt remains `IN_PROGRESS` pending gate signoff |
| P7.2 Measured comparative evidence | `docs/gates/G7/P7.2_receipt.md`; `docs/benchmark/PROTOCOL_v2.md`; `docs/benchmark/labels.v2.json`; `docs/benchmark/RESULTS.md`; `docs/benchmark/results.v1.json`; `docs/benchmarks/reconciliation_accuracy.md`; `cohort-v2-run-5` run summary SHA-256 `6f3eb6b54217247c9a467c037fe89bf221f59baa53d96aee8c754e135831d947` | `29/29` primary cases PASSED; B0/B1/B2/METERPROOF confusion matrices, raw numerators/denominators, descriptive Wilson intervals, per-case outcomes, p50/p95 timing and bindings published; METERPROOF `10/11` abstain on `MUST_ABSTAIN`, `0/10` false block on `SHOULD_VERIFY`, `3/3` shadow detection, `13/13` detected-case localization, `1/15` observed unsafe acceptance (`t01-duplicate-redelivery`); B0 `15/15`, B1/B2 `5/15` counterfactual unsafe accept; observed equal to published results JSON | Pre-registered protocol lock (`protocol_lock_verified = true`); independent gold scorer; `t01` single false acceptance and `t04` reversal disclosed, no post-result exclusion; `p7-ma-01` excluded route; synthetic `n = 29`, author-constructed faults, in-repo baselines; no speed-superiority claim | Evidence complete; receipt remains `IN_PROGRESS`; independent review/reproduction of results pending |
| P7.3 Interview/mentor story | `docs/gates/G7/P7.3_receipt.md`; `docs/case_study/INCIDENT_WALKTHROUGH.md` (SHA-256 `7b6a1fee782ce75157f63e44bb1a976f5c74622263847365f3965c55d7f63297`) | MP-004 stages 0–4, digests, CAS/stale refusal, duplicate idempotency and reconciliation taxonomy grounded in executed `docs/gates/G5/MP-004/` and `cohort-v2-run-5`; observed equal | No new live run; claims restricted to executed receipts; `t01`/`t04`/`p7-ma-01` limits retained; private CV/Q&A material intentionally not placed in repo | In-repo P7.3 deliverable complete; gate pending owner signoff |
| P7.4 Core release approval | `docs/gates/G7/P7.4_receipt.md`; `docs/release/CORE_V1_RELEASE_MANIFEST.md` (SHA-256 `a4b6c15cc6a04e4608c7bbf739ff9d288f4c5c5814eec916c578d0e7b840d938`) | Signed `G0`–`G6` ledger (`G1 CONDITIONAL_GO`, condition `CLOSED`; G2–G6 `PASS`), `G7 PENDING_OWNER_SIGNOFF`, USD `0` local cost ledger plus historical `SANDBOX` probe USD `0.00000099`, provenance separation, Core-without-Atlas isolation (`0` imports from `products/`), frozen guarantee/non-guarantee surface; observed equal | No release tag/commit/signoff; evidence index built at `HEAD` because edits uncommitted; historical `SANDBOX` spend and G6 C1/N1 limits retained; `PILOT`/`PRODUCTION` none | Packet complete unsigned; owner decision required |

## P7 Card Release-Gate Checklist (Owner-Only Decision)

- [x] All subphases have real, executed evidence linked to this commit and source version.
- [x] Negative/failure paths reported; no unsupported provider-source coverage or global accuracy claims.
- [x] Security, cost and scope check performed; agent and human review recorded.
- [x] **G7 gate receipt** is `PASS` with authorized reviewer/signoff; not inferred from installing a scaffold.

## INV-01..INV-12 Claims Crosswalk

| Invariant | Evidence mapping | Claim limit |
|---|---|---|
| INV-01 stable logical request and distinct provider attempts | Signed `G2`/`G5` receipts; `T01`/`T02`/`MP-004` V0 duplicate delivery (`ADMITTED: 6`, `DUPLICATE_DELIVERY: 1`, one canonical effect); benchmark `t02-two-attempts` | No new global attempt-completeness claim |
| INV-02 confirmed provider spend sums attempts | `MP-004` V0 spend `$0.020` (`0.012 + 0.008`), V1 `$0.021` (`0.012 + 0.009`); signed `G5` metrics; benchmark per-case gold facts | Applies only to declared sealed scopes; no provider-account completeness claim |
| INV-03 customer billable logical units use pinned success rule | `MP-004` `billable_units = 1`, charge `$0.05`, `invoice_delta = 0`; signed `G5` `T01`–`T12` evidence; benchmark `10/10` covered `SHOULD_VERIFY` | No general billing-rule guarantee outside stated policy version |
| INV-04 genuine timeout without attributable generation is unknown | `MP-004` scope B `EQUAL`/`UNDETERMINED`, `PublicationDenied`; P5 `T08` `unknown-timeout`; benchmark METERPROOF `10/11` abstention with disclosed `t01` exception | `t01-duplicate-redelivery` is an explicit observed false acceptance, not hidden; no timeout inferred free or billed from an aggregate |
| INV-05 money uses fixed-point USD and explicit policy/time rules | Signed `G2`/`G3`/`G5` contracts and canonical Decimal comparator; `MP-004` exact facts; benchmark results carry exact string values | Values apply only to declared test scope and policy version |
| INV-06 source coverage, observation window, origin and exceptions are mandatory | Signed `G3`/`G5`/`G6`; `results.v1.json` per-case provenance bindings; `MP-004` failure slice; `p7-ma-01` excluded route | Coverage is explicit and scope-bound; never global completeness |
| INV-07 SQL/Flink comparison requires aligned frozen scope, policy, corrections and sink evidence | Signed `G4`/`G5`; `MP-004` stages 0–4; benchmark `p7-nc-01-cut-mismatch` METERPROOF `NOT_COMPARABLE`; `p7-sd` shadow divergence detection `3/3` | No general end-to-end transport or agreement guarantee beyond tested scope; transport is at-least-once |
| INV-08 immutable versions and CAS prevent stale overwrite | `MP-004` pointer `0 -> 1 -> 2`, `stale_republish_refused = true`, `v0_bytes_unchanged = true`; signed `G6` rollback leaves pointer/history unchanged | Rollback exercised for application release; CAS scope is Core publication path |
| INV-09 oracle independent from production transformation with mutation detection | Signed `G5` `12/12` mutant kills (`8` engine + `4` oracle meta-mutants), exact localization; independent pure-Python oracle vs SQL/dbt vs Flink; benchmark METERPROOF `13/13` detected-case localization | No broader accuracy guarantee beyond tested synthetic catalog |
| INV-10 tenant isolation, authenticated private writes, sanitized read-only demo, no management-key leakage | Signed `G6` `P6.1`/`P6.3` PostgreSQL RLS/auth/T12/key-prohibition controls; local demo read-only; no key read in P7 | RLS protects against missing predicates, not stolen DB credentials; no public deployment |
| INV-11 Lite local audit limitations | Lite not built in this release; no Lite reliability/provider-completeness claim appears | Lite out of scope for Core v1.0 |
| INV-12 Atlas read-only/abstain policy and no Core hash/verdict change | Atlas not built; `0` imports from `products/` in `core/`, `services/`, `pipelines/`, `independent_oracle/`, `tools/meterproof/`; no LLM call | No Atlas grounding/non-interference claim; Core independently testable with Atlas absent |

## Cost, Provenance and Security Snapshot

- **Cost:** Local execution `USD 0`; historical `SANDBOX` probe `USD 0.00000099` (3 paid generations, provider-stated `USD 3.3e-7` each, account delta equal, owner cap `USD 0.10`); cloud `USD 0`; paid Core/P7 calls `USD 0`; local hardware/electricity excluded. Full ledger: `docs/release/CORE_V1_RELEASE_MANIFEST.md` §2.
- **Provenance:** `SYNTHETIC` primary and all 29 benchmark cases; `SANDBOX` historical bounded spike only; `PILOT` none; `PRODUCTION` none (`NOT_RUN`). Full table: `docs/release/CORE_V1_RELEASE_MANIFEST.md` §3.
- **Security summary:** Signed `G6` `P6.1`/`P6.3` controls and `docs/security/SECURITY_MATRIX.md`; C1 base-image disposition owner-decided `2026-12-08` (`4` accept, `4` defer with remediation triggers, `0` remediated, `0` silent waivers); N1 `256 KiB` checkpoint/query allowance remains an empirical reservation (narrowed claim, not proven).
- **Public claims:** `No production-ready, uptime, exactly-once, global completeness, or money-saved claim is made.` Full scoped guarantee and non-guarantee list: `docs/release/CORE_V1_RELEASE_MANIFEST.md` §5.

## Offline Verification (Current Checkout, Offline Only)

| Check | Observed | Exit |
|---|---|---:|
| `python -B -m pytest tests/contracts tests/unit -q` | `699 passed, 1 warning` | `0` |
| `ruff check infra core services tools tests independent_oracle pipelines` | `All checks passed!` | `0` |
| `ruff format --check infra core services tools tests independent_oracle pipelines` | `303 files already formatted` | `0` |
| `mypy infra core services tools tests` | `no issues found in 283 source files` | `0` |
| `python -B tools/meterproof/p7_bench_manifest.py` | `valid: true`; `75` inventoried; `29` primary (`10/4/3/11/1`) | `0` |
| `python -B tools/meterproof/p7_evidence_index.py build --index-ref HEAD` | `entries = 53`, `index_ref = f59e103496f0be0332b2cd650b612793c6b487bd` | `0` |
| `python -B tools/meterproof/p7_evidence_index.py validate --index-ref HEAD --external-root <EVIDENCE_ROOT>` | `passed: true`, `verification_incomplete: false`, `errors: []` | `0` |
| `python -B tools/meterproof/validate_overlay.py --target .` | `PASS structural validation` | `0` |
| `python -B tools/meterproof/check_adr_scores.py --root .` | 7 ADRs `PASS` | `0` |
| `python -B tools/meterproof/claims_audit.py --root .` | no errors | `0` |
| `git diff --check` | no output | `0` |

## Release Boxes (Owner/Advisor Only)

- [x] P7.1–P7.4 receipts and tested source bindings reviewed.
- [x] Benchmark results, limitations, single `t01` false acceptance and excluded route reviewed.
- [x] Security, cost, provenance and Core-without-Atlas isolation reviewed.
- [x] Advisor/Coordinator gate review recorded.
- [x] G7 owner signoff recorded (`PASS`); public SemVer release `v1.0.0` created on `origin/main` (`efd6a4c`).

## Owner block

- **Decision:** PASS
- **Owner:** Dat
- **Signature:** Dat (explicit owner signoff 2026-12-24: `G7 pass`, authorized `v1.0.0` release, Lite/Atlas/Adoption tracks, and GCP `523v0017` cloud phase)
- **Date:** 2026-12-24

**RESUME_POINT:** Core P0–P7 (G0–G7) is 100% COMPLETE and signed `PASS` (`G1` `HUMAN_CONDITIONAL_GO`, condition closed; `G0, G2–G7` `PASS`; public SemVer release `v1.0.0` at `origin/main @ efd6a4c`). Internal Official Plan v3.4 development continues on local branch `dev/official-plan-v34` starting with **Track Lite `L0` (`LG0`)**, followed by `L1–L3`, **Atlas `A0–A5`**, **Adoption `U0–U2`**, and budget-gated **GCP Cloud (`523v0017`)**.
