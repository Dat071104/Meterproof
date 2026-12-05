# WAVE-08A FIX3: coverage-claim serialization (escalated) and FIX2 minors

**Executor:** Codex `gpt-6.1-sol`, effort xhigh, acting as the escalated hard-bug fixer. It is the only writer.

**Why escalated:** the F05 → R02 line failed two executor attempts (FIX1 and FIX2 both PARTIAL).

**Branch:** `p6/wave-08-p6` @ `28ab204`. Do not create a new branch.

**Source:** `D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-08A_FIX2_COADVISOR_REVIEW.md`, findings R02, N01, N02 and N03. The advisor accepts all four as stated.

**Governing rules:** WAVE-08 Rev 2, Amendment 1, `WAVE-08A_FIX1.md` and `WAVE-08A_FIX2.md`. These are unchanged and include FROZEN, LIMITS, and GIT AND COST. The frozen CSV adapter stays unchanged.

**Allowed writes:** this file, plus every path WAVE-08 already allows.

**Evidence root:** `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave08\fix3\`. Every change starts with a failing-first or causal control, and each control has a before log and an after log.

## R02 (MAJOR, P6.3): serialize every coverage-destination claimant through the transaction outcome

**Location:** `services/ingestion_api/invoice_imports.py`.

**Failure scenario:** A installs coverage inside its uncommitted transaction. B, with identical bytes, adopts the existing path and commits. A then fails its commit, and its rollback removes the file that B now depends on.

**Fix direction:** every claimant must take an owned reservation or lock on the destination and hold it until its own transaction outcome is known. That includes identical-content reuse. Examples are a per-destination lock file opened `O_CREAT|O_EXCL` with an owner token, or a DB advisory lock keyed by destination.

- A later identical-content claimant may adopt the file only after the first claimant has committed.
- If the first claimant rolls back, the next claimant must install its own copy, or must be rejected with zero rows.
- Rollback removes the installed file only when no committed claimant references it.

Choose the simplest design that is correct on Windows and Linux. Keep it at wrapper level.

**Control:** a real-DB, two-tenant, identical-content import run with this schedule: A installs, B claims, A's commit fails, B commits. It must show that:

- committed B has its coverage file, with the exact bytes;
- the failed A import leaves no rows;
- no stray lock or staging files remain.

Also keep the differing-bytes two-writer control and the F05 preservation control green.

## N01 (MINOR, P6.3): ACL normalization must not depend on physical privilege order

**Location:** `tools/meterproof/p6_backup_restore.py`, at the ACL helpers (lines 303–362), and in the schema, relation and function helpers as well.

Sort the privilege tuples explicitly, on grantee, privilege, grantability and grantor. `ORDER BY 1` on a constant does not sort anything.

**Controls:** an equal map in permuted order must compare equal, and a changed privilege must compare unequal.

## N02 (MINOR, P6.1): R01 writer canary tests must fail for the right reason

**Location:** `tests/unit/test_p6_sanitization.py:208`.

- Use a valid base note, for example `EVIDENCE_UNDETERMINED`.
- Prove that the base payload reaches persistence.
- Show by mutation (removing `reasons_clean` validation, kept in a log only, not committed) that each path case then fails.

## N03 (MINOR): stale resume records

Reconcile the P6.1 and P6.3 receipts, `PROJECT_STATUS` and the `_agent_ops` records with the completed cache cleanup recorded in the execution report's advisor note. Correct `0119bb1` to the true tested SHA.

## Regression and close

**Tested SHA:** the last code commit, recorded separately from the docs commits.

**Rerun:**

- offline contracts and unit tests;
- the P6 hardening, sanitization and backup/restore tests, plus the new controls;
- a protected, fresh, full-profile P6 integration and security run, with output redirected to `wave08/fix3/`;
- CI-path ruff, format and mypy (`.github/workflows/meterproof-ci.yml`);
- overlay, ADR and strict hygiene checks;
- Gitleaks plus its negative control.

Before and after any Compose run, take a per-file manifest of wave06, wave07 and wave07b plus the ledger. There must be 0 diffs.

**Full regression:** the FULL 191+ regression is not required if all code changes stay inside `services/ingestion_api/invoice_imports.py`, `tools/meterproof/p6_*` and P6 tests. State it if so.

**Python caches:** run Python with `-B` or `PYTHONDONTWRITEBYTECODE=1`. If caches still appear and your sandbox blocks deleting them, record their paths and continue. Do not STOP for that. The advisor removes them.

**Commits:** use explicit paths, one concern per commit:

- `fix(p6.3): serialize coverage claimants through commit`
- `fix(p6.3): order-stable ACL normalization`
- `test(p6.1): canary tests fail for the right reason`
- `docs(p6): WAVE-08A FIX3 evidence`

Refresh the repo map with `--stage` before code commits. Then do a project-only teardown.

**Limits:**

- USD 0.
- No push, merge, signoff or PASS.
- No provider, key or cloud calls. Never read `openrouter.env`.
- No host JDK.
- Leave `dataforge-postgres` untouched.
- wave06, wave07 and wave07b are read-only.
- Obs-dependent items stay PENDING for WAVE-08B.

**Attempts:** two evidence-based attempts, then STOP with a RESUME_POINT.

**Report:** append a "FIX3" section to `D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-08A_EXECUTION_REPORT.md`. The very last line must be `Result: READY_FOR_REVIEW` or `Result: STOPPED`.
