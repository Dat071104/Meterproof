# Implementation Log Archive 2026-12

Rotated out of `IMPLEMENTATION_LOG.md`. Append-only; read only when the
retained window and the summary are not enough.

## 2026-11-20 — WAVE-02 final close-out verification (Codex)

At source SHA `78b129124c08d2fe4ece37cf922a2acd7c3c212f`, the external Python 3.13 environment passed the 14 contract/unit tests, Ruff check/format, mypy, overlay validator, repo hygiene and ADR score checks (all exit 0). Configured Gitleaks history and working-tree scans found no leaks; Docker project-labelled container/volume queries were empty; ignore probes and `git diff --check` passed, and Git status was clean. The initial pytest attempt used an empty auto-created repo `.venv` and exited 2 because pytest was absent; rerun with the recorded external venv passed, and the generated scaffold was removed. Details are in `docs/gates/G0/P0.4_receipt.md`. No gate status changed.

## 2026-11-20 — WAVE-02 review and G0 gate review (advisor, Claude Code)

Re-ran in an external uv venv (scratchpad):
- locked sync: Python 3.13.2, dbt 1.11.17 with postgres 1.11.0;
- ruff check and format, mypy;
- 14 tests;
- validator, hygiene, ADR checker, `git diff --check`: all exit 0;
- pack manifest 145/145;
- pinned gitleaks with the A1-6 config: history and working tree clean; both negative controls detected.

The WAVE-01 adversarial probe now rejects every C1–C5 mutant. It found one new gap, C6: `VERIFIED` with `policy_version = null` is accepted, contrary to `DOMAIN_SPEC_v1.md:23`.

Verdicts:
- P0.2 FIX1: CHANGES_REQUESTED (C6);
- P0.3 FIX1: APPROVE;
- P0.4: APPROVE;
- G0 packet: approved as a draft;
- G0: NOT_READY (B1 = C6, B2 = GitHub CI after the owner push).

Wrote `docs/ops/reviews/WAVE-02_REVIEW.md`, `docs/ops/reviews/G0_GATE_REVIEW.md` and `docs/ops/prompts/WAVE-02_FIX1_CODEX.md`, plus a P0.md Reviewer note and RISK-0013. One probe run created a repo-local `.venv`; I removed it and hygiene is back to 0. No gate status changed.

## 2026-11-20 — WAVE-02 FIX1 C6 (Codex)

At the `f1d28e5` schema baseline, added N34 with a VERIFIED decision, `comparison_status = EQUAL`, `published_eligible = false`, and `policy_version = null`. The direct Draft202012Validator probe accepted N34; the pre-fix contract/unit run exited 1 as expected (13 passed, the negative-fixture test failed only on N34). Commit 1 (`d491345`) was docs-only, so the schema used for the baseline probe was unchanged from `f1d28e5`.

Added exactly one top-level `allOf` condition requiring a non-empty string `policy_version` when `business_verdict = VERIFIED`; no schema field, type, required list, or existing rule changed. The post-fix probe rejected N34 with validator `type` at `policy_version`; `pytest tests/contracts tests/unit` passed 14 tests. F1–F3 fixture paths are unchanged in the diff against `f1d28e5`, and the unit suite passed. RISK-0011 now says `Closes on merge`; P0.2 receipt, changelog, project resume point, and P0 resume point record C6 and the owner next step.

All Python checks used the external locked environment and uv cache in offline mode. Ruff check and format, mypy, overlay validation, repo hygiene and ADR score checks exited 0; `git diff --check` exited 0; no repository-local `.venv` was created. No Docker, network, push, merge, or gate signature was used.

## 2026-11-21 — WAVE-02 FIX1 C6 presence refinement (Codex)

