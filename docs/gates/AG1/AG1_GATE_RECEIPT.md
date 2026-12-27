# AG1 Gate Receipt — Track Atlas A1 Governed Analytics, Read-Only Dashboard, Evidence Graph & Scoped Access

**Gate status: PASS**
**A1 status: PASS**

> Signed `PASS` by Owner Dat on 2026-12-25 (`DEC-0039`), backed by Advisor verification and independent adversarial closure review (`WAVE-13_FIX1_REVIEW.md`: `Result: READY - APPROVED`, `0` BLOCKER, `0` MAJOR, `16/16` single-rule-isolated conditional schema mutations killed) at `64343ee` (code `2a7def6`). Scope remains offline `SYNTHETIC` in-process Python/ASGI verification (`USD 0`, zero Docker/cloud/LLM/Core-DB workload claimed).

## Packet identity and binding

| Field | Value |
|---|---|
| Milestone / Gate | `A1` / `AG1` |
| Branch / Code commits | `dev/official-plan-v34` (local-only); schema commit `821fec115d6acb7288e0fab968f936c6b0841186`; A1 code commit `132b66454407574f0365ae8941e303a1e69803b4`; final WAVE-13 code commit verified `2d60ca45fce5101214a254e4d97cc8127e079996`; **WAVE-13 FIX1 hardening code commit `2a7def62dbeec86335c3360ca9e660dab5c3e1db`**; docs commit follows locally |
| Origin | `SYNTHETIC` fixtures and synthetic test inputs only; zero `PRODUCTION`/`PILOT`/`SANDBOX` claims |
| Cost / Runtime posture | `USD 0`; offline only; zero Docker containers; zero network/API/LLM/cloud calls; zero paid calls |
| Scope / frozen Core | No changes to `core/**`, `services/**`, `pipelines/**`, `independent_oracle/**`, `infra/**`, `products/lite/**`, `docs/lite/**`, existing frozen Core/Lite schemas, `pyproject.toml`, `uv.lock`, or `.github/**` |
| Environment | Locked Python `3.13.9` (`.meterproof/wave11/venv/Scripts/python.exe`), `pytest 8.3.5`, `fastapi 0.165.0`, `httpx 0.29.0`, `jsonschema 4.23.0`, `mypy 1.19.1`, `ruff 0.17.3`, SQLite `3.51.0` |
| Subphase receipts | `A1.1_receipt.md`, `A1.2_receipt.md`, `A1.3_receipt.md`, `A1.4_receipt.md` |
| Architecture/evidence doc | `docs/atlas/A1_GOVERNED_ANALYTICS_AND_DASHBOARD.md` |
| Implementation | `products/atlas/{mart,dashboard,evidence_graph,auth,app,errors}.py`; additive schemas `contracts/jsonschema/atlas_report_metrics.v1.schema.json`, `contracts/jsonschema/atlas_evidence_capsule.v1.schema.json`; boundary `products/atlas/boundary.py` |
| Tests | `tests/atlas/test_a1_mart_dashboard_graph_access.py` (27 tests); `tests/contracts/test_atlas_v1_artifacts.py` (18 tests incl. 16/16 conditional rule mutations); `tests/unit/test_atlas_package_boundaries.py` (49 tests); fixtures `tests/fixtures/contracts/atlas_v1/` |

## A1 subphase crosswalk

