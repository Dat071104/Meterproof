# WAVE-09 — P7.1–P7.4: reproducible architecture package, measured comparative evidence, case study, Core release packet

Advisor, 2026-12-08. Rev 2: folds in the read-only co-advisor critique
`D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-09_ORDER_CRITIQUE.md` (GPT-6.1 Sol xhigh on Rev 1, sha256
1906fda0…): 14 MUST-FIX and 5 SHOULD, all accepted as H1–H19 inside the order (two with a marked advisor adjustment:
H11, H19). Per H19, WAVE-09A is dispatched in two parts: WAVE-09A1 (Step 0, P7.1 self-reproduction, P7.2 protocol
and preregistration), then — after advisor protocol review and independent P7.1 reproduction — WAVE-09A2 (P7.2 live
cohort and results). WAVE-09B (P7.3, P7.4, unsigned G7 packet) follows.

APPROVED: on 2026-12-08 Dat signed G6 PASS (`2d89bc0`; merged, pushed, remote CI green) and chose "WAVE-09: P7.1–P7.4"
for the next order. Launching this order approves decisions D1–D12 and H1–H19.

Executor: Gemini 4 Hydrogen, effort high. The executor is the only writer. Owner's standing quota fallback: Codex
`gpt-6-luna` max, started only after Hydrogen has stopped.

Classification: VERY HEAVY. It needs multi-hour serial live runs: the clean-clone Tier C and the benchmark population.
Mode: solo. No subagents.