A post-Commit-2 probe removed `policy_version` from the otherwise valid VERIFIED N34 instance and found it was still accepted: JSON Schema `properties` does not require presence. Refined the same new `if/then` rule with `then.required: ["policy_version"]`; the top-level required list, all existing rules and the single N34 fixture are unchanged. The direct omitted-property probe now rejects with validator `required`; the 14 contract/unit tests and the complete offline check set pass again. This preserves the one-rule/one-fixture scope and makes the “must carry” requirement true for both null and absent values. No G0 status or owner authorization changed.

## 2026-11-21 — FIX1 re-check, owner P1 decisions, WAVE-03/04 orders (advisor, Claude Code)

**FIX1 re-check** (`7441ad6`):
- 14 tests pass;
- the probe rejects `VERIFIED` with a null or missing `policy_version`;
- G0 blocker B1 is closed. B2, the green CI after the owner push, remains.

**Owner decisions recorded:**
- DEC-0013: OPEN-Q-1 default confirmed;
- DEC-0014: OpenRouter free variants only, USD 0, 150-call cap, key file outside the repository;
- DEC-0015: WAVE-03/04 shape, verifier subagents with a 3-round verify loop, isolated P1.4 writers.

**Checks before writing:**
- the live `/api/v1/models` listing (2026-11-21) shows 12 `:free` models, including the owner's preferred IDs, with zero prompt and completion pricing;
- openrouter.ai answers from this host.

**Files written:**
- `docs/ops/prompts/WAVE-03_P1.1-G1_CODEX.md`;
- `docs/ops/prompts/WAVE-04_P2.1-G2_CODEX.md` (gated on G1);
- Reviewer notes in P1.md and P2.md;
- the G0 gate review update;
- `D:\DATA_ENGINEER\METERPROOF\.meterproof\openrouter.env` with an empty key line, outside the repository.

No gate status changed.

## 2026-11-21 — WAVE-03 Step 0 G0 closeout (Codex)

**Base / branch:** `main` and `origin/main` agreed at `26bb7642da50c3a89c223267a80e392fbe530931`; created `p1/wave-03-p1.1-g1`. Commit A `d724a60` contains exactly the eight advisor-authored paths in the work order; Commit B `d3e22e0` records the G0 closeout. The signed G0 owner block records Dat, 2026-11-21, PASS, and acceptance of ADR-001..006.

**Changes:** ADR-001..006 status lines now say `Accepted (owner, G0; 2026-11-21)`; P0 is marked PASS with receipt and CI evidence; P1/G1 is IN_PROGRESS with USD 0, OpenRouter free-only and 150-call budget; RISK-0008 and RISK-0011 are closed as merged. `milestones.json` P0 remains IN_PROGRESS because the validator permits it and does not require status equality with the card. Updated PROJECT_STATUS, PROJECT_CONTEXT_CARD, SESSION_BRIEF and CURRENT_TASK. Rotated the implementation log per SESSION_PROTOCOL: four older entries moved to the November archive, ten retained in the active log.

### Verification rounds

| Round | Checks and results | Failure / fix | Result |
|---|---|---|---|
| 1 | `uv run --locked --offline python tools/meterproof/validate_overlay.py --target .` -> 0; hygiene -> 0; `uv run --locked --offline pytest -p no:cacheprovider tests/contracts tests/unit -q` -> 2 (`pytest` unavailable); `git diff --check` -> 0. | The new external environment had not been synced. A locked offline sync using the empty task cache returned 1 because the locked Ruff wheel was absent. | EVIDENCE_GAP; no project test failure observed. |
| Fix | `uv sync --locked --offline --all-groups` with the existing external uv cache -> 0; installed 68 locked packages from cache, no network. | Set the external UV cache to the already populated host cache. No dependency or lockfile change. | Environment ready. |
| 2 | Validator -> 0; hygiene -> 0; contract/unit suite -> 0 (14 passed); `git diff --check` -> 0. | None. | Root checks pass. |
| Verifier | Independent `tester` reran all four checks -> 0; verified branch base, allowed paths, G0 owner block, ADR statuses, P0 card, and registry/card validator behavior. | None. | PASS. |
| 3 | After durable record updates: validator -> 0; hygiene -> 0; contract/unit suite -> 0 (14 passed); `git diff --check` -> 0; claims scan -> 0 with 12 qualified/process hits; temporary negative control -> expected match; pinned gitleaks -> 0. | Corrected the self-review audit count from the initial document-only scan to the full changed-doc/ops scope. | Root checks pass. |
| Verifier 3 | Independent `tester` reran all four checks -> 0 and confirmed the final 12-hit list, scope, records, and negative-control report. | None. | PASS. |

