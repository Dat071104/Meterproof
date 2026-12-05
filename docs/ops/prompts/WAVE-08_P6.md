# WAVE-08 — P6.1–P6.4 production-style demo, operating metrics, security, budget-safe release

Advisor, 2026-12-05. Rev 2: folds in the read-only co-advisor critique
`D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-08_ORDER_CRITIQUE.md` (GPT-6.1 Sol xhigh on Rev 1): 13 MUST-FIX,
5 SHOULD and 1 NICE, all accepted as G1-G19 inside the order. Per G18, P6 is dispatched in two parts: WAVE-08A
(P6.1 + non-observability P6.3) and then WAVE-08B (P6.2, the rest of P6.3, P6.4 and the G6 packet).

APPROVED: Dat signed G5 PASS and authorized P6 on 2026-12-05: "ok làm P6 đi". main is at a7ff5d5, pushed, CI green. Launching this order approves decisions F1–F14 and G1–G19.

Executor: Gemini 4 Hydrogen, effort high. The executor is the only writer.

```text
@start-here Execute METERPROOF WAVE-08 (P6.1–P6.4) exactly as written below.

ROLES
- You are the executor and the only writer.
- Claude Code is the advisor. Dat, the owner, signs gates.

AUTONOMY
- Autonomous mode is confirmed for the ALLOWED WRITES below.
- Work through all phases to the final STOP or to a STOP condition. Do not end your turn at checkpoints.
- The wave may span several sessions. Persist checkpoints as F14 requires.
- Never start a duplicate runner.
- Never block on your self-reported model name.

REPO / BRANCH
- Repo root: D:\DATA_ENGINEER\METERPROOF\Meterproof.
- Create branch p6/wave-08-p6 from main @ a7ff5d5. It is the only branch for P6, and WAVE-08B continues on it. No worktrees
  (except the G4-style disposable restore/drill stacks, which are Docker volumes, not git worktrees).

START STATE (anything else -> STOP and report)
- Branch main, HEAD a7ff5d5. G5 is signed PASS in docs/gates/G5/G5_GATE_RECEIPT.md.
- Uncommitted: exactly this order file.
- No meterproof containers or volumes exist.
- Docker is reachable. If not, start Docker Desktop and wait up to 5 minutes.
- Never stop or change unrelated containers (dataforge-*).
- Retain wave06\, wave07\, wave07b\ and the lab ledger. They are read-only.

ENVIRONMENT
- Same as WAVE-07B: the uv cache, the uv-env project environment, the mypy cache and PYTHONDONTWRITEBYTECODE.
- Java and Flink run only through pinned Docker images. NEVER use the host JDK.
- Run artifacts go to D:\DATA_ENGINEER\METERPROOF\.meterproof\wave08\, outside the repo.
- Never read openrouter.env or any key file.

SKILLS
- Tier 0: as in WAVE-07B.
- Tier 1:
  - build-team (with PONYTAIL_RULES and SELF_REVIEW_CHECKLIST);
  - meterproof-architecture (P6.1, P6.4);
  - meterproof-failure-drills (P6.2, P6.3);
  - meterproof-evidence (P6.1 sanitization);
  - repo-hygiene-team (P6.3 scans).
- Tier 3, read:
  - docs/milestones/core/P6.md
  - docs/architecture/SECURITY_PRIVACY_COST.md, STACK_AND_CAPABILITIES.md, PROVIDER_KEY_POLICY.md, LINEAGE_AND_TRACE.md
  - docs/adr/ADR_003_PUBLICATION_AND_ISOLATION.md and ADR_004_TWO_DEPLOYMENT_PROFILES.md
  - services/*/ARCHITECTURE_BOUNDARY.md
  - services/ingestion_api/** (auth, invoice_imports, storage)
  - core/publication/** (publisher, read_report)
  - infra/compose/compose.yaml and infra/db/**
  - docs/gates/G5/T12_receipt.md, T03_receipt.md and MP-004/
  - docs/ops/reviews/G5_GATE_REVIEW.md (carry-overs)

FROZEN (any needed change -> STOP)
- Everything frozen through WAVE-07B.
- Alembic revisions 0001–0010; existing v1 schemas; core/replay/**; core/comparator API.
- Publisher CAS/fence/history behavior; P5 admission rules (finalize_p5_execution, FIX1 boundary, R1).
- dbt/oracle/Java business semantics and the healthy JAR cbafb8fa....
- Existing ingestion write semantics. Hardening may only add rejection paths: size, rate and malformed input.
- The accepted G5 packet and all historical evidence.

ALLOWED WRITES
- This order file, unchanged.
- services/verification_api/** (new read-only API/UI package).
- Additive Alembic revision 0011 (and 0012 only if F5 needs it), limited to the read role, RLS policies and read views.
- New contracts/openapi/verification_api.v1 contract (plus a CHANGELOG entry).
- Additive hardening in services/ingestion_api/**: request size limits, rate limiting, CSV validation rejections. Business write logic stays unchanged.
- Additive observability helpers: core/observability/** or services/*/metrics.py, and tools/meterproof/p6_*.py runners.
- infra/compose/compose.yaml: an additive "obs" profile and a "verify-api" service only. Existing services and pins stay unchanged.
- infra/observability/** (Prometheus config, alert rules, Grafana provisioning and dashboard JSON).
- tests/security/**, tests/integration/test_p6_*.py, tests/unit/test_p6_*.py, tests/e2e/test_p6_*.py.
- docs/security/** (threat model, security matrix); docs/ops/runbooks/**; docs/ops/OPERATIONS_MANUAL.md.
- docs/architecture/TOOLCHAIN_PINS.md (new image pins only).
- New ADR_007_READ_API_AND_OBSERVABILITY.md (weighted options per the ADR template).
- docs/gates/G6/**; P6.md; PROJECT_STATUS.md; milestones.json (P6 IN_PROGRESS only).
- .github/workflows/meterproof-ci.yml (offline P6 test collection only).
- DEC/RISK entries; project-owned _agent_ops records.
- Anything else needs an advisor amendment (STOP and ask).

DECISIONS (pre-approved; implement them, do not re-decide; a real conflict -> STOP)

F1 Scope and cost.
   - P6.1–P6.4 only; no Lite, Atlas or UI beyond P6.1.
   - Local Docker only. SYNTHETIC/SANDBOX data only. USD 0.
   - No cloud, provider or paid call. No public deployment (see F11).
   - Resources: the WAVE-07A D2 caps; serial heavy runs; parallelism 1.

F2 Read API boundary (P6.1, ADR-003/004).
   - New service services/verification_api, a FastAPI app with its own process, port and compose service. It is separate from ingestion_api.
   - Versioned under /v1. Read-only: every non-GET method returns 405. No endpoint imports files or accepts uploads.
   - It reads only:
     - approved/published report versions, through the existing publisher read path (read_report by version, pointer);
     - their scope/coverage summary;
     - a sanitized incident explorer view (verdict, comparison_status, affected business keys, coverage reasons, diff digest and slice WITHOUT raw payloads, prompts or tokens), in the style of the MP-004 capsule.
   - It never reads unpublished candidates, raw receipts or invoice lines.
   - The tenant always comes from auth, never from the path, query or body. Reuse the ingestion_api auth pattern (bearer token -> client -> tenant) through a read-only client scope.
   - Anonymous access is allowed ONLY for tenants explicitly flagged public_demo (SYNTHETIC origin only, seeded by the runner). Anonymous requests for any other tenant return 404.
   - Contract: write contracts/openapi/verification_api.v1.json and test that the app matches it.

F3 Demo UI (P6.1).
   - Server-rendered HTML from the same verification_api app, using Jinja2 only if it is already a locked dependency (it appears in uv.lock; confirm it is a direct or allowed dependency, otherwise use plain string templates).
   - No JS build toolchain and no new frontend dependency.
   - Pages: tenant report list; report version detail (with an immutable-version banner and a link to the previous version); incident explorer for a DIFFERENT/UNDETERMINED decision; and a coverage/limits page that states SYNTHETIC origin and the ADR-004 profile disclosure.
   - All dynamic text is HTML-escaped. Every response sends a CSP header.
   - UX tests (pytest + TestClient): pages render; links resolve; escaping holds against a malicious-looking SYNTHETIC string; no write forms exist; the read-only banner and origin labels are present; error pages leak no internal details.

F4 Read least privilege.
   - Migration 0011 creates the role meterproof_read, which has SELECT only on dedicated read views over published reports/pointers/decision summaries. It has no access to base receipt/outbox/invoice tables and no write grants.
   - verification_api connects ONLY as meterproof_read.

F5 Row-level security (P6.3).
   - Enable PostgreSQL RLS on the read views' underlying published-report tables for meterproof_read, keyed on a session tenant setting (set per request inside the transaction by verification_api from the auth-derived tenant).
   - Prove it with three tests:
     (a) a cross-tenant query returns zero rows at DB level, even when the app filter is deliberately bypassed in a test-only causal control;
     (b) a missing tenant setting returns zero rows (fail closed);
     (c) writer roles and existing ingestion/publication paths are unaffected, shown by the full P2–P5 regression staying green.
   - If RLS on those tables breaks a FROZEN behavior, put RLS on the read views/security-barrier views instead. If that is also impossible -> STOP.

F6 Security matrix (P6.3). Write docs/security/THREAT_MODEL.md (STRIDE per trust boundary: public read, private ingestion, CDC/stream lab, operator) and docs/security/SECURITY_MATRIX.md (threat -> control -> test -> evidence). Execute each item below with a negative control:
   - auth/T12 regression, extended to verification_api (own/foreign/spoof/missing/invalid/anonymous-public vs anonymous-private);
   - RLS (F5);
   - malicious events: oversized body, deeply nested JSON, wrong types, a duplicate idempotency key with a different payload, unicode/control characters;
   - malicious CSV through invoice_imports: formula-injection cells (=, +, -, @), wrong encoding/BOM, oversized file, too many rows, missing or extra columns, and path-like names. Each must be rejected or neutralized, with no partial write;
   - replay/evidence access: verification_api cannot reach sealed bundles, raw manifests or unpublished candidates;
   - rate and size limits: add configurable per-client request rate limits and body-size limits (in-process; no new infra dependency) to ingestion_api and verification_api, and test 413/429 plus recovery;
   - backup/restore: pg_dump the project DB with published reports, restore into a fresh volume, and prove published report bytes, pointers, version history and digests are identical; also prove the restored DB passes the publisher's read path;
   - WAL pressure: with the connector stopped, generate WAL and observe replication-slot retained bytes rising. Prove the F8 alert fires, and record behavior against max_slot_wal_keep_size (configured 1024MB; lower it ONLY for this drill, via the existing env var, in a disposable stack) plus the documented recovery/cleanup. No data loss claim beyond what is observed;
   - secrets: pinned Gitleaks history and tree plus the negative control;
   - dependencies: run a pinned pip-audit (or uv-compatible equivalent) against uv.lock, and pinned image digests with a pinned scanner if one is available locally. A public vulnerability-database read is allowed (no credentials, USD 0); if offline, record NOT_RUN with the reason;
   - end-user key collection prohibited: prove that no endpoint accepts, stores or logs provider management keys (field-name scan, plus a test posting a key-like value is rejected or ignored and not persisted or logged), per PROVIDER_KEY_POLICY.

F7 Trace and metrics (P6.2).
   - Propagate one correlation identity per receipt along receipt -> outbox -> Kafka message (headers or existing key fields) -> Flink candidate -> JDBC sink receipt -> P5 decision -> report version. Reuse existing identities (source_receipt_id, transport identity, execution/run ids, report_version_id) instead of inventing a parallel ID where possible.
   - Provide a trace query tool (tools/meterproof/p6_trace.py) that, given a report version, lists the full lineage with hashes.
   - Metrics, Prometheus text format: ingestion request counts and latencies; outbox backlog; Debezium/Kafka consumer lag and offsets (via existing admin APIs or JMX-free polling); Flink checkpoint count, duration and last-success age (Flink REST); DLQ/dead-letter counts; sink retries; report version conflicts; replication slot retained WAL.
   - Expose them through a small exporter (tools/meterproof/p6_exporter.py or a service metrics endpoint). Use prometheus_client only if it can be added as a pinned permissive dependency; otherwise emit the text exposition directly.
   - Structured JSON logs carry ids/hashes and never secrets, prompts or invoice lines (test it).

F8 Dashboard and alerts (P6.2).
   - Add an "obs" compose profile: Prometheus and Grafana images pinned by FULL digest, recorded in TOOLCHAIN_PINS.md and ADR-007. Pulling these two public images is allowed.
   - Provision the Grafana dashboard JSON and Prometheus alert rules from infra/observability/: slot WAL retained, consumer lag, checkpoint age, DLQ>0, report conflicts, API 5xx and 429 rate.
   - Run each alert once to firing and once to resolved, during the drills (WAL pressure, connector stop, induced DLQ), and record the evidence.
   - The obs profile is optional; core profiles must not depend on it.

F9 Measurements (P6.2).
   - Run a reproducible SYNTHETIC load script (tools/meterproof/p6_load.py) with a fixed seed, request counts, rate and duration. It must not touch any external endpoint.
   - Record:
     - end-to-end receipt->candidate latency and ingestion latency, with p50/p95 only when n >= 20 (otherwise NOT_MEASURED with the reason);
     - consumer lag over time;
     - checkpoint durations;
     - recovery time after a T03-style TaskManager kill (at least 3 trials, each with start/stop timestamps and the definition of "recovered");
     - API p50/p95 for verification_api.
   - Every metric is labelled with: SYNTHETIC; denominator/source; hardware (CPU model, cores, RAM, Docker allocation); OS; image digests; time interval; sample count.
   - No uptime/availability claim of any kind. No comparison with external systems.

F10 Runbooks (P6.2/P6.4). Write docs/ops/runbooks/ covering:
   - WAL slot pressure;
   - connector failure/restart;
   - Flink checkpoint failure and recovery;
   - DLQ triage;
   - report version conflict;
   - backup/restore;
   - credential rotation (local);
   - teardown.
   Each runbook gives commands that were actually executed during this wave, with the log path.

F11 Budget-safe release (P6.4).
   - Public deployment is NOT approved in this wave. Deliver the local-demo equivalent:
     - a pinned compose "demo" composition: SQL/dbt reference + verification_api + published SYNTHETIC reports; optional obs;
     - the full CDC/Flink lab as a separate on-demand profile, per ADR-004.
   - Test on the local demo:
     - health/readiness endpoints;
     - rollback from release N to N-1 (two tagged local image builds or two code SHAs of verification_api, with published data unchanged);
     - a cost cap of USD 0 (prove no cloud/provider egress: the egress allowlist is loopback/compose network only, or record how it was checked);
     - teardown leaves zero project containers and volumes.
   - Write docs/ops/OPERATIONS_MANUAL.md and docs/gates/G6/P6.4_receipt.md as a "local-demo deployment receipt".
   - Public claims (README/UI text) must say "local demo; no public deployment; Flink lab on demand", and a claims test must enforce it.
   - Any public deployment requires a separate owner approval with an exact cost cap -> out of scope here.

F12 Receipts and packet.
   - Write P6.1..P6.4 receipts in docs/gates/G6/, using the WAVE-07B R9 provenance fields (command, SHA, input/expected/observed, negative control, tier, limitations; NOT_APPLICABLE with the reason).
   - Write an unsigned G6_GATE_RECEIPT.md (PENDING_OWNER_SIGNOFF), with a crosswalk of every P6 card item and release item. Release boxes and the owner block stay unchecked or blank.

F13 Independence and claims.
   - The read API never computes billing facts. It only presents published, already-verified outputs.
   - Atlas is not built here. The read API is the interface Atlas will later consume.
   - Claims audit with its negative control: no production-ready, uptime, exactly-once, completeness, accuracy or savings claim.

F14 Checkpoints (as WAVE-07B R7).
   - Write a checkpoint after each subphase, drill, measurement group and regression group, and before the session's last 15 minutes.
   - Each checkpoint records SHA, hashes, commands/exits/logs, active runner PID, resource ownership, remaining assertions and an exact RESUME_POINT.
   - Store checkpoints under wave08\ and in the report.
   - Completed evidence is not rerun just because the session changed.
   - Evidence binding follows WAVE-07A D13 / WAVE-07B R6.

REV 2 (co-advisor critique WAVE-08_ORDER_CRITIQUE.md folded in; G1-G19 are binding and take precedence over any
conflicting text above; each Gn quotes the critique's exact replacement/addition for the named clause)

G1 (MUST-FIX) F2/F4 cannot directly reuse read_report with views-only privileges.
   [Exact replacement for F2's read-path clause and corresponding FROZEN exception]
   Add a view-backed reader/list/current-pointer adapter in verification_api. Permit extraction of the existing read_report row-to-wire projection into a shared pure serializer in core/publication/publisher.py; preserve read_report's signature, query, output and publisher behavior. Test byte-equivalent v1 wire output between existing read_report and the view-backed adapter on the same versions. Resolve current reports through tenant/scope/period/origin, retain historical versions, and derive previous-version links from pointer movement history rather than an assumed column. No API grants on Core base tables.

G2 (MUST-FIX) Specify actual read-client isolation and anonymous tenant selection.
   [Exact replacement for F2's auth/anonymous clauses]
   Reuse bearer hashing/comparison with a separate verification registry and environment variable, containing read-client tokens only; ingestion must never consult that registry. Prove a read token cannot write through ingestion, and invalid credentials never downgrade to anonymous. Anonymous access binds to one runner-configured demo tenant, with an operator-controlled public_demo allowlist and SYNTHETIC-only row filtering; caller tenant parameters cannot change it. Private/unlisted resources return 404. Private reads derive tenant only from the authenticated registry. Include own, foreign, missing, invalid, registry-unavailable and anonymous controls with real PostgreSQL persistence checks. Do not change the frozen ingestion registry format.

G3 (MUST-FIX) Separate approved incident projections from report publication.
   [Exact replacement for F2's incident/coverage clause, with migration permission]
   Published report routes expose only report_versions admitted by Core. Incident routes expose separately operator-approved, tenant-scoped sanitized diagnostic projections, explicitly labelled unpublished/non-billing evidence; they never confer publication eligibility. Permit migration 0011/0012 to create meterproof_read_model metadata/projection tables for demo visibility, approved scope/coverage summaries and incident summaries. Only the private p6 runner populates them using column/key allowlists, bounded fields and origin checks; the API has no writes. Include provenance/diff digests and redacted dependency-relevant identifiers, never copy failure_slice.tables, full manifests, diagnostics, local paths or arbitrary coverage JSON. Test unapproved/private/foreign incident denial, canary leakage and unchanged report versions/pointers after diagnostic approval.

G4 (MUST-FIX) Replace the impossible RLS-on-views fallback with an executable ownership design.
   [Exact replacement for F4/F5]
   Use security-barrier, owner-context read views owned by a dedicated NOLOGIN, NOSUPERUSER, NOBYPASSRLS role that does not own the base tables and has only the necessary underlying SELECT grants. meterproof_read has SELECT only on named read views, no membership/SET ROLE path to the view owner/writers, no DDL, replication or bypass capability. Enable SELECT RLS for the effective view-owner role on report_versions, report_pointers, pointer_movements and every new read-model table; include verification_decisions/coverage_evidence if any view actually joins them. Record the complete dependency/grant/policy map; no source/outbox/invoice/manifest/candidate access is granted to the API. Do not FORCE RLS onto existing owners or alter admission/CAS triggers; inventory actual writer identities and preserve their access with narrowly named policies where needed, never PUBLIC permissive policies. Set tenant with parameterized transaction-local set_config; absent/empty tenant returns no rows. Test pooled tenant A -> B -> unset, own/foreign/version/list/history/incident reads, base-table/SET ROLE/write denial and real writer regressions. A second disposable control disables the RLS policy protection and must expose the planted foreign row; bypassing the application filter alone only proves defense in depth. A user-settable tenant setting protects against missing app predicates, not stolen DB credentials/arbitrary SQL; state that limit.

G5 (MUST-FIX) Make 0011 cluster-safe and verify migration compatibility explicitly.
   [Exact addition to migration acceptance]
   0011 follows 0010 and must work on both a fresh DB and a populated 0010 DB, repeatedly across distinct DBs in one cluster. Create roles only if absent; validate existing role attributes and ownership before reuse, refusing unsafe/unowned collisions instead of silently taking over. Provision ephemeral LOGIN credentials outside migration text/logs, only in the owned lab cluster. Downgrade removes database-local views/policies/dependencies in order without dropping a role used by another DB; leave retained role lifecycle explicit. Keep projection tables in their separate schema so the Core table inventory stays intact. Execute fresh upgrade/downgrade/upgrade, populated upgrade with unchanged historical hashes, failed-upgrade rollback, multi-DB role reuse and the existing CI migration smoke. Preserve 0001-0010 byte-for-byte and existing assertions.

G6 (MUST-FIX) F6 targets CSV validation at the wrong boundary.
   [Exact replacement for the CSV item and hardening exception]
   Add a private guarded local-CSV import entry point under services/ingestion_api that bounds file bytes, decoded rows/cells and permitted resolved input/output roots before calling the frozen adapter and atomic persistence. Add rejection-only checks; preserve accepted evidence bytes, hashes, IDs and amounts, never neutralize by rewriting source facts. Test formulas in textual cells, including leading control/whitespace variants, plus BOM/encoding/header/row/size/path traversal and an otherwise valid row followed by an invalid row; assert zero new imports/receipts/outbox rows on failure. Valid Unicode and ordinary filenames must have positive controls. If adapter changes are indispensable, explicitly authorize rejection-only edits to core/evidence/adapters/invoice_csv.py with unchanged healthy-fixture results; no new public upload route. Exercise JSON size/depth limits before unbounded parsing, including streamed bodies without Content-Length. Configure limits high enough for the existing regression population.

G7 (MUST-FIX) Bound WAL generation independently of max_slot_wal_keep_size.
   [Exact replacement for F6's WAL item]
   Run only in a separately owned disposable namespace/volume/connector/slot, serially with heavy jobs stopped. Preflight Docker-disk free space; cap generated WAL at 128 MiB and elapsed injection at 120 seconds, check each <=1 MiB batch and stop immediately below a 2 GiB free-space reserve or on an unrelated-resource change. Use a temporary 32MB slot limit and an alert threshold below it; record pg_settings, retained bytes, restart/flush LSN, wal_status and disk before/during/after. max_slot_wal_keep_size is checkpoint-dependent retention policy, not a hard disk cap. Show healthy -> connector paused -> rising retention/alert -> resumed catch-up/resolution; if slot invalidation is tested, force/check checkpoint effects within those bounds and prove normal resume refusal plus explicit new snapshot/cut recovery. Negative control: with the consumer healthy, the bounded workload does not produce sustained alert pressure; disabling the alert expression must fail the expected-firing assertion. Never drop/reset accepted ledgers or silently reuse a lost-slot cut. Finally clean only the owned drill resources; timeout/inadequate headroom is BLOCKED, not PASS.

G8 (MUST-FIX) A DB dump alone does not prove restored security or full replay recovery.
   [Exact replacement for F6's backup/restore item]
   Seed at least two published versions plus pointer movement history and an approved diagnostic, dump a transaction-consistent DB, then restore into a distinct fresh PostgreSQL cluster/volume using the pinned version. Recreate documented roles safely and restore/verify ownership, grants, RLS, triggers and sequences; compare canonical read_report bytes for every version, full pointer/history rows, source/candidate digests and Alembic state. Read through verification_api as its actual limited login and rerun own/foreign/unset-tenant/write-denial controls. Negative control: corrupt a copied backup or omit a required object/ACL and prove the restore verifier fails for that defect, then restore the valid copy. Claim only logical DB/report recovery; sealed bundles, checkpoints, Kafka/Connect offsets and the path-bound external ledger require separate recovery receipts before claiming whole-system replay recovery. Keep the source stack/evidence intact throughout.

G9 (MUST-FIX) F7 needs a lineage join graph and honest metric definitions, not a new universal ID.
   [Exact replacement for F7's trace/metric source clauses]
   Implement operator-only p6_trace as joins report version -> Core run/manifest -> bound P5 proof/stream execution -> descriptor/checkpoint/sink -> tenant/source_kind/source_event_id/source_receipt_id/hash -> audit transport coordinates and Debezium LSN/tx metadata. Preserve many-to-many/revision/redelivery relationships; snapshot records without a per-event commit LSN say unavailable, never invent one. Public API receives only approved sanitized projections, no operator artifact mounts/credentials. Freeze Java/SMTs/envelopes unchanged. Poll PostgreSQL counts/slot views, Connect status/offset REST, Kafka broker/group admin commands and Flink REST/metrics at bounded intervals/timeouts; no new broker/JMX/OTel collector is necessary. Define connector LSN lag separately from Kafka group lag; missing group/job/source data is unavailable, never zero. Expose sink recovery/redelivery counts separately; internal JDBC retry count is NOT_APPLICABLE because this sink has no retry loop, not a measured zero. Use a separate least-privilege operator metrics identity/views, not meterproof_read or a public endpoint; never expose payloads or high-cardinality receipt IDs as metric labels.

G10 (MUST-FIX) F8 cannot resolve append-only DLQ/conflict counters by waiting.
   [Exact replacement for F8's alert acceptance]
   Map every alert to a concrete live signal, injector, healthy baseline, firing threshold/hold period and recovery action. Cover slot WAL, Kafka lag, checkpoint age, new DLQ arrivals, actual StalePublication conflicts, API 5xx and 429 separately. Use increase/rate over bounded windows for append-only incident counters, not cumulative_total > 0; never delete audit rows to resolve an alert. Count stale publication exceptions in the runner/service wrapper without changing publisher behavior. Verify the real Prometheus rule enters firing and resolved states while scrapes remain healthy; exporter/job disappearance must be reported separately, not mistaken for recovery. For each rule, a disabled/wrong expression control must fail the expected-firing assertion, then the restored rule passes. Unit/promtool evaluation supplements live evidence and does not replace it. Phase 2 records obs-dependent controls PENDING; its P6.3 receipt becomes evidence-complete only after Phase 3 executes them.

G11 (MUST-FIX) Make F11 rollback and USD 0 evidence executable.
   [Exact replacement for F11's acceptance bullets]
   Deliver the local-demo equivalent; public deployment stays unapproved and is not a missing P6.4 artifact. Run the SQL/dbt reference to produce admitted SYNTHETIC versions, then serve immutable reports with the lab stopped and disclose the actual topology. Build two distinct local verification_api images from recorded source/image hashes with an observable safe version marker; start N, switch to N-1, prove its health/readiness, historical/current reads and unchanged DB bytes/pointers/history. This proves application rollback only; if report-pointer rollback is claimed, separately exercise existing rollback_report with authorized operator credentials and stale-fence refusal, never through the read API. Enforce runtime egress isolation using a demo network/overlay or equivalent tested firewall; positive control reaches the permitted DB, negative control to a locally controlled endpoint outside the allowlist is blocked. Inspect effective networks, mounts and credentials; no provider/cloud credentials are mounted. Separate explicitly authorized build/pull/advisory-download egress from the isolated demo interval. Record no cloud/provider resources/calls and USD 0 external spend, excluding local electricity/hardware; inspection alone is not network-enforcement proof. Teardown only recorded owned containers/volumes and verify ownership labels are absent.

G12 (MUST-FIX) Expand ALLOWED WRITES for the chosen design and protect historical artifacts during regressions.
   [Exact addition to ALLOWED WRITES/FROZEN exceptions]
   Also allow core/publication/publisher.py only for finding 1's pure serializer extraction; infra/compose/compose.p6-demo.yaml and compose.p6-drill.yaml; new p6 API/demo Dockerfiles and docker build context exclusions under infra/; the new read-model schema in 0011/0012; README.md for scoped topology disclosure; and tests/integration/conftest.py for P6 fixtures/artifact-root routing only. Permit additive demo membership for postgres and new SQL/dbt runner/verification/exporter services plus owned networks/volumes/healthchecks/resource limits; preserve all existing service pins and non-demo behavior. Use tests/unit/test_p6_* and explicitly collected offline tests/security selectors; live security tests remain opt-in. Before any P2-P5 regression, redirect every writable artifact/checkpoint/output to wave08 and assert historical files/ledger hashes remain unchanged. P6 wrappers must pass explicit roots, DSNs, JAR and resource ownership; do not invoke destructive bootstrap helpers against populated demo/restore stacks. Any unavoidable helper change needs a named rejection/routing-only amendment, never relaxed proof/admission rules.

G13 (MUST-FIX) First-entry START STATE is not a valid resume preflight.
   [Exact replacement for START STATE/F14's resume rule]
   Apply initial START STATE only once before Phase 0. On resume require the recorded wave branch/SHA plus explained in-scope changes; reverify live Git state, prior runner PID/command/start time/logs, owned containers/volumes/slots/ledger paths, cost cap and artifact bindings before continuing the exact RESUME_POINT. Never reset to main, recreate resources or duplicate a running command to satisfy initial entry checks. Checkpoint after each atomic drill/regression and before the final 15 minutes; launch no indivisible command without time to monitor or preserve its runner identity. Reuse completed evidence only when its assertion dependencies/environment remain compatible, preserving original tested SHA; rerun affected assertions after changes. PENDING/BLOCKED drills cannot be converted to completed evidence merely to advance a checkpoint.

G14 (SHOULD) Decide dependencies now; lock presence is not a direct API dependency.
   [Exact replacement for F3/F7's dependency choices]
   Default to escaped plain HTML and a tested minimal Prometheus text formatter, requiring no dependency edits. If Jinja2 is selected, explicitly allow pyproject.toml/uv.lock to promote the already-locked Jinja2==3.1.6 into the api group with autoescape enabled; verify the API works in an api+db environment without dbt. prometheus_client is not already available: adding it requires a named pinned permissive dependency amendment and corresponding lock permission, not reliance on the current allowlist.

G15 (SHOULD) Vulnerability advisory access can be authorized; it need not be forced offline.
   [Exact replacement for F6's dependency-scan item]
   Owner dispatch authorizes only credential-free advisory reads and the named pinned scanner acquisition, USD 0; list intended advisory endpoints, query metadata and timeouts in the receipt. Export exact locked package versions locally with hashes; disable package installation/dependency resolution during audit. Offline mode uses a hashed, timestamped advisory snapshot with freshness limits. Validate the scanner with a disposable known-vulnerable package/image fixture against the same database; a tool/import/network failure is NOT_RUN/BLOCKED, never a clean scan. Record affected versions/findings/dispositions and image-scanner coverage separately. Missing required scans remain open P6.3 acceptance items, not silently waived. Runtime demo egress isolation is tested in a separate interval.

G16 (SHOULD) The two obs image pulls are authorized in principle, but deployment needs bounds.
   [Exact addition to F8]
   Record Prometheus/Grafana version, license, full digest, acquisition command and local image identity; pull only those approved public images, without credentials. Set explicit memory/CPU and retention/disk limits, disable unused external reporting/plugins, bind ports to 127.0.0.1 and use ephemeral local Grafana credentials. Prove db/cdc/stream/full config and core tests work with obs absent; scrape only operator endpoints. Budget the measured concurrent footprint with unrelated workloads retained; stop optional/heavy services serially or mark capacity BLOCKED, never raise Docker allocation or remove unrelated resources.

G17 (SHOULD) Preserve F9's statistical guard while defining actual populations and clocks.
   [Exact replacement for F9's measurement definitions]
   Keep p50/p95 only for n>=20 per defined population, with estimator, member IDs, successful/error counts and censored/time-out samples separately reported; otherwise report raw values/range and NOT_MEASURED percentiles. Receipt->candidate starts at observed durable ingestion commit/ACK and stops at persisted finalized same-cut candidate, with polling resolution/clock basis disclosed; never subtract fixture occurred_at timestamps to claim ingestion latency. Recovery starts immediately before the deterministic post-commit/pre-covering-checkpoint TaskManager kill and ends only after completed covering checkpoint, matching persisted sink digest and validated same-cut output; exclude setup from recovery and report it separately. Run >=3 independent recovery trials, retain causal T03 controls and raw values, no recovery p95 at n=3. Preserve SYNTHETIC/source/denominator/hardware/OS/Docker allocation/image/time/sample labels and no uptime claim.

G18 (SHOULD) Split dispatches at a reviewable boundary; no two-hour completion promise is supported.
   [Exact replacement for the phase dispatch block]
   Dispatch WAVE-08A for P6.1 plus non-observability P6.3 controls, ending READY_FOR_REVIEW with obs-dependent security items explicitly pending. After advisor review dispatch WAVE-08B for P6.2, remaining P6.3 live alerts/WAL controls, P6.4 and unsigned G6 integration packet, from the reviewed checkpoint on the same P6 branch. This costs one review handoff and reduces schema/auth/security rework before measurements; retain every P6 requirement. Each dispatch may span two-hour sessions using F14. If one dispatch is retained, preserve the same reviewable checkpoint boundary and evidence-incomplete stop rule; do not infer total runtime from the executor model.

G19 (NICE) Make the otherwise sound claims limits explicit in the G6 invariant crosswalk.
   [Exact addition to F12/F13]
   Crosswalk INV-01..INV-12 to unchanged contracts or executed affected regressions: retain distinct attempts/spend/units/Decimal semantics, unknown timeout and coverage states, same-cut independence, immutable CAS history, tenant/key isolation and absent Lite/Atlas writers. Display VERIFIED only with its sealed scope/origin and actual comparison provenance; do not rewrite the frozen report note or imply every historical version had three-way/continuous Flink verification. Claims tests distinguish prohibited affirmative global claims from legitimate scoped verdict fields and explicit limitations, with an injected affirmative claim detected as the negative control. No production-ready, uptime, savings or global completeness/accuracy upgrade follows from G6.

TEST-FIRST RULE
- One failing-before (or causal mutation) control per distinct externally observable invariant: read-only 405; anonymous private 404; RLS cross-tenant/missing setting; 413/429; CSV formula/encoding rejection; key-like field rejection; alert firing; rollback.
- Record each in the receipt with its command, exit code and assertion.

DISPATCH SPLIT (G18): THIS DISPATCH IS WAVE-08A = PHASE 0 + PHASE 1 (P6.1) + PHASE 2 (P6.3 controls that do not need the
obs profile). End WAVE-08A with Result READY_FOR_REVIEW, listing every obs-dependent P6.3 item as PENDING. PHASE 3
(P6.2), the remaining P6.3 live alert/WAL controls, PHASE 4 (P6.4) and the unsigned G6 packet are WAVE-08B, dispatched
separately after the advisor review, on the same branch, from the reviewed checkpoint. For WAVE-08A, commit message
"docs(p6): WAVE-08A evidence" closes Phase 2 (records, offline/static/security checks for what was built, teardown).

PHASE 0 — Start
[ ] Session start (OWNED), START STATE, ENVIRONMENT. Create the branch.
[ ] Commit this order unchanged: "docs(advisor): WAVE-08 P6 order".
[ ] Records: P6.md and milestones.json -> IN_PROGRESS; PROJECT_STATUS; DEC entry summarizing F1–F14. CHECKPOINT.

PHASE 1 — P6.1 read API + UI + least privilege (rounds 0/3): F2, F3, F4, contract; ADR-007. Commit "feat(p6.1): versioned read-only verification API and demo UI". Receipt. CHECKPOINT.
PHASE 2 — P6.3 security (rounds 0/3): F5, F6 (threat model, matrix, all drills except those that need the obs profile, which are completed in Phase 3). Commit(s) "feat(p6.3): ...". Receipt. CHECKPOINT.
PHASE 3 — P6.2 observability (rounds 0/3): F7, F8, F9, F10, plus the alert-firing drills. Commit(s) "feat(p6.2): ...". Receipt. CHECKPOINT.
PHASE 4 — P6.4 release and close:
[ ] Run F11.
[ ] Run the full checks and record command, exit code and log for each:
    - offline contracts/unit;
    - full integration (P2–P6, METERPROOF_SQL_DSN set);
    - P2 E2E + MP-004 E2E smoke;
    - Docker Maven unit;
    - CI-equivalent ruff/format/mypy;
    - overlay/ADR/strict hygiene;
    - Gitleaks + negative control;
    - dependency scan;
    - claims audit + negative control.
[ ] Write the unsigned G6 packet (F12).
[ ] Update P6.md, PROJECT_STATUS, the _agent_ops records and the repo map.
[ ] Project-only teardown.
[ ] Commit "docs(p6): WAVE-08 evidence and unsigned G6 packet".
[ ] STOP with Result READY_FOR_REVIEW.

STOP IF
- START STATE differs.
- A FROZEN change or a write outside ALLOWED WRITES would be needed.
- A phase exhausts its rounds.
- A hard bug survives two evidence-based attempts (record a RESUME_POINT).
- RLS cannot be added without breaking frozen behavior (F5).
- A new dependency is not permissive or cannot be pinned.
- Any step needs cloud, provider, paid service, push, merge, public deployment, or a new branch/worktree.
- The stack plus the obs profile cannot fit the Docker allocation.
- You see another session's edits in this checkout.
FIXTURE-ALIGNMENT RULE: as in WAVE-07A.

GIT AND COST
- Local commits on p6/wave-08-p6 only.
- Explicit paths only (never `git add .`).
- Refresh the repo map with --stage before code commits.
- NO push. NO merge. USD 0.

FINISH
- EXECUTION REPORT in the format of docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md.
- Write it to D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-08A_EXECUTION_REPORT.md (WAVE-08B uses WAVE-08B_EXECUTION_REPORT.md), refreshed after each checkpoint with an exact RESUME_POINT.
- Last line: "Result: READY_FOR_REVIEW" or "Result: STOPPED".
```
