# WAVE-06 FIX1 F3 receipt

Status: IN_PROGRESS -- F3 causal control evidence complete, advisor review pending.

The old billable_units+1/hash corruption control is INVALID as a disabled-idempotency proof and is superseded, not reused. New control temporarily bypasses the actual `inserted>0` conditional effect write and changes stable candidate effect key to case+read_attempt. No businessfact value or candidatehash is corrupted; rowfacts and hashes remainvalid. A control-only serialization adapter removes the attempt suffix when projecting businesscase identity, retaining duplicate rows. Corecomparator/preflight unchanged.

Failing-first fix1-f3-before exit2: causal boundary transformer absent in oldhelper. Unit after0 checks removal of realconditional/keyboundary and absence of arithmeticmutation. Actualvariant no-crash0: onepersisted businessrow, validhash, EQUAL. SAMEvariant T03crash1: actualC0/Ecommit/TaskManagerkill/restore, threepersisted rows for onenormalizedbusinesskey, validhashes, independently detected membership/count/facts mismatch. `fix1-f3-controls-aligned.log/.exit0`; `fix1-f3-control-ab8ef6e9/{no-crash,crash}/independent-effects.json`, exactrunprocess0/1 and kill/REST/DB artifacts. Old terminal-reapplyconfound excluded by healthybranch.

Source restored byte-for-byte in finally; `source-restoration.json` recorded. ScopedRuff/format/Mypy/unit and canonicalrebuild must begreen beforecommit; logs `fix1-f3-canonical-restored.*`. Initialcontrol invocation stopped beforebuild due CRLFmatching; helper now normalizes only in-memory mutation text, preserving originalbytes onrestore. This is controlpackaging, not businessbehavior.

USD0/localDocker/pinnedMaven/nohostJDK; no key/provider/cloud/push/merge/signoff, dataforgeuntouched. FinalJAR/runtimeregression remains afterF4. D15 and G4negativeclaims refer to this causal control rather than earlierhashcorruption.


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
