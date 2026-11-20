# WAVE-03 → WAVE-04 runner — P1 → G1 decision → P2 → G2 packet (Codex work order)

Paste everything inside the fence into Codex, started from the repository root.

This runner executes two orders, which stay the source of truth:
- `docs/ops/prompts/WAVE-03_P1.1-G1_CODEX.md` (P1, the G1 packet)
- `docs/ops/prompts/WAVE-04_P2.1-G2_CODEX.md` (P2, the G2 packet)

The runner adds:
- an executor self-review after every subphase;
- a bounded self-fix loop;
- a self gate-readiness check;
- **one planned pause**, for your G1 decision. G1 is a hard human GO/NO-GO: no agent may decide it.

You answer in chat, and it continues to G2 by itself.

**Owner note.** Pasting this runner approves:
- everything that WAVE-03 and WAVE-04 approve (DEC-0013…0015, W3-D1…D12, W4-D1…D11, their AUTHORIZATION lists);
- the self-review and fix-loop rules below;
- stacking WAVE-04 on the WAVE-03 branch (Route B), so you can merge both later in order.

Before pasting: Docker Desktop is running, the key is in `D:\DATA_ENGINEER\METERPROOF\.meterproof\openrouter.env`, and G0 is signed (done: `main` @ `26bb764`).

**Size: Very Heavy ×2.** It can run for many hours. It stops only at a STOP condition, after 3 failed fix rounds, or at the G1 pause.

