# G4 real CDC/Flink candidate evidence packet

Status: PASS (owner signed: Dat, 2026-12-04, source 46c93ff / recovery code 7dba908 / final JAR d2e05ee6)

Advisor gate review: READY_FOR_OWNER_SIGNOFF, docs/ops/reviews/G4_GATE_REVIEW.md (P4.1-P4.4 APPROVE after FIX1-FIX3). Drafted unsigned by the executor; the owner decision below is the gate approval. Sections further down that say "IN_PROGRESS", "owner blank" or "boxes unchecked" are historical snapshots from before signoff. Current recovery/preflight code commit: `7dba908` (FIX3 H1). Accepted Java/JAR source remains the FIX1 artifact below. Original packet baseline was `6827949`; original P4.3/P4.4 commits and their evidence below are historical where superseded by the FIX1 crosswalk.

## Declared scope and artifact binding

Finite SYNTHETIC local PostgreSQL18.7 -> real Debezium3.7.1 -> Kafka4.3.2 -> independent Flink2.2.1-java17/connector5.0.0-2.2 -> isolated JDBC candidates, compared with unchanged SQL/dbt using the same sealed source population. No Core publication call, no cloud/provider/paid call or real charge/savings claim. USD0. Atlas/Lite and P5 verifier/MP-004 stay deferred, not removed.

| Binding | SHA256 / evidence |
|---|---|
| Final Java/POM source tree | `5105481ee984b53c8a4786044aef9e142036ff102c63f41949ac68953cb4d79a` |
| Final JAR | `d2e05ee64e88af731d9585824a296fb7945fe10d634a71e3ba5b3b8f1c9e7d88` |
| Same-cut input descriptor | `2297a1fb419870e176dc6a3afda868b3cc957b3c110ee95407af7cdc9dafee9a` |
| Source manifest | `ade633ed1d270a688d7cbcf4aff47a7a238073d26f9c8ac13b1ab7ae988b20cb` |
| Sealed bundle | `b3cf91bbd7d3aece26b81620c6feeeeeb093f9aadfca16dacaa838512a5c0e59` |
| File-by-file source lineage | external `wave06/fix1-final-jar/artifact.json` and frozen final source |
| Canonical final Phase 5 rebuild | same tested JAR bytes and entry payloads, `fix1-phase5/artifact-check.json` |

PG snapshot/LSN, raw bindings/admissions/revisions, invoice export/coverage, exact case scope, policy, code/JAR, CDC identity/provenance, Kafka topic IDs/topology and paired per-partition explicit start/exclusive-end offsets are pinned by the P4 descriptor. Original P2 manifest/bundle/NOT_RUN fields are unchanged. Identity proof uses the full tenant/source/event/receipt/payload hash set, not counts or max LSN. Missing/changed inputs, missing partitions, recreated/truncated topics or unavailable starts block; no offset-reset fallback.

## P4 card crosswalk

All commands below actually ran; detailed command strings, exit files, expected/observed, negative controls and limits are in the linked subphase receipts. `R` denotes external artifact root `D:/DATA_ENGINEER/METERPROOF/.meterproof/wave06/`.

