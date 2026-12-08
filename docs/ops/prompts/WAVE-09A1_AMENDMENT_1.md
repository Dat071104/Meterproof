# WAVE-09A1 Amendment 1 — P7.1 evidence-gap recovery, then resume Phase 3a / 4A

Advisor, 2026-12-08. Binding addition to docs/ops/prompts/WAVE-09_P7.md (Rev 2); everything there still applies.

Context: the quota-fallback executor (Luna) stopped correctly under D9/H17/H18 while reconstructing the P7.1 report at
`7b3fdd7` (report `.meterproof\reports\WAVE-09A1_EXECUTION_REPORT.md`, RISK-0027). P7.1 execution itself is otherwise
supported by retained evidence (bootstrap, Tier B, Tier C, BIT_REPRODUCIBLE JAR `cbafb8fa…`, MP-004 27/27). Three gaps
block acceptance. Advisor decision: recover them without rerunning P7.1 Tier B/C, as follows.

```text
A1 C4 after-state (RISK-0027).
   - Capture a fresh after-manifest now with the committed tool:
     tools/meterproof/p7_integrity.py capture --out <EVIDENCE_ROOT>/wave09/09a/p7.1/c4-after-late.json
     then compare --before .../p7.1/c4-before.json --after .../p7.1/c4-after-late.json --out .../p7.1/c4-compare-late.json.
   - 0 differences (incl. additions/deletions and the ledger hash): record it in the P7.1 receipt and report as
     "C4 LATE_AFTER_MANIFEST: captured <UTC time>, after all P7.1 compose intervals and the quota-fallback idle period;
     0 diffs vs c4-before". State the limitation: one bracket covers the whole P7.1 interval, not each compose
     interval separately. Close RISK-0027 with that evidence.
   - Any difference -> STOP immediately (do not explain it away, do not touch the protected trees).
   - From now on every compose interval writes its own before/after pair in a finally block (H17); a missing
     after-manifest is a STOP at that point, not later.

A2 Tier A record (438 vs 439; 37e4ce9 run not retained).
   - Root cause to confirm: the 4684141 Tier A run overwrote the 37e4ce9 Tier A summary/logs (same output dir).
   - Fix tools/meterproof/p7_reproduce*.py so each tier writes under a per-SHA directory (e.g. tier-a/<short-sha>/) and
     refuses to overwrite an existing summary; add a failing-first unit test for the no-overwrite rule.
   - Correct the P7.1 receipt: OFFLINE_TIER_A at 37e4ce9 = NOT_RETAINED (summary overwritten; reason above);
     OFFLINE_TIER_A at 4684141 = exit 0, 54.076s, 439 passed (retained log path). If "438 passed" refers to a different
     run (e.g. the working-repo suite at 37e4ce9), say exactly which run and cite its log, or mark it NOT_RETAINED.
     Do not invent numbers.
   - Re-anchor: run OFFLINE_TIER_A once more in a FRESH clean clone at the fixed SHA (offline, reusing the wave09 uv cache
     created by the authorized ONLINE_BOOTSTRAP; no new download), into its own per-SHA directory. Record it.

A3 verify-docs log.
   - Run tools/meterproof/p7_schema_inventory.py verify-docs --inventory <retained live inventory JSON> (offline, no DB)
     at the current SHA; capture command, exit code and log under .../p7.1/verify-docs/. Cite it in the receipt.

A4 Records and commits.
   - First commit this amendment unchanged together with the quota-fallback _agent_ops records already modified in the
     work tree (HANDOFF, IMPLEMENTATION_LOG, PROJECT_CONTEXT_CARD, RISK_REGISTER): "docs(advisor): WAVE-09A1 amendment 1".
   - Then "fix(p7.1): per-SHA reproduction output and evidence-gap recovery" (code + test + receipt + index refresh).
   - Rerun the evidence-index validator after the receipt change.

A5 Then resume WAVE-09A1 at Phase 3a and Phase 4A exactly as in the order (no Phase 3b live cohort).
```
