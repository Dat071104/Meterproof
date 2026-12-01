# WAVE-04 FIX1 — tenant-scoped provider-generation invariant, then resume to G2 (Codex work order)

> **SUPERSEDED — do not paste.** Replaced on 2026-12-01 by `docs/ops/prompts/WAVE-04_FIX1-G2_CODEX.md`. That order
> keeps decisions F1-D1..F1-D4 unchanged and adds two-lane execution and phase-level checklists. This file stays as a
> record only.

Paste everything inside the fence into Codex, started from the repository root. It fixes the P2.1 STOP
(`docs/ops/reviews/P2.1_REVIEW.md`), commits P2.1, then continues the runner
`docs/ops/prompts/WAVE-03-04_RUN_TO_G2_CODEX.md` at P2.2 through Phase D. G2 stays unsigned.

```text
@start-here Execute METERPROOF WAVE-04 FIX1 exactly as written below, then resume the runner.

ROLE: EXECUTOR (root agent). Claude Code is the advisor; the owner (Dat) approves and signs gates.
Repo root: D:\DATA_ENGINEER\METERPROOF\Meterproof
Branch: stay on p2/wave-04-p2.1-g2, expected HEAD 4a74ac2.
Expected working tree:
  - the uncommitted P2.1 implementation: docs/architecture/ERD.md, docs/milestones/core/P2.md, docs/ops/PROJECT_STATUS.md,
    tests/integration/test_migration_smoke.py, docs/gates/G2/P2.1_receipt.md, infra/db/versions/0002_core_schema.py,
    tests/integration/test_db_contract.py;
  - the advisor files docs/ops/reviews/P2.1_REVIEW.md and docs/ops/prompts/WAVE-04_FIX1_CODEX.md.
  Keep the P2.1 work: never discard, stash or reset it. Anything else uncommitted -> STOP and report.
Authority: pasting this order is the new verification cycle the P2.1 STOP asked for. P2.1 gets a fresh budget of
2 rounds (FIX1-R1, FIX1-R2); a third failure is a STOP. P2.2–P2.4 keep the runner's 3 rounds each.
Environment: as in WAVE-04 and DEV_BOOTSTRAP.md:
  - UV_PROJECT_ENVIRONMENT=D:\DATA_ENGINEER\METERPROOF\.meterproof\venvs\meterproof-p1;
  - UV_CACHE_DIR=D:\DATA_ENGINEER\METERPROOF\.meterproof\uv-cache;
  - mypy --cache-dir outside the repo; PYTEST_DISABLE_PLUGIN_AUTOLOAD=1; PYTHONDONTWRITEBYTECODE=1;
  - Docker profile db on loopback, `down -v` after every run.
  Before every hygiene run, confirm that no repo-local .venv/ or .mypy_cache/ exists.

SKILLS: Tier 0 as in WAVE-04. Tier 1: build-team/SKILL.md + .agents/skills/meterproof-architecture/SKILL.md.
Verifier: tester-team/SKILL.md + meterproof-architecture. Report every skill file read.
READ: docs/ops/reviews/P2.1_REVIEW.md; docs/gates/G2/P2.1_receipt.md; infra/db/versions/0002_core_schema.py L22-39,
L89-181, L318-400; docs/architecture/ERD.md L178-186; tests/integration/test_db_contract.py L321-497.

PRE-APPROVED DECISIONS (implement; do not re-decide)
F1-D1 INV-GEN. For a generation key K = (provider_id, provider_account_ref, provider_generation_id):
      (a) every provider_attempts row and every provider_observations row that carries K has the same tenant_id;
      (b) every attempt link for K identifies the same (tenant_id, provider_attempt_id) pair. The attempt links are:
          - the provider_attempts row that carries K;
          - for each provider_observations row with K, its source receipt's provider_attempt_id (when not NULL).
      (a) also applies when the observation's receipt has no attempt link.
      Both trigger branches check (a) and (b), under the existing pg_advisory_xact_lock on K.
F1-D2 Edit revision 0002 in place: it was never committed and holds no data. No new revision. The downgrade keeps working.
F1-D3 Out of scope: whether one attempt may link to two different generations (an attempt row with G' while a
      receipt/observation linked to the same attempt has G). ERD L184 binds only generation -> attempt.
      - Record it as an open question in the receipt Limitations and in RISK_REGISTER.
      - The tester reports it as an observation, not a FAIL.
F1-D4 Every INV-GEN violation raises SQLSTATE 23505. Use distinct messages: "provider generation belongs to another
      tenant" for (a), "provider generation already maps to another attempt" for (b).

STEPS
COMMIT 1 — advisor files, unchanged, explicit paths: docs/ops/reviews/P2.1_REVIEW.md,
  docs/ops/prompts/WAVE-04_FIX1_CODEX.md. Message: "docs(advisor): P2.1 review and FIX1 order".
  Leave the P2.1 work uncommitted until step 6.
1. Tests first, in tests/integration/test_db_contract.py. Use two tenants and the same attempt-ID text in both where
   noted. Use the existing helpers.
   T1 Tenant A attempt X carries K. Tenant B has attempt X (no generation) and a PROVIDER receipt linked to B/X with K.
      Inserting B's observation -> UniqueViolation; no row written.
   T2 Reverse order: tenant A's observation links to A/X with K. Inserting tenant B attempt X carrying K ->
      UniqueViolation.
   T3 Tenant A has an unlinked PROVIDER receipt (no request/attempt) and its observation carries K. Inserting tenant B's
      attempt carrying K -> UniqueViolation.
   T4 Reverse of T3: tenant B's attempt carries K first. Inserting tenant A's unlinked observation with K ->
      UniqueViolation.
   T5 Positive control: in one tenant, attempt X carries K, the receipt links to X with K, and the observation with K is
      accepted.
   T6 Positive control: in one tenant, an unlinked observation with K and an attempt carrying K are both accepted.
   Run the DB suite on the current trigger and save the log outside the repo. Record that T1–T4 FAIL (rows accepted)
   and T5–T6 pass: this is the negative control.
2. Fix enforce_provider_generation_attempt_link() per F1-D1/F1-D4. Make the smallest change: keep the lock, the two
   branches and the trigger names. Compare (tenant_id, provider_attempt_id) pairs, never ID text alone. Change no
   table, key, index or FK.
3. V1 (root):
   - DB suite: expect 20 passed (14 + 6), with migration smoke and restore/rollback included;
   - offline contracts/unit suite; ruff check and format --check; mypy; the validator; hygiene; git diff --check;
   - then compose down -v.
   Record the exit codes.
4. V2: the tester re-runs the eligible offline checks, reads the external DB logs and tries at least these adversarial
   inputs:
   - the four cross-tenant cases;
   - one case with the same attempt-ID text in two tenants and different generation keys, which must be accepted.
   PASS or FAIL items with file:line.
5. Records:
   - In the P2.1 receipt, append rows FIX1-R1 (and FIX1-R2 if used) to "Verification rounds" and keep cycles 1–3 as
     history. Update the Self-review table.
   - Set Status to "checkpoint passed — awaiting advisor review". Never PASS.
   - Add the F1-D3 limitation. In P2.md, tick only the boxes that have evidence paths.
   - Update PROJECT_STATUS, CURRENT_TASK and RISK_REGISTER.
6. Commit P2.1: refresh the repo map first (with --stage), then
   "feat(p2.1): core schema migrations, constraints and DB contract tests" with explicit paths.
7. Resume docs/ops/prompts/WAVE-03-04_RUN_TO_G2_CODEX.md at PHASE C, P2.2:
   - P2.2 -> P2.3 -> P2.4 -> G2 packet -> close the wave, as WAVE-04 states, with the SELF-REVIEW MATRIX and
     SELF-FIX LOOP;
   - then PHASE D (G2 self-check, D2 final checks, D3 final message).
   The G2 receipt stays "IN_PROGRESS — G2 packet drafted; advisor gate review and owner signoff pending".

STOP if any of these happen:
- the hard STOPs of the runner and WAVE-04, which are unchanged;
- INV-GEN needs a change to an ERD key, an index or a frozen contract;
- a third failed P2.1 round;
- the working tree differs from the expected list.
On STOP: write RESUME_POINT and CURRENT_TASK, commit nothing half-done, and report what failed, where (file:line or
command), the evidence, and the owner or advisor action needed.

GIT AND COST: local commits only, with explicit paths. NO push, merge, rebase, amend or tag. Network and cost as in
WAVE-04: PyPI only for the P2.2 `api` dependency group; no provider calls; USD 0.
The G1 condition (non-zero provider cost evidence before P3) stays open and does not block P2.

FINISH: an EXECUTION REPORT for FIX1 (Verification rounds and Self-review lines), then the runner's D3 final message.
```