| Card item | Command / source | Expected -> observed; negative; tier; limitation |
|---|---|---|
| P4.1 Build/inspect | `uv run --locked pytest tests/integration/test_p4_cdc.py -v -s`; code454704f | Real snapshot/WAL for3streams and restart; UPDATE bookkeeping filtered; delete/business edits refused. Raw probe c/u/d/tombstone. LiveDocker tier, not external-provider completeness |
| P4.1 Artifacts | compose/config/0009/SMT; receipt | Full image pins, explicit router/converters/tuple keys, slot/publication/roles, source coordinates captured. Maven/SMT packaged externally; no Confluent components |
| P4.1 Verification | live role-denial/slot-loss/restart controls | SQLSTATE42501/55000; disposable-slot resume refuses after loss; reconnect resumes stored offsets. D15 canonical effect proven by final T01/T03 |
| P4.1 Receipt | [P4.1_receipt.md](P4.1_receipt.md) | Process commands/logs/code/expected/observed/negative/tier/limits retained |
| P4.2 Build/inspect | `pytest tests/integration/test_p4_identities_retention.py -v -s`; code19c3b5e | Separate source/transport/read-attempt identities; strict frozen receipt + extensible envelope; dead-letter rejection; no provider-attempt inflation |
| P4.2 Artifacts | local transport/vector schemas and raw audits | Topic/partition offsets, op/snapshot/LSN/txId provenance; additive DDL only on isolated probe; no v1 schema change |
| P4.2 Verification | expiry and capped pause/resume live drills | Required expired start raises OffsetUnavailableError;10-row bounded pause recovers0gaps; WAL/Kafka retention metrics recorded. No earliest/latest fallback; D15 effect closed by final T01/T03 |
| P4.2 Receipt | [P4.2_receipt.md](P4.2_receipt.md) | Exact evidence retained; preceding modules never claim JDBC guarantee before final dependency discharge |
| P4.3 Build/inspect | pinned Maven `mvn -B -o test package`; code38ccc1c and finalcaaeb94 | Independent Java admission/temporal selection/anchor/money/late recomputation; finite keyed identity maps, TTLdisabled. Hand-worked revisions/cross-period/timeout cases; no shared reducer |
| P4.3 Artifacts | final source tree/JAR above; production bound5s/idleness1s | Java17bytecode, packaged Kafka/JDBC, provided Flink runtime, dependency tree/runtime license metadata retained; cached deterministic rebuild. Unbounded TTL safety unproven |
| P4.3 Verification |8real Java/JDBC tests + final bounded runtime | Inbox+effects transaction, conflict/stale-partial guard, rollback/idempotency, cross-source equal event IDs, denied Core writes. Actual source progress/terminal watermark/finalized covering checkpoint + matching DB receipt. No exactly-once claim |
| P4.3 Receipt | [P4.3_receipt.md](P4.3_receipt.md) and final P4.4 | Historical P4.3JAR scoped; final readability refactor + final-JAR full suite in P4.4 supersede runtime artifact |
| P4.4 Build/inspect | `p44-readable-final-run.py` via runpy, exit0; codecaaeb94 | Same-cut full-row preflight calls unchanged comparator; real TaskManager SIGKILL after Ecommit/before covering checkpoint; state/coordinates recovered |
| P4.4 Artifacts | `R/p44-readable-final-validation/` | Immutable input/completion, REST C0/final checkpoints, source progress, DB keys/count/digests, marker/container/PID/kill/reread logs, source/JAR hashes |
| P4.4 Verification | T01/T03/T04/T10 + exact sink mutant | All final comparisons EQUAL; T04 finite/within/beyond7/3/1 and7/4/1; same-descriptor crash/order/repeats have identical persisted facts/keys/count/digest. Disabled-idempotency job1 detected; harness0 requires expected reason and actual crash. Earlier MIN-only/invalid controls are not acceptance |
| P4.4 Receipt | [P4.4_receipt.md](P4.4_receipt.md) | All required final artifact commands/negative evidence/limits and prior STOP supersession recorded; advisor approval still pending |

## Phase5 final acceptance

Corrected clean-stack run: **127 integration tests passed** (0 skipped, DB/CDC/STREAM enabled and SQL rounding enabled), including fresh real3stream CDC and3fresh SQL/Flink EQUAL executions; **P2 E2E1passed**; **205 offline tests passed** (one pre-existing Starlette deprecation warning). Ruff/format/Mypy, overlay and all6ADRscorechecks exited0. Exact commands, elapsed times and log files: external `wave06/phase5-final-corrected/commands.json` and matching label.log/.exit.

The first integration run (12failed/114passed/1skipped) is retained as failing-before diagnostics, NOT acceptance. Externaldbtpaths and disabled tracking, historical0008fixture alignment and separate real-transport testdatabase corrected environment/fixture problems without weakening source validation or changing migrations/contracts/reducers. Corrected fullsuite passed. Its dbt-generated checkout outputs were preserved externally under `generated-checkout-outputs/`; strict hygiene rerun passed with0findings. Testdatabase/slots are retained only until the explicitly authorized finalMeterproof stack teardown.

Final Maven/security/claims and teardown records are appended below after their executed completion. All gate/owner status fields remain unsigned and unchanged.

## Operational and scientific limits

