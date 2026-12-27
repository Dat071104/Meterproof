# AG2 Gate Receipt — Track Atlas A2 Typed Tools, Versioned Evidence Retrieval, Adversarial Guards & Telemetry

**Gate status: PASS**
**A2 status: PASS**

> Signed `PASS` by Owner Dat on 2026-12-25 (`DEC-0039`), backed by Advisor verification and independent adversarial closure review (`WAVE-13_FIX1_REVIEW.md`: `Result: READY - APPROVED`, `0` BLOCKER, `0` MAJOR) at `64343ee` (code `2a7def6`). Scope remains offline `SYNTHETIC` verification (`USD 0`, zero LLM/OpenRouter/Docker/cloud calls; full `NI-1..NI-12` drills proceed in `A4`).

## Packet identity and binding

| Field | Value |
|---|---|
| Milestone / Gate | `A2` / `AG2` |
| Branch / Code commits | `dev/official-plan-v34` (local-only); schema commit `821fec115d6acb7288e0fab968f936c6b0841186`; A1 code commit `132b66454407574f0365ae8941e303a1e69803b4`; A2 code commit `2d60ca45fce5101214a254e4d97cc8127e079996`; **WAVE-13 FIX1 hardening code commit `2a7def62dbeec86335c3360ca9e660dab5c3e1db`**; receipts/docs commit follows locally |
| Origin | `SYNTHETIC` fixtures and synthetic malicious test strings only; zero `PRODUCTION`/`PILOT`/`SANDBOX` claims |
| Cost / Runtime posture | `USD 0`; offline only; zero Docker containers; zero network/API/LLM/cloud calls; zero paid calls; no `.env`/key reads |
| Scope / frozen Core | No changes to `core/**`, `services/**`, `pipelines/**`, `independent_oracle/**`, `infra/**`, `products/lite/**`, `docs/lite/**`, existing frozen Core/Lite schemas, `pyproject.toml`, `uv.lock`, or `.github/**` |
| Environment | Locked Python `3.13.9` (`.meterproof/wave11/venv/Scripts/python.exe`), `pytest 8.3.5`, `fastapi 0.165.0`, `httpx 0.29.0`, `jsonschema 4.23.0`, `mypy 1.19.1`, `ruff 0.17.3`, SQLite `3.51.0` |
| Subphase receipts | `A2.1_receipt.md`, `A2.2_receipt.md`, `A2.3_receipt.md`, `A2.4_receipt.md` |
| Design/assessment doc | `docs/atlas/A2_2_VERSIONED_EVIDENCE_RETRIEVAL.md` |
| Implementation | `products/atlas/{client,tools,policy,retrieval,security,telemetry,fallback}.py` (+ existing boundary `products/atlas/boundary.py`) |
| Tests / support | `tests/atlas/test_a2_tools_retrieval_security_telemetry.py` (25 tests), `tests/atlas/test_a2_non_interference.py` (1 test), `tests/atlas/a2_support.py`, shared `tests/atlas/support.py`; full `tests/atlas` `53 passed` |

## A2 subphase crosswalk

