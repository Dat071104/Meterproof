# WAVE-07A FIX1: P5 wrapper durable ERROR outcome

**Executor:** Gemini 4 Hydrogen, effort high, single writer.

**Branch:** `p5/wave-07-p5` at `3ddf936`. Work on this branch; do not create a new one.

**Source finding:** F1 (MAJOR) in
`D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-07A_COADVISOR_REVIEW.md`.

The base order `WAVE-07A_P5.1-P5.2_CODEX.md` and Amendments 1–3 still govern.
That includes their FROZEN list, LIMITS, and the GIT AND COST section.

## Defect

`tools/meterproof/p5_verify.py:44-109` (`verify_execution`) has two failure
paths that never reach `finalize_p5_execution`:

1. **Oracle failure.** An exception from `oracle_rows_for_snapshot` (line 59)
   propagates out of the wrapper.
2. **Missing or unreadable completion file.** `validate_p5_proof` maps this
   case to ERROR. Line 80 then re-reads `completion.json` and raises.

In both paths, a bound execution ends with no immutable blocked decision or
diff, and the run stays `RUNNING`. Publication still fails closed, so no false
VERIFIED results. The defect is that the D3/D4 durable outcome is missing.

## Required behavior

**Trusted context.** Loading and verifying the sealed snapshot
(`load_proof_snapshot`) establishes the trusted run context.

- If that step fails, no trusted context exists. Raise a typed error.
- The run must remain non-publishable.
- Document this boundary in the receipt, with a test.

**One error boundary after the trusted context.** Every later failure must
result in a persisted ERROR decision through `finalize_p5_execution`. This
covers failures in:

- the descriptor read;
- the oracle;
- proof validation;
- the completion-file read and parse.

Rules for that path:

- Do not re-read unavailable artifacts.
- Keep the original diagnostic, meaning the exception type and message.
- Pass a proof with status ERROR so the finalizer persists ERROR.
- The finalizer must persist ERROR, never VERIFIED.
- Never map an exception to EQUAL or DIFFERENT.

**Known cut refusals.** `CutBlocked` and `RetiredCutError` keep their current
NOT_COMPARABLE mapping.

**What must not change:**

- the frozen `core.comparator` API;
- the publisher CAS, fence, and history logic;
- the finalizer's admission rules, except for an additive way to finalize
  without stream rows when the proof is ERROR, if one is needed.

## Tests (failing first)

Write these tests at `3ddf936` first. Record the failing logs before fixing.

**Public-wrapper controls.** Call `verify_execution` itself, not the
finalizer directly, with:

- (a) an oracle that raises;
- (b) a missing `completion.json`;
- (c) a malformed `completion.json`;
- (d) a descriptor read failure.

Each control must assert:

- a persisted ERROR decision with the diagnostic;
- no VERIFIED result;
- publisher refusal;
- unchanged pointer and version count;
- the run is no longer `RUNNING`, or is in a documented terminal blocked
  state.

**Database.** Use the real DB through the existing integration fixtures
(`db` profile, project containers only).

**Negative control.** Restore the old wrapper behavior in a temporary copy
outside the repo and show that the new tests fail.

**Trusted-context boundary test.** A snapshot-load failure raises the typed
error, and no VERIFIED result appears.

## Re-verification (rerun only what the fix affects)

- Offline contracts and unit tests.
- The P5 admission and integration tests that touch the wrapper.
- Full CI-equivalent `ruff`, `format`, and `mypy`.
- `overlay`, `adr`, and strict hygiene.
- One healthy live P5 execution through `verify_execution` on the final JAR
  `aec260b5…`, giving EQUAL and VALIDATED. This shows the healthy path is
  unchanged.

Unchanged semantics, JAR, and mutation evidence is reused under D13. State
this explicitly in the receipt.

## Records and commits

**Records:**

- Update `docs/gates/G5/P5.1_receipt.md`, adding a FIX1 section.
- Update `docs/milestones/core/P5.md`.
- Update `docs/ops/PROJECT_STATUS.md`.
- Update the `_agent_ops` records.
- Refresh the repo map with `--stage` before the code commit.

**Commits** (explicit paths only):

- `fix(p5.1): persist ERROR for wrapper failures after trusted context`
- `docs(p5): WAVE-07A FIX1 evidence`

Then tear down the project containers.

**Limits:**

- USD 0.
- No push, merge, or gate signoff.
- No provider, key, or cloud calls.
- No host JDK.
- Leave `dataforge-postgres` untouched.

**Attempts:** two evidence-based attempts, then STOP with `RESUME_POINT`.

## Report

Append a "FIX1" section to
`D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-07A_EXECUTION_REPORT.md`
using the EXECUTION REPORT format. The last line must be
`Result: READY_FOR_REVIEW` or `Result: STOPPED`.