| Subphase | Evidence | Expected / observed | Negative controls / limitations | Status |
|---|---|---|---|---|
| A1.1 Published-read KPI mart | `A1.1_receipt.md`; `products/atlas/mart.py`; schema `atlas_report_metrics.v1` | Schema-valid metrics doc; exact Decimal formatting (`.12f`/`.2f`); 18 canonical metric keys; all 8 `NOT_PROJECTED_IN_V1` locked `UNKNOWN`/`SOURCE_NOT_PROJECTED_IN_V1`; invoice null -> `UNKNOWN`/`INVOICE_ABSENT` (never `$0.00`); live pointer status/stale warning; tenant/version/manifest isolation; exact Decimal compare deltas only when both KNOWN; incident forced `UNPUBLISHED_NON_BILLING_EVIDENCE`/`published_eligible=false` | Negative fixtures reject zero-unknown, known-with-reason, wrong unit typing, claimed not-projected keys, missing/blank binding fields, cross-tenant payload; 16/16 conditional schema mutations killed | Evidence complete; `IN_PROGRESS` |
| A1.2 Interactive read-only dashboard | `A1.2_receipt.md`; `products/atlas/dashboard.py` | Pure HTML, `html.escape` on all dynamic fields, strict CSP meta+header, zero `<script>`, zero external URLs; overview/detail/compare/incident/trace content with invoice-absent phrase, margin note, `NOT_PROJECTED_IN_V1` panel, non-billing incident tags; XSS payload escaped | XSS tests; banned savings/refund/overcharge strings absent; zero external URL assertions; no browser/Docker runtime claimed | Evidence complete; `IN_PROGRESS` |
| A1.3 Drill-down evidence graph | `A1.3_receipt.md`; `products/atlas/evidence_graph.py`; schema `atlas_evidence_capsule.v1` | Schema-valid capsule with 7-field binding, typed nodes/edges (`KPI -> REPORT_VERSION -> COVERAGE_CUT -> SOURCE_REF`, `REPORT_VERSION -> POINTER_LINEAGE`), allowlisted `source_refs`, `SANITIZED_ALLOWLIST_ONLY_NO_RAW_PAYLOAD`; verifier passes valid capsule and fails closed on tamper | Forged node id, dangling edge, cross-tenant node, wrong expected tenant, raw payload/prompt injection, dead node, mismatched manifest, forged source ref all raise `EvidenceIntegrityError` | Evidence complete; `IN_PROGRESS` |
| A1.4 Access, auth, limits & performance | `A1.4_receipt.md`; `products/atlas/{auth,app,errors}.py` | GET-only routes (`405` + `Allow: GET`), strict security headers, server-side tenant auth, spoof header/query `400`, bounded filters/limit `400`, cross-tenant/missing `404`, oversized request `413`, sliding-window rate limit `429` + `Retry-After`, public demo `SYNTHETIC`-only; local synthetic `n=25` per endpoint p50/p95 recorded (disclosed as non-SLA) | Spoofing, non-GET on every concrete route, invalid filters/limits, cross-tenant ids, anonymous production access, rate burst, XSS; measurements are synthetic in-process ASGI only | Evidence complete; `IN_PROGRESS` |

## Verification at final WAVE-13 code commit `2d60ca45fce5101214a254e4d97cc8127e079996` and WAVE-13 FIX1 code commit `2a7def62dbeec86335c3360ca9e660dab5c3e1db`

