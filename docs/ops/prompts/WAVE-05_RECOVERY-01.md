# WAVE-05 — Recovery 01 (after the P3.1 checkpoint STOP)

Advisor, 2026-12-02. Wins over the order and Amendment 01 where they differ. The STOP at `7830d47` was honest and
correct under the letter of the order; this recovery defines how the missing negative-first evidence is replaced, so
the wave can continue without rework. Owner direction: big phases, flexible workflow, no over-engineering.

```text
@start-here Execute METERPROOF WAVE-05 Recovery 01, then continue the wave (P3.1 close-out -> P3.2 -> P3.3 -> P3.4 ->
Phase 5) per docs/ops/prompts/WAVE-05_P3.1-P3.4_CODEX.md + WAVE-05_AMENDMENT-01.md + this file (this file wins).
Executor: gpt-6.1-sol, effort medium.

START STATE: branch p3/wave-05-p3.1-p3.4, HEAD 7830d47; the 27 uncommitted P3.1 WIP files listed in
D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-05_EXECUTION_REPORT.md (inventory sha 100b79f9...), REPO_MAP.md,
the CRLF-only status of tests/fixtures/p1_sandbox/p1.1_app_observations.json (leave its bytes as they are; a separate
lane fixes the LF/CRLF pin issue via .gitattributes), and this untracked file. Anything else -> STOP. Commit this file
first: "docs(advisor): WAVE-05 recovery 01".

R1 — Negative-control evidence (replaces chronological test-first for already-written code)
- For behaviour implemented before its failing test, a MUTATION CONTROL is accepted as the negative control: disable or
  revert exactly that guard/behaviour (temporary edit or a targeted SQL drop inside the test transaction), run the
  covering test, log it FAILING for the expected reason, restore, log it passing. One log line per guard in a table in
  the P3.1 receipt (guard -> test -> mutation -> failing log -> passing log).
- The backdating test that passed under the old blanket rejection must be strengthened so it distinguishes the new
  revision-ordering rule from the old rejection (show a case the old code mishandles), then mutation-controlled.
- For NEW code from here on: write the test first when practical; if you miss it, use a mutation control. Never STOP
  only because of test chronology; STOP only for missing evidence that cannot be produced, or the order's real STOP
  conditions.

R2 — Close P3.1
- Fix the 15 ruff findings; ruff format; mypy (MYPYPATH=tests/integration; exclude
  (test_dbt_seed_fixture|stub_openrouter)\.py$).
- Run the FULL integration suite on a fresh DB (the 12 failures logged before alignment must be resolved or each one
  justified as an intended behaviour change with the test updated in the same commit), plus offline contracts+unit.
- Commit P3.1 source with explicit paths (feature commit) + receipt update; REPO_MAP refresh with --stage per the pack
  rule. Checkpoint = advisor-free: record the evidence and continue directly to P3.2 (no waiting for a review).

R3 — Continue P3.2, P3.3, P3.4, Phase 5 in one run, with a checkpoint commit after each subphase. Round budgets reset
to 0/3 per subphase. Keep the out-of-scope list (no SERIALIZABLE, no global locks, no bitemporal framework, no object
store, no new hashing deps).

R4 — Interaction with the parallel G1C lane (worktree g1c-paid-cost): do not touch services/spike_app/** or
docs/gates/G1/** or .gitattributes; the advisor merges that lane later. The G1 non-zero-cost condition stays OPEN in
the G3 packet unless the advisor tells you otherwise.

FINISH: as in the order (G3 unsigned packet, PROJECT_STATUS, _agent_ops, EXECUTION REPORT overwritten at
D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-05_EXECUTION_REPORT.md). Docker resources torn down. USD 0.
Git: local commits on this branch with explicit paths; NO push, NO merge.
```
