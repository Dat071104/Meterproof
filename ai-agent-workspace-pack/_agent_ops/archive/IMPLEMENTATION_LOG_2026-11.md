# Implementation Log Archive 2026-11

Rotated out of `IMPLEMENTATION_LOG.md`. Append-only; read only when the
retained window and the summary are not enough.

## 2026-11-20 — Advisor review WAVE-01 and WAVE-02 order (Claude Code, advisor)

### Date

`2026-11-20`

### Task ID

`not assigned (advisor session)`

### Phase / Task

`/meterproof-advisor review WAVE-01` + `next wave` (WAVE-02 = WAVE-01 fix-up + P0.4 + G0 gate packet)

### Files Touched

- `docs/ops/reviews/WAVE-01_REVIEW.md` (new), `docs/ops/prompts/WAVE-02_P0.4-G0_CODEX.md` (new)
- `docs/milestones/core/P0.md` (Reviewer note only)
- `ai-agent-workspace-pack/_agent_ops/DECISION_LOG.md` (DEC-0008–0010), `RISK_REGISTER.md` (RISK-0003/0008 updated, RISK-0011 added), this log

### What Changed / Evidence Produced

- Verdicts:
  - Step 0 / P0.1 is APPROVE.
  - P0.2 is CHANGES_REQUESTED. The verification decision accepts MISMATCH with a non-EQUAL comparison status; empty-string identities pass; money fields cross source authority; the cut applies only to invoices; `customer_charge` scale is unbounded.
  - P0.3 is CHANGES_REQUESTED. ADR-003/005 weighted totals are miscomputed, and the lineage/F1 trace mixes the two verdict axes.
- Owner decisions:
  - DEC-0008: comparison and business verdict are two axes; only EQUAL permits VERIFIED or MISMATCH.
  - DEC-0009: Apache-2.0.
  - DEC-0010: local Docker pulls and one full-lab measurement.
  - Bundle the fix as WAVE-02 Step 0.
- No source, schema or test file was edited by the advisor.

### Why

Contract v1 freezes when `p0/wave-01-p0.2-p0.3` merges; the gaps must close first (RISK-0011).

### Tests Run

```text
python tools/meterproof/validate_overlay.py -> exit 0
python ai-agent-workspace-pack/_agent_ops/tools/check_repo_hygiene.py --root . --ops-folder ai-agent-workspace-pack/_agent_ops -> exit 0 (324 tracked, 0 artifacts)
git diff --check main...HEAD -> exit 0
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 C:/Python313/python.exe -m pytest -p no:cacheprovider -q tests/contracts -> 8 passed (jsonschema 4.26.0, pytest 9.1.1); without the env var pytest crashed on a broken user-site dash plugin
claims-audit pattern (order 2.7) -> 76 hits, equal to the P0.3 receipt
scratchpad adversarial schema probe -> 17 contract-invalid mutants accepted
scratchpad ADR score recomputation -> ADR-003 A 3.00 (stated 3.30), C 4.15 (stated 3.60); ADR-005 B 2.85 (stated 2.95)
```

### Results

WAVE-01 partly approved. The merge of `p0/wave-01-p0.2-p0.3` waits for the WAVE-02 Step 0 re-review.

### Next Step

Owner pastes `docs/ops/prompts/WAVE-02_P0.4-G0_CODEX.md` into Codex; then `/meterproof-advisor review WAVE-02` and `/meterproof-advisor gate G0`.

## 2026-11-20 — WAVE-02 Step 0: WAVE-01 P0.2/P0.3 fix-up (Codex)

### Date

`2026-11-20`

### Task ID

`TASK-0004`

### Phase / Task

`WAVE-02 Step 0 — P0.2 contract v1 gaps and P0.3 ADR/lineage corrections`

### Files Touched

- `contracts/jsonschema/*.v1.schema.json`, `contracts/jsonschema/CHANGELOG.md`, `docs/contracts/DOMAIN_SPEC_v1.md`
- `tests/fixtures/contracts/negative/N21`–`N33`, `schema_examples.json`; `tests/contracts/test_contract_schemas.py`, `test_expected_facts.py`
- ADR-003/005 scores, `docs/architecture/LINEAGE_AND_TRACE.md`, `tools/meterproof/check_adr_scores.py`, `tests/unit/test_check_adr_scores.py`
- P0.2/P0.3 receipts, `_agent_ops/PROJECT_CONTEXT_CARD.md`, and this log