- Evidence applies only to these declared finite SYNTHETIC cuts; EQUAL is independent computation agreement, not a global business verdict or provider-completeness assertion. Timeouts/unlinked evidence remain explicit unknowns where present.
- STREAMING bounded KafkaSource vectors, actual finite/terminal watermark callbacks, finalized snapshots and completed checkpoint IDs are required together with flushed JDBC effects and actual persisted digest checks. FINISHED/group offsets/timer checkpoints alone are insufficient.
- Ordered-test interval50ms and asynchronous source delays are instrumentation; production bound5s/idleness1s are unchanged. Activity only on real collection. T03 has a deliberate bounded blocking post-JDBC fault barrier; endInput/finish do not wait.
- At-least-once transport/idempotent effects; no end-to-end exactly-once, global accuracy or money-saved guarantee. No cross-version checkpoint migration/unbounded state TTL claim. P5 mutants/catalog/MP-004 remain later work.
- CDC REPLICATION is an elevated local-lab privilege, not table-scoped WAL authorization. Sink role writes only its isolated schema, never Core decisions/reports/pointers; existing Core remains the authoritative publisher.
- Docker allocation7.61GiB, pinned caps and local-only ports; Maven1GiB separately while heavy services stopped. Samples/peaks and teardown notes follow final checks. Dataforge resources are out of scope and untouched.
- Remote GitHub CI was not triggered because no push/merge was authorized; local CI-equivalent commands and actual local live tests supply this packet's evidence.

## Release checklist (owner-only closure)

- [x] All subphases reviewed/accepted with real source/artifact-bound evidence (WAVE-06_REVIEW.md, FIX1-FIX3 re-reviews).
- [x] Negative/failure paths and scientific limitations reviewed (G4_GATE_REVIEW.md known limits).
- [x] Security, cost and scope check accepted by reviewer/owner (USD 0; gitleaks/claims/hygiene evidence).
- [x] G4 owner decision/signature granted (Dat, 2026-12-04).

## Owner block

Decision: PASS

Owner: Dat (Đạt Nguyễn)

Signature: recorded by the advisor (Claude Code) on Dat's explicit instruction "g4 ký, cho merge, chạy CI, cho executor làm như flow cũ" (2026-12-04)

Date: 2026-12-04

Source SHA: 46c93ff (recovery code 7dba908; Java/JAR source tree 5105481e, final JAR d2e05ee6), branch p4/wave-06-p4.1-p4.4

Conditions: none. Signed with the known limits in docs/ops/reviews/G4_GATE_REVIEW.md (finite SYNTHETIC local lab; no exactly-once, unbounded TTL or cross-version recovery claim; local single-writer cut-retirement ledger must be retained; remote CI runs on push; MINOR carry-overs to P5).

RESUME_POINT: complete Phase5 and present READY_FOR_REVIEW; owner/advisor review only, no agent gate signoff.


## Final Phase5 results and teardown

- Corrected clean-stack full integration:127passed/0skipped; P2E2E1passed; offline205passed/one existing Starlette warning. `phase5-final-corrected/{integration,p2-e2e,offline}.log/.exit`, all0.
- Full Ruff/format/Mypy143files, overlay and6ADRscore checks:0. Strict hygiene after relocating generated dbt logs/target outside checkout:0, no findings. No frozen source/model/schema changed.
- Final pinned Maven8tests/package:0 (`wave06/phase5-final-maven.log/.exit`). Designated final artifact remains fault-tested `p44-readable-final-validation/final.jar`, SHA c3460237d23d177378b630804d9f982bc4de7e9fbaeb2b65c1d286560b55978d. Clean-context offline rebuild archive SHA b703856f87ea6a0f73b2a02b42ad7cb3772d02112f0d60acd6660fe6d9991031; exhaustive ZIP comparison found no added/removed/changed entry payloads. Every class/resource matches. Earlier immediate restored build was byte-identical, but clean-context archive-metadata reproducibility is NOT claimed. Both artifacts and `final-jar-check.json` retained externally.
- Pinned Gitleaks full history0/tree0; synthetic api_token control1 detected. Unaccepted extra manifest-directory controls scanned0bytes and are explicitly excluded. No allowlist broadened. `phase5-final-corrected/gitleaks-*`.
- Final claims audit0; same expression detects unqualified synthetic sentence (negative audit1); all7hits reviewed as explicit scoped/negated limitations. `claims-final-review.json`, `claims-audit-summary.json`.
- Resource caps PG512MiB/Kafka1GiB/Connect1280MiB/JM1GiB/TM1640MiB inspected, all OOMKilled=false; Maven1GiB separately. Final sample PG50.3MiB/Kafka436.2MiB/dataforge31.76MiB; earlier live five-service sample about1.4GiB/7.61GiB. Samples are not simultaneous measured peaks. Cgroup earlier lifetime peaks retained in D11 records, no stronger peak claim.
- Owner-authorized Meterproof-only teardown: `docker compose -f infra/compose/compose.yaml --profile full down --volumes --remove-orphans`. Named targets recorded before execution. Final confirmation/logs in `phase5-final-corrected/teardown.*`; source databases, slots, topics and volumes are disposable local lab resources. External evidence/checkpoints/JARs preserved. Unrelated dataforge remains running.
- Orchestration invariants added to `docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md`: single writer, read-only reviewer, two-attempt escalation, state+activity handoff, evidence-based findings/acceptance, bounded polling/retries and owner approval boundaries.

