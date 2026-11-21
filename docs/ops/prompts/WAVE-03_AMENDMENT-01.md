# WAVE-03 Amendment 01 — free-model guard and run-to-end handling

**Date:** 2026-11-21 · **Author:** advisor (Claude Code), applied with the owner's delegation ("run to the end of the runner")
**Applies to:** `docs/ops/prompts/WAVE-03_P1.1-G1_CODEX.md`, `docs/ops/prompts/WAVE-04_P2.1-G2_CODEX.md` and the runner `docs/ops/prompts/WAVE-03-04_RUN_TO_G2_CODEX.md`.
**Status:** in force. It overrides only the lines cited below. Every other rule, including every safety STOP, still applies.

## Advisor diagnosis

The third P1.1 live preflight (ledger attempts 3–5, all HTTP 200) returned `NO_FREE_MODEL_ALLOWLIST`. All 11 live `:free` candidates had `pricing.prompt = "0"`, `pricing.completion = "0"` and `pricing.request = null` (`docs/gates/G1/P1.1_receipt.md`, "Third live preflight").

The stop is caused by the order, not by a cost risk. W3-D1 required `pricing.request == "0"`, but OpenRouter's model schema treats `request` as optional, and its free variants publish `null` there. As written, W3-D1 could never select a model. The executor applied it correctly.

## A1-1 — W3-D1 allowlist rule (replaces "pricing.request ... equal \"0\"")

A model is on the allowlist only if all of the following hold:

1. Its ID ends with `:free`.
2. `pricing` is an object, and `pricing.prompt == "0"` and `pricing.completion == "0"`, exact strings.
3. `pricing.request` is the string `"0"`, JSON `null`, or absent. Any other value (for example `"0.0001"`, `0`, `""`) rejects the model.
4. Every other price field that is present in `pricing` (for example `image`, `web_search`, `internal_reasoning`, `input_cache_read`) is `"0"`, `null`, or absent. Any other value rejects the model.

The snapshot records the raw `request` value per model and a field `request_pricing_basis` set to `explicit_zero` or `null_or_absent`.

**Required tests** (added to `tests/unit/test_openrouter_client.py`; each must fail against the old code or the old rule as stated):
- N-P1-c: `request = null` with `:free` and zero prompt/completion → allowed.
- N-P1-d: `request = "0.0001"` → rejected, no HTTP.
- N-P1-e: `request = null` but the ID has no `:free` suffix → rejected.
- N-P1-f: `image = "0.002"` on a `:free` model → rejected.
- N-P1-g: `request` absent → allowed.

**The safety nets are unchanged:** `GET /api/v1/key` before and after every live session, with a STOP on any usage delta; the 150-call cap; at most 3 IDs per request; and the client refusing any ID outside the allowlist.

**Code scope:** `services/spike_app/openrouter_client.py` (`_is_zero_free_model`), `services/spike_app/live_run.py` (only if it applies the same rule), and the unit test file above. Commit message: `fix(p1.1): accept null request pricing on free variants (WAVE-03 A1-1)`.

## A1-2 — Model choice

If none of the owner's `METERPROOF_OPENROUTER_MODELS` survive A1-1, the client may use up to 3 allowlisted IDs from the live listing, sorted by ID. The executor records the choice in the receipt. This is not a STOP.

## A1-3 — Transient provider and tool problems are not STOPs

Handle each of these with the smallest fix, record it in the receipt and continue. Each attempt counts toward the cap.
- **HTTP 429/5xx or an upstream error from a free model:** use the client's bounded retry and then the next allowlisted model.
- **A free model that is unavailable or removed:** drop it from the list.
- **A local tool needs a writable path:** use `D:\DATA_ENGINEER\METERPROOF\.meterproof\` (uv cache, venv, mypy `--cache-dir`). Never a repo-local `.venv/` or `.mypy_cache/`. Before each hygiene check, confirm that neither exists.
- **Docker needs elevated permission for the pinned gitleaks image:** use it as before.

## A1-4 — Missing generation ID is a finding, not the end of the wave

If success responses carry no documented generation ID (header, stream chunk, or `/api/v1/generation`), record it as a G1 evidence finding with the raw sanitized observations. Mark the affected case UNDETERMINED, finish every other live and offline item of P1.1–P1.4, and continue to Phase B. This replaces "record it and STOP the live part" in the WAVE-03 STOP list. Correlation claims stay limited to what was observed.

## A1-5 — G1 owner decision rule (owner asked for no pause unless needed)

The owner pre-decides G1 **only if every criterion below is met**, with an evidence path for each in `G1_READINESS_SELF_CHECK.md`:
- (a) P1.1–P1.4 each have a receipt, a self-review table and a `tester` verifier PASS;
- (b) at least one live chat success where the provider generation ID came from a documented source and is linked to the `logical_request_id` and `provider_attempt_id`;
- (c) the timeout case is recorded as UNDETERMINED, never as success or failure;
- (d) all P1.4 mutations M1–M5 were caught and the controls behaved as W3-D11 states;
- (e) the key usage delta is 0 across every live session, and requests are ≤ 150.

If all criteria are met, the executor writes this verbatim at B2 and continues to Phase C without pausing:
`G1 DECISION: CONDITIONAL_GO; conditions: non-zero provider cost evidence (paid run or owner export) before P3; conditions do not block P2`
It records it in the G1 receipt owner block as "owner pre-decision rule WAVE-03 A1-5, applied by the executor; criteria (a)–(e) met: <paths>".

If any criterion is not met, including (b) when A1-4 applied, B2 pauses exactly as the runner states. The executor never picks HUMAN_GO or NO_GO itself.

## Unchanged hard STOPs

Any spend or usage delta; any non-free model dispatch; the cap reached; any agent reading the key file; a secret, prompt or personal data in tracked files; a conflict with the frozen contract v1; a fourth failed fix round in one subphase; a needed dependency, image, path or network call outside AUTHORIZATION. G2 stays unsigned (owner only).