### What Changed / Evidence Produced

- Committed the six unchanged advisor paths as Commit A2 `231d9d72e1ed8c5e6879d00b061c21c1bb1c770c` on `p0/wave-01-p0.2-p0.3`.
- Wrote N21–N33 first; all 13 were accepted by schema copies from HEAD `706563c`, then rejected at their declared validator/path by the fixed schemas. No top-level schema fields or root required lists changed.
- Applied the source cut to every receipt before calculating facts and added an APP success-after-cut control. The five computed F1–F3 fact/verdict records match the saved baseline; F1–F3 fixture bytes are unchanged.
- Added a 115-line stdlib Decimal ADR scorer and two inline-table unit tests. Baseline identified only ADR-003/005 arithmetic errors; after correction all five tables pass and the chosen options remain ranked first.
- Updated the contract spec, changelog, lineage/F1 trace, and both P0.2/P0.3 receipts with controls, outputs and changed schema/fixture hashes.

### Tests Run

```text
uv run --no-project --python C:\Python313\python.exe --with jsonschema==4.23.0 --with rfc3339-validator==0.1.4 --with pytest==8.3.5 python -m pytest -p no:cacheprovider tests/contracts tests/unit -q -> 12 passed, exit 0 (Python 3.13.2; PYTEST_DISABLE_PLUGIN_AUTOLOAD=1; PYTHONDONTWRITEBYTECODE=1)
HEAD-706563c negative baseline N21-N33 -> all 13 accepted, exit 0; fixed-schema probe -> all 13 rejected at declared validator/path, exit 0
check_adr_scores.py baseline -> exit 1 for ADR-003/005 only; corrected tables -> exit 0 for ADR-001..005
validate_overlay.py -> exit 0; check_repo_hygiene.py -> exit 0 (326 tracked, 0 artifacts); git diff --check -> exit 0
F1-F3 computed fact snapshot comparison -> equal; F1/F2/F3 fixture bytes equal HEAD 706563c
```

### Results

The WAVE-01 fix-up checkpoint passes. P0.2 and P0.3 remain `IN_PROGRESS` pending advisor re-review; P0/G0 is not a PASS. No runtime pipeline, Docker lab, paid service, cloud, provider, push or merge was used in Step 0.

### Remaining Risks

- OPEN-Q-1 on unlinked billed provider records remains for G1/P1.2 owner confirmation.
- P0.4 has not begun; verify Docker Engine availability before its authorized image pulls.

### Next Step

Completed: refreshed the repo map for Commit C and D, verified Checkpoint 0, and created `p0/wave-02-p0.4-g0`.

## 2026-11-20 — WAVE-02 P0.4 partial execution and Amendment 01 STOP (Codex)

### Date

`2026-11-20`

### Task ID

`TASK-0004`

### Phase / Task

`WAVE-02 Step 1 — P0.4 local reproducibility and CI bootstrap; stopped at Step 1.4 under W2-D8`

### What Changed / Evidence Produced

- Applied owner-delegated Amendment 01 A1-1..A1-4: `artifacts` is NOT_PINNED and deferred to P3; dbt-core is constrained to 1.11.17 line; Gitleaks uses the maintainer Docker Hub image; GitHub reads use per-command address overrides with TLS verification.
- PyPI confirms dbt-core 1.11.17 and dbt-postgres 1.11.0 declare Python 3.13. `uv lock --upgrade` resolves 69 packages; locked sync exits 0; `uv run dbt --version` reports core 1.11.17 and postgres 1.11.0. Lock TOML scan: experimental parser absent; 0 sdist-only packages.
- Found unresolved D8 conflict: latest stable mypy 2.4.1 requires `pathspec>=1.0.0`; dbt-core 1.11.17 requires `pathspec<0.13`. Current lock selects mypy 1.19.1; the work order says not to pick a version that breaks a pin rule. Stopped before Step 1.5/1.6 pending owner direction.
- Gitleaks README confirms both official images; Docker Hub index digest `sha256:c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f` pulled and inspected (76,584,831 bytes). `git ls-remote` through the A1-4 override resolved checkout v7.0.1 and setup-uv v10.3.3 to the recorded SHAs.
- Added project scaffolding, Compose profiles, Alembic baseline and integration smoke, CI/runbook/ADR/pin manifest/P0.4 receipt. PostgreSQL 18 volume destination was corrected to `/var/lib/postgresql`; local test port override 55432 worked after Windows denied 54329.
- db/cdc/stream smoke passed; db migration smoke 2 passed; replica-WAL negative control exited 1. Every run was torn down; project container and volume counts were zero. Ruff check/format, partial non-dbt-group mypy, 12 contracts/unit tests, validator, ADR checker passed. Hygiene exit 0 in warning mode; the only artifact warning is the required `infra/compose/.env.example`.
- No Gitleaks negative control/scan, full-lab measurement, in-container Java check, clean offline clone, Step 2 G0 packet or Checkpoint 1 claim.

