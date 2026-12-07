# WAVE-08B FIX2: WAL hard bounds and fresh-cut recovery, runbook step evidence, claims negation scope, G6 disposition table, metrics membership collision

**Executor:** Gemini 4 Hydrogen high. If credits run out, the standing fallback is Codex `gpt-6-luna` max. You are the only writer.

**Branch:** `p6/wave-08-p6` @ `c444550`. Do not create a new branch.

**Source:** findings R1–R7 in `D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-08B_FIX1_COADVISOR_REVIEW.md`. Read the whole report first. The advisor accepts all seven as stated.

**Governing rules (unchanged):** `WAVE-08B_DISPATCH.md`, Amendment 1, `WAVE-08B_FIX1.md`, and WAVE-08 Rev 2: FROZEN, ALLOWED WRITES, LIMITS, STOP IF, GIT AND COST, G7, G9–G19.

**Closed in FIX1 — do not reopen:** F01, F02, F04, F05, F07, F10 (except R6 below), F11.

**Attempt budget.** For F03, F06, F08 and F09, this is attempt 2 of 2.
- If a finding is still not closable after one evidence-based attempt, do not keep iterating. Leave it honestly PENDING in every receipt and the G6 packet, record the reason, and continue with the other findings. The advisor then escalates it to the co-advisor as hard-bug fixer.
- An honest PENDING is an acceptable outcome. An overclaim is not.

