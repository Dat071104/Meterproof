# WAVE-04 — G1 reconciliation → P2.1–P2.4 (durable vertical slice + SQL/dbt) → G2 packet (Codex work order)

Paste everything inside the fence into Codex, started from the repository root.

**Gated order.**
- This order was written before G1 was decided (DEC-0015). Paste it only after one of these:
  - the owner wrote `HUMAN_GO` in `docs/gates/G1/G1_GATE_RECEIPT.md`; or
  - the owner wrote `CONDITIONAL_GO` and the advisor's `docs/ops/reviews/G1_GATE_REVIEW.md` says "WAVE-04 may proceed" and lists the conditions it reconciled.
- Step 0 checks this and stops otherwise.
- If the WAVE-03 review requested changes, the advisor sends a fix order first.

**Owner note.** Pasting this order approves:
- the pre-approved decisions W4-D1…W4-D11;
- the subagent use under MODE;
- the PyPI additions listed under AUTHORIZATION.

There is no provider call and no cost.

**Size: Very Heavy.** Five steps, a local Docker database, an API process, a worker and dbt. Docker Desktop must be running.

```text
@start-here Execute METERPROOF WAVE-04 exactly as written below: Step 0 (G1 reconciliation and close-out), P2.1, P2.2,
P2.3, P2.4, then the G2 packet.

ROLE
You are the EXECUTOR (root agent). Claude Code is the advisor/reviewer; the repository owner approves. This order
authorizes everything under AUTHORIZATION and nothing else.

Repo root: D:\DATA_ENGINEER\METERPROOF\Meterproof
Expected start (one of two routes):
  Route A (advisor-reviewed):
    - main contains the merged WAVE-03 branch;
    - docs/ops/reviews/WAVE-03_REVIEW.md has no open CHANGES_REQUESTED.
  Route B (chained from docs/ops/prompts/WAVE-03-04_RUN_TO_G2_CODEX.md):
    - HEAD is the tip of p1/wave-03-p1.1-g1 with a clean tree;
    - the owner's G1 decision was given in this chat in the exact form defined by that runner.
  Both routes require the owner's G1 decision recorded in docs/gates/G1/G1_GATE_RECEIPT.md. Either:
    * HUMAN_GO; or
    * CONDITIONAL_GO, whose conditions are either reconciled in docs/ops/reviews/G1_GATE_REVIEW.md ("WAVE-04 may
      proceed"), or stated by the owner as "conditions do not block P2".
  Uncommitted: only advisor files named in a G1 gate review (commit them unchanged in 0.1).
  NO_GO, no decision, or any other state -> STOP and report. Do not start P2.
Branch: create p2/wave-04-p2.1-g2 from main (Route A) or stacked on the p1/wave-03-p1.1-g1 tip (Route B; the owner
merges both in order later).

MODE: Very Heavy. Autonomous for in-scope work: plan into CURRENT_TASK.md and proceed, without waiting for the build-team
step-7 confirmation. One writer at a time. Pasting this order confirms the subagent use and its token cost (DEC-0015).
  - Root agent: the only one that commits, writes _agent_ops and runs Docker or servers.
  - Verifier subagent per subphase: role `tester` (read-only), see VERIFY LOOP.
  - P2.4 only: one isolated writer subagent for the dbt project (W4-D9).
  - End of wave: role `repo_hygiene_reviewer`.
  - Every subagent first reads its SKILL.md files and lists them in its result.
  - If real subagents are unavailable, do the work solo in a fresh shell and say "solo, no subagent" in the receipt.

ENVIRONMENT RULES: as in docs/ops/DEV_BOOTSTRAP.md and WAVE-03:
  - external uv environment and caches; PYTEST_DISABLE_PLUGIN_AUTOLOAD=1; PYTHONDONTWRITEBYTECODE=1;
  - process exit codes only;
  - Docker on 127.0.0.1 with `down -v` after every run.
  Servers and workers started by tests bind to 127.0.0.1 only and are killed in teardown. A leftover process is a failure.

=== SESSION START AND SKILL LOADING ===
Tier 0, once: AGENTS.md (root) -> pack AGENTS.md -> START_HERE.md; session_start.py (must report OWNED); SESSION_BRIEF,
  OPERATING_RULES, CURRENT_TASK; PROJECT_STATUS.md; ADVISOR_EXECUTOR_WORKFLOW.md; DECISION_LOG DEC-0008, DEC-0013..0015 and any
  G1 decision record; TEAM_ROUTER.md (routing is fixed below).
Tier 1, per step (read when the step starts):
  | Step             | Pack team         | Project skill                                         |
  | 0  G1 close-out  | repo-hygiene-team | meterproof-evidence                                   |
  | P2.1 schema      | build-team        | meterproof-architecture                               |
  | P2.2 ingest      | build-team        | meterproof-failure-drills, meterproof-architecture    |
  | P2.3 adapters    | build-team        | meterproof-evidence                                   |
  | P2.4 dbt + E2E   | build-team        | meterproof-differential-replay                        |
  | verifier         | tester-team       | the step's project skill(s)                           |
  | G2 packet        | repo-hygiene-team | meterproof-evidence                                   |
Tier 2: build-team/PONYTAIL_RULES.md + SELF_REVIEW_CHECKLIST.md; GATE_RECEIPT_TEMPLATE.md. Use explore.py --impact only
  before editing existing code with callers (services/spike_app, tools/meterproof/p1_spike.py).
Tier 3: each step's READ list.
Business rules source: DOMAIN_AND_EVIDENCE_CONTRACT.md; DOMAIN_SPEC_v1.md (contract v1 FROZEN); SOURCE_CUT_PROTOCOL.md;
  docs/architecture/ERD.md (the planned keys are binding); the ADRs accepted at G0; the G1 decision and conditions;
  W4-D1..D11. Anything they do not cover is a STOP question. List every skill/template file read, by you and by each
  subagent.

=== VERIFY LOOP (after every subphase) ===
V1 Root runs every acceptance command and records the exit codes.
V2 The `tester` subagent reads tester-team/SKILL.md and the step's project skill first. It re-runs the offline commands
   that need no Docker or server, reviews the Docker/E2E logs the root saved outside the repo, tries at least one
   adversarial input (for example a malformed receipt, a cross-tenant id or a duplicate with changed content), and checks
   the receipt's claims against the outputs. It returns PASS or FAIL items with file:line.
V3 On any FAIL: root fixes it (smallest change) and repeats V1 and V2. At most 3 rounds per subphase, recorded in a
   "Verification rounds" table in the receipt. A 4th failure is a STOP.

=== STEP 0 — G1 reconciliation and close-out (repo-hygiene-team + meterproof-evidence) ===
0.1 Commit any advisor files named in G1_GATE_REVIEW.md, unchanged. Message: "docs(advisor): G1 gate review".
0.2 Copy the owner's G1 decision; never infer it:
    - P1.md: tick P1.5 and the release-gate boxes with evidence paths. Status = PASS for HUMAN_GO, or the owner's
      CONDITIONAL_GO wording.
    - milestones.json: only if the validator requires it.
    - PROJECT_STATUS: P2 / G2 IN_PROGRESS.
0.3 Write every CONDITIONAL_GO condition into PROJECT_STATUS and the P2.md Reviewer-note-free area (RESUME_POINT) as an
    open item. If a condition changes any W4 decision below -> STOP.
0.4 Run the validator, hygiene and the test suite; all must exit 0. Commit: "docs(g1): record owner decision and close P1".
CHECKPOINT 0: validator green with P1's recorded status; the conditions are recorded.

DECISIONS PRE-APPROVED BY THE OWNER (P2). Implement them; do not re-decide. A conflict with frozen contract v1, the ERD
keys or an accepted ADR is a STOP, reported with file:line.
W4-D1 Schema scope (P2.1).
      - Alembic revisions 0002+ in infra/db/versions/, schema `meterproof`, following docs/architecture/ERD.md for:
        REQUEST_INTENTS, PROVIDER_ATTEMPTS, SOURCE_RECEIPTS, PROVIDER_OBSERVATIONS, INVOICE_IMPORTS, PRICE_POLICIES,
        OUTBOX_EVENTS, JOB_LEASES, SOURCE_MANIFESTS, REPLAY_RUNS, BATCH_CANDIDATES, VERIFICATION_DECISIONS and
        REPORT_VERSIONS.
      - NOT in P2: RAW_DELIVERY_AUDIT and SHADOW_CANDIDATES (P4), PUBLICATION_POINTER and the CAS writer (P3),
        AUDIT_LOG (P3).
      - Money is NUMERIC(24,12). Timestamps are timestamptz. tenant_id leads every tenant-owned key and FK. The ERD
        "Planned key constraints" table is binding, including the partial unique key on provider_generation_id.
      - Append-only for REQUEST_INTENTS, PROVIDER_ATTEMPTS, SOURCE_RECEIPTS, PROVIDER_OBSERVATIONS and INVOICE_IMPORTS:
        a trigger rejects UPDATE and DELETE, and a test proves it.
      - OUTBOX_EVENTS and JOB_LEASES hold mutable state.
      - Every revision has a working downgrade.
      - PRICE_POLICIES is seeded only with demo-v1 (unit price 0.05, ROUND_HALF_EVEN), effective from the 2026-11-01_UTC
        period start.
W4-D2 Idempotency (P2.1/P2.2).
      - Same (tenant_id, source_kind, source_event_id) with an identical canonical payload SHA-256 -> one row; the call
        returns the existing source_receipt_id with HTTP 200.
      - Same key with a different payload SHA-256 -> HTTP 409 and nothing written; the conflict goes into a receipt-
        conflict response and the log, without the payload.
      - Distinct retries (new provider_attempt_id) are always new rows.
W4-D3 Ingestion API (P2.2), services/ingestion_api/, FastAPI. Private: binds 127.0.0.1.
      - Endpoints: POST /v1/source-receipts; GET /v1/source-receipts/{source_receipt_id} (tenant-scoped); GET /healthz.
      - Auth: Authorization: Bearer <token>. Tokens map to a tenant through a JSON file at METERPROOF_API_CLIENTS_FILE
        (outside the repo; tests create a temp one). The file stores only SHA-256 token hashes.
      - tenant_id is derived from auth. A body tenant_id that differs -> 403 (T12 spoofing). Reading another tenant's
        receipt -> 404 (T12 cross-tenant).
      - Validate the body against contracts/jsonschema/source_receipt.v1.schema.json, unchanged.
      - In ONE database transaction, insert the source receipt and its OUTBOX_EVENTS row, then commit, then respond.
      - The OpenAPI document is exported to docs/contracts/openapi/ingestion_api.v1.json and a test checks that it matches
        the running app.
W4-D4 Durable worker (P2.2), services/durable_worker/.
      - It leases OUTBOX_EVENTS through JOB_LEASES with FOR UPDATE SKIP LOCKED, a lease_until expiry and a lease owner.
      - Processing normalizes a receipt into REQUEST_INTENTS, PROVIDER_ATTEMPTS and PROVIDER_OBSERVATIONS idempotently,
        by the ERD keys.
      - Retries use exponential backoff (base 2 s, cap 60 s, jitter off in tests). After 5 failed attempts the job is
        marked DEAD (the DLQ) with the error class, no payload.
      - A re-run after a crash must produce no duplicate side effects.
W4-D5 Fault injection (test only). METERPROOF_FAULT is read only when METERPROOF_TEST_MODE=1:
      - crash_after_commit: the API process exits (os._exit) after the DB commit and before the HTTP response;
      - crash_after_side_effect: the worker exits after writing its side effect and before releasing or marking the
        lease.
      Tests start real processes (uvicorn subprocess, worker subprocess) against the db profile. The client retries.
      Expect exactly one receipt, one outbox row and one canonical side effect, and nothing lost (T01 and T12
      preliminary, called "preliminary" in the receipt: no Kafka is involved yet).
W4-D6 Source adapters (P2.3), core/evidence/adapters/.
      - openrouter_generation.py parses the sanitized P1 generation snapshots (tests/fixtures/p1_sandbox/) into PROVIDER
        receipts. It uses Decimal parsing (parse_float=Decimal) and follows the P1.2 mapping. No live call.
      - invoice_csv.py implements a format specified in docs/contracts/INVOICE_CSV_v1.md: columns, UTF-8, header row,
        decimal strings and a SHA-256 checksum per file. It works on synthetic CSV fixtures only, origin SYNTHETIC.
      - Each import writes coverage JSON: segments expected vs received, exclusions with reasons, source timestamps and
        file checksum.
      - Exception codes are enumerated in docs/contracts/EXCEPTION_CODES.md and used by both adapters.
      - A known missing segment gives INCOMPLETE; an irreducibly unknown attempt gives UNDETERMINED (tests for both).
      - Logs never contain prompt or completion text, tokens or keys; a test greps the captured logs for a planted
        marker.
W4-D7 Source manifest (P2.4 input). tools/meterproof/freeze_manifest.py writes a SOURCE_MANIFESTS row and a manifest JSON:
      - the as_known_at cut, the receipt ids and their payload SHA-256s, the price policy version and the billing period;
      - the manifest SHA-256 over its canonical JSON.
      Both candidates read only through the manifest: dbt through a var; the oracle through an export of the manifest's
      receipts.
W4-D8 dbt project (P2.4), pipelines/dbt/, using the locked dbt-core 1.11.17 and dbt-postgres 1.11.0.
      - profiles.yml uses env_var() only and holds no secret.
      - No dbt packages: no `dbt deps`, because hub tarballs come from GitHub, which is unreachable (WAVE-02 A1). Write
        generic tests by hand.
      - Layers: sources -> stg_* -> int_* -> fct_billable_units, fct_provider_spend, fct_customer_charge -> mart_candidate.
      - The banker's rounding macro is applied once to the period total.
      - Tests: unique, not_null, relationships, accepted_values on the outcome/origin enums; money scale/pattern tests; a
        ROUND_HALF_EVEN singular test on a .xx5 value; a test that the as_known_at cut is applied to all source kinds.
      - `dbt docs generate` output stays outside the repo. The receipt documents the DAG, as a text listing of `dbt ls`.
      - tools/meterproof/export_candidate.py writes the candidate's canonical JSON and digest (W3-D9 canonical form).
W4-D9 Independence (P2.4).
      - A writer subagent builds pipelines/dbt/** and tests/integration/test_dbt*.py only. It reads DOMAIN_SPEC_v1, ERD,
        W4-D7/D8 and the P1.3 expected JSON. It must not read independent_oracle/, pipelines/sql_spike/ or
        tools/meterproof/p1_spike.py internals.
      - The oracle stays as merged in WAVE-03. Any oracle change is a STOP.
      - The comparator from P1.4 moves unchanged in logic to core/comparator/, with a thin import shim left in
        tools/meterproof/p1_spike.py. It holds no business rule.
W4-D10 End-to-end (P2.4), tests/e2e/test_p2_vertical_slice.py. Steps:
      1. db profile up, then alembic upgrade head;
      2. start the API and the worker;
      3. POST the F1-S, F2-S and F3 receipts through the API (F3 invoice rows through the CSV adapter);
      4. the worker drains;
      5. freeze the manifest;
      6. dbt build;
      7. export the candidate; run the oracle on the manifest export;
      8. the comparator produces a verification_decision.v1 that validates and matches the P1.3 expected JSON on both
         axes;
      9. store REPLAY_RUNS, BATCH_CANDIDATES and VERIFICATION_DECISIONS rows.
      Run it twice from a fresh database: the digests must be identical. Mutation: run it once with the MP-004 wrong-rule
      model variant behind a dbt var; expect DIFFERENT with the exact key and no VERIFIED. Teardown: `down -v`, kill the
      processes.
W4-D11 G2 packet (draft only).
      - docs/gates/G2/G2_GATE_RECEIPT.md: one row per subphase, the release-gate items, limitations, an empty owner
        block, and status "IN_PROGRESS — G2 packet drafted; advisor gate review and owner signoff pending". Never PASS.
      - Limitations must include: no Kafka/Debezium/Flink (P4); no publication CAS (P3); invoice data synthetic; provider
        evidence free-tier only (from G1); T01/T12 preliminary.

=== P2.1 — Postgres schema, migrations and constraints (branch p2/wave-04-p2.1-g2) ===
READ: P2.md; ERD.md; infra/db/**; DOMAIN_SPEC_v1.md field-authority table.
1.1 Revisions 0002+ (W4-D1, W4-D2 keys). Update ERD.md only to mark which planned entities are now implemented. Their
    keys stay unchanged.
1.2 DB contract tests in tests/integration/test_db_contract.py:
    - distinct retries are retained;
    - a duplicate delivery gives one canonical row;
    - a changed-content duplicate is rejected;
    - append-only triggers block UPDATE and DELETE;
    - tenant-leading FKs reject a cross-tenant link;
    - NUMERIC scale is kept exactly.
1.3 Restore and rollback smoke: pg_dump, then drop, then restore, then the row counts and checksums match; downgrade to
    0001 and upgrade to head again. Schema-evolution test: a new nullable column in a test-only revision under tmp is
    applied and rolled back cleanly.
ACCEPTANCE P2.1 (docs/gates/G2/P2.1_receipt.md):
  [ ] Build/inspect: append-only source/intent/attempt/provider/invoice tables plus outbox, pricing, run and report tables;
      business FKs; tenant index; schema-evolution tests.
  [ ] Artifacts: DDL migrations, rollback (downgrade) scripts, ERD, DB contract tests.
  [ ] Verification: distinct retries retained; duplicate delivery gives one canonical state; full restore/rollback smoke.
  [ ] Receipt: also negative controls (an UPDATE attempt, a changed-content duplicate, a cross-tenant FK).
Commit: feat(p2.1): core schema migrations, constraints and DB contract tests (repo-map refresh first).
CHECKPOINT P2.1 = VERIFY LOOP passes.

=== P2.2 — Auth ingest and atomic outbox ===
READ: W4-D2..D5; EXPERIMENT_AND_FAULT_MATRIX.md T01 and T12; SECURITY_PRIVACY_COST.md.
2.1 Build the API and the worker. Add the dependencies (AUTHORIZATION) in a new uv group `api`, keeping the single lock
    (A1-5 rule). A resolve conflict is a STOP.
2.2 Integration and E2E fault tests (W4-D5), and the auth tests (T12 preliminary). Export OpenAPI.
ACCEPTANCE P2.2 (docs/gates/G2/P2.2_receipt.md):
  [ ] Build/inspect: private FastAPI with auth-derived tenant; the source receipt and outbox are persisted atomically;
      idempotent durable jobs with lease, backoff and DLQ.
  [ ] Artifacts: OpenAPI contract, job persistence, integration E2E.
  [ ] Verification: a crash between commit and ACK neither silently loses nor double-applies records; T01/T12
      preliminary.
  [ ] Receipt.
Commit: feat(p2.2): ingestion API, atomic outbox and durable worker.
CHECKPOINT P2.2 = VERIFY LOOP passes.

=== P2.3 — Provider/invoice source adapters ===
READ: W4-D6; P1.2 receipt and snapshots; FIELD_ORIGIN_MAP.md.
ACCEPTANCE P2.3 (docs/gates/G2/P2.3_receipt.md):
  [ ] Build/inspect: generation metadata and CSV imports validated, with source timestamps, checksums, explicit coverage
      and exclusions; no secrets or prompts in logs.
  [ ] Artifacts: adapters, coverage JSON, exception codes, sanitized fixture files (synthetic CSV under
      tests/fixtures/p2_invoice/).
  [ ] Verification: a known missing segment gives INCOMPLETE; an irreducibly unknown attempt gives UNDETERMINED.
  [ ] Receipt.
Commit: feat(p2.3): provider and invoice adapters with coverage.
CHECKPOINT P2.3 = VERIFY LOOP passes.

=== P2.4 — Independent SQL/dbt reference ===
READ: W4-D7..D10; .agents/skills/meterproof-differential-replay/SKILL.md; SOURCE_CUT_PROTOCOL.md.
4.1 The manifest freezer (root). Then the dbt writer subagent (W4-D9). Then the comparator move and the E2E (root).
ACCEPTANCE P2.4 (docs/gates/G2/P2.4_receipt.md):
  [ ] Build/inspect: raw/staging/intermediate/fact marts and price policy versions on the frozen manifest; dbt schema,
      uniqueness, relationship and money tests.
  [ ] Artifacts: dbt project, documented DAG, output JSON, fixture evidence.
  [ ] Verification: private ingest -> durable receipt -> SQL candidate -> decision works reproducibly end to end (two
      identical digests; the mutation is caught).
  [ ] Receipt.
Commits: feat(p2.4): dbt reference project; feat(p2.4): manifest freeze, comparator move and vertical-slice E2E.
CHECKPOINT P2.4 = VERIFY LOOP passes.

=== G2 PACKET (draft; repo-hygiene-team + meterproof-evidence) ===
5.1 G2_GATE_RECEIPT.md (W4-D11).
5.2 The repo_hygiene_reviewer subagent checks for secrets, tokens, the API client file, prompts and personal data, tracked
    caches, dbt target/ and logs/. The root runs the configured gitleaks over history and the working tree, the hygiene
    check, and the claims audit over the wave's changed files, adding the hit table to the G2 receipt.
5.3 Commit: docs(g2): draft G2 gate packet (unsigned).

=== CLOSE THE WAVE ===
- P2.md: tick only boxes with evidence; P2 stays IN_PROGRESS; set Evidence and RESUME_POINT.
- PROJECT_STATUS.md:
  * session log, branch and SHAs, cost "none";
  * next steps:
    1. /meterproof-advisor review WAVE-04
    2. /meterproof-advisor gate G2
    3. owner signoff
  * a note that Lite L0 becomes eligible after G2.
- _agent_ops per SESSION_PROTOCOL: IMPLEMENTATION_LOG (one entry per step), CURRENT_TASK, SESSION_BRIEF,
  PROJECT_CONTEXT_CARD, RISK_REGISTER (RISK-0004 DB footprint, new risks found), DECISION_LOG only if a material decision
  arose (it should have been a STOP), REPO_MAP via the tool. Then run closure_check.py and resolve every row.
- Final checks:
  * the full suite (unit, contracts, integration, e2e), ruff, mypy, the validator, hygiene, check_adr_scores, dbt build
    and test, configured gitleaks and git diff --check: all exit 0;
  * git status clean; no containers, volumes or processes left; no repo-local .venv; no dbt target/ or logs/ in the repo.
- Final message: one EXECUTION REPORT per step (Step 0, P2.1–P2.4, G2 packet) with a Verification rounds line; the
  subagents used (role, skill files, result); the skill/template files read; a 5-line wave summary.

IN SCOPE (create/edit):
  Step 0: P1.md, milestones.json (P1 status only), PROJECT_STATUS.md.
  P2: infra/db/** (new revisions, env.py only if needed); services/ingestion_api/**; services/durable_worker/**;
      core/evidence/**; core/comparator/**; pipelines/dbt/**; tools/meterproof/{freeze_manifest,export_candidate,p1_spike}.py;
      tests/{unit,integration,e2e}/**; tests/fixtures/p2_invoice/**; docs/contracts/{INVOICE_CSV_v1,EXCEPTION_CODES}.md;
      docs/contracts/openapi/**; docs/architecture/ERD.md (implemented marks only); docs/gates/G2/**; pyproject.toml and
      uv.lock (the `api` group); .gitignore (additions only: dbt target/, logs/).
  All steps: P2.md checkboxes, Evidence and RESUME_POINT (not the Reviewer note); PROJECT_STATUS.md; the _agent_ops
      records named above.
OUT OF SCOPE:
  - contracts/jsonschema/** (v1 frozen); independent_oracle/** (any change is a STOP); pipelines/sql_spike/**; the P0/P1
    fixtures;
  - Debezium connectors, Kafka topics, Flink, the publication pointer/CAS, the read API, Lite and Atlas;
  - compose.yaml, CI workflows and image pins (a needed change is a STOP);
  - the pack except the _agent_ops records; .agents/ .claude/ .codex/;
  - Docker Desktop settings, host software, global config.
STOP AND ASK IF:
  - The start state or G1 decision differs from "Expected start", or a G1 condition changes a W4 decision.
  - An ERD key, accepted ADR or frozen v1 field would have to change.
  - The `api` group cannot resolve in the single lock.
  - The oracle would need a change, or an expected fact needs a business rule not in DOMAIN_SPEC_v1.
  - gitleaks, the hygiene check or the repo_hygiene_reviewer finds a secret or personal data.
  - A verify loop fails 3 times in one subphase.
  - A task needs a dependency, image, path or network call beyond AUTHORIZATION.
AUTHORIZATION
  Git: create p2/wave-04-p2.1-g2 and commit there with explicit paths; never `git add .` or --no-verify. NO push, merge,
       rebase, amend, tag.
  Network: PyPI only, for fastapi, uvicorn and httpx (latest stable versions that resolve in the single lock) and their
       dependencies. No provider calls, no dbt hub, no image pulls (the pinned images are cached; a needed pull is a STOP).
  Docker: compose profile db (cdc/stream not needed), 127.0.0.1 ports, `down -v` after every run.
  Cost: none.
Do not claim anything you did not run. Then stop; the advisor reviews with `/meterproof-advisor review WAVE-04`.
```

## After Codex finishes

1. In Claude Code, run `/meterproof-advisor review WAVE-04`, then `/meterproof-advisor gate G2`.
2. The owner signs G2, then fast-forwards `main` and pushes.
3. After G2 the following become eligible: Core P3 (G3: temporal replay, CAS publication) and Lite L0 (needs G2). The advisor proposes the next wave.
