# WAVE-07B: P5.4 MP-004, then P5.3 final T01–T12 and the unsigned G5 packet

Dispatch 2 of 2 for P5. Written by the advisor, 2026-12-04. This is Rev 2. It folds in the read-only co-advisor
critique `D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-07B_ORDER_CRITIQUE.md` (GPT-6.1 Sol xhigh on
Rev 1): 4 MUST-FIX and 5 SHOULD, all accepted as R1-R9 inside the order. R1 is an explicit, narrow freeze exception.

**Basis.** This order follows WAVE-07A as accepted in `docs/ops/reviews/WAVE-07A_REVIEW.md` (branch
`p5/wave-07-p5` @ `ca68f2d`). It applies the earlier co-advisor critique
`D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-07_ORDER_CRITIQUE.md`, specifically:

| Ref | Topic |
|---|---|
| [C6] | MP-004 |
| [C11] | T-matrix routes |
| [C14] | Freeze and evidence binding |
| [C15] | Metrics |

APPROVED: Dat authorized WAVE-07B, including the R1 freeze exception, on 2026-12-04. Launching this order approves
decisions E1–E12 and R1–R9 below.

**Executor.** Gemini 4 Hydrogen, effort high. The executor is the only writer.

```text
@start-here Execute METERPROOF WAVE-07B (P5.4 then P5.3 + G5 packet) exactly as written below.

ROLES
- You are the executor and the only writer.
- Claude Code is the advisor. Dat (owner) signs gates.

AUTONOMY
- Autonomous mode is confirmed for the ALLOWED WRITES below.
- Work through all phases until the final STOP or a STOP condition. Do not ask for confirmation between phases.
- Never block on your self-reported model name.
- Do not end your turn at a checkpoint.
- Wait for long-running commands to finish.
- Never start a second copy of a runner that is already running.

REPO / BRANCH
- Repo root: D:\DATA_ENGINEER\METERPROOF\Meterproof.
- Branch: p5/wave-07-p5. Continue on it; create no new branch or worktree.

START STATE (anything else -> STOP and report)
- HEAD is ca68f2d (WAVE-07A accepted).
- Uncommitted: exactly this order file.
- No meterproof containers or volumes exist.
- Docker is reachable. If it is not, start Docker Desktop and wait up to 5 minutes; still unreachable -> STOP.
- Never stop or change unrelated containers (dataforge-*).
- Retain the P4 lab ledger, all of wave06\, and all of wave07\. Never delete, overwrite or re-bootstrap them.

ENVIRONMENT
- Same as WAVE-07A: the UV_CACHE_DIR, UV_PROJECT_ENVIRONMENT, MYPY_CACHE_DIR and PYTHONDONTWRITEBYTECODE settings.
- Java and Flink: Docker Maven pinned by digest, offline, 1 GiB cap, with heavy services stopped.
  Flink 2.2.1-java17 images only. NEVER the host JDK.
- Run artifacts go under D:\DATA_ENGINEER\METERPROOF\.meterproof\wave07b\ (outside the repo).
- Never read openrouter.env or any key file.

SKILLS
- Tier 0: as in WAVE-07A.
- Tier 1: build-team; meterproof-differential-replay; meterproof-failure-drills; meterproof-evidence (P5.4).
- Tier 3, read:
  - docs/milestones/core/P5.md
  - docs/experiments/EXPERIMENT_AND_FAULT_MATRIX.md (T01–T12, MP-004, metrics)
  - DOMAIN_SPEC_v1.md:75-91,102
  - P5_SEMANTICS_NOTE.md
  - docs/gates/G5/P5.1_receipt.md and P5.2_receipt.md
  - WAVE-07A_REVIEW.md
  - core/publication/** (coverage.py, publisher CAS)
  - tests/integration/test_p3_publication.py
  - tests/integration/conftest.py (auth)
  - tools/meterproof/p5_*.py
  - tests/integration/stub_openrouter.py
  - docs/gates/G4/P4.4_receipt.md
  - docs/gates/G3/*

FROZEN (any change needed -> STOP)
- Everything frozen in WAVE-07A.
- The accepted WAVE-07A semantics:
  - P5_SEMANTICS_NOTE rules, the D5 truth table, Amendment 2 inclusion, Amendment 3 provider-scope shape;
  - the manual reference and its derivation;
  - verifier_diff.v1;
  - the finalize_p5_execution admission rules and the FIX1 error boundary.
- The healthy JAR aec260b5fcc216af54177fd0a1f3d23f1bd316f433d35d1fd45121c4cced6117 and the accepted G4 JAR d2e05ee6...
- Behavior corrections in pipelines/dbt/**, independent_oracle/** or pipelines/flink_java/** are allowed ONLY when a
  WAVE-07B test exposes a defect against the written semantics. Rules for such a correction:
  - write it failing-first, one commit per implementation;
  - record it in the receipt as a finding with an RCA;
  - if Java changes: build a new healthy JAR, rerun the latest-JAR suite (T01/T03/T04 in both orders, T10, both
    terminal boundaries) against it, and never relabel old runs;
  - if a correction would change a frozen semantic -> STOP.

ALLOWED WRITES
- This order file, unchanged.
- New runners and harness code: tools/meterproof/p5_mp004*.py, tools/meterproof/p5_tmatrix*.py, and narrowly
  scoped p5_* helpers.
- tests/fault/**, tests/integration/test_p5_*.py, tests/e2e/test_p5_mp004*.py.
- Incident fixtures under tests/fixtures/p5_mp004/ (SYNTHETIC only).
- docs/gates/G5/**:
  - P5.3/P5.4 receipts;
  - T01..T12 receipts;
  - RUN_MATRIX.md;
  - the MP-004 capsule (redacted, small; large artifacts stay external);
  - G5_GATE_RECEIPT.md as an UNSIGNED draft.
- P5.md, PROJECT_STATUS.md, milestones.json (P5 stays IN_PROGRESS).
- DEC/RISK entries.
- Project-owned _agent_ops records.
- .github/workflows/meterproof-ci.yml, for offline collection of new unit tests only.
- Failing-first corrections under the FROZEN exception above.
- Anything else needs an advisor amendment (STOP and ask).

DECISIONS (pre-approved; implement them, do not re-decide; a real conflict -> STOP)

E1 Scope and cost.
   - Covers P5.4 and P5.3 plus the unsigned G5 packet. No Lite, Atlas or UI work.
   - Local Docker only. Origins SYNTHETIC or SANDBOX. Loopback stub provider only.
   - No provider, cloud or paid calls. USD 0.
   - Resources as in WAVE-07A D2: serial runs, parallelism 1.

E2 MP-004 incident design [C6]. Build one scripted, reproducible incident runner on the real stack:
   Postgres outbox, Debezium, Kafka, Flink, dbt SQL, the oracle and P5 admission/publication. It has two
   separately declared manifests/scopes.
   (a) COVERED BILLED scope.
       - Provider attempt A is independently confirmed billed: an explicit SYNTHETIC provider record through the
         PROVIDER receipt path. The stub's generation header is not evidence.
       - A's application response is deterministically dropped.
       - Retry B succeeds and carries a distinct provider_attempt_id under the same logical request.
       - Spend counts A and B. The customer is charged for at most one logical request under the pinned policy.
       - Include a duplicate delivery (raw duplicate retained, one effect) and late provider metadata.
       - Give the scope complete invoice coverage and balanced amounts, so that a healthy run can be VERIFIED.
         Do not reuse F1's invoice-mismatch verdict as a VERIFIED baseline.
   (b) GENUINE TIMEOUT scope.
       - An UNKNOWN_PROVIDER_OUTCOME with no attributable generation.
       - It stays UNDETERMINED and unpublished throughout, with no fake spend.
       - Coverage checks manifest-wide unknown/unlinked arrays, so keep this scope in its own manifest. Prove it never
         blocks or contaminates scope (a).
   Sequence for scope (a):
   1. Publish healthy baseline V0 (EQUAL, VERIFIED). Capture the CAS fence.
   2. Admit the late correction into a NEW sealed cut.
   3. Run a single-path pricing/dedup mutant through real SQL. The mutant lives in a temp copy outside the repo
      (WAVE-07A D6 adapter rules). Run Flink, the oracle and P5 admission.
   4. Prove: DIFFERENT with exact keys and the D7 slice; UNDETERMINED or blocked; V0 and the pointer unchanged.
   5. Restore the healthy rule. Publish the corrected V1 under the captured CAS fence. A stale-fence attempt must
      be refused.
   6. Read V0 by version and prove its bytes are unchanged.
   Trace: claim -> receipt -> manifest -> row-level diff -> new report version.

E3 Redacted capsule.
   - Location: docs/gates/G5/MP-004/.
   - Contents:
     - README with the replay command;
     - manifest and descriptor hashes;
     - the business facts and digests of V0, the mutant decision and V1;
     - the diff JSON with the failure slice;
     - the trace table.
   - Must not contain secrets, real prompts, personal data or raw tokens.
   - Large raw artifacts stay under wave07b\, referenced by SHA-256.

E4 Clean-environment reproduction.
   - After the first run, tear down the project. Run the incident again from a clean stack using the scripted entry
     point.
   - Canonical business facts and digests must match.
   - Snapshots, LSNs, Kafka topic IDs, manifests, report IDs and timestamps may differ; record them separately.
   - This is the EXECUTOR replay. The reviewer replay in P5.md:30 stays a separate, pending human/co-advisor action.

E5 Runnable T-matrix selectors [C11].
   - Before the final P5.3 run, commit one runnable selector per row. Each selector records its exact flags, the
     expected test count and its no-skip conditions.
   - Port any fault orchestration that was formerly external.
   - A receipt never substitutes for an absent harness.
   Row routes (from the critique table):
   T01 Live redelivery: raw duplicates retained, one persisted effect. Port the final G4 T01 orchestration
       (not worker-only dedup).
   T02 New three-way same-cut runner: two generations and costs, one logical charge.
   T03 p4_compare_lab.run_one(crash=True): real kill after sink commit and before the covering checkpoint, then
       recovery. Plus a causal disabled-idempotency crash/no-crash control.
   T04 Both real event orders, with finite within-5s and beyond-5s watermark evidence.
   T05 test_p3_publication: immutable V0, late-correction V1, old-version read, and the negative admission control.
   T06 Real SQL price mutant vs the independent oracle: exact key and slice, actual publisher denial, pointer
       unchanged.
   T07 Mutant-JAR state divergence vs batch: completed proof, exact key, slice and RCA. A build rejection is not a
       PASS.
   T08 Provider fixture plus oracle for an unknown timeout and a known missing segment:
       - keep the known subtotal;
       - distinguish UNDETERMINED from INCOMPLETE;
       - deny publication.
   T09 Two DB connections in a real blocking race, with commit and abort outcomes:
       - stale CAS is denied;
       - no orphan report;
       - no old version removed.
   T10 At least 3 fresh batch AND at least 3 fresh stream executions on the same sealed input:
       - canonical digest equality;
       - fresh execution IDs;
       - same-stack replay recorded separately from fresh-stack reproducibility.
   T11 Isolated comparator and oracle mutants:
       - the meta-suite fails on the intended assertion and passes after restore;
       - assert that the actual mutant module was loaded.
   T12 Real API auth configuration with synthetic ephemeral tokens. Cases:
       - valid own-tenant access;
       - foreign token -> 404;
       - body spoof -> 403;
       - missing or invalid token -> 401;
       - zero forbidden DB writes;
       - a causal auth-guard negative control.
       This proves application isolation, not DB row-level security.

E6 Freeze before the final run [C14].
   - After Phase 2, freeze all executable code, fixtures, patches and the healthy JAR in one commit: the "freeze
     commit".
   - Every final T01–T12 execution and the final MP-004 run bind to that commit plus file and artifact hashes.
   - Documentation-only commits after the freeze do not invalidate the evidence.
   - Any executable change after the freeze invalidates only the affected rows, which must be rerun. Record this.

E7 Reuse rule.
   - WAVE-07A evidence (for example the T04/T03/T10/T01 latest-JAR suite, or the T06/T07/T11 mutation population)
     may count for a T row ONLY if every executable input it bound is byte-identical at the freeze commit. Prove it
     with hashes.
   - Otherwise, rerun the row.
   - Each T receipt states either "fresh at freeze" or "reused, binding proof: ...".

E8 T receipts. One receipt per row, at docs/gates/G5/T01..T12_receipt.md. Each receipt records:
   - command, seed, freeze SHA and artifact hashes;
   - input, expected and observed values;
   - the negative control;
   - the test tier (DB, CDC, Flink, security);
   - skips: zero, or each disclosed with a reason;
   - limitations.
   Also write RUN_MATRIX.md: rows x {tier, selector, test count, exit, duration, binding, fresh/reused}.
   A bug found during the run is fixed under the FROZEN exception, with an RCA in the receipt.

E9 Metrics [C15], for the executed population only.
   - Per-mutant kill/survive/equivalent/invalid status and population counts.
   - False-VERIFIED as numerator/denominator.
   - Unsafe publications blocked.
   - Timeout abstention (T08 and MP-004 scope b).
   - Exact-key localization.
   - Replay repeatability (T10).
   - Measured recovery duration (T03).
   - Ingestion lag and diff/query timing: sample counts, with p50/p95 only when the sample supports them.
   - Sampled resource footprint.
   - External cost USD 0.
   Anything not measured is labelled NOT_MEASURED with a reason. No invented B0/B1/B2 baselines.

E10 G5 packet (unsigned).
   - Draft docs/gates/G5/G5_GATE_RECEIPT.md with status PENDING_OWNER_SIGNOFF.
   - Crosswalk every P5.1–P5.4 Build/Artifacts/Verification/Receipt item and every release item to command, hash,
     tier, expected, observed, negative and limits.
   - Record the executor clean replay separately from the pending reviewer replay.
   - Leave the human review, G5 PASS and owner signature pending.
   - Never mark PASS.

E11 Independence and claims.
   - WAVE-07A D10 stays in force.
   - No exactly-once, provider-completeness, global-accuracy or money-saved claims.
   - Claims audit with its negative control.

E12 Carry-overs.
   - Do not split p4_cdc.py. Do not reflow Java lines.
   - Leave the oracle's legacy unpinned profile as it is.
   - Record each of these as RISK/MINOR in the G5 packet.

REV 2 (co-advisor critique folded in; R1-R9 take precedence over any conflicting text above)

R1 (E0, freeze exception).
   - Launching this revised order explicitly authorizes ONE failing-first correction in
     core/publication/verification.py.
   - It is limited to P5 business-verdict classification:
     - a specifically evidenced, known mandatory missing or pending segment produces INCOMPLETE;
     - a genuine unattributable timeout without such a known gap remains UNDETERMINED.
   - Preserve every guard: EQUAL/VERIFIED eligibility, coverage, proof, the error boundary, digests, immutability
     and CAS.
   - Leave the legacy finalizer unchanged.
   - T08 must:
     - use real persisted coverage evidence that names the missing segment;
     - retain the known subtotal;
     - assert the persisted verdict;
     - invoke publish and prove denial, an unchanged pointer and unchanged history.
   - Do not invent missing receipt IDs: the freezer rejects nonexistent declared receipts.
   - Exercise the incomplete-source case at DB/fixture tier. Do not claim a completed live Flink proof for it.
   - Rerun the affected P5 admission and wrapper controls. Never relabel historical verdicts.
   - This is an explicit freeze amendment. It grants no permission for general admission changes.

R2 (ALLOWED WRITES additions).
   - Allow tests/unit/test_p5_*.py for offline runner, selector and checkpoint controls.
   - Allow new P5-only patch/specification files under tests/mutation/, for externally materialized incident and
     causal controls.
   - Allow the narrowly scoped P5 finalizer correction authorized by R1.
   - Keep unchanged: existing mutation catalog entries, accepted manual answers and historical evidence.
   - Existing tools/meterproof/p5_*.py may receive artifact-root, DSN and JAR parameterization only, and only as
     needed for E1-E7. Preserve business and proof semantics.

R3 (replaces E5 T03, and adds an adapter rule).
   - T03 uses tools.meterproof.p5_execute.run_one(crash=True, jar_path=<explicit healthy JAR>) through the
     committed P5 adapter.
   - Redirect all P5 preparation, execution, test-copy, regression and checkpoint outputs to a fresh wave07b
     namespace. wave06 and wave07 are read-only inputs.
   - Causal control:
     - port the conditional-upsert/stable-effect-key transformer into an external Java copy;
     - build a distinct mutant JAR;
     - test that SAME variant without a crash, and with the distinguished-E crash.
   - Require:
     - valid fact hashes;
     - one effect without the crash;
     - repeated effects for one business key after recovery;
     - independent DB counts.
     An arbitrary nonzero exit is INVALID.
   - Never invoke p4_sink_mutant_lab.main against canonical source, and never run the P4 lab runners with their
     hardcoded wave06 roots.
   - T10 explicitly performs three fresh SQL replays (replay_bundle executed three times, with distinct batch
     execution IDs) as well as three fresh streams. A cached batch.json is not three batch executions.

R4 (added to E6, with its Git/STOP exceptions).
   - Preserve a documented, offline replay procedure: a clean, external, detached checkout at each bundle's
     original sql_git_sha, with the pinned runtime/lock and an explicitly bound JAR.
   - This narrowly scoped local reproduction checkout is authorized. It must not move the execution branch and must
     not use network fetches.
   - Route all new artifacts to wave07b.
   - Do not rewrite manifests, forge HEAD, weaken load_verified_snapshot, or use the mutation adapter for a healthy
     replay.
   - Documentation-only commits keep evidence valid, but they do not make old bundles executable at the new HEAD.
   - Include this procedure in the capsule, for the pending reviewer clean replay.

R5 (replaces E2 steps 1-6).
   1. Begin the baseline execution at fence 0, finalize through the public P5 wrapper, and publish V0.
   2. Persist V0's canonical read_report bytes and pointer version 1.
   3. Append the correction as new immutable evidence. Seal a new child bundle that admits it, retaining V0's
      bundle.
   4. Before the corrected-cut computation, begin two distinct executions that capture fence 1: the mutant trial
      and the healthy V1 trial.
   5. The mutant must reach DIFFERENT with exact keys and slice, plus an actual publish denial, leaving V0, the
      pointer and history unchanged.
   6. Restore healthy SQL. Independently compute and finalize the healthy trial, then publish V1 using its stored
      fence 1.
   7. Republish that same, otherwise eligible, completed execution. It must:
      - raise StalePublication;
      - roll back the attempted report insert;
      - leave the pointer and history unchanged.
   8. Read V0 by its original version ID and compare the bytes exactly.
   Never pass a caller-invented fence, and never reuse V0's consumed fence.

R6 (replaces E7 and qualifies E6).
   - Every reused artifact keeps its original record:
     - original tested SHA;
     - executable-file, JAR and patch hashes;
     - source-cut bindings;
     - original result.
   - Add a separate compatibility proof against the current freeze. Never replace the historical SHA with the
     freeze SHA.
   - Inventory dependencies per claimed assertion (engine result, transport proof, admission/refusal, security
     control).
   - Reuse only sub-evidence that is byte-identical, fully bound, and has the same assertion and environment
     contract. Rerun affected assertions and missing controls.
   - A new selector is not retroactive proof that its new assertions previously ran.
   - In each row, record reused and fresh components separately.
   - Run the final integrated selector to check the assembled bindings.
   - After any executable correction, record the successor freeze and the affected dependencies. Preserve prior
     freezes and their evidence.

R7 (checkpoints; replaces the AUTONOMY checkpoint and long-command lines; added to E1).
   - Continue autonomously across checkpoints while the session permits. The wave may span multiple sessions.
   - Persist a checkpoint after each incident stage, T row, mutant build and regression group, and before the
     session's final 15 minutes.
   - Save the following under wave07b and in the execution report:
     - phase or row;
     - tested SHA or freeze SHA;
     - hashes;
     - commands, exit codes and logs;
     - active runner PID and command;
     - namespace, ledger, connector and slot;
     - resource ownership;
     - remaining assertions;
     - exact RESUME_POINT.
   - Start no indivisible command without enough remaining session time.
   - If an indivisible command is active, preserve its identity and logs for monitoring. Never launch a duplicate.
   - On resume, re-verify Git, runner status, resources and bindings. START STATE applies to first entry only.
   - Completed compatible evidence is not rerun merely because the session changed.
   - Keep the WAVE-07A D2 caps and deadlines, and project-only cleanup.

R8 (added to E4).
   - Persist deterministic SYNTHETIC values in the incident fixture:
     - tenant, request, attempt, generation, event and receipt identities;
     - source timestamps, amounts and policy.
     Reuse them after full project teardown.
   - Keep positive-scope membership stable across V0 and V1. Append the correction without rewriting old evidence.
   - Give the genuine-timeout manifest a disjoint population.
   - Preserve whole-import invoice closure in the positive manifest.
   - In the cross-stack business-digest comparison, exclude only declared runtime/provenance fields. Do not strip
     business identity arrays and do not normalize differing facts.
   - Record fresh snapshot, LSN, topic, manifest and report identities separately.
   - For both healthy versions, assert:
     - complete persisted invoice coverage;
     - zero unresolved and zero excluded items;
     - zero invoice delta.

R9 (added to E8-E10).
   - Each receipt also identifies:
     - origin;
     - manifest, bundle and descriptor hashes;
     - source and provider coverage;
     - the correction/knowledge boundary;
     - Kafka identities and vector;
     - completed checkpoint and sink receipt;
     - execution environment;
     - reviewer status;
     - exact next command.
     Inapplicable fields say NOT_APPLICABLE, with the tier and the reason.
   - Metrics:
     - define each metric's population unit and list its member trial IDs;
     - deduplicate evidence cited by several T rows or by MP-004;
     - keep replay repeats separate from independent mutants;
     - report INVALID setup and refusal attempts separately;
     - preserve NOT_MEASURED reasons and the sample-count and caveat requirements.
   - The G5 crosswalk marks these PENDING, and their milestone/release boxes stay unchecked:
     - reviewer clean replay;
     - P5.4 Verification;
     - human review;
     - release acceptance;
     - owner signature.
   - Subphase receipt status: "IN_PROGRESS - evidence complete; advisor review pending".
   - Packet readiness: READY_FOR_REVIEW, never G5 PASS.

TEST-FIRST RULE
- As in WAVE-07A: one targeted failing-before or mutation control per distinct externally observable invariant,
  recorded in the receipt.

PHASE 0 — Start
[ ] Session start (OWNED), START STATE, ENVIRONMENT.
[ ] Commit this order unchanged: "docs(advisor): WAVE-07B P5.3-P5.4 order".
[ ] CURRENT_TASK plan with the checkpoints below.

PHASE 1 — P5.4 MP-004 (rounds 0/3)
[ ] Write the E2 incident runner, fixtures and tests. Run the first full incident (E2), then the capsule (E3).
[ ] Clean-stack reproduction (E4).
[ ] Commit "feat(p5.4): MP-004 incident runner and capsule". Receipt docs/gates/G5/P5.4_receipt.md. CHECKPOINT.

PHASE 2 — P5.3 selectors (rounds 0/3)
[ ] Write the E5 selectors for T01–T12 and their offline unit tests. Do a dry collection of each selector:
    expected counts, no unexpected skips.
[ ] Commit "test(p5.3): runnable T01-T12 selectors".
[ ] Create the FREEZE commit (E6). Record the freeze SHA and the hash list. CHECKPOINT.

PHASE 3 — P5.3 final run (rounds 0/3)
[ ] Run T01..T12 serially at the freeze commit, applying the E7 reuse rule.
[ ] Rerun the final MP-004 at the freeze commit, unless Phase 1 ran at byte-identical executable inputs (prove it).
[ ] Write the 12 receipts and RUN_MATRIX.md (E8) and the metrics (E9).
[ ] Commit "docs(p5.3): T01-T12 receipts and run matrix". CHECKPOINT.

PHASE 4 — G5 packet and close
[ ] Run the following and record command, exit code and log for each:
    - offline contracts/unit;
    - full integration (P2/P3/P4/P5 regression green);
    - P2 E2E;
    - Docker Maven unit tests;
    - CI-equivalent ruff, format and mypy;
    - validate_overlay, check_adr_scores, strict hygiene;
    - pinned Gitleaks, history and tree, plus the negative control;
    - claims audit plus its negative control.
[ ] Write the E10 packet.
[ ] Update P5.md (subphase boxes only where evidenced; release boxes stay unchecked), PROJECT_STATUS, the
    _agent_ops records and the repo map.
[ ] Tear down meterproof containers and volumes only.
[ ] Commit "docs(p5): WAVE-07B evidence and unsigned G5 packet".
[ ] STOP with Result READY_FOR_REVIEW.

STOP IF
- START STATE differs.
- A frozen item or a write outside ALLOWED WRITES would be needed.
- A phase uses all its rounds without green acceptance.
- A hard bug survives two evidence-based attempts. Record a RESUME_POINT.
- MP-004 scope (b) cannot be kept separate from scope (a) without changing coverage/publication rules.
- Any step needs a provider call, a key, cloud, a paid service, push, merge, or a new branch/worktree.
- The stack cannot fit the Docker allocation.
- You see another session's edits in this checkout.
FIXTURE-ALIGNMENT RULE: as in WAVE-07A.

GIT AND COST
- Local commits on p5/wave-07-p5 only.
- Explicit paths only (never `git add .`).
- Refresh the repo map with --stage before code commits.
- NO push. NO merge. USD 0.

FINISH
- EXECUTION REPORT in the format of docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md.
- Write it to D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-07B_EXECUTION_REPORT.md and refresh it after
  each checkpoint with an exact RESUME_POINT.
- It is also your final chat message.
- Last line: "Result: READY_FOR_REVIEW" or "Result: STOPPED".
```
