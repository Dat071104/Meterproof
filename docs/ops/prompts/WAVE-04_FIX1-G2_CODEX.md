# WAVE-04 FIX1 → G2 — fix P2.1, finish P2.2–P2.4, draft the G2 packet, two lanes (Codex work order)

> **Status 2026-12-01:** Codex ran this order through P2.1 (commit `daf124a`, advisor APPROVE) and stopped at P2.2 on
> provider identity. Do not paste it again. Continue with `docs/ops/prompts/WAVE-04_RESUME-P2.2-G2_CODEX.md`, which
> uses this order as a source.

Paste everything inside the fence into Codex from the repository root. Running
`D:\DATA_ENGINEER\METERPROOF\login.ps1 -NoPause` with `powershell -NoExit` first also sets the session environment.

This order **replaces** `WAVE-04_FIX1_CODEX.md` (never pasted) and the runner's Phase C/D resume. The rules and
decisions are the same. What is new:
- phase-level checklists, with the executor free to choose how to do each item;
- a second lane for independent work, with a faster test loop;
- a master report update at every checkpoint.

**Pasting approves:**
- F1-D1..F1-D4 (INV-GEN, unchanged from FIX1);
- L-D1..L-D4 (two-lane mode), which replace the single-writer rule of DEC-0006/DEC-0015 for this wave only;
- T-D1 (speed rules) and M-D1 (master report);
- everything WAVE-04 already approves: W4-D1..D11 and its AUTHORIZATION.

**Token cost:** two Lane B writer subagents (adapters, dbt) plus the usual verifiers. Expect roughly 1.3–1.5× the
tokens of a single-writer run, in exchange for running P2.3 and the dbt project alongside P2.1 and P2.2.
**Before pasting:** Docker Desktop is running. There is no provider call, no cost and no push.
**Size: Very Heavy.** The run ends at a STOP, at a subphase that runs out of fix rounds, or with the G2 packet drafted and
unsigned.