| Subphase | Evidence | Expected / observed | Negative controls / limitations | Status |
|---|---|---|---|---|
| A2.1 Typed 4-tool allowlist & fixed-path read client | `A2.1_receipt.md`; `products/atlas/{client,tools,policy}.py` | Base URL/path-segment validation; fixed GET-only `VerificationApiClient` routes; sanitized typed errors; closed exact `ALLOWED_ATLAS_TOOLS` registry; `ForbiddenToolError` before any IO; parameter validation rejects spoofed `tenant_id`/traversal; typed `ToolResult`; `get_metric` exact metric + 7-field binding + `source_tool=get_metric`; `get_evidence` builds/verifies capsule; `get_incident` forces non-billing tags; runtime `policy.py` closes review `r1`/`r2`/`r5` | All 9 forbidden tool names + extra/invalid args raise/reject with spy `calls == []`; timeout/500/429/400/bad JSON sanitized without token/body leakage; path traversal/percent/newline rejected; policy negative fixtures reject mixed-verdict `answer_text`, signed/currency/scientific/thousands numeric tokens, verdict laundering, forbidden phrases | Evidence complete; `IN_PROGRESS` |
| A2.2 Versioned evidence retrieval | `A2.2_receipt.md`; `products/atlas/retrieval.py`; `docs/atlas/A2_2_VERSIONED_EVIDENCE_RETRIEVAL.md` | Deterministic offline SQLite FTS5 over sanitized `RUNBOOK`/`APPROVED_INCIDENT`/`KPI_DOC`/`EVIDENCE_CAPSULE` chunks; all 9 required fields; ingest secret-pattern rejection; server-side bound-parameter tenant/origin isolation; query/top_k/budget bounds (`<=1000` chars/`1..10`/`16 KiB` default); `UNTRUSTED_DATA` wrapper + stable refs + live pointer status; explicit `NO_EVIDENCE` fallback | Secret texts (`sk-or-v1-*`, bearer, DSN, private key), digest mismatch, conflicting duplicate, control chars rejected; cross-tenant/foreign version/no-match -> `NO_EVIDENCE`; SQL/FTS metacharacter probe bounded; anonymous production excluded; budget truncation observed `total_bytes <= 1500`; assessment chooses FTS5 over pgvector with explicit lexical-only recall limitation | Evidence complete; `IN_PROGRESS` |
| A2.3 Adversarial injection, ID/tenant isolation & log redaction | `A2.3_receipt.md`; `products/atlas/security.py` | Untrusted-data delimiter framing; control/bidi stripping; delimiter/HTML neutralization; injection signal metadata; sentinel-safe redaction of bearer/key/DSN/headers/private keys in text, logs, args, exceptions, extra fields; fail-closed citation ref verifier | Malicious injection/control/bidi/delimiter fixture neutralized; log capture sentinel sweep zero leaks; fake/foreign/orphan/blank citations rejected | Evidence complete; `IN_PROGRESS` |
| A2.4 Metrics, budget/rate, circuit breaker, fallback & non-interference | `A2.4_receipt.md`; `products/atlas/{telemetry,fallback}.py`; `tests/atlas/test_a2_non_interference.py` | Bounded `ToolBudgetPolicy` (max calls `1..6`, token window, timeout, circuit threshold/reset, injectable clock); read-only `ToolMetricsCollector` JSON + Prometheus export; deterministic `ABSTAINED` fail-closed fallback with zero invented values; registry enforces budget/rate/circuit before IO; real in-process unmodified `verification_api` byte identity across Atlas disabled/enabled/failing conditions | Budget/rate/circuit zero-transport + counter assertions; sentinel sweep across results/telemetry/Prometheus; fallback redaction/no numeric values; in-process test asserts `verification_api` status `200` + bytes identical, pinned data unchanged, zero uncaught errors | Evidence complete; `IN_PROGRESS` |

## Verification at final WAVE-13 code commit `2d60ca45fce5101214a254e4d97cc8127e079996` and WAVE-13 FIX1 code commit `2a7def62dbeec86335c3360ca9e660dab5c3e1db`

