# G4 readiness self-check

Status: READY_FOR_REVIEW -- unsigned evidence packet, not gate approval.

| Requirement | Evidence / result |
|---|---|
| P4.1-P4.4 card Build/Artifacts/Verification/Receipt | Full item crosswalk in G4_GATE_RECEIPT.md; linked subphase receipts and external command exits |
| Real WAL/Kafka/Flink, independent Java/SQL/oracle boundaries | Executed final-JAR suite plus FIX1 clean-stack 127 integration, 1 P2 E2E, 218 offline; no shared reducer or publisher path |
| Same-cut source/coverage/progress proof | Immutable P2bundle + separate versioned descriptor/completion; full identities, topology/start/end vectors, finalized covering checkpoint, actual persisted sink digest |
| T01/T03/T04/T10 | Real duplicate/crash/reread; finite watermark both orders;3fresh equal outputs; idempotency mutant detected after actual crash |
| Negative controls | Missing/changed input/topology/offset/case/field/binding; unknown schema/provenance; atomicity/coverage/stale state; Gitleaks token; claims negative |
| Maintainability | Readability MAJOR fixed; all P4Javafiles<400lines, small methods and responsibility splits; containerized formatter; 11 Java/JDBC tests |
| Final artifact | TestedJARc3460237...978d; clean offline rebuild entry contents identical; archive metadata limitation disclosed |
| CI equivalent / hygiene | Ruff/format/Mypy143, overlay,6ADRs, strict hygiene0; history/treeGitleaks0; no source artifacts or secrets committed |
| Test-harness corrections | External dbt paths/trackingoff; historical0008fixture alignment; isolated real CDC DB excludes deliberately malformed Core constraint rows; no frozen code changes |
| Resource/cost/cleanup | USD0/localDocker/caps; OOMfalse; Meterproof-only final teardown logged; dataforge unchanged; external evidence retained |
| Orchestration invariants | Workflow section added as owner requested |
| Owner controls | G4IN_PROGRESS, owner blank, release boxes unchecked; no push/merge/signoff |

Limitations: declared finite SYNTHETIC scope only; no global/provider completeness, savings, end-to-end exactly-once, unbounded TTL or cross-version recovery guarantee. Remote GitHubCI not triggered. Initial failed environment/fixture runs preserved and excluded from acceptance. P5/MP-004 and later tracks remain deferred, not deleted.

Next: advisor reviews WAVE-06 and owner alone decides/signs G4.


FIX1 R3 correction: earlier billable_units/hash-corruption mutant is superseded and does NOT prove disabled replay idempotency. New causal stable-effect-key/conditional-boundary control ran both no-crash(EQUAL/1persistedrow) and actualT03crash(duplicateeffects/3valid-hashrows for1businesskey, process1), originalsource restored. See WAVE-06_FIX1_F3_receipt.md and external fix1-f3-control-ab8ef6e9. D15negativeevidence depends on this correctedcontrol and finalFIX1revalidation, not the earliercorruptionrun. FIX1inprogress; no gateapproval/readinessfinal untilF4/finalregressioncomplete.


## WAVE-06 FIX1 readiness

F1-F4 fixed with failing-before tests, separate code commits and documented followup/maprepair deviations. Final-JAR bothT04orders, afterDB/afterfile finalizedstate recovery, actualT03, duplicateT01,3freshT10, pairedcausalF3controls passed. Latestfullregression127integration/1E2E/218offline/11Java; static/overlay/ADR/hygiene0. Updatedsource/JAR/cutbindings and per-itemtable inG4packet andmasterFIX1report. Finalsecurity/claimscloseout pending completion of currentscans. G4statusIN_PROGRESS/ownerblank/releaseunchecked; READY_FOR_REVIEW is executorreadiness only. TestdataSYNTHETIC/localUSD0, no global/exactlyonce/savingsclaim. Meterproof-onlyteardown complete, dataforgeuntouched.


## WAVE-06 FIX1 closeout -- READY_FOR_REVIEW (2026-12-04)

F1-F4 and final regression are complete for advisor review. This supersedes earlier executor readiness and historical STOP entries; the advisor's original CHANGES_REQUESTED verdict is not itself changed by the executor.