```text
@start-here Execute METERPROOF WAVE-04 FIX1->G2 as written below: fix and accept P2.1, then P2.2, P2.3, P2.4 and the
G2 packet, using two lanes where this order allows.

ROLE
You are the executor, root agent and Lane A. Claude Code is the advisor. The owner (Dat) signs gates.
This order authorizes what it and WAVE-04 authorize, and nothing more.

SOURCES (read each one when its phase starts; the stricter rule wins; a real conflict is a STOP)
- docs/ops/prompts/WAVE-04_P2.1-G2_CODEX.md: W4-D1..D11, acceptance per subphase, IN/OUT OF SCOPE, STOP list,
  AUTHORIZATION.
- docs/ops/prompts/WAVE-03-04_RUN_TO_G2_CODEX.md: SELF-REVIEW MATRIX S1-S8, SELF-FIX LOOP, PHASE D (D1-D3).
- docs/ops/reviews/P2.1_REVIEW.md: the P2.1 defect.
Read Tier 0 and each source once. Re-read only after a context reset; resume from CURRENT_TASK.

START STATE (check first; anything else is a STOP)
- Branch p2/wave-04-p2.1-g2 @ 4a74ac2.
- Uncommitted P2.1 work (keep it; never stash, reset or discard it):
  - docs/architecture/ERD.md, docs/milestones/core/P2.md, docs/ops/PROJECT_STATUS.md, docs/gates/G2/P2.1_receipt.md;
  - infra/db/versions/0002_core_schema.py;
  - tests/integration/test_migration_smoke.py, tests/integration/test_db_contract.py.
- Advisor files: docs/ops/reviews/P2.1_REVIEW.md, docs/ops/prompts/WAVE-04_FIX1_CODEX.md (superseded) and this order,
  docs/ops/prompts/WAVE-04_FIX1-G2_CODEX.md.

ENVIRONMENT (as in WAVE-04 and DEV_BOOTSTRAP)
- UV_PROJECT_ENVIRONMENT=D:\DATA_ENGINEER\METERPROOF\.meterproof\venvs\meterproof-p1 (Lane B: ...\venvs\meterproof-laneb).
- UV_CACHE_DIR=D:\DATA_ENGINEER\METERPROOF\.meterproof\uv-cache; mypy cache outside the repo.
- PYTEST_DISABLE_PLUGIN_AUTOLOAD=1; PYTHONDONTWRITEBYTECODE=1.
- Logs go in D:\DATA_ENGINEER\METERPROOF\.meterproof\logs\. dbt target and log paths stay outside the repo.
- Record process exit codes only.
- Before any hygiene run, check that no repo-local .venv/, .mypy_cache/, dbt target/ or logs/ exists.

PRE-APPROVED DECISIONS
F1-D1 INV-GEN. For a generation key K = (provider_id, provider_account_ref, provider_generation_id):
      (a) every provider_attempts row and every provider_observations row that carries K has the same tenant_id. This
          also holds when the observation's source receipt has no attempt link.
      (b) every attempt link for K is the same (tenant_id, provider_attempt_id) pair. The links are the attempt row
          that carries K, and the source receipt's provider_attempt_id (when not NULL) of each observation with K.
      Both trigger branches check (a) and (b) under the existing pg_advisory_xact_lock on K.
F1-D2 Edit revision 0002 in place: it was never committed and holds no data. Change no table, key, index or FK. The
      downgrade keeps working.
F1-D3 Out of scope: whether one attempt may link to two different generations. Record it as an open question in the
      receipt Limitations and in RISK_REGISTER. The tester reports it as an observation, not a FAIL.
F1-D4 Every INV-GEN violation raises SQLSTATE 23505, with distinct messages:
      - (a): "provider generation belongs to another tenant";
      - (b): "provider generation already maps to another attempt".
L-D1 Two lanes. At most two writers at once: Lane A (you) and Lane B (one writer subagent at a time). Read-only
     verifiers (tester, repo_hygiene_reviewer) may run alongside and do not count.
     - Each Lane B task gets its own git worktree, created from the current HEAD when the task starts:
       D:\DATA_ENGINEER\METERPROOF\.meterproof\worktrees\<task>, on local branch p2/laneb-<task>.
       Lane B never touches the main working tree.
     - Lane B writes only its allowlist (L-D2). It commits on its lane branch with explicit paths; these are scratch
       transport commits and skip the repo-map refresh. Its handoff lists: files, commands with exit codes,
       assumptions about Lane A interfaces, open questions.
     - Only you integrate: `git checkout p2/laneb-<task> -- <allowlisted paths>`, review the diff, run the acceptance,
       then commit on p2/wave-04-p2.1-g2 (your commit runs the repo-map refresh).
     - Shared files belong to Lane A only: pyproject.toml, uv.lock, .gitignore, PROJECT_STATUS.md, P2.md, ERD.md,
       receipts, _agent_ops and the master report. Lane B proposes changes to them in its handoff.
     - If Lane B needs something outside its allowlist, it stops and asks you. You decide within this order's scope;
       otherwise it is a STOP.
     - This meets the pack rule "source changes use one serialized writer lane": Lane B writes only in its own
       worktree, on paths disjoint from yours, and only you write into the wave branch, one integration at a time.
L-D2 Lane plan. Acceptance and commits stay strictly in order: P2.1 -> P2.2 -> P2.3 -> P2.4 -> G2 packet.
     - Phase 1 (you: P2.1 fix, verify, commit) || Lane B task p2.3, the adapters (W4-D6).
       Allowlist: core/evidence/**, tests/unit/test_*adapter*.py, tests/fixtures/p2_invoice/**,
       docs/contracts/INVOICE_CSV_v1.md, docs/contracts/EXCEPTION_CODES.md.
     - Phase 2 (you: P2.2 ingest, outbox, worker) || Lane B task p2.4, the dbt project (W4-D8/D9).
       Allowlist: pipelines/dbt/**, tests/integration/test_dbt*.py.
     - Phase 3 (you: integrate and accept P2.3, then P2.4) and Phase 4 (G2 packet, close): Lane B is idle.
     - The p2.3 task needs nothing from the P2.1 fix, so it starts right after Phase 0.
     - The p2.4 task starts right after the P2.1 commit, so its worktree contains revision 0002.
     - p2.4 is the W4-D9 isolated dbt writer, in a fresh subagent. It must not read independent_oracle/,
       pipelines/sql_spike/ or the internals of tools/meterproof/p1_spike.py.
     - Before spawning p2.4, write the manifest/dbt interface into its capsule: the dbt vars, the SOURCE_MANIFESTS
       fields that dbt reads, and the shape of the candidate output. freeze_manifest.py (yours, W4-D7) must conform to
       it. Any change to the interface goes through you.
     - A tester may pre-review a Lane B handoff while you work. Its fixes go back to Lane B before the next Lane B task
       starts.
     - If Phase 1 STOPs, let Lane B finish its current atomic step, keep its branch, and stop.
L-D3 Databases. Lane A uses the default compose project and port.
     - When Lane B needs Postgres, it uses `docker compose -p meterproof-laneb` with METERPROOF_POSTGRES_PORT=54339:
       loopback, the same pinned images, --pull never, and `down -v` before its handoff.
     - Only Lane A starts API and worker processes. compose.yaml stays unchanged.
L-D4 Fallback. If native subagents or the worktree path are unavailable, run the Lane B task yourself after the Lane A
     phase it overlaps. Label it "solo, no subagent" and claim no parallel time saving.
T-D1 Speed.
     - Inner loop: targeted tests and ruff on the files you touched. Run the full DB, integration and E2E suites only at
       a checkpoint.
     - Keep the db profile up for the whole phase and reset it with `alembic downgrade base` / `upgrade head` between
       runs. Run `down -v` at every checkpoint, before any STOP and at the end. This replaces WAVE-04's "after every
       run".
     - Give verifiers log paths, never pasted logs. While a verifier runs, you may prepare the next subphase (read,
       plan); commit nothing of it before the checkpoint passes.
     - Fix budget: P2.1 has 2 rounds (FIX1-R1, FIX1-R2). P2.2, P2.3 and P2.4 have 3 rounds each. Going over budget is a
       STOP.
     - Record the start and end time of each subphase in CURRENT_TASK.
M-D1 Master report: D:\DATA_ENGINEER\METERPROOF\MeterProof_Master_Report.md. It is outside the repo, written in
     Vietnamese and never committed.
     - Update it at every checkpoint, at any STOP and at the end, following the "Cách cập nhật" rules at the top of the
       file.
     - Use facts from receipts and command output only. No secrets, tokens, prompts, emails or personal data.
     - Besides logs and worktrees, it is the only file outside the repo you may edit.

Every phase ends the same way: acceptance (WAVE-04) -> SELF-REVIEW S1-S8 -> tester verifier -> records (receipt,
P2.md boxes with evidence paths only, PROJECT_STATUS, CURRENT_TASK) -> repo-map refresh and commit -> master report.

PHASE 0 — Start (Lane A, short)
[ ] Session start: Tier 0 reads and session_start.py (must report OWNED). Check the start state.
[ ] Commit the three advisor files unchanged. Message: "docs(advisor): P2.1 review and FIX1->G2 order".
[ ] Record DEC-0016 in DECISION_LOG: two-lane mode for this wave (L-D1..L-D4, T-D1), approved by pasting this order.
[ ] Create the p2.3 worktree and spawn Lane B task p2.3 (build-team + meterproof-evidence).

PHASE 1 — P2.1 fix and acceptance (build-team + meterproof-architecture)
Goal: INV-GEN holds, and P2.1 is accepted and committed.
[ ] Tests first, in tests/integration/test_db_contract.py. Use the same attempt-ID text in two tenants.
    Cross-tenant cases, all expected to be rejected:
    - an attempt and a linked observation, in both write orders;
    - an attempt and an unlinked observation, in both write orders.
    Positive controls, expected to be accepted:
    - one tenant with an attempt, a linked receipt and an observation;
    - one tenant with an unlinked observation and an attempt;
    - two tenants, the same attempt-ID text and different generation keys.
[ ] Negative control: run the new tests on the current trigger and keep the log. The cross-tenant cases must fail
    (rows accepted) and the positive controls must pass.
[ ] Make the smallest fix to enforce_provider_generation_attempt_link() per F1-D1/F1-D4: compare
    (tenant_id, provider_attempt_id) pairs, never ID text alone.
[ ] Acceptance:
    - DB suite: 14 existing tests plus the new ones, including restore/rollback/evolution;
    - offline suite, ruff check and format --check, mypy, the validator, hygiene, git diff --check.
[ ] Tester: adversarial cross-tenant inputs; report F1-D3 as an observation.
[ ] Receipt:
    - append FIX1-R1 (and FIX1-R2 if used) to "Verification rounds" and keep cycles 1-3 as history;
    - update Self-review and add the F1-D3 limitation;
    - set Status to "checkpoint passed — awaiting advisor review". Never PASS.
[ ] Commit: "feat(p2.1): core schema migrations, constraints and DB contract tests". Then create the p2.4 worktree
    and spawn Lane B task p2.4 with the interface (L-D2).

PHASE 2 — P2.2 ingest, outbox and worker (build-team + meterproof-failure-drills + meterproof-architecture)
Goal: W4-D2..D5 and the WAVE-04 P2.2 acceptance.
[ ] Add the `api` uv group first (PyPI: fastapi, uvicorn, httpx) in the single lock. A resolve conflict is a STOP.
[ ] API: auth file with hashed tokens, tenant derived from auth, schema validation, receipt and outbox in one
    transaction, OpenAPI export plus a match test.
[ ] Worker: lease with SKIP LOCKED, backoff, DEAD after 5 attempts, idempotent normalization.
[ ] Tests:
    - real-process fault tests for crash_after_commit and crash_after_side_effect;
    - 200 on a duplicate, 409 on changed content;
    - 403 on a spoofed tenant, 404 on another tenant's receipt;
    - name T01/T12 "preliminary" in the receipt.
[ ] Checkpoint, then commit: "feat(p2.2): ingestion API, atomic outbox and durable worker".

PHASE 3 — Integrate and accept P2.3, then P2.4
P2.3 (build-team + meterproof-evidence):
[ ] Review the p2.3 handoff and bring in its paths. Add DB persistence for invoice_imports yourself if the E2E needs
    it.
[ ] Acceptance (WAVE-04 P2.3):
    - a known missing segment gives INCOMPLETE;
    - an irreducibly unknown attempt gives UNDETERMINED;
    - a planted-marker test shows no prompt, token or key in the logs.
[ ] Checkpoint, then commit: "feat(p2.3): provider and invoice adapters with coverage".
P2.4 (build-team + meterproof-differential-replay):
[ ] freeze_manifest.py (W4-D7), conforming to the interface. Bring in the p2.4 paths; dbt build and test must pass on
    your database.
[ ] Move the comparator to core/comparator/ (logic unchanged, shim left in p1_spike.py) and write
    export_candidate.py.
[ ] E2E per W4-D10:
    - two runs from a fresh database give identical digests;
    - the MP-004 mutation gives DIFFERENT with the exact key and no VERIFIED.
[ ] Checkpoint, then the two commits WAVE-04 names for P2.4.

PHASE 4 — G2 packet and close (repo-hygiene-team + meterproof-evidence)
[ ] Draft G2_GATE_RECEIPT per W4-D11.
[ ] Hygiene: the repo_hygiene_reviewer, configured gitleaks over history and the working tree, and the claims audit.
[ ] Commit: "docs(g2): draft G2 gate packet (unsigned)".
[ ] Runner PHASE D: D1 G2_READINESS_SELF_CHECK (commit), then the D2 final checks.
[ ] Close:
    - P2.md, PROJECT_STATUS, _agent_ops; run closure_check.py and resolve every row;
    - `git worktree remove` both Lane B worktrees and keep their branches;
    - no containers, volumes or processes left; git status clean;
    - final master report update.

STOP (in addition to every STOP in WAVE-04 and the runner)
- The start state differs from START STATE.
- INV-GEN needs a change to an ERD key, an index or a frozen contract.
- A subphase uses up its fix budget.
- Lane B needs something outside L-D2 that this order does not cover, or integration would change a frozen
  interface.
- A secret or personal data is found, a provider call is needed, or network beyond PyPI for the `api` group is needed.
On STOP:
- let both lanes finish their atomic step, and commit nothing half-done;
- write RESUME_POINT and CURRENT_TASK, and update the master report;
- report what failed, where (file:line or command), the evidence, and the owner or advisor action needed.

GIT AND COST
- Local commits only, with explicit paths. Never `git add .` or --no-verify.
- NO push, merge, rebase, amend, cherry-pick or tag.
- Create and remove worktrees only under D:\DATA_ENGINEER\METERPROOF\.meterproof\worktrees\.
- Cost: USD 0.
- The G1 condition (non-zero provider cost evidence before P3) stays open and does not block P2.

FINISH
- One EXECUTION REPORT per step (Phase 0, P2.1, P2.2, P2.3, P2.4, G2 packet), each with a "Verification rounds" line
  and a "Self-review" line.
- Lanes:
  - what ran in parallel, and the wall-clock time of each phase;
  - each subagent: role, skill files read, result;
  - every solo fallback.
- The runner's D3 message: a 5-line summary and "Next (owner)".
```

## After Codex finishes

1. In Claude Code: `/meterproof-advisor review WAVE-03`, `/meterproof-advisor review WAVE-04`, then
   `/meterproof-advisor gate G2`.
2. The owner signs G2, merges p1 and then p2 into `main`, and pushes.
3. Then Lite L0 becomes eligible. P3 also needs the G1 cost condition met first.
