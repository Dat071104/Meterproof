# WAVE-05 — Amendment 01 (co-advisor findings folded in)

Advisor, 2026-12-02. Source: read-only co-advisor critique by GPT-6.1 Sol xhigh
(`D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-05_ORDER_COADVISOR.md`, findings 1–15), every point re-checked
by the advisor against the cited lines. The first run was stopped by the owner after Phase 0 (`18c0d53`, `be7189c`);
no P3 source change exists. This amendment wins over `WAVE-05_P3.1-P3.4_CODEX.md` where they differ. Round budgets are
unchanged (all phases 0/3).

```text
@start-here Execute METERPROOF WAVE-05 from Phase 1, with Amendment 01.

Read the fenced order in docs/ops/prompts/WAVE-05_P3.1-P3.4_CODEX.md, then this amendment (it wins). Read the co-advisor
report D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-05_ORDER_COADVISOR.md for rationale and line evidence.

START STATE (replaces the order's; anything else -> STOP)
- Branch p3/wave-05-p3.1-p3.4, HEAD be7189c (Phase 0 done: order 18c0d53, records be7189c).
- Uncommitted: exactly this amendment file (plus ignored _agent_ops CURRENT_TASK/SESSION_BRIEF).
- No meterproof containers/volumes; Docker reachable.
PHASE 0' : session start (OWNED), START STATE, ENVIRONMENT; commit this amendment unchanged:
  "docs(advisor): WAVE-05 amendment 01". Then Phases 1-5 with the changes below.

FROZEN changes
- independent_oracle/** may change for D9 AND to independently implement D2' and D3' (cross-period attribution,
  revision selection) from raw history + binding metadata + the pinned cut, with hand-worked fixtures. Never feed it
  production-preselected rows; never import production code; stdlib-only; import guard must pass.
- pipelines/sql_spike/** stays unchanged as the legacy G1 baseline; record its narrower semantics.
- Migrations: P3.1 -> revision 0005, P3.2 -> 0006, P3.4 -> 0007. Never edit a revision after its checkpoint. Verify
  upgrade from a populated 0004 DB at each boundary, plus fresh 0001->head, downgrade and re-upgrade.

D2' (replaces D2 attribution wording)
- provider_event_time = provider created_at (UTC; missing -> reject). It is evidence time only.
- Period-effective time of LINKED provider evidence = occurred_at of the attempt's anchor APP receipt: the earliest
  APP receipt carrying that provider_attempt_id that is admitted under the SAME cut. Never use
  provider_attempts.created_at. No admitted anchor -> unresolved (UNDETERMINED), not zero.
- Periods use the registry start/end/time_zone (half-open). UNLINKED provider evidence -> unattributed UNDETERMINED item
  in the period of provider_event_time (DEC-0013).
- Tests: intent/outcome across midnight; anchor learned only after the cut; exact boundaries; unlinked->linked
  correction moves the provisional December amount to November in NEW manifests while both old reports stay intact.

D3' (replaces the D3 mechanics; intent unchanged)
- A new migration may replace the live single-observation guards (0004 partial unique index, the API 409, the worker's
  DEAD-on-unique branch, provider_observations' one-per-generation index) without editing 0001-0004. Existing
  observations become revision 1. API, worker, freezer and dbt change together.
- Identity: same source_event_id + same canonical payload = redelivery (idempotent); same source_event_id + different
  payload = 409 (unchanged). A genuine correction has NEW observation/event/receipt IDs. Never dedupe corrections by
  generation or content hash. Test: A, correction B, redelivered A (B stays current), new C equal in facts to A.
- Revision numbers are allocated under the existing binding+generation advisory lock, unique and increasing; ordering
  key (first_observed_at, revision_number). Reject a revision whose first_observed_at is earlier than the current
  latest for that key (no backdating). One tenant/attempt owner per binding+generation across ALL revisions (raw-SQL
  bypass and competing-insert tests).
- Historical stability comes from sealing: the bundle pins the admitted revision IDs; replay uses only the sealed set.
  The live as-known-at view is documented as best-effort for not-yet-sealed cuts. Select the latest eligible revision
  BEFORE period/outcome filtering, then compute spend (replace MAX/BOOL_OR in fct_provider_spend). Tests: equal
  timestamps, lower-cost correction, BILLED->NOT_BILLED, unlinked->linked; old sealed cuts byte-identical.

D5' (replaces the "frozen manifest" wording)
- The bundle carries the P2 sidecar `meterproof.p2.source-manifest.v1` as its own typed member, defined inside
  sealed_manifest_bundle.v1. Nothing claims to validate as replay_manifest.v1 (unchanged). Stream fields stay null and
  stream comparisons are NOT_RUN/NOT_COMPARABLE; never fabricate a Flink SHA.
- Export receipts, outbox payloads, revisions, bindings, policy rows, registry period, cut, exclusions and dbt vars
  from ONE repeatable-read snapshot. bundle_digest = sha256 of the canonical descriptor (sorted unique relative paths,
  sizes, sha256) excluding its own digest field. Reject traversal, symlinks, unlisted or missing files. Write into a
  temp dir, verify, then atomically rename to the final no-overwrite path; incomplete bundles are unreplayable.
  Re-verify the bytes actually loaded at replay.

D6' (replaces the replay_runs exception)
- New runs insert as PENDING only; allowed transitions PENDING->RUNNING (sets started_at) and RUNNING->COMPLETED|
  FAILED (sets completed_at); identity/manifest columns immutable; terminal rows frozen; no deletes. Retry = new run_id
  on the same manifest. Add BEFORE TRUNCATE statement triggers (reuse reject_append_only_mutation) on all protected
  tables including revisions. Update the P2 E2E harness to walk the lifecycle instead of inserting COMPLETED.

D7' (replaces D7 isolation/policy wording)
- Namespace = bundle-digest prefix + unique execution id for input and output schemas, separate dbt target/log dirs.
  Parameterize every dbt source schema (var, default `meterproof` for legacy runs). The replay role may read only its
  input namespace and write only its output namespace (show a denied live-table read). Verify sql_git_sha, lock hash
  and sealed vars before running; refuse mismatches.
- T10 batch: five executions of the byte-identical bundle, plus one concurrent pair and one run after a live-table
  mutation; all digests equal.
- Policy v2: a NEW sealed bundle with the same source population naming the parent bundle; expect only the
  hand-computed pricing-dependent fields (incl. invoice_delta) to change. The comparator returns NOT_COMPARABLE across
  different policies; the row diff is a separately labelled analytical tool. T06 mutates the SQL implementation under
  the same declared policy.

D8' (replaces D8 mechanics)
- report_pointers key = (tenant_id, scope, billing_period_id, origin). Initialize with a conflict-safe insert at
  pointer_version 0, null target. The publisher captures the fence (pointer_version) BEFORE candidate admission and
  never refreshes it. One transaction: insert report_version, then
  UPDATE ... SET current_report_version_id=:new, pointer_version=pointer_version+1 WHERE <all four key columns> AND
  pointer_version=:expected RETURNING; exactly one row or roll back everything (STALE_PUBLICATION). READ COMMITTED.
- A guarded write (composite FKs or trigger) ensures the target report has the same tenant/scope/period/origin and that
  replay-run manifest = decision manifest = report manifest, run COMPLETED, candidate digest and policy match. Report
  money comes from the immutable candidate, never from caller input.
- Rollback: CAS to an existing same-key historical version; counter increments; append a pointer-movement audit row;
  old fences are rejected afterwards.
- Coverage gate: a fail-closed evaluator over the sealed declared scope (source counts/identities, unresolved
  attribution, missing segments, exclusions, correction policy) persisting typed evidence bound to the manifest
  (DB table or additive sidecar; wire coverage_summary stays a string). Missing evidence = deny. Decisions never read
  expected-fixture labels. P3 publication evidence is SQL vs independent oracle only; SQL/Flink comparability is P4.
- Fault tests: T05 real gate publish v1 -> later correction -> replay two cuts -> publish v2 -> v1 bytes unchanged.
  T06 real dbt pricing mutant on sealed inputs, oracle failure slice, real publisher refuses, no pointer/version leak.
  T09 two READ COMMITTED connections capture one fence; hold one CAS uncommitted while the other blocks; test winner
  commit and winner abort; race initial publication; independent scopes; publish->rollback->old-fence rejected.
  T10 as D7'. Keep artifacts: manifests, code SHAs, expected/observed rows, DB effects, logs.

OUT OF SCOPE (avoid over-engineering): SERIALIZABLE isolation, global publisher locks, a general bitemporal framework,
object-store services, new hashing dependencies.

ADDENDA (co-advisor second look, adopted by the advisor; they win over the sections above)
- START STATE note: run 1's uncommitted test edits were saved by the advisor to
  D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-05_run1_wip_tests.patch and the files restored; the tree holds
  only this amendment. You may read that patch for ideas; it was written under the superseded D2/D3.
- D2' anchor order = (occurred_at UTC, first_observed_at UTC, source_receipt_id) ascending, among APP receipts for the
  same tenant/origin/attempt admitted in the pinned cut. Pin the anchor receipt ID and an attribution-policy version
  outside source_receipt.v1; SQL and oracle select it independently. Unlinked provisional results stay historical
  candidates/decisions, never published reports (published_read_report.v1 is VERIFIED-only). T05 uses an initially
  VERIFIED fixture.
- D3' Persist each revision link with its schema-valid receipt and outbox event in one transaction; normalization
  retries never allocate another revision. For P3.1 historical queries pin receipt/revision membership in a
  repeatable-read cut descriptor; P3.2 packages that same cut. Only replay against a pinned descriptor carries the
  historical-stability claim; live timestamp-only queries are diagnostic. Caller first_observed_at is not proof of
  admission: keep a server-owned admission marker (outside v1), preserve imported provenance; test equal timestamps,
  backdated new generations/APP anchors and commit-after-cut.
- D6' PENDING insert requires started_at = completed_at = NULL; PENDING->RUNNING sets started_at once, completed_at
  stays NULL; RUNNING->terminal preserves started_at and sets completed_at once (>= started_at). Reject other edits;
  test direct SQL bypass.
- D8' Bind the pointer fence to the execution BEFORE candidate computation starts; never attach a fresh fence to a
  computed candidate. Test: an older computation finishing after a newer publication loses.
- T06: keep code/lock/var mismatch rejection as a separate integrity control. Use an explicitly sealed test-only
  mutant selector (or pinned mutant artifact) with the same source population and declared policy; never bypass
  integrity checks; run dbt, compare with the unchanged oracle, keep the DIFFERENT slice, prove the publisher denies
  atomically.
- Migrations: prove downgrade/re-upgrade on a populated predecessor-compatible fixture; once revision-only data
  exists, a downgrade that would lose it is rejected before any data change (rows unchanged). Never bypass the
  predecessor uniqueness by deleting evidence.
- T10 trim: the concurrent pair may be two of the five isolated executions (keep all five digests) plus the
  post-live-mutation run.
```