### Claims audit

WAVE-01 §2.7 pattern over the changed Step 0 documentation and authorized ops records found 12 hits, all qualified requirements, historical audit text, risk statements or explicit limitations; no unqualified product claim. Grouped hits: ADR-004:40 and ADR-005:38 (runtime/deployment limitations); ADR-006:40 (local-only limitation); ADR-002:22,33 (external-source scope limits); P0.md:35, P1.md:41 and P2.md:35 (acceptance restrictions); IMPLEMENTATION_LOG.md:710,716,791 (historical audit/design notes) and 958 (this audit/self-review's process wording). No edits were needed. The same pattern found its expected temporary negative-control line (exit 0); the temp file was removed.

### Self-review

| Check | Evidence / outcome |
|---|---|
| S1 Scope | `git status --short` before and after; only Step 0 paths, authorized advisor paths, and SESSION_PROTOCOL log-rotation outputs. No source, schema, pack skill, `.agents`, `.claude` or `.codex` edits. |
| S2 Evidence realism | Every command/result above is from this run; initial environment failure is reported, then the offline cache fix and passing rerun. No negative control is represented as passing before its observed match. |
| S3 Invariants | No business transformation or schema changed; owner-signed G0 evidence is the authority for the P0 status update. Registry/card divergence is explicitly allowed by the validator. |
| S4 Independence | No reducer, oracle, comparator or business rule was changed. |
| S5 Claims | Twelve changed-document hits are classified above; no unsupported exactly-once, completeness, global accuracy, real-invoice or savings claim was added. |
| S6 Hygiene | Hygiene exit 0 (369 tracked files, zero filesystem artifact findings); pinned gitleaks working-tree scan exit 0, about 1.82 MB scanned, no leaks. No key-file read. |
| S7 Records | Step 0 status, evidence, verification rounds, claims audit, limitations and resume point are recorded in this entry, PROJECT_STATUS and session memory. |
| S8 Reproducibility | Root reran acceptance commands in fresh shell invocations with the same exit codes and 14-test result; bookkeeping has no output digest. |

**Residual inconsistency:** `docs/gates/G0/G0_GATE_RECEIPT.md` lines 16–49 still contain old pending/Proposed draft statements that conflict with the later signed owner block at lines 65–75. The receipt is outside Step 0 scope; the issue is recorded in PROJECT_STATUS for advisor reconciliation. This does not negate the explicit owner block checkpoint, which the independent verifier confirmed.

**Cost / provider use:** USD 0; OpenRouter request use 0 / 150; no provider call or key-file read. Docker was used only for the pinned local gitleaks scan. No source-code or schema changes.

## 2026-11-21 — WAVE-03 P1.1 auth preflight STOP

**Branch / source:** `p1/wave-03-p1.1-g1`; live preflight ran from `e2dd3cd`. Current code includes `aad1499`, which preserves missing usage readings as unknown. Owner G1 decision remains exactly `CONDITIONAL_GO; conditions: non-zero provider cost evidence (paid run or owner export) before P3; conditions do not block P2`.

**Observed:** `uv run --locked --offline python -m services.spike_app.live_run` exited 4 (`STOP_PROVIDER_GUARD`). The external request ledger shows one dispatch to `/api/v1/key` and HTTP 401; no `/models`, `/chat/completions`, or `/generation` request. Request use is 1/150. Summary readings before/after are null, so usage delta is UNDETERMINED; its pre-fix `usage_delta:false` default is not evidence of zero. No model-inference request was sent. P1.1 live checkpoint verifier and P1.2 have not started. Receipt: `docs/gates/G1/P1.1_receipt.md`.

**Post-fix offline checks:** scoped contracts/unit/spike-app suite 34 passed; Ruff check and format, mypy (11 source files), overlay validator and pinned Gitleaks directory scan passed. Hygiene exited 1 on generated `.mypy_cache/`. An initial `uv run` without external `UV_PROJECT_ENVIRONMENT` created repo-local `.venv/` and exited 1 because pytest was absent. The external locked environment synced offline successfully and the rerun passed. Automatic approval review rejected `Remove-Item` for `.venv/` with “blocked by policy”; `.venv/` remains. `git diff --check` and closure check are pending after record writes.

**Claims audit:** WAVE-01 §2.7 pattern over the updated P1.1 receipt, P1 card, PROJECT_STATUS and session memory found 3 hits; all are acceptance restrictions or explicit limitations. No unqualified product claim was added. Gitleaks `dir` scan exited 0 with no leaks. No P2 work, provider inference, key value, auth header, prompt or completion data was written.

**Resume:** owner verifies local credential validity/authorization and replies `KEY READY` without sharing the key; owner removes generated `.venv/` and `.mypy_cache/`; then rerun P1.1 preflight and complete its verifier checkpoint before P1.2. No local commit is made for this partial STOP packet.

## 2026-11-21 — P1.1 package-mode retry STOP; G1 decision withdrawn

**Owner update:** Dat said the local key was replaced and replied `KEY READY`, requested the package-mode P1.1 live preflight with external `UV_PROJECT_ENVIRONMENT`, ordered deletion of the prior zero-observation snapshot, and withdrew the earlier G1 `CONDITIONAL_GO`. At B2, the owner requires a pause and a fresh choice from the runner's exact four reply forms.

**Observed:** Ran `$env:UV_PROJECT_ENVIRONMENT='D:\DATA_ENGINEER\METERPROOF\.meterproof\venvs\meterproof-p1'; uv run --locked --offline python -m services.spike_app.live_run` from the repository root on `aad1499`. Stdout status was `STOP_PROVIDER_GUARD`; tool invocation exited 1. The external summary `summary_p1_1_0ad535ad20c0421caf54a98fa0df3a31.json` shows request count 2/150, zero cases/models, null key readings and delta. Ledger attempt 2 dispatched `/api/v1/key` and received 401. No model-list/chat/generation request or inference occurred; usage delta remains UNDETERMINED.

**Artifact handling:** Deleted the prior zero-observation fixture and manifest before retry, then deleted the new zero-observation fixture and manifest after this retry also stopped. `tests/fixtures/p1_sandbox/` retains no snapshot evidence. No provider payload or key value was opened or printed by the executor; the authorized spike client alone loaded the local credential.

**Hygiene:** Despite the owner's report, `.venv/` and `.mypy_cache/` still exist under the repository path; hygiene reports `.mypy_cache/`. The earlier recursive `.venv/` deletion was blocked by automatic approval review, so no further deletion attempt was made. P1.1 verifier checkpoint and P1.2 remain unstarted.

**Resume:** Stop further provider attempts until the owner resolves the repeated 401 and confirms readiness again; remove the still-present `.venv/` and `.mypy_cache/`. The previous G1 decision is withdrawn. At B2, pause and ask for a fresh decision using the runner's exact forms. No local commit is made for this STOP update.

**Final stop-packet checks:** overlay validator exit 0; pinned Gitleaks directory scan exit 0 with no leaks (~13.40 MB); hygiene exit 1 on `.mypy_cache/`; `git diff --check` exit 0 with line-ending normalization warnings only. `closure_check.py --compact` exited 0; CURRENT_TASK and SESSION_BRIEF were confirmed updated, DECISION_LOG is not needed because no new trade-off was made, and REPO_MAP is not needed because no code changed.

**Owner-resume precheck:** On the owner's new `KEY READY`, Git status showed only the expected uncommitted stop records and the ledger remained 2/150. `Test-Path` still returned true for repo `.venv/` and `.mypy_cache/`; the required hygiene command exited 1 on `.mypy_cache/`. Per the owner's explicit gate, the pending single live retry was not run, and no provider request was added. Resume after hygiene exits 0.

**Live retry after corrected key and cleanup:** Owner verified the missing `sk-or-` prefix was fixed and removed `.venv/` and `.mypy_cache/`. Recheck: Git status contained expected uncommitted records; hygiene exit 0 with zero filesystem findings; request use 2/150. An initial `uv run` failed before Python/provider execution because its default uv interpreter cache under sandboxed C: was unwritable; no request was made. With external `UV_CACHE_DIR` and `UV_PROJECT_ENVIRONMENT`, the single package-mode run passed `/api/v1/key` (200), read `/api/v1/models` (200), and read key usage again (200). Request use is 5/150. The 11 live `:free` candidates had prompt/completion zero but `pricing.request` null, so the client returned `NO_FREE_MODEL_ALLOWLIST` and selected none. No chat, generation, or L1–L4 call ran. Account usage was 0.252502529 before/after (`usage_delta:false`, no changed fields); no per-model cost is inferred. The zero-observation snapshot and manifest were deleted. RISK-0014 is closed; RISK-0015 records the empty allowlist. P1.1 verifier/checkpoint, commit, and P1.2 are not reached. G1 decision remains withdrawn; at B2 ask the four exact forms.

**Post-run checks:** `check_repo_hygiene.py` exit 0 with zero filesystem findings; overlay validator exit 0; `git diff --check` exit 0 (CRLF normalization warnings only); final pinned Gitleaks directory scan exit 0, no leaks, ~2.09 MB. Claims audit found 10 qualified/process/historical hits. `closure_check.py --compact` exit 0; CURRENT_TASK and SESSION_BRIEF confirmed updated; DECISION_LOG not needed (no new trade-off); REPO_MAP not needed (no code changes).

## 2026-11-21 — WAVE-03 P1.1 amended checkpoint PASS

**Amendment and code:** Amendment 01 is committed at `5cc589d`; P1.1 stop records at `ac43061`; A1-1 guard and tests at `03fddaf`; generation-source sanitizer fix at `97fdecb`. The A1-1 old-rule baseline had 6 expected failures (N-P1-c..g plus sorted fallback). Post-fix root suite: 41 passed; Ruff check/format, external-cache mypy, validator and hygiene pass. Independent A1-1 and full P1.1 tester checkpoints PASS.

**Live evidence:** Amended P1.1 package session completed L1–L4 with total request use 32/150. Nine success generation IDs have documented `response_header:X-Generation-Id` provenance and remain linked to logical/attempt IDs; L2 produced two success attempts per logical request; all 3 L3 timeouts remain UNKNOWN_PROVIDER_OUTCOME; L4 produced 2 stream cuts with generation IDs. Key usage was `0.252502529` before and after, delta 0. The sanitized snapshot is SANDBOX/SANITIZED, 11 candidates, 12 allowlist snapshots, 24 event records; its manifest matches. Gitleaks directory scan found no leaks. No prompt/completion text or key value was printed or committed.

**A1-5 and resume:** The two earlier 401 preflights had missing before/after usage readings, so their deltas remain UNDETERMINED; criterion A1-5(e) cannot be counted as zero. At B2, pause unless owner evidence resolves this and all other A1-5 criteria have paths. After committing the P1.1 receipt/snapshot/status packet, continue P1.2 generation lookups for all nine IDs and L5 under key checks and the request cap. No P2 before the B2 A1-5 rule authorizes it.
