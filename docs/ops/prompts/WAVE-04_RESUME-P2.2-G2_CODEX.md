# WAVE-04 RESUME — P2.2 → G2 packet, with the provider identity ruling (Codex work order)

Paste everything inside the fence into Codex from the repository root. First run
`powershell -NoExit -ExecutionPolicy Bypass -File D:\DATA_ENGINEER\METERPROOF\login.ps1 -NoPause`.

## Why this order exists

Codex stopped P2.2 before writing API code. The STOP is correct, and the gap is wider than reported:
- `contracts/jsonschema/source_receipt.v1.schema.json` (frozen, `additionalProperties: false`) has no `provider_id` or
  `provider_account_ref`.
- `provider_observations` needs both (`0002_core_schema.py:168-173`).
- `provider_attempts` also needs both whenever it carries a generation (`ck_provider_attempt_generation_identity`). The
  P1 APP fixtures do carry generation IDs.
- DOMAIN_SPEC_v1 scopes `provider_generation_id` "per provider account". The account is therefore part of the identity,
  but the receipt cannot say which account it is.

**Ruling (R-D1/R-D2):** treat provider identity the way `tenant_id` is already treated. The server derives it from the
verified API client, and revision `0003` stores it with the receipt at ingest. The worker copies it from there.

Rejected alternatives:
- `source_receipt.v2`: it changes a frozen contract and needs an ADR and an owner decision, for no gain in P2.
- Looking the account up in config at worker time: the result can change after ingest, so it is not evidence.
- Making the columns nullable: it changes ERD keys.

**Pasting approves:** R-D1..R-D5 below. It keeps everything the FIX1→G2 order and WAVE-04 already approved: L-D1..L-D4,
T-D1, M-D1, W4-D1..D11 and the AUTHORIZATION. P2.1 has an advisor APPROVE (`docs/ops/reviews/P2.1_REVIEW.md`).

**Token cost:** one Lane B writer (dbt) plus verifiers, about 1.2–1.4× a single lane.

**Before pasting:** Docker Desktop must be running. There is no provider call, no cost and no push.

**Size: Very Heavy.** The run ends at a STOP, when a subphase runs out of rounds, or with the G2 packet drafted and
unsigned.

