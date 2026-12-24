# ADVISOR REVIEW — WAVE-04 FIX2 (F1–F11, Amendments 01–02)

Reviewed: `p2/wave-04-p2.1-g2` @ `bc31858` (source commits `144732a`, `7d8d096`, `2803b77`, `24df7f3`; records
`ecd910b`, `bc31858`) vs FIX2 start `fbaf96a`. Reviewer: Claude Code (advisor), 2026-12-02. Secondary read-only lane:
GPT-6.1 Sol (Orca) on `144732a`/`7d8d096`; every finding below was re-traced by the advisor in code.
Executor report: `D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-04_FIX2_EXECUTION_REPORT.md`.

## Checks I re-ran (scratch venv outside the repo, `uv run --locked`, at `bc31858`)

| Command | Result |
|---|---|
| `python -m pytest -p no:cacheprovider tests/contracts tests/unit -q` | exit 0, **122 passed** (matches report) |
| `ruff check --no-cache` / `ruff format --check` on `infra core services tools tests` | exit 0 / exit 0, 93 files |
| `ruff check --no-cache independent_oracle pipelines` | exit 0 |
| `mypy infra core services tools tests` (MYPYPATH=tests/integration, two helpers excluded) | exit 0, 80 files |
| `validate_overlay.py`; `check_repo_hygiene.py` | exit 0 (structural only); exit 0, 0 artifacts |
| `git status --short` after | clean; zero meterproof containers/volumes |

Not re-run: Docker integration (63 passed + 1 optional skip, then the skip resolved), vertical-slice E2E, dbt
build, Gitleaks. Accepted from the executor's logs under `.meterproof/logs/` (failing-before and passing-after logs
named per F item in the report).

## Verdicts

| Item | Verdict | Notes |
|---|---|---|
| F1 (A1) generation → one attempt | **APPROVE** | API, worker, 0004 trigger share one advisory-lock key; both insert orders guarded; test-first logged. Test gap N3. |
| F2 (A2) canonical provider observation | **APPROVE** | 409 with zero writes; partial unique index; only `uq_provider_observation_generation` goes DEAD on attempt 1. Test gap N3. |
| F3 (A3) 0003 precheck | **APPROVE** | exact message; empty up/down/up. Related gap N1 on 0004. |
| F4 (A4) log hygiene | **APPROVE** | SHA-256 prefix + length at every API/worker site; no raw `source_event_id` found. |
| F5 (C1) unknown register / coverage reconciliation | **APPROVE** | exact set equality by `provider_attempt_id`; no silent COMPLETE. Error-code gap N2. |
| F6 (C5) invoice CSV negatives | **APPROVE** | BOM → `INVALID_CSV_ENCODING`; empty scope → `INVALID_CSV_ROW` (codes exist in `EXCEPTION_CODES.md:11-14`). |
| F7 (B1) price policy pinned | **APPROVE** | 0004 append-only trigger + `frozen_price_policy_guard` (numeric/timestamptz compare, NULL fails). Zero-row gap N4. |
| F8 (B3) correction policy (D7′) | **APPROVE** | one Python constant; one dbt var; drift unit test; row and sidecar both guarded. |
| F9 (B2) cross-binding generation ids | **APPROVE** | freezer rejects an admitted cut with one id under two bindings. |
| negative round_half_even ties | **APPROVE** | −1.245 → −1.24, −1.255 → −1.26. |
| F10 records | **APPROVE** | milestones P0 `PASS`, P1 `HUMAN_CONDITIONAL_GO`, P2 `IN_PROGRESS`; G1 receipt single audit section; P1.x receipts say "checkpoint passed — advisor APPROVE", never PASS. |
| F11 (W3-1) live_run fail-closed | **APPROVE** | null usage stops before/after; first `STOP_*` preserved. |
| Both STOPs (D7, D6) | correct | real preconditions, no invented values; amendments resolved them. |

## Findings (all MINOR — fixed in `WAVE-04_FIX3_CODEX.md` before the gate, so the signed evidence matches the merged code)

- **N1** `infra/db/versions/0004_generation_policy_guards.py:11-48` — upgrade creates INSERT-time guards but never checks
  existing rows. A populated 0003 database that already maps one binding+generation to two attempts (the A1 sequence
  through the old API) upgrades cleanly and keeps the violation. Pre-release (no populated DB exists), so MINOR, same
  treatment as A3/D8: precheck + populated test. (Sol rated MAJOR; downgraded for the same reason as A3.)
- **N2** `core/evidence/adapters/openrouter_generation.py:148-160` — `_reconcile_unknown_attempts` builds sets before
  type-checking: a list/dict `provider_attempt_id` raises `TypeError`, not `AdapterError(INVALID_SNAPSHOT)`. Still
  fail-closed; breaks the F5 error contract.
- **N3** `tests/integration/test_fix2_generation_guards.py:83`, `tests/integration/test_db_contract.py:621` — no test
  isolates `trg_attempt_receipt_generation_link` (receipt G→X first, then attempt Y with G, no provider_observation);
  dropping that trigger leaves every test green. No control proves a UniqueViolation on a *different* constraint
  stays retryable.
- **N4** `pipelines/dbt/models/staging/stg_price_policies.sql:15-31` — both guards sit in the select list over
  `manifest cross join validation cross join selected`. When no policy row matches, `selected` is empty, the model
  has zero rows, neither guard is evaluated, and `fct_customer_charge.sql:36` (inner join) silently drops every
  charge. Pre-existing since P2.4, but it defeats the guard FIX2 added. INV-06.
- **N5** `tests/e2e/test_p2_vertical_slice.py:51` — `SQL_CODE_SHA` is a hard-coded historical `a9fe257…`, so every
  frozen E2E manifest names code that is not the code under test (disclosed by the executor as a provenance
  limitation). Evidence rule: manifest must carry the real code SHA.

NITs (record only, no code): `--vars correction_window_policy=…` can override the dbt literal, but the freezer only
emits the constant, so only a hand-built row could exploit it; `docs/contracts/INVOICE_CSV_v1.md:40` does not link
`EXCEPTION_CODES.md`; two-connection race tests for the advisory lock are not present (logic verified by reading).

## What holds
Frozen scope unchanged vs `8fa979b` (`source_receipt.v1`, `replay_manifest.v1`, `schema_examples.json`, 0002,
`independent_oracle/**`, `pipelines/sql_spike/**`). Test-first evidence exists for F1–F11, with five
pre-fix-passing F6 checks honestly labelled as supplemental. Claims stay qualified (UNDETERMINED for the unknown
timeout, no CDC/Flink/CAS/global coverage claims). USD 0, no push/merge/branch.

## Owner decisions needed
None. FIX3 is local, USD 0, same branch.

## Next
Execute `docs/ops/prompts/WAVE-04_FIX3_CODEX.md`, then advisor `review WAVE-04-FIX3` (light) and `gate G2`.