- Code HEAD: `1d666b0`; F1 `638c327` + `1d666b0`, F2 `a1edb10` (map repair `a6cfc94`), F3 `4fc538d`, F4 `efc881e`. Per-item failing-before and passing-after evidence is in the FIX1 receipts and packet table.
- Final artifact: external `wave06/fix1-final-jar/final.jar`, SHA256 `d2e05ee64e88af731d9585824a296fb7945fe10d634a71e3ba5b3b8f1c9e7d88`; Java/POM tree `5105481ee984b53c8a4786044aef9e142036ff102c63f41949ac68953cb4d79a`. Final Phase 5 Maven rebuild has the same archive SHA and all entry payloads match (`fix1-phase5/artifact-check.json`). Earlier metadata-only rebuild differences remain disclosed, not generalized into a reproducibility guarantee.
- Final JAR: T04 both orders, T03 recovery, T01, three fresh T10 runs, and both terminal crash boundaries produced EQUAL with checkpoint/receipt binding. The corrected causal control passed without a crash and detected duplicate effects with the crash; the historical corruption mutant is excluded.
- Clean-stack regression: 127 integration tests (zero skipped), 1 P2 E2E, 218 offline, 11 Java/JDBC tests. CI-scoped Ruff/format/Mypy (148 files), overlay, six ADR checks and strict hygiene exited 0. Exact commands/exits: external `wave06/fix1-phase5/commands.json`.
- Pinned Gitleaks history and tree exited 0; synthetic negative exited 1 and scanned 80 bytes with one detection. Logs: `fix1-phase5/gitleaks-{history,tree,negative}.*`. No allowlist expansion. Claims audit and its negative are recorded in `fix1-phase5/claims-audit.json` (all matches reviewed as explicit limitations).
- Resource evidence: 198 bounded samples; highest sampled total including dataforge was 2.2323 GiB against 7.61 GiB. These are samples, not continuous peaks. All five project OOM flags were false. Authorized project teardown exited 0; project container/volume label queries are empty, dataforge remains healthy, external evidence retained.

G4 status remains IN_PROGRESS, owner signature blank, release boxes unchecked. USD 0; no host JDK, provider/key/cloud/paid calls, push, merge or signoff. Remaining limits: finite SYNTHETIC scope, unbounded TTL and cross-version recovery unproven; remote CI was not triggered. Orchestration invariants are in `docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md`.

RESUME_POINT: advisor reviews WAVE-06 FIX1 using `docs/ops/reviews/WAVE-06_REVIEW.md`, the four FIX1 receipts and unsigned G4 packet. Owner alone decides/signs G4. No next milestone execution is authorized by this closeout.


## WAVE-06 FIX1 requested Phase 5 repeat (2026-12-04)

Result: READY_FOR_REVIEW -- evidence only; advisor review and owner gate decision remain pending.

Unchanged source at `c2add44` was tested again from an empty project stack at the owner's explicit request. External evidence: `wave06/fix1-phase5-repeat-20261204-a/commands.json` with exact commands, process exits and durations. All stages exited 0: four Compose profiles, migration to 0010, 127 integration tests (zero skipped), 1 P2 E2E, 218 offline, 11 Java/JDBC tests, CI-scoped Ruff/format/Mypy, overlay, six ADR checks and strict hygiene. Pinned Maven container only; final Java/POM source hashes match the frozen final-JAR source, and every rebuilt JAR entry matches the designated fault-tested artifact (`artifact-check.json`). Any ZIP metadata difference is not a payload difference or an archive reproducibility guarantee.

| FIX1 item | Failing-before | Commit(s) | Passing-after / evidence |
|---|---|---|---|
| F1 real resume guard | Public resume and deleted-config controls failed | `638c327`, `1d666b0` | Live same-entry-point refusal and explicit fresh-cut recovery; `fix1-f1-*`; repeat integration includes P4.1 CDC |
| F2 recoverable terminal commit | Repeated receipt mismatch; no-reuse mutant fails | `a1edb10` (map repair `a6cfc94`) | Canonical numeric equality; after-DB/after-file finalized restore, one receipt/file, EQUAL; `fix1-f2-terminal-recovery2.*`, `fix1-final-jar/positive-results.json` |
| F3 causal replay control | Prior corruption control invalid | `4fc538d` | Same disabled boundary: no-crash EQUAL, crash duplicate valid-hash effects detected; final control evidence in `fix1-final-jar/` |
| F4 tenant/vector binding | Both mismatches incorrectly returned EQUAL | `efc881e` | Both block before comparison; final offline regression green |

Prior final-JAR T01/T03/T04 both orders/T10 and F2/F3 evidence remains bound to unchanged source; this repeat does not replace those fault runs. Pinned Gitleaks history/tree exited 0 and the synthetic control exited 1 (`security-commands.json`); no allowlist changes. Final claims audit and negative are in `claims-audit.json`. Resource sampler: 102 bounded samples, highest sampled aggregate 2.0029 GiB including unrelated containers versus 7.61 GiB; these are not continuous peaks. Project caps were unchanged and all OOM flags false. Authorized project-only teardown exited 0; zero project containers/volumes, same dataforge container healthy/untouched; external evidence retained.

G4 status remains IN_PROGRESS, owner signature blank and release boxes unchecked. USD 0; no host JDK, key/provider/cloud calls, push, merge or signoff. RESUME_POINT: advisor reviews WAVE-06 FIX1; owner alone decides/signs G4.


## WAVE-06 FIX2

Result: READY_FOR_REVIEW -- executor evidence complete; advisor review pending, G4 unsigned.

