# WAVE-06 FIX1 F4 receipt

Status: IN_PROGRESS -- evidence complete, advisor review pending. No G4signoff.

Failing-first fix1-f4-before.log/.exit1: wrong sinktenant and empty committedvector both stillreturnedEQUAL (2failed/15passed). Fix requires sink.tenant_id==descriptor.tenant_id and sink.last_committed_offset_vector==descriptor.offsets before unchangedCorecomparator; completion.endpoints already mustequal samevector. Missing/mismatching fields raiseCutBlocked (NOT_COMPARABLEboundary), neverEQUAL/DIFFERENT. Positivefixture bindsactualdeclaredvalues. Separate negative test perfield.

After fix1-f4-after.log/.exit0:17passed. ScopedRuff/format/Mypy0. Sourcechangesonlyp4_handshake/tests; no Corecomparator, frozencontract, P2manifest or JARbusinesslogic change. USD0/no key/provider/cloud/push/merge/signoff; dataforgeuntouched. FinalJAR/fullregression and packetreconciliation remain afteritemcommit.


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
