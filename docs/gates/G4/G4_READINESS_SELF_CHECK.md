# G4 readiness self-check

Status: READY_FOR_REVIEW -- unsigned evidence packet, not gate approval.

| Requirement | Evidence / result |
|---|---|
| P4.1-P4.4 card Build/Artifacts/Verification/Receipt | Full item crosswalk in G4_GATE_RECEIPT.md; linked subphase receipts and external command exits |
| Real WAL/Kafka/Flink, independent Java/SQL/oracle boundaries | Executed final-JAR suite plus corrected clean-stack127integration,1P2E2E,205offline; no shared reducer or publisher path |
| Same-cut source/coverage/progress proof | Immutable P2bundle + separate versioned descriptor/completion; full identities, topology/start/end vectors, finalized covering checkpoint, actual persisted sink digest |
| T01/T03/T04/T10 | Real duplicate/crash/reread; finite watermark both orders;3fresh equal outputs; idempotency mutant detected after actual crash |
| Negative controls | Missing/changed input/topology/offset/case/field/binding; unknown schema/provenance; atomicity/coverage/stale state; Gitleaks token; claims negative |
| Maintainability | Readability MAJOR fixed; all P4Javafiles<400lines, small methods and responsibility splits; containerized formatter;8Java/JDBCtests |
| Final artifact | TestedJARc3460237...978d; clean offline rebuild entry contents identical; archive metadata limitation disclosed |
| CI equivalent / hygiene | Ruff/format/Mypy143, overlay,6ADRs, strict hygiene0; history/treeGitleaks0; no source artifacts or secrets committed |
| Test-harness corrections | External dbt paths/trackingoff; historical0008fixture alignment; isolated real CDC DB excludes deliberately malformed Core constraint rows; no frozen code changes |
| Resource/cost/cleanup | USD0/localDocker/caps; OOMfalse; Meterproof-only final teardown logged; dataforge unchanged; external evidence retained |
| Orchestration invariants | Workflow section added as owner requested |
| Owner controls | G4IN_PROGRESS, owner blank, release boxes unchecked; no push/merge/signoff |

Limitations: declared finite SYNTHETIC scope only; no global/provider completeness, savings, end-to-end exactly-once, unbounded TTL or cross-version recovery guarantee. Remote GitHubCI not triggered. Initial failed environment/fixture runs preserved and excluded from acceptance. P5/MP-004 and later tracks remain deferred, not deleted.

Next: advisor reviews WAVE-06 and owner alone decides/signs G4.


FIX1 R3 correction: earlier billable_units/hash-corruption mutant is superseded and does NOT prove disabled replay idempotency. New causal stable-effect-key/conditional-boundary control ran both no-crash(EQUAL/1persistedrow) and actualT03crash(duplicateeffects/3valid-hashrows for1businesskey, process1), originalsource restored. See WAVE-06_FIX1_F3_receipt.md and external fix1-f3-control-ab8ef6e9. D15negativeevidence depends on this correctedcontrol and finalFIX1revalidation, not the earliercorruptionrun. FIX1inprogress; no gateapproval/readinessfinal untilF4/finalregressioncomplete.
