# WAVE-07A — P5.1–P5.2 (Codex wave order, dispatch 1 of 2 for P5)

Advisor, 2026-12-04. Rev 2: folds the read-only co-advisor critique
`D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-07_ORDER_CRITIQUE.md` (GPT-6.1 Sol xhigh on draft Rev 1;
8 MUST-FIX, 7 SHOULD, 1 NICE — all accepted; [Cn] points to it). Per [C14] P5 is split into two dispatches on ONE
branch: WAVE-07A = P5.1 verifier + P5.2 parity/manual reference/mutations (this order); WAVE-07B = P5.4 MP-004,
then P5.3 final T01–T12 and the unsigned G5 packet (separate order after the 07A review).
APPROVED: Dat signed G4 PASS and authorized merge+push and the next wave on 2026-12-04; main @ 1f0286b (pushed,
CI green). Launching this order approves D1–D14.

```text
@start-here Execute METERPROOF WAVE-07A (P5.1–P5.2) exactly as written below.

You are the executor and the only writer. Claude Code is the advisor; Dat (owner) signs gates.
Autonomous mode is confirmed for the ALLOWED WRITES below: work through all phases to the final STOP or a STOP
condition; do not ask for confirmation between phases. Each subphase keeps its own acceptance checks, receipt,
commit(s) and checkpoint. Model/effort are set by the advisor at launch; never block on your self-reported model name.

REPO / BRANCH
Repo root: D:\DATA_ENGINEER\METERPROOF\Meterproof. Create branch p5/wave-07-p5 from main @ 1f0286b (the only
branch for P5; WAVE-07B continues on it; no worktrees).

START STATE (anything else -> STOP and report)
- Branch main, HEAD 1f0286b; G4 owner block signed PASS in docs/gates/G4/G4_GATE_RECEIPT.md.
- Uncommitted: exactly docs/ops/prompts/WAVE-07A_P5.1-P5.2_CODEX.md.
- No meterproof containers/volumes; Docker reachable (start Docker Desktop, wait up to 5 minutes). Unrelated
  containers (e.g. dataforge-*) are never stopped or changed.
- The P4 lab cut-retirement ledger and all evidence under D:\DATA_ENGINEER\METERPROOF\.meterproof\wave06\ are
  retained; never deleted, overwritten or re-bootstrapped. Validation must never bootstrap it [C2].

ENVIRONMENT (every uv/python/pytest/ruff/mypy/dbt call)
  $env:UV_CACHE_DIR='D:\DATA_ENGINEER\METERPROOF\.meterproof\uv-cache'
  $env:UV_PROJECT_ENVIRONMENT='D:\DATA_ENGINEER\METERPROOF\.meterproof\uv-env'
  $env:MYPY_CACHE_DIR='D:\DATA_ENGINEER\METERPROOF\.meterproof\mypy-cache'
  $env:PYTHONDONTWRITEBYTECODE='1'
Java: NEVER the host JDK. Build/test Java only in the Maven image pinned by FULL digest in
docs/architecture/TOOLCHAIN_PINS.md with the D:\DATA_ENGINEER\METERPROOF\.meterproof\m2 repository, offline, 1 GiB
cap, while project-heavy services are stopped. Flink only on the pinned flink:2.2.1-java17 images. Never read
D:\DATA_ENGINEER\METERPROOF\.meterproof\openrouter.env or any key file. Run artifacts (logs, mutant copies, mutant
JARs, descriptors, diffs) go under D:\DATA_ENGINEER\METERPROOF\.meterproof\wave07\ (outside the repo); never write
into wave06\.

SKILL LOADING (report every skill file read)
Tier 0: AGENTS.md (root + pack), START_HERE.md, session_start.py (must report OWNED), SESSION_BRIEF, OPERATING_RULES,
        CURRENT_TASK, docs/ops/PROJECT_STATUS.md, docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md.
Tier 1 at subphase start: build-team/SKILL.md (+ PONYTAIL_RULES, SELF_REVIEW_CHECKLIST);
        .agents/skills/meterproof-differential-replay (both), meterproof-architecture (P5.1),
        meterproof-failure-drills (P5.2).
Tier 3 READ: docs/milestones/core/P5.md; docs/experiments/EXPERIMENT_AND_FAULT_MATRIX.md; docs/contracts/
        DOMAIN_SPEC_v1.md, DOMAIN_AND_EVIDENCE_CONTRACT.md, P4_STREAM_ADDENDUM.md; docs/architecture/
        SOURCE_CUT_PROTOCOL.md (§11), LINEAGE_AND_TRACE.md; core/comparator/** (+ ARCHITECTURE_BOUNDARY.md),
        core/publication/**, core/replay/isolated.py + row_diff.py; independent_oracle/ARCHITECTURE_BOUNDARY.md;
        tools/meterproof/p4_handshake.py, p4_compare_lab.py, p4_candidate_lab.py, p4_cut_registry.py;
        docs/gates/G4/WAVE-06_FIX3_receipt.md; docs/ops/reviews/G3_GATE_REVIEW.md + G4_GATE_REVIEW.md (carry-overs).
        While writing or correcting Java business logic, do NOT read dbt, sql_spike, oracle or core/replay/temporal.py
        as algorithm sources (P4 D7 independence still applies); fix each implementation from the written semantics.

FROZEN (any needed change -> STOP): existing contracts/jsonschema/*.v1.schema.json byte-for-byte and
tests/fixtures/contracts/schema_examples.json; Alembic revisions 0001–0010; pipelines/sql_spike/**; core/replay/**
behavior (incl. the load_verified_snapshot HEAD/clean-source guard); the exported API, tuple return, key naming and
canonicalization of core.comparator (compare_candidates, canonical_sha256, canonical_json_bytes,
differing_business_keys) and their G2–G4 consumers; publisher CAS/fence/history behavior; tools/meterproof/
freeze_manifest.py behavior; the P2 source manifest, sealed bundle, P4 descriptors, the accepted G4 JAR
(d2e05ee6…) and their hashes; image pins; the P4 cut-retirement ledger semantics and the lab ledger file.
Behavior corrections in pipelines/dbt/**, independent_oracle/** and pipelines/flink_java/** are allowed ONLY under
D5/D6 (failing-first, against the written semantics). Mutants live only in temporary copies outside the repo.

ALLOWED WRITES [C7]: this work-order file unchanged; additive modules under core/comparator/ (P5 preflight, diff,
result) without changing the frozen API [C9]; an additive P5 finalization entry point in
core/publication/verification.py per D3; a NEW contracts/jsonschema/verifier_diff.v1.schema.json +
contracts/jsonschema/CHANGELOG.md entry; docs/contracts/P5_SEMANTICS_NOTE.md (D5); D5/D6 corrections in
pipelines/dbt/**, independent_oracle/**, pipelines/flink_java/**; tests/mutation/** and tests/fault/** (patch files,
manual fixture, derivation note, harness); targeted unit/integration tests; new tools/meterproof/p5_*.py runners and
adapters (they may parameterize artifact roots/JAR paths/namespaces without changing frozen P4 semantics);
.github/workflows/meterproof-ci.yml for offline P5 test collection only; docs/gates/G5/**; P4.md (owner-signed G4
status sync only), P5.md, PROJECT_STATUS.md, milestones.json; ADR/DEC clarifications; explicit project-owned
_agent_ops records. Anything else needs an advisor amendment (STOP and ask).

DECISIONS (pre-approved; implement, do not re-decide; a real conflict with code or a frozen contract -> STOP)
D1 Scope and cost. P5.1 + P5.2 only (MP-004, final T01–T12 run and the G5 packet are WAVE-07B). Local Docker,
   SYNTHETIC/SANDBOX origins, loopback stub provider only, no provider/cloud/paid calls. USD 0.
D2 Resources [C13]. Docker ~7.61 GiB shared with unrelated containers; compose caps as in infra/compose/compose.yaml;
   parallelism 1; serial runs with fresh per-run state; Maven builds sequential with heavy services stopped. Keep the
   existing runner readiness/job deadlines (90 s) and fault-barrier deadline (45 s) unless an evidence-based note
   changes them. Record build/run durations, sampled aggregate memory, OOM flags, cleanup. Never stop unrelated
   workloads or change the allocation.
D3 Verifier as admission boundary [C1][C9][C16]. Put P5 preflight/diff/result in new modules under core/comparator/;
   publication stays the single owner of admission/coverage/CAS decisions; runners (tools/meterproof/p5_*) own
   transport validation and oracle invocation; Core never imports tools/ or independent_oracle. Add a P5
   finalization entry point (keyword-only P5 inputs or a dedicated additive function in
   core/publication/verification.py) that runs the verifier on bound artifacts before inserting the immutable
   decision; legacy SQL/oracle calls keep their narrower declared scope; no P5 fallback to the legacy path.
   Non-EQUAL, absent/stale proof, coverage failure or unresolved items persist a blocked decision and cannot move the
   pointer. Tests through the real DB publisher: SQL=oracle with divergent Flink, absent proof, stale proof,
   EQUAL+MISMATCH, EQUAL+UNDETERMINED, and one valid three-way publication.
   Output: one canonical diff JSON (verifier_diff.v1) with comparison_status and, separately, the business_verdict
   allowed by DOMAIN_SPEC_v1 (only EQUAL permits VERIFIED/MISMATCH; DIFFERENT/NOT_COMPARABLE/ERROR permit only
   INCOMPLETE/UNDETERMINED and block). Row-level diff (case/field keys, left/right values), aggregate diff and
   source-coverage diff (identities present/missing/extra vs the sealed manifest). The diff distinguishes absent from
   explicit NULL, never sums NULL as zero, sorts keys deterministically, aggregates only non-overlapping declared
   memberships (else NON_ADDITIVE), keeps runtime/provenance metadata out of the business-diff digest. Reuse the
   canonical primitives after rejecting duplicate keys; do not use row_diff's raw-equality filter for verdicts.
   Tests: decimal-format equivalence, unordered fact arrays, duplicate cases, origin separation, byte-identical
   repeated serialization.
D4 Proof adapter and error boundary [C2]. The P5 runner validates sealed bundle, snapshot/LSN, full source
   identities/payload hashes, raw metadata/policy/case membership, JAR, topic identities/topology/ranges, completed
   finalized checkpoint and persisted JDBC receipt using the complete P4 chain (p4_handshake + p4_compare_lab
   checks). Source/policy/closure identities must be equal; SQL/Flink/oracle code identities are recorded per role,
   not compared as equal SHAs. Known CutBlocked/RetiredCutError -> NOT_COMPARABLE with stable reason codes plus the
   original diagnostic; unexpected internal failures -> ERROR (blocks); never map an exception to a successful
   comparison. Use the preserved lab ledger read-only; any scratch ledger is bootstrapped only at a new wave07 path
   with explicit new namespace eligibility. Negative tests through the public P5 path: wrong LSN, wrong offset vector
   (one partition), wrong policy version/hash, wrong correction window, retired/pending/missing/empty/other-path
   ledger -> each NOT_COMPARABLE (fails against a stub returning DIFFERENT).
D5 Semantics note, manual reference and healthy three-way parity [C3][C5]. First write
   docs/contracts/P5_SEMANTICS_NOTE.md (restates DOMAIN_SPEC_v1/P4_STREAM_ADDENDUM; no new business rules) with the
   exact canonical vocabulary for unresolved/exclusion facts (UNKNOWN_PROVIDER_OUTCOME timeout items,
   UNLINKED_PROVIDER_EVIDENCE items, exclusions) and this ADVISOR-APPROVED truth table for an in-period UNKNOWN attempt
   X whose latest admitted provider revision R lies outside the money period (derived from "select the revision
   BEFORE period attribution/filtering" and "unresolved obligations are cut-scoped"):
     a) R explicitly linked to X by attempt identity -> X resolved; R's spend attributed by the admitted APP anchor
        (in-period); no unresolved item.
     b) No explicit link, but account-qualified generation correlation (same provider account, same generation id)
        -> X resolved exactly as (a).
     c) No correlation -> X stays an UNKNOWN_PROVIDER_OUTCOME timeout item (UNDETERMINED, never zero cost); R stays
        UNLINKED_PROVIDER_EVIDENCE in R's own period scope; R never clears X.
     d) Supersession: only the latest admitted revision (first_observed_at, revision_number) is used for (a)–(c); a
        superseded revision can neither resolve X nor count as spend.
   Then a hand-worked manual-spec fixture (tests/fault or tests/mutation, >= 10 cases: revision supersede, equal-time
   tie, cross-period anchor, half-open period edge, truth-table rows a–d, timeout UNDETERMINED, two billed attempts for
   one logical request (spend counts two, charge at most one), ROUND_HALF_EVEN edge) with a committed derivation note
   (inputs -> rule cited -> arithmetic). The fixture imports nothing from production and is not generated by any
   implementation. Establish healthy parity BEFORE mutations: oracle, SQL/dbt and Flink each match the fixture
   exactly, including unresolved/exclusion facts. Fix every implementation that violates the note (failing-first, one
   commit per implementation, the note as the only source; Java fixed without reading dbt/oracle). Never normalize
   real semantic differences away in the comparator or feed expected facts into an implementation. A rule the note
   cannot settle -> STOP and ask. Any Java behavior correction creates a new healthy source/JAR binding: rerun on it
   T01/T03/T04 (both orders)/T10 x3 and both terminal-recovery boundaries in WAVE-07A Phase 3 and record them as new
   evidence; G4 artifacts stay historical. No Java correction -> keep using the G4 JAR for healthy runs.
D6 Mutation suite and adapter [C4][C10][C13]. Hand-written mutants as patch files in tests/mutation/ (name, target,
   rationale, expected detection): SQL/dbt >= 4 (bill-per-attempt, wrong rounding mode, closed period end,
   latest-by-wrong-key revision), Flink Java >= 3 (skip revision supersede, wrong anchor ordering, drop late admitted
   evidence), comparator >= 2 (ignore a money field, always EQUAL), oracle >= 2 (wrong rounding, inverted period
   filter). Test-only p5 mutation adapter: verify and materialize the sealed raw input with existing integrity checks,
   then run the patched external dbt project against an isolated input/output schema and least-privilege role — do
   not weaken load_verified_snapshot, forge sql_git_sha, edit the sealed bundle or commit mutants. Record parent code
   SHA, patch SHA, executed source-tree digest, output digest. Python mutants run in fresh subprocesses asserting the
   imported module path/hash. Java mutants: build sequentially into distinct external directories (keep pom.xml
   relative layout/resources), select each JAR explicitly, seal a new execution descriptor that keeps the parent
   input identity; unique execution/checkpoint/sink/output namespaces. Integrity/preflight refusal, syntax/import/build
   failure or resource failure = INVALID trial, never a kill. finally-cleanup + canonical source/JAR hash checks +
   a restored healthy baseline run. Kill = verifier DIFFERENT with exact keys and the dependency-relevant slice
   (D7), or, for comparator/oracle mutants, the meta-test process failing on the intended assertion and passing after
   restore. Record kill/survive/equivalent/invalid per mutant; a survivor is a test gap to fix or a documented
   equivalent mutant with reasoning. These runs are the T06 (SQL pricing mutant detected, publication blocked through
   the D3 entry point, pointer unchanged), T07 (Flink state divergence vs batch: exact key, slice, RCA) and T11
   (broken comparator/oracle makes the verifier/meta-tests FAIL) evidence for P5.2.
D7 Failure slice [C10]. For every semantic DIFFERENT: exact case/field keys plus a dependency-relevant slice
   (source-qualified event/receipt ids, payload hashes, competing admitted revisions, APP anchor candidates, policy/
   period/cut, invoice import/coverage dependencies, explicit unknowns), starting from the complete failing case; no
   global minimization. Replay baseline and mutant from the preserved input and reproduce the same differing fields.
   A reduced slice is a separate diagnostic cut, never a rewrite of an accepted descriptor.
D8 G3 carry-overs. (a) [C8] Forced-EQUAL DB-finalization controls with counted_invoice_source_event_ids ABSENT: both
   amount and delta NULL, amount-only NULL, delta-only NULL; the sealed manifest still proves an in-cut invoice;
   apply the same malformed facts to both candidates and recompute digests so DIFFERENT cannot mask the guard; assert
   persisted INVOICE_NULL_AMOUNT_OR_DELTA, no VERIFIED, publisher refusal, unchanged version count/pointer; keep the
   marker-present control and a valid balanced positive control. (b) [C5] The cross-period parity edge is settled by
   the D5 truth table; fix every implementation that violates it; P2/P3 regression (+ affected Java regressions) green.
D9 Deferred cosmetics [C12]. Do NOT split p4_cdc.py or reflow Java lines in this wave; carry them forward as MINOR.
D10 Independence. Core comparator/publication import no tools/, dbt, Flink or independent_oracle code; the oracle AST
   import guard (tests/unit/test_oracle_import_guard.py) stays green; the manual fixture imports nothing from
   production; mutants never reach committed sources.
D11 Metrics [C15] (P5.2 part). Per-mutant status counts; for the executed population only: false-VERIFIED
   numerator/denominator, unsafe publications blocked, exact-key localization hits. Unmeasured items NOT_MEASURED with
   reason; no invented baselines.
D12 CI. Add the offline verifier/semantics/manual-fixture/mutation-harness unit tests to meterproof-ci.yml; mutant
   execution and live stacks stay local and env-gated.
D13 Evidence binding [C14]. Bind every run to the tested commit plus relevant file/artifact hashes; documentation-only
   commits do not invalidate unchanged executable evidence; executable changes invalidate the affected runs only.
D14 Records and claims. DEC-0023 summarizes D1–D14 incl. the D5 truth table; RISK entries for every guarantee left
   unproven. Report prose with normal spacing. No exactly-once, provider-completeness, global-accuracy or money-saved
   claims.

TEST-FIRST RULE: one targeted failing-before or mutation control per distinct externally observable invariant/failure
boundary, with command, exit code and assertion in the receipt. Tests that pass before the change are coverage.

PHASE 0 — Start
[ ] Session start (OWNED), START STATE, ENVIRONMENT. Create the branch.
[ ] Commit this order unchanged: "docs(advisor): WAVE-07A P5.1-P5.2 order".
[ ] Records commit "docs(records): G4 signed, P5 started": PROJECT_STATUS, P4.md -> PASS (release boxes checked with
    the G4 receipt as evidence), milestones.json P4 PASS / P5 IN_PROGRESS, P5.md IN_PROGRESS, DEC-0023.
[ ] CURRENT_TASK: plan with the checkpoints below.

PHASE 1 — P5.1 verifier (rounds 0/3): D3, D4, D10, D12, D13. Receipt docs/gates/G5/P5.1_receipt.md (diff schema,
  preflight reason codes, publication-boundary tests, NOT_COMPARABLE negatives). Commit
  "feat(p5.1): comparable-scope verifier and P5 admission boundary". CHECKPOINT.
PHASE 2 — P5.2a semantics, manual reference, healthy parity (rounds 0/3): D5, D8. Semantics note + fixture +
  derivation; per-implementation failing-first corrections; healthy three-way parity on the fixture (SQL, live
  Flink, oracle). Commits per implementation. CHECKPOINT.
PHASE 3 — P5.2b mutations (rounds 0/3): D6, D7, D11 (+ D5 Java regressions if a Java correction happened).
  Receipt docs/gates/G5/P5.2_receipt.md with the per-mutant table and T06/T07/T11 sections. Commit
  "test(p5.2): mutation suite and adapter". CHECKPOINT.
PHASE 4 — Close 07A
[ ] Offline contracts/unit; full integration (P2/P3/P4 regression green); P2 E2E; Maven unit tests; CI-equivalent
    ruff/format/mypy exactly as meterproof-ci.yml; validate_overlay; check_adr_scores; strict hygiene; pinned
    Gitleaks history + tree; claims audit with its negative control. Commands, exits, counts, logs, digests, docker
    stats. Update PROJECT_STATUS, P5.md (P5.1/P5.2 evidence, RESUME_POINT = WAVE-07B), _agent_ops records, repo-map.
    Tear down meterproof containers/volumes only. Commit "docs(p5): WAVE-07A evidence". STOP (Result
    READY_FOR_REVIEW).

STOP IF
- START STATE differs; a decision needs a change to a FROZEN item or a write outside ALLOWED WRITES; a phase uses all
  its rounds without green acceptance; a hard bug survives two evidence-based attempts (record RESUME_POINT);
- the D5 note cannot settle a rule from DOMAIN_SPEC_v1/P4_STREAM_ADDENDUM and the truth table;
- the stack cannot fit the Docker allocation; a pinned image combination fails after documented config fixes;
- any step needs a provider call, key file, cloud, paid service, push, merge, extra branch or worktree;
- a needed dependency is not permissive/pinned; you see another session's edits in this checkout.
FIXTURE-ALIGNMENT RULE: if a precondition fails only because a hand-built test fixture lacks a field production code
already emits, align the fixture, record it, continue.

GIT AND COST
Local commits on p5/wave-07-p5 only, explicit paths (never `git add .`), repo-map refresh with --stage before code
commits. NO push, NO merge. USD 0.

FINISH
EXECUTION REPORT (format: docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md) as your final chat message AND written to
D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-07A_EXECUTION_REPORT.md, refreshed after each checkpoint
(sessions may be cut). Per-subphase table: negative controls (failing-before log) | commit | passing-after log |
acceptance check -> evidence path. Do not end your turn after a checkpoint.
```

WAVE-07B (next order, after the 07A review): P5.4 MP-004 per [C6] (separate timeout scope that stays UNDETERMINED,
V0 baseline, late-correction cut, single-path mutant through SQL+Flink+oracle+P5 admission -> DIFFERENT/UNDETERMINED
with V0/pointer unchanged, healthy V1 under the captured CAS fence, V0 bytes unchanged, redacted capsule, clean-stack
reproduction of business digests); then P5.3 runnable selectors and final T01–T12 per [C11] with 12 receipts and a
run matrix; operational metrics per [C15]; the unsigned G5 packet.