- Targeted A1 failing-first: collection exit `2` (`ModuleNotFoundError: products.atlas.app`); pass-after A1 `21 passed in 5.25s`; final `tests/atlas` `40 passed in 3.53s`, exit `0`.
- WAVE-13 FIX1 failing-first at base `ae3d037`: targeted schema/A1/A2 probes `19 failed, 51 passed in 10.46s` (exit `1`); pass-after targeted three-file set `70 passed in 11.15s`; full battery `tests/atlas tests/contracts tests/unit/test_atlas_package_boundaries.py tests/unit/test_p6_claims_audit.py` `321 passed in 19.29s`; `tests/atlas` `53 passed`; `tests/unit` `771 passed, 1 warning in 123.64s`; `tests/lite` `193 passed in 125.99s`; ruff check `All checks passed!`; ruff format --check `374 files already formatted`; mypy `no issues found in 352 source files`; `validate_overlay.py --target .` PASS; `check_adr_scores.py --root .` 9 ADRs PASS; `git diff --check` exit `0`; frozen-path diff empty; `check_repo_hygiene.py --root .` exit `1` only for pre-existing frozen `infra/compose/.env.example` (tracked since Core `454704f`, untouched; zero cache artifacts, no `.mypy_cache`/`__pycache__`).
- Original WAVE-13 full battery: `tests/contracts` `180 passed in 2.81s`; `tests/unit` `771 passed, 1 warning in 72.63s`; `tests/lite` `193 passed in 96.11s`; ruff check `All checks passed!`; ruff format --check `374 files already formatted`; mypy `no issues found in 352 source files`; `validate_overlay.py --target .` PASS structural validation; `check_adr_scores.py --root .` 9 ADRs PASS; `git diff --check` exit `0`; frozen-path diff `f1b5304..2d60ca4 -- core services pipelines independent_oracle infra products/lite docs/lite pyproject.toml uv.lock .github` empty; `check_repo_hygiene.py --root .` exit `1` **only** for pre-existing tracked frozen `infra/compose/.env.example` matching `.env.*` (tracked since Core `454704f`, untouched by WAVE-13; workspace artifact scan clean after cache cleanup).
- Failing-first records exist for schemas (`14 failed` before schemas), boundary `r3/r4` (`15 failed, 34 passed` before hardening), and A1 module collection (`exit 2` before implementation).

## Release-gate checklist (Signed PASS — `DEC-0039`, 2026-12-25)

- [x] All subphases have real, executed evidence linked to this commit and source version.
- [x] Negative/failure paths reported; no unsupported provider-source completeness or global accuracy claims.
- [x] Security, cost and scope check performed; agent and human review recorded.
- [x] **AG1 gate receipt** is `PASS` with authorized reviewer/signoff; not inferred from installing a scaffold.

## Honest limitations that stay visible

- A1 evidence is offline, synthetic, in-process Python/ASGI evidence over `SYNTHETIC` fixtures; no Core database/dbt mart, no real `verification_api` HTTP deployment, no LangGraph/LLM call, no Docker/cloud run, and no production latency/accuracy claim.
- Microbenchmark p50/p95 values are local synthetic in-process observations only, not an SLA.
- Multi-container non-interference drills `NI-1`..`NI-12` remain planned for A4; A2 provides only an in-process byte-identity check.
- `check_repo_hygiene.py` reports pre-existing frozen `infra/compose/.env.example` matching `.env.*`; frozen path is intentionally not modified.
- `AG1` is signed `PASS` (`DEC-0039`, 2026-12-25) strictly for the offline `SYNTHETIC` A1 scope above; six non-blocking minor polish notes (`n1–n6` in `WAVE-13_FIX1_REVIEW.md`) are queued for WAVE-15 hardening.

## Owner block

- **Decision:** PASS
- **Owner:** Dat
- **Signature:** Dat (explicit Owner signoff: `"Ký AG1 PASS, AG2 PASS, LG2 PASS, chạy tiếp WAVE-15 (Atlas A3–A4)"`, `DEC-0039`)
- **Date:** 2026-12-25
- **Advisor & Independent Review Basis:** Advisor verification (`321 passed`, ruff/format/mypy/overlay/ADR/hygiene PASS, frozen Core/Lite diff empty) + Independent Read-Only Closure Review by `gemini-helium-xhigh` (`WAVE-13_FIX1_REVIEW.md`: `Result: READY - APPROVED`, `0` BLOCKER, `0` MAJOR, `16/16` conditional schema mutations killed) at `64343ee8efbaca1739f0ed0afba08f28ea038166` (code `2a7def62dbeec86335c3360ca9e660dab5c3e1db`).

**RESUME_POINT:** `AG1` signed `PASS` (`DEC-0039`); `A2` (`AG2`) signed `PASS`; proceed to WAVE-15 (`A3–A4`) on local-only `dev/official-plan-v34`. Never push the internal branch without explicit Owner authorization.
