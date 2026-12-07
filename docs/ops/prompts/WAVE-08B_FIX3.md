# WAVE-08B FIX3 (escalated): WAL deadline and reservation honesty, WAL series validation, claims negation binding, runbook command, report path

**Executor:** Codex `gpt-6.1-sol`, effort xhigh, as the escalated hard-bug fixer. You are the ONLY writer. Hydrogen's FIX2 session is `done`.

**Why escalated:** three lines failed two executor attempts each:
- F03 → R1 → N1;
- F06 → R3 → N2;
- F08 → R4 → N3.

**Branch:** `p6/wave-08-p6` @ `7edd485`. Do not create a new branch.

**Source:** findings N1–N5 in `D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-08B_FIX2_COADVISOR_REVIEW.md`. The advisor accepts all five as stated.

**Closed, do not reopen:** R2, R5, R6, R7, and all FIX1 items closed earlier.

**Governing rules (unchanged):**
- `WAVE-08B_DISPATCH.md`, Amendment 1, `WAVE-08B_FIX1.md`, `WAVE-08B_FIX2.md`;
- WAVE-08 Rev 2: FROZEN, ALLOWED WRITES, LIMITS, STOP IF, GIT AND COST, G7, G9–G19.

The R1 switch allowance from FIX2 stays: one `wal_segment_size` per switch, ≤1 MiB per paused DML batch, total 128 MiB / 120 s.

**Evidence root:** `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave08\wave08b\fix3\`. Every change starts with a failing-first or causal control, with a before log and an after log. Run Python with `-B`.

## N1 (MAJOR, F03/SEC-13): one deadline for every connection and blocking operation; honest reservations

In `tools/meterproof/p6_wal_drill.py`:

- Apply the remaining drill deadline to EVERY connection, including the replication-slot connection and the snapshot connection, and to every blocking DB operation. Use the connect timeout plus a remaining-time `statement_timeout`, or an equivalent.
- Put slot creation and snapshot reads through the same admission check as the other operations.
- Initialize and persist the series before the preflight disk checks, so preflight refusals also persist.

**Checkpoint cost.** `MAX_CHECKPOINT_WAL_BYTES` must either be bounded or be labelled honestly:
- **Bounded:** derive it from measured CHECKPOINT WAL deltas, then enforce it by refusing or aborting when an observed checkpoint delta exceeds the reservation. Fold any excess into the total budget check.
- **Labelled:** if you cannot derive or enforce it, label it an empirical reservation. In that case SEC-13's hard-bound claim covers only the enforced items, and the checkpoint item stays PENDING.

**Controls:**
- deadline refusal or abort on a non-main connection (a unit test with an injected slow operation is acceptable, plus the live path);
- preflight refusal persists the series;
- the existing small-budget refusal stays green;
- a live WAL drill within the bounds.

## N2 (MAJOR, F06): WAL series validation in the runbook verifier

`validate_wal_drill_assertions` in `tools/meterproof/p6_runbook_verify.py` must validate every series sample:
- cumulative WAL ≤ budget;
- elapsed ≤ budget;
- disk ≥ reserve;
- phase-specific DML and switch bounds;
- summary/series identity, matching terminal values and run identity.

**Negative control:** the reviewer's probe. Keep the healthy summary, take one breached series row, and assert the result is FAILED or PENDING, never PASSED. Keep the real live series passing.

If you extract per-runbook validators out of the 1,425-line verifier, it must be a pure move with no behavior change, in its own commit.

## N3 (MAJOR, F08): bind negation to the claim

In `tests/unit/test_p6_claims_audit.py`, a negation must directly govern the matched claim. Accept it only when the negator sits within a small, bounded window immediately before the claim term in the same clause, or when the sentence matches an explicit list of negated-claim forms ("not production-ready", "no exactly-once guarantee", "without guaranteed availability", and so on). Any earlier "no"/"without" elsewhere in the sentence must not suppress the claim.

**Mutants.** Add independent mutants that keep every valid disclosure, and each must be rejected:
- `without public deploy it is production ready`
- `No public deployment, our service offers guaranteed availability.`

Keep the 10 existing mutants rejected, and the semicolon and `yet` probes. Legitimate scoped limitations and verdicts must still pass. Re-scan the current public text.

## N4 (MINOR): credential runbook command

`docs/ops/runbooks/credential_rotation.md` must document the exact role-only CDC/sink invocation that was verified: explicit fresh passwords, `create_cdc_slot=False`, and the owned-cluster prerequisites. Keep the slot-recovery guards. Do not change accepted P4 code.

## N5 (MINOR): external report path

In the FIX2 R7 bullet of `D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-08B_EXECUTION_REPORT.md`, correct the path to `tools/meterproof/p6_phase3_drills.py` and keep the exact AND/anchored-secret condition. Do not change `.gitleaks.toml`.

## Packet accuracy

Qualify every statement that the FIX2 review showed to be overbroad:
- `G6_GATE_RECEIPT.md:23` ("remediated all R1–R7");
- `P6.3_receipt.md:3` and `:94` (SEC-13 complete);
- the R4 closure.

Apply the same corrections across the P6.2, P6.3 and P6.4 receipts, `SECURITY_MATRIX`, `P6.md`, `PROJECT_STATUS` and `_agent_ops`. Mark the historical FIX1 "8/8 passed" lines as superseded. After FIX3, every closure statement must match its evidence. Any item you leave PENDING must be stated as PENDING everywhere.

## Regression and close

**Scope of the rerun.** Keep code changes inside `tools/meterproof/p6_*`, P6 tests and docs. Then the FULL C3 regression is not required (FIX1's 202/0/0 at `0f6c094` stays cited); state this in the report. If you must touch `services/`, `core/`, `app.py` or migrations, STOP and record a RESUME_POINT.

**Rerun:**
- offline contracts and unit tests, and the claims audit;
- the live WAL drill and the SEC-13 live tests (full-profile project stack);
- the runbook verifier over the live artifacts;
- CI-path ruff, format and mypy (`.github/workflows/meterproof-ci.yml`);
- overlay, ADR and strict hygiene checks;
- Gitleaks plus its negative control;
- `validate_receipt_hashes.py --ref <tested SHA>`.

**C4 manifests:** take a per-file manifest of wave06, wave07 and wave07b plus the ledger before and after every Compose run. It must show 0 diffs.

**Commits:** explicit paths, one concern per commit. Commit this file together with your first fix. Refresh the repo map with `--stage` before code commits. Keep the tested SHA separate from the docs commits.

Suggested commits:
- `fix(p6.2): bound every WAL drill connection by the remaining deadline (N1)`
- `fix(p6.2): validate WAL series samples in runbook verifier (N2)`
- `test(p6.4): bind claims-audit negation to the matched claim (N3)`
- `docs(p6): WAVE-08B FIX3 evidence`

**Limits:**
- USD 0.
- No push, merge, signoff or PASS.
- No provider, key or cloud calls. Never read `openrouter.env`.
- No host JDK.
- Leave `dataforge-postgres` untouched.
- wave06, wave07 and wave07b are read-only.
- No new image pulls.
- Project-only teardown.

**Attempts:** two evidence-based attempts per finding, then STOP with a RESUME_POINT. An honest PENDING is acceptable; an overclaim is not.

**Report:** append a "FIX3" section to `D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-08B_EXECUTION_REPORT.md`. For each of N1–N5, give the commit, the control, the before and after log paths, and its status: CLOSED or PENDING. The very last line must be `Result: READY_FOR_REVIEW` or `Result: STOPPED`.
