# G1C — Close the G1 condition with a capped paid run (Codex work order)

Advisor, 2026-12-02. Owner (Dat) authorized a capped paid run, preferring free OpenRouter models, and CONFIRMED the
USD 0.10 cap and dispatch ("its ok, confirm, do it please"). Runs in its own worktree in parallel with WAVE-05 (P3);
paths are disjoint by construction (see Out of scope).

Why free models alone cannot close it: the G1 receipt shows nine free-tier generations with provider-stated
`total_cost = 0`. The condition is "non-zero provider cost evidence". Free calls are the zero-cost control; at least
one call on a paid model is required. Today the client hard-forces `free_only=True` and `max_spend_usd=0`
(`services/spike_app/client_config.py:78-83`, `live_run.py:44`, `openrouter_client.py:125,146`). That fail-closed
default must stay.

```text
@start-here Execute METERPROOF G1C exactly as written below.
# G1C — non-zero provider cost evidence (Codex work order)
Worktree: C:\Users\ADMIN\orca\workspaces\Meterproof\g1c-paid-cost
Branch: g1/g1c-paid-cost-evidence, created from 9ca02dc (P3 branch head at dispatch). Executor: gpt-6.1-sol, medium.
START STATE: HEAD 9ca02dc; uncommitted = exactly this order file (plus ignored _agent_ops session files). Commit it
first: "docs(advisor): G1C paid cost order". Anything else -> STOP.

PARALLEL-LANE RULES (WAVE-05 is running in D:\DATA_ENGINEER\METERPROOF\Meterproof at the same time)
- Never touch the D: checkout, its branch, or Docker. Run NO docker / compose / integration DB tests (container names
  would collide with WAVE-05). Offline tests only.
- Do NOT edit docs/ops/PROJECT_STATUS.md, docs/milestones/**, or tracked ai-agent-workspace-pack/_agent_ops/** files.
  Put the cost-ledger line and implementation-log entry text in your execution report; the advisor merges records.

COST AUTHORIZATION (owner, 2026-12-02)
- Hard cap USD 0.10 total for this order; at most 6 paid chat requests plus up to 6 free (":free") requests.
- Paid model: the cheapest paid OpenRouter chat model in the models endpoint at run time (prompt and completion price
  > 0, preferably <= USD 1 per million tokens). max_tokens <= 32; synthetic prompt only.
- Pre-flight estimate (price x worst-case tokens x requests) must be <= USD 0.02; else STOP.
- 402 / insufficient credit, a price > 0 on a model claimed free, or any cumulative amount over the cap -> STOP at once,
  record it, never retry with another paid model.

SECRETS
- D:\DATA_ENGINEER\METERPROOF\.meterproof\openrouter.env is read only by the client loader. Never print, cat, copy,
  log, diff or commit its contents or the key; do not edit it. Paid opt-in comes from CLI flags only.
- No real prompts or personal data. Raw provider bodies stay under D:\DATA_ENGINEER\METERPROOF\.meterproof\ (outside
  git); commit only hashed ids and numbers.

CODE (minimal, test-first; In scope: services/spike_app/**, tools/meterproof/p1_spike.py only if needed,
tests/unit/test_openrouter_client.py and new tests/unit/test_g1c_*.py, docs/gates/G1/G1C_receipt.md,
docs/gates/G1/G1_GATE_RECEIPT.md (append-only evidence section), docs/ops/prompts/G1C_PAID_COST_CODEX.md)
1. Explicit paid opt-in, e.g. `--allow-paid --max-spend-usd 0.10 --max-paid-requests 6`. Missing any flag -> behavior
   unchanged (free only, spend 0). The env file alone can never enable paid mode; a cap above 0.10 is rejected.
2. Before each paid call: cumulative cost + this call's worst-case estimate (models-endpoint prices) <= cap, else stop.
   After each call fetch generation metadata and add provider-stated total_cost; stop if the cap is exceeded.
3. Unit tests: default free-only; partial flags rejected; cap breach stops BEFORE the call; free model with price > 0
   rejected; key absent from errors/repr/logs (reuse the redaction tests). Show each new test failing first.

RUN
- Read account usage/credit before and after if the endpoint is available; record the delta.
- 2-3 free calls (control, expect total_cost 0), then 2-6 paid calls on one paid model.
- Per generation: sha256 prefix of the generation id, model id, prices used, tokens, provider-stated total_cost,
  latency, and linkage to its attempt/receipt via the existing P1 evidence format.
- Expected: >= 1 generation with provider-stated total_cost > 0; sum vs account delta within rounding (or say why
  not comparable); every paid generation linked; total spend <= USD 0.10.

OUT OF SCOPE: core/**, infra/db/**, pipelines/**, independent_oracle/**, services/{ingestion_api,durable_worker,
publication,verification_api}/**, frozen v1 contracts, migrations, any P3 file.

EVIDENCE / FINISH
- docs/gates/G1/G1C_receipt.md: commands, model ids, prices, requests used, total USD spent, per-generation costs,
  account delta, limitations. Wording "condition evidence recorded"; never PASS, never change G1 Status (owner closes).
- Append a "G1 condition evidence (G1C)" section to G1_GATE_RECEIPT.md linking the receipt.
- Checks: offline contract+unit tests, ruff check, ruff format --check, mypy, validate_overlay, check_repo_hygiene,
  Gitleaks on the branch diff. Record exit codes and log paths.
- Report: D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\G1C_EXECUTION_REPORT.md (include the ledger and log text).
STOP AND ASK if: cap/request count would be exceeded; credit missing; paid opt-in would need an env-file edit; any
out-of-scope path would change.
Git: local commits with explicit paths; NO push, NO merge, NO branch other than this one.
```
