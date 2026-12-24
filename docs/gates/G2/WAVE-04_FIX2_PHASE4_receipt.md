# FIX2 Phase 4 receipt — records and spike usage guard

Date: 2026-12-02. Status: IN_PROGRESS — evidence complete; advisor FIX2 review
pending. G2 stays unsigned. Cost USD0; provider calls0; no key file read.

F11 source commit: 24df7f3. F10 records are in the subsequent
`docs(records): reconcile milestone registry and G1 records` commit.
Commands use the four external-cache environment variables in the FIX2 order,
plus UTF-8 PowerShell pipeline output; uv is locked/offline with api/db/test/lint/dbt groups.
Logs: D:/DATA_ENGINEER/METERPROOF/.meterproof/logs/.

| Item | Before / negative control | Fix / after |
|---|---|---|
| F10 | Inline Python assertions over registry/status/duplicate sections: fix2_f10_before.log exit1 (12 defects) | P0 PASS, P1 HUMAN_CONDITIONAL_GO, P2 IN_PROGRESS; G1 deduplicated at final431/48, earlier428/47 dated superseded; P1.1–1.4 checkpoint advisor APPROVE; W3-2/3 limits; P2.1 revision0004 link. fix2_f10_final.log exit0 |
| F11 | pytest tests/unit/test_live_run_usage_guards.py: fix2_phase4_before.log exit1,9failed | Reject missing/null pre-usage before catalog; unknown post-usage stops; first STOP and reason survive later cap/null/delta. fix2_phase4_round1.log122passed, final fix2_phase4_round2.log122passed exit0 |

The F11 fixture replaces from_env_file before invocation, uses a fake client,
and mocks snapshot/summary writers. No live runner, key read or external API call
was performed. Existing zero-usage positive control remains in sanitization tests.

Round1 had green F11 tests but initial F10 edit failed record assertions due
PowerShell stdin encoding; read-only V2 also caught unrelated P4-title mojibake.
Restored registry from UTF-8 git source and applied ONLY three status replacements;
repaired inserted separators. Round2/2 final tests122passed, Ruff check/format0,
Mypy0 (2files), F10 assertions0, structural validator0, diff-check0.
No acceptance round remains. These record tests do not prove runtime Core gates.

G1 owner block is unchanged: Dat,2026-11-22,CONDITIONAL_GO, exact before-P3
non-zero-cost condition and blank signature. G2 owner block remains untouched.
Frozen contracts/examples,revision0002,independent_oracle and sql_spike unchanged.
W3-2 spike limitations are recorded, never fixed through prohibited SQL edits.

Read-only tester /root/fix2_verifier: V2 PASS (F11 code/log and F10 records).
Its original encoding findings were fixed. Its remaining P4-title observation
was disproved by the root: exact UTF-8-decoded parsed JSON equality after ONLY
three status replacements, exit0; git diff shows only those three hunks.
No independent DB run by tester. Phase3 source2803b77; F11 source24df7f3.