Packet readiness: READY_FOR_REVIEW only; G4 Status remains IN_PROGRESS, owner block blank, release boxes unchecked. No signing/push/merge/provider/key/cloud action performed. USD0.


FIX1 R3 correction: earlier billable_units/hash-corruption mutant is superseded and does NOT prove disabled replay idempotency. New causal stable-effect-key/conditional-boundary control ran both no-crash(EQUAL/1persistedrow) and actualT03crash(duplicateeffects/3valid-hashrows for1businesskey, process1), originalsource restored. See WAVE-06_FIX1_F3_receipt.md and external fix1-f3-control-ab8ef6e9. D15negativeevidence depends on this correctedcontrol and finalFIX1revalidation, not the earliercorruptionrun. FIX1inprogress; no gateapproval/readinessfinal untilF4/finalregressioncomplete.


## WAVE-06 FIX1 final acceptance (supersedes original R1-R4 claims)

Status: IN_PROGRESS -- FIX1 evidence complete; advisor review pending. Original R1-R4 review verdict is addressed by the following executed evidence, not by the earlier suite alone. G4 remains unsigned.

| Item | Failing-before | Local fix commit(s) | Passing-after / evidence |
|---|---|---|---|
| F1 real resume guard | public setup/deploy2fail; deleted-config2fail |638c327 +1d666b0 |10initialunit/liveCDC passed;10focused guard/internal-store tests passed; real deleted-config retained-offset slot-loss drill refused SAMEpublicsetup/deploy and fresh newnamespace recovered. Final integration includes fullP4.1live suite. `fix1-f1-*` |
| F2 terminal recovery | repeatedreceipt1/2 mismatch; no-reusemutantuniqueconstraint1 |a1edb10; maprecordsrepaira6cfc94 |11Java/JDBCtests; livefaultafterDB andafterfile restorefinalizedsameexecution, oneDBreceipt, validfile,EQUAL. Existingconflicts rejected; forcedtemp/atomicrename/equal-file accepted. New0010only;0001-0009 unchanged. `fix1-f2-*` and final suite |
| F3 causal control | oldhelper lacks required transformer; prior corruption evidence invalid |4fc538d |Actualconditional/stableeffectkey disabled, facts/hashes valid; SAMEvariant no-crash EQUAL/oneeffect, T03crashduplicateeffects/onebusinesskey/process1. IndependentDB counts/rows prove cause. Source restoredfinally. `fix1-f3-control-ab8ef6e9/`, finalcausalcontrols |
| F4 sink tenant/vector |2negativefields stillEQUAL |efc881e |17preflighttests0; mismatches CutBlocked before unchangedcomparator. Sinktenant and fullcommittedvector mustmatchdescriptor/completion |

Source/runtime HEAD for finalfullregression:1d666b0. Exact final Java/POM source tree `5105481ee984b53c8a4786044aef9e142036ff102c63f41949ac68953cb4d79a`; testedJAR `d2e05ee64e88af731d9585824a296fb7945fe10d634a71e3ba5b3b8f1c9e7d88`; descriptor `2297a1fb419870e176dc6a3afda868b3cc957b3c110ee95407af7cdc9dafee9a`; manifest `ade633ed1d270a688d7cbcf4aff47a7a238073d26f9c8ac13b1ab7ae988b20cb`; bundle `b3cf91bbd7d3aece26b81620c6feeeeeb093f9aadfca16dacaa838512a5c0e59`. Original P2 formats/bytes/NOT_RUN preserved. Artifact/scripts external `wave06/fix1-final-jar/` and `fix1-final-jar-run.py`; process0. Finalregression `fix1-phase5/commands.json`, all exits0;127integration/0skip1533.55s,1P2E2E104.22s,218offline9.13s/oneexistingwarning,11Java/JDBCtests. FullCI-scopedRuff/format/Mypy148,overlay,6ADRs,hygiene0. Testsource11cases versus original8 includes durableterminal/file regressions.

