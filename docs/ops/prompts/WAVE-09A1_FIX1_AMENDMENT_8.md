# WAVE-09A1 FIX1 Amendment 8 — mutant patch identity overwrite; Sol escalation; offline setup-contract rehearsal

Advisor, 2026-12-10. Binding addition to WAVE-09A1_FIX1_AMENDMENT_7.md; everything there, in Amendments 1–6, FIX1
and WAVE-09_P7.md (Rev 2, H1–H19) still applies unless replaced here. Requires owner ratification before dispatch.

## Adjudication (advisor)

Terra's single live r7a-attempt-7 launch (live_started 21:21:22 +07, runner exit 21:39:35, native 1) is the first r7
run to reach scoring. Execution report, Checkpoint 2.87:

| Case | Result |
|---|---|
| p7-sv-01-single-success | PASSED (135.1 s). Core decision BOUND/OK, EQUAL, VERIFIED. Bound PUBLISHED attempt. B0/B1/B2/METERPROOF outputs ACCEPT. Bundle valid; scoring matches gold. |
| p7-mnv-02-sql-closed-end-covered | Core decision BOUND/OK, DIFFERENT, UNDETERMINED, publication DENIED. Scorer: INVALID_SETUP `PATCH_SHA_MISMATCH:36d8ecae…!=a9541f88…`, realized score NOT_MEASURED. |
| M7 | Exact-run Core decision retrieval observed live for both cases (three distinct ids bound per case). This is feasibility evidence within scope r7a; it is not a cohort result. |
| C4 / resources | Internal and external diff 0; reserves and OOM pass; dataforge untouched; USD 0. |

Root cause (advisor, from code):

| Location | Fact |
|---|---|
| `docs/benchmark/labels.v2.json:1951-1952` | `expected_patch_sha256 = a9541f88…` (catalogue digest), `expected_patch_lf_sha256 = 36d8ecae…` (LF bytes) |
| `tests/mutation/mutants.json:33` (sql-closed-end) | catalogue `patch_sha256 = a9541f88…`; the patch file is `eol=lf` in the worktree |
| `tools/meterproof/p7_bench_sql.py:90-91` (`materialize_p7_mutant`) | correctly records `patch_sha256 = spec["patch_sha256"]` (catalogue) and `patch_lf_sha256 = sha256(raw bytes)` |
| `tools/meterproof/p7_bench_routes.py:379` (`resolve_mutant_identity`) | returns `patch_sha256 = sha256(patch_bytes)`, which is the LF digest of the worktree bytes, under the catalogue field name |
| `tools/meterproof/p7_bench_route_exec.py:118` | overwrites the materialization's correct catalogue `patch_sha256` with that LF digest |
| `tools/meterproof/p7_bench_score.py:189-191` | compares `setup.patch_sha256` with `expected_patch_sha256`, so the check fails |

The right patch was applied: the observed digest equals `expected_patch_lf_sha256`, and `_catalog_digest_matches`
validated the bytes. The defect is a field-semantics overwrite in new p7 route code: the evidence recorded the wrong
identity under the catalogue field. It is not a label or gold problem and not a frozen-code problem. Do not relax the
scorer. Under Amendment 7 N3, a route-evidence defect after live_started is STOP with escalation to Sol xhigh.

Lesson: rehearsals ran admission only. They never exercised route setup identity against the scorer's setup contract.
That is the third consecutive live-only discovery in p7 route code. The fix includes a rehearsal check that does.

```text
P1 (Sol xhigh, writer; Terra stopped) Mutant identity semantics, failing-first.
   - resolve_mutant_identity returns BOTH catalogue `patch_sha256` (the catalogue entry value, after
     _catalog_digest_matches) and `patch_lf_sha256` (sha256 of the raw worktree bytes). route_exec copies both
     without overwriting materialize_p7_mutant's values with different semantics; where both exist they must agree.
   - Audit every mutant family (SQL, Java/Flink p5_mutants.json, MP-004 V0 SQL mutant): each place where identity
     fields are set or copied into setup/bundle evidence, listed with file:line and verdict. Fix only this class.
   - Unit controls must FAIL before and pass after:
     (a) the real tests/mutation/sql-closed-end.patch plus its catalogue entry yields setup patch_sha256 = a9541f88…
         and patch_lf_sha256 = 36d8ecae…, and the scorer's setup check accepts them against labels.v2;
     (b) the same for one Java mutant and the MP-004 mutant;
     (c) negative control: a wrong patch file or wrong catalogue digest still fails, as INVALID_SETUP or a resolve
         error.
   - P7 suite, Ruff, format, Mypy and diff check all green. Commit "fix(p7.2): keep catalogue and LF patch identities
     distinct".
   - Offline, informative only (not acceptance): re-evaluate the retained attempt-7 MNV02 bundle with only the
     identity fields recomputed from the retained materialization.json. Report whether the remaining scorer checks
     would pass. Never edit the retained bundle.

P2 (Sol xhigh, same lane) Offline setup-contract rehearsal, failing-first.
   - Extend the launcher's --rehearse (no Docker, no C4 work by the runner, no case) so that, for every case in the
     invocation, it resolves the route and mutant identity, materializes the mutant into a scratch dir under the
     rehearsal root (SQL/MP-004 patch apply; Java = identity and patch-apply check, no Maven build), and runs the
     scorer's setup-identity checks (patch/LF/parent/catalogue/healthy-JAR reference fields) against labels.v2.
     Any mismatch makes the rehearsal fail.
   - Unit control: the pre-P1 identity code makes the r7a rehearsal fail on MNV02; post-P1 passes.
   - Commit "feat(p7.2): rehearse route setup identity offline". Then Sol stops and reports.

P3 (Terra high, executor) Re-rehearse r7a–r7g on the P2 commit (Amendment 6 M3); all seven pass, including the new
   setup-identity checks for every mutant case. M2 counters continue (1/5).

P4 (Terra) Exactly one live r7a launch in a fresh probe-r7/r7a-attempt-8. Same STOP rules as Amendment 7 N3.
   - A route-evidence failure again ends the r7 programme for advisor replan.
   - r7a-attempt-7 is retained. Its SV01 bundle is valid feasibility evidence; the invocation is non-acceptance
     because MNV02 is NOT_MEASURED.

P5 (Terra) If r7a is accepted, run r7b–r7g serially (Amendment 2's single corrected retry each, only for a new
   orchestration root cause). Then the planned COVERAGE_SHORTFALL STOP.

Clocks:
   - E4 carried 00:40:31.867 (Checkpoint 2.87), paused until the next live_started.
   - H18 monitored-live carried 00:46:32.420; four-hour checkpoint and seven-hour ceiling unchanged.
   - P1–P3 time is outside E4 and recorded.
```

Report: same execution report, new checkpoints after 2.87; Sol's P1/P2 checkpoints are labelled "(Sol xhigh)". End
with "Stage: WAVE-09A1 FIX1 LOCK_REVIEW_REQUESTED" then "Result: READY_FOR_REVIEW"; any STOP -> "Result: STOPPED".
