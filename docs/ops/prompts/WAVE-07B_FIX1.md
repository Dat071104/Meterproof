# WAVE-07B FIX1: legacy finalizer, R6 provenance, receipt accuracy, T12 control

**Executor:** Gemini 4 Hydrogen, effort high. You are the only writer.

**Branch:** `p5/wave-07-p5` at `5eb96e6`. Do not create a new branch.

**Source:** the findings F1–F4 in
`D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-07B_COADVISOR_REVIEW.md`.
WAVE-07B Rev 2 and Amendment 1 still govern. That includes FROZEN, LIMITS, GIT AND COST, R6, R7 and R9.

## F1 (MAJOR): restore the legacy finalizer

**Defect.** Commit `34ae87e` applied the R1 INCOMPLETE classification to both
finalizers. `core/publication/verification.py:134` now changes the legacy
`finalize_execution` verdict. R1 authorized only `finalize_p5_execution`.

**Fix:**

- Restore the legacy verdict expression byte-for-byte as it was at `ca68f2d`.
- Keep the R1 classification only in `finalize_p5_execution`.
- A shared helper is fine, but only the P5 path may call it.

**Failing-first test:**

- Add a legacy unchanged-behavior regression. On the same known-missing invoice
  snapshot, `finalize_execution` must persist `UNDETERMINED`.
- Run it at `5eb96e6` first and record the failure there.
- Keep the existing R1 P5 controls green.

**Re-verification (successor freeze v5):**

- Offline contracts and unit tests.
- P5 admission, wrapper and T08 controls.
- Every P3 or publication integration test that uses the legacy finalizer.
- The full integration suite.

Record every affected binding. Never relabel earlier runs.

## F2 (MINOR): R6 reuse provenance

Regenerate `wave07b/r6-reuse-proof.json` so that it:

- keeps each row's actual original tested SHA (`eae4119` where the row
  checkpoints say so) and keeps it separate from the hash-generation SHA;
- lists dependencies per claimed assertion: runner function, helpers,
  fixtures, patches, lock, and the relevant production code;
- includes a function-level dependency proof for T11.

**T08 and T09:** these rows run dbt, and dbt's exclusion SQL changed under
F-07B-1. Either link the fresh freeze-v4/v5 integration evidence that covers
their assertions, or rerun T08 and T09 at v5. Rerunning is preferred.

## F3 (MINOR): receipt accuracy (R9)

Correct these receipts:

- **T05, T06, T07, T08, T12.** Fill in exact per-case manifest, bundle and
  descriptor hashes and resolvable per-trial artifact paths. Add vectors and
  checkpoints where they apply. Fields that do not apply say `NOT_APPLICABLE`,
  with the tier and the reason.
- **T05.** Correct the V1 knowledge cut to what the test actually uses.
- **T06.** Separate the validated transport proof from failed business
  coverage. The seven manual-population mutant denials happened with
  `coverage.passed=false`. Do not imply they had otherwise-eligible baselines.
  The MP-004 pricing control is the covered, eligible-baseline case.
- **T12.** Remove the dead-letter claim, or add a real dead-letter assertion
  that passes.

Update `RUN_MATRIX.md`, `P5.3_receipt.md`, the metrics notes and the G5
crosswalk to match.

## F4 (MINOR): T12 causal control

Fix `tests/integration/test_p5_t12_auth.py:116-125` so that, with the guard
removed:

- a successful bypass response is required: 201 with the expected (foreign)
  tenant behavior;
- the corresponding persisted writes are verified;
- any other status, 503 included, fails the control.

Then restore the dependency and show the original rejection and zero-write
assertions. Keep the control isolated.

**Failing-first:** a probe that returns 503 must now fail the control. Record
this before the fix.

Rerun T12 at v5.

## Close

**Commits** (explicit paths only):

- `fix(p5.3): restore legacy finalizer verdict; R1 only on P5 path`
- `test(p5.3): strict T12 causal control`
- `chore(p5.3): successor freeze v5`
- `docs(p5): WAVE-07B FIX1 evidence`

Refresh the repo map with `--stage` before the code commits.

**Final checks:**

- CI-equivalent `ruff`, `format` and `mypy`.
- `overlay`, `adr` and strict hygiene.
- Gitleaks tree, plus its negative control.
- Claims audit, plus its negative control.
- Project-only teardown.

Leave the G5 receipt at `PENDING_OWNER_SIGNOFF`. P5.4 Verification and the
release boxes stay unchecked.

**Limits:**

- USD 0.
- No push, merge, signoff or PASS.
- No provider, key or cloud calls.
- No host JDK.
- Do not touch `dataforge-postgres`.

**Attempts:** two evidence-based attempts per defect, then STOP with a
`RESUME_POINT`.

**Report:** append a "FIX1" section to `WAVE-07B_EXECUTION_REPORT.md`. The
last line must be `Result: READY_FOR_REVIEW` or `Result: STOPPED`.
