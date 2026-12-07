# WAVE-08B FIX4: close N1 within unchanged caps (deadline propagation, batch overhead), receipt correction

**Executor:** Codex `gpt-6.1-sol`, effort xhigh, continuing as the escalated hard-bug fixer for the F03 → R1 → N1 line. You are the ONLY writer. The FIX3 session has ended (`done`).

**Branch:** `p6/wave-08-p6` @ `7099073`. Do not create a new branch.

**Source:** `D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-08B_FIX3_COADVISOR_REVIEW.md`:
- findings M1 (MAJOR) and M2 (MINOR);
- its "N1 path recommendation", whose preferred option the advisor adopts.

The advisor accepts both findings as stated.

**Closed, do not reopen:** N2, N3, N4, N5, R2, R5, R6, R7, and all earlier closed items.

**Governing rules (unchanged):** `WAVE-08B_FIX3.md` and its Amendment 1, the earlier WAVE-08B orders, and WAVE-08 Rev 2 (FROZEN, ALLOWED WRITES, LIMITS, STOP IF, GIT AND COST, G7, G9–G19).

**Numerical caps that must NOT change:**
- 128 MiB total generated WAL;
- ONE shared 120 s drill envelope; there is no separate recovery clock;
- ≤1 MiB per paused DML batch;
- one `wal_segment_size` per switch;
- the >16 MiB pressure threshold;
- the Docker and host disk reserve;
- all recovery and alert assertions.

If closing N1 would need any cap change, STOP and record why. That would need an owner amendment.

**Evidence root:** `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave08\wave08b\fix4\`.
- Every change starts with a failing-first or causal control, with before and after logs.
- Capture each test's native exit code and assert it is 0 before staging.
- Run Python with `-B`.

## M1 (MAJOR): one absolute deadline across the whole measured interval

- Propagate the drill's absolute deadline into every connection and wait inside the measured interval:
  - `on_setup_dsn` → `ensure_metrics_role` (`p6_exporter.py:55`), via `connect_deadline` or an equivalent deadline-aware connect;
  - the container-state checks (`p6_wal_drill.py` `:504`, `:566`, `:296`);
  - the alert-polling windows (`p6_phase3_drills.py:1062`–`:1075`).
  No wait inside the interval may exceed the remaining time.
- Define the measured interval explicitly. Stack startup before the clock starts, and teardown after it stops, may be scoped out, but say so in the receipts.
- Do not change accepted P6.1 or P6.3 behavior of `ensure_metrics_role` outside the drill. Deadline parameters must be optional, and their defaults must keep current behavior.

**Control:** a slow-setup or blocked-connection refusal test. Inject a slow setup step and assert a refusal by the deadline, plus series persistence.

## N1: healthy full Phase 3 acceptance within the unchanged caps

**Cut overhead.**
- Reduce the per-batch fixed cost: repeated admission queries, sampling and `docker exec` disk probes. Batch it where safe, for example by sampling disk every k batches against a reserve-margin proof.
- Batches may be modestly larger only if the FPW reservation for each batch stays ≤1 MiB, as `reserve_insert_batch` computes it. The review's example of 225 rows reserving 973,898 B is a model only; validate it.

**Prove headroom, not a lucky pass.**
- Run the full healthy Phase 3 WAL drill fresh, with the healthy rules.
- Report every phase's wall time and the remaining headroom at completion.
- Require a completed healthy terminal summary that includes the fresh-cut recovery.
- Then run it a SECOND time to show the result is repeatable. Both runs must pass with recorded headroom.

**Checkpoint/query reservation.** The 256 KiB reservation stays labelled empirical and PENDING unless you derive and enforce it, following the FIX3 rule. Do not overclaim.

**If the healthy run still fails after this one attempt,** keep N1 PENDING with the evidence and finish everything else.

## The six dependent runbook steps

With a passing healthy Phase 3 run, rerun the runbook verifier over the new artifacts. The aim is to close the six PENDING steps: WAL-3, CONN-5, FLINK-2, FLINK-7, DLQ-3 and RVC-4, using real healthy-alert and current-job observations. Any step whose observation is still missing stays PENDING.

## M2 (MINOR): receipt correction

In `docs/gates/G6/WAVE-08B_FIX3_receipt.md:89`:
- name `fresh_snapshot_read` admission as the failing stage;
- describe 118.952 s as the last persisted observation, not the exact failure time.

Supersede it with the FIX4 result where applicable.

## Regression and close

**Scope of the rerun.** Keep code changes inside `tools/meterproof/p6_*`, P6 tests and docs. Then the FULL C3 regression is not required (FIX1's 202/0/0 at `0f6c094` stays cited). If `ensure_metrics_role` needs a change, it must be optional and backward-compatible. If anything under `services/`, `core/`, `app.py` or migrations would change, STOP.

**Rerun:**
- offline contracts and unit tests, and the claims audit;
- the full healthy and causal Phase 3 runs (healthy run twice);
- the SEC-13 live tests, with the positive N1 case INCLUDED this time;
- the small-budget refusal;
- the runbook verifier;
- CI-path ruff, format and mypy;
- overlay, ADR and strict hygiene checks;
- Gitleaks plus its negative control;
- full `validate_receipt_hashes.py --ref <tested SHA>`.

**C4:** brackets around every Compose interval, 0 diffs. Do a project-only teardown. Never touch `dataforge-postgres`.

**Records:**
- the P6.2, P6.3 and P6.4 receipts, `SECURITY_MATRIX`, and a new `WAVE-08B_FIX4_receipt.md`;
- the unsigned G6 packet: status stays `PENDING_OWNER_SIGNOFF`; boxes, owner block and C1 decisions stay blank;
- `P6.md`, `PROJECT_STATUS` and `_agent_ops`.

Each item's status must match its evidence.

**Commits:** explicit paths, one concern per commit. Commit this file together with your first fix. Refresh the repo map with `--stage` before code commits. Keep the tested SHA separate from docs commits.

**Limits:**
- USD 0.
- No push, merge, signoff or PASS.
- No provider, key or cloud calls. Never read `openrouter.env`.
- No host JDK.
- No new image pulls.
- wave06, wave07 and wave07b are read-only.
- If a machine restart interrupts a live run, do a project-only teardown and rerun that run fresh. Interrupted runs are never acceptance.

**Attempts:** one evidence-based attempt for N1 and M1 together, then an honest PENDING.

**Report:** append a "FIX4" section to `D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-08B_EXECUTION_REPORT.md`. Give M1, M2 and N1 with their commits, controls, before and after logs, and status. Include the per-phase timing and headroom table, and the six runbook steps. The last line must be `Result: READY_FOR_REVIEW` or `Result: STOPPED`.
