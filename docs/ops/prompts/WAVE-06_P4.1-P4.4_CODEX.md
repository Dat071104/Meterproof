# WAVE-06 — P4.1–P4.4 → G4 packet (Codex wave order)

Advisor, 2026-12-03. Rev 2: folds the read-only co-advisor critique
`D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-06_ORDER_CRITIQUE.md` (GPT-6.1 Sol xhigh; 13 MUST-FIX, 4 SHOULD,
1 NICE — all accepted; numbers in brackets [Cn] point to it).
APPROVED: Dat signed G3 PASS and authorized merge+push and P4 on 2026-12-03; main @ 4f5b8a8 (pushed).
Launching this order approves D1–D18 (DEC-0006 waves).

```text
@start-here Execute METERPROOF WAVE-06 (P4.1–P4.4, G4 packet) exactly as written below.

You are the executor and the only writer. Claude Code is the advisor; Dat (owner) signs gates.
Autonomous mode is confirmed for the ALLOWED WRITES below: work through all phases to the final STOP or a STOP
condition; do not ask for confirmation between phases. Each subphase keeps its own acceptance checks, receipt,
commit(s) and checkpoint. Model/effort are set by the advisor at launch; never block on your self-reported model name.

REPO / BRANCH
Repo root: D:\DATA_ENGINEER\METERPROOF\Meterproof. Create branch p4/wave-06-p4.1-p4.4 from main @ 4f5b8a8
(the only branch for this wave; no worktrees).

START STATE (anything else -> STOP and report)
- Branch main, HEAD 4f5b8a8; G3 owner block signed in docs/gates/G3/G3_GATE_RECEIPT.md.
- Uncommitted: exactly docs/ops/prompts/WAVE-06_P4.1-P4.4_CODEX.md.
- No meterproof containers/volumes; Docker reachable (start Docker Desktop, wait up to 5 minutes). Unrelated
  containers (e.g. dataforge-*) are never stopped or changed.

ENVIRONMENT (every uv/python/pytest/ruff/mypy/dbt call)
  $env:UV_CACHE_DIR='D:\DATA_ENGINEER\METERPROOF\.meterproof\uv-cache'
  $env:UV_PROJECT_ENVIRONMENT='D:\DATA_ENGINEER\METERPROOF\.meterproof\uv-env'
  $env:MYPY_CACHE_DIR='D:\DATA_ENGINEER\METERPROOF\.meterproof\mypy-cache'
  $env:PYTHONDONTWRITEBYTECODE='1'
Java: NEVER the host JDK (Oracle 23 shim hangs). Build/test Java only inside the Maven image pinned by FULL digest in
docs/architecture/TOOLCHAIN_PINS.md, Maven repository mounted from D:\DATA_ENGINEER\METERPROOF\.meterproof\m2.
Run jobs only on the pinned flink:2.2.1-java17 images. Never read D:\DATA_ENGINEER\METERPROOF\.meterproof\
openrouter.env or any key file. Run artifacts (logs, jars, checkpoints, descriptors, Kafka dumps) go under
D:\DATA_ENGINEER\METERPROOF\.meterproof\wave06\ (outside the repo); only small SYNTHETIC/SANDBOX fixtures are
committed. If Windows reserves a port, use an allowed loopback port via local env and record it.

SKILL LOADING (report every skill file read)
Tier 0: AGENTS.md (root + pack), START_HERE.md, session_start.py (must report OWNED), SESSION_BRIEF, OPERATING_RULES,
        CURRENT_TASK, docs/ops/PROJECT_STATUS.md, docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md.
Tier 1 at subphase start: build-team/SKILL.md (+ PONYTAIL_RULES, SELF_REVIEW_CHECKLIST);
        .agents/skills/meterproof-architecture (all), meterproof-evidence (P4.2), meterproof-differential-replay
        (P4.3, P4.4), meterproof-failure-drills (P4.1 restart, P4.4, final).
Tier 3 READ: docs/milestones/core/P4.md; docs/architecture/SOURCE_CUT_PROTOCOL.md, ERD.md, TOOLCHAIN_PINS.md;
        docs/adr/ADR_005, ADR_006, ADR_002, ADR_003; docs/contracts/DOMAIN_AND_EVIDENCE_CONTRACT.md, DOMAIN_SPEC_v1.md,
        FIELD_ORIGIN_MAP.md; docs/experiments/EXPERIMENT_AND_FAULT_MATRIX.md (T01, T03, T04, T10 stream);
        contracts/jsonschema/*.v1 + CHANGELOG.md; docs/research/OSS_REFERENCE_REGISTER.md,
        docs/research/debezium-outbox-review.md; DEC-0021; pipelines/{debezium,flink_java}/ARCHITECTURE_BOUNDARY.md;
        infra/db/versions/0002, 0006; services/durable_worker/worker.py (outbox bookkeeping only).
        NOT read while writing Java business logic (D7): pipelines/dbt/**, pipelines/sql_spike/**,
        independent_oracle/**, core/replay/temporal.py.

FROZEN (any needed change -> STOP): all contracts/jsonschema/*.v1.schema.json and
tests/fixtures/contracts/schema_examples.json; Alembic revisions 0001–0008; pipelines/sql_spike/**; pipelines/dbt/**;
independent_oracle/**; core/publication/**, core/replay/**, core/comparator/** behavior; tools/meterproof/
freeze_manifest.py behavior; the P2 source manifest, sealed bundle format and their DB rows/hashes; image pins in
TOOLCHAIN_PINS.md (a pin change is an ADR-006 reopen -> STOP).

ALLOWED WRITES [C17]: infra/compose/compose.yaml and local-run env documentation; ONE new schema revision 0009 (0010+
only if needed, sequential); pipelines/debezium/** and pipelines/flink_java/** (incl. packaging-only helpers and
P4-local schemas under pipelines/flink_java/contracts/); new tools/meterproof/p4_*.py orchestration/setup helpers;
targeted P4 unit/integration fixtures and tests; docs/contracts/P4_STREAM_ADDENDUM.md; docs/gates/G4/**; P4.md,
PROJECT_STATUS.md, milestones.json; architecture/ADR clarifications and research notes; .github/workflows (D17 only);
explicit project-owned _agent_ops records. Any other source edit needs an advisor amendment (STOP and ask).

DECISIONS (pre-approved; implement, do not re-decide; a real conflict with code or a frozen contract -> STOP)
D1 Scope and cost. P4.1–P4.4 plus an unsigned G4 packet. Local Docker only (compose profiles cdc/stream/full),
   SYNTHETIC/SANDBOX origins only, no provider/cloud/paid calls. USD 0.
D2 Resources [C14]. Docker allocation ~7.61 GiB shared with unrelated containers. Start with: PG 512MiB; Kafka 1GiB
   with -Xms256m/-Xmx512m; Connect 1280MiB with -Xms256m/-Xmx640m; JM 1GiB/process 768MiB; TM 1640MiB/process
   1280MiB; parallelism 1. Build Maven sequentially while heavy services are down, with its own memory cap. Report
   per-container peaks/OOM flags, total Docker usage incl. unrelated containers, and disk headroom. Tune within the
   pins/allocation before calling anything incompatible; if the runtime cannot fit with a measured margin -> STOP
   with numbers. Never stop unrelated workloads or change the Docker allocation.
D3 Outbox reality [C4]. Source receipt history is append-only; outbox_events carries mutable delivery bookkeeping
   used by services/durable_worker/worker.py — preserve that behavior. Revision 0009 rejects DELETE and any change to
   outbox business identity/payload/hash/routing/import fields while permitting only the existing worker bookkeeping
   columns. Capture INSERT and initial-snapshot rows; filter bookkeeping UPDATEs before the router, with live evidence
   that they cause no new business delivery/effect. Never disable existing source/admission/revision triggers.
   UPDATE/DELETE/tombstone coverage comes from an isolated raw probe (D5). No source-table polling may replace WAL
   delivery; bounded health/status polling for orchestration is allowed.
D4 Router, keys, converters [C3]. Configure the pinned Outbox Event Router explicitly for the real 0002 columns:
   event id = source_event_id, routing discriminator = source_kind, payload = payload, event type = event_type, and
   exact APP/PROVIDER/INVOICE topic mappings from ADR-005. Kafka keys are unambiguous tuples containing the ADR-005
   fields, never aggregate_id alone. A small packaging-only Connect SMT is authorized if built-in transforms cannot
   preserve these keys and source metadata; it contains no billing/selection logic and preserves payload semantics.
   Define and test converter key/value settings (JsonConverter, no schema registry, no Confluent-licensed parts),
   JSON payload expansion vs string encoding, headers, null/tombstone handling. Preserve Debezium op/snapshot status,
   source LSN and txId in the transport envelope/audit before routing; snapshot-unavailable coordinates stay
   explicitly null with provenance. Golden captures from the real 3.7.1 router prove all three keys/topics and
   snapshot-to-WAL metadata, including an invoice without logical_request_id.
D5 Privileges and setup [C11]. Run Alembic through the new revision first. A local admin step (tools/meterproof/
   p4_setup*.py) then provisions env-secret-backed NOSUPERUSER/NOCREATEDB/NOCREATEROLE/NOINHERIT CDC and sink login
   roles; passwords never appear in migrations, recorded commands, config dumps or committed files. CDC role: CONNECT,
   USAGE on meterproof, SELECT only on outbox_events; admin pre-creates the fixed pgoutput publication
   FOR TABLE meterproof.outbox_events; publication.autocreate.mode=disabled; one fixed slot; heartbeats on;
   snapshot.mode=initial. State explicitly that REPLICATION is an elevated local-lab capability, not table-level WAL
   authorization. Sink role: USAGE + required DML on its pre-created schema/tables/sequences only; no ownership or
   inherited/PUBLIC grants reaching Core tables. Prove real CDC capture and real-role denied writes to source,
   decision, report and pointer tables. The raw probe (test-only table in its own schema, created by the test fixture,
   never by a migration) has its own publication/slot/privileges/connector and is removed after its sequential test.
D6 Retention and backpressure [C12]. Slot-loss drill only on a disposable, explicitly named scratch DB/connector/slot,
   connector stopped first, never the primary lab slot: delete the slot, keep stored offsets, and show the resume
   preflight REFUSES (invalidates the old cut) instead of silently accepting a new initial snapshot; recovery needs an
   explicit fresh snapshot, new cut/descriptor and re-proven identities. No unbounded WAL generation: record a fixed
   write/time budget and abort thresholds before the drill; monitor pg_replication_slots state, retained WAL, Kafka
   log-start/end offsets, log bytes and Docker disk. Pre-create non-compacted business topics with explicit
   partitions and retention longer than the test/recovery horizon. A scratch Kafka expiry test proves an unavailable
   required start offset BLOCKS with no earliest/latest fallback; a capped downstream pause/resume shows observed
   lag/retained-byte growth, recovery without gap and no unbounded buffering.
D7 Java independence [C5]. Phase 0 commits docs/contracts/P4_STREAM_ADDENDUM.md containing EXACTLY these neutral
   rules (cite DOMAIN_SPEC_v1, DOMAIN_AND_EVIDENCE_CONTRACT, DEC-0021; no new semantics):
   - PROVIDER: latest admitted revision ordered by first_observed_at, then DB-allocated revision_number.
   - APP anchor: earliest admitted APP receipt ordered by occurred_at, first_observed_at, source_receipt_id.
   - Select the revision BEFORE period attribution/filtering; linked PROVIDER period attribution follows the admitted
     APP anchor; half-open [start,end) on money; ordinary period filtering is not an incompleteness exclusion.
   - Unresolved obligations are cut-scoped and fail closed; timeouts/unlinked provider evidence stay UNDETERMINED
     items, never zero cost; whole-import invoice coverage per the P3 coverage rules.
   Java receives receipt bodies through real Kafka and may receive, from the same sealed snapshot via a
   packaging-only, hash-bound sidecar: raw provider bindings (provider_id, provider_account_ref), admission/revision
   facts, invoice import/coverage facts, price-policy values and case membership. Missing required metadata BLOCKS;
   no live DB lookup, no inferred binding. Java independently selects revisions, links anchors, computes amounts and
   unresolved items; it must NOT consume SQL-selected anchor_receipt_ids, selected winners, SQL facts or oracle
   answers, and you must not read/port dbt, sql_spike, oracle or core/replay/temporal.py as algorithm sources.
   Record raw-input lineage and hand-worked temporal/tie/cross-period cases in the P4.3 receipt.
D8 Time and state [C9]. Bounded lab watermark: 5-second bounded out-of-orderness, 1-second partition idleness —
   recorded as test configuration, not a provider-completeness guarantee. Membership only from the sealed knowledge
   cut. Retain admitted raw observations/revisions through terminal closure; beyond-watermark admitted evidence goes
   through correction/recomputation, never dropped silently. State TTL disabled for this finite replay; state bounded
   by the sealed population and released only after durable final receipts. Unbounded-stream TTL safety: unproven
   (risk entry). Later knowledge needs a new cut, never mutation of an old one.
D9 Identities and schema [C2][C10]. Raw-delivery audit per record: source identity (tenant_id, source_kind,
   source_event_id, source_receipt_id, payload_sha256), Debezium LSN/txId/op/snapshot, transport_delivery_id =
   (topic, partition, offset), and read-attempt id (distinct from coordinates). Transport ids never enter
   source_receipt.v1. A duplicate delivery or connector retry produces another audit row, no second canonical
   effect, never a new provider attempt; APP/PROVIDER/INVOICE stay distinct streams. Keep strict frozen v1 receipt
   validation: unknown receipt fields, unknown schema versions, missing required fields and invalid source/outcome
   pairs produce a retained rejection/dead-letter record and BLOCK the cut; only explicitly extensible
   transport-envelope fields may be ignored, with audit. Probe-table additive DDL is tested separately and labelled
   as transport-only scope.
D10 Sink and replay isolation [C6]. Revision 0009 adds a separate schema (e.g. meterproof_stream) with: candidate
   rows keyed by execution_id + tenant/origin/period/policy/business key; an inbox keyed by (execution_id,
   tenant_id, source_kind, source_event_id) — document this source-qualified clarification of ADR-005 in the
   addendum; sink commit receipts. Each independent replay uses a fresh execution_id; recovery keeps it. One serial
   JDBC writer transaction inserts the inbox identity and all affected deterministic candidate effects; any failure
   rolls back both; a payload-hash conflict BLOCKS. Replayed inputs must rebuild restored Flink state even when the DB
   already has their effects (never suppress upstream state reconstruction via the inbox); prove replay cannot
   overwrite a newer complete candidate with a stale partial aggregate. Tests: duplicate input, rollback, partial-run
   restart then a new event, cross-source identical event ids, three fresh executions without deleting shared source
   evidence. At-least-once delivery + idempotent effect; no end-to-end exactly-once claim.
D11 Checkpoint semantics [C7]. RuntimeExecutionMode.STREAMING explicitly, KafkaSource with explicit start offsets and
   setBounded(exclusive end offsets), checkpointing, declared restart strategy; never BATCH/AUTOMATIC as a
   substitute. Enable checkpoints after tasks finish via the pinned 2.2.1 API/config and prove end-of-input behavior
   on the real job. One persistent host directory bound to the same Linux checkpoint URI in JM and TM. Success needs:
   source progress covering every vector endpoint, terminal finalization, a completed checkpoint covering that
   finalized state, flushed JDBC effects and a matching sink commit receipt. A timer checkpoint before the last input,
   job FINISHED, Kafka group offsets or a savepoint alone are insufficient. Run a tiny pinned-version compatibility
   probe first; if covering completion cannot be evidenced -> BLOCKED, never an invented checkpoint id.
D12 Same-cut proof and P4 artifacts [C1][C2]. Keep the P2 source manifest, sealed bundle, DB rows and hashes
   unchanged; do not claim new artifacts validate as replay_manifest.v1; do not rewrite a bundle's NOT_RUN stream
   fields. Freeze with include_snapshot=True and seal the same-transaction export. New versioned P4 input descriptor
   (schema under pipelines/flink_java/contracts/) binds: source manifest SHA, bundle digest, PG snapshot/LSN, CDC
   snapshot/handoff evidence, explicit Kafka start/end vectors as arrays of {topic, partition, offset} (end exclusive),
   pinned topic identity/partition topology, Flink code SHA + JAR SHA, policy/config, external scope hashes. Seal it
   before Flink runs; write a separate immutable completion receipt (checkpoint id, final watermark, sink
   keys/count/digest, commit evidence). Fail on topic recreation, truncation, missing partitions or unavailable
   starts; auto offset reset disabled. Reconcile deduplicated (tenant_id, source_kind, source_event_id,
   source_receipt_id, payload_sha256) against admitted sealed rows; classify/audit out-of-scope records without
   applying them; undeclared in-scope extras, missing identities or changed payloads -> NOT_COMPARABLE/BLOCKED with a
   diff. Never substitute lag, max LSN or counts. Negative controls: missing event, changed payload, foreign-scope
   event, duplicate boundary delivery, unavailable start offset.
D13 Comparison [C15]. Export exactly one {case_id, origin, facts} row per declared case, sorted, full agreed fact
   fields, decimal scales, sorted unordered arrays, stable provenance. Preflight both bindings, unique/exact case
   membership, policy/coverage/correction closure, descriptor integrity and completed sink/checkpoint evidence;
   reject duplicate cases and missing/extra fields; then call the UNCHANGED core.comparator.compare_candidates
   (never hard-code equal hashes as a substitute for preflight). Adapters serialize/select only. Record
   EQUAL/DIFFERENT/NOT_COMPARABLE/ERROR and differing keys; disagreement is not business MISMATCH. P5 verifier,
   mutants and MP-004 stay deferred.
D14 Faults [C8][C9]. T03: record completed checkpoint C0 and its source progress; commit a distinguishable event E
   beyond C0 to JDBC, emit an external durable COMMIT marker, hold a test-only barrier preventing any checkpoint
   containing E; verify marker + checkpoint state, then SIGKILL the actual TaskManager (keep container id, PID,
   exit/restart logs, checkpoint timeline). Resume the same execution from C0; prove E's coordinates were re-read and
   its effect applied once; release finalization; complete a new covering checkpoint; compare final business keys,
   counts and canonical digest with the fault-free run (checkpoint ids/timestamps may differ). Negative control:
   sink idempotency disabled -> double apply detected. Connect kill mid-stream is part of P4.1. T04: permute real
   Kafka consumption/delay partitions (never insert a linked provider before its required DB attempt exists):
   provider-before-APP consumption, within/beyond-bound lateness, equal-time revisions, cross-period anchors, a
   receipt first observed after the cut; finalize only after all endpoints/corrections drain; equal to in-order
   output. T10 stream half: 3 fresh executions of one descriptor -> equal canonical digests.
D15 Phase dependencies [C13]. Phase 1 proves real snapshot/WAL delivery, connector-offset resume, identity coverage
   and retention-loss refusal via the raw audit — not the final JDBC effect guarantee. Phase 2 proves identity
   separation, schema rejection, retention/backpressure and unchanged source attempt identities. Canonical-effect
   assertions from P4.1/P4.2 are discharged in Phase 4 (live T01/T03); record that dependency in both receipts and
   link the evidence before the G4 packet. These named dependencies permit continuation; any other missing
   acceptance evidence still stops the wave.
D16 Java packaging [C16]. Pin exact Flink, Kafka connector 5.0.0-2.2, PostgreSQL JDBC, serializer, test and Maven
   plugin versions; record dependency tree and licenses (Apache-2.0/BSD/MIT only). Flink runtime deps provided;
   package Kafka/JDBC runtime deps without duplicate Flink classes; keep SPI metadata; strip invalid shaded
   signatures. Verify JAR SHA, Java 17 bytecode, deserialization, JDBC connection and bounded submission on the
   unchanged 2.2.1 images; verify the 5.0.0-2.2 KafkaSource API against the pinned artifacts (do not trust older
   examples). Download pinned artifacts once, then show a cached/offline rebuild. No pin upgrade.
D17 CI. GitHub CI stays light: one optional job running `mvn -B test` (unit only) in the pinned Maven image; live
   CDC/Flink tests stay local and opt-in (env-gated, like METERPROOF_DB_SMOKE).
D18 Claims and records. No exactly-once, no provider completeness from lag/checkpoints, no global accuracy, no
   money-saved claims; the stream path produces a candidate, never a publication (only the existing Core publisher
   writes reports/pointers; nothing in P4 calls it). DEC-0022 summarizes D1–D18; RISK entries for every guarantee
   left unproven. OSS study just-in-time per the register; study-only licenses never copied.

TEST-FIRST RULE [C18]: one targeted failing-before or mutation control per distinct externally observable
invariant/failure boundary (not per setter/mapper/config line), with command, exit code and assertion in the receipt.
Tests that pass before the change are labelled coverage. Reuse the real bounded fixture/runner and the sequential
probe connector. Do not add a workflow framework, generic CDC platform, XA/2PC, new publication path, P5 mutation
catalogue or MP-004 implementation.

PHASE 0 — Start
[ ] Session start (OWNED), START STATE, ENVIRONMENT. Create the branch.
[ ] Commit this order unchanged: "docs(advisor): WAVE-06 P4.1-P4.4 order".
[ ] Records commit "docs(records): G3 signed, P4 started": PROJECT_STATUS, P3.md -> PASS (release boxes may now be
    checked with the G3 receipt as evidence), milestones.json P4 IN_PROGRESS, P4.md IN_PROGRESS, DEC-0022,
    docs/contracts/P4_STREAM_ADDENDUM.md (D7, D10 inbox clarification).
[ ] CURRENT_TASK: plan P4.1..P4.4 with checkpoints.

PHASE 1 — P4.1 Debezium snapshot+WAL (rounds 0/3): D2–D6, D15. Receipt docs/gates/G4/P4.1_receipt.md. Tester V2.
  Commit "feat(p4.1): Debezium outbox CDC with restart and retention guards". CHECKPOINT.
PHASE 2 — P4.2 identities and retention (rounds 0/3): D6, D9, D15. Receipt P4.2_receipt.md. Tester V2. Commit
  "feat(p4.2): CDC identities, offset vectors and schema guards". CHECKPOINT.
PHASE 3 — P4.3 Flink independent job (rounds 0/3): D7, D8, D10, D11, D16. Java unit tests (Maven container) +
  compatibility probe + live bounded run into the isolated sink; denied-write test; JAR SHA. Receipt P4.3_receipt.md.
  Tester V2. Commit "feat(p4.3): independent Flink candidate job and idempotent sink". CHECKPOINT.
PHASE 4 — P4.4 same-cut handshake and faults (rounds 0/3): D12–D14, discharge D15. Receipt P4.4_receipt.md with
  descriptor, completion receipt, comparator result, T01/T03/T04/T10-stream evidence and crash logs. Tester V2.
  Commit "feat(p4.4): same-cut stream handshake and crash recovery tests". CHECKPOINT.
PHASE 5 — Final checks and G4 packet
[ ] One final clean-stack run after code is frozen (reference, do not repeat, identical Phase-4 logs if they are the
    final evidence): offline contracts/unit; full integration (P2/P3 regression green); P2 E2E; Maven unit tests;
    live CDC/Flink suite (opt-in env); T01/T03/T04/T10-stream; CI-equivalent ruff/format/mypy exactly as
    .github/workflows/meterproof-ci.yml; validate_overlay; check_adr_scores; strict hygiene; pinned Gitleaks history
    + tree; claims audit with its negative control. Commands, exit codes, counts, log paths, digests, docker stats.
[ ] docs/gates/G4/G4_GATE_RECEIPT.md (Status IN_PROGRESS, owner block blank, release boxes unchecked) with a crosswalk
    of every P4 card Build/Artifacts/Verification/Receipt item and release item -> command, source/code/JAR/
    descriptor hashes, expected/observed, negative control, test tier, limitation; G4_READINESS_SELF_CHECK.md.
    PROJECT_STATUS, P4.md evidence/RESUME_POINT, _agent_ops records (explicit paths), repo-map refresh, master
    report. Tear down all meterproof containers/volumes (leave unrelated ones).
[ ] Commit "docs(g4): draft G4 packet (unsigned)". STOP.

STOP IF
- START STATE differs; a decision needs a change to a FROZEN item or a write outside ALLOWED WRITES; a phase uses all
  its rounds without green acceptance; a checkpoint lacks evidence not covered by D15;
- the stack cannot fit the Docker allocation (D2); a pinned image/connector combination fails after documented
  config fixes (ADR-006 reopen); covering checkpoint completion cannot be evidenced (D11 -> BLOCKED);
- any step needs a provider call, key file, cloud, paid service, push, merge, extra branch or worktree;
- a needed dependency is not permissive/pinned; you see another session's edits in this checkout.
FIXTURE-ALIGNMENT RULE: if a precondition fails only because a hand-built test fixture lacks a field production code
already emits, align the fixture, record it, continue.

GIT AND COST
Local commits on p4/wave-06-p4.1-p4.4 only, explicit paths (never `git add .`), repo-map refresh with --stage before
code commits. NO push, NO merge. USD 0.

FINISH
EXECUTION REPORT (format: docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md) as your final chat message AND written to
D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-06_EXECUTION_REPORT.md, refreshed after each checkpoint
(sessions may be cut). Include a per-subphase table: negative controls (failing-before log) | commit |
passing-after log | acceptance check -> evidence path.
```
