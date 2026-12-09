# Risk Register / Danh sach rui ro

| Risk ID | Severity | Likelihood | Area | Description | Mitigation | Status |
| --- | --- | --- | --- | --- | --- | --- |
| RISK-0001 | High | High | Toolchain | Host JDK 23 is not a supported Flink runtime (Flink 2.x: Java 17 recommended, 21 experimental). `where.exe java` resolves Oracle Java 23 `shimconsole.exe`; hidden host `java -version` timed out after 20 seconds. The pinned Maven image reports Temurin 17.0.21; Flink Java 17 stream smoke passes. | Keep host JDK/PATH unchanged; use only pinned container JDKs. | Mitigated for P0.4 toolchain; host issue intentionally unchanged |
| RISK-0002 | Medium | High | Toolchain | `flink-connector-kafka` trails Flink core releases; newest Flink may lack a released Kafka connector. | Selected Flink 2.2.1 + `flink-connector-kafka:5.0.0-2.2`; official compatibility source recorded. Stream smoke passed with one taskmanager and one slot; no connector job was built or submitted. | Open |
| RISK-0003 | Medium | High | Toolchain | Host Python 3.14; dbt support and interpreter resolution can differ by shell. P0.4 selects Python 3.13, dbt-core 1.11.17, dbt-postgres 1.11.0 and mypy 1.19.1 per Amendments A1-2/A1-5; the single locked sync and fresh offline clean checkout both succeed. | Keep interpreter checks inside uv and preserve `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`. | Mitigated for P0.4 baseline |
| RISK-0004 | Medium | Medium | Local lab | Full stack on Docker Desktop/Windows may exceed memory; WAL slot growth can fill disk. Docker allocation is 20 CPUs / 8,171,610,112 bytes. All profiles passed and were torn down with zero project resources. Full profile (no object store, NOT_PINNED â†’ P3) used ~2.20 GiB across five Meterproof containers from rounded Docker stats. Global docker system df totals were unchanged before/after. | Preserve bounded WAL settings and mandatory teardown; compare later full-lab measurements if service scope changes. | Mitigated for P0.4 local footprint; revisit when scope changes |
| RISK-0005 | High | Medium | G1 evidence | P1.2 metadata correlated to 9/9 captured P1.1 generation IDs. P1.4 independently compared five frozen single-tenant candidate rows EQUAL and caught M1â€“M5; three true L3 timeouts and L5 remain unresolved. The reducers were not tested for cross-tenant/source identifier collisions. | Preserve per-generation metadata and linked attempt IDs; never assign timeout cost from account aggregates. Extend tenant/source collision fixtures before any broader multi-tenant claim. | Open â€” evaluate bounded evidence at G1; no account-wide provider coverage claim |
| RISK-0006 | High | Medium | Scope | 21 milestones / 82 subphases for one person; risk of stalling mid-Core. | One subphase per work order; Core first; Lite/Atlas only after their gates; replan via `/meterproof-advisor replan`. | Open |
| RISK-0007 | High | Low | Public repo | Repository is public: provider keys, raw provider records, prompts or personal data could leak through receipts/logs. The advisor-reviewed Gitleaks history hit in `PACK_MANIFEST.json` was a false positive: the value is a file SHA-256. A1-6 scopes the allowlist to that exact path plus 64 lowercase hex only; configured history/working-tree scans pass and negative controls prove other shapes/paths remain detected. | Keep `.gitleaks.toml` narrow; run the pinned full-history and working-tree scans before push; preserve the negative controls. Keep `.gitignore` for raw evidence and sanitized receipts only. | Mitigated for the manifest false positive; general risk open |
| RISK-0008 | Medium | High | Licensing | Public-repo license gap; AGPL/ELv2 study-only references must not be copied. | DEC-0009 selects Apache-2.0; the canonical LICENSE text is merged on main. | Closed (merged) |
| RISK-0009 | Medium | Medium | Process | Agents may claim PASS from scaffolding or mocks. | Validator requires gate receipt for passing statuses; advisor re-runs checks; owner signs gates. | Mitigated (partially) |
| RISK-0010 | Medium | Low | Repository hygiene | The external additive overlay still contains the two fixtures relocated out of `data/`; a future apply under a collision-free target could reintroduce paths that violate repo hygiene. | DEC-0007 retires the installer after first import; never run `--apply`; future updates use reviewed diffs under a work order. | Mitigated by DEC-0007 |
| RISK-0011 | Medium | Medium | Contract | Contract v1 freezes at merge; WAVE-01 review found 17 invalid records that the v1 schemas accepted (empty identities, cross-source money fields, MISMATCH with NOT_COMPARABLE). After the merge, a fix would need v2 files. | Contract v1 fixes, including C6, are merged on main; each added rule has a negative control and advisor re-probe evidence. | Closed (merged) |
| RISK-0012 | Medium | High | Repository hygiene | W2 requires tracked `infra/compose/.env.example`, while the pack checker originally flagged every tracked `.env.*` path. The first offline clone failed hygiene on this conflict. | Owner authorized an exception for exactly `infra/compose/.env.example`; unit tests show `.env.*` at other paths remains blocked. Fresh no-hardlinks offline clone passed the complete runbook. | Mitigated by exact-path rule and clean-checkout evidence |
| RISK-0013 | Low | Medium | Repository hygiene | The installed `_agent_ops/tools/check_repo_hygiene.py` carries the DEC-0012 exception, while the pack source `scripts/check_repo_hygiene.py` does not. A pack update would drop the exception, and hygiene would then fail closed on `infra/compose/.env.example`. | In a later wave, rename the placeholder to a non-dot name (e.g. `infra/compose/compose.env.example`) and restore the installed tool to the pack copy. Until then, review any pack update diff. | Open |
| RISK-0014 | High | Medium | G1 provider auth | Two earlier P1.1 preflights returned HTTP 401 because the owner-local key value lacked the `sk-or-` prefix. Owner corrected it; subsequent `/api/v1/key` requests returned HTTP 200. The executor did not open or print the key. | Keep key validation inside the authorized spike client; never expose the value. | Closed â€” key format corrected and endpoint returned HTTP 200 |
| RISK-0015 | High | Medium | G1 free-model pricing | The provider's `:free` model catalog omits `pricing.request` on its free variants. Amendment 01 allows null/absent request pricing only when prompt/completion are exact string zero and every other present price field is string zero or null. Other values remain rejected. | Keep the full A1-1 guard, including extra price fields; retain the live key-usage before/after STOP and monitor future catalog fields. | Mitigated â€” A1-1 tests and live P1.1 session passed with zero usage delta |
| RISK-0016 | High | Medium | G1 gate evidence | A1-5(e) requires zero key-usage delta for every live session, but the first two P1.1 sessions returned HTTP 401 before any before/after readings; their deltas remain UNDETERMINED. | Do not infer zero from missing readings. Require owner evidence for both sessions or pause at B2 and request a fresh decision using the four exact forms. | Open â€” blocks A1-5 pre-decision unless resolved |
| RISK-0017 | Medium | High | P3 cost evidence | P1.1/P1.2 observed only free-variant usage with provider-stated generation cost 0; no non-zero provider cost evidence is available for P3. | Capture a paid run or owner export before P3; this condition does not block P2 under the supplied owner condition. | Open â€” evidence required before P3 |

