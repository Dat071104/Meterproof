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
