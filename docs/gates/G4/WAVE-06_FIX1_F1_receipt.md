# WAVE-06 FIX1 F1 receipt

Status: IN_PROGRESS -- F1 evidence complete; advisor review pending. G4 remains unsigned.

R1: public setup refuses slot creation while retained offsets exist; all PostgreSQL connector deployment passes continuity preflight before PUT. Offset lookup404 means fresh; transport/protocol errors fail closed. Missing/lost/unknown slot coordinates or restart/confirmed position beyond stored offset raise SlotLostError. Maven role provisioning explicitly requests no CDC slot, preventing accidental initialization.

Failing-first `uv run --locked pytest tests/unit/test_p4_resume_guard.py -q` exit1:2tests demonstrated setup silently recreated missing slot and deploy reachedPUT. `fix1-f1-before.log/.exit`.

After: same unit module plus `tests/integration/test_p4_cdc.py -q -s`, DB/CDC optins, exit0:10passed139.85s. `fix1-f1-tests-after.log/.exit`. Actual disposable slot-loss drill uses SAME public ensure_p4_database_setup/deploy_connector_config path; both refuse. Explicit initialize_fresh_cdc_cut clears retained namespace, requires new cutidentity and decommissioned/missing slot, reports oldcut invalidated, then fresh snapshot+WAL succeeds. No primary slot destroyed. Initial liveattempt1 failed only owned scratch termination race; bounded pg_terminate_backend(pid,5000) corrected fixture timing, liveattempt2green. Removing guards reproduces before failures. LSN negative unit controls cover restart/confirmed beyond stored and unavailable coordinates. ScopedRuff/format/Mypy0.

Artifacts external D:/DATA_ENGINEER/METERPROOF/.meterproof/wave06/fix1-f1-*; all SYNTHETIC/USD0. Unchanged frozen source contracts/migrations/pins. No hostJDK/key/provider/cloud/push/merge/signoff, dataforge untouched. NormalCDC/rawprobe/retention controls remain required in final-JAR/regression rerun after F2-F4.

RESUME_POINT: F1 local explicit commit; then F2 durable terminal identity and recoverable file publication.

F1 follow-up (read-only review correction): connector-offset REST404 proves only absentconfig, NOT absentinternaloffsets. Addedcaptured-endpoint internalKafkaoffset reader; config404retained namespace now drives SAMEpublicSlotLostError before setupslotcreation/deployPUT; explicitfreshinitialization refuses unclearedoldnamespace and verifiednewnamespace works. Failingfirst deleted-config tests2failed/5passed (fix1-f1-deleted-config-before1); after10targetedunitspassed incltombstone/partialscancontrols. Actualdeleted-config/live slotloss refusedsetup+deploy, freshnewnamespace/WAL recovery0 (`fix1-f1-deleted-config-live.json/.log/.exit`). Directinternalreader0 foundcurrentretainednamespace1. OldF1implicit404emptyclaim explicitly superseded. InitialF1commitneededfollowupbecause review found this distinctbypass; nohistoryrewrite. FinalfullP4.1/regressionstillrequired afterallfixes. No JARbehaviorchange, no keys/provider/paidactions/dataforgemutation.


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