| Final-JAR scenario | Execution | Job | Comparator |
|---|---|---|---|
|app-first|p44-run-b0ef569b736b|a390e92f667d5a38c9898afa72bcc539|EQUAL|
|provider-first|p44-run-f1981eb7f529|a18c2bb07c3553e1c38b28f3dda3ac40|EQUAL|
|after-db|p44-run-357015b5687b|b3b61281e9a130ede572ee82292ebbdd|EQUAL|
|after-file|p44-run-0f3d914999f6|bd506fde648f4c19851fac0be53618bd|EQUAL|
|T03|p44-run-8fddcaae5f2d|367c6d2f373890e758b1bc04f305b90a|EQUAL|
|T10-1|p44-run-260f2d0b7931|2235f92cab9b920a54696e87ee2588d0|EQUAL|
|T10-2|p44-run-cd2bfd4fa7a4|fe79af838697dcbb7b6d11fb1e7d5806|EQUAL|
|T10-3|p44-run-7f025746488b|35dc956923905b44f896426ef550bada|EQUAL|
|T01|p44-run-28b697da1a70|f7ccb93b9925b00c5b27fba9b4e7cb30|EQUAL|

FinalF2faultmarkers and restored-finalized records prove the terminal checkpoints were restored, not just input replay. Exactlyone resolvedDBterminalreceipt perexecution; matching completedcheckpoint and existingcompletionrecord. ActualT03usesC0/excludedE/durableCOMMIT/SIGKILL/rereadaudit; same-source keys/count/facts/digest agree with faultfree/terminal/repeats. F3 healthybranch0 and crashbranch1 with internallyvalid hashes independentlyshow duplicatebusiness effects; earlier billable_units/hashcorruption controls are explicitly NOT accepted. F1config404 doesnotmeanfresh: internalcompactedoffsetstore scanned to capturedendpoints/tombstones, partial/unknown/error failclosed. Explicitfreshcut requires verifiedempty namespace/newidentity, retiredcut invalidated. No automaticlostslotreplacement.

Deviations: F2maprefreshblocked by pendingF3test but shell erroneously committed; map repaired in explicitrecords-onlycommit without historyrewrite. F1needed followupcommit after read-onlyreview identified distinct404hole. Both documented; later commitcommands gate map exit explicitly. FirstF2actualattempt found IntNode/LongNode comparison defect, correctedcanonicalfieldequality; secondactualattemptgreen. Initialruntimefixturestartupfailures are notfaultacceptance. An offline testoverlapped active mutation and failed, discarded; restored-source218offlinepassed. No open codefinding is hidden by those diagnostics.

Final Maven rebuilds may differ only in ZIPmetadata; exhaustiveentrycomparison verifies identical class/resourcepayloads. Designatedfinalartifact is the fault-tested archivedJAR above; no archive-byte reproducibility or cross-version recovery guarantee. FiniteSYNTHETICscope only, no global/provider completeness, savings or end-to-end exactly-once assertion. No Corepublishercall or sharedreducer. RemoteCI nottriggered because no push.

Resource proof `fix1-phase5/resource-summary.json`:198bounded samples, maximum sampled aggregate2.2323GiB including dataforge vs7.61GiB allocation; samples not continuouspeaks. All5MeterproofOOMfalse, declaredcaps unchanged; Maven1GiB separately. Authorizedfinalteardown0 removed5projectcontainers/2volumes/network; projectlabelqueriesempty, dataforgehealthy/untouched, external evidence retained. USD0/no hostJDK/key/provider/cloud/paidcall/push/merge/signoff.

Security/claims scans completed; final results and report closeout are recorded below. OwnerstatusIN_PROGRESS, ownerblockblank/releaseboxesunchecked remainunchanged. NextadvisorreviewsFIX1; owneralonedecidesG4.