```text
@start-here Execute METERPROOF WAVE-09 (P7.1–P7.4) exactly as written below.

ROLES
- You are the executor and the only writer. Claude Code is the advisor. Dat, the owner, signs gates.

AUTONOMY
- Autonomous mode is confirmed for the ALLOWED WRITES below.
- Work through every phase of THIS DISPATCH (D12/H19: WAVE-09A1) to its final STOP or to a STOP condition.
- Do not end your turn at checkpoints.
- Never start a duplicate runner.
- Never block on your self-reported model name.
- Keep the execution report current at EVERY turn end, including right after any failure.

REPO / BRANCH
- Repo root: D:\DATA_ENGINEER\METERPROOF\Meterproof.
- Create branch p7/wave-09-p7 from main @ 2d89bc0. It is the only branch for P7; WAVE-09B continues on it.
- No git worktrees. The D3 clean clone is a separate `git clone` under the evidence root, never inside the repo.

START STATE (apply once, before Phase 0; on resume apply D11 instead; anything else -> STOP and report)
- Branch main, HEAD 2d89bc0 = origin/main. G6 is signed PASS in docs/gates/G6/G6_GATE_RECEIPT.md.
- Uncommitted: exactly this order file (untracked).
- No meterproof containers or volumes exist. Docker is reachable; if not, start Docker Desktop and wait up to 5 minutes.
- Never stop or change unrelated containers (dataforge-*).
- wave06\, wave07\, wave07b\, wave08\ and the lab ledger are read-only.

ENVIRONMENT
- As WAVE-08: the uv cache, the uv-env project environment, the mypy cache outside the repo, PYTHONDONTWRITEBYTECODE=1
  or python -B.
- Export UV_PROJECT_ENVIRONMENT for EVERY runner (WAVE-08B FIX1 failed only on this).
- Java and Flink run only through pinned Docker images and the healthy JAR cbafb8fa…. NEVER use the host JDK.
- Evidence root: D:\DATA_ENGINEER\METERPROOF\.meterproof\wave09\ (09A under wave09\09a\, 09B under wave09\09b\).
- Pass explicit --wave-root / --output-dir / artifact roots under wave09 to every runner. p5_tmatrix and p5_mp004
  default to wave07b; never run them with defaults.
- Never read openrouter.env or any key file.

SKILLS (report every skill file read)
- Tier 0: AGENTS.md (root + pack), START_HERE.md, session_start.py (OWNED), SESSION_BRIEF / OPERATING_RULES /
  CURRENT_TASK, docs/ops/PROJECT_STATUS.md, docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md.
- Tier 1:
  - build-team (with PONYTAIL_RULES and SELF_REVIEW_CHECKLIST) for all new tooling;
  - meterproof-architecture (P7.1);
  - meterproof-evidence (P7.1 index, P7.4 ledger);
  - meterproof-differential-replay (P7.2);
  - meterproof-failure-drills (P7.2 recovery);
  - repo-hygiene-team (P7.1 public sanitization, P7.4);
  - handoff-team (P7.3).
- Tier 3, read:
  - docs/milestones/core/P7.md;
  - docs/experiments/EXPERIMENT_AND_FAULT_MATRIX.md (H1–H5, T01–T12, MP-004, B0/B1/B2, receipt schema);
  - docs/architecture/BRANCH_AND_RELEASE_POLICY.md, SOURCE_CUT_PROTOCOL.md, LINEAGE_AND_TRACE.md, ERD.md,
    STACK_AND_CAPABILITIES.md, SECURITY_PRIVACY_COST.md;
  - docs/contracts/DOMAIN_AND_EVIDENCE_CONTRACT.md (INV-01..INV-12);
  - docs/adr/ADR_001..ADR_007;
  - docs/gates/G0..G6 gate receipts; docs/gates/G5/RUN_MATRIX.md, T01–T12 receipts and MP-004/;
  - docs/gates/G6/P6.2_receipt.md (measurement definitions) and docs/ops/reviews/G6_GATE_REVIEW.md (known limits);
  - README.md and docs/ops/OPERATIONS_MANUAL.md;
  - docs/ops/prompts/WAVE-07A_P5.1-P5.2_CODEX.md D2 (resource limits, H18).

FROZEN (any needed change -> STOP)
- All Core semantics through G6:
  - core/**, services/**, pipelines/**, independent_oracle/**;
  - infra/db/** including Alembic 0001–0011, contracts/** v1, infra/compose/** existing services and profiles;
  - the healthy JAR, publisher / CAS / admission rules.
- Existing tools/meterproof/p4_*, p5_*, p6_* runners: call them, never edit them. New behavior goes in new p7_* modules.
- All accepted gate packets G0–G6 and all historical evidence.
- Pack-managed files under ai-agent-workspace-pack/ (only the project-owned _agent_ops records may change).

ALLOWED WRITES
- This order file, unchanged.
- Step 0 (D10):
  - new tools/meterproof/claims_audit.py (pure extraction of the audit logic);
  - tests/unit/test_p6_claims_audit.py (import from the extraction + signoff-aware milestone check);
  - encoding-only repair of docs/ops/PROJECT_STATUS.md and ai-agent-workspace-pack/_agent_ops/PROJECT_CONTEXT_CARD.md.
- P7.1:
  - docs/REPRODUCE.md;
  - docs/evidence/** (evidence index, markdown + JSON);
  - docs/architecture/METERPROOF_CORE_ATLAS_LITE.drawio, LINEAGE_AND_TRACE.md, ERD.md;
  - README.md (reproduction / case-study / release pointers only; the three disclosure phrases must remain);
  - tools/meterproof/p7_evidence_index.py, tools/meterproof/p7_schema_inventory.py.
- P7.1 reproduction / integrity helpers (H12, H16, H17): tools/meterproof/p7_reproduce*.py,
  tools/meterproof/p7_integrity*.py.
- P7.2: docs/benchmark/**; tools/meterproof/p7_bench_*.py (incl. the H3 p7_bench_sql adapter).
- Runtime artifacts (outside the repo): anything newly created under D:\DATA_ENGINEER\METERPROOF\.meterproof\wave09\
  and the named execution report under D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\.
- P7.3 (09B): docs/case_study/**.
- P7.4 (09B): docs/release/**; tools/meterproof/p7_release_manifest.py.
- Tests: tests/unit/test_p7_*.py (offline; CI collects tests/unit automatically) and tests/integration/test_p7_*.py
  (live, opt-in).
- Records: docs/gates/G7/**; docs/milestones/core/P7.md; docs/ops/PROJECT_STATUS.md; docs/milestones/milestones.json
  (P7 IN_PROGRESS only); DEC/RISK entries; project-owned _agent_ops records; the repo map.
- Anything else needs an advisor amendment (STOP and ask).

DECISIONS (pre-approved; implement them, do not re-decide; a real conflict -> STOP)

D1 Scope, cost, resources.
   - P7.1–P7.4 only. No Lite, Atlas or Adoption code. No change to Core behavior.
   - USD 0. No provider, cloud or paid call. No public deployment.
   - No new Docker image pulls. Every needed image must already be present locally; if one is missing -> STOP.
   - Credential-free public package downloads (PyPI through uv; Maven Central through the pinned Maven image) are allowed
     ONLY for the D3 clean-clone reproduction. Record what was downloaded and the timings.
   - Local Docker only, with the WAVE-07A D2 resource caps. Heavy runs are serial, parallelism 1. Only one project
     compose stack exists at any time (the working repo and the clean clone share the compose project name).

D2 Data origin.
   - SYNTHETIC only, plus existing SANDBOX evidence cited by hash.
   - No real / PILOT / PRODUCTION data exists or may be acquired. P7.2's "real scope" arm is NOT_RUN with that reason.
     It is not a failure and it is not silently dropped.

D3 P7.1 reproduction package.
   a) docs/REPRODUCE.md states the setup and three tiers. For each tier it lists:
      - exact commands;
      - expected outputs;
      - measured wall time and resource use from the D3c run.
      The stated setup covers: OS, Docker Desktop version and memory/CPU allocation, free disk, uv version, Git version,
      the required local images and their digests, and network needs.
      - Tier A, offline: clone; `uv sync --locked --all-groups`; CI-path ruff / format / mypy; `pytest tests/contracts
        tests/unit`; validate_overlay; ADR check.
      - Tier B, local demo: the P6.4 demo composition; SQL/dbt reference -> admitted SYNTHETIC reports ->
        verification_api reads; health and readiness; project-only teardown.
      - Tier C, failure demo:
        - build the Flink JAR from source through the pinned Maven image;
        - full profile (cdc + stream);
        - MP-004 reproduction: the redacted capsule and the expected business results;
        - project-only teardown.
   b) JAR identity. Compare the clean-built JAR sha256 with cbafb8fa….
      - If it differs, record NOT_BIT_REPRODUCIBLE with both digests and the likely cause.
      - Then show that the MP-004 business results and canonical digests from the clean-built JAR equal the frozen
        expected values.
      - Never substitute the frozen JAR inside the clean-clone run.
   c) Self-reproduction run.
      - Clone the repo at the branch SHA into wave09\09a\p7.1\clean-clone\.
      - Use a fresh UV_PROJECT_ENVIRONMENT and a fresh UV_CACHE_DIR under wave09.
      - Use no file from the working repo, .meterproof, or the existing caches.
      - Execute every REPRODUCE.md command verbatim, Tier A -> B -> C.
      - Any command that needed an edit to work is a REPRODUCE.md defect: fix the doc, then rerun that tier from its
        start.
      - The run is recorded as SELF_REPRODUCTION. The independent reproduction is done afterwards by the advisor, from
        REPRODUCE.md alone. Write the doc for that reader.
   d) Evidence index.
      - tools/meterproof/p7_evidence_index.py builds docs/evidence/TEST_EVIDENCE_INDEX.md and
        docs/evidence/evidence_index.v1.json, version 1.
      - Entries: every G0–G6 gate receipt, every P0.1–P6.4 subphase receipt, T01–T12, MP-004 and the G6 fix receipts.
      - Each entry records:
        - receipt path and its git blob SHA at the index SHA;
        - tested source SHA(s) as stated in the receipt;
        - origin, tier, fresh/reused, and status exactly as the receipt states it;
        - an evidence-location class: IN_REPO, or OWNER_LOCAL for files under .meterproof.
      - OWNER_LOCAL evidence is not public. Public docs cite it by relative name + sha256 under the placeholder
        <EVIDENCE_ROOT>, never by absolute local path.
      - The validator fails on: a missing in-repo path; an unresolvable SHA (git cat-file -e); a blob mismatch; an
        OWNER_LOCAL hash mismatch when the file is present. A missing OWNER_LOCAL file is reported as MISSING_LOCAL,
        not passed silently.
      - Port the git-object binding logic of the project-owned
        .meterproof\wave08\fix3\validate_receipt_hashes.py into this in-repo tool. It becomes the receipt validator
        from now on.
   e) Architecture.
      - Update the editable draw.io to the implemented Core: verification_api, demo vs lab profiles, obs profile,
        publication / CAS path, source cut. Keep it at 2 pages and editable; validate_overlay must pass.
      - Do not regenerate METERPROOF_ARCHITECTURE.svg unless a renderer is already installed. Otherwise label the SVG
        "pre-P7 rendering" where docs reference it.
      - Schema lineage: tools/meterproof/p7_schema_inventory.py extracts the table / column / role / policy inventory
        from a freshly migrated DB (Tier B). ERD.md and LINEAGE_AND_TRACE.md must match it, with 0 unexplained diffs.
   f) Public sanitization. New and edited public docs contain:
      - no absolute local paths (outside the <EVIDENCE_ROOT> convention);
      - no secrets, prompts, personal data or raw provider payloads.
      Strict hygiene and the Gitleaks tree scan run on the final tree.

D4 P7.2 benchmark: pre-registered protocol and labels.
   a) Phase 2a, before any live benchmark run, commits these four items together as the PRE-REGISTRATION COMMIT:
      - docs/benchmark/PROTOCOL.md;
      - docs/benchmark/labels.v1.json;
      - the evaluators;
      - their unit tests.
      The live run records that SHA. Changing a label or an evaluator after any live result exists is a recorded
      DEVIATION: report the results under both the original and the changed version.
   b) Population.
      - Every T01–T12 case and its existing negative / mutant variants run through p5_tmatrix rows.
      - Every MP-004 injected sub-fault.
      - The 13-case manual three-way parity set.
      - The P5 mutation-lab mutants.
      - Aim for at least 10 healthy controls.
      - A case that cannot produce the artifacts an evaluator needs, without editing a frozen runner, is EXCLUDED, with
        the reason. It is counted and listed, never dropped silently.
   c) Ground-truth label per case. Derive it from how the case was constructed (the fault injected a priori), never
      from any evaluator's output. Fields:
      - report_truth: whether the SQL reference candidate, the one that would be published, is CORRECT or WRONG against
        the case's constructed expected values;
      - evidence_state: COMPLETE or INCOMPLETE (unknown outcome, missing provider id, missing segment);
      - engine_state: AGREE or DIVERGENT (SQL vs Flink);
      - scope_state: COMPARABLE or NOT_COMPARABLE;
      - expected affected business keys, for localization;
      - a rationale citing the receipt.
      Primary class:
      - SHOULD_VERIFY: CORRECT, COMPLETE, AGREE, COMPARABLE;
      - MUST_NOT_VERIFY: WRONG;
      - MUST_ABSTAIN: INCOMPLETE;
      - SHADOW_DIVERGENT_REPORT_CORRECT: CORRECT and COMPLETE but DIVERGENT;
      - NOT_COMPARABLE.
      Each class is reported separately. NOT_COMPARABLE is never counted as a parity failure.
   d) Evaluators in tools/meterproof/p7_bench_*.py. Each outputs ACCEPT / REJECT / ABSTAIN / NOT_COMPARABLE, plus the
      localized business keys. Each reads ONLY persisted per-case artifacts:
      - B0: ACCEPT iff `dbt build` and `dbt test` exit 0 for the case's SQL scope. It never sees Flink, the oracle,
        coverage or Core decisions.
      - B1: ACCEPT iff SQL and Flink candidate totals are equal on the declared money and unit fields (canonical
        Decimal). It does no scope, coverage or source-cut check.
      - B2: ACCEPT iff the row-level SQL vs Flink diff is empty. It may reuse core.comparator canonical normalization
        and p5_diff.compare_rows, but must not use the oracle, coverage / evidence state or admission.
      - METERPROOF: the actual persisted Core P5 decision and its publication-admission outcome, read from the DB.
        Never recompute it.
      - An AST import-graph unit test proves that B0–B2 import nothing from independent_oracle, coverage, admission or
        decision modules.
      - Each evaluator has a failing-first / causal unit test on hand-made SYNTHETIC artifacts. Example: B2 must REJECT
        a planted one-row diff and localize its key; a mutated B1 that compares row counts instead of totals must fail
        the test.
   e) Live run (Phase 2b).
      - Full profile, healthy JAR, serial, every root under wave09\09a\p7.2\.
      - Run the existing runners (p5_tmatrix rows, p5_mp004, the mutation adapters) unmodified.
      - A new read-only collector (p7_bench_collect) gathers each case's SQL candidate rows, Flink sink rows, dbt
        run_results, Core decision / admission rows and the case metadata into a per-case bundle with a sha256 manifest.
   f) Metrics, per evaluator and per class:
      - the confusion matrix;
      - false-VERIFIED rate = ACCEPT on MUST_NOT_VERIFY + MUST_ABSTAIN, with each part also shown separately;
      - false-block rate on SHOULD_VERIFY;
      - abstention correctness on MUST_ABSTAIN;
      - unsafe publications that would have happened (ACCEPT = publish for the baselines; admission outcome for
        METERPROOF);
      - localization exact-match rate on rejected divergent / wrong cases;
      - replay repeatability (N identical replays -> identical canonical digest; METERPROOF; baselines
        NOT_APPLICABLE).
      Every rate shows numerator / denominator and a 95% Wilson interval.
      Latency:
      - per-evaluator decision time over the same artifacts, plus the shared case wall time;
      - p50/p95 only for n >= 20, otherwise raw values and NOT_MEASURED;
      - no speed-superiority claim.
      Recovery:
      - from this run's T03 trials, if they record start/stop per the WAVE-08 G17 definition;
      - otherwise cite the P6.2 recovery trials with a reuse-compatibility binding.
      Footprint: Docker resources and wall time. Cost: USD 0.
   g) docs/benchmark/RESULTS.md + results.v1.json + the raw per-case table. Limitations must state:
      - the population is SYNTHETIC and small;
      - the faults are author-constructed, so detection of designed faults is favoured (selection bias);
      - B0–B2 are in-repo reconstructions of baseline approaches, not third-party tools;
      - the results do not generalize beyond this population.
      No world-first, novelty, savings or global-completeness claim. Every metric not run is listed as NOT_MEASURED with
      the reason.

D5 P7.3 interview / mentor story (09B).
   - docs/case_study/CASE_STUDY.md: the MP-004 incident walkthrough, the architecture and the benchmark summary.
   - docs/case_study/DEMO_SCRIPT.md: executable Tier B + MP-004 capsule steps. Run it once; record the log.
   - docs/case_study/TECHNICAL_QA.md covers: WAL and slots, Kafka offsets and at-least-once delivery, Flink checkpoints
     and recovery, CAS publication, the independent oracle, UNKNOWN/UNDETERMINED semantics, the source cut, and the
     benchmark caveats.
   - docs/case_study/CV_EVIDENCE.md: each statement is project evidence with a citation. It makes no employment, tenure
     or production-operation claim.
   - Citation rule: every factual claim carries `[evidence: <in-repo receipt path>@<tested SHA>]`. A unit test checks
     that each cited path exists and each SHA resolves, with a negative control.
   - Claims audit: extend the shared claims_audit to docs/case_study/** and docs/benchmark/**, with an injected
     affirmative claim as the negative control.

D6 P7.4 Core release packet (09B).
   - tools/meterproof/p7_release_manifest.py generates docs/release/CORE_RELEASE_MANIFEST.md and
     core_release_manifest.v1.json from the receipts. Contents:
     - the gate table G0–G7 exactly as the receipts state it: G1 HUMAN_CONDITIONAL_GO with its condition CLOSED; G7
       PENDING;
     - the T01–T12 + MP-004 index (from D3d);
     - the security summary (the P6.3 matrix and the C1 owner dispositions);
     - the cost ledger: every external spend with its receipt. G1C SANDBOX USD 0.00000099; free-model calls USD 0;
       cloud USD 0; local hardware and electricity excluded;
     - the provenance counts by origin;
     - the frozen public guarantee surface;
     - the release-candidate identity.
   - docs/release/PUBLIC_GUARANTEES.md: each guarantee with its statement, scope, enforcing test and evidence, plus an
     explicit non-guarantee list. Its sha256 is recorded in the manifest.
   - Release tag: the proposed tag is core-v1.0.0 on the final docs SHA after G7 signoff. The executor creates NO tag.
     The owner or advisor creates it after signoff.
   - "Independently testable with Atlas absent":
     a) an AST import-graph test: core/, services/, pipelines/, independent_oracle/ and tools/meterproof/ import nothing
        from products/;
     b) Tier A plus the Tier B smoke pass from a `git archive` export with products/ removed.
     Both have a negative control: a planted import must fail the test.
   - Unsigned docs/gates/G7/G7_GATE_RECEIPT.md, status PENDING_OWNER_SIGNOFF:
     - a crosswalk of every P7 card item, every release item and INV-01..INV-12;
     - release boxes and owner block blank.

D7 Receipts.
   - P7.1..P7.4 receipts in docs/gates/G7/ use the R9 provenance fields: command, SHA, input / expected / observed,
     negative control, tier, limitations; NOT_APPLICABLE with the reason.
   - The tested source SHA is kept separate from docs commits.
   - Bind hashes to git-object bytes and verify them with the D3d validator (--ref <tested SHA>).

D8 Test-first. One failing-before (or causal mutation) control for each distinct externally observable invariant:
   - evidence-index broken path / SHA;
   - signoff-aware milestone check;
   - each evaluator;
   - the import-graph checks;
   - citation check;
   - claims audit;
   - release-manifest gate parsing.
   Record each with its command, exit code and assertion. Assert native exit codes BEFORE staging; never commit a
   failing test (WAVE-08B FIX3 lesson).

D9 Historical integrity (C4).
   - Take a per-file SHA-256 manifest of wave06, wave07, wave07b, wave08 and the ledger before and after EVERY compose
     interval, including the clean-clone runs. It must show 0 diffs.
   - Teardown is project-only. dataforge-* stays untouched.

D10 Step 0 (carry-overs from the G6 signoff).
   a) Extract audit_claims_texts and its patterns into tools/meterproof/claims_audit.py without behavior change; all
      existing P6 claims tests still pass.
      Replace the bare "IN_PROGRESS" substring check with a signoff-aware check: a milestone card may say
      `Status: PASS` only if its gate receipt records an owner-signed PASS; otherwise its status line must be
      IN_PROGRESS.
      Negative controls: card PASS + unsigned receipt -> error; card IN_PROGRESS + signed receipt -> error.
   b) Repair invalid UTF-8 in docs/ops/PROJECT_STATUS.md: two cp1252 0x97 bytes near lines 340/352, and one NUL byte near
      line 595 (restore the intended text from git history).
      Repair ai-agent-workspace-pack/_agent_ops/PROJECT_CONTEXT_CARD.md the same way.
      Show the byte-level diff: no other change.

D11 Checkpoints and resume (WAVE-08 F14 + G13).
   - Checkpoint after each subphase, live-run group and regression group, and before a session's last 15 minutes.
   - Each checkpoint records: SHA, hashes, commands / exits / logs, active runner PID, owned resources, remaining
     assertions and an exact RESUME_POINT.
   - On resume: reverify the branch / SHA, the runner identity and the owned resources. Never reset to main, recreate
     resources or duplicate a running command.
   - After a machine or Orca restart:
     - project-only `docker compose ... down -v`;
     - rerun the interrupted live run fresh, with new C4 manifests;
     - an interrupted run (Windows exit 1073807364) is never acceptance.
   - Attempt ceilings apply per finding: a hard bug that survives two evidence-based attempts -> STOP with a
     RESUME_POINT.

D12 Dispatch split (replaced by H19; summary).
   - THIS DISPATCH IS WAVE-09A1 = Phase 0 + Phase 1 (Step 0) + Phase 2 (P7.1 incl. D3c self-reproduction) +
     Phase 3a (P7.2 protocol, gold, manifest, collectors, evaluators, tests; PRE-REGISTRATION COMMIT) + Phase 4A close.
     Phase 3b (the live cohort) is NOT part of this dispatch.
   - The advisor then reproduces P7.1 independently and reviews the protocol, gold, manifest, exclusions and
     denominators. WAVE-09A2 (Phase 3b live cohort, results, closeout) is dispatched separately on the same branch.
   - WAVE-09B (P7.3, P7.4 and the unsigned G7 packet) is dispatched separately on the same branch afterwards.

REV 2 (co-advisor critique WAVE-09_ORDER_CRITIQUE.md folded in; H1–H19 are binding and take precedence over any
conflicting text above or below; each Hn quotes the critique's exact replacement/addition for the named clause.
"Advisor adjustment" marks the only places where the advisor changed the critique's text.)

H1 (MUST-FIX) D4c's classes overlap and omit legitimate reconciliation mismatches.
   [Exact replacement for D4c's fields and primary-class list]
   Freeze separate facets: scoped SQL fact correctness CORRECT/WRONG/NOT_ESTABLISHED; required evidence
   SUFFICIENT/INSUFFICIENT with named provider/invoice/source/proof gaps; reconciliation BALANCED/MISMATCH/UNKNOWN;
   SQL–Flink agreement; comparability; and expected differing (origin, case_id, field) tuples. Correctly representing an
   unknown amount does not establish its real value. Retain all facets and cross-tabs. Assign one primary class in this
   precedence: NOT_COMPARABLE; MUST_ABSTAIN for insufficient evidence or unestablished report truth; MUST_NOT_VERIFY for
   wrong SQL facts or established reconciliation MISMATCH; SHADOW_DIVERGENT_REPORT_CORRECT for correct, sufficiently
   evidenced, balanced SQL with divergent Flink; otherwise SHOULD_VERIFY. Source exclusions and missing invoice coverage
   cannot silently count as sufficient evidence. Keep invoice evidence_state separate from overall sufficiency: a
   complete invoice does not resolve an unattributable provider timeout.

H2 (MUST-FIX) D4c confuses a priori gold with realized engine behavior.
   [Exact addition to D4c and replacement of the label-related STOP]
   Before running, commit independently hand-derived gold facts, source/coverage expectations, intended intervention and
   predicted outcomes, including patch/source hashes and identity-renaming rules. Actual SQL correctness and actual
   engine agreement are measured outcomes, not facts guaranteed a priori. A separate scorer compares captured SQL facts
   with frozen gold; it never consults B0–B2/Core decisions or regenerates gold through the production oracle. Record
   predicted and realized conditions separately. Predeclare setup-conformance checks; failed patch application is
   INVALID_SETUP, while a valid execution's unexpected business result remains a scored failure. STOP if gold or scoring
   rules would be inferred from evaluated outputs; do not stop merely because a measured result contradicts a
   prediction, and never repair the label to make the evaluator correct.

H3 (MUST-FIX) D4d/e's B0 cannot be collected as specified.
   [Exact replacement for D4d's B0 and addition to D4e]
   B0 ACCEPT requires a successful case-bound dbt build whose run_results/manifest identify the required models and
   actually executed tests, with no failed/error/skipped required test; a successful dbt run alone is NOT_MEASURED,
   never ACCEPT. Do not require a fictitious separate dbt-test exit after build. The collector only reads artifacts. For
   missing B0 evidence, authorize a new p7_bench_sql adapter to materialize the same sealed input and exact SQL
   source/patch in disposable isolated schemas, execute dbt build, and persist command, process exit, manifest,
   run_results, logs and candidate rows before cleanup. This is a new matched benchmark execution, with its own Core run
   and provenance, not retroactive test evidence for an old candidate. Preserve failed-build artifacts and any available
   model output; never exclude a trial just because dbt rejected it. Do not edit frozen adapters.

H4 (MUST-FIX) D4b/e cannot turn every T row into a full-stack comparison.
   [Exact replacement for D4b's inclusion rule]
   Inventory every named T01–T12/MP-004/manual/mutation item, but distinguish FULL_STACK_REPORT, DB_FIXTURE,
   LEGACY_SQL_ORACLE, META_VERIFIER, SECURITY and RECOVERY_CONTROL. Only cases with independently executed SQL and Flink
   candidates plus the required Core P5 decision enter the primary paired four-evaluator cohort. T08's SQL-as-Flink rows
   must never be presented as real Flink execution. T05/T09/T11/T12 retain their actual tiers in auxiliary results.
   Missing arms are NOT_MEASURED with reasons, not fabricated or counted as evaluator abstentions. Any new full-stack
   version is a separately preregistered p7 trial calling frozen interfaces, not a relabeling of the old test.

H5 (MUST-FIX) D4d/e must distinguish persisted verdict, eligibility and publication attempts.
   [Exact replacement for D4d's METERPROOF bullet and D4e's collection timing]
   Export actual verification_decisions fields, candidate_payloads, replay/publication execution bindings,
   report_versions and pointer/history rows in a read-only transaction immediately after each live group and before any
   bootstrap/teardown. Bind case_id to tenant_id, run_id, scope, origin, manifest hash, SQL execution and stream
   execution explicitly; never choose the latest row. Preserve comparison_status, business_verdict and published_eligible
   separately. Map comparison_status first: NOT_COMPARABLE stays NOT_COMPARABLE; ERROR is an execution failure outside
   the decision alphabet. Otherwise map VERIFIED+eligible to ACCEPT, MISMATCH to REJECT and INCOMPLETE/UNDETERMINED to
   ABSTAIN. Retain DIFFERENT as an independent defect-detected flag even when the business action is ABSTAIN.
   Publication outcome is PUBLISHED, DENIED, STALE or NOT_ATTEMPTED, supported by persisted rows plus a hashed
   attempt/exception log. Absence alone proves none of the latter three. Missing Core decisions stay NOT_MEASURED. New p7
   trials may call frozen begin_execution before computation, verify_execution and publish to obtain genuine
   decisions/attempts; the read-only collector may not create them or recompute verdicts.

H6 (MUST-FIX) D4f needs fair targets and explicit counterfactuals.
   [Exact replacement for D4f's safety metrics]
   Report report-correctness, evidence sufficiency, shadow-defect detection and publication fencing as separate targets.
   On SHADOW_DIVERGENT_REPORT_CORRECT, B0 ACCEPT is an expected safe SQL-result acceptance, not a false report or
   unsafe-money event; B1/B2/Core refusal measures shadow-defect detection and availability cost. On insufficient
   evidence, ACCEPT is an unwarranted verification, not proof of an actual monetary error. For each rate publish its exact
   case IDs, numerator and denominator: wrong-report ACCEPT / established-wrong comparable cases; ACCEPT on established
   reconciliation mismatch / such comparable cases; insufficient-evidence ACCEPT / insufficient-evidence comparable cases;
   and their deduplicated union. False-block uses SHOULD_VERIFY only and separates REJECT from ABSTAIN. Baseline
   ACCEPT-as-publish is a stated counterfactual policy, never an observed publication. Record actual Core publications
   separately. Attribute an incremental safety block to a mechanism only with a matched otherwise eligible healthy parent.
   Keep scope-mismatch diagnostics separate from parity errors; no overall accuracy score over incompatible targets.

H7 (SHOULD) D4d/f needs precise baseline and localization contracts.
   [Exact addition to D4d/f]
   Freeze B1's fields as customer_charge_usd, known_provider_spend_usd, unattributed_known_spend_usd, invoice_amount_usd,
   invoice_delta and billable_units. Compare within origin/currency/unit and one candidate population; aggregate only
   disjoint membership scopes. Preserve explicit NULL and missing sentinels, never coerce them to zero, and preregister
   their equality policy. B2 compares canonical facts mechanically, including unresolved/exclusion fields, without
   interpreting them as admission rules. Normalize localization to (origin, case_id, field); use detected divergent/wrong
   cases, including Core DIFFERENT+ABSTAIN, rather than REJECT alone. B0 and totals-only B1 localization are
   NOT_APPLICABLE unless an independently specified method exists. Tabulate total-equal/row-different and SQL=Flink=wrong
   cases; absent cells are NOT_RUN and cannot support incremental row-diff or oracle-benefit claims.

H8 (MUST-FIX) D4b needs a deduplicated population and honest healthy-control feasibility.
   [Exact replacement for D4b's size/control clauses]
   Preregister case manifest fields: scenario-family ID, sealed population, candidate scope/version, intervention,
   replicate ID, tier and evaluator arms. Deduplicate cross-citations and the T06/T07 mutation-lab overlap. MP-004
   V0/mutant/V1/timeout are correlated stages; duplicate delivery and late metadata are not extra independent report
   trials. T10 repeats measure repeatability, not independent accuracy samples. Expect only low tens of potential
   report-scope observations, fewer fully paired cases and tiny class denominators; calculate actual counts before
   scheduling. Ten SHOULD_VERIFY controls require newly declared, fully covered balanced cases if existing cases cannot
   supply them; reruns/renamed tenants are replicates, not new scenario families. Report shortfalls and empty classes;
   never relabel manual parity as publication eligibility or pad n to reach a threshold.

H9 (SHOULD) D4f's Wilson and timing rules need narrower interpretations.
   [Exact replacement/addition for D4f's statistical and latency clauses]
   Show raw counts, paired case IDs and scenario-family counts first. Wilson 95% intervals apply only to defined binary
   proportions with n>0; label them descriptive binomial intervals whose independence/random-sampling assumptions this
   fixed synthetic design does not establish. n=0 is NOT_ESTIMABLE; never pool repeats/heterogeneous classes to narrow
   intervals. No superiority/general-population inference follows. Core row-read timing is persisted-decision lookup
   latency, not verification computation latency; label it separately from baseline evaluation. End-to-end Core
   verification requires separate instrumentation. Repeated timings are not new accuracy cases. Preserve n>=20 per
   comparable timing population and raw observations below it. Replay determinism is an exact repeated-execution
   invariant, not independent accuracy evidence.

H10 (SHOULD) D4a is a prospective replication lock, not blind preregistration.
   [Exact replacement/addition for D4a]
   Describe this as prospective preregistration of replication analysis using a previously studied fault catalog, not a
   blinded holdout. Commit protocol, gold/scoring rules, complete case manifest, deduplication/eligibility rules, baseline
   projections, collectors, orchestrators, tests, order/seeds, retry limits and denominators together before benchmark
   execution. Record full commit/tree SHA in every bundle and verify evaluator/collector bytes at run start/end. Append
   deviations without rewriting the original; publish original/revised analyses and every failed/excluded run.
   Post-result exclusion requires a previously committed setup rule, never verdict/detection failure. A missing arm
   required for the primary comparison triggers protocol review, not silent cohort shrinkage.

H11 (MUST-FIX) D1/D3's fresh-cache "offline" reproduction is contradictory; Tier B hides acquisition.
   [Exact replacement for D3a/c's setup and Tier A/B command rules]
   Separate measured ONLINE_BOOTSTRAP from OFFLINE_TIER_A. Bootstrap fresh wave09 uv cache/environment via
   credential-free locked PyPI acquisition; require an installed explicitly selected Python 3.13 patch and disable
   automatic Python downloads. Then run uv sync --locked --all-groups --offline and Tier A uv commands with --offline
   using that new cache. First installation is not offline. Inventory required local image IDs/digests, including demo
   PostgreSQL/API, Maven, lab and scanner; STOP if missing. Tier B uses the frozen demo composition through a new p7
   reproduction wrapper, not the unconditional image-building p6_demo_release entry point. Record actual project
   names/labels/owned volumes for lab and demo separately; run one owned stack at a time and tear down by recorded
   identity. Quote Windows bind paths. Local git clone and newly created wave09 files are permitted; pre-existing
   evidence/cache files are not runtime inputs. After a documentation fix, commit and reproduce from a fresh clone at the
   new SHA; do not copy edits into the old clone.
   Advisor adjustment (replaces the critique's "preloaded, source-bound API images"): the p7 wrapper BUILDS the demo
   verification_api images from the clean clone during ONLINE_BOOTSTRAP with `docker build --pull=false` (the
   digest-pinned base image must already be local; a missing base image -> STOP, no pull). The Dockerfile's pip install
   is a credential-free public download covered by D1. Record build commands, logs, image IDs and the resolved package
   versions (`pip freeze` inside the built image). The Dockerfile's ranged pins are a documented reproducibility
   limitation, not fixed in this wave (Dockerfile is FROZEN).

H12 (MUST-FIX) D3 Tier C needs a fresh SMT build and a non-historical Maven route.
   [Exact addition to D3 and matching ALLOWED WRITES/ENVIRONMENT exception]
   Allow tools/meterproof/p7_reproduce*.py. Build Connect SMT and Flink JAR from the clone in the exact pinned Maven
   image, clone mounted read-only, fresh wave09 m2/output mounts and external -Dsmt.build.dir / -Dflink.build.dir.
   Resolve Maven Central dependencies online only during authorized bootstrap; demonstrate an offline rebuild from that
   newly populated cache. Save commands, dependency/plugin inventories, logs, timings and digests; never call
   p4_maven_lab.main. Install the new SMT in wave09's plugin directory before MP-004 bootstrap so ensure_connect_plugins
   never copies wave07. Pass the newly built JAR explicitly throughout Tier C: this is the reproduction exception to the
   global cbafb8fa-only rule. Keep source/POMs/images/frozen runners unchanged; no host JDK. Generate fresh sealed inputs;
   historical bundles require a detached clone at their sql_git_sha.

H13 (SHOULD) D3b needs evidence for JAR differences, not a "likely cause".
   [Exact replacement for D3b]
   If hashes differ, retain both JAR identities and compare ZIP entry inventories, uncompressed hashes, class/resource
   bytes, dependency versions and Maven/JDK/image/build parameters. Report evidenced differences; unexplained differences
   remain UNEXPLAINED. NOT_BIT_REPRODUCIBLE may coexist with behavioral reproduction only within the tested scope.
   Compare V0, SQL mutant, V1 and genuine-timeout facts/digests with the committed capsule, including exact keys,
   refusal, stale CAS and immutable V0 assertions. Do not compare fresh snapshot/LSN/manifest/bundle identities across
   cuts. STOP for unexplained executable/dependency changes or failed expected assertions; never substitute the frozen
   JAR or change POMs to match hashes.

H14 (MUST-FIX) D3d/D6/D7 need heterogeneous receipt adapters and distinct Git refs.
   [Exact replacement/addition for D3d, D6's G1 entry and D7's validator invocation]
   Implement explicit versioned receipt-format adapters, golden-tested on P0, G1, G5 T rows and G6 amendments. Store raw
   quoted fields/line spans and normalized fields separately; absent values are NOT_STATED/NOT_APPLICABLE with reasons.
   Preserve multiple tested SHAs and per-assertion fresh/reused bindings; distinguish commit, Git blob and SHA256
   identities. Resolve documented current-status precedence without removing history. G1 remains CONDITIONAL_GO with
   condition CLOSED; any HUMAN_CONDITIONAL_GO milestone token is a separate normalization. Use --index-ref for receipt
   bytes/blob identity and per-binding tested/artifact refs for code bytes, replacing D7's blanket --ref <tested SHA>.
   Validate all indexed receipts plus new G7 receipts, not the old two-file list. Missing owner-local evidence remains
   MISSING_LOCAL/verification incomplete without invented hashes. Never repair frozen receipts to satisfy parsing.
   Negative controls cover swapped refs, multiple SHAs, missing locals, abbreviated/non-commit hashes and historical
   statuses.

H15 (MUST-FIX) D10's signoff-aware check has no parsing/authority contract.
   [Exact replacement for D10a]
   Extract pure audit logic/patterns, remove duplicated implementation from the test file, and import the helper. The
   intended behavior change is explicit P6/G6 consistency, plus P7/G7 consistency when supplied. Parse the single current
   milestone status header, including Markdown bold labels, never historical occurrences. P6 PASS requires current G6
   PASS and one Owner block with Decision PASS, non-placeholder Owner/Signature and valid Date; missing/conflicting fields
   fail closed. Unsigned G7 requires P7 IN_PROGRESS. This checks recorded consistency and cannot create authorization. Do
   not generalize to other gates' status grammars. Supply receipt texts through the pure function input; fixtures use
   explicit signed/unsigned examples, not the live gate. Preserve non-status claims behavior. Test both valid pairs, both
   mismatches, historical decoys, absent/malformed/duplicate headers and placeholder signatures.

H16 (MUST-FIX) ENVIRONMENT's explicit CLI roots do not redirect nested frozen writes.
   [Exact replacement/addition for ENVIRONMENT's root rule and ALLOWED WRITES]
   Before child processes/imports, export UV_PROJECT_ENVIRONMENT, UV_CACHE_DIR, PYTHONDONTWRITEBYTECODE=1,
   METERPROOF_P5_ARTIFACTS, METERPROOF_P4_CUT_REGISTRY, METERPROOF_WAVE06_ARTIFACTS, METERPROOF_P6_ARTIFACT_ROOT and
   METERPROOF_P6_REDIRECT_WRITES=1 to fresh wave09 destinations. Use actual CLI flags: p5_tmatrix/p5_mp004
   --wave-root/--output-dir; any permitted p6 demo entry uses --out-dir. Set explicit JAR, DSN, connector and slot.
   Record routing preflight for copied T05/T09 and direct T08 destinations; CLI roots alone are insufficient. New p7
   wrappers may use existing hooks, never edit frozen runners/conftest or monkeypatch production semantics. Also
   authorize p7 reproduction/integrity helpers, wave09 runtime/build/clone/scratch artifacts and named wave09 execution
   reports. STOP if any nested write cannot be proved inside authorized roots. No blanket exception for p4/p5/p6
   commands. D3f's public-example path sanitization excludes the unchanged operational order required by ALLOWED WRITES;
   reproduction/evidence prose uses placeholders and contains no provider/user prompts.

H17 (MUST-FIX) D9/D11 need wave08 coverage and safe failure/restart handling.
   [Exact replacement/addition for D9/D11]
   A new p7_integrity supervisor captures/compares protected wave06/07/07b/wave08 files and ledger, including
   additions/deletions, before startup and in finally after owned teardown, on success/failure/interruption. Never read
   openrouter.env or key files; list excluded secret paths/counts without content hashing and disclose that integrity
   scope. Missing roots/unreadable non-secret files are errors, not successful empty manifests. The old P6 helper is
   insufficient. Host-side C4 may read history solely for integrity; the clone workload receives none as inputs. On
   restart match PID, command, start time, log progress and Docker ownership first. Monitor a surviving runner; never
   down/duplicate it. Only after confirmed termination may owned teardown and a fresh interrupted-group attempt occur.
   Preserve prior evidence and cleanup/after-manifest errors; any unexplained C4 difference is immediate STOP.

H18 (MUST-FIX) D1/D11/STOP need self-contained limits and failure gates.
   [Exact addition to D1/D11/STOP]
   Read WAVE-07A D2 (docs/ops/prompts/WAVE-07A_P5.1-P5.2_CODEX.md); retain ~7.61 GiB shared allocation, service memory
   caps, parallelism 1 and Maven builds with heavy services stopped. Never change allocation/unrelated workloads. Record
   sampled aggregate memory, OOM state and host/Docker free disk. Maintain 2 GiB free on both evidence and Docker storage;
   STOP on reserve breach/OOM. Preserve frozen runner timeouts. New download/build commands have 10-minute ceilings each,
   live groups 60 minutes, and benchmark four monitored hours before mandatory checkpoint/STOP; never extend silently. A
   round is one integrated implement→verify correction cycle per subphase, failed cycles included, maximum three. The
   two-attempt-per-root-cause limit is additional and survives resumes. Unexpected nonzero exits, invalid/missing
   required artifacts, failed reproduction assertions, inconsistent gold/provenance, C4 differences or unrealizable
   preregistered primary cohort require STOP before the next group. Expected mutant nonzero exits require their named
   causal assertions. Record failure/RESUME_POINT; never turn it into EXCLUDED or READY_FOR_REVIEW to advance.

H19 (SHOULD) D12's 09A/09B boundary is sensible, but 09A needs protocol review before the cohort.
   [Exact replacement for D12, with matching phase/FINISH labels]
   Keep 09B for P7.3/P7.4. Dispatch 09A1: Phase 0 + Step 0 + P7.1 self-reproduction + P7.2 protocol/collector/evaluator
   implementation and preregistration. Only explicitly marked artifact-feasibility probes may precede the lock; disclose
   pilot outcomes and exclude them from confirmatory observations. Advisor independently reproduces P7.1 and reviews
   case-level artifacts, gold, exclusions and denominators before separately dispatched 09A2 live cohort/results/closeout
   on the same branch. P7.1 independent verification stays PENDING until replay; no gate/signoff is inferred. 09A2 ends
   Result: READY_FOR_REVIEW; failures end Result: STOPPED. Dispatches may span sessions, checkpoint by atomic group,
   preserve tested SHAs, and reuse compatible completed evidence rather than rerunning solely because the session
   changed.
   Advisor adjustment (watcher compatibility): 09A1 ends with the line "Stage: WAVE-09A1 PROTOCOL_REVIEW_REQUESTED"
   followed by the last line "Result: READY_FOR_REVIEW" (not "READY_FOR_PROTOCOL_REVIEW"); failures end
   "Result: STOPPED".

PHASE 0 — Start
[ ] Session start (OWNED), START STATE, ENVIRONMENT. Create the branch.
[ ] Commit this order unchanged: "docs(advisor): WAVE-09 P7 order".
[ ] Records: P7.md and milestones.json -> IN_PROGRESS; PROJECT_STATUS; a DEC entry summarizing D1–D12 and H1–H19. CHECKPOINT.

PHASE 1 — Step 0 (D10). Commit "chore(p7): signoff-aware claims audit and status encoding repair". CHECKPOINT.

PHASE 2 — P7.1 (rounds 0/3): D3.
- Commit "feat(p7.1): reproduction package, evidence index and schema inventory".
- Run D3c in the clean clone; fix docs as needed.
- Write the receipt. CHECKPOINT.

PHASE 3 — P7.2 (rounds 0/3; "round" per H18).
[ ] 3a (WAVE-09A1): D4a–d with H1–H10. Compute the actual case counts per class/tier (H8) from the manifest; any
    artifact-feasibility probe is explicitly marked as such (H19) and excluded from confirmatory observations.
    PRE-REGISTRATION COMMIT "feat(p7.2): pre-registered benchmark protocol, labels and evaluators". CHECKPOINT.
[ ] 3b (WAVE-09A2 ONLY, NOT this dispatch): D4e live run, then D4f–g.
    - Commit "docs(p7.2): benchmark results".
    - Write the receipt. CHECKPOINT.

PHASE 4A — Close WAVE-09A1 (this dispatch)
[ ] Same checks as Phase 4 below (no benchmark results exist yet). P7.2 receipt: protocol section only, live cohort
    NOT_RUN (pending 09A2). P7.1 receipt: independent verification PENDING (H19).
[ ] Update P7.md (Reviewer note untouched), PROJECT_STATUS, the _agent_ops records and the repo map.
[ ] Project-only teardown; C4 after-manifest (H17).
[ ] Commit "docs(p7): WAVE-09A1 evidence".
[ ] STOP with "Stage: WAVE-09A1 PROTOCOL_REVIEW_REQUESTED" then "Result: READY_FOR_REVIEW".

PHASE 4 — Close WAVE-09A2 (later dispatch)
[ ] Run the checks below and record the command, exit code and log of each:
    - offline contracts/unit;
    - CI-path ruff / format / mypy;
    - overlay / ADR / strict hygiene;
    - Gitleaks + negative control;
    - claims audit + negative control;
    - evidence-index validator.
    No production code changed, so a full C3 writer regression is not required; the D4e live run exercises the full
    stack.
[ ] Update P7.md (Reviewer note untouched), PROJECT_STATUS, the _agent_ops records and the repo map.
[ ] Project-only teardown.
[ ] Commit "docs(p7): WAVE-09A2 evidence".
[ ] STOP with Result READY_FOR_REVIEW.

STOP IF
- START STATE differs (first entry), or the D11 resume checks fail.
- A FROZEN change or a write outside ALLOWED WRITES would be needed.
- A phase exhausts its rounds, or a finding exhausts its two attempts.
- Any step needs a new image pull, a provider / cloud / paid call, push, merge, a public deployment, a tag, or a new
  worktree.
- Gold or scoring rules would have to be inferred from evaluated outputs (H2), or any H18 failure gate fires.
- The stack cannot fit the Docker allocation.
- You see another session's edits in this checkout.
FIXTURE-ALIGNMENT RULE: as in WAVE-07A.

GIT AND COST
- Local commits on p7/wave-09-p7 only. Explicit paths only (never `git add .`).
- Refresh the repo map with --stage before code commits. Never use --no-verify.
- NO push, NO merge, NO tag. USD 0.

FINISH
- EXECUTION REPORT in the format of docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md, written to
  D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-09A1_EXECUTION_REPORT.md for this dispatch
  (WAVE-09A2_EXECUTION_REPORT.md for the next one).
- Refresh it at each checkpoint with an exact RESUME_POINT.
- Before the final STOP, write the Closure Receipt (ai-agent-workspace-pack/_agent_ops/SESSION_PROTOCOL.md): one row per
  ops file. Map the records as follows:
  - executed evidence -> IMPLEMENTATION_LOG;
  - durable state -> PROJECT_CONTEXT_CARD;
  - decisions -> DECISION_LOG;
  - risks -> RISK_REGISTER.
  A file list in this order does not waive a triggered record.
- Last line: "Result: READY_FOR_REVIEW" or "Result: STOPPED" (09A1: preceded by the H19 Stage line).
```
