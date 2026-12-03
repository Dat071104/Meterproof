WORK ORDER — WAVE-06 FIX1 (P4.1/P4.3/P4.4 review findings R1-R4)

Base: branch `p4/wave-06-p4.1-p4.4` @ `6827949`. Same branch, local commits only. Parent order:
`docs/ops/prompts/WAVE-06_P4.1-P4.4_CODEX.md` (D1-D18, ALLOWED WRITES, FROZEN, STOP IF, GIT AND COST all still apply).
Review source: `D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-06_COADVISOR_REVIEW.md` (Sol xhigh, read-only)
and `docs/ops/reviews/WAVE-06_REVIEW.md` (advisor). The advisor spot-checked R1, R3, R4 at `6827949` and confirms them.

Rules: failing-first per item (a test or live control that fails on `6827949` and passes after the fix); executed
evidence under `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave06\fix1-*`; one commit per item with explicit paths and
a repo-map refresh (`--stage`) before code commits; never `git add .`. Hard bug: two evidence-based attempts, then
STOP with evidence and RESUME_POINT. Do not end your turn after a checkpoint.

F1 (R1, BLOCKER) — slot-loss refusal must guard the real resume path.
  `tools/meterproof/p4_setup.py:177-185` recreates a missing slot unconditionally and
  `tools/meterproof/p4_cdc.py` `deploy_outbox_connector` deploys without checking stored offsets; `check_cdc_resume`
  is only called by the scratch drill (`p4_cdc.py:655`). Fix: separate fresh initialization from resume. Before any
  slot creation or connector (re)deploy, read the retained Connect offsets; if offsets exist and the slot is missing
  or its confirmed/restart LSN cannot cover the stored offset, REFUSE (typed error) and require an explicit
  fresh-snapshot/new-cut action that invalidates the old cut and descriptor. Acceptance: the slot-loss fixture driven
  through the SAME public setup/deploy entry points used by the lab and tests is refused; removing the guard makes the
  test fail; the explicit fresh-cut path still works; P4.1 live suite green.

F2 (R2, MAJOR) — terminal commit must be recoverably idempotent.
  `CandidateOperator.java` keeps `committed` process-local and on notification inserts a new DB receipt
  (`JdbcCandidateSink.java:235`, new `commit_seq` each time) and then creates `completion.json` with CREATE_NEW.
  Fix: give the terminal commit a durable identity (execution_id + descriptor_sha256 + covering checkpoint), make the
  DB receipt insert idempotent (unique key + lookup/reuse of a matching receipt; a non-matching existing receipt is a
  hard error), and make completion-file creation recoverable (write temp + fsync + atomic rename; an existing file
  is validated byte/field-equal and accepted, otherwise hard error). Keep the non-blocking D11 lifecycle.
  Acceptance: bounded fault injections (a) right after the DB receipt commit and (b) right after completion-file
  creation, each followed by restore of the same execution from the finalized checkpoint, end with exactly one
  resolved terminal receipt, one valid completion file, no duplicate finalization and an EQUAL comparison; a mutant
  without the reuse logic fails. Migration changes go in a NEW migration (0010) only if needed; 0001-0009 stay frozen
  except as the parent order allows.

F3 (R3, MAJOR) — replace the corruption mutant with a real idempotency-disabled control.
  `tools/meterproof/p4_sink_mutant_lab.py:32-40` injects an unrelated `billable_units+1` UPDATE when `inserted==0`,
  which also fires on the fault-free terminal re-apply. Fix: the control must bypass the actual replay-effect
  idempotency boundary (e.g. inbox dedup / conditional upsert disabled) while keeping row hashes internally valid,
  and duplicate effects must be detected from independent persisted rows/counts/facts versus the baseline. Run the
  variant WITH the T03 crash (must fail: duplicate effect detected) AND WITHOUT a crash (must not produce that failure),
  restore canonical bytes, rebuild, and update the P4.4/D15/G4 negative-evidence claims.

F4 (R4, MAJOR) — sink receipt binding must include tenant and committed offset vector.
  `tools/meterproof/p4_handshake.py:257-266` omits `tenant_id` and `last_committed_offset_vector`. Fix: require both
  to equal the descriptor/completion values before comparison; a mismatch is BLOCKED/NOT_COMPARABLE, never EQUAL or
  DIFFERENT. Add one negative unit test per field (they currently return EQUAL; reproduce that first).

Then: rerun on the final JAR the affected live evidence (P4.1 CDC suite, T03 positive, the new F2 terminal-recovery
runs, F3 controls, T01/T04 both orders/T10 3 fresh) plus the full Phase 5 regression (integration, P2 E2E, offline,
Maven, CI-scoped ruff/format/mypy, overlay, hygiene, gitleaks dir+git, claims), regenerate hashes for changed
artifacts, update receipts (P4.1, P4.3, P4.4), G4_READINESS_SELF_CHECK and the unsigned G4 packet (status stays
IN_PROGRESS, owner blank), append a "WAVE-06 FIX1" section to WAVE-06_EXECUTION_REPORT.md with a per-item table
(failing-before | commit | passing-after | evidence) and set Result READY_FOR_REVIEW. Teardown as before (project
containers/volumes only; dataforge-postgres untouched; external evidence retained).

Limits: USD 0, local Docker, memory budget per parent order, no host JDK, no push/merge/gate signoff, no
provider/key/cloud calls, never read openrouter.env or any key file. Never block on your self-reported model name.
