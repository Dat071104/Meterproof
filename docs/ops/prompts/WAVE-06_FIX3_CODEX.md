WORK ORDER — WAVE-06 FIX3 (residual R1: the cut-retirement ledger must fail closed)

Executor: co-advisor Sol xhigh as hard-bug fixer (R1 had two executor attempts). Single writer in this checkout.
Base: branch `p4/wave-06-p4.1-p4.4` @ `43dff3e`. Same branch, local commits only. Parent orders
`WAVE-06_P4.1-P4.4_CODEX.md`, `WAVE-06_FIX1_CODEX.md`, `WAVE-06_FIX2_CODEX.md` (ALLOWED WRITES, FROZEN, STOP IF, GIT
AND COST) still apply. Review source: `D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-06_FIX2_COADVISOR_REVIEW.md`
and the "Re-review of FIX2" section of `docs/ops/reviews/WAVE-06_REVIEW.md`. Everything else in FIX2 is accepted.
Do not touch Java, the JAR, migrations, F2/F3/F4 code or their evidence.

Problem: `tools/meterproof/p4_cut_registry.py:27-33` creates the ledger on read; `assert_current` (`:155-156`)
treats "no history" as legacy. A missing/empty ledger or another selected path re-admits a retired descriptor: setup,
deploy and preflight accept it and comparison can return EQUAL.

H1 — fail closed, smallest change:
- Separate an explicit ledger bootstrap (creates storage + an identity record) from validation. Validation, resume,
  deploy and preflight never create storage; missing, empty, uninitialized or unreadable storage is a typed refusal
  (BLOCKED / NOT_COMPARABLE, never EQUAL/DIFFERENT).
- Replace blanket "no history = legacy" with explicit legacy eligibility recorded at bootstrap (the accepted
  pre-FIX2 descriptors/namespaces), so an unrelated empty or freshly selected ledger cannot re-admit a retired one.
  Constrain the path override (tests may use a bootstrapped temp ledger; a non-bootstrapped path is refused).
- Bootstrap the lab ledger for the live suites through the same public path; no silent auto-bootstrap on validation.
- Failing-first, through the same public entry points: (a) ledger file removed, (b) empty database at the selected
  path, (c) override pointing to another empty path — each must leave retired D BLOCKED (all three currently
  accept D; reproduce first), while declared legacy artifacts and a newly registered generation stay accepted.
  Removing the fail-closed check must make these tests fail.

Then: P4.1 live CDC suite incl. retirement drill; the nine saved final-JAR scenarios through the updated preflight
(all EQUAL as declared legacy); full integration + P2 E2E + offline; CI-scoped ruff/format/mypy, overlay, ADR,
hygiene; gitleaks dir+git; claims audit. Evidence under `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave06\fix3-*`.
First commit this order and the review section as-is (`docs(advisor): WAVE-06 FIX2 re-review and FIX3 order`).
Repo-map refresh `--stage` before the code commit; explicit paths only. Update the P4.1 receipt,
G4_READINESS_SELF_CHECK and the unsigned G4 packet (IN_PROGRESS, owner blank), append "## WAVE-06 FIX3" to
WAVE-06_EXECUTION_REPORT.md (failing-before | commit | passing-after | evidence, normal spacing), Result
READY_FOR_REVIEW. Teardown project resources only; dataforge-postgres untouched; preserve the FIX2 ledger evidence.

Limits: USD 0, local Docker, memory budget per parent order, no host JDK, no Maven, no push/merge/gate signoff, no
provider/key/cloud calls, never read openrouter.env or any key file. Two evidence-based attempts, then STOP with
RESUME_POINT. Do not end your turn after a checkpoint. Never block on your self-reported model name.