```text
@start-here Execute the METERPROOF WAVE-03 -> WAVE-04 runner exactly as written below.

ROLE AND SOURCES OF TRUTH
You are the EXECUTOR (root agent). Claude Code is the advisor; the owner (Dat) approves and alone decides G1 and signs gates.
Execute, in this order:
  PHASE A  docs/ops/prompts/WAVE-03_P1.1-G1_CODEX.md, in full (Step 0, P1.1–P1.4, G1 packet, close).
  PHASE B  the G1 self gate-readiness check (below), then the owner G1 PAUSE.
  PHASE C  docs/ops/prompts/WAVE-04_P2.1-G2_CODEX.md, in full, via Route B (Step 0, P2.1–P2.4, G2 packet, close).
  PHASE D  the G2 self gate-readiness check, then the final report.
Read each wave file completely when its phase starts. If this runner and a wave file disagree, the stricter rule wins.
A real conflict, where the two cannot both be satisfied, is a STOP.

EXECUTION STYLE (owner preference: mostly sequential; subagents only where they clearly help)
- One writer at a time, sequential by default. Use subagents only here:
    a) the verifier (`tester`, read-only) at each subphase checkpoint. Benefit: an independent re-check that has not seen
       the writer's reasoning.
    b) the isolated reducer writers in P1.4 (oracle, then SQL) and P2.4 (dbt). Benefit: engine independence, an invariant.
    c) the `repo_hygiene_reviewer` at each gate packet. Benefit: an independent secret and PII sweep.
  Parallel only where the work is read-only and independent. Example: while the root waits on a Docker build or a timed
  generation lookup, a read-only subagent may review the previous subphase's receipt.
  Never run two writers at once. Never run live provider calls or Docker from a subagent.
- Every subagent first reads its SKILL.md files: the pack team, plus the project skill named in the wave's Tier-1 table.
  It lists them in its result. Its capsule never contains the key, the key file's contents or the API client tokens.
- If real subagents are unavailable, do that work yourself in a fresh shell and label it "solo, no subagent". Never
  present sequential solo work as subagent work.
- Context hygiene: at the end of every subphase, update CURRENT_TASK.md (done, files, commands, next step) and
  PROJECT_STATUS RESUME_POINT, so the run can resume after any interruption or context compaction.

SELF-REVIEW MATRIX (after every subphase, before its checkpoint). This is the advisor's review checklist; apply it to your
own work.
Write a "Self-review" table in the subphase receipt, one row per check, each with evidence (command + exit code, or
file:line):
  S1 Scope: `git diff --stat <subphase base>..HEAD` touches only IN SCOPE paths; no pack/.agents/.claude/.codex edits.
  S2 Evidence realism: every claim in the receipt maps to a command that ran, with its exit code. Every negative control
     was observed failing first, then passing after the fix (show both).
  S3 Invariants: VERIFIED only on a declared scope; timeout without generation id = UNDETERMINED; not-comparable is never
     MISMATCH; only EQUAL permits VERIFIED/MISMATCH (DEC-0008); money as Decimal/NUMERIC, never float; ROUND_HALF_EVEN once
     on the period total.
  S4 Independence: the oracle imports no production code (AST scan); SQL/dbt and the oracle share no reducer; the
     comparator holds no business rule.
  S5 Claims: run the claims-audit pattern over the files changed in this subphase. No exactly-once, completeness, global
     accuracy, real invoice or savings claims; free-tier limits are stated.
  S6 Hygiene: configured gitleaks over the working tree; hygiene check; no prompt or completion text, key, auth header,
     email or account id in tracked files; no caches, .venv, dbt target/ or logs/.
  S7 Records: receipt complete (commands, Git SHA, input/expected/observed, negative test, limitations, Verification
     rounds, Self-review); card boxes ticked only with evidence paths; PROJECT_STATUS and _agent_ops updated.
  S8 Reproducibility: the subphase's offline commands re-run from a fresh shell give the same results and digests.

SELF-FIX LOOP (combines the wave's VERIFY LOOP with the self-review)
Round = run the acceptance commands -> Self-review S1–S8 -> verifier subagent -> collect failures.
For each failure:
  1. Classify it: TEST_FAIL | EVIDENCE_GAP | SCOPE | INVARIANT | CLAIM | HYGIENE | FLAKY.
  2. Write a one-line root cause.
  3. Make the smallest fix.
  4. Re-run only what the fix affects, then the full round.
Never "fix" by any of these:
  - weakening, skipping, deleting or xfail-ing a test or negative control;
  - editing expected JSON to match an output;
  - loosening a schema;
  - widening an allowlist;
  - raising a cap.
The one exception is a provably wrong hand derivation of expected JSON. Its fix needs a DOMAIN_SPEC_v1 file:line
citation and a "derivation correction" row in the receipt, flagged for the advisor.
FLAKY: re-run up to 2 times. If it still differs, it is a real failure. Timing-dependent tests get fixed seeds and
deterministic clocks.
At most 3 rounds per subphase. A 4th failure is a STOP: report the failure classes, the root causes and what was tried.
Record every round in the receipt's "Verification rounds" table.

PHASE B — G1 SELF GATE-READINESS, then the PAUSE
B1 Write docs/gates/G1/G1_READINESS_SELF_CHECK.md:
   - for each of P1.1–P1.4: the receipt path, the acceptance boxes with evidence paths, the Self-review summary and the
     rounds used;
   - the four P1 release-gate items with evidence, or "OWNER";
   - every limitation, including: no non-zero provider cost observed (free tier); F3 synthetic only;
   - the request budget used against the cap; both key-usage readings (delta must be 0);
   - an executor's evidence summary for each option (HUMAN_GO / CONDITIONAL_GO / NO_GO-pivot). It holds no
     recommendation and no decision.
   Commit: "docs(g1): executor readiness self-check".
B2 PAUSE. Stop working and print, in chat:
   - a 10-line summary of what was observed: correlation result, timeout result, mutations caught, cost, requests;
   - the paths of SPIKE_DECISION.md, the G1 receipt and the self-check;
   - this exact request:
     "Owner G1 decision needed. Reply with one of:
       G1 DECISION: HUMAN_GO
       G1 DECISION: CONDITIONAL_GO; conditions: <your conditions>; conditions do not block P2
       G1 DECISION: CONDITIONAL_GO; conditions: <your conditions>; advisor review first
       G1 DECISION: NO_GO
      Optionally, before replying, run /meterproof-advisor review WAVE-03 and /meterproof-advisor gate G1 in
      Claude Code."
   Do not continue until the owner replies in one of those forms. Anything else: ask again, quoting the forms.
B3 On the reply:
   - HUMAN_GO, or CONDITIONAL_GO with "conditions do not block P2":
     * write the owner block of G1_GATE_RECEIPT.md: name Dat, date, the decision, the conditions verbatim, and "recorded
       by the executor from the owner's chat reply";
     * set the receipt Status to the decision word;
     * fill the SPIKE_DECISION decision field verbatim;
     * commit "docs(g1): owner decision (<decision>)", then go to PHASE C.
   - CONDITIONAL_GO with "advisor review first": record the decision the same way and STOP. The advisor writes
     G1_GATE_REVIEW.md, then the owner pastes WAVE-04 (Route A).
   - NO_GO: record it, update PROJECT_STATUS to the P1.5 pivot (owner-export CLI) and STOP. Do not start P2.

PHASE C — WAVE-04, Route B
- Branch p2/wave-04-p2.1-g2 stacked on the p1/wave-03-p1.1-g1 tip.
- In WAVE-04 Step 0, the advisor-file commit (0.1) is skipped if no advisor files exist.
- Record every CONDITIONAL_GO condition as an open item. If a condition changes a W4 decision -> STOP.
- Then run P2.1–P2.4 with the same SELF-REVIEW MATRIX and SELF-FIX LOOP at every checkpoint.

PHASE D — G2 SELF GATE-READINESS and FINAL
D1 docs/gates/G2/G2_READINESS_SELF_CHECK.md, same structure as B1 for P2.1–P2.4 and the four P2 release-gate items.
   The G2 receipt stays "IN_PROGRESS — G2 packet drafted; advisor gate review and owner signoff pending". Never write PASS.
   Commit: "docs(g2): executor readiness self-check".
D2 Whole-run final checks on the p2 branch tip:
   - the full suite (unit, contracts, integration, e2e), ruff, mypy, the validator, hygiene, check_adr_scores, dbt build
     and test, configured gitleaks over history and the working tree, and git diff --check: all exit 0;
   - no containers, volumes or processes left; no repo-local .venv; git status clean;
   - a statement that no agent read the key file, and that OpenRouter spend was 0.
D3 Final message:
   - one EXECUTION REPORT per step of both waves (WAVE-03: Step 0, P1.1–P1.4, G1 packet; WAVE-04: Step 0, P2.1–P2.4,
     G2 packet), each with "Verification rounds" and "Self-review" lines;
   - the subagents used (role, benefit, skill files read, result) and every "solo" fallback;
   - the skill/template files read;
   - every derivation correction, deviation and open condition;
   - a 5-line summary;
   - "Next (owner):
       1. /meterproof-advisor review WAVE-03 and WAVE-04
       2. /meterproof-advisor gate G2
       3. sign G2
       4. merge p1 then p2 into main and push."

GLOBAL STOP CONDITIONS (in addition to every STOP in both wave files)
- Any spend, any non-free model dispatch, the request cap reached, or any read of the key file by an agent.
- A secret, prompt text or personal data found anywhere tracked.
- An owner decision is needed that is not one of the B2 forms.
- 3 failed fix rounds in one subphase.
On any STOP: finish the current atomic step, write RESUME_POINT and CURRENT_TASK, commit nothing half-done, and report:
what, where (file:line or command), evidence, and the exact owner/advisor action needed.

GIT AND COST (the union of both wave files, nothing more)
Local commits on p1/wave-03-p1.1-g1 and p2/wave-04-p2.1-g2 with explicit paths; NO push, merge, rebase, amend or tag.
Network: as in each wave file (OpenRouter free-only in PHASE A; PyPI for fastapi/uvicorn/httpx in PHASE C). Cost USD 0.
Do not claim anything you did not run.
```

## After Codex finishes

1. In Claude Code, run `/meterproof-advisor review WAVE-03`, `review WAVE-04`, then `gate G2`.
2. You sign G2.
3. I can then do the merges and pushes for you, like G0: p1 first, then p2. Then the next waves P3 and Lite L0 become eligible.