**Rules:**
- Every change starts with a failing-first or causal control. Turn the reviewer's probes into committed tests.
- Put before and after logs under `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave08\wave08b\fix2\`.
- Run Python with `-B`.
- Never wait on a background task that has no running process.

## Fixes

**R1 (MAJOR, F03): admission-checked WAL, time and disk budgets.**

Advisor decision: a WAL segment switch is budgeted explicitly. The overall drill bound stays 128 MiB of generated WAL and 120 s.
- Each switch operation may consume up to one WAL segment, `wal_segment_size`, read live.
- Paused DML batches keep the ≤1 MiB per-batch bound.

Changes to `tools/meterproof/p6_wal_drill.py`:
- Before EVERY operation (insert batch, switch, checkpoint), check the remaining WAL, time and disk headroom against that operation's worst-case cost. Refuse the operation if it would exceed any budget.
- Bound each statement's timeout by the remaining time, not by a fixed 15 s.
- Persist the series JSON on failure and refusal paths too, not only on success.

Controls:
- a unit or live test that sets a small budget and shows the drill REFUSES before an operation that would exceed it;
- a live run within the bounds;
- the receipts and `SECURITY_MATRIX` stating the switch allowance exactly.

Do not claim hard bounds you have not shown.

**R2 (MAJOR, F03): a real fresh source snapshot or cut recovery after slot loss.**

Keep the old-slot refusal. Then perform a consistent new snapshot or cut:
- either a logical replication slot created with an exported snapshot (`CREATE_REPLICATION_SLOT … LOGICAL pgoutput (SNAPSHOT 'export')` on a replication connection, then read the source population inside that snapshot with `SET TRANSACTION SNAPSHOT`);
- or an equivalent mechanism that binds the snapshot to the new slot's consistent point.

Record the IDs and hashes of the pre-loss rows read in the snapshot, and the new slot boundary LSN. Then consume post-cut changes from the new slot. Assert that:
- the recovered population equals the source population at the cut, including rows written during the lost interval;
- post-cut inserts all arrive;
- the drill fails when a row is missing. A zero-message pass must fail.

If this cannot be established live in this attempt, relabel the evidence "new-slot creation/consumption only". Keep fresh-cut recovery PENDING in P6.2, P6.3, `SECURITY_MATRIX` and G6.

**R3 (MAJOR, F06): runbook step-level evidence.**

`tools/meterproof/p6_runbook_verify.py`:
- Parse and validate the assertions in referenced JSON instead of checking only that the file exists.
- Crosswalk EVERY step of each of the eight runbooks to its actual command output and exit code. Existing live artifacts may be reused only where they truly cover that step. Steps that were not executed are marked PENDING, not passed.
- Add the Flink `/jobs/<id>/checkpoints` step.

For credential rotation, for every role or API that the runbook claims:
1. show the OLD credential ACCEPTED;
2. rotate, then reload or restart;
3. show the old credential REJECTED and the new credential ACCEPTED.

This covers the verification read token and the ingestion token. It also covers the DB roles the runbook rotates (read, metrics, and CDC/sink if claimed). If a role's rotation is not executed, remove it from the claim or mark it PENDING.

Keep provisioning and rotation separate in both the evidence and the prose.

**R4 (MAJOR, F08): negation scope in the claims audit.**

A negation must govern the matched claim itself. Break the scope at adversative or clause boundaries such as `but`, `however`, `;` and `.`.

Add independent mutants. Each keeps the valid disclosures, and each must fail before the fix and pass after:
- `No public deployment, but production-ready.`
- `… but guaranteed availability.`
- `… but 100% accurate and globally complete.`
- `… but money saved: $50000.`

Legitimate scoped verdicts and explicit limitations, such as "not production-ready" and "no exactly-once guarantee", must still pass. Re-scan the current public text.

**R5 (MINOR, F09): owner-disposition table in G6.**

Add a concise residual-risk table to `G6_GATE_RECEIPT.md`. Columns: EQ group or image, evidence path, explicit unknowns, proposed action (remediate / accept / defer), and an owner decision column left blank.
- Keep the per-CVE detail in `BASE_IMAGE_CVE_DISPOSITION.md`.
- Record that the upstream pull check found no newer digest, with pins unchanged.

No silent waiver.

**R6 (MINOR, F10): real membership collision.**

Add a live control that grants a writer-role membership to a pre-created `meterproof_metrics` and asserts refusal. After the refusal, credentials, comment, memberships and grants must be unchanged. Correct the receipt and report wording to the coverage actually executed. Do not change 0011.

**R7 (MINOR): Gitleaks allowlist, advisor-ratified.**

The advisor ratifies `0f6c094` exactly as committed: an AND condition, the single path `tools/meterproof/p6_phase3_drills.py`, and the anchored secret `^MeterproofApi429Rate$`. Record it as "advisor-ratified (WAVE-08B FIX2 R7)" in the P6.2 receipt and the G6 packet. Do not broaden it.

## Packet accuracy

Downgrade every statement in the receipts, `SECURITY_MATRIX`, `P6.md`, `PROJECT_STATUS` and G6 that R1–R4 showed to be overbroad. For example, "all FIX1 remediations verified", "SEC-13 complete" and "8/8 runbooks passed" must match the evidence after FIX2.

## Regression and close

**Scope of the rerun.** If all code changes stay inside `tools/meterproof/p6_*`, P6 tests and docs, the FULL C3 regression is NOT required. State this in the report. If you touch `services/`, `core/` or `app.py`, rerun the full C3 pattern from FIX1 (fresh full profile, zero failures). If you run C3, set `UV_PROJECT_ENVIRONMENT` and the other dbt/E2E env vars in the runner. The FIX1 first attempt failed on exactly that.

**Rerun:**
- offline contracts and unit tests, and the claims audit;
- the P6.2 observability live tests, the WAL drill (R1/R2) and the SEC-13 drills;
- the runbook verifier (R3);
- the F10 live tests, with R6;
- CI-path ruff, format and mypy;
- overlay, ADR and strict hygiene checks;
- Gitleaks plus its negative control;
- `validate_receipt_hashes.py --ref <tested SHA>`.

**C4 manifests:** take them before and after every Compose run. They must show 0 diffs.

**Records:**
- the P6.2, P6.3 and P6.4 receipts, `SECURITY_MATRIX`, `BASE_IMAGE_CVE_DISPOSITION.md`;
- the unsigned G6 packet: status stays `PENDING_OWNER_SIGNOFF`, boxes and owner block stay blank;
- `P6.md`, `PROJECT_STATUS` and `_agent_ops`.

**Commits:** explicit paths, one concern per commit. Commit this file together with your first fix. Refresh the repo map with `--stage` before code commits. Keep the tested SHA separate from docs commits. Do a project-only teardown.

**Limits:**
- USD 0.
- No push, merge, signoff or PASS.
- No provider, key or cloud calls. Never read `openrouter.env`.
- No host JDK.
- Leave `dataforge-postgres` untouched.
- wave06, wave07 and wave07b are read-only.
- No new image pulls.

**Report:** append a "FIX2" section to `D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-08B_EXECUTION_REPORT.md`. For each of R1–R7, give the commit, the control, the before and after log paths, and its status: CLOSED or honest PENDING. Refresh it at each checkpoint with a RESUME_POINT. The last line must be `Result: READY_FOR_REVIEW` or `Result: STOPPED`.
