# WAVE-05 — Recovery 01, addendum A (scope fix)

Advisor, 2026-12-02. The R2/R4 conflict recorded in `a933dca` is the advisor's error, not the executor's.

- R4 is narrowed: you MAY edit `services/spike_app/provider_evidence.py` and any other `services/spike_app/**` file
  already in the P3.1 WIP inventory. Still do NOT touch `services/spike_app/g1c_paid.py`,
  `tests/unit/test_g1c_paid.py`, `docs/gates/G1/**` or `.gitattributes` (the G1C lane owns them; it changed nothing
  else under services/spike_app).
- Leave `tests/fixtures/p1_sandbox/p1.1_app_observations.json` exactly as it is (CRLF working bytes = historical pin;
  the G1C lane commits those bytes plus a `-text` attribute; the advisor merges it).
- The 13 enabled-DB integration failures are part of R2: fix each one or justify it as an intended behaviour change
  with the test updated in the same commit. For the migration harness that assumes head = 0004, update it for 0005+
  rather than deleting evidence. Use the documented env vars (METERPROOF_DB_SMOKE=1, METERPROOF_SQL_DSN,
  METERPROOF_DATABASE_URL) consistently and persist the pytest exit code.
- Everything else in Recovery 01 stands: close P3.1, then P3.2 -> P3.3 -> P3.4 -> Phase 5 in one run.
