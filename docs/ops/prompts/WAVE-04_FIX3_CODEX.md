# WAVE-04 FIX3 — close the FIX2 review MINORs, refresh G2 (Codex work order)

Advisor, 2026-12-02. Source: `docs/ops/reviews/WAVE-04-FIX2_REVIEW.md` findings N1–N5. Small, one fix phase plus the
final rerun. Keep changes minimal; no refactors.

```text
@start-here Execute METERPROOF WAVE-04 FIX3 exactly as written below.

You are the executor and the only writer. Claude Code is the advisor; Dat (owner) signs gates.
Work autonomously to the end or a STOP condition; do not ask for confirmation between phases.

REPO / BRANCH
Repo root: D:\DATA_ENGINEER\METERPROOF\Meterproof. Stay on p2/wave-04-p2.1-g2. No new branch or worktree.

START STATE (anything else -> STOP and report)
- HEAD bc31858 on p2/wave-04-p2.1-g2.
- Uncommitted: exactly docs/ops/reviews/WAVE-04-FIX2_REVIEW.md, docs/ops/reviews/G2_GATE_REVIEW.md (modified) and
  docs/ops/prompts/WAVE-04_FIX3_CODEX.md.
- No meterproof containers/volumes; Docker reachable (start Docker Desktop, wait up to 5 minutes).

ENVIRONMENT: identical to docs/ops/prompts/WAVE-04_FIX2_CODEX.md (UV_CACHE_DIR, UV_PROJECT_ENVIRONMENT, MYPY_CACHE_DIR
under D:\DATA_ENGINEER\METERPROOF\.meterproof\, PYTHONDONTWRITEBYTECODE=1; uv may sync the LOCKED set from PyPI).
Never read D:\DATA_ENGINEER\METERPROOF\.meterproof\openrouter.env or any key file.

SKILLS: Tier 0 as in FIX2; Tier 1 bug-fix-team/SKILL.md, meterproof-architecture (N1, N3), meterproof-evidence (N2),
meterproof-differential-replay (N4, N5), meterproof-failure-drills (final rerun). Report every skill file read.

DECISIONS (pre-approved; a real conflict with a frozen contract or revision 0002 -> STOP)
E1 (N1) Revision 0004 upgrade(): before creating the index/triggers, take ACCESS EXCLUSIVE locks on source_receipts and
   provider_attempts and raise with the message
   "0004 requires one attempt and one PROVIDER receipt per provider generation: resolve conflicting links first"
   if (a) any (provider_id, provider_account_ref, provider_generation_id) maps to more than one distinct
   (tenant_id, provider_attempt_id) across source_receipts UNION provider_attempts (non-null attempt), or (b) any such
   key has more than one source_kind='PROVIDER' receipt. Never mutate or delete evidence. Test: populated 0003 DB with
   the A1 sequence -> upgrade fails with the message; clean upgrade/downgrade still works.
E2 (N2) _reconcile_unknown_attempts (and the register side): validate every provider_attempt_id is a non-empty str
   BEFORE building sets; anything else -> AdapterError(INVALID_SNAPSHOT). Tests: list, dict, empty string, null on both
   the APP-observation side and the register side.
E3 (N3) Two DB-level tests: (a) receipt G->X where attempt X has a NULL generation and no provider_observation exists,
   then a direct INSERT of attempt Y with generation G -> PROVIDER_GENERATION_ATTEMPT_CONFLICT; (b) worker: a
   UniqueViolation on a constraint other than uq_provider_observation_generation leaves the job retryable (not DEAD,
   attempt count 1). These cover existing code, so test-first is shown by a logged mutation run instead: run each test
   once with the guarded behavior disabled (drop trg_attempt_receipt_generation_link in the test DB for (a); force the
   DEAD branch for (b)) and record that it FAILS; do not commit the mutation.
E4 (N4) stg_price_policies must evaluate its guards even when no policy row matches: keep one output row per manifest
   when selected is empty (e.g. manifest cross join validation left join selected on true) so policy_selection_guard
   divides by zero; frozen_price_policy_guard must also fail on the empty case. dbt negative control: a self-consistent
   manifest whose price_policy_version has no price_policies row -> dbt build fails with "Database Error in model
   stg_price_policies" and "division by zero" (show it is accepted silently on the unfixed model first). Existing
   positive dbt build and counts must still pass; report new model/test counts.
E5 (N5) tests/e2e/test_p2_vertical_slice.py: sql_git_sha = `git rev-parse HEAD` at test start; fail with a clear
   message if `git status --porcelain --untracked-files=no -- pipelines/dbt tools/meterproof` is non-empty. Update any
   expectation that depended on the old constant and record old -> new. The E2E must run on committed code.
E6 NITs are records only: add to the P2.3/P2.4 receipt limitations (dbt --vars override of the correction literal;
   INVOICE_CSV_v1.md lacks a link to EXCEPTION_CODES.md; no two-connection race tests). Do not edit contracts.

TEST-FIRST RULE: for E1, E2, E4 and E5 show the new test failing on the unfixed code (command, exit code, failing
assertion) before the fix; E3 uses the logged mutation run.

PHASE 0
[ ] Session start (OWNED), START STATE, ENVIRONMENT.
[ ] Commit the three advisor files unchanged: "docs(advisor): WAVE-04 FIX2 review, FIX3 order".

PHASE 1 — fixes (rounds 0/3)
[ ] E1–E5 with tests, test-first evidence, scoped ruff/format/mypy.
[ ] P2.2/P2.3/P2.4 receipts: FIX3 section each (+ E6 limitations). Tester V2.
[ ] Commit "fix(p2): FIX3 migration precheck, adapter id types, policy zero-row guard, E2E code sha" (explicit paths,
    repo-map refresh with --stage first).

PHASE 2 — final rerun and G2 packet refresh
[ ] From a clean DB, the same set as FIX2 Phase 5: offline contracts/unit; ordered integration suite (incl. the SQL
    rounding test with its DSN); vertical-slice E2E (two fresh-DB baselines + MP-004) on the committed HEAD; dbt build
    counts; project ruff/format, ruff on independent_oracle pipelines, mypy; validator; hygiene; pinned Gitleaks
    history + tree; claims audit with its negative control. Commands, exit codes, counts, log paths, manifest digests.
[ ] Update G2_GATE_RECEIPT.md and G2_READINESS_SELF_CHECK.md with FIX3 evidence. Status stays IN_PROGRESS; owner block
    blank; add "advisor FIX3 review pending". PROJECT_STATUS, P2.md evidence/RESUME_POINT, _agent_ops records.
[ ] Tear down all meterproof containers/volumes. Commit "docs(g2): refresh packet after FIX3". STOP.

FIXTURE-ALIGNMENT RULE: if a precondition fails only because a hand-built test fixture lacks a field the production
code already emits, align the fixture and record it; continue.

STOP IF
- START STATE differs; a fix needs a change to source_receipt.v1, replay_manifest.v1, schema_examples.json, revision
  0002, independent_oracle/** or pipelines/sql_spike/**;
- a phase uses all its rounds without green acceptance;
- any step needs a provider call, key file, cloud, push, merge, branch or worktree.

GIT AND COST
Local commits on p2/wave-04-p2.1-g2 only, explicit paths (never `git add .`). NO push, NO merge. USD 0.

FINISH
EXECUTION REPORT (format: docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md) as your final chat message AND written to
D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-04_FIX3_EXECUTION_REPORT.md. Include a per-E table:
failing-before log | fix commit | passing-after log.
```
