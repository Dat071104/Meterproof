# WAVE-03 — G0 close-out → P1.1–P1.4 (real-provider spike) → G1 packet (Codex work order)

Paste everything inside the fence into Codex, started from the repository root.

**Owner note.** Pasting this order approves:
- DEC-0013, DEC-0014 and DEC-0015, already recorded in `_agent_ops/DECISION_LOG.md`;
- the pre-approved decisions W3-D1…W3-D12;
- the use of subagents described under MODE, which costs extra tokens;
- the network calls listed under AUTHORIZATION.

Before pasting:
1. G0 must be signed. Fast-forward `main`, push, get a green CI run, and fill in the owner block in `docs/gates/G0/G0_GATE_RECEIPT.md` with `Decision: PASS` and the list of accepted ADRs. Commit that on `main`.
2. Put your OpenRouter key in `D:\DATA_ENGINEER\METERPROOF\.meterproof\openrouter.env`. The advisor already created the file; the key line is empty.
3. Docker Desktop must be running.

**Size: Very Heavy.** It has five steps, live free-tier calls and subagents. It stops at a failed checkpoint, at a STOP condition, or after 3 failed verify rounds.

```text
@start-here Execute METERPROOF WAVE-03 exactly as written below: Step 0 (G0 close-out), P1.1, P1.2, P1.3, P1.4, then the
G1 packet (draft; P1.5 is the owner's decision).

ROLE
You are the EXECUTOR (root agent). Claude Code is the advisor/reviewer; the repository owner approves. This order
authorizes everything under AUTHORIZATION and nothing else.

Repo root: D:\DATA_ENGINEER\METERPROOF\Meterproof
Expected start:
  - branch main, HEAD = origin/main, a descendant of 673a7d2 ("docs(g0): owner signoff (Dat, PASS)"). The commits after
    7441ad6 are only: 0cc09bf and 20ebe5a (CI fixes), 673a7d2 and the status-line commit (G0 signoff). CI on 20ebe5a is green.
  - The G0 owner block contains a name, a date, "Decision: PASS" and the accepted ADR list.
  - Exactly these advisor-authored uncommitted paths:
      docs/ops/reviews/G0_GATE_REVIEW.md                       (modified)
      docs/ops/prompts/WAVE-03_P1.1-G1_CODEX.md                (new, this order)
      docs/ops/prompts/WAVE-04_P2.1-G2_CODEX.md                (new, the next order; do not execute it)
      docs/ops/prompts/WAVE-03-04_RUN_TO_G2_CODEX.md           (new, the runner that chains both waves)
      docs/milestones/core/P1.md, docs/milestones/core/P2.md   (Reviewer note sections only)
      ai-agent-workspace-pack/_agent_ops/DECISION_LOG.md       (DEC-0013..0015 appended)
      ai-agent-workspace-pack/_agent_ops/IMPLEMENTATION_LOG.md (advisor entry appended)
  Anything else (unsigned G0, other dirty paths, a different HEAD) -> STOP.
Branch: create p1/wave-03-p1.1-g1 from that HEAD.

MODE: Very Heavy. Autonomous for in-scope work: write the plan into CURRENT_TASK.md and proceed; do not wait for the
build-team step-7 confirmation. One writer at a time. Pasting this order confirms the subagent use below (DEC-0015) and its
token cost.
  - Root agent: the only one that commits, writes _agent_ops, makes live provider calls and runs Docker.
  - Verifier subagent per subphase: role `tester` (.codex/agents/tester.toml, read-only), see VERIFY LOOP.
  - P1.4 only: two isolated writer subagents, run one after the other, each limited to its own path (W3-D10).
  - End of wave: role `repo_hygiene_reviewer` (read-only).
  - Every subagent's first action is to read its SKILL.md files (listed below). It names them in its result. Its capsule
    holds the goal, the allowed paths, the forbidden paths and the expected output, never the key or the key file path.
  - If this harness cannot spawn real subagents, do that work yourself in a fresh shell. Write "solo, no subagent" in the
    receipt; for P1.4 the independence evidence then becomes a limitation. Never present sequential solo work as subagent work.

ENVIRONMENT RULES (as in docs/ops/DEV_BOOTSTRAP.md)
- Python only through `uv run --locked` with UV_PROJECT_ENVIRONMENT and caches outside the repo. Never let uv create a
  repo-local .venv. Set PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 and PYTHONDONTWRITEBYTECODE=1; pytest gets -p no:cacheprovider.
- Exit codes are process exit codes ($LASTEXITCODE), never PowerShell's $? boolean.
- Raw live evidence lives only under D:\DATA_ENGINEER\METERPROOF\.meterproof\evidence\p1\ (outside the repo). The repository holds only
  sanitized snapshots (W3-D7).
- Docker: compose profile db only, 127.0.0.1 ports, and `down -v` after every run (DEC-0010).

=== SESSION START AND SKILL LOADING (Context Intake Tiers of ai-agent-workspace-pack/START_HERE.md) ===
Tier 0, once:
  1. AGENTS.md (root) -> ai-agent-workspace-pack/AGENTS.md -> ai-agent-workspace-pack/START_HERE.md
  2. python ai-agent-workspace-pack/_agent_ops/tools/session_start.py --root .     (must report OWNED)
  3. ai-agent-workspace-pack/_agent_ops/SESSION_BRIEF.md, OPERATING_RULES.md, CURRENT_TASK.md
  4. docs/ops/PROJECT_STATUS.md; docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md (Waves, EXECUTION REPORT); DECISION_LOG DEC-0008,
     DEC-0013..0015
  5. ai-agent-workspace-pack/TEAM_ROUTER.md. Routing is pre-decided below; do not load other teams.
Tier 1, per step: read these SKILL.md files when the step starts, not before.
  | Step              | Pack team (ai-agent-workspace-pack/<team>/SKILL.md) | Project skill (.agents/skills/<name>/SKILL.md) |
  | 0  G0 close-out   | repo-hygiene-team                                   | meterproof-evidence                            |
  | P1.1 / P1.2       | build-team                                          | meterproof-evidence                            |
  | P1.3              | build-team                                          | meterproof-evidence, meterproof-differential-replay |
  | P1.4              | build-team (writer subagents use it too)            | meterproof-differential-replay, meterproof-failure-drills |
  | verifier          | tester-team                                         | the step's project skill(s)                    |
  | G1 packet         | repo-hygiene-team                                   | meterproof-evidence                            |
Tier 2: build-team/PONYTAIL_RULES.md + SELF_REVIEW_CHECKLIST.md; docs/gates/GATE_RECEIPT_TEMPLATE.md. Nothing else.
  Use explore.py only when editing existing code that has callers. New spike files do not need the graph.
Tier 3: each step's READ list.
Business rules source: docs/contracts/DOMAIN_AND_EVIDENCE_CONTRACT.md, docs/contracts/DOMAIN_SPEC_v1.md (contract v1 is
FROZEN since the G0 merge: no schema edits in this wave), SOURCE_CUT_PROTOCOL.md, DEC-0008/0013/0014, W3-D1..D12. Anything
they do not cover is a STOP question, never a guess. List every skill/template file read, by you and by each subagent.

=== VERIFY LOOP (after every subphase; the owner asked for it) ===
V1 Root runs every acceptance command of the subphase and records the exit codes.
V2 The verifier subagent (`tester`; reads tester-team/SKILL.md and the step's project skill first) gets a capsule with:
   the subphase acceptance list, the receipt draft and the commands. It works offline only (no live provider calls, no
   Docker). It re-runs the offline commands, tries at least one adversarial input of its own choosing against the new code
   or fixtures, and checks the receipt's claims against the outputs. It returns PASS or FAIL items with file:line.
V3 On any FAIL: root fixes it (smallest change), then repeats V1 and V2. At most 3 rounds per subphase. Record a
   "Verification rounds" table in the receipt: round, failures found, fix, result.
   A 4th failure is a STOP: report it and do not start the next subphase.
Live-call retries are separate:
  - HTTP 429 or 5xx: at most 3 retries per call, exponential backoff starting at 4 s;
  - every retry counts toward the W3-D2 request cap;
  - never retry a timeout test, because a timeout is the observation.

=== STEP 0 — G0 close-out (bookkeeping only; repo-hygiene-team + meterproof-evidence) ===
0.1 Commit A: stage exactly the advisor paths above. Message: "docs(advisor): G0 gate review update, WAVE-03/04 orders,
    DEC-0013..0015".
0.2 Copy the owner's decision; never infer it:
    - Set ADR status to Accepted, with date and "(owner, G0)", only for the ADRs the owner block lists. Any ADR not listed
      stays Proposed: record it in PROJECT_STATUS as an open item; this is not a STOP.
    - P0.md: tick the P0.4 Verification box and the release-gate boxes. Each box cites its evidence: the G0 receipt and
      the CI run URL from the owner block. Set Status to PASS, as the owner signed it. Update RESUME_POINT.
    - milestones.json: set P0's status to PASS only if the validator requires it to match the card.
    - PROJECT_STATUS: Core milestone P1 / G1 IN_PROGRESS; spike decision NOT EXECUTED; approved budget "USD 0, OpenRouter
      free variants only, 150-call cap (DEC-0014)".
    - RISK-0008 and RISK-0011: Closed (merged).
0.3 Run validate_overlay.py, the hygiene check, pytest tests/contracts tests/unit and git diff --check; all must exit 0.
    Commit B: "docs(g0): record owner signoff and close P0".
CHECKPOINT 0: the validator passes with P0 = PASS and the G0 receipt holds the owner's signature. Otherwise STOP.

DECISIONS PRE-APPROVED BY THE OWNER (P1). Implement them; do not re-decide. A conflict with a frozen contract statement is
a STOP; report it with file:line.
W3-D1 Provider guard (DEC-0014). spike client module: services/spike_app/openrouter_client.py (stdlib urllib only, no
      new dependency).
      - Before any chat call, fetch /api/v1/models. Build the allowlist: IDs ending ":free" whose pricing.prompt,
        pricing.completion and pricing.request all equal "0". Snapshot the result (W3-D7).
      - The owner's settings live in the key file (W3-D3), as METERPROOF_OPENROUTER_MODELS (comma list, fallback order),
        METERPROOF_FREE_ONLY=1, METERPROOF_MAX_SPEND_USD=0, METERPROOF_REQUEST_CAP=150 and
        METERPROOF_MIN_SECONDS_BETWEEN_CHAT_CALLS=4. These settings can only tighten the code guards, never loosen them:
        - free-only is enforced even if the setting says 0;
        - the cap is min(setting, 150, the live limit rule);
        - spend stays 0.
        The key carries a USD 1 credit limit on OpenRouter as a safety net only. Spend must still be exactly 0.
      - Every chat request sends `models` = METERPROOF_OPENROUTER_MODELS filtered by the allowlist, at most 3 IDs. The client refuses an empty list or any ID outside the allowlist and makes no HTTP call. Negative test N-P1-a.
      - Before and after every live session, call GET /api/v1/key. Record the usage, limit, is_free_tier and rate-limit
        fields exactly as returned. If usage differs, STOP the wave and report the delta.
W3-D2 Request cap: 150 OpenRouter HTTP calls in total. If /api/v1/key reports a lower daily limit, the cap is that limit
      minus 20%.
      - Ledger file D:\DATA_ENGINEER\METERPROOF\.meterproof\evidence\p1\request_ledger.jsonl records: ts, endpoint, purpose, http
        status, and attempt counter. The client refuses a call once the cap is reached.
      - Pace chat calls at least 4 s apart.
      - Plan to stay near 70 calls (budget table in the P1.2 receipt). Reuse one chat call for several observations
        where possible.
W3-D3 Key handling (DEC-0014).
      - Only the client loads the key, from D:\DATA_ENGINEER\METERPROOF\.meterproof\openrouter.env (override:
        METERPROOF_OPENROUTER_ENV_FILE). It reads OPENROUTER_API_KEY and the METERPROOF_* settings, and ignores comments.
        It never echoes the key line.
      - It never logs or prints the key. Exceptions and ledger lines pass through a redactor; unit test N-P1-b feeds a
        fake "sk-or-v1-..." string through every error path.
      - No agent ever opens, cats, greps or echoes the key file or the environment.
      - If the key is empty: finish all offline work of P1.1–P1.4, then STOP with "owner: fill the key file, then reply
        KEY READY".
W3-D4 App instrumentation (P1.1), file services/spike_app/app.py.
      - One logical_request_id per business request; one provider_attempt_id per HTTP dispatch.
      - REQUEST_INTENT is appended and fsynced to the local JSONL ledger BEFORE dispatch. A test proves the order: it kills
        the process between the fsync and the dispatch and finds the intent.
      - After dispatch the app records exactly one of: APP_OBSERVED_SUCCESS (response body received; generation id
        captured from the body "id" field, plus any documented response header, recording which source),
        APP_OBSERVED_FAILURE (HTTP error body received), or UNKNOWN_PROVIDER_OUTCOME (timeout or connection loss with no
        generation id).
      - "send" (bytes written), "response observed" and "client ack" are separate timestamps. client_ack is written only
        by an explicit ack call. Absence of an ack is never shown as delivery.
      - Timestamps are UTC RFC3339 with Z. occurred_at comes from the app clock; first_observed_at is when the ledger
        received the receipt.
W3-D5 Live observation set (P1.1/P1.2). Prompts are fixed synthetic strings: no personal data, no secrets, and no real
      prompts stored, only their SHA-256.
      L1 Success, non-streaming, at least 3 calls, max_tokens <= 32 (prompt: "Reply with the single word ok.").
      L2 F1 shape, done 2 times: one logical request, attempt 1 succeeds, but the app deliberately discards the response
         (simulated lost response) and retries as attempt 2. Expect two distinct generation ids for one logical request.
      L3 True timeout, at least 3 calls: non-streaming, client timeout 2 s, a prompt that needs a long answer ("List the
         integers 1 to 600 separated by spaces."), max_tokens 2000. Expect no generation id, so UNKNOWN_PROVIDER_OUTCOME.
      L4 Streaming cut, 2 calls: stream=true. Read until the first chunk carrying the generation id, then close the
         connection. Expect the id known, so it is linkable and looked up later. The receipt must show the contrast with L3.
      L5 Negative lookup: GET /api/v1/generation for a syntactically valid but fabricated id. Expect not found; the
         attempt stays unresolved, never zero.
      If a free model is unavailable or rate-limited, the fallback list handles it. Record the model that actually served
      each call, from the response and the generation metadata.
W3-D6 Generation lookup (P1.2): GET /api/v1/generation?id=<id>. Metadata can lag, so make at most 4 tries per id, at
      5/10/20/40 s. Parse every JSON number with json.loads(..., parse_float=Decimal) and keep the exact decimal text,
      never a binary float.
      Mapping (contract v1, frozen):
      - Metadata found with a numeric total_cost -> PROVIDER source receipt, outcome PROVIDER_CONFIRMED_BILLED,
        known_provider_cost_usd = the exact decimal string, which may be "0"; provider_amount_evidence_id = the id of the
        sanitized lookup snapshot.
      - Metadata found but no cost field, or an explicit not-charged signal documented by OpenRouter ->
        PROVIDER_CONFIRMED_NOT_BILLED with cost absent. Record which signal was used.
      - Not found after 4 tries -> no provider receipt; the attempt stays UNKNOWN or unlinked and goes into the unknown
        register.
      - Never read /api/v1/activity or any account aggregate to price an attempt. A unit test (N-P1-c) proves the reducer
        has no path from aggregate usage to a per-attempt cost.
      - OPEN-Q-1 (DEC-0013): an unlinked provider record is unattributed known spend; the scope is UNDETERMINED.
      Also record per call: model, provider_name, token counts (native and normalized), finish reason, cancelled flag,
      latency and created_at, for every field OpenRouter returns. Record the documentation URL and the date it was read.
W3-D7 Sanitization and storage.
      - Committed snapshots go to tests/fixtures/p1_sandbox/. They hold only: ids (generation, logical, attempt), model ids,
        provider_name, token counts, cost decimal strings, timestamps, outcome, prompt_sha256 and completion_sha256.
      - They never hold prompt or completion text, the key, headers containing auth, account email or user ids.
      - origin = SANDBOX on every record, redaction_status = SANITIZED.
      - Every sanitized source receipt validates against source_receipt.v1. Each file gets a SHA-256 line in
        tests/fixtures/p1_sandbox/MANIFEST.sha256.
      - Run the pinned gitleaks with --config .gitleaks.toml over the working tree before every commit that adds
        snapshots. If gitleaks finds anything -> STOP.
W3-D8 P1.3 three-source fixtures. Billing period 2026-11-01_UTC, half-open, USD, policy demo-v1 (unit price 0.05,
      ROUND_HALF_EVEN).
      - F1-S: the L2 pair, two provider-confirmed attempts for one logical request, from the SANDBOX snapshots.
      - F2-S: an L3 timeout, with no generation id.
      - F3: invoice cases (late, duplicate, wrong), kept SYNTHETIC. A free provider issues no invoice; label it so and make
        no real-invoice claim.
      - The P0.2 synthetic F1–F3 files stay unchanged.
      - Write expected JSON by hand from DOMAIN_SPEC_v1 for F1-S, F2-S and F3: billable units, customer charge, known
        provider spend (likely 0, stated as provider-stated zero), unresolved items, comparison_status and
        business_verdict on both axes (DEC-0008). Each expected file carries a short derivation note.
      - Commit the fixtures, their manifest and the expected JSON in their own commit BEFORE any SQL or oracle file exists.
        The git order is the proof that "truth tables were agreed before SQL".
W3-D9 P1.4 spike layout.
      - SQL reducer: pipelines/sql_spike/. Plain PostgreSQL SQL run against the pinned postgres image (profile db).
        Fixtures are loaded as jsonb, and money is NUMERIC.
        PostgreSQL round() rounds halves away from zero, so implement ROUND_HALF_EVEN explicitly and add a unit-level
        SQL test on a .xx5 value.
      - Python oracle: independent_oracle/. stdlib only (decimal, json, hashlib). It imports nothing from services/,
        pipelines/, core/ or tools/. A test asserts this with an AST import scan.
      - Comparator and CLI: tools/meterproof/p1_spike.py. It runs both reducers on the same frozen manifest. Canonical JSON
        means sorted keys, money as decimal strings at the D5 scale, and UTF-8 bytes; the digest is the SHA-256 of those
        bytes.
      - The comparator reports comparison_status (EQUAL / DIFFERENT / NOT_COMPARABLE / ERROR) and the exact differing
        business keys. It is neither reducer and contains no business rule.
      - The output is a JSON report that validates against verification_decision.v1, plus SQL output, oracle output and
        the digests.
W3-D10 Independence protocol (DEC-0015). Run the two writer subagents one after the other, each with its own capsule.
       - Both read the same inputs: DOMAIN_SPEC_v1.md, the P1.3 fixtures, the expected JSON and the build-team SKILL.md
         plus PONYTAIL_RULES.md. Each names the files it read.
       - Writer A (SQL) may write only pipelines/sql_spike/** and tests/integration/test_sql_spike*.py.
       - Writer B (oracle) may write only independent_oracle/** and tests/unit/test_oracle*.py. It must not read
         pipelines/sql_spike/. Run B FIRST, so it cannot see SQL that does not exist yet. Commit B, then run A, with
         A forbidden from reading independent_oracle/.
       - The root writes the comparator and CLI only after both, and reviews both diffs.
       - The receipt records each capsule (without secrets) and each subagent's file-read list.
W3-D11 P1.4 mutations and controls. Each must be observed failing or passing as stated:
       M1 MP-004 wrong rule: a SQL variant that bills per attempt instead of per logical request, run on F1-S.
          Expect DIFFERENT, the exact differing key, and business_verdict UNDETERMINED.
       M2 Duplicate delivery: the same source_event_id is delivered twice. Both reducers dedupe, so EQUAL, and the digest
          equals the run without the duplicate.
       M3 Late correction: a receipt first observed after the as_known_at cut is excluded by both and listed in
          source_exclusions, so EQUAL.
       M4 Determinism: the same frozen inputs run twice give the identical digest. A changed manifest SHA gives
          NOT_COMPARABLE, never MISMATCH.
       M5 Oracle import guard: the AST scan fails on a temporary file that imports pipelines.*; remove it afterwards.
W3-D12 G1 packet (draft only).
       - docs/gates/G1/SPIKE_DECISION.md:
         * the bounded real-provider scope actually observed;
         * the unknown coverage (the L3 timeouts and the unknown register);
         * cost = USD 0 (key usage delta 0), and the request count used;
         * mutation evidence, and limitations. Mandatory limitation: no non-zero provider charge was observed;
           free-tier only.
         * The three options HUMAN_GO, CONDITIONAL_GO (with concrete conditions, e.g. a paid or owner-export run before
           P3) and NO_GO / pivot to the owner-export CLI, each with evidence for and against.
         * The decision field is blank.
       - docs/gates/G1/G1_GATE_RECEIPT.md: status "IN_PROGRESS — G1 packet drafted; advisor gate review and owner
         decision pending". Never write PASS or HUMAN_GO.

=== P1.1 — Owner-controlled app instrumentation (branch p1/wave-03-p1.1-g1) ===
READ: docs/milestones/core/P1.md; DOMAIN_SPEC_v1.md (field authority, outcomes); contracts/jsonschema/source_receipt.v1;
      docs/architecture/SECURITY_PRIVACY_COST.md; OpenRouter docs (chat completions, models, generation, key, streaming,
      model fallbacks). GET only.
1.1 Offline first:
    - the client with its guards (W3-D1..D3) and the app (W3-D4);
    - a local stub HTTP server (tests/integration/stub_openrouter.py) that simulates success, an HTTP error, delay
      (timeout) and a streaming first chunk;
    - unit and integration tests for the intent-before-dispatch kill test, N-P1-a, N-P1-b and the redactor.
1.2 Write the artifacts:
    - docs/contracts/FIELD_ORIGIN_MAP.md: for every receipt field, its source (app clock, response body, header,
      generation metadata, ledger), its authority, and what it can never prove;
    - docs/architecture/PROVIDER_KEY_POLICY.md: owner-local key only, no user-uploaded keys, redaction, rotation, and the
      free-only guard.
1.3 Live run L1, L2, L3 and L4, under the key check before and after (W3-D1). Sanitize into tests/fixtures/p1_sandbox/
    (W3-D7).
ACCEPTANCE P1.1 (each needs an evidence path in docs/gates/G1/P1.1_receipt.md):
  [ ] Build/inspect: intent persisted before dispatch (kill test); logical and attempt ids separated; send, response-observed
      and client-ack distinguished; generation id captured, with its source recorded.
  [ ] Artifacts: sanitized local receipts, field-origin map, auth/key policy.
  [ ] Verification: live calls only under the approved USD 0 cap (key usage delta = 0 shown); no ack is never presented as
      delivery (a test asserts this).
  [ ] Receipt: commands, Git SHA, input/expected/observed, negative tests (N-P1-a, N-P1-b, the kill test),
      limitations, Verification rounds.
Commit(s): feat(p1.1): spike client and instrumentation; test(p1.1): sandbox snapshots and receipt. Run the repo-map
refresh before each commit that contains code.
CHECKPOINT P1.1 = VERIFY LOOP passes.

=== P1.2 — Provider ID correlation and unknown tests ===
READ: P1.1 outputs; DOMAIN_SPEC_v1.md lines 60–72 and OPEN-Q-1; DEC-0013.
2.1 Look up every generation id captured in P1.1 (W3-D6), and run L5.
2.2 Artifacts in tests/fixtures/p1_sandbox/:
    - provider_evidence_snapshot.json (scoped: the ids looked up, the fields returned, the doc URL and date);
    - coverage_manifest.json: what is covered (tenant, period, ids) and what is not (aggregate usage, invoices, non-zero
      cost, other providers);
    - unknown_register.json: each L3 attempt and the L5 id with reason codes.
2.3 Tests:
    - an unknown unlinked attempt stays UNDETERMINED and is never counted as zero;
    - N-P1-c, no aggregate inference;
    - the reconciliation of request counts against the ledger.
ACCEPTANCE P1.2 (docs/gates/G1/P1.2_receipt.md):
  [ ] Build/inspect: per-generation metadata for known ids, with scope and rate/cost provenance; the true-timeout case is
      tested separately (L3 vs L4); the owner-local key only.
  [ ] Artifacts: scoped provider evidence snapshot, coverage manifest, unknown register.
  [ ] Verification: the unknown unlinked attempt stays UNDETERMINED; no per-attempt charge is inferred from an aggregate.
  [ ] Receipt: also include the request budget table (planned vs used vs cap) and both key-usage readings.
Commit: feat(p1.2): generation correlation, coverage and unknown register.
CHECKPOINT P1.2 = VERIFY LOOP passes.

=== P1.3 — Three-source fixtures ===
READ: tests/fixtures/contracts/F1–F3; DOMAIN_SPEC_v1.md truth table; SOURCE_CUT_PROTOCOL.md §1–§9.
3.1 Build F1-S, F2-S, F3 and their manifest, plus hand-written expected JSON with derivation notes (W3-D8). Validate
    every record against the v1 schemas.
3.2 Negative control: change one byte of a fixture; the manifest check must fail. Remove a required field; schema
    validation must fail.
ACCEPTANCE P1.3 (docs/gates/G1/P1.3_receipt.md):
  [ ] Build/inspect: app, provider and invoice data pinned, with one USD period and origin per file.
  [ ] Artifacts: immutable SHA fixture manifest and hand-reviewed expected JSON.
  [ ] Verification: the F1/F2 truth tables are committed before any SQL or oracle file (cite the commit order); no
      real-invoice claim for synthetic data.
  [ ] Receipt.
Commit (alone): test(p1.3): three-source fixtures, manifest and expected truth tables.
CHECKPOINT P1.3 = VERIFY LOOP passes.

=== P1.4 — Independent SQL and Python spike ===
READ: W3-D9..D11; .agents/skills/meterproof-differential-replay/SKILL.md; docs/architecture/SOURCE_CUT_PROTOCOL.md §9–§12.
4.1 Writer B (oracle), then Writer A (SQL), following W3-D10. Commit each separately:
    feat(p1.4): independent python oracle
    feat(p1.4): sql spike reducer
4.2 Root: the comparator and CLI (W3-D9); the mutations M1–M5 (W3-D11). Bring the db profile up, run, then `down -v`.
4.3 Spike outputs live outside the repo. Commit only the JSON report and digests for F1-S, F2-S and F3 under
    tests/fixtures/p1_sandbox/spike_reports/.
ACCEPTANCE P1.4 (docs/gates/G1/P1.4_receipt.md):
  [ ] Build/inspect: bounded local SQL and a pure Python oracle built independently (W3-D10 evidence); manifest replay and
      canonical digest; mutation, duplicate and late-correction injection.
  [ ] Artifacts: spike CLI JSON report, SQL output, oracle output, negative test receipts.
  [ ] Verification: the injected wrong transformation (M1) is caught; the same frozen inputs give the same digest (M4);
      the exact differing keys are reported.
  [ ] Receipt.
Commit: feat(p1.4): spike comparator, mutations and receipt.
CHECKPOINT P1.4 = VERIFY LOOP passes.

=== G1 PACKET (draft; repo-hygiene-team + meterproof-evidence) ===
5.1 SPIKE_DECISION.md and G1_GATE_RECEIPT.md (W3-D12). Also list:
    - every limitation from P1.1–P1.4;
    - the cost (USD 0);
    - the request use;
    - OPEN-Q-1 (DEC-0013, closed);
    - P1.5 left unticked: "owner decision pending".
5.2 Wave hygiene:
    - the `repo_hygiene_reviewer` subagent reads repo-hygiene-team/SKILL.md first, then checks:
      * no key, auth header, prompt/completion text, email or account id in any tracked file;
      * the fixtures are sanitized;
      * no tracked caches.
    - Root runs the pinned gitleaks over history and the working tree with the config, and the claims audit (pattern of
      WAVE-01 2.7) over this wave's changed files, adding the hit table to the G1 receipt.
5.3 Commit: docs(g1): draft G1 gate packet (unsigned).

=== CLOSE THE WAVE ===
- P1.md: tick only boxes with an evidence path; P1.5 stays unticked. Set Evidence and RESUME_POINT. P1 stays IN_PROGRESS.
- PROJECT_STATUS.md:
  * session log, RESUME_POINT with branch and SHAs;
  * cost: USD 0, plus the OpenRouter calls used out of the cap;
  * next steps:
    1. /meterproof-advisor review WAVE-03
    2. /meterproof-advisor gate G1
    3. owner P1.5 decision
- _agent_ops, per SESSION_PROTOCOL: IMPLEMENTATION_LOG (one entry per step), CURRENT_TASK, SESSION_BRIEF,
  PROJECT_CONTEXT_CARD (P0 PASS, P1 state), RISK_REGISTER (RISK-0005 with the observed correlation result; a new risk if
  free-tier-only evidence limits G1), REPO_MAP via the tool. Then run closure_check.py --root . --compact and resolve
  every row.
- Final checks on the branch:
  * uv run pytest tests/contracts tests/unit tests/integration (Docker profile db, then down -v), ruff, mypy, the
    validator, hygiene, check_adr_scores, configured gitleaks and git diff --check: all exit 0;
  * git status clean; no project containers or volumes left; no repo-local .venv;
  * the key file was never read by an agent (state this).
- Final message:
  * one EXECUTION REPORT per step (Step 0, P1.1, P1.2, P1.3, P1.4, G1 packet), in the ADVISOR_EXECUTOR_WORKFLOW.md format,
    each with a "Verification rounds" line;
  * the subagents used (role, skill files read, result);
  * the skill/template files read;
  * a 5-line wave summary.

IN SCOPE (create/edit):
  Step 0: the ADR files (status line only), P0.md, milestones.json (P0 status only), PROJECT_STATUS.md.
  P1: services/spike_app/**; pipelines/sql_spike/**; independent_oracle/**; tools/meterproof/p1_spike.py;
      tests/unit/**; tests/integration/**; tests/fixtures/p1_sandbox/**; docs/contracts/FIELD_ORIGIN_MAP.md;
      docs/architecture/PROVIDER_KEY_POLICY.md; docs/gates/G1/**; pyproject.toml (pytest/ruff/mypy paths only; no new
      dependency).
  All steps: P1.md checkboxes, Evidence and RESUME_POINT (not the Reviewer note); PROJECT_STATUS.md;
      ai-agent-workspace-pack/_agent_ops/{IMPLEMENTATION_LOG,DECISION_LOG,RISK_REGISTER,PROJECT_CONTEXT_CARD,CURRENT_TASK,
      SESSION_BRIEF,REPO_MAP}.md
OUT OF SCOPE:
  - contracts/jsonschema/** (v1 frozen), the P0.2 F1–F3 files, MP004_F1_SYNTHETIC.json;
  - dbt, Debezium, Kafka, Flink, FastAPI, Alembic migrations beyond 0001 (all P2+);
  - the WAVE-04 order (do not execute it);
  - everything in ai-agent-workspace-pack/ except the _agent_ops records above; .agents/ .claude/ .codex/;
  - compose.yaml, CI workflows, pins (a needed change is a STOP);
  - Docker Desktop settings, host software, global git/network config.
STOP AND ASK IF:
  - The start state differs from "Expected start", or G0 is not signed PASS.
  - The key file is empty when the live steps are reached (after the offline work; see W3-D3).
  - Key usage changes, any non-free model would be dispatched, or the request cap would be exceeded.
  - The allowlist is empty: no free model with zero pricing from the preference list or the live listing. In that case
    report the live free list and do not pick a paid model.
  - OpenRouter returns no generation id in success responses and no documented way to get one. This is a G1
    evidence finding: record it and STOP the live part.
  - gitleaks, the hygiene check or the repo_hygiene_reviewer finds a secret or personal data.
  - A decision conflicts with frozen contract v1, or an expected fact would need a business rule not in DOMAIN_SPEC_v1.
  - A verify loop fails 3 times in the same subphase.
  - A task needs a dependency, image, path or network call beyond AUTHORIZATION.
AUTHORIZATION
  Git: create p1/wave-03-p1.1-g1 and commit there with explicit paths; never `git add .`, never --no-verify. NO push,
       merge, rebase, amend, tag.
  Network:
    - HTTPS to openrouter.ai: /api/v1/models, /api/v1/chat/completions, /api/v1/generation, /api/v1/key, within the
      W3-D2 cap and the W3-D1 free-only guard;
    - GET of openrouter.ai/docs pages.
    - Nothing else; no new packages, no image pulls (pinned images are cached; a needed pull is a STOP).
  Docker: compose profile db only, 127.0.0.1 ports, `down -v` after every run.
  Cost: USD 0. Free variants only (DEC-0014).
Do not claim anything you did not run. Then stop; the advisor reviews with `/meterproof-advisor review WAVE-03`.
```

## After Codex finishes

1. In Claude Code, run `/meterproof-advisor review WAVE-03`. The advisor re-runs the offline checks, re-derives the expected facts and checks the independence evidence.
2. Then run `/meterproof-advisor gate G1`. It returns READY_FOR_OWNER_DECISION or NOT_READY.
3. The owner makes the P1.5 decision (HUMAN_GO, CONDITIONAL_GO or NO_GO) in `SPIKE_DECISION.md` and the G1 receipt. They then fast-forward `main` and push.
4. Only after HUMAN_GO, or a CONDITIONAL_GO the advisor has reconciled: paste `docs/ops/prompts/WAVE-04_P2.1-G2_CODEX.md`.