## WAVE-06 FIX1 closeout -- READY_FOR_REVIEW (2026-12-04)

F1-F4 and final regression are complete for advisor review. This supersedes earlier executor readiness and historical STOP entries; the advisor's original CHANGES_REQUESTED verdict is not itself changed by the executor.

- Code HEAD: `1d666b0`; F1 `638c327` + `1d666b0`, F2 `a1edb10` (map repair `a6cfc94`), F3 `4fc538d`, F4 `efc881e`. Per-item failing-before and passing-after evidence is in the FIX1 receipts and packet table.
- Final artifact: external `wave06/fix1-final-jar/final.jar`, SHA256 `d2e05ee64e88af731d9585824a296fb7945fe10d634a71e3ba5b3b8f1c9e7d88`; Java/POM tree `5105481ee984b53c8a4786044aef9e142036ff102c63f41949ac68953cb4d79a`. Final Phase 5 Maven rebuild has the same archive SHA and all entry payloads match (`fix1-phase5/artifact-check.json`). Earlier metadata-only rebuild differences remain disclosed, not generalized into a reproducibility guarantee.
- Final JAR: T04 both orders, T03 recovery, T01, three fresh T10 runs, and both terminal crash boundaries produced EQUAL with checkpoint/receipt binding. The corrected causal control passed without a crash and detected duplicate effects with the crash; the historical corruption mutant is excluded.
- Clean-stack regression: 127 integration tests (zero skipped), 1 P2 E2E, 218 offline, 11 Java/JDBC tests. CI-scoped Ruff/format/Mypy (148 files), overlay, six ADR checks and strict hygiene exited 0. Exact commands/exits: external `wave06/fix1-phase5/commands.json`.
- Pinned Gitleaks history and tree exited 0; synthetic negative exited 1 and scanned 80 bytes with one detection. Logs: `fix1-phase5/gitleaks-{history,tree,negative}.*`. No allowlist expansion. Claims audit and its negative are recorded in `fix1-phase5/claims-audit.json` (all matches reviewed as explicit limitations).
- Resource evidence: 198 bounded samples; highest sampled total including dataforge was 2.2323 GiB against 7.61 GiB. These are samples, not continuous peaks. All five project OOM flags were false. Authorized project teardown exited 0; project container/volume label queries are empty, dataforge remains healthy, external evidence retained.

G4 status remains IN_PROGRESS, owner signature blank, release boxes unchecked. USD 0; no host JDK, provider/key/cloud/paid calls, push, merge or signoff. Remaining limits: finite SYNTHETIC scope, unbounded TTL and cross-version recovery unproven; remote CI was not triggered. Orchestration invariants are in `docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md`.

RESUME_POINT: advisor reviews WAVE-06 FIX1 using `docs/ops/reviews/WAVE-06_REVIEW.md`, the four FIX1 receipts and unsigned G4 packet. Owner alone decides/signs G4. No next milestone execution is authorized by this closeout.


## WAVE-06 FIX1 requested Phase 5 repeat (2026-12-04)

Result: READY_FOR_REVIEW -- evidence only; advisor review and owner gate decision remain pending.

Unchanged source at `c2add44` was tested again from an empty project stack at the owner's explicit request. External evidence: `wave06/fix1-phase5-repeat-20261204-a/commands.json` with exact commands, process exits and durations. All stages exited 0: four Compose profiles, migration to 0010, 127 integration tests (zero skipped), 1 P2 E2E, 218 offline, 11 Java/JDBC tests, CI-scoped Ruff/format/Mypy, overlay, six ADR checks and strict hygiene. Pinned Maven container only; final Java/POM source hashes match the frozen final-JAR source, and every rebuilt JAR entry matches the designated fault-tested artifact (`artifact-check.json`). Any ZIP metadata difference is not a payload difference or an archive reproducibility guarantee.

