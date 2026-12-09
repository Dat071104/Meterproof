# WAVE-09A1 FIX1 Amendment 2 — M7 identity binding, M1 route compositions, bounded r7 feasibility

Advisor, 2026-12-09 (Rev 2: folds the co-advisor critique
`<EVIDENCE_ROOT>/reports/WAVE-09A1_FIX1_AMENDMENT_2_CRITIQUE.md`, MUST-1..7 and SHOULD-1, all accepted; their
replacement texts are adopted below, lightly edited for step numbering). Binding addition to
docs/ops/prompts/WAVE-09A1_FIX1.md and WAVE-09A1_FIX1_AMENDMENT_1.md; everything there and in WAVE-09_P7.md
(Rev 2, H1–H19) still applies unless replaced here. This amendment replaces Amendment 1's "If r6 is not a success:
... No r7" with the bounded r7 round in E4.

Context: Luna max stopped correctly at L8 probe-r6 (execution report, "FIX1 continuation (Luna max)", Checkpoint 1.6).
SV01 ran twice: dbt exit 0, SQL EQUAL, Flink candidate, publication-attempt.json PUBLISHED, but the collector found no
Core decision row (candidate_payload null, NOT_MEASURED, attempt-log binding dropped). MNV02 never ran. C4 diff_count 0.
M1 (16/30 primary observations without a route) remains OPEN.

Verified causes (advisor + co-advisor, at 22374d4):
- p7_bench_collect.py:163-165 joins source_manifests on `m.run_id = d.run_id`; the frozen flow freezes the manifest
  under the run label (p5_mp004_support.py:261-269) and creates the publication/replay run as `execution_<hex>` bound
  by manifest SHA (publisher.py:24, :39-44). Offline fixtures used one id for both.
- Second defect: the runner records the publication run id as `sql_execution_id` (p7_bench_run.py:508-520, :565-575,
  :614-640, :672-681), although the SQL adapter produces a distinct `b0_*` id (r6 attempt-1 batch.json:5 vs :30;
  publication-attempt.json:10; case_bundle.v1.json:13).
- Mutant lookup takes the first name match in the older tests/mutation/mutants.json (p7_bench_run.py:320-325), whose
  Java parents (f7005ab4…) match no line-ending variant of the current frozen Java source; the P5 entries
  (tests/mutation/p5_mutants.json) do.

Advisor decisions:
- M1: implement the unchanged preregistered cohort through new p7 compositions of existing frozen APIs. Narrowing the
  cohort is an owner decision and is NOT authorized. A proved frozen-change or case-redefinition requirement is a STOP.
- H18 rounds: Part L has used its rounds (Hydrogen r1–r5, Luna r6). The advisor lifts the Part L round limit ONCE more
  for this amendment (one integrated round = E1–E4). The per-finding two-attempt rule is not lifted: this is M7's
  final authorized correction.

