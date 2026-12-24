# ADVISOR REVIEW — G1C (non-zero provider cost evidence) — APPROVE

Reviewed: `g1/g1c-paid-cost-evidence` @ `e014bed` vs `9ca02dc`. Advisor, 2026-12-02.
Executor report: `D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\G1C_EXECUTION_REPORT.md`.
No secondary lane: diff is one new module (227 lines), one test file, `.gitattributes`, one fixture's bytes, docs.

## Checks I re-ran (scratch venv outside the repo, `uv run --locked`, at `e014bed`)
| Command | Result |
|---|---|
| `pytest -p no:cacheprovider tests/contracts tests/unit -q` | exit 0, **142 passed** (the 4 fresh-checkout failures are gone) |
| `ruff check --no-cache` / `ruff format --check` (infra core services tools tests independent_oracle pipelines) | exit 0 / 102 files formatted |
| `mypy infra core services tools tests` (MYPYPATH=tests/integration, two helpers excluded) | exit 0, 83 files |
| `validate_overlay.py`; `git status --short` | exit 0; clean |
Not re-run: the live provider calls (paid; accepted from the run record and account delta).

## Verdict
- **Spend guard** (`services/spike_app/g1c_paid.py:25-79`): paid mode needs all three flags; cap <= USD 0.10 and
  <= 6 requests; pre-call reservation + post-call settlement on provider total_cost; prompt <= 200 chars; free model with
  a non-zero price rejected; extra pricing dimensions rejected. Default path unchanged (env file cannot enable paid).
- **Secrets**: key reading is an allowlist of usage/limit fields (`key_usage.py:26-42`), no label/key; Gitleaks clean.
- **Evidence**: 3 paid `mistralai/mistral-nemo` generations at provider-stated USD 3.3e-7 each; 1 free control at 0;
  sum USD 0.00000099 equals the final account usage delta (posting lag observed and recorded). Spend <= cap.
- **Fixture pins**: root cause was a CRLF working copy hashed at P1; committed blob was LF. Fixed by marking the 11
  pinned files `-text` and committing the pinned bytes; no pin or manifest changed. Correct and minimal.

## Findings
- [MINOR] `g1c_paid.py:20` hard-codes an absolute Windows evidence path. Acceptable for a one-shot owner-local
  spike tool; do not reuse in Core.
- [NIT] Linkage is runner-attempt -> generation id (SANDBOX spike), not Core-ingested receipts; the receipt says so.

## Owner decisions needed
- Close the G1 condition "non-zero provider cost evidence": evidence is in `docs/gates/G1/G1C_receipt.md`. Only the
  owner changes the G1 status.
- Merge of this branch: after WAVE-05 (the P3 branch holds the same fixture with CRLF working bytes; merge order
  G1C -> P3 branch is conflict-free once WAVE-05 commits).

## Next
Owner decision on the G1 condition; advisor merges G1C into the P3 branch / main when authorized.