| RISK-0018 | Medium | Medium | Provider identity | F1-D3 leaves open whether one attempt may link to multiple provider generations; resolving this may affect generation-based spend attribution. | Keep the limitation explicit and do not claim one-attempt/one-generation uniqueness. Require an owner/advisor decision and a regression fixture before expanding this scope. | Open â€” F1-D3; out of scope for WAVE-04 FIX1 |

| RISK-0019 | High | Medium | P2 provider identity | W4-D4 requires provider observations keyed by provider_id and provider_account_ref, but source_receipt.v1 has neither field and sanitized P1.2 records contain neither. No approved mapping source was defined. | Resolved by [DEC-0017](DECISION_LOG.md#dec-0017--provider-identity-binding-at-api-client-ingest-owner-via-pasted-order-2026-12-01); P2.2 must prove ingest-time persistence and exact worker propagation before acceptance. | Closed â€” authorized source decision recorded; implementation remains subject to P2.2 acceptance |

| RISK-0020 | Medium | Medium | Provider binding attribution | Each verified API client has one provider binding, so an application using multiple accounts needs one client per account. An incorrect operator binding can misattribute provider evidence; P2 cannot independently detect the mistake. An APP attempt persisted without a binding is append-only and cannot be retroactively enriched; a later linked provider observation can retain its own server-derived binding while the attempt row remains unbound. | Use only operator-assigned opaque account labels and reviewed client configuration. Bind an app client at ingest when later provider attribution is required; otherwise retain the provider evidence as unlinked/UNDETERMINED. Never infer a binding from a credential, identity field or provider response. | Open â€” accepted limitation under DEC-0017 / R-D3; P2.2 evidence records the append-only consequence |

| RISK-0021 | Medium | Medium | P2 attempt-generation linkage | When a REQUEST_INTENT carries a provider attempt ID, the API may create the append-only provider_attempts row before a later APP receipt supplies a generation ID. The row then retains a null provider_generation_id; immutable APP/PROVIDER source receipts and provider_observations retain the generation and binding. | Treat source receipts and provider observations as authoritative for generation evidence; dbt compares those records and any non-null attempt generation. Do not claim attempt-row backfill. A broader storage/history change requires an owner/advisor design decision and regression tests. | Open â€” observed and scoped in the P2.4 receipt |
# FIX2 risks

| ID | Likelihood | Impact | Area | Risk | Mitigation | State |
|---|---|---|---|---|---|---|
| RISK-0022 | Medium | Medium | Provider temporal history | P2 admits one canonical PROVIDER receipt per binding/generation. Re-observation history and unlinked-to-linked upgrades are unavailable. | API rejects a different receipt with 409 before creating a job; P3.1 must design append-only temporal history and migration. RISK-0021 stays open; no attempt backfill. | Open â€” deferred to P3.1 by FIX2 D1 |

| RISK-0023 | Medium | Medium | Oracle identity | Oracle keys generations by ID only; multi-account collisions can yield DIFFERENT/UNDETERMINED. FIX2 freezer now rejects ambiguous admitted generation IDs, but does not revise oracle semantics. | Keep independent_oracle unchanged in FIX2; isolated oracle writer in P3 must add binding-aware identity with independent controls. | Open â€” D4, WAVE-04 FIX2 |

## WAVE-05 Amendment 01 STOP ? 2026-12-02

RISK-0021 unchanged/open: no attempt-row generation backfill. RISK-0022 and
RISK-0023 remain OPEN: partial uncommitted temporal/binding changes are not
checkpoint-accepted. WIP must not be mistaken for the committed amendment
HEAD or released guarantees. Required test-first evidence is missing and
full regression/lint/V2 acceptance incomplete. Receipt: G3/P3.1_receipt.md.

Recovery01: R2/R4 protected-path lint conflict prevents green checkpoint; RISK-0021/0022/0023 remain open. No full acceptance claimed.

## WAVE-05 checkpoint risk disposition (2026-12-02)

- RISK-0021 remains OPEN: no generation backfill into immutable attempt rows.
- RISK-0022 Core storage/API revision restriction is resolved within the tested
  workflow: new receipt/event IDs create revisions, redelivery is idempotent,
  unlinked-to-linked corrections and historical pinned cuts pass real DB tests.
  This is not a guarantee about an automated live provider collector.
- RISK-0023 binding-aware oracle spend keys are tested with the same generation
  ID in two bindings and a failing/restored mutant. This closes that spend-key
  defect within raw-history fixture scope, not global multi-account completeness.
- RISK-0024 (OPEN, medium): legacy P1 snapshot builder/importer is a single-
  observation path with generation-derived identities. Core temporal correction
  evidence uses the authenticated raw-receipt API with new observation identities.
  A future live correction collector needs versioned observation IDs before its
  re-observations can claim the same workflow. G3 packet states this limitation.
- Sealed directory atomic no-overwrite publication currently requires Windows;
  other platforms fail closed. The one frozen0005 Mypy dynamic-assignment
  diagnostic is scoped/documented; migration runtime coverage is retained.

Phase5 platform refinement: the Windows-only sealing limitation is removed for Linux with a real kernel collision control. Other unsupported platforms/filesystems fail closed. Full GitHub CI remains NOT_RUN; local final source5c5cd2b has153offline,94integration,1E2E green.


Closeout live-state risk: packet commitf54cb32 and fixture LF normalization appeared externally; tests were run on the historical pinnedCRLFbytes. Do not infer tests remain green for the current LFworkingcopy. Preserve externalchanges pendingowner/advisorreconciliation.

## FIX1 bounded compatibility notes
Legacy invoice imports without typed coverage remain NULL and publication is denied;
no completeness is invented or backfilled. Coverage is still only for the declared
sealed scope, not global provider completeness. Existing RISK-0021 and RISK-0024
remain. G1 cost condition is CLOSED per owner merge; earlier OPEN/fixture warnings
are historical and superseded by PROJECT_STATUS local-main integration. No P4 claim.

## P4.3 finite-state scope and unproven guarantees (2026-12-03)
- The Java path is a bounded SYNTHETIC/SANDBOX replay candidate, never a publisher. State TTL is disabled; raw observations are retained to terminal completion and bounded by explicit Kafka endpoint vectors. Safe TTL/cleanup for an unbounded production stream is unproven.
- JDBC atomicity is limited to the isolated inbox/candidate transaction. Delivery remains at-least-once; completed checkpoints alone do not establish external provider completeness or end-to-end exactly-once behavior.
- P4.3's two-record CDC lab, hand-worked temporal unit case, isolated JDBC rollback controls, and real TaskManager recovery do not establish P4.4's full same-cut/topology/coverage preflight. P4.4 and its descriptor-bound faults remain mandatory.
- Maven package artifacts and original evidence are external. Final evidence must match the post-review source/JAR; a passing earlier JAR is not acceptance for later changes.

## P4 stream watermark evidence risk — 2026-12-03
Ordered finite replay produces matching finalized candidates, but two test-source instrumentation attempts observed only MIN before records and terminal MAX at closure. Do not claim measured within/beyond5second lateness safety from these traces. T04 boundary blocked for review; no runtime/pin incompatibility established. Whole Phase4/G4 acceptance withheld; source/JAR/observations in external p44-t04-stop-evidence.json.


WAVE-06 closeout: previous T04 finite-watermark evidence risk superseded by accepted fix and final-JAR finite7/3/1 and7/4/1 EQUAL revalidation. Remaining scoped limits: finiteSYNTHETIC only, unboundedTTL/cross-version recovery unproven, no provider/global completeness or exactly-once/savings guarantee, remoteCI not triggered. Clean offline rebuild class/resource bytes match tested artifact but archive metadata SHA differed; exact testedartifact and bothhashes retained. G4unsigned/advisorreviewpending.


## WAVE-06 FIX1 risk reconciliation
R1-R4 have scoped executed evidence in the FIX1 receipts; advisor review remains pending. Slot loss now refuses retained-offset resume, including deleted connector config. Terminal commits reuse a durable checkpoint identity across both injected crash boundaries. Replay control now distinguishes crash from no-crash with valid hashes. Sink tenant/vector mismatches block preflight. Remaining limits and resource sampling qualification are in the unsigned G4 packet; no broader operational guarantee is inferred.

## WAVE-06 FIX2 control-ledger limits

The local retirement ledger must be retained with external evidence across Docker teardown and restored consistently with descriptors. It is not a distributed lock or protection against an owner replacing the ledger/path. Corrupt/unavailable storage and a recorded pending recovery fail closed; a lost ledger requires recovery of control evidence, not a new empty registry. F2/F3/F4 and final-JAR evidence remain accepted and untouched. The raw scratch descriptor is transport-diagnostic only; it is not business-comparison acceptance.


## WAVE-06 FIX3 H1 risk reconciliation (2026-12-04)
Missing/empty/uninitialized/path-mismatched ledger now refuses reuse through public checks; explicit legacy eligibility replaces the fail-open no-history fallback. Twelve failing-first and causal mutant cases plus real P4.1 regression are in the FIX3 receipt. FIX2 retirement evidence survives adoption and teardown. Residual: operator must retain/restore ledger at its declared resolved path; explicit replacement/redeclaration, distributed fencing and unbounded-stream safety remain outside this local guarantee. Advisor review and G4 owner decision pending.


## WAVE-07A D3 boundary clarification STOP (2026-12-04)
Phase 0 records committed at 4b0ca82 and 2a341b8. P5 implementation NOT_RUN. D3 says Core never imports tools; existing core/replay/isolated.py:25-26 and seal_snapshot.py:15 import tools.meterproof. D10 names the narrower comparator/publication boundary. Replay behavior is frozen and replay writes are outside ALLOWED WRITES. The order expressly requires STOP for a decision conflicting with existing code. No import was changed. Evidence: external wave07/phase0-d3-boundary-stop.json. This is an order clarification, not a hard-bug attempt or claimed runtime failure.
RESUME_POINT: advisor clarifies that D3/D10 prohibit tools/oracle imports in the new comparator/publication modules while grandfathering existing frozen replay imports, or explicitly amends scope for a separate boundary refactor. After clarification, reverify git/resources, complete Phase 1 intake and implement failing-first verifier/proof/DB publication controls. No branch recreation or Phase 0 repeat. USD 0; all protected artifacts/resources retained and untouched.


## WAVE-07A Amendment 1 boundary debt
Existing Core replay imports tools.meterproof.export_candidate and freeze_manifest are grandfathered; replay remains frozen. A separate reviewed refactor may move these responsibilities. New P5 comparator/publication code must not introduce tools/oracle imports. Amendment 1 resolves the previous D3 STOP; offline guard test added. No new P5 admission guarantee proven yet.


## WAVE-07A admission-time semantics STOP (current authority)
Date: 2026-12-04. Code 0cc7863299b9533882e8cc0a8c041d56d272cb36; Phase 1 is incomplete, no READY_FOR_REVIEW. Amendment 1 remains resolved.
Real wave07 execution p44-run-9556723aac71 reached FINISHED, completed checkpoint 2, finalized JDBC receipt and VALIDATED P5 transport proof. SQL/oracle include three receipts; Flink returns zero facts. Source first-observed times precede cut 2026-12-04T00:00:00Z but server admissions are 2026-12-04T03:39:32Z. CandidateEvaluator.java:51-52 filters both timestamps; written DOMAIN_SPEC D3 defines first-observed cutoff, P4 addendum says admitted evidence but does not specify admission cutoff versus sealed snapshot membership. D5 truth table does not settle this edge. D5 says STOP on an unsettled rule; no behavior correction or cut shift attempted.
Observed DIFFERENT/UNDETERMINED; actual publish() refused REPORT_ADMISSION_DENIED; report_count 0, pointer_version 0. Manifest 1e8266dd58c669456af18d88562ef5c9f9739272937ffe1ccd29afe168d55f2a; bundle 7ad4c9cdf60b1bfc5667f7683fa7382170d1665bd0cbbf201098278bf01e2647; descriptor af2ef3195a81c8ff551389db230b7cb1e84ba8ddf8dbe54c768f8ed63d0c7a9f; unchanged G4 JAR d2e05ee64e88af731d9585824a296fb7945fe10d634a71e3ba5b3b8f1c9e7d88.
Evidence outside repo: wave07/p51-admission-time-semantic-stop.json, p51-source-hashes.json, p51-live-attempt1.log, p51-live-attempt2.log, p44-d85d05072a/p44-run-9556723aac71/p5-verification.json (complete failing scope). First run's absent Kafka topics were fixed at 0cc7863; second run passed transport and exposed a distinct semantics question, not an unresolved repeat of that topic issue. Live duration second run 140.2615s. Two live executions total; no fix attempt for the unsettled semantic rule.
Scoped controls: 34 passed (p51-pre-live-tests.log), ten proof refusal controls fail under DIFFERENT stub (p51-proof-negative-control.log, exit 1), DB ERROR mapping failing-first corrected (p51-internal-before.log, exit 1; admission-after2 exit 0). Full Phase 4 NOT_RUN. Phase 2 manual reference/parity and Phase 3 mutations NOT_RUN; partial P5 semantics note documents the unresolved edge, not completed P5.2 acceptance.
Resource samples p51-final-resource-sample.txt and p51-oom.txt; no project OOM observed. Project-only full-profile teardown exit 0 (p51-stop-teardown.log), empty project container/volume labels, dataforge-postgres still running/untouched. wave06 ledger hash unchanged d272cf659d00039ed290435c689682b0b90f820b619e24f47efe2f4668ee0bb3. USD 0; no Java build or behavior correction, host JDK/key/provider/cloud/push/merge/signoff.
RESUME_POINT: advisor answers whether a receipt with first_observed_at <= as_known_at < admitted_at, admitted in the sealed snapshot, belongs in computation. After amendment, reverify git/resources, preserve all wave07 evidence/ledger, complete P5.1 acceptance and then Phase 2 manual parity; any Java correction requires D5 regressions before Phase 3 acceptance. If exclusion needs frozen replay changes, explicit amended scope is required. Do not recreate branch or rerun Phase 0.


## WAVE-07A Amendment 2 seal-time scope
Receipts in flight at as_known_at count when admitted before the seal and first_observed_at <= as_known_at. Seal time is part of cut identity through the bundle digest. Reproducibility holds per sealed bundle, not knowledge timestamp alone. Java admission-time cutoff correction and new-JAR regressions pending. Previous admission-time STOP resolved by Amendment 2.


## WAVE-07A Phase 4 P2 E2E compatibility and local hygiene artifacts (2026-12-04)
- Risk: Phase 2 dbt alignment (642244c) unconditionally changed counted_invoice_source_event_ids emission and no-generation timeout wording, breaking P2 E2E (tests/e2e/test_p2_vertical_slice.py) which compares unpinned oracle output and SHA-pinned expected_P1.3_F2-S.json. Strict repo hygiene also fails on gitignored local artifacts (pipelines/dbt/logs/dbt.log and .venv/).
- Mitigation / Owner: STOP before WAVE-07A closeout; advisor decides between legacy unpinned dbt branch (+ Phase 3 SQL mutation re-verification) or P2 E2E/fixture revision, and authorizes local gitignored cleanup.


## WAVE-07A Phase 4d F3 zero-provider-spend regression in dbt 642244c (2026-12-04)
- Risk: fct_provider_spend.sql:8 (642244c) marks provider_spend_in_scope=true whenever any APP receipt exists, emitting known_provider_spend_usd="0.000000000000" on invoice-only F3 (no PROVIDER receipts, no UNKNOWN_PROVIDER_OUTCOME), contradicting expected_P1.3_F3.json ("no provider amount or zero-cost claim is made"). Additionally, passing pinned_cut to oracle.py filters out post-cut receipts in select_history() before late source_exclusions are emitted.
- Mitigation / Owner: Business-code change is out of bounds during Phase 4 takeover; diagnostic edit to test_p2_vertical_slice.py reverted cleanly, STOP recorded for advisor resolution.


## WAVE-07A Amendment 3 Java unconditional provider-spend and half-even scope gap (2026-12-04)
- Risk: CandidateEvaluator.java:194-195,203 emits known_provider_spend_usd="0.000000000000", unattributed_known_spend_usd="0.000000000000", and provider_generation_ids_counted=[] unconditionally. Accepted Flink population wave07/manual-e7e7de3cc6 (half-even, APP-only) has all-empty external_provider_scope arrays identical to F3, so dbt cannot distinguish them without a FROZEN freeze_manifest/schema change or a half-even/Java expectation update.
- Mitigation / Owner: STOPPED per D-A3.1 and D-A3.4 before modifying dbt/oracle/E2E; awaiting advisor decision.


## WAVE-07A final reconciliation
Final risks: finite synthetic scope; one integration skip; P1 unpinned presentation compatibility; source membership per sealed bundle; local ledger retention; unbounded TTL and cross-version restore unproven. No new guarantee inferred from scaffolding.


## WAVE-07B P5.3–P5.4 & G5 Carry-Overs (2026-12-05)
- `F-07B-1` & Amendment 1 resolved: dbt (`f9d5b33`) and Flink (`1da96fc`, JAR `cbafb8fa...`) post-cut exclusion defect fixed per `P5_SEMANTICS_NOTE:62`; stale `test_dbt_seed_fixture.py` / `test_dbt_reference_cut.py` expectations aligned at Freeze v4 `20c7ea0`, cross-checked against `independent_oracle`, and `full-integration` passed (`165 passed, 0 failed, 0 skipped` with `METERPROOF_SQL_DSN` set).
- E12 carry-overs (recorded as `RISK/MINOR` for post-G5 scheduling, unchanged in WAVE-07B):
  - `RISK/MINOR`: Do not split `tools/meterproof/p4_cdc.py`.
  - `RISK/MINOR`: Do not reflow Java lines in `pipelines/flink_java/` (preserve line-stable mutant patch anchors).
  - `RISK/MINOR`: Keep `independent_oracle`'s legacy unpinned profile unchanged for P1 offline compatibility (`expected_P1.3_*` preserved byte-identically).
- Open gate conditions (`PENDING` for G5): reviewer clean-environment MP-004 replay (`P5.4 Verification`), human/advisor review, and owner signature (`PENDING_OWNER_SIGNOFF`).
- Ongoing system limits: finite `SYNTHETIC`/`SANDBOX` scope; at-least-once transport (no exactly-once claim); local SQLite cut-retirement ledger (not a distributed fence); unbounded state TTL and cross-version Flink checkpoint migration remain unproven; USD 0.

## FIX3 coverage reservation recovery limit (2026-12-06)
An abruptly terminated importer can leave a `.claim` reservation and/or staging evidence. Later callers reject with COVERAGE_DESTINATION_BUSY after 30 seconds; the wrapper never guesses that an owner is dead or steals its reservation. Operator recovery must establish no live claimant and reconcile DB/file evidence before removing abandoned files. The executed deferred-FK commit-failure test covers known rollback, not host/process crash or an ambiguous network commit acknowledgement. No distributed crash-atomic DB/filesystem guarantee is claimed.

## WAVE-08B open supply-chain risk

| Risk ID | Severity | Likelihood | Area | Description | Mitigation | Status |
|---|---|---|---|---|---|---|
| RISK-0025 | High | Medium | P6 base-image security | Trivy 0.71.2 found HIGH/CRITICAL OS and Go standard-library findings in the four exact P6/P6.4 image digests. Per-CVE package versions, upstream fixes when reported, reachability status and conditional impacts are in docs/security/BASE_IMAGE_CVE_DISPOSITION.md. Runtime container inspection (f09-runtime-details.log) established equivalence groups (startup-only gosu, ssl=off, unused systemd/gnupg/perl/sqlite3, pip-vendored Python tools) and eliminated generic UNPROVEN labels; dynamic-linked libxml2/ssl and ad-hoc container shell unknowns remain explicitly OPEN. | Keep local-only internal networks, no public ports and no provider/cloud credentials; retain the explicit per-CVE OPEN list; replace digests when patched and rescan, then rerun affected C3/F11 checks before any broader release. | OWNER-DISPOSED 2026-12-08 (G6, DEC-0033): 4 accept, 4 defer with remediation triggers; scanner findings remain open; no silent waiver |

## RISK-0026 - FIX3 incomplete acceptance (CLOSED 2026-12-08)

Closed: FIX4 closed M1/M2 and N2-N5 by scoped controls; Dat accepted N1 as a narrowed claim (Option A) at G6 signoff (DEC-0033). Text below is historical.

N1-N5 PENDING. N1/N2 source has unit evidence only; checkpoint/query cost empirical. N3 rejects bypasses but flags legitimate P6.4 list; attempt ceiling reached, failed attempt committed inadvertently. Live/static/scanner reruns and N4/N5 pending. Mitigation: no favorable G6 review; advisor authorizes further attempts then ordered controls.

## 2026-12-08 FIX3 final partial disposition

RISK-0026 remains OPEN: full healthy-rule WAL cannot complete within120s under observed full-profile load; checkpoint/query reservation empirical. Unavailable alert/current-job observations remain PENDING. N2-N5 scoped controls closed; any further N1 source attempt needs advisor authorization.


## 2026-12-08 FIX4 update - RISK-0026 remains OPEN

Two fresh healthy Phase 3 WAL runs completed with fresh-cut recovery and recorded headroom. Latest runbooks{'PASSED': 34, 'PENDING': 0, 'FAILED': 0}; dependent{'WAL-3': 'PASSED', 'CONN-5': 'PASSED', 'FLINK-2': 'PASSED', 'FLINK-7': 'PASSED', 'DLQ-3': 'PASSED', 'RVC-4': 'PASSED'}. M1/M2 closed in documented scope. Checkpoint/query256KiB still empirical/PENDING; unrelated writer consumption and OS hard real-time scheduling are not universally bounded. C1 remains OPEN with blank owner decisions. Earlier FIX3 state above is historical; source0a9c38f766246b079b416269b1db6a196e4296b5 and FIX4 receipt govern.

## RISK-0027 - WAVE-09A1 P7.1 C4 after-state evidence missing (CLOSED 2026-12-08)

Closed per `docs/ops/prompts/WAVE-09A1_AMENDMENT_1.md` (A1–A3):
- **A1 C4 late after-manifest:** Captured `c4-after-late.json` at `2026-12-08T08:18:54.019237+00:00` (`57b88e5cf5d4967e7ea62a4c7935b052e1d1faa75e42a6d8b8f63c58f7940bfe`) and `c4-compare-late.json` (`d664b27d1ad7216fc0a6f8f17391026e162bf3d8ead5a11ec0a2bb0d47cb1622`) -> `integrity_match: true, diff_count: 0` across all `wave06` (`12,824`), `wave07` (`76,157`), `wave07b` (`80,623`), `wave08` (`113,867`) files and lab ledger (`d272cf659d00039ed290435c689682b0b90f820b619e24f47efe2f4668ee0bb3`). Limitation: single bracket covers the whole P7.1 compose + quota-fallback interval rather than each compose interval separately; future compose intervals enforce `finally` per-interval brackets (`p7_integrity.py`).
- **A2 Tier A reconciliation:** `p7_reproduce.py` updated to write under per-SHA directories (`tier-a/<short-sha>/`, etc.) and refuse overwriting existing summaries (`test_p7_reproduce.py`). `P7.1_receipt.md` records `37e4ce9` Tier A and `438 passed` as `NOT_RETAINED`, `4684141` Tier A as `439 passed` (`54.076s`), and re-anchored clean-clone `OFFLINE_TIER_A` at `2232ef5` (`73.058s`, `440 passed`, offline reusing `wave09` `uv` cache).
- **A3 `verify-docs` log:** Captured `verify-docs.log` (`exit 0`, `matched: true, diff_count: 0`) at `2232ef5`.

Historical STOP description: The P7.1 evidence directory initially contained `c4-before.json` without a post-teardown C4 after-manifest, and the `4684141` Tier A run overwrote the `37e4ce9` Tier A summary.

## RISK-0028 - WAVE-09A1 FIX1 Part L L8 round-budget STOP and deleted probe-r2..r4 artifacts (OPEN 2026-12-08)

- **Area / Severity:** P7.2 FIX1 Part L (`L8` bounded `FEASIBILITY_PROBE`) / High (process & evidence retention breach).
- **Description:** Bounded 2-case L8 feasibility probes (`p7-sv-01-single-success`, `p7-mnv-02-sql-closed-end-covered`) exceeded H18's 3-round Part L limit (`r1..r5`), `probe-r2..r4` output directories were deleted by the executor before subsequent relaunches (violating H10/M1/S7 failed-run retention; only `r1` evidence and empty `probe-r5` dirs remain on disk), and `probe-r5` (`task-570`) was canceled during Orca interruption before executing any case. Windows Hyper-V excluded TCP range `54235-54334` after host restart also blocked default port `54329`, requiring `METERPROOF_POSTGRES_PORT=54339`.
- **Mitigation / Disposition:** Execution halted immediately (`Result: STOPPED`, no `probe-r6` started); final C4 check confirms `integrity_match: true, diff_count: 0` across `wave06..wave08` and ledger; zero Meterproof containers/volumes; `dataforge-postgres` healthy and untouched. Exact `r1..r5` history and retained/`DELETED_BY_EXECUTOR` accounting recorded in `D:/DATA_ENGINEER/METERPROOF/.meterproof/reports/WAVE-09A1_EXECUTION_REPORT.md` (`FIX1` section). Requires explicit advisor/owner recovery authorization before rerunning L8 on `54339` and completing `L9`/`F9`. Status: OPEN.

### WAVE-09A1 FIX1 Luna continuation authorization

Amendment 1 is committed at `22374d4` and authorizes exactly one `probe-r6` round. This lifts the prior H18 probe-round STOP only for that named pair; `probe-r2..r4` remain `DELETED_BY_EXECUTOR` and are not recreated. The r6 output and any remaining M1 cohort-route gap determine the final disposition; RISK-0028 remains OPEN until that evidence is recorded.

## RISK-0029 - WAVE-09A1 FIX1 probe-r6 collector binding failure and unsupported cohort routes (OPEN 2026-12-09)

- **Area / Severity:** P7.2 FIX1 Part L (M7 live collector and M1 cohort executability) / High (acceptance and evidence correctness).
- **Description:** The one authorized probe-r6 exited 1 after two SV01 attempts. The Core publication attempt artifacts say PUBLISHED, but the collector returned no Core decision row and represented publication as NOT_MEASURED because the source-manifest capture run ID differs from the publisher execution run ID while the read-only join requires equality. The collected bundle therefore lacks the candidate payload and bound attempt-log fields and fails validation. Separately, the cohort preflight rejects 16 of 30 primary observations for unsupported routes.
- **Evidence:** wave09/09a/p7.2/feasibility/probe-r6/run_summary.partial.json; retained attempts with manifest SHA-256 418d07dac144cd250b100882933592376f6e5ce9f0539a0989341d07da36366b and d520355067026430a66507c205baf7456199fc0ff79cfef3f18fef8b22dd1c6b; C4 diff_count 0; detailed continuation in the external WAVE-09A1_EXECUTION_REPORT.md.
- **Mitigation / Disposition:** Preserve the failed artifacts. Do not rerun r7 or the cohort under this order. A future scoped order must provide failing-first controls and repair the collector identity/no-row behavior, then implement or explicitly adjudicate all 16 unsupported routes before L9. RISK-0028 remains OPEN for the separate historical probe-r2..r4 retention breach. Status: OPEN.

E1 remediation note (2026-12-09): the M7 identity/join/no-row behavior is corrected and offline-verified in commit `8c152740`; the authorized r7a live re-check remains NOT_RUN because E2 hit the separate immediate route-contract STOP. RISK-0029 remains OPEN until a newly scoped order can run the live re-check.

## RISK-0030 - WAVE-09A1 FIX1 E2 T06/T07 population projection conflict (CLOSED 2026-12-09)

- **Area / Severity:** P7.2 FIX1 M1/M3 route executability and locked case contract / High (the primary paired cohort cannot satisfy the committed batch projection).
- **Description:** The original E2 audit found that all four T06 and all three T07 labels declared 13 `batch_population_keys`, while frozen `p5_manual.prepare_manual` selects 12 rows at `.05` or one row at `.025`. Combining price cuts would not form one frozen source manifest/publication candidate.
- **Evidence:** Amendment 3 adjudicated this as a derived-field inconsistency. G1's all-manifest validator reports exactly the seven expected mismatches on the original labels (native exit 1), and passes the corrected labels (native exit 0); the stale-union negative control still fails exactly those seven. `labels.v2.json` SHA-256 changed only from `C6DB56092BA7E08334099B5B7C799C44F0514A10F8000BACC1C9DE3D7C638BF8` to `7EA7FCA72FAE7BFE87C910E98E05325280CE7461A4BA1D471C95BA6F74C21358`. Logs: `wave09/09a/fix1-continuation-2/g1/population-validator-before/e2-pop-1-validator-cli2.log`, `wave09/09a/fix1-continuation-2/g1/population-validator-after/labels-validator.log`, `unit-negative-control.log`.
- **Mitigation / Disposition:** G1 corrected only `batch_population_keys` to the key set selected by the frozen price filter. Gold, scored keys, class, candidate scope, intervention, mutant identity, population and Core semantics are unchanged. The pre-lock case contract is consistent; live route qualification remains pending. Status: CLOSED for the derived-field conflict.


E3/E4 continuation note (2026-12-09): the all-30 route dispatcher and offline route contracts are committed at `acc7a0c`; 88 P7 unit controls and the registration-only preflight pass. G1 closes the derived projection conflict (RISK-0030). Amendment 3 authorizes r7a-r7g only (7 invocations/14 cases), and the committed coverage matrix identifies nine non-compatible shapes still unproven after that budget. The next M7 live failure, C4 diff, protected-path attempt, resource breach, or uncovered shape at cap requires STOP before L9; RISK-0029 remains OPEN until live recheck and the supplemental route shortfall is resolved.


E4 preflight note (2026-12-09): the 30-case route registry and coverage matrix are runtime-locked at `1260b13`; E3 and offline Java builds pass. r7a-r7g remain NOT_RUN. The authorized fourteen cases do not cover nine distinct shapes listed in `docs/benchmark/P7.2_R7_COVERAGE_MATRIX.md`; RISK-0029 remains OPEN until r7a M7 recheck and the uncovered-route supplemental decision are resolved.


E4 preflight/lock note (2026-12-09): route and matrix bytes are locked at `53a8136`; the 14-case matrix selects r7a-r7g and explicitly records nine incompatible shapes outside the cap. Final dry-run remains registration-only; no live route is accepted. Port 54339 is currently outside exclusions and listener-free; local pinned images/JAR and disk reserves preflight. RISK-0029 stays OPEN; any remaining matrix gap after r7g is a STOP before L9.


E4 final preflight note (2026-12-09): at HEAD `53a8136`, route adapters and the seven-pair matrix are runtime-locked. Preflight confirms port 54339 outside exclusions/free, local pinned images and frozen JAR valid, >2 GiB disk reserve, no Meterproof resources, and dataforge-postgres healthy. r7a-r7g remain not run; the matrix records nine shapes outside the 14-case cap. RISK-0029 remains OPEN until r7a M7 recheck and supplemental route shortfall resolution.

E4 restart recovery (2026-12-09): r7a attempt 1 was interrupted during C4 preflight; H17 confirms no surviving runner/process, no C4 manifest, no case execution and no retry consumed. Per advisor ruling, the inactive 17:05–20:05 +07 window is excluded; active budget at 20:26:02 was 01:44:36 / 05:00 with 03:15:23 remaining. Fresh r7a-attempt-2 passes C4 diff_count 0 and H16. r7 remains 0/7, 0/14; M7 live check pending. Nine matrix shapes still block L9 after the authorized cap.
E4 r7a launcher failure (2026-12-09): runner process start 1 failed native1 before case execution because file-path invocation omitted the repository package root (ModuleNotFoundError tools). Attempt 2 project-only teardown, post-failure C4 and resource checks passed; diff_count 0. No case, publication or M7 observation. Offline package-module import and runner --help pass under fresh H16 in attempt 3. One corrected retry remains; this does not alter the separate post-r7g nine-shape STOP.
WAVE-09A1 E4 STOP (2026-12-09): corrected r7a retry failed native1 in the first SV01 attempt with PackageNotFoundError (dbt-core metadata unavailable) before SQL/DBT/Flink/Core evidence. MNV02 and r7b-r7g were not run. Retry allowance1/1 consumed. C4 diff0, protocol lock matched, project teardown/resource checks clean; dataforge-postgres untouched. RISK-0029 remains OPEN; no L9/F9/review request. An untracked Amendment 4 prompt appeared after STOP and is not owner-ratified within this order.
Amendment 4 K1 status (2026-12-09): Dat owner-ratified Amendment 4 at approx. 21:30 +07, no Sol critique. K1 runtime guard committed at 8c3c49d. Baseline missing-guard and base-interpreter/dbt-core controls failed first. After K1, 100 P7 unit tests, Ruff/format/Mypy/diff-check pass; actual locked-uv admission validates 11 exact runtime distributions. K2 is pending; K3 outer clock has not started; prior E4 active time 02:29:24 and monitored-live 00:13:49 remain. RISK-0029 stays OPEN until live routes and nine shape gaps resolve.
Amendment 4 K2 status (2026-12-09): attempt4 cache copy began at 22:25:56 +07 and matched the retained P7.1 uv-cache at 7446 files / 155754208 B; locked offline all-groups uv sync exited0 in6.019s; no network. Actual attempt4 venv admission passes Python3.13.9 and all 11 locked runtime distributions. K2 elapsed at 22:38:20 was00:12:24, remaining04:47:36. K3 r7a launch remains unstarted and has no environment/launcher retry.
Amendment4 K3 prelaunch status (2026-12-09 23:00 +07): K2 passed offline; attempt4 actual H16/K1 admission passes. Fresh C4 diff0; H18 disk/memory/OOM and ownership pass; port54339 free/outside exclusions; pinned images and frozen JAR valid; no Meterproof resources; dataforge healthy/untouched. K2 clock 00:34:30 elapsed, 04:25:30 remain. Exactly one attempt4 r7a runner launch remains; no launcher/environment retry. Attempt3 refusal remains non-accepting, zero matrix slots.
Amendment4 K3 STOP (2026-12-09): the sole attempt4 launch exited native2 after1.447s because its PowerShell wrapper passed null protected root to argparse; p7_bench_run never initialized. No business case/K1 admission/C4 supervisor/Compose. Retry allowance1/1 consumed. External post-failure C4 diff0, resources clean, dataforge healthy untouched. No K4, L9/F9/cohort/review. RISK-0029 remains OPEN.