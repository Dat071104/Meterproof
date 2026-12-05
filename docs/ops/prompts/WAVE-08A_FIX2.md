# WAVE-08A FIX2: metadata sanitization, no-clobber coverage install, column ACLs, OpenAPI binding

**Executor:** Codex `gpt-6-luna`, effort max. This is the quota fallback for Hydrogen. You are the only writer.

**Branch:** `p6/wave-08-p6` @ `db3ea63`. Do not create a new branch.

**Source:** residual findings R01–R04 in `D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-08A_FIX1_COADVISOR_REVIEW.md`. Read it first. Each finding has file:line, a reproduced probe and a fix direction. The advisor accepts all four as stated.

**Governing rules:** WAVE-08 Rev 2 (F1–F14, G1–G19), Amendment 1 and `WAVE-08A_FIX1.md`. These are unchanged and include FROZEN, LIMITS, GIT AND COST, and the checkpoint rules.

**Allowed writes:** this file, plus every path WAVE-08 already allows.

**Rules for every finding:**

- Start from a failing-first control built from the reviewer's probe.
- Record before and after logs under `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave08\fix2\`.
- This is the second attempt on F01, F05 and F06. If a defect still cannot be closed with evidence, STOP with a RESUME_POINT. Do not widen scope.

## R01 (MAJOR, P6.1): metadata sanitization

**Location:** `services/verification_api/sanitize.py`.

Replace the metadata denylist with bounded, structured diagnostic values:

- safe reason codes or fixed templates from an allowlist;
- allowlisted substitution keys with typed, length-bounded values (for example IDs, counts, enum labels, timestamps);
- no free text.

Reject all absolute Unix and Windows path forms at write time. That includes `/x`, `C:/x`, `C:\x`, `\\host\share` and `file:` URIs. Keep the read-time filter as defence in depth.

**Tests:** the reviewer's three canaries are `/ROOT_PATH_CANARY_08A`, `C:/WIN_ROOT_CANARY_08A` and `Translate CONFIDENTIAL_SENTENCE_08A into French`. Add the UNC and `file:` forms as well. Test them in APPROVED projections at both boundaries:

- the write is rejected;
- if a row is planted directly in the DB, the canary is absent from the incident API JSON and the HTML.

## R02 (MAJOR, P6.3): race-free coverage install

**Location:** `services/ingestion_api/invoice_imports.py`. The fix stays at wrapper level; the frozen adapter stays unchanged.

Replace the check-then-`Path.replace` install with atomic no-clobber publication. Reserve the destination atomically before persistence, for example with an `O_CREAT|O_EXCL` reservation or lock file, or a hard-link-based no-clobber install. Coordinate it with the DB transaction:

- On collision, accept only byte-identical content.
- Otherwise reject, and leave no committed rows from the loser.
- Release or clean up only this invocation's own reservation or staging files.

**Test:** a synchronized two-writer test, using a barrier or an injected hook immediately before install. It must show that:

- the winner's bytes survive;
- the loser is rejected with zero new committed rows;
- no stray staging files remain.

Keep the existing F05 tests green.

## R03 (MAJOR, P6.3): column and default ACLs in restore verification

**Location:** `tools/meterproof/p6_backup_restore.py`.

Add normalized column ACLs from `pg_attribute.attacl` (non-dropped columns) and default ACLs from `pg_default_acl` to the compared maps. Then the "full ACL map" claim holds. If any ACL class remains uncompared, narrow the claim to match.

**Negative control:** plant a restored-only `GRANT SELECT(provider_account_ref) ON meterproof.source_receipts TO meterproof_cdc_reader` in a real disposable restore.

- Verification must FAIL before revocation.
- Verification must PASS after the grant is revoked.

Optionally add a default-ACL control too.

## R04 (MINOR, P6.1): OpenAPI receipt binding

Regenerate the OpenAPI binding in `docs/gates/G6/P6.1_receipt.md` from the git object, not the CRLF checkout bytes. The git bytes hash to `ed5fe32a…` at `b901db1` and `db3ea63`.

Fix `validate_receipt_hashes.py`, or its replacement, so it verifies git-bound artifacts with `git show <ref>:<path>` bytes (`--ref`). External artifacts keep file bytes. Rerun it against the tested ref.

## Regression and close

**Tested SHA:** the last code commit, recorded separately from the docs commits.

**Rerun:**

- offline contracts and unit tests;
- the P6 sanitization, hardening, backup/restore and security tests, plus the new controls;
- a protected fresh P6 integration and security run against the full Compose profile with redirected output roots. Reuse the FIX1 runner pattern, but output to `wave08/fix2/`.
- CI-equivalent ruff, format and mypy, using the CI paths in `.github/workflows/meterproof-ci.yml`;
- overlay, ADR and strict hygiene checks;
- Gitleaks plus its negative control.

**Full regression:** a FULL 191+ regression is required only if a change touches a module outside `services/verification_api`, `services/ingestion_api/invoice_imports.py`, `tools/meterproof/p6_*` and P6 tests. If you skip it, state why.

**Before you finish:**

- Capture the per-file manifest of wave06, wave07 and wave07b plus the ledger, before and after any Compose run. There must be 0 diffs.
- Refresh the repo map with `--stage` before code commits. Commit with explicit paths, one concern per commit:
  - `fix(p6.1): structured incident metadata`
  - `fix(p6.3): no-clobber coverage install`
  - `fix(p6.3): column and default ACL restore verification`
  - `docs(p6): WAVE-08A FIX2 evidence`
- Update the P6.1 and P6.3 receipts, `P6.md`, `PROJECT_STATUS` and the `_agent_ops` records.
- Do a project-only teardown.

**Limits:**

- USD 0.
- No push, merge, signoff or PASS.
- No provider, key or cloud calls. Never read `openrouter.env`.
- No host JDK.
- Leave `dataforge-postgres` untouched.
- wave06, wave07 and wave07b are read-only.
- Obs-dependent items stay PENDING for WAVE-08B.

**Report:** append a "FIX2" section to `D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-08A_EXECUTION_REPORT.md`. For each of R01–R04, give the commit, the control, and the before and after log paths. The very last line must be `Result: READY_FOR_REVIEW` or `Result: STOPPED`.