| FIX1 item | Failing-before | Commit(s) | Passing-after / evidence |
|---|---|---|---|
| F1 real resume guard | Public resume and deleted-config controls failed | `638c327`, `1d666b0` | Live same-entry-point refusal and explicit fresh-cut recovery; `fix1-f1-*`; repeat integration includes P4.1 CDC |
| F2 recoverable terminal commit | Repeated receipt mismatch; no-reuse mutant fails | `a1edb10` (map repair `a6cfc94`) | Canonical numeric equality; after-DB/after-file finalized restore, one receipt/file, EQUAL; `fix1-f2-terminal-recovery2.*`, `fix1-final-jar/positive-results.json` |
| F3 causal replay control | Prior corruption control invalid | `4fc538d` | Same disabled boundary: no-crash EQUAL, crash duplicate valid-hash effects detected; final control evidence in `fix1-final-jar/` |
| F4 tenant/vector binding | Both mismatches incorrectly returned EQUAL | `efc881e` | Both block before comparison; final offline regression green |

Prior final-JAR T01/T03/T04 both orders/T10 and F2/F3 evidence remains bound to unchanged source; this repeat does not replace those fault runs. Pinned Gitleaks history/tree exited 0 and the synthetic control exited 1 (`security-commands.json`); no allowlist changes. Final claims audit and negative are in `claims-audit.json`. Resource sampler: 102 bounded samples, highest sampled aggregate 2.0029 GiB including unrelated containers versus 7.61 GiB; these are not continuous peaks. Project caps were unchanged and all OOM flags false. Authorized project-only teardown exited 0; zero project containers/volumes, same dataforge container healthy/untouched; external evidence retained.

G4 status remains IN_PROGRESS, owner signature blank and release boxes unchecked. USD 0; no host JDK, key/provider/cloud calls, push, merge or signoff. RESUME_POINT: advisor reviews WAVE-06 FIX1; owner alone decides/signs G4.

Repeat stream binding: descriptor `30711125228b17cc57b6c689ebf2c73734e92d68a09658babc8c535a58a6a04e`; manifest `3b9a5df2649516d4fefc7ad1a6b1a39d50f4112655bab78dbec16941a188fe4c`; bundle `7d576eb930ccac293e887993ac50220d7c35e3bd1ba1aa9bc9eb17ce31cf1be5`. Three EQUAL executions: `p44-run-599a8643e67c`, `p44-run-89a71a38a263`, `p44-run-fc3fcb7e244b`. Job/checkpoint/completion records are retained under `wave06/p44-1946bc24a5/`; machine-readable binding is `fix1-phase5-repeat-20261204-a/stream-binding.json`. Final repeat Maven archive SHA256 `820880f99a7cad423f5db38fbc6929230da27382e3cf9fe32745c595991a6c16`; designated fault-tested archive SHA256 `d2e05ee64e88af731d9585824a296fb7945fe10d634a71e3ba5b3b8f1c9e7d88`; all entry payloads match.


## WAVE-06 FIX2

Result: READY_FOR_REVIEW -- executor evidence complete; advisor review pending, G4 unsigned.

Residual R1: fresh CDC recovery now durably retires the old cut and descriptor before destructive recovery side effects. An external SQLite ledger records immutable retirement identities, a pending/ready recovery generation and explicit bindings for newly sealed descriptors. Public setup/deploy and comparison preflight consult the same ledger and refuse retired or unbound generations. `old_cut_invalidated` is read from the completed recorded generation. Historical artifacts are preserved. No Java, JAR, F2/F3/F4 binding logic, source schema or migration 0001-0010 was changed. No Maven was run.

| Item | Failing-before | Commit | Passing-after | Evidence |
|---|---|---|---|---|
| G1: durable cut retirement | Two DID NOT RAISE failures: old descriptor still EQUAL and old descriptor SHA accepted as new cut | `2266d46` | 29 focused tests; preflight, shared resume and deploy-only bypass mutants each fail with exit 1; live scratch old-binding refusal and new-binding acceptance; retirement remains enforced after Docker teardown | `fix2-before.*`, `fix2-targeted-commands.json`, `fix2-regression/cdc/fix2-retirement-live.json`, `retirement-after-teardown.json` |

Commands and process exits are in `wave06/fix2-regression/commands.json`. Clean-stack full integration: 127 passed, zero skipped, including the complete P4.1 live CDC suite and its same-public-path slot-loss/retirement drill. P2 E2E: 1 passed. Offline: 223 passed. CI-scoped Ruff, format, Mypy, overlay, six ADR checks and strict hygiene all exited 0. Targeted static checks and diagnostic-fixture corrections preceded live acceptance; no runtime bug attempt was hidden or retried. The initial P2 E2E invocation refused uncommitted helper source before business execution; it was preserved as `p2-e2e-uncommitted-precondition.*`. After validated source commit `2266d46`, the committed-source E2E rerun passed without altering its guard.

