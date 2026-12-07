## Status

open

## Date

2026-12-07

Project:
METERPROOF (`p6/wave-08-p6`).

Current state:
WAVE-08B FIX1 (`docs/ops/prompts/WAVE-08B_FIX1.md`) is complete at tested source SHA `0f6c0942507a070c6a5c98b67bdcffa84c903965` (separate docs closeout commit). All 11 coadvisor findings (`F01`–`F11`) are fixed with failing-first/causal controls and re-verified end-to-end. P6.1–P6.4 receipts and the unsigned `G6_GATE_RECEIPT.md` remain `IN_PROGRESS` / `PENDING_OWNER_SIGNOFF`.

Read first:
- `AGENTS.md`
- `ai-agent-workspace-pack/_agent_ops/INDEX.md`
- `ai-agent-workspace-pack/_agent_ops/REPO_MAP.md` before code search
- `ai-agent-workspace-pack/_agent_ops/PROJECT_CONTEXT_CARD.md`
- `ai-agent-workspace-pack/_agent_ops/LOG_SUMMARY.md`, then `IMPLEMENTATION_LOG.md`
- `docs/ops/PROJECT_STATUS.md`
- `docs/gates/G6/P6.1_receipt.md` through `P6.4_receipt.md`
- `docs/gates/G6/G6_GATE_RECEIPT.md`
- `docs/security/BASE_IMAGE_CVE_DISPOSITION.md`

Already ruled out / established in FIX1:
- C1 findings remain `OPEN` with container runtime evidence + equivalence groups (`EQ-*`) and explicit `libxml2`/`ssl` unknowns (`0` `UNPROVEN` entries remain); `docker pull postgres:18` and `python:3.13-slim` confirmed latest upstream digests for those tags.
- Phase 3's 10 `fix(p6.2)` commits are advisor-ratified (`WAVE-08B_FIX1.md`).
- Full C3 (`202 passed, 0 failed, 0 skipped`), P2 E2E (`1 passed`), MP-004 E2E (`MP004 COMPLETE`), Phase 3 live suite (`10/10` alerts, `10/10` causal, `8/8` runbooks), and demo `--profile obs` all ran at `0f6c0942507a070c6a5c98b67bdcffa84c903965` with C4 `0` diffs.
- `backup_restore.md` documents the `meterproof_metrics` pre-creation / schema-exclude prerequisite when restoring from a P6.2-enabled DB.
- `dataforge-postgres` and `wave06`/`wave07`/`wave07b` are untouched (`0` diffs). Never read `openrouter.env`.

Open questions awaiting the user:
None. Advisor reviews the updated packet; Dat alone signs `G6_GATE_RECEIPT.md`.

Last completed:
WAVE-08B FIX1 (`F01`–`F11`), full C3/E2E/Phase-3/demo-obs/static/security revalidation at `0f6c0942507a070c6a5c98b67bdcffa84c903965`, updated receipts and ops records, and `WAVE-08B_EXECUTION_REPORT.md` (`Result: READY_FOR_REVIEW`).

Next task:
Advisor reviews `P6.1_receipt.md`–`P6.4_receipt.md`, `BASE_IMAGE_CVE_DISPOSITION.md`, and unsigned `G6_GATE_RECEIPT.md`; owner alone signs G6.

Known risks:
- `RISK-0025` (OPEN, C1): base-image CVEs mapped to runtime equivalence groups + explicit `libxml2`/`ssl` unknowns; upstream base patches still absent for several Debian 13 / Go `gosu` CVEs.
- 3 opt-in Java JDBC recovery tests skipped in unit-only Maven mode (covered when `METERPROOF_JDBC_SMOKE=1` in Python integration).
- No public deployment, uptime, exactly-once, global completeness/accuracy, or synthetic savings claim.

Rules:
- Never use `git add .`.
- Explicit Git paths only; project-only teardown (`dataforge-postgres` untouched).
- No push, merge, signoff, gate PASS, provider/key/cloud call, host JDK, or USD spend.
