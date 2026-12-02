# WAVE-04 FIX2 — close the WAVE-04 review findings and refresh the G2 packet (Codex work order)

Launched by the advisor through Orca (owner delegated dispatch on 2026-12-02); the owner may stop the run at any time.
Reviews: `docs/ops/reviews/WAVE-04_REVIEW.md` (findings A1–A4, B1–B3, C1–C5), `docs/ops/reviews/WAVE-03_REVIEW.md`
(W3-1..W3-5), `docs/ops/reviews/G2_GATE_REVIEW.md` (NOT_READY).

**Approves:** D1–D10 below. Everything WAVE-04_P2.1-G2, WAVE-04_FIX1-G2 and WAVE-04_RESUME-P2.2-G2 approved still holds
unless changed here. **Cost:** USD 0, no provider call. **Size:** Heavy. Sequential, one writer (you); read-only tester
verifier subagents allowed. No Lane B, no new branch, no worktree.

```text
@start-here Execute METERPROOF WAVE-04 FIX2 exactly as written below.

ROLE
You are the executor and the only writer. Claude Code is the advisor; Dat (owner) signs gates.

REPO / BRANCH
Repo root: D:\DATA_ENGINEER\METERPROOF\Meterproof. Stay on p2/wave-04-p2.1-g2. Do not create branches or worktrees.

START STATE (anything else -> STOP and report)
- HEAD 6b30fe0, branch p2/wave-04-p2.1-g2.
- Uncommitted: exactly the four advisor files docs/ops/reviews/WAVE-03_REVIEW.md, docs/ops/reviews/WAVE-04_REVIEW.md,
  docs/ops/reviews/G2_GATE_REVIEW.md, docs/ops/prompts/WAVE-04_FIX2_CODEX.md.
- No meterproof containers/volumes. Docker Desktop reachable (`docker info`); if not, start it and wait; still down
  after 5 minutes -> STOP.

ENVIRONMENT (this session was not started from login.ps1)
In every PowerShell call that runs uv/python/pytest/ruff/mypy/dbt, first set:
  $env:UV_CACHE_DIR='D:\DATA_ENGINEER\METERPROOF\.meterproof\uv-cache'
  $env:UV_PROJECT_ENVIRONMENT='D:\DATA_ENGINEER\METERPROOF\.meterproof\uv-env'
  $env:MYPY_CACHE_DIR='D:\DATA_ENGINEER\METERPROOF\.meterproof\mypy-cache'
  $env:PYTHONDONTWRITEBYTECODE='1'
uv may download the LOCKED package set from PyPI (free). No other network. Never read
D:\DATA_ENGINEER\METERPROOF\.meterproof\openrouter.env or any key file.

SKILL LOADING (report every skill file read)
Tier 0: AGENTS.md (root + pack), START_HERE.md, session_start.py (must report OWNED), SESSION_BRIEF, OPERATING_RULES,
        CURRENT_TASK, docs/ops/PROJECT_STATUS.md, docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md.
Tier 1 at phase start: bug-fix-team/SKILL.md; .agents/skills/meterproof-architecture (Phase 1), meterproof-evidence
        (Phase 2), meterproof-differential-replay (Phase 3), meterproof-failure-drills (Phases 1 and 5).
Tier 3: the two review files above, the cited code lines, docs/contracts/DOMAIN_SPEC_v1.md,
        docs/contracts/FIELD_ORIGIN_MAP.md, docs/architecture/SOURCE_CUT_PROTOCOL.md.

DECISIONS (pre-approved; implement, do not re-decide; a real conflict with code or contract -> STOP)
D1 (A2) P2 keeps ONE canonical provider observation per (provider_id, provider_account_ref, provider_generation_id).
   - API: inside the ingest transaction, a PROVIDER receipt whose binding+generation already has an accepted PROVIDER
     receipt with a different source_receipt_id -> 409, error code PROVIDER_GENERATION_ALREADY_OBSERVED, nothing
     written. Exact re-delivery stays idempotent as today.
   - DB guard (revision 0004): partial UNIQUE index on source_receipts (provider_id, provider_account_ref,
     provider_generation_id) WHERE source_kind = 'PROVIDER'.
   - Worker: a unique violation on uq_provider_observation_generation is non-retryable: mark the job DEAD on the first
     occurrence with a coded reason; never burn the retry budget on it.
   - RISK-0022: re-observation history and unlinked -> linked upgrades are deferred to P3.1 (temporal model).
D2 (A1) One generation maps to at most one provider attempt across ALL links (attempt rows and receipt links).
   - API and worker: an APP or PROVIDER receipt that links generation G to attempt X while G is already linked (in
     provider_attempts or in any source_receipts row) to a different attempt -> 409
     PROVIDER_GENERATION_ATTEMPT_CONFLICT (API) / NormalizationError (worker). Compare provider_generation_id in the
     re-read after ON CONFLICT DO NOTHING too.
   - DB guard (revision 0004): BEFORE INSERT trigger on source_receipts for rows with a non-null generation and attempt:
     take pg_advisory_xact_lock on the binding+generation key, then raise if another receipt or attempt row maps the
     same binding+generation to a different provider_attempt_id. Attempt rows stay append-only (no backfill; RISK-0021
     unchanged).
D3 (B2) freeze_manifest fails closed: if one provider_generation_id appears under more than one
   (provider_id, provider_account_ref) among admitted receipts -> ManifestError. replay_manifest.v1 is unchanged.
D4 (B2 oracle part) No change to independent_oracle/ in FIX2. Record RISK-0023: oracle keys generations by id only;
   fails safe (DIFFERENT/UNDETERMINED); fix in P3 with an isolated oracle writer.
D5 (C2) For P2, PROVIDER occurred_at follows docs/contracts/FIELD_ORIGIN_MAP.md:18 (app clock). No code change.
   Record OPEN-Q-2 in DECISION_LOG/P3 card input: reconcile DOMAIN_SPEC_v1.md:17 and the P1.2 builder
   (services/spike_app/provider_evidence.py:124-125) in P3.1.
D6 (B1) Policies are pinned twice:
   - revision 0004: append-only trigger on price_policies (reuse meterproof.reject_append_only_mutation()).
   - dbt: stg_price_policies asserts the selected unit_price_usd and effective_from equal the manifest-frozen values
     (same division-guard pattern as policy_selection_guard). If the manifest/sidecar does not carry both values -> STOP.
D7 (B3) correction_window_policy: exactly one supported value, the one the existing fixtures/manifests use for the
   rule first_observed_at <= as_known_at. Define it once as a constant; freeze_manifest rejects anything else; dbt
   asserts the manifest value equals it. If existing fixtures use more than one value -> STOP.
D8 (A3) Revision 0003 may be edited ONLY to add an upgrade() precheck before the constraints: if any source_receipts
   row has a non-null provider_generation_id, raise with the message "0003 requires no generation receipts: provider
   binding cannot be inferred". No other 0003 change. Revision 0002 is never edited.
D9 (A4) Never log raw source_event_id: log sha256(source_event_id)[:16] and its length (API + worker).
D10 (W3-1) services/spike_app/live_run.py: fail closed when key_before/key_after usage is null/missing; the first
   STOP_* status is preserved by finally. Unit tests only; no live run.

TEST-FIRST RULE (every F item)
Write the regression test, run it on the unfixed code and record that it FAILS (command + exit code + failing
assertion) in the receipt; then fix; then show it passes. A test that passes before the fix is not a negative control.

PHASE 0 — Start (short)
[ ] Session start, START STATE, ENVIRONMENT check.
[ ] Commit the four advisor files unchanged: "docs(advisor): WAVE-03/WAVE-04 review, G2 NOT_READY, FIX2 order".
[ ] CURRENT_TASK: FIX2 plan F1..F11 with phases below.

PHASE 1 — P2.2 fixes (rounds 0/3)
[ ] F1 (D2) A1 sequence test via the HTTP API (two REQUEST_INTENT attempts, APP G->X accepted, APP G->Y 409), a worker
    test, and a direct-SQL negative control proving the 0004 trigger rejects it even when the API is bypassed.
[ ] F2 (D1) A2 sequence test: unlinked PROVIDER G normalized, later PROVIDER G linked -> 409 at the API, no outbox
    row, no DEAD job; plus a worker test where a job hitting the unique index is DEAD after exactly one attempt.
[ ] F3 (D8) populated 0002 -> 0003 test (fails with the message) and empty-DB upgrade/downgrade test.
[ ] F4 (D9) log-injection test: source_event_id containing "\n" produces one log line without the raw value.
[ ] Revision 0004 (+ ERD note for the new index/triggers, no key/FK change), migration smoke 0001->0004 and downgrade.
[ ] Update docs/gates/G2/P2.2_receipt.md (FIX2 section) and RISK_REGISTER (RISK-0022). Tester V2. Commit
    "fix(p2.2): generation-attempt guard, canonical provider observation, log hygiene".

PHASE 2 — P2.3 fixes (rounds 0/3)
[ ] F5 (C1) Derive the unknown set from APP observations with null generation and require an exact match (by
    provider_attempt_id) with unknown_register.unresolved_items; require covered_generation_ids == received set.
    Mismatch -> INVALID_SNAPSHOT. Tests: register missing one L3 item (currently COMPLETE -> must fail first);
    covered list mismatch; unchanged fixtures still give the recorded coverage.
[ ] F6 (C5) BOM -> INVALID_CSV_ENCODING; empty expected_segments -> AdapterError with an existing contract code (if
    none fits, record a limitation instead of inventing one); negative tests for INVALID_CSV_ENCODING, HEADER, ROW,
    INVALID_TIMESTAMP; planted-marker log redaction test for invoice_csv.
[ ] P2.3 receipt: FIX2 section + C2 (D5) and C4 (unlinked provider record fails closed; P3) limitations. Tester V2.
    Commit "fix(p2.3): reconcile unknown register and coverage manifest; invoice CSV negatives".

PHASE 3 — P2.4 fixes (rounds 0/3)
[ ] F7 (D6) trigger test (UPDATE/DELETE on price_policies rejected) and dbt negative control: a manifest whose frozen
    price differs from the row -> dbt build fails on the guard.
[ ] F8 (D7) unit test: unsupported correction_window_policy -> ManifestError; dbt guard on the value.
[ ] F9 (D3) unit test: same generation id under two bindings -> ManifestError.
[ ] Add the missing negative-tie case to the round_half_even dbt test.
[ ] P2.4 receipt FIX2 section; RISK-0023 (D4). Tester V2. Commit "fix(p2.4): pin price policy and correction
    policy; fail closed on cross-account generation ids".

PHASE 4 — Records and spike guard (rounds 0/2)
[ ] F10 records:
    - docs/milestones/milestones.json: P0 PASS, P1 HUMAN_CONDITIONAL_GO, P2 IN_PROGRESS (validator must pass).
    - docs/gates/G1/G1_GATE_RECEIPT.md: one "Wave hygiene and claims audit" section (keep the final counts, note the
      superseded ones in one dated line); remove stale "unsigned draft"/"owner block blank"/"decision pending" text.
    - docs/gates/G1/SPIKE_DECISION.md: remove stale "draft"/"BLANK" lines above the filled decision.
    - docs/gates/G1/P1.1_receipt.md Status -> "checkpoint passed — advisor APPROVE (WAVE-03_REVIEW)"; P1.2–P1.4
      receipts: status "checkpoint passed — advisor APPROVE (WAVE-03_REVIEW)". Never PASS.
    - docs/gates/G1/P1.4_receipt.md limitations: W3-2 (spike reducer is G1-bounded, never reused) and W3-3.
    - docs/gates/G2/P2.1_receipt.md: note that A2's resolution added revision 0004 (link FIX2).
[ ] F11 (D10) live_run fail-closed tests + fix. Commit "fix(p1): fail closed on missing key usage readings" and
    "docs(records): reconcile milestone registry and G1 records" (two commits, explicit paths).

PHASE 5 — Final checks and G2 packet refresh
[ ] Full rerun from a clean DB: offline contracts/unit; ordered integration suite; vertical-slice E2E (two fresh-DB
    baselines + MP-004); dbt build (models/tests counts); project ruff/format (infra core services tools tests) and
    ruff on independent_oracle pipelines; mypy (receipt scope); validator; hygiene; pinned Gitleaks history + tree;
    claims audit with its negative control. Record commands, exit codes, counts, log paths.
[ ] Update docs/gates/G2/G2_GATE_RECEIPT.md and G2_READINESS_SELF_CHECK.md with the FIX2 evidence. Status stays
    IN_PROGRESS; owner block stays blank; add "advisor FIX2 review pending".
[ ] PROJECT_STATUS, P2.md (evidence/RESUME_POINT only; release-gate boxes stay unchecked), _agent_ops records,
    repo-map refresh, master report (M-D1). Tear down all meterproof containers/volumes.
[ ] Commit "docs(g2): refresh packet after FIX2". STOP.

STOP IF
- START STATE differs; a decision conflicts with a frozen contract (source_receipt.v1, replay_manifest.v1) or with
  revision 0002; a fix would need any change under independent_oracle/ or pipelines/sql_spike/;
- a phase uses all its rounds without green acceptance;
- any step would need a provider call, a key file, cloud, push, merge, branch or worktree.

GIT AND COST
Local commits on p2/wave-04-p2.1-g2 only, explicit paths (never `git add .`), repo-map refresh with --stage before code
commits. NO push, NO merge, NO new branch/worktree. Cost USD 0.

FINISH
EXECUTION REPORT (format: docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md) as your final chat message AND written to
D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-04_FIX2_EXECUTION_REPORT.md (outside the repo). Include per
F item: failing-before evidence, fix commit, passing-after evidence; round counts; verifier results; final SHAs.
```
