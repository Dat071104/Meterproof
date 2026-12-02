# ADVISOR REVIEW — WAVE-04 FIX3 (N1–N5) — APPROVE

Reviewed: `p2/wave-04-p2.1-g2` @ `e075561` (code `f2d6832`) vs `b21a370`. Advisor, 2026-12-02.
Executor report: `D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-04_FIX3_EXECUTION_REPORT.md`.
No secondary lane: the source diff is five small hunks (adapter, 0004, one dbt model, E2E, tests), all traced below.

## Checks I re-ran (scratch venv outside the repo, `uv run --locked`, at `e075561`)

| Command | Result |
|---|---|
| `python -m pytest -p no:cacheprovider tests/contracts tests/unit -q` | exit 0, **131 passed** |
| `ruff check --no-cache infra core services tools tests independent_oracle pipelines`; `ruff format --check` | exit 0; exit 0, 94 files |
| `mypy infra core services tools tests` (MYPYPATH=tests/integration, two helpers excluded) | exit 0, 81 files |
| `validate_overlay.py`; `check_repo_hygiene.py` | exit 0 (structural only); exit 0 |

Not re-run: integration (68 passed), committed-code E2E, dbt, Gitleaks — accepted from the named logs.

## Verdicts

| Item | Verdict | Trace |
|---|---|---|
| E1 (N1) 0004 precheck | APPROVE | `0004_generation_policy_guards.py:13-44`: ACCESS EXCLUSIVE lock, distinct (tenant, attempt) per binding+generation over receipts ∪ attempts, duplicate PROVIDER receipts; exact message; no mutation. Populated-0003 test failed before, passes after. |
| E2 (N2) id types | APPROVE | `openrouter_generation.py:151-166` validates before any set; list/dict/empty/null → INVALID_SNAPSHOT on both sides. L5 null id correctly outside the reconciled set. |
| E3 (N3) isolated tests | APPROVE | Mutation runs logged (trigger dropped → conflict accepted; forced DEAD → retry assertion fails). |
| E4 (N4) zero-row guard | APPROVE | `stg_price_policies.sql:19-34` `left join selected on true` + count check in the frozen guard. The test bypasses the manifest→policy FK and append-only trigger temporarily and restores them; defense in depth, since the FK already blocks this in production. |
| E5 (N5) E2E code SHA | APPROVE | All five manifests carry `sql_git_sha = f2d6832…`; dirty-tree check added. Baseline candidate digests unchanged across fresh DBs; MP-004 DIFFERENT exactly on the two declared facts, not publishable. |
| E6 NITs | recorded | P2.3/P2.4 receipt limitations. |

## Findings
- [NIT] Three tracked `_agent_ops` files (`IMPLEMENTATION_LOG.md`, `PROJECT_CONTEXT_CARD.md`,
  `archive/IMPLEMENTATION_LOG_2026-12.md`) are modified and unstaged. Commit them with explicit paths before the
  merge so `main` carries the session memory (records-only commit).

## Owner decisions needed
None for FIX3. G2 signoff is the owner's (see `G2_GATE_REVIEW.md`).

## Next
`gate G2` → `READY_FOR_OWNER_SIGNOFF`.
