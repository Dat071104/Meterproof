## Status

open

## Date

2026-12-06

Project:
METERPROOF (`p6/wave-08-p6`).

Current state:
WAVE-08B Phase 4 evidence is assembled. Tested source refs remain separate: Phase 3 `ede634f6a2de6578c474a2af72f0bf510b1d1bd8`, C3/P6.4 baseline `e4951010e720e22a5cb9c2020f91c3c09e840e84`, Amendment 1 E2E helper and final offline/static code `44abd842b47f593d528cd2e02481b0d2b853c809`. Amendment 1 is committed with the first WAVE-08B docs commit `a8ebe66`. P6.1-P6.4 receipts and unsigned G6 crosswalk are ready for review. P6/G6 remain IN_PROGRESS; advisor review and owner signoff are pending.

Read first:
- `AGENTS.md`
- `ai-agent-workspace-pack/_agent_ops/INDEX.md`
- `ai-agent-workspace-pack/_agent_ops/REPO_MAP.md` before code search
- `ai-agent-workspace-pack/_agent_ops/PROJECT_CONTEXT_CARD.md`
- `ai-agent-workspace-pack/_agent_ops/LOG_SUMMARY.md`, then `IMPLEMENTATION_LOG.md` if needed
- `docs/ops/PROJECT_STATUS.md`
- `docs/gates/G6/P6.1_receipt.md` through `P6.4_receipt.md`
- `docs/gates/G6/G6_GATE_RECEIPT.md`
- `docs/security/BASE_IMAGE_CVE_DISPOSITION.md`

Already ruled out (do not retry):
- The original `e2e-p2-mp004.log` failure was missing `UV_CACHE_DIR`, not the role-reset mutation. The controlled removal of only the reset revocation block failed with migration 0011's expected `meterproof_read has unexpected pre-existing privileges in current database`; corrected P2 E2E passed at `44abd84`.
- Do not rerun C3, corrected P2 E2E, C2 Linux or the live demo without a new evidence inconsistency. C3 was 198 passed/0 failed/0 skipped at `e495101`; the live demo host-sentinel test blocked from N and N-1, and C4 reported zero diffs.
- C1 findings are OPEN per CVE with reachability unproven. Do not call them fixed or waived.
- Phase 3 contains 10 `fix(p6.2)` commits, above the planned three-round budget; this deviation is disclosed.
- `dataforge-postgres` and wave06/wave07/wave07b are untouched/read-only. Never read `openrouter.env`.

Open questions awaiting the user:
None. Advisor should review the Phase 3 round-budget deviation and C1 residual-risk inventory; Dat alone signs G6.

Last completed:
WAVE-08B Phase 4 checks, P6.4 receipt, and unsigned G6 crosswalk. First WAVE-08B docs commit `a8ebe66` includes `WAVE-08B_AMENDMENT-1.md`; the final packet commit message is `docs(p6): WAVE-08 evidence and unsigned G6 packet`.

Next task:
Advisor reviews P6.1-P6.4 receipts, the C1 inventory, and the unsigned G6 packet. Owner alone signs G6.

Known risks:
- Four exact base-image digests contain HIGH/CRITICAL findings; per-CVE residual risks remain open in the security inventory.
- Phase 3 exceeded the planned three-round budget.
- Three optional Java JDBC recovery tests were skipped in Maven unit because `METERPROOF_JDBC_SMOKE` was not enabled; no claim is made for those unit-only skips.
- No public deployment, uptime, exactly-once, global completeness/accuracy, or savings claim.

Rules:
- Never use `git add .`.
- Check git status before and after changes.
- No push, merge, signoff, gate PASS, provider/key/cloud call, host JDK, or spend.
- Project-only teardown; do not touch `dataforge-postgres` or historical wave folders.
