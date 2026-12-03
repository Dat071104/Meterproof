# G4 real CDC/Flink candidate evidence packet

Status: IN_PROGRESS

Unsigned draft. This packet is evidence for owner/advisor review, not gate approval. All release boxes remain unchecked. Source/runtime code commit: `caaeb94b34360e95576de5ab9533cd66575e5e29`. P4.3 checkpoint: `38ccc1c`. Phase5 documentation/test-harness closeout commit follows final checks.

## Declared scope and artifact binding

Finite SYNTHETIC local PostgreSQL18.7 -> real Debezium3.7.1 -> Kafka4.3.2 -> independent Flink2.2.1-java17/connector5.0.0-2.2 -> isolated JDBC candidates, compared with unchanged SQL/dbt using the same sealed source population. No Core publication call, no cloud/provider/paid call or real charge/savings claim. USD0. Atlas/Lite and P5 verifier/MP-004 stay deferred, not removed.

| Binding | SHA256 / evidence |
|---|---|
| Final Java/POM source tree | `720215bb9ec90f78ee97a02628026e0ab7c965d62df2c56923811449eacd90fc` |
| Final JAR | `c3460237d23d177378b630804d9f982bc4de7e9fbaeb2b65c1d286560b55978d` |
| Same-cut input descriptor | `1ba8ac3abe678f5fae41427442ccfa23c7cad59b2604d856cd462bd3264ad1d3` |
| Source manifest | `5b4e1c618fca075d798cce876a1244a1423107f75f4a36363eeeab5f3d601168` |
| Sealed bundle | `3de9d15aff227f3ca2ab2c89dfaaf3dc0e67fcf0caf4e20dcf741d685a7c531f` |
| File-by-file source lineage | external `wave06/p44-readable-final-validation/source-hashes.json` |
| Canonical restored rebuild | same tested JAR bytes, `rebuild-comparison.json` |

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

- [ ] All subphases reviewed/accepted with real source/artifact-bound evidence.
- [ ] Negative/failure paths and scientific limitations reviewed.
- [ ] Security, cost and scope check accepted by reviewer/owner.
- [ ] G4 owner decision/signature granted.

## Owner block -- leave blank

Decision:

Owner:

Signature:

Date:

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