```text
E0 Start.
   - Verify branch p7/wave-09-p7 @ 22374d4, the uncommitted Part L WIP listed in Checkpoint 1.6, the r6 STOP
     _agent_ops records, the untracked advisor file docs/ops/prompts/WAVE-09A1_FIX1_AMENDMENT_2.md, no surviving
     p7_bench_run process, no meterproof containers/volumes. STOP if it differs.
   - Commit the amendment unchanged with the r6 STOP _agent_ops records: "docs(advisor): WAVE-09A1 FIX1 amendment 2".
   - Then commit the offline-verified Part L WIP as a pre-lock checkpoint (ruff check, ruff format --check, mypy and
     the Part L unit modules exit 0 first; repo-map --stage): "fix(p7.2): Part L offline corrections (pre-lock)".
     This is not the lock; L9 still makes the lock commit.
   - Record in the report how this dispatch fits the H18/FIX1 counters (rounds, per-finding attempts) before work.

E1 M7 identity binding (final authorized correction attempt; preserve prior-attempt accounting; another live M7
   failure -> STOP and advisor reassignment).
   - Failing-first controls that reproduce r6: manifest frozen under run_label; replay_runs, publication_executions,
     verification_decisions and candidate_payloads under "execution_<hex>"; same manifest_sha256; distinct b0_* SQL id
     and p44-run-* Flink id. The current code must fail them; the fix must pass them.
   - Keep the caller's exact publication run_id returned by begin_execution (do NOT pass the freeze label). Join
     source_manifests by tenant_id + manifest_sha256; require replay_runs.manifest_sha256, decision manifest/policy,
     publication execution scope/period/origin and candidate payload policy to agree with the cut.
   - Selection must retain exact tenant_id + requested publication run_id + scope and the full cut predicates.
     Require exactly one matching decision/candidate binding after these filters. Other executions of the same
     manifest are legitimate and are not ambiguity. If run_id is unavailable, return
     MISSING_PUBLICATION_RUN_BINDING; never discover a run by manifest or choose latest/first. Zero matches is
     NOT_MEASURED; multiple matches for the fully specified request is AMBIGUOUS_EXECUTION_BINDING (no fetchone()
     that hides multiplicity). Test two valid runs of one manifest with exact selection of each, plus an ambiguous
     and an incomplete request.
   - Preserve three distinct identities: manifest run_label, publication/replay run_id, and actual SQL execution_id
     from sql_res.meta / candidate.execution_id. Propagate the actual SQL id into sql_artifacts, bundle binding,
     publication-attempt log and collector expectations. Preserve the actual Flink execution_id separately. Never
     relabel a publication run as a SQL execution.
   - Verify hashed SQL meta/candidate artifacts bind that SQL id to the publication run, manifest, policy, sealed
     bundle and the exact persisted Core candidate rows/digest. Bind the selected Flink completion/P5 proof,
     descriptor and sink commit to the same verification. Caller-supplied ids echoed into provenance are not
     validated evidence. Do not invent frozen DB columns or claim a DB-only SQL/stream link where none is stored.
   - On no matching decision, retain the attempt-log path, bytes hash, parsed binding, outcome and validation reason
     separately; candidate/decision remain absent and measured publication remains NOT_MEASURED. A valid attempt log
     alone cannot manufacture a Core decision.
   - Audit all join/lookup/identity propagation sites in collector, runner and evaluators; list each with its
     disposition in the report. Add failing-first controls for differing freeze/publication/SQL/stream ids, swapped
     SQL artifacts, a different stream run of the same manifest, wrong policy, and a missing decision with a log.
   - Fixture rule (binding for all P7.2 tests): ids, run labels and manifest shapes in fixtures follow the frozen
     code's semantics; cite the frozen file:line each fixture mirrors. Preserve r6 artifacts unchanged.

E2 M1 route compositions (frozen APIs only; never monkeypatch or edit frozen code/catalogues).
   - First commit a per-case capability table for all 30 primary observations: exact input/population, called
     interfaces, injected fault/order, pre-computation fence, SQL build, stream execution, verification,
     publication and evidence capture.
   - Implement new p7 route compositions through existing frozen APIs. Calling a frozen end-to-end runner is
     optional, not required; do not assume injectable materializer/build hooks or independently callable MP-004
     stages exist. Do not run an entire incident/catalogue (run_t06, run_t07, run_mp004_incident) as an undisclosed
     per-case probe.
   - Every primary paired bundle needs real case-bound dbt build evidence, including T01/T02/T04, timeout and Java
     cases; a runner name without with_b0_build does not waive B0. Where replacing an earlier SQL execution, begin a
     new publication run before computation and verify/publish that build's candidate with correctly matched real
     Flink proof. Keep original and replacement identities/evidence separate; never retrofit build metadata onto a
     completed Core decision. The p7 orchestrator records its actual publish call/result or exception in a hashed log
     with the complete cut/execution binding; a historical publication_blocked boolean is insufficient.
   - Populations: the MP-004 mutant uses the declared sealed V0 population (do not substitute the frozen incident's
     V1 mutant stage). T06/T07 keep their declared full manual populations, projection and identity rules, including
     both T06 price shapes (.05 rows and the distinct .025 population). SD01–SD03 keep their declared covered P7
     populations; T07 manual output cannot stand in for an SD observation. Preserve T01 duplicate delivery, T04
     selected ordering/watermark evidence and every named source-cut/fault assertion.
   - Mutant identity: resolve each mutant by explicit catalogue path + name + parent/patch identity. T07 and SD01–SD03
     use the frozen P5 Java entries in tests/mutation/p5_mutants.json, not first-name matching in mutants.json. T06
     uses its SQL catalogue and MP-004 its pricing entry. Bind catalogue bytes and entry identity to setup conformance
     and the protocol hash inventory. Offline controls use the real current source/catalogue hashes for all Java
     names, reject the obsolete Java parent even after LF/CRLF normalization, and reject a non-line-ending content
     change. Do not weaken parent validation.
   - Path isolation: before any import/init/write, prove explicit output/wave/JAR/DSN/connector/slot and all effective
     env paths, including cut ledger, checkpoints, plugins, uv/mypy/Maven caches, build outputs and temporary
     directories. All writable destinations must be under the authorized fresh wave09 invocation roots, not merely
     outside the historical-wave denylist. Plan initializer rewrites (init_wave07b_env, MP-004 ledger replacement) and
     revalidate effective routing after init and before the next write-capable call, allowing only paths created/
     owned by that invocation. Never call init with a protected root. Do not use the frozen T07 hard-coded writable
     .meterproof\m2 mount; use an invocation-owned Maven repository seeded offline from the wave09 cache. Record
     effective ledger/connector/slot and compose mount paths, including reparse resolution. Unit controls reject
     default routing before its first mkdir/bootstrap, initializer-induced path drift and an out-of-root build cache.
   - Structure: p7_bench_run.py is already 1,217 lines. Put route compositions in new module(s) owned by the route
     concept (e.g. tools/meterproof/p7_bench_routes.py, split by family past ~400 lines); p7_bench_run.py keeps a
     dispatch table and orchestration. Add every new route/build/helper module and its semantics-bearing
     catalogue/patch inputs to the replacement lock and runtime hash inventory (LOCKED_PROTOCOL_RELPATHS); keep the
     existing locked files. Check the transitive route dependency inventory for omissions. Negative control: changing
     a new adapter/helper byte after start capture fails before the next case and at end verification.
   - ROUTE_INFEASIBLE: if no composition of authorized existing APIs meets a case contract, record the exact missing
     capability with file:line. A missing top-level hook alone is not proof that Core must change. A proved
     FROZEN-change or case-redefinition requirement is an immediate STOP after the current atomic read/record step,
     with capability evidence and exact RESUME_POINT; do not continue other routes, do not claim 0 unsupported routes.
     Never edit labels or gold to make a route fit.

E3 Offline verification.
   - Per-family unit controls: dispatch, path isolation, bundle-contract completeness, setup conformance, mutant
     identity, lock inventory, M7 identity binding with frozen id semantics. Full-cohort dry-run preflight reports 0
     unsupported routes and the exact 30-case order (this proves registration only, not live capability). Ruff check /
     format --check / mypy on all touched files; all P7.2 unit modules; Part P units unchanged.
   - Commit: "feat(p7.2): route compositions for all primary runner families and M7 identity binding" (explicit
     paths, repo-map --stage). CHECKPOINT.

E4 Feasibility round r7 (FEASIBILITY_PROBE; excluded from confirmatory observations; FEASIBILITY_MAX_CASES stays 2).
   - Before any live run, write a coverage matrix of execution shapes: SV/MA/MNV/NC new full-stack, T01 duplicate
     delivery, T02, T04 ordering/watermarks, T06 .05 and T06 .025, MP-004 V0, MP-004 genuine-timeout denial, MP-004
     V0 SQL mutant, and the three Java mutations on covered SD inputs and on manual T07 inputs. Map each to directly
     retained compatible evidence, real offline materialization/build controls, and the live probe that covers it.
     Inheritance needs the same orchestration, identities, population shape, source-cut/proof and artifact contract;
     a shared runner string is insufficient.
   - Authorized live budget: at most 7 invocations x 2 cases (14 cases), chosen from the matrix so every shape
     without compatible evidence is probed once. Mandatory members: r7a = p7-sv-01-single-success +
     p7-mnv-02-sql-closed-end-covered (M7 live re-check), T01, T04 app-first, the .025 T06 case, MP-004 V0,
     mp004-scope-b-timeout, mp004-scope-a-mutant, and each of the three Java mutations at least once (at least one on
     an SD input and one on a T07 input). Enumerate all parent preparations, internal executions, catalogue members
     and builds per invocation; do not hide extra live trials behind a two-case invocation. If a shape remains
     uncovered after this budget, STOP for a scoped supplemental authorization.
   - Layout: wave09\09a\p7.2\feasibility\probe-r7\<invocation>\; fresh H16 exports per invocation; port outside the
     excluded ranges (re-check and record); P2/C4 supervisor; full project teardown between invocations; never
     delete or overwrite any probe directory or log.
   - Success per invocation = Amendment 1 B1 criteria for both cases (SQL rows, real Flink rows, genuine Core
     decision, bound publication-attempt evidence, non-defective scorer and B0/B1/B2/METERPROOF outputs) and C4 0
     diffs. Valid unexpected business results are scored and disclosed per H2, never "fixed" by changing gold or
     excluding a surviving mutant. Record wall time per case, per invocation, and per shared setup step.
   - Retries: disable the runner's automatic second case attempt for r7. At most one corrected retry of an invocation,
     in a fresh directory, only for a new orchestration root cause that has not exhausted its two evidence-based
     correction attempts, after offline failing-first verification and full capture/teardown. Record invocation
     executions, case executions and integrated cycles separately; directory, session or commit changes do not reset
     counters. An unchanged deterministic failure is not a correction.
   - Immediate STOP (overrides retry permission): M7's next live failure, any C4 difference, any protected-path write
     attempt, a resource breach, a proved frozen-change requirement, or an exhausted root-cause allowance. No later
     invocation starts while a STOP condition remains.
   - Time: keep <=60-minute live-group deadlines and the H18 four-monitored-hour mandatory checkpoint/STOP (not
     waived). Outer E4 budget 5 hours including retries, setup, C4 and teardown; work past the 4-hour checkpoint needs
     a recorded advisor continuation. Refuse admission of an invocation when the remaining budget cannot cover it
     plus safe teardown.

E5 L9 only after E1–E4 are satisfied. PROTOCOL_v2.md separates measured versus estimated time by execution shape,
   counts shared setup/parents, dbt replacements, cold/warm mutant builds, C4, bootstrap, capture, teardown and retry
   allowance, divides the exact cohort into <=60-minute groups with the H18 four-hour checkpoint, and reports an
   uncertainty range and reserve; unmeasured paths are disclosed, not called measured. One probe per shape is
   feasibility evidence, not a latency/performance result. DEVIATIONS.md v1 -> v2 with finding ids and the full probe
   history r1–r7 (incl. DELETED_BY_EXECUTOR entries and the r6 STOP); P7.2_receipt.md reconciled to the actual code
   (S5); repo-map refresh; commit "feat(p7.2): replacement preregistration lock v2". Then F9 closeout. No 09A2
   dispatch, cohort run or gate PASS is authorized here.

E6 Report: append "FIX1 continuation 2 (Luna max)" to the same execution report (keep earlier sections), with the
   counter accounting, the E1 identity/join-site audit, the capability table and coverage matrix (or their paths),
   per-invocation r7 results and wall times, the finding-by-finding table (M1–M11, S1–S7, A1–A3, RISK-0028,
   RISK-0029), Closure Receipt and RESUME_POINT. End with "Stage: WAVE-09A1 FIX1 LOCK_REVIEW_REQUESTED" then
   "Result: READY_FOR_REVIEW"; any STOP -> "Result: STOPPED".
```

STOP IF (in addition to FIX1, Amendment 1 and the order): a route needs a FROZEN change or a case redefinition; any
C4 difference; any write attempt outside the invocation's authorized roots; M7 fails live again; an E4 invocation
fails after its one corrected retry; a shape remains uncovered after the E4 budget; the H18 four-hour checkpoint or
the 5-hour E4 budget is reached.

Overclaim guard: a dry-run "0 unsupported" proves registration only; unit fixtures do not qualify live routes; a lock
review request is not benchmark completion, P7.1 independent reproduction, 09A2 authorization or G7 PASS.