```text
@start-here Resume METERPROOF WAVE-04 at P2.2 as written below: P2.2 -> P2.3 -> P2.4 -> G2 packet, two lanes.

ROLE
You are the executor, root agent and Lane A. Claude Code is the advisor. The owner (Dat) signs gates.
This order authorizes what it, WAVE-04_FIX1-G2_CODEX.md and WAVE-04_P2.1-G2_CODEX.md authorize, and nothing more.

SOURCES (read each when you need it; the stricter rule wins; a real conflict is a STOP)
- docs/ops/prompts/WAVE-04_FIX1-G2_CODEX.md:
  - L-D1..L-D4 (lanes), T-D1 (speed) and M-D1 (master report);
  - Phases 2-4 (the checklists Phases 1-3 below build on);
  - the STOP list and GIT AND COST.
  All of it still applies, except where this order changes it.
- docs/ops/prompts/WAVE-04_P2.1-G2_CODEX.md: W4-D1..D11, acceptance per subphase, IN/OUT OF SCOPE, AUTHORIZATION.
- docs/ops/prompts/WAVE-03-04_RUN_TO_G2_CODEX.md: SELF-REVIEW S1-S8, SELF-FIX LOOP, PHASE D.
- RESUME_POINT in PROJECT_STATUS, and CURRENT_TASK (the P2.2 STOP).

START STATE (anything else is a STOP)
- Branch p2/wave-04-p2.1-g2 @ a955afe.
- Uncommitted:
  - your STOP records: P2.md, PROJECT_STATUS.md, and _agent_ops IMPLEMENTATION_LOG, PROJECT_CONTEXT_CARD,
    RISK_REGISTER and archive/IMPLEMENTATION_LOG_2026-12.md;
  - the locked `api` group: pyproject.toml and uv.lock;
  - the advisor files: docs/ops/reviews/P2.1_REVIEW.md, docs/ops/prompts/WAVE-04_FIX1-G2_CODEX.md (status note)
    and this order.
- Worktrees:
  - p2.3 @ 36231ad: a reviewed handoff, not integrated;
  - p2.4 @ a955afe: partial dbt work, uncommitted.
- No meterproof containers or volumes.

DECISIONS (pre-approved by pasting; implement them, do not re-decide)
R-D1 Provider source binding. provider_id and provider_account_ref are not receipt fields. As with tenant_id, the
     server derives them from the verified API client.
     - An entry in METERPROOF_API_CLIENTS_FILE may carry provider_binding {provider_id, provider_account_ref}.
     - provider_id is a lowercase provider slug, for example "openrouter".
     - provider_account_ref is an opaque label the operator assigns to one configured provider account. Never derive it
       from a key or key hash, an email, a user/org/workspace ID, or any provider response field.
     - A receipt with a non-null provider_generation_id (APP or PROVIDER) from a client with no binding -> 422, and
       nothing is written. Receipts without a generation ID need no binding.
     - source_receipt.v1 stays unchanged, so a body that carries these fields is still rejected by the schema.
     - Test and E2E config: the SANDBOX tenant's app client and provider-evidence client both bind
       ("openrouter", "openrouter-sandbox-01"). This label is configuration. It is not evidence about any real account.
R-D2 Persist the binding at ingest, in a new revision 0003. Revision 0002 is committed; never edit it.
     - source_receipts gets nullable provider_id and provider_account_ref, with two CHECKs:
       - both are null, or both are set;
       - both are set whenever provider_generation_id is set.
       The existing append-only trigger already covers the table. The downgrade drops the columns.
     - The API writes the binding in the same transaction as the receipt and its outbox row.
     - The worker copies it into provider_attempts and provider_observations. It never looks it up anywhere else.
     - W4-D2: a duplicate key with the same payload SHA-256 but a different binding -> 409, the same as changed content.
     - ERD.md: add the two columns to SOURCE_RECEIPTS, noted "server-derived from the API client binding (R-D2)". Change
       no key, index or FK.
R-D3 Limitations to record in the P2.2 receipt and RISK_REGISTER:
     - one binding per client, so an app that uses several provider accounts needs one client per account;
     - a wrong operator binding misattributes evidence, and P2 cannot detect it;
     - F1-D3 is unchanged.
R-D4 Pre-existing lint and type debt:
     - full mypy: 31 errors in tests/contracts/test_p1_3_fixture_set.py, tests/unit/test_openrouter_client.py,
       tests/unit/test_p1_2_sanitized_artifacts.py and tests/unit/test_provider_evidence.py;
     - full ruff: I001 in infra/db/env.py and infra/db/versions/0001_baseline.py.
     Fix them in their own commit before the G2 packet:
     - "chore(lint): clear pre-existing ruff and mypy findings";
     - types and import order only, with no behavior change;
     - touch nothing under independent_oracle/ or pipelines/sql_spike/.
     Anything that is not mechanical goes into the G2 limitations instead.
R-D5 Lanes and budgets.
     - P2.2 starts at round 0/3. P2.3 and P2.4 have 3 rounds each.
     - Lane B p2.4 restarts in a fresh W4-D9 writer subagent, in the existing worktree.
       - It may continue the partial work or discard it.
       - Its allowlist and interface are the same as before.
       - Add one note to its capsule: revision 0003 adds two nullable columns that dbt does not need.
     - p2.3 needs no change: the adapter emits v1 receipts, and the binding comes from the client that posts them.

Every phase ends the same way:
- acceptance (WAVE-04), then SELF-REVIEW S1-S8, then the tester verifier;
- records: receipt, P2.md boxes with evidence paths only, PROJECT_STATUS, CURRENT_TASK;
- repo-map refresh and commit;
- master report update.

PHASE 0 — Resume (Lane A, short)
[ ] Session start: Tier 0 and session_start.py (it must report OWNED). Check the START STATE.
[ ] Commit your STOP records: "docs(p2): record P2.2 provider-identity STOP".
[ ] Commit the advisor files unchanged: "docs(advisor): P2.1 approval and P2.2 resume order".
    Set the P2.1 receipt Status to "checkpoint passed — advisor APPROVE". Never PASS.
[ ] Record DEC-0017 in DECISION_LOG: R-D1/R-D2, approved by pasting this order. Close RISK-0019 with a link to it.
[ ] Spawn Lane B p2.4 (R-D5). It runs alongside Phase 1.

PHASE 1 — P2.2 ingest, outbox and worker (build-team + meterproof-failure-drills + meterproof-architecture)
Goal: W4-D2..D5 and R-D1/R-D2, meeting the WAVE-04 P2.2 acceptance.
[ ] Tests first for R-D1/R-D2:
    - an unbound client sending a generation ID -> 422;
    - the binding is stored and copied exactly;
    - a binding mismatch on a duplicate -> 409;
    - a body that carries provider_id -> 422.
[ ] Revision 0003 and the ERD columns.
[ ] The rest of the FIX1->G2 Phase 2 checklist: API, worker, real-process fault tests, 200/409/403/404, the OpenAPI
    export and its match test.
[ ] Receipt docs/gates/G2/P2.2_receipt.md, with the R-D3 limitations and T01/T12 marked "preliminary".
[ ] Commit, including pyproject.toml and uv.lock: "feat(p2.2): ingestion API, atomic outbox and durable worker".

PHASE 2 — Integrate and accept P2.3, then P2.4
[ ] Run the FIX1->G2 Phase 3 checklist unchanged. The E2E posts receipts through the API with the R-D1 test clients.
[ ] Commits:
    - "feat(p2.3): provider and invoice adapters with coverage";
    - "feat(p2.4): dbt reference project";
    - "feat(p2.4): manifest freeze, comparator move and vertical-slice E2E".

PHASE 3 — Lint debt, G2 packet and close (repo-hygiene-team + meterproof-evidence)
[ ] R-D4 commit.
[ ] The FIX1->G2 Phase 4 checklist unchanged:
    - G2_GATE_RECEIPT per W4-D11; add the R-D3 limitations to its limitations;
    - hygiene;
    - runner PHASE D;
    - close: `git worktree remove` both worktrees and keep their branches; no containers, volumes or processes; git
      status clean.

STOP (on top of every STOP in the sources)
- The START STATE does not match.
- R-D1/R-D2 would need a change to source_receipt.v1, to revision 0002, or to an ERD key, index or FK.
- The binding cannot be carried from ingest to the worker without a lookup at worker time.
On STOP, follow the FIX1->G2 procedure: finish the atomic step, write RESUME_POINT and CURRENT_TASK, update the master
report, and report what failed, where, the evidence, and the action needed.

GIT AND COST
- As in FIX1->G2: local commits with explicit paths only.
- NO push, merge, rebase, amend, cherry-pick or tag.
- USD 0, and no provider call.

FINISH
- One EXECUTION REPORT per step (Phase 0, P2.2, P2.3, P2.4, lint, G2 packet), each with a "Verification rounds" line and
  a "Self-review" line.
- Lanes and wall-clock time per phase. For each subagent: its role, the skill files it read, and its result.
- The runner's D3 message: a 5-line summary and "Next (owner)".
```

## After Codex finishes

1. In Claude Code, run `/meterproof-advisor review WAVE-04`, then `/meterproof-advisor gate G2`.
2. The owner signs G2, merges p1 and then p2 into `main`, and pushes.
3. Lite L0 then becomes eligible. P3 also needs the G1 cost condition met first.