### Results / Next Step

P0.4 remains `IN_PROGRESS`, not passed. Wait for owner/advisor resolution of the latest-mypy/dbt pathspec conflict, then resume at Step 1.5 and continue sequentially. P0/G0 remains unsigned; no push or merge.

## 2026-11-20 — WAVE-02 Amendment A1-5 and Gitleaks STOP (Codex)

### Date

`2026-11-20`

### Task ID

`TASK-0004`

### Phase / Task

`WAVE-02 Step 1.5–1.6 — locked Python checks and secret scan`

### What Changed / Evidence Produced

- Owner authorized A1-5: pin mypy 1.19.1, the newest release resolving in the single lock with dbt-core 1.11.17; latest mypy 2.4.1 is rejected due `pathspec>=1.0.0` versus dbt-core's `pathspec<0.13`.
- `uv lock --upgrade` and `uv sync --locked --all-groups` exit 0 with 69 packages. Step 1.5 passes under Python 3.13.2: Ruff check/format, mypy, 12 contract/unit tests, validator, ADR scores, hygiene exit 0 in warning mode, and `git diff --check` all exit 0. The required `.env.example` is the only hygiene artifact warning.
- Gitleaks v8.30.1 version/help exits 0. Synthetic temporary Git repository negative control exits 1 as expected and its temporary directory was removed.
- Full repository history scan exits 1 with one finding. Redacted JSON/template metadata recovery did not return file/commit/rule fields; no matched value was retained or printed. This triggers the order's STOP. The working-tree scan and all later P0.4 steps were not run.

### Results / Next Step

P0.4 remains `IN_PROGRESS`; Checkpoint 1 is not passed. Await advisor/owner direction on the Gitleaks finding before continuing. No G0 packet, push, or merge.

## 2026-11-20 — Gitleaks finding metadata recovered (Codex)

The initial redacted JSON capture did not expose the report fields. A final metadata-only capture used the documented `--report-path -` with `--redact=100`. It confirmed: file `ai-agent-workspace-pack/PACK_MANIFEST.json`, commit `2b5f2031c27103fc7f098da6cf073ee3bd547a1a`, rule `generic-api-key`. No matched value was retained or printed. The WAVE-02 STOP remains; the working-tree scan and later P0.4 steps were not run.

## 2026-11-20 — WAVE-02 Amendment A1-6 clears the manifest digest false positive (Codex)

The advisor reviewed the Gitleaks history hit as a false positive: the 64-lowercase-hex value for `harness/TOKEN_RISK_MATRIX.md` is that file's SHA-256. Added the exact A1-6 `.gitleaks.toml` (default rules plus one AND allowlist for the exact PACK_MANIFEST path and 64-lowercase-hex secret shape); no manifest edit, history rewrite, fingerprint ignore or rule disable.

Reproduced with the pinned image: configured full-history scan exit 0/no leaks; configured working-tree scan exit 0/no leaks; temporary Git negative control exit 1 with exactly two expected findings—non-hex token under the manifest path (`github-pat`) and the same digest under `api_token` in `other.json` (`generic-api-key`). The digest matched the source file SHA-256. The temporary repo was deleted. Step 1.6 passes; resume at Step 1.7.

## 2026-11-20 — WAVE-02 P0.4 full profile footprint and Java 17 check (Codex)

