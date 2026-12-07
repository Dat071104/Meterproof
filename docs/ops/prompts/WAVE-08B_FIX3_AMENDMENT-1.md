# WAVE-08B FIX3 Amendment 1: resume after STOP; one bounded N3 attempt

**Status:** advisor decision, 2026-12-07. It answers the FIX3 STOP at `614d1ce`. The owner may override. The rest of `WAVE-08B_FIX3.md` is unchanged.

## Clarification: the attempt ceiling applies per finding

The two-attempt ceiling applies to each finding separately. Reaching it on N3 does not stop work on the other findings.

- **N1 and N2:** have no failed attempt. Their live acceptance runs were never executed. Running them now is verification, not a new attempt.
- **N4 and N5:** were never attempted.

Complete all four now.

## N3: one further attempt (attempt 3)

**Defect.** The remaining failure is a false positive. The legitimate disclosure in `docs/gates/G6/P6.4_receipt.md:32` ("No public deployment, uptime, availability, exactly-once, global completeness/accuracy, or synthetic money-saved claim.") is flagged.

**Why this attempt is safe.** The guard now rejects every bypass mutant, so it is failing closed. Fixing a false positive does not loosen security, provided the mutants stay rejected.

**Fix.** Choose one:

- **(a) Recognize one bounded negated enumeration form in the claims audit.** The form is a negator (`No` / `not` / `without`), then a comma or `or`/`and` list of claim nouns, then a terminal noun (`claim`, `claims`, `guarantee` or `guarantees`). The list must contain no verb, no subject pronoun and no adversative, and must stay inside one clause.
- **(b) Reword the disclosure** into separate negated sentences that the current grammar already accepts. Keep the meaning, and give each claim class its own negation. Apply the same pattern to any other public text that the audit flags.

**Acceptance:**

- Every existing mutant stays rejected. That includes both N3 reviewer mutants (`without public deploy it is production ready`; `No public deployment, our service offers guaranteed availability.`), the original six, the four `but` mutants and the semicolon and `yet` probes.
- Add one mutant that wraps an affirmative claim inside an enumeration-like sentence, for example `No public deployment, uptime, or our service is production-ready claim.` It must be rejected, or you must give a written reason why form (a) cannot match it.
- The full claims audit over the current public text passes.

**Capture the native pytest exit code** and assert it is 0 before staging. The FIX3 deviation recorded at `9e5a445`, where a failing state was committed, must not recur.

If attempt 3 fails, leave N3 PENDING and continue with everything else.

## Then

Run the full FIX3 "Regression and close" list:

- the live WAL drill and the SEC-13 live tests;
- the small-budget refusal;
- the runbook verifier over the new live artifacts;
- the C4 manifests before and after;
- CI-path ruff, format and mypy;
- offline contracts and unit tests;
- overlay, ADR and strict hygiene checks;
- Gitleaks plus its negative control;
- full receipt revalidation at the tested SHA;
- project-only teardown.

Then update the receipts, G6, `PROJECT_STATUS` and `_agent_ops` so that each item's status matches its evidence. The report's last line must be `Result: READY_FOR_REVIEW` or `Result: STOPPED`.
