# WAVE-08A FIX1 — sanitization, role collisions, bounded reads, rate keys, CSV evidence, restore verification, full regression

**Executor:** Gemini 4 Hydrogen, effort high. You are the only writer.

**Branch:** `p6/wave-08-p6` @ `0657b18`. Do not create a new branch.

**Source:** findings F01–F09 in `D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-08A_COADVISOR_REVIEW.md`. Read that report first. Each finding gives file:line, a failure scenario and a fix direction.

**Governing rules (unchanged):** WAVE-08 Rev 2 (F1–F14, G1–G19) and Amendment 1. This includes FROZEN, LIMITS, GIT AND COST, and the F14/G13 checkpoint rules.

**Allowed writes:** this file, plus every path WAVE-08 already allows.

## Rules for every finding

- Every fix starts with a failing-first control, or a causal mutation that reproduces the reviewer's scenario.
- The reviewer's in-memory probes are your starting reproduction. Turn each one into a committed test.
- Record each control's failing-before log and passing-after log.

## Fixes

### F01 (MAJOR): sanitize approved incident projections

Use an explicit allowlist of business-field names and value types (`tools/meterproof/p6_read_model.py`, `services/verification_api/storage.py`).

Reject:

- nested objects and arrays, except allowlisted business arrays of scalar IDs;
- prompts, raw payloads and free-text blobs;
- Unix and Windows paths;
- URLs with credentials;
- secret-like tokens.

Validate and redact references and metadata.

Test canaries (prompt, Unix path, Windows path, token, nested payload) inside APPROVED projections. Each must be rejected at write time, or stripped and never returned. Assert the canary does not appear in the API JSON or the HTML.

### F02 (MAJOR): 0011 role reuse safety

Before reusing `meterproof_read` or the view-owner role, inventory these and refuse unsafe or unowned collisions:

- effective ACLs on schemas, tables, views, sequences and functions;
- role memberships;
- default privileges;
- ownership dependencies.

A collision is unsafe when, for example, it has direct grants on Core base tables, any membership, or an unexpected owner. Record project provenance (for example a role COMMENT marker set at creation) and require it when reusing.

Test the REAL 0011 upgrade in a disposable cluster with planted collisions:

- role with extra grants: refuse;
- role with membership: refuse;
- role without the marker: refuse;
- clean project role: reuse.

Add actual rollback evidence for a failure inside 0011: inject a failure after part of the DDL has run, then show the DB is still at 0010 with no leftover objects.

### F03 (MAJOR): bounded body reads in verification_api

Replace `await request.body()` with a bounded streaming reader that aborts at the limit. Apply it before parsing and before any expensive work.

Test a chunked GET with no Content-Length over the limit. It must get 413 and stop consuming early: assert the number of bytes read is at most limit + one chunk.

### F04 (MAJOR): canonical rate-limit keys (both APIs)

- Authenticated traffic: key buckets by canonical client identity, after token normalization.
- Unauthenticated or invalid traffic: use a bounded limiter keyed by client address, with a size-capped LRU/TTL store.
- Evict stale buckets.

Test that equivalent header variants (`Bearer x`, `Bearer  x`, `bearer x`) share one bucket. Also test 429, then recovery, then bounded memory under many invalid headers.

### F05 (MAJOR): CSV import must not destroy prior evidence

`services/ingestion_api/invoice_imports.py` handles this at the wrapper level (rejection-only).

- Refuse an output or coverage destination that already exists, unless it is byte-identical to what this invocation would write. Alternatively, write to a staged temp path and move it into place atomically only after the DB commits.
- Clean up only files this invocation created.

The frozen adapter stays unchanged.

Test: a valid prior import, then a conflicting import that hits the same coverage path. The prior file bytes and the DB rows must stay unchanged, and the second import must be rejected with zero new rows.

### F06 (MAJOR): restore verification

Extend `tools/meterproof/p6_backup_restore.py` to compare:

- trigger enabled state and definitions;
- function definitions used by the triggers;
- the full ownership, ACL and policy maps;
- full pointer and movement history rows;
- sequences.

Then run restored-login security controls on two populated tenants (plant the foreign tenant in this drill):

- reader own/foreign/unset;
- reader write and SET ROLE denied;
- writer CAS/immutability triggers still enforce: an attempted update to an immutable row fails.

Add negative controls:

- a disabled trigger in the restored DB fails verification;
- an extra grant fails verification.

Keep the claim limited to logical DB/report recovery.

### F07 (MAJOR): full writer regression

At the corrected checkpoint, run the protected, fresh FULL integration suite with the cdc and stream profiles. Set `METERPROOF_SQL_DSN`, the P5 proof smoke flags, and the healthy JAR `cbafb8fa…`. Before running, redirect all output roots to wave08 (see G12).

Record:

- DSNs (credentials redacted), flags, JAR, output roots, the tested SHA;
- pass, fail and skip counts;
- every skip, with its justification.

Zero failures are required. The two Connect-dependent P4 tests must pass.

Correct the P6.3 receipt wording; drop "4 failures … resolved".

### F08 (MINOR): receipt hashes

Regenerate every SHA-256 in the P6.1 and P6.3 receipts from the declared tested objects. Each must be 64 hex characters and match its git blob or file. Keep the original tested SHA separate from later documentation commits.

### F09 (MINOR): historical integrity baseline

Before the F07 regression, capture a per-file SHA-256 manifest of wave06, wave07 and wave07b plus the ledger. Compare it after the regression.

Narrow the earlier `INTEGRITY_MATCH` claim to "metadata match" where it was metadata-only.

## Close

Commit with explicit paths, one concern per commit, for example:

- `fix(p6.1): strict incident projection sanitization`
- `fix(p6.1): safe 0011 role reuse`
- `fix(p6.3): bounded reads and canonical rate keys`
- `fix(p6.3): CSV evidence preservation`
- `fix(p6.3): complete restore verification`
- `docs(p6): WAVE-08A FIX1 evidence`

Refresh the repo map with `--stage` before code commits.

Rerun all of the following:

- offline contracts and unit tests;
- P6 integration and security tests;
- the F07 full regression;
- CI-equivalent ruff, format and mypy;
- overlay, ADR and strict hygiene checks;
- Gitleaks plus its negative control.

Update the P6.1 and P6.3 receipts, `P6.md`, `PROJECT_STATUS` and the `_agent_ops` records. Then do a project-only teardown.

**Limits:**

- USD 0.
- No push, merge, signoff or PASS.
- No provider, key or cloud calls.
- No host JDK.
- Leave `dataforge-postgres` untouched.
- wave06, wave07 and wave07b are read-only.

**Attempts:** two evidence-based attempts per defect, then STOP with a RESUME_POINT.

**Report:** append a "FIX1" section to `D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-08A_EXECUTION_REPORT.md`. The last line must be `Result: READY_FOR_REVIEW` or `Result: STOPPED`.

Obs-dependent items stay PENDING for WAVE-08B.