- A2 failing-first: both A2 test files failed collection with exit `2` (`ModuleNotFoundError: products.atlas.client`) before implementation; pass-after both A2 files `19 passed in 1.21s`, exit `0`.
- WAVE-13 FIX1 failing-first at base `ae3d037`: targeted schema/A1/A2 probes `19 failed, 51 passed in 10.46s` (exit `1`); pass-after targeted three-file set `70 passed in 11.15s`; full battery `tests/atlas tests/contracts tests/unit/test_atlas_package_boundaries.py tests/unit/test_p6_claims_audit.py` `321 passed in 19.29s`; `tests/unit` `771 passed, 1 warning in 123.64s`; `tests/lite` `193 passed in 125.99s`; ruff check `All checks passed!`; ruff format --check `374 files already formatted`; mypy `no issues found in 352 source files`; `validate_overlay.py --target .` PASS; `check_adr_scores.py --root .` 9 ADRs PASS; `git diff --check` exit `0`; frozen-path diff empty; `check_repo_hygiene.py --root .` exit `1` only for pre-existing frozen `infra/compose/.env.example` (untouched; zero cache artifacts, no `.mypy_cache`/`__pycache__`).
- Original WAVE-13 full battery: `tests/atlas` `40 passed in 3.53s`; `tests/contracts` `180 passed in 2.81s`; `tests/unit` `771 passed, 1 warning in 72.63s`; `tests/lite` `193 passed in 96.11s`; ruff check `All checks passed!`; ruff format --check `374 files already formatted`; mypy `no issues found in 352 source files`; `validate_overlay.py --target .` PASS structural validation; `check_adr_scores.py --root .` 9 ADRs PASS; `git diff --check` exit `0`; frozen-path diff `f1b5304..2d60ca4 -- core services pipelines independent_oracle infra products/lite docs/lite pyproject.toml uv.lock .github` empty; `check_repo_hygiene.py --root .` exit `1` only for pre-existing tracked frozen `infra/compose/.env.example` matching `.env.*` (tracked since Core `454704f`, untouched by WAVE-13; workspace artifact scan clean after cache cleanup).
- All test fixtures are `SYNTHETIC`; no masked `PRODUCTION`/`PILOT`/`SANDBOX` claims; no secrets or private paths committed.

## Release-gate checklist (Signed PASS — `DEC-0039`, 2026-12-25)

- [x] All subphases have real, executed evidence linked to this commit and source version.
- [x] Negative/failure paths reported; no unsupported provider-source completeness or global accuracy claims.
- [x] Security, cost and scope check performed; agent and human review recorded.
- [x] **AG2 gate receipt** is `PASS` with authorized reviewer/signoff; not inferred from installing a scaffold.

## Honest limitations that stay visible

- A2 retrieval is lexical SQLite FTS5 only; no semantic/embedding recall is claimed. SQLite FTS5 vs pgvector assessment is documented, with pgvector rejected for A2 due offline cost/Core-coupling/non-determinism.
- Tools/retrieval/security/telemetry are tested offline with a spy MockTransport and synthetic fixtures; no real `verification_api` deployment, LangGraph/LLM runtime, or OpenRouter call exists yet (A3+).
- Non-interference evidence is local in-process ASGI with mocked read storage only; **multi-container Docker NI-1..NI-12 drills remain planned for A4** and are not claimed.
- Redaction/injection detection are deterministic regex defenses, not a guarantee against all obfuscation; no paid model/key read occurred.
- `check_repo_hygiene.py` reports pre-existing frozen `infra/compose/.env.example` matching `.env.*`; frozen path is intentionally not modified.
- `AG2` is signed `PASS` (`DEC-0039`, 2026-12-25) strictly for the offline `SYNTHETIC` A2 scope above; six non-blocking minor polish notes (`n1–n6` + `m13` in `WAVE-13_FIX1_REVIEW.md`) are queued for WAVE-15 hardening.

## Owner block

- **Decision:** PASS
- **Owner:** Dat
- **Signature:** Dat (explicit Owner signoff: `"Ký AG1 PASS, AG2 PASS, LG2 PASS, chạy tiếp WAVE-15 (Atlas A3–A4)"`, `DEC-0039`)
- **Date:** 2026-12-25
- **Advisor & Independent Review Basis:** Advisor verification (`321 passed`, `tests/atlas` `53 passed`, ruff/format/mypy/overlay/ADR/hygiene PASS, frozen Core/Lite diff empty) + Independent Read-Only Closure Review by `gemini-helium-xhigh` (`WAVE-13_FIX1_REVIEW.md`: `Result: READY - APPROVED`, `0` BLOCKER, `0` MAJOR) at `64343ee8efbaca1739f0ed0afba08f28ea038166` (code `2a7def62dbeec86335c3360ca9e660dab5c3e1db`).

**RESUME_POINT:** `AG2` signed `PASS` (`DEC-0039`); proceed to WAVE-15 (`A3–A4`) on local-only `dev/official-plan-v34`. Never push the internal branch without explicit Owner authorization.
