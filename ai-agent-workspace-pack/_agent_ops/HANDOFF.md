## Status

open

## Date

2026-12-07

Project:
METERPROOF (`p6/wave-08-p6`).

Current state:
WAVE-08B FIX2 (`docs/ops/prompts/WAVE-08B_FIX2.md`) is complete at tested source SHA `fae1bf6a2b65a577c6bc4e50e52e91513df6acfd` (separate docs closeout commit). Co-advisor findings `R1`–`R7` are resolved with failing-first/causal controls and re-verified (`PHASE3_DRILLS_COMPLETE`, live obs/WAL `9 passed`, offline `380 passed`, claims audit `15 passed`, CI static/hygiene/Gitleaks clean, C4 `0` diffs). P6.1–P6.4 receipts and the unsigned `G6_GATE_RECEIPT.md` remain `IN_PROGRESS` / `PENDING_OWNER_SIGNOFF`.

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

Already ruled out / established in FIX1 & FIX2:
- C1 findings remain `OPEN` with container runtime evidence + equivalence groups (`EQ-*`), explicit `libxml2`/`ssl` unknowns (`0` `UNPROVEN`), and the R5 owner-disposition table in `G6_GATE_RECEIPT.md`; `docker pull postgres:18` and `python:3.13-slim` confirmed no newer upstream digest, pins unchanged.
- Phase 3's 10 `fix(p6.2)` commits (`WAVE-08B_FIX1.md`) and `.gitleaks.toml` single-path/single-name allowlist at `0f6c094` (`advisor-ratified (WAVE-08B FIX2 R7)`) are recorded.
- Full C3 (`202 passed, 0 failed, 0 skipped`), P2 E2E (`1 passed`), MP-004 E2E (`MP004 COMPLETE`), and demo `--profile obs` remain bound at `0f6c0942507a070c6a5c98b67bdcffa84c903965` (C3 rerun not required for FIX2 because all code changes stayed inside `tools/meterproof/p6_*`, P6 tests, and docs).
- At `fae1bf6a2b65a577c6bc4e50e52e91513df6acfd`: WAL drill enforces pre-op WAL/time/disk admission (switch allowance `<= wal_segment_size` `16,777,216` B, DML `<= 1 MiB`, total `<= 128 MiB / 120s`, failure-path series persistence) and exported-snapshot + `pgoutput` fresh-cut recovery (`22,526` rows); step-level runbook crosswalk passes `7/8` runbooks (`teardown` `3/4` with `TD-2` demo stack down `PENDING` in Phase 3 lab); claims audit breaks negation at adversative boundaries (`15 passed`); live `p6_writer_probe` membership collision leaves credentials/comment/memberships/grants unchanged.
- `dataforge-postgres` and `wave06`/`wave07`/`wave07b` are untouched (`0` diffs). Never read `openrouter.env`.

Open questions awaiting the user:
None. Advisor reviews the updated packet; Dat alone decides C1 dispositions and signs `G6_GATE_RECEIPT.md`.

Last completed:
WAVE-08B FIX2 (`R1`–`R7`), Phase 3 live drills, live obs/WAL/R6 (`9 passed`), offline/static/Gitleaks/hash revalidation at `fae1bf6a2b65a577c6bc4e50e52e91513df6acfd`, updated receipts/G6 table, and `WAVE-08B_EXECUTION_REPORT.md` (`Result: READY_FOR_REVIEW`).

Next task:
Advisor reviews `P6.1_receipt.md`–`P6.4_receipt.md`, `SECURITY_MATRIX.md`, and unsigned `G6_GATE_RECEIPT.md`; owner alone signs G6.

Known risks:
- `RISK-0025` (OPEN, C1): base-image CVEs mapped to runtime equivalence groups + explicit `libxml2`/`ssl` unknowns in `G6_GATE_RECEIPT.md` owner-disposition table; upstream base patches still absent for several Debian 13 / Go `gosu` CVEs.
- 3 opt-in Java JDBC recovery tests skipped in unit-only Maven mode (covered when `METERPROOF_JDBC_SMOKE=1` in Python integration).
- No public deployment, uptime, exactly-once, global completeness/accuracy, or synthetic savings claim.

Rules:
- Never use `git add .`.
- Explicit Git paths only; project-only teardown (`dataforge-postgres` untouched).
- No push, merge, signoff, gate PASS, provider/key/cloud call, host JDK, or USD spend.