Residual R1: fresh CDC recovery now durably retires the old cut and descriptor before destructive recovery side effects. An external SQLite ledger records immutable retirement identities, a pending/ready recovery generation and explicit bindings for newly sealed descriptors. Public setup/deploy and comparison preflight consult the same ledger and refuse retired or unbound generations. `old_cut_invalidated` is read from the completed recorded generation. Historical artifacts are preserved. No Java, JAR, F2/F3/F4 binding logic, source schema or migration 0001-0010 was changed. No Maven was run.

| Item | Failing-before | Commit | Passing-after | Evidence |
|---|---|---|---|---|
| G1: durable cut retirement | Two DID NOT RAISE failures: old descriptor still EQUAL and old descriptor SHA accepted as new cut | `2266d46` | 29 focused tests; preflight, shared resume and deploy-only bypass mutants each fail with exit 1; live scratch old-binding refusal and new-binding acceptance; retirement remains enforced after Docker teardown | `fix2-before.*`, `fix2-targeted-commands.json`, `fix2-regression/cdc/fix2-retirement-live.json`, `retirement-after-teardown.json` |

Commands and process exits are in `wave06/fix2-regression/commands.json`. Clean-stack full integration: 127 passed, zero skipped, including the complete P4.1 live CDC suite and its same-public-path slot-loss/retirement drill. P2 E2E: 1 passed. Offline: 223 passed. CI-scoped Ruff, format, Mypy, overlay, six ADR checks and strict hygiene all exited 0. Targeted static checks and diagnostic-fixture corrections preceded live acceptance; no runtime bug attempt was hidden or retried. The initial P2 E2E invocation refused uncommitted helper source before business execution; it was preserved as `p2-e2e-uncommitted-precondition.*`. After validated source commit `2266d46`, the committed-source E2E rerun passed without altering its guard.

All nine saved accepted final-JAR scenarios were re-evaluated through the updated preflight, both before and after teardown: EQUAL in every case, none retired. Evidence: `fix2-saved-preflight.json` and the post-teardown log. The designated JAR SHA-256 remains `d2e05ee64e88af731d9585824a296fb7945fe10d634a71e3ba5b3b8f1c9e7d88`; Java/POM source tree remains `5105481ee984b53c8a4786044aef9e142036ff102c63f41949ac68953cb4d79a`. Accepted F2/F3/F4 and fault-run evidence is unchanged, not claimed as newly executed.

Pinned Gitleaks history/tree exited 0, synthetic negative exited 1. Final claims audit and its negative are recorded in the regression evidence. No allowlist expansion. Resource sampler: 199 bounded samples; highest sampled aggregate 1.9707 GiB including unrelated containers against 7.61 GiB. These are not continuous peaks. All five project OOM flags were false. Authorized project-only teardown exited 0; no project containers/volumes remain, and the same dataforge container is healthy and untouched. External evidence and retirement ledger are retained.

Limits: local single-writer SYNTHETIC lab only. Preserve the ledger with evidence; it is not a distributed fence or protection against an owner replacing control state. A pending recovery refuses reuse and requires evidence-based operator recovery. The scratch descriptor is transport-diagnostic, not business-comparison proof. USD 0; no host JDK, Maven, key/provider/cloud calls, push, merge or signoff. G4 status remains IN_PROGRESS, owner block blank and release boxes unchecked.

RESUME_POINT: advisor reviews WAVE-06 FIX2 and the unsigned G4 packet. Owner alone decides/signs G4.


## WAVE-06 FIX3 H1 -- READY_FOR_REVIEW (2026-12-04)

Current code `7dba90840a9126118ba2683b0d68fe8dc3188c37`; scope H1 only. Explicit bootstrap/path identity/declared legacy eligibility replace read-created storage and blanket no-history admission. Twelve public loss/empty/other-path cases failed before, pass after, and fail under the inherited fail-open registry mutant. 43 focused / 237 offline tests, 127 live integration (zero skipped, including P4.1 retirement drill and three same-cut stream executions), 1 committed-source P2 E2E; CI static/overlay/ADR/hygiene and pinned Gitleaks controls green. Nine saved final-JAR scenarios remain EQUAL through updated preflight before/after teardown. Java/JAR/F2-F4/migrations unchanged; no Maven/host JDK.

Receipt and full evidence crosswalk: `docs/gates/G4/WAVE-06_FIX3_receipt.md`. External commands/hashes/cuts: `wave06/fix3-commands.json`, `fix3-source-hashes.json`, `fix3-regression/commands.json`, `stream-binding.json`, `retirement-after-teardown.json`. FIX2 history preserved. 101 bounded resource samples, sampled aggregate maximum 2.2919 GiB including unrelated containers (not a continuous peak); project OOM flags false. Project-only teardown complete, dataforge unchanged, external evidence retained. USD 0; no provider/key/cloud/push/merge/signoff. G4 IN_PROGRESS, owner blank/release boxes unchecked. All earlier FIX3-pending or historical readiness entries are superseded only for this executor evidence; advisor verdict/signoff is not inferred.

RESUME_POINT: advisor review WAVE-06 FIX3; owner alone decides G4. No next milestone work authorized.