All nine saved accepted final-JAR scenarios were re-evaluated through the updated preflight, both before and after teardown: EQUAL in every case, none retired. Evidence: `fix2-saved-preflight.json` and the post-teardown log. The designated JAR SHA-256 remains `d2e05ee64e88af731d9585824a296fb7945fe10d634a71e3ba5b3b8f1c9e7d88`; Java/POM source tree remains `5105481ee984b53c8a4786044aef9e142036ff102c63f41949ac68953cb4d79a`. Accepted F2/F3/F4 and fault-run evidence is unchanged, not claimed as newly executed.

Pinned Gitleaks history/tree exited 0, synthetic negative exited 1. Final claims audit and its negative are recorded in the regression evidence. No allowlist expansion. Resource sampler: 199 bounded samples; highest sampled aggregate 1.9707 GiB including unrelated containers against 7.61 GiB. These are not continuous peaks. All five project OOM flags were false. Authorized project-only teardown exited 0; no project containers/volumes remain, and the same dataforge container is healthy and untouched. External evidence and retirement ledger are retained.

Limits: local single-writer SYNTHETIC lab only. Preserve the ledger with evidence; it is not a distributed fence or protection against an owner replacing control state. A pending recovery refuses reuse and requires evidence-based operator recovery. The scratch descriptor is transport-diagnostic, not business-comparison proof. USD 0; no host JDK, Maven, key/provider/cloud calls, push, merge or signoff. G4 status remains IN_PROGRESS, owner block blank and release boxes unchecked.

RESUME_POINT: advisor reviews WAVE-06 FIX2 and the unsigned G4 packet. Owner alone decides/signs G4.

FIX2 fresh integration cut: descriptor `9a1a0a64faf29fef2ca0a5d725355720e6c2abec571f0ead680a4b20252783ec`, source manifest `4dd85ea8c7673d1a4eeef8ae8f05c20580a34006d1e0732d4079485a61579c28`, bundle `dfa33283c65365fb7c95720bd50de4064b401617f214a5f9539ab18de507dbb6`. Three EQUAL execution IDs: `p44-run-5e9be0749260`, `p44-run-642a71597ce3`, `p44-run-f59c891af04f`. Exact job IDs, digests and source directory are in `fix2-regression/stream-binding.json`. Runtime source hashes are in `fix2-source-hashes.json`; code commit `2266d46` contains those exact implementation bytes. Integration completed in 1093.40s, committed-source E2E in 67.12s, offline in 8.93s. Mypy checked 151 files.


## WAVE-06 FIX3 H1 -- READY_FOR_REVIEW (2026-12-04)

Current code `7dba90840a9126118ba2683b0d68fe8dc3188c37`; scope H1 only. Explicit bootstrap/path identity/declared legacy eligibility replace read-created storage and blanket no-history admission. Twelve public loss/empty/other-path cases failed before, pass after, and fail under the inherited fail-open registry mutant. 43 focused / 237 offline tests, 127 live integration (zero skipped, including P4.1 retirement drill and three same-cut stream executions), 1 committed-source P2 E2E; CI static/overlay/ADR/hygiene and pinned Gitleaks controls green. Nine saved final-JAR scenarios remain EQUAL through updated preflight before/after teardown. Java/JAR/F2-F4/migrations unchanged; no Maven/host JDK.

Receipt and full evidence crosswalk: `docs/gates/G4/WAVE-06_FIX3_receipt.md`. External commands/hashes/cuts: `wave06/fix3-commands.json`, `fix3-source-hashes.json`, `fix3-regression/commands.json`, `stream-binding.json`, `retirement-after-teardown.json`. FIX2 history preserved. 101 bounded resource samples, sampled aggregate maximum 2.2919 GiB including unrelated containers (not a continuous peak); project OOM flags false. Project-only teardown complete, dataforge unchanged, external evidence retained. USD 0; no provider/key/cloud/push/merge/signoff. G4 IN_PROGRESS, owner blank/release boxes unchecked. All earlier FIX3-pending or historical readiness entries are superseded only for this executor evidence; advisor verdict/signoff is not inferred.

RESUME_POINT: advisor review WAVE-06 FIX3; owner alone decides G4. No next milestone work authorized.