The single `full` Compose profile (postgres, Kafka, Connect, Flink JM/TM; no object store) became healthy and passed the combined db/cdc/stream smoke. `docker stats --no-stream` summed to 2,365,555,999 bytes (~2.20 GiB) across the five Meterproof containers from rounded displayed values; unrelated `dataforge-postgres` (31.25 MiB) was excluded. Docker Desktop allocation is 8,171,610,112 bytes (~7.61 GiB). `docker system df` was unchanged before/after teardown. `down -v --remove-orphans` exited 0; project container/volume counts are 0. The pinned Maven/Temurin image's `java -version` reports 17.0.21; the host JDK was not used.

Next: finalize the runbook/receipt and local CI command ledger, read the tester-team skill, then commit the P0.4 artifacts and perform the no-hardlinks offline clean checkout.

## 2026-11-20 — WAVE-02 Step 1.13 clean-checkout hygiene STOP (Codex)

Created a fresh `--no-hardlinks` clone of branch `p0/wave-02-p0.4-g0` at `d5b2a1eed3de1865f0f832bc5abbe4038e4c6e64`, confirmed its Git status clean, and ran the DEV_BOOTSTRAP offline sequence with a fresh external venv and the existing external uv cache. Offline `uv sync` exited 0; Python 3.13.2, Ruff check/format, mypy, 12 contract/unit tests and the validator passed. The documented hygiene command exited 1 because the committed required `infra/compose/.env.example` matches the pack checker’s forbidden tracked `.env.*` pattern. The checker path is out of scope under the current order. The runbook sequence stopped there; ADR scoring, Compose config and db/migration smoke were not run in this clone. The clone and its unique venv were removed; no Meterproof containers/volumes were created.

P0.4 Checkpoint 1 is not passed. Await an amendment to allow a narrow exact-path checker exception or revise the required placeholder rule; then repeat Step 1.13 before Step 2.

## 2026-11-20 — WAVE-02 Step 1.13 clean offline checkout passes (Codex)

After the owner-authorized DEC-0012 exact-path exception for `infra/compose/.env.example`, created a fresh no-hardlinks clone of `p0/wave-02-p0.4-g0` at `aff1b2f8809b8d52349d8452767c3e96428cb4cd`. Followed `DEV_BOOTSTRAP.md` offline: locked sync exit 0, Python 3.13.2, Ruff check/format, mypy, 14 contract/unit tests, validator, hygiene, ADR score checks, Compose config for all four profiles, and db migration smoke (2 passed) all exit 0. Teardown exited 0; no project containers or volumes remained; clone Git status was clean. Removed the clone and its unique external venv. Checkpoint 1 passes; continue to Step 2.

## 2026-11-20 — WAVE-02 Step 2 G0 gate packet draft (Codex)

- Read the repo-hygiene and evidence skills plus the G0 receipt template; WAVE-01 §2.7 claims-audit pattern was run across 54 wave-changed text files (excluding prompts/reviews): 20 qualified/requirement/audit-reference hits across eight files, no unqualified factual product claims. The temporary negative control matched; it was removed.
- Whole-wave hygiene: tracked files checked, no forbidden paths, no generated artifact findings; `.gitignore` covers the project venv, Compose `.env` and Python caches. The only exact placeholder exception is `infra/compose/.env.example` under DEC-0012.
- Gitleaks full history and working tree scans both exit 0 under the pinned image and exact A1-6 config. The two negative controls still detect their expected findings. No provider/invoice data, paid service or cloud action.
- Drafted `docs/gates/G0/G0_GATE_RECEIPT.md` with P0.1–P0.4 evidence/review rows, release-gate items, proposed ADRs, open items, limitations, hygiene hit table, and blank owner signoff. Status remains in progress; no gate PASS claimed.

### Next Step

Commit the unsigned G0 packet and close-out records by explicit paths. Run closure_check and final local checks, then hand the branch to the advisor for WAVE-02 review.

## 2026-11-20 — WAVE-02 G0 packet committed (Codex)

Committed the unsigned G0 packet and close-out records in `c566c5e20e3a74a79006482f89d9327f179f08bd` (`docs(g0): draft G0 gate packet (unsigned)`). Updated the P0.4 receipt and project handoff with the commit SHA. The packet remains `IN_PROGRESS`; advisor review, owner signoff and GitHub CI remain pending.
