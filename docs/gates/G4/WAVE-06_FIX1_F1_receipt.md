# WAVE-06 FIX1 F1 receipt

Status: IN_PROGRESS -- F1 evidence complete; advisor review pending. G4 remains unsigned.

R1: public setup refuses slot creation while retained offsets exist; all PostgreSQL connector deployment passes continuity preflight before PUT. Offset lookup404 means fresh; transport/protocol errors fail closed. Missing/lost/unknown slot coordinates or restart/confirmed position beyond stored offset raise SlotLostError. Maven role provisioning explicitly requests no CDC slot, preventing accidental initialization.

Failing-first `uv run --locked pytest tests/unit/test_p4_resume_guard.py -q` exit1:2tests demonstrated setup silently recreated missing slot and deploy reachedPUT. `fix1-f1-before.log/.exit`.

After: same unit module plus `tests/integration/test_p4_cdc.py -q -s`, DB/CDC optins, exit0:10passed139.85s. `fix1-f1-tests-after.log/.exit`. Actual disposable slot-loss drill uses SAME public ensure_p4_database_setup/deploy_connector_config path; both refuse. Explicit initialize_fresh_cdc_cut clears retained namespace, requires new cutidentity and decommissioned/missing slot, reports oldcut invalidated, then fresh snapshot+WAL succeeds. No primary slot destroyed. Initial liveattempt1 failed only owned scratch termination race; bounded pg_terminate_backend(pid,5000) corrected fixture timing, liveattempt2green. Removing guards reproduces before failures. LSN negative unit controls cover restart/confirmed beyond stored and unavailable coordinates. ScopedRuff/format/Mypy0.

Artifacts external D:/DATA_ENGINEER/METERPROOF/.meterproof/wave06/fix1-f1-*; all SYNTHETIC/USD0. Unchanged frozen source contracts/migrations/pins. No hostJDK/key/provider/cloud/push/merge/signoff, dataforge untouched. NormalCDC/rawprobe/retention controls remain required in final-JAR/regression rerun after F2-F4.

RESUME_POINT: F1 local explicit commit; then F2 durable terminal identity and recoverable file publication.

F1 follow-up (read-only review correction): connector-offset REST404 proves only absentconfig, NOT absentinternaloffsets. Addedcaptured-endpoint internalKafkaoffset reader; config404retained namespace now drives SAMEpublicSlotLostError before setupslotcreation/deployPUT; explicitfreshinitialization refuses unclearedoldnamespace and verifiednewnamespace works. Failingfirst deleted-config tests2failed/5passed (fix1-f1-deleted-config-before1); after10targetedunitspassed incltombstone/partialscancontrols. Actualdeleted-config/live slotloss refusedsetup+deploy, freshnewnamespace/WAL recovery0 (`fix1-f1-deleted-config-live.json/.log/.exit`). Directinternalreader0 foundcurrentretainednamespace1. OldF1implicit404emptyclaim explicitly superseded. InitialF1commitneededfollowupbecause review found this distinctbypass; nohistoryrewrite. FinalfullP4.1/regressionstillrequired afterallfixes. No JARbehaviorchange, no keys/provider/paidactions/dataforgemutation.
