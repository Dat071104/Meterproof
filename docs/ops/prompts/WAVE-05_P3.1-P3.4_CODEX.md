# WAVE-05 — P3.1–P3.4 → G3 packet (Codex wave order)

Advisor, 2026-12-02. G2 signed PASS by Dat (`686fd44`); `main` fast-forwarded locally to `686fd44` (push pending:
GitHub unreachable from the current network). Owner decision this session: the G1 condition (non-zero provider cost
evidence) moves from "before P3" to "before G3 signoff" (DEC-0019 below); it is closed by a separate owner-authorized
order, not in this wave.

```text
@start-here Execute METERPROOF WAVE-05 (P3.1–P3.4, G3 packet) exactly as written below.

You are the executor and the only writer. Claude Code is the advisor; Dat (owner) signs gates.
Work autonomously through all phases to the final STOP or a STOP condition; do not ask for confirmation between
phases. Each subphase keeps its own acceptance checks, receipt, commit(s) and checkpoint.

REPO / BRANCH
Repo root: D:\DATA_ENGINEER\METERPROOF\Meterproof.
Create branch p3/wave-05-p3.1-p3.4 from main @ 686fd44 (the only branch for this wave; no worktrees).

START STATE (anything else -> STOP and report)
- Branch main, HEAD 686fd44, origin/main may be behind (push pending; never push).
- Uncommitted: exactly docs/ops/prompts/WAVE-05_P3.1-P3.4_CODEX.md.
- No meterproof containers/volumes; Docker reachable (start Docker Desktop, wait up to 5 minutes).

ENVIRONMENT (every uv/python/pytest/ruff/mypy/dbt call)
  $env:UV_CACHE_DIR='D:\DATA_ENGINEER\METERPROOF\.meterproof\uv-cache'
  $env:UV_PROJECT_ENVIRONMENT='D:\DATA_ENGINEER\METERPROOF\.meterproof\uv-env'
  $env:MYPY_CACHE_DIR='D:\DATA_ENGINEER\METERPROOF\.meterproof\mypy-cache'
  $env:PYTHONDONTWRITEBYTECODE='1'
uv may sync the LOCKED set from PyPI. A new dependency needs a lock change -> allowed only if pure-Python, permissive
license, pinned, and recorded in the receipt; otherwise STOP. Never read D:\DATA_ENGINEER\METERPROOF\.meterproof\
openrouter.env or any key file. Generated run artifacts (sealed bundles, logs) go under
D:\DATA_ENGINEER\METERPROOF\.meterproof\ (outside the repo); only small SYNTHETIC/SANDBOX fixtures are committed.

SKILL LOADING (report every skill file read)
Tier 0: AGENTS.md (root + pack), START_HERE.md, session_start.py (must report OWNED), SESSION_BRIEF, OPERATING_RULES,
        CURRENT_TASK, docs/ops/PROJECT_STATUS.md, docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md.
Tier 1 at subphase start: build-team/SKILL.md (+ PONYTAIL_RULES, SELF_REVIEW_CHECKLIST);
        .agents/skills/meterproof-architecture (P3.1, P3.2), meterproof-evidence (P3.1), meterproof-differential-replay
        (P3.2, P3.3), meterproof-failure-drills (P3.4, final).
Tier 3 READ: docs/milestones/core/P3.md (incl. Reviewer note); docs/contracts/DOMAIN_AND_EVIDENCE_CONTRACT.md,
        DOMAIN_SPEC_v1.md, FIELD_ORIGIN_MAP.md; docs/architecture/SOURCE_CUT_PROTOCOL.md, ERD.md;
        docs/adr/ADR_002_SOURCE_MANIFEST.md, ADR_003_PUBLICATION_AND_ISOLATION.md;
        docs/experiments/EXPERIMENT_AND_FAULT_MATRIX.md (T05, T06, T09, T10); contracts/jsonschema/*.v1 + CHANGELOG.md;
        docs/research/OSS_REFERENCE_REGISTER.md (study-only rules); RISK-0021/0022/0023, DEC-0013, OPEN-Q-2.

FROZEN (any needed change -> STOP): the four contracts/jsonschema/*.v1.schema.json files and
tests/fixtures/contracts/schema_examples.json; revisions 0001–0004 (new revisions only: 0005+); pipelines/sql_spike/**.
independent_oracle/** may change ONLY for D9 and must stay stdlib-only with no production imports (import guard test
must still pass).

DECISIONS (pre-approved; implement, do not re-decide; a real conflict with code or a frozen contract -> STOP)
D1 (DEC-0019, owner, 2026-12-02) The G1 condition "non-zero provider cost evidence (paid run or owner export)" now
   applies before G3 signoff instead of before P3. Record verbatim in DECISION_LOG and the G1 receipt history note.
   Nothing in this wave makes provider calls; the G3 packet lists the condition as OPEN.
D2 (OPEN-Q-2 -> resolved) PROVIDER receipt occurred_at = provider-stated created_at normalized to UTC (source event
   time with provider provenance, DOMAIN_SPEC_v1.md:17). FIELD_ORIGIN_MAP.md:18 is scoped to APP receipts of the spike
   app; add one clarifying row/note for PROVIDER there (documentation, not a schema change). A provider record without
   created_at is rejected (no fabricated event time). Billing-period attribution of LINKED provider evidence follows
   the linked APP attempt's occurred_at; provider occurred_at is evidence time only. UNLINKED provider evidence
   (DEC-0013, C4) becomes an unattributed UNDETERMINED item in the period of its provider occurred_at instead of
   failing the snapshot. Tests: a cross-period pair (APP 2026-11-30T23:59:59Z, provider 2026-12-01T00:00:01Z) is
   attributed to November; an unlinked record yields UNDETERMINED, never zero cost.
D3 (P3.1 temporal model) All evidence stays append-only. Valid time = occurred_at (period membership); transaction
   time = first_observed_at (as-known-at). A correction is a NEW receipt/revision with its own first_observed_at; the
   original is never updated. Add an append-only provider observation revision table (revision 0005) that records
   later observations of the same binding+generation (re-observation, unlinked -> linked) with revision number and
   first_observed_at; the as-known-at view selects, per binding+generation, the latest revision with
   first_observed_at <= as_known_at. The API's 409 PROVIDER_GENERATION_ALREADY_OBSERVED becomes "append a revision"
   only when the payload differs; exact re-delivery stays idempotent. This closes RISK-0022. Provide as-known-at and
   effective-for-period SQL (views or dbt models) and correction-after-close fixtures; a historical as-known-at query
   must return byte-identical canonical output before and after a later correction is ingested.
D4 (P3.1 published_at) published_at belongs to report_versions only (set at publication), never to evidence.
D5 (P3.2 sealing) replay_manifest.v1 stays unchanged. Add a NEW additive contract
   contracts/jsonschema/sealed_manifest_bundle.v1.schema.json (+ CHANGELOG row) describing a sealed bundle: the frozen
   manifest, the exported source receipts/payloads, provider extract, invoice extract, exclusions, price policy rows,
   sql_git_sha, oracle_fixture_sha256, dbt/python/postgres versions, and a per-file sha256 list with a bundle digest.
   Bundles are written once (refuse to overwrite). CLI tools/meterproof/verify_sealed_bundle.py exits non-zero on any
   single byte change, missing file, extra file or digest mismatch. Receipt wording: hashes/LSN prove integrity of what
   was sealed, never provider completeness.
D6 (P3.2 DB immutability) Revision 0005 adds append-only triggers to source_manifests, replay_runs (except the
   allowed PENDING->RUNNING->COMPLETED|FAILED state transition, enforced by a trigger), batch_candidates,
   verification_decisions and report_versions.
D7 (P3.3 replay) Replay loads a sealed bundle into an isolated per-run schema (deterministic name derived from the
   bundle digest) and runs the existing dbt project against that schema only — never the live tables. Canonical
   output: stable business keys, sorted rows, Decimal strings, nulls explicit, runtime IDs/timestamps excluded.
   Row-level diff tool for two candidates (business keys + changed fields). T10 batch half: N=5 replays of one bundle
   give the same digest on fresh schemas. Wrong-policy control: same bundle with price policy version v2 (different
   unit price) yields the expected row diff on exactly the priced facts. The stream half of T10 is P4; record it.
D8 (P3.4 publication) Revision 0005 adds report_pointers (tenant_id, scope, billing_period_id) -> current
   report_version_id plus a monotonic pointer_version. Publication is one transaction: require the decision row
   VERIFIED + EQUAL + published_eligible + empty unresolved_items + coverage gate passed and manifest digest matching;
   insert the immutable report_version; then UPDATE the pointer WHERE pointer_version = expected (CAS). Zero rows
   updated -> rollback with a coded STALE_PUBLICATION error. Rollback runbook: moving the pointer back is a CAS to an
   EXISTING older report_version_id of the same scope; nothing is deleted. Output conforms to
   published_read_report.v1. Real DB fault tests: T05 (late correction after publication: v1 stays addressable, v2
   published from a later as_known_at), T06 (SQL pricing mutant detected by the oracle -> publication refused, pointer
   unchanged), T09 (two real connections race; stale CAS loses; no version removed), T10 batch (D7).
D9 (RISK-0023) independent_oracle keys generations by (provider_id, provider_account_ref, provider_generation_id).
   Test: a same-id/two-binding fixture no longer conflates spend. Stdlib-only; import guard unchanged and passing.
D10 RISK-0021 unchanged unless a P3.1 change resolves it naturally; record either way.

TEST-FIRST RULE: every new guard/behavior gets a negative control shown failing (or accepted wrongly) before the
implementation, with command, exit code and assertion in the receipt. Tests that pass before the change are labelled
coverage, not negative controls.

PHASE 0 — Start
[ ] Session start (OWNED), START STATE, ENVIRONMENT. Create the branch.
[ ] Commit this order unchanged: "docs(advisor): WAVE-05 P3.1-P3.4 order".
[ ] Records commit "docs(records): G2 signed, P3 started": PROJECT_STATUS (G2 PASS 686fd44, main ff local, push pending
    by owner, D1), P2.md status/RESUME_POINT to PASS (release boxes may now be checked with the G2 receipt as evidence),
    milestones.json P3 IN_PROGRESS, P3.md status IN_PROGRESS, DECISION_LOG DEC-0019 (D1) and DEC-0020 (D2–D10 summary).
[ ] CURRENT_TASK: plan P3.1..P3.4 with checkpoints.

PHASE 1 — P3.1 temporal model (rounds 0/3): D2, D3, D4, D10. Revision 0005 part 1 (revision table, views). Receipt
  docs/gates/G3/P3.1_receipt.md. Tester V2. Commit "feat(p3.1): as-known/valid time model and provider revisions".
  CHECKPOINT.
PHASE 2 — P3.2 immutable manifest (rounds 0/3): D5, D6. New schema + CHANGELOG, sealing writer, verify CLI, single-
  mutation controls (byte flip, missing, extra, digest), DB immutability triggers. Receipt P3.2_receipt.md. Tester V2.
  Commit "feat(p3.2): sealed manifest bundle and integrity check". CHECKPOINT.
PHASE 3 — P3.3 deterministic SQL replay (rounds 0/3): D7, D9. Receipt P3.3_receipt.md with the five digests and the
  wrong-policy diff. Tester V2. Commit "feat(p3.3): isolated deterministic replay and row diff". CHECKPOINT.
PHASE 4 — P3.4 publication (rounds 0/3): D8. Rollback runbook docs/runbooks/REPORT_ROLLBACK.md. Receipt
  P3.4_receipt.md with T05/T06/T09/T10 evidence. Tester V2. Commit "feat(p3.4): CAS report publication and fault
  tests". CHECKPOINT.
PHASE 5 — Final checks and G3 packet
[ ] From a clean DB: offline contracts/unit; ordered integration incl. migrations 0001->0005 and downgrade; P2 E2E
    still green (regression); P3 replay N=5; T05/T06/T09/T10; dbt counts; project ruff/format, ruff on
    independent_oracle pipelines, mypy; validator; hygiene; pinned Gitleaks history + tree; claims audit with its
    negative control. Commands, exit codes, counts, log paths, digests.
[ ] docs/gates/G3/G3_GATE_RECEIPT.md (Status IN_PROGRESS, owner block blank, release boxes unchecked, G1 condition
    listed OPEN per D1) and G3_READINESS_SELF_CHECK.md. PROJECT_STATUS, P3.md evidence/RESUME_POINT, _agent_ops
    records (commit them with explicit paths), repo-map refresh, master report. Tear down meterproof resources.
[ ] Commit "docs(g3): draft G3 packet (unsigned)". STOP.

STOP IF
- START STATE differs; a decision needs a change to a FROZEN item; a phase uses all its rounds without green
  acceptance; a checkpoint lacks evidence for an acceptance check;
- any step needs a provider call, key file, cloud, paid service, push, merge, extra branch or worktree;
- a needed dependency is not pure-Python/permissive.
FIXTURE-ALIGNMENT RULE: if a precondition fails only because a hand-built test fixture lacks a field production code
already emits, align the fixture, record it, continue.

CLAIMS: no exactly-once, no provider completeness, no global accuracy, no Flink/CDC claims (P4). VERIFIED only for a
declared scope. Origins SANDBOX/SYNTHETIC only; no money-saved claims.

GIT AND COST
Local commits on p3/wave-05-p3.1-p3.4 only, explicit paths (never `git add .`), repo-map refresh with --stage before
code commits. NO push, NO merge. USD 0.

FINISH
EXECUTION REPORT (format: docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md) as your final chat message AND written to
D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-05_EXECUTION_REPORT.md. Include a per-subphase table:
negative controls (failing-before log) | commit | passing-after log | acceptance check -> evidence path.
```
