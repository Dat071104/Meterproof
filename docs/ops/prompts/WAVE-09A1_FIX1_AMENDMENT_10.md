# WAVE-09A1 FIX1 Amendment 10 — Java mutant Maven provenance and offline rehearsal scorer parity

Advisor, 2026-12-21. Binding addition to WAVE-09A1_FIX1_AMENDMENT_9.md; everything there, in Amendments 1–8,
FIX1 and WAVE-09_P7.md (Rev 2, H1–H19), still applies unless replaced here. Requires owner ratification before
dispatch.

## Adjudication (advisor)

Live progress at Checkpoint 3.13: r7a, r7b, r7c and r7d live groups were accepted (4/7 groups, 8/14 cases).
The two fresh r7e attempts are retained non-acceptance: `r7e-attempt-1` failed before case execution on a
Windows long-path error in `git apply`, and `r7e-attempt-2` built the Java mutant JAR and ran real Flink/Core
evidence but then scored `INVALID_SETUP / MISSING_JAR_BUILD_PROVENANCE`.

| Location | Fact |
|---|---|
| `tools/meterproof/p7_bench_route_stream.py` | `build_java_mutant_jar` returned a Maven provenance dict without `kind`, `image_digest_sha256`, or `build_command_sha256`. |
| `tools/meterproof/p7_bench_route_evidence.py` | The route evidence collector passes `maven_provenance` as `jar_build_provenance` for Java routes. |
| `tools/meterproof/p7_bench_score.py` | `check_setup_conformance` requires `kind == "maven-image"`, a 64-hex `image_digest_sha256`, and a 64-hex `build_command_sha256`; it was not relaxed. |
| `tools/meterproof/p7_bench_sql.py` | `materialize_p7_mutant` invoked `git apply` without `-c core.longpaths=true`, failing on Windows when Java mutant source paths exceeded MAX_PATH (`r7e-attempt-1`, 263-character target path). |
| `tools/meterproof/p7_r7_evidence.py` | The offline rehearsal hand-rolled an incomplete Maven provenance dict and called only `validate_route_execution_contract`; it never called `build_setup_conformance` or `check_setup_conformance`, so the scorer gap stayed hidden through all seven A9-P3 rehearsals. |

This is a P7 route setup-conformance/provenance defect, not a label, gold, scorer or frozen-code problem. Do not
relax the scorer, route contract or frozen code. r7a–r7d accepted results stand; `r7e-attempt-1` and
`r7e-attempt-2` remain retained non-acceptance untouched.

```text
A10-P1 (OpenCode opencode2/deepseek-v4.1-flash, sole writer under Antigravity coordination; failing-first)
   - Add shared pure helpers extract_image_digest_sha256, compute_build_command_sha256 and
     build_maven_image_provenance in p7_bench_route_stream.py; parse/validate the pinned @sha256:<64-hex>
     image digest, deterministically hash the build command, and return complete maven-image provenance.
   - Route build_java_mutant_jar through the shared helper and add git -c core.longpaths=true to both
     materialize_p7_mutant git apply invocations.
   - Add failing-first provenance/longpath controls and negative controls proving corrupted provenance still
     fails check_setup_conformance. Verify in memory (read-only) that enriching the retained r7e-attempt-2
     bundle provenance makes the scorer return (True, "OK").
   - Full P7 unit suite, Ruff check, Ruff format --check, Mypy and git diff --check all native 0; refresh
     repo-map. Commit (explicit paths): "fix(p7.2): bind maven-image jar provenance and git longpaths for java
     mutants". Completed at ed6f3378f75d535fc7ff3c08471856c29fe6e856.

A10-P2 (OpenCode, same lane; failing-first)
   - Add failing-first rehearsal controls proving check_setup_conformance is called for every case (Java and
     non-Java) and fails closed on missing `kind`, corrupted `image_digest_sha256`, or mutant JAR equal to
     healthy JAR.
   - In p7_r7_evidence.py use the shared build_maven_image_provenance helper for Java cases, the exact
     frozen-reference provenance for non-Java cases, real materialize_p7_mutant + bind_mutant_identity for
     mutant cases, real git/tree/protocol source_binding via p7_bench_run helpers, then build_setup_conformance
     + check_setup_conformance; raise ValueError on failure, record setup_conformance_check in each case
     receipt, and update deferred_checks. Strictly offline: no Docker, live runner, network or database.
   - Full P7 unit suite, Ruff check, Ruff format --check, Mypy and git diff --check all native 0; refresh
     repo-map. Commit (explicit paths): "feat(p7.2): validate scorer setup conformance in offline rehearsal".
     Completed at 1ce9a2086dedbc3739baf333c3a7e7cea2e83625.

A10-P3 (executor) Re-rehearse ALL SEVEN r7a-r7g offline on the A10-P2 commit 1ce9a2086dedbc3739baf333c3a7e7cea2e83625.
   Both A10-P1 and A10-P2 changed locked route/launcher source, so Amendment 6 M3 applies to the full
   seven-group matrix. Use fresh rehearsal roots under probe-r7 (do not reuse or edit earlier rehearsal roots);
   each --rehearse must remain strictly offline (no Docker or Docker Desktop required), exit native 0, and
   produce and validate both setup-contract.json and evidence-contract.json with their journal hashes. Any
   failure is STOP for advisor replan.

A10-P4 (executor) Start Docker Desktop before live runs. After A10-P3 is 7/7, resume live execution serially:
   - r7a, r7b, r7c and r7d are already accepted (4/7 groups, 8/14 cases); do not rerun them.
   - r7e-attempt-1 and r7e-attempt-2 are retained non-acceptance. Use exactly one fresh live r7e-attempt-3
     launch on the A10-P2 commit and re-pinned ops HEAD.
   - Only after r7e is accepted, run fresh r7f-attempt-1 and r7g-attempt-1 serially (next unused attempt
     numbers). Same STOP rules as Amendment 7 N3 and Amendment 8 P4/P5: any route-evidence or comparison
     defect in p7 code, or any other new root cause, is STOP for advisor replan; Amendment 2's single corrected
     retry remains only for a new orchestration root cause.
   - After r7g, preserve the planned COVERAGE_SHORTFALL STOP (the nine incompatible shapes if still uncovered).
     Do not proceed to L9, F9 or the P7.2 cohort. No PASS or gate signature.

Clocks and counters (owner-ratified):
   - M2 plumbing corrections: 3/5 total, explicitly counting Amendment 10; manifest-path remains 1/2.
   - E4: fresh 8-hour window anchored from the next live_started (first live_started of A10-P4); development
     and rehearsal time is outside E4.
   - H18: 7-hour ceiling unchanged (07:00:00), 02:58:49.930 (10729.930 s) carried; the 4-hour checkpoint
     (14400 s) is still ahead (01:01:10.070 remaining until checkpoint, 04:01:10.070 remaining until ceiling).
   - Cost: USD 0; OpenCode Free (opencode2, DeepSeek V4.1 Flash 1214 Free / Muse Ember 1.1 Free, no fast
     variant) under Antigravity coordination.
   - No push/merge/amend/rebase; no gate PASS/signature.
```

Report: same execution report, new checkpoints after 3.13; record A10-P1/A10-P2 fail-before and pass-after
evidence, changed files, full P7/Ruff/format/Mypy/diff exits, the exact read-only r7e-attempt-2 verification
result, and the exact A10-P3 rehearsal receipts on 1ce9a20. End with
"Stage: WAVE-09A1 FIX1 LOCK_REVIEW_REQUESTED" then "Result: READY_FOR_REVIEW"; any STOP -> "Result: STOPPED".
