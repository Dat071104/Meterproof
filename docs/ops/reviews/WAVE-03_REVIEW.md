# ADVISOR REVIEW — WAVE-03 (P1.1–P1.4 + G1 packet)

Reviewed: branch `p1/wave-03-p1.1-g1` @ `3d9561d` vs `main` @ `26bb764` (diff `main...p1/wave-03-p1.1-g1`, 82 non-doc files).
Reviewer: Claude Code (advisor), 2026-12-02. Independent read-only lane: Gemini 4 Hydrogen (Lane C, Orca), every cited finding re-traced by the advisor at `6b30fe0` (the P2 tip, which contains this branch unchanged except R-D4 typing lines).
The G1 decision is already the owner's (`CONDITIONAL_GO`, 2026-11-22). This review does not revisit it; it records per-subphase verdicts so `p1` may be merged.

## Checks I re-ran (at `6b30fe0`, scratch venv outside the repo, `uv run --locked`)

| Command | Result |
|---|---|
| `python -m pytest -p no:cacheprovider tests/contracts tests/unit -q` | exit 0, 96 passed (includes all P1 unit/contract tests) |
| `ruff check --no-cache independent_oracle pipelines` | exit 0 |
| `ruff check` / `ruff format --check` on `infra core services tools tests` | exit 0 / exit 0 (83 files) |
| `mypy infra core services tools tests` (MYPYPATH=tests/integration, two helper modules excluded as in the receipt) | exit 0, 70 files |
| `tools/meterproof/validate_overlay.py` | exit 0 (structural only) |
| `check_repo_hygiene.py --root . --ops-folder ai-agent-workspace-pack/_agent_ops` | exit 0, 0 artifacts |
| `git status --short` before/after | clean |

Not re-run: live provider calls (never without owner), integration tests needing Docker.

## Verdicts

| Subphase | Verdict | Basis |
|---|---|---|
| P1.1 app instrumentation, L1–L4 | **APPROVE** | `X-Generation-Id` provenance, intent-before-dispatch fsync, call-cap counter incremented before every HTTP attempt incl. retries/streams, A1-1 free-only guard (`OpenRouterClient._is_zero_free_model`) all traced in code and tests. |
| P1.2 generation metadata + unknown register | **APPROVE** | 9/9 provider-stated `total_cost` "0" kept as Decimal text; L3/L5 stay `UNKNOWN_PROVIDER_OUTCOME`/404 → no cost inferred from aggregate usage (N-P1-c). |
| P1.3 frozen fixtures + expected outputs | **APPROVE** | Fixture commit `abf988f` precedes oracle `f13b6b1` and SQL `11ff1b7`; schema-valid; no secrets/prompts/PII in `tests/fixtures/p1_sandbox/**` (git grep). |
| P1.4 independent SQL / Python replay | **APPROVE (bounded)** | Oracle imports stdlib only; `test_oracle_import_guard.py` walks the AST at all scopes and proves failure on a planted import. Equivalence holds on the five frozen fixtures only — see W3-2. |
| G1 packet | **APPROVE with record fixes** | Claims are qualified (USD 0 free tier, A1-5(e) not met, cross-tenant collisions not exercised). Stale text listed in W3-4. |

## Findings

- [MINOR] `services/spike_app/live_run.py:225,284-295` — W3-1 — `key_before`/`key_after` with `usage: null` are not rejected (unlike `live_lookup.py:275,357`), so two null readings give `usage_delta: false` instead of a stop; a later post-session key-read cap overwrites an earlier `STOP_REQUEST_CAP` status. Cost guard (DEC-0014). Matters only if `live_run.py` is reused for the G1 paid-run condition before P3 → fixed in `WAVE-04_FIX2` item F11.
- [MINOR] `pipelines/sql_spike/reducer.sql:112-179,211,237,250-251` — W3-2 — outside the five P1.3 cases the spike reducer diverges from the oracle: empty in-scope invoice rows become `0.000000000000` instead of null; `source_event_id` is de-duplicated before the period/`as_known_at` filter; conflicting duplicates silently keep the earliest. INV-04/INV-06. Not reused by P2 (dbt is a separate implementation). Required: record in the P1.4 receipt limitations that the spike reducer is a G1-bounded artifact and must not be reused; no code change.
- [MINOR] `tools/meterproof/p1_spike.py:183,189,302,340,347` — W3-3 — M4 hard-codes `_DEFAULT_MANIFEST` instead of the `--manifest` argument; M2/M3 raw `business_verdict` is hard-coded `UNDETERMINED`. Default-path evidence is unaffected. Required: limitation line only.
- [MINOR] records — W3-4 — `docs/gates/G1/G1_GATE_RECEIPT.md` repeats `## Wave hygiene and claims audit` three times with different counts (428/47 vs 431/48), keeps "unsigned draft" in the title, "owner block below remains blank" (≈L48) and "Advisor gate review and owner decision are pending"; `SPIKE_DECISION.md` keeps "draft; owner decision field blank"/"BLANK — owner only" above the filled decision; `docs/gates/G1/P1.1_receipt.md:6` says `PASS — P1.1 subphase checkpoint` (subphase receipts never say PASS, ADVISOR_EXECUTOR_WORKFLOW). Required: de-duplicate and remove stale draft lines, keep history in one dated note → FIX2 item F10.
- [MINOR] `docs/milestones/milestones.json` — W3-5 — registry was never advanced: P0 `IN_PROGRESS` although G0 is owner-signed PASS; P1 `NOT_STARTED` although G1 is `CONDITIONAL_GO`. Required: P0 `PASS`, P1 `HUMAN_CONDITIONAL_GO` (validator accepts both; both gate receipts exist) → FIX2 item F10.

Independence: confirmed — oracle (stdlib only), SQL spike (plain SQL), no shared reducer. Hygiene: no keys, Authorization headers, prompts, completions, e-mails or personal data in tracked P1 artifacts; sanitizers are allow-list based.

## Owner decisions needed
None for WAVE-03. The G1 condition (non-zero provider cost evidence before P3) stays open.

## Next
Merge after G2 is signed: `p2/wave-04-p2.1-g2` contains this branch, so one fast-forward of `main` to the final P2 tip merges both in order. The W3 record fixes ride in `docs/ops/prompts/WAVE-04_FIX2_CODEX.md`.
