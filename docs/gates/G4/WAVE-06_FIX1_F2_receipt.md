# WAVE-06 FIX1 F2 receipt

Status: IN_PROGRESS -- F2 evidence complete; advisor review pending. G4 remains unsigned.

Failing-first repeated-notification JDBC test exit1: expected first/second commit sequence equal, observed1/2 (`fix1-f2-before.*`). New0010migration only adds durable identity/execution+descriptor+coveringcheckpoint unique index and notifiedcheckpoint/job coordinates;0001-0009 unchanged. Conflicting existing DB receipt is a harderror, matching repeated receipt reused with original coordinates. CompletionFiles writes forced temporary content and atomicallyrenames/forcesdirectory, accepts canonicalfield-equal existingfile, rejectsconflict and toleratesorphan temp. IntNode/LongNode canonicalJSONequality regression included.

Maven/JDBC/unit after0:11tests. Actualafter-DBfault executionp44-run-64281643d025, after-filep44-run-e29157eae90e, both sameexecutionrestoredfinalizedcheckpoint and EQUAL, exactly1durableterminalreceipt, onevalidcompletionfile. `fix1-f2-terminal-recovery2.log/.exit0`, `fix1-f2-terminal-recovery/` savedREST/completion/DBscope; actualrestored-finalized.json and oncefaultmarker in executionevidence. Firstactualrecoveryattempt revealed canonicalnumericnodecomparisondefect; corrected canonicalserializedcomparison, secondactualattemptgreen. StartupYAML/topicfixturepreconditions corrected beforeactualfaultacceptance; not countedasrecoveryproof.

No-reuse mutation (remove terminal ONCONFLICT reuse boundary): targetedJDBCtest1 with uq_stream_terminal_identity duplicateconstraint; `fix1-f2-no-reuse-mutant.*`. Canonicalbytesrestoredfinally; `fix1-f2-restored-build`0,11tests. ScopedRuff/format/Mypy0. NonblockingendInput/finish and after-finish coveringcheckpoint lifecycle preserved; testfaults throwonce only afterdurableboundaries. No globalexactlyonceclaim.

Artifacts external wave06/fix1-f2-*. USD0, localpinnedDocker/nohostJDK, no keys/provider/cloud/push/merge/signoff, dataforgeuntouched. FinalJARrevalidation and regressions afterF3/F4 remainrequired.

RESUME_POINT: F2explicitcommit thenF3actualstable-effect-key idempotencycontrol withcrashANDnocrash.
