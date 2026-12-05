# Implementation Log / Nhat ky trien khai

Append-only. Add a new entry for each meaningful task or phase that produces
implementation, test, audit, gate, or verification evidence -- including a
negative result that changes the next action. A prompt need not name this file
for the entry to be required.

## Entry Template

### Date

`YYYY-MM-DD`

### Task ID

`TASK-0001` or `not assigned`

### Phase / Task

`<phase or task name>`

### Files Touched

- `<file path>`

### What Changed / Evidence Produced

- `<change, or evidence produced; say "no source change" for an audit-only task>`

### Why

`<reason>`

### Tests Run

```bash
<command>
```

### Results

`<pass/fail and evidence>`

### Bugs Found

- `<bug or none>`

### Root Cause

`<root cause if known>`

### Fix Applied

`<fix or none>`

### Git Commit

`<hash or not committed>`

### Push Result

`<pushed/not pushed/not applicable>`

### Remaining Risks

- `<risk>`

### Next Step

`<next concrete task>`

---

### Date

`2026-11-19`

### Task ID

`TASK-0001`

### Phase / Task

Repository bootstrap and advisor setup (pre-P0; not a gate)

### Files Touched

- Root: `README.md`, `.gitignore`, `.gitattributes`, `AGENTS.md` (repository notes section), `CLAUDE.md` (advisor role lines)
- Pack: embedded `ai-agent-workspace-pack/` (embed_pack.py, re-run from an LF clone per DEC-0005); `_agent_ops/` memory filled
- Overlay: installed 81 files; edited `docs/ops/PROJECT_STATUS.md`, `docs/milestones/core/P0.md` (Reviewer note), `tools/meterproof/validate_overlay.py`, `.github/workflows/meterproof-overlay-contracts.yml`
- New: `docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md`, `docs/ops/prompts/P0.1_CODEX.md`, `docs/research/OSS_REFERENCE_REGISTER.md`, `.claude/skills/meterproof-advisor/SKILL.md`

### What Changed / Evidence Produced

- Root commit created before embedding so the ownership stamp binds to a root commit.
- Pack embedded from clean source `d4df794` (145 files, fresh memory).
- Overlay package: 86/86 checksum entries matched; installer dry run 81 ADD / 0 conflicts; applied; validator PASS (structural only).
- Validator status rule fixed (DEC-0004).

### Why

Owner asked for project setup with Claude Code as advisor and Codex as executor.

### Tests Run

```bash
python <pkg>/install_overlay.py --target .            # dry run, then --apply
python tools/meterproof/validate_overlay.py --target . # with jsonschema==4.23.0 in scratch venv
# scratch-copy negative controls: P0=PASS without receipt; P1=DONE
```

### Results

Validator: positive exit 0 (schemas pass Draft 2020-12 meta-validation); PASS without receipt exit 3; unknown status exit 3.

### Bugs Found

- Validator would fail CI once any milestone left NOT_STARTED; CI skipped schema meta-validation (jsonschema not installed).

### Root Cause

Scaffold-time assertion kept as a permanent rule; missing CI dependency.

### Fix Applied

See DEC-0004.

### Git Commit

`setup commit on main (see git log)`

### Push Result

`see PROJECT_STATUS / owner`

### Remaining Risks

- RISK-0001..RISK-0009 in `RISK_REGISTER.md`. Nothing in P0 has evidence yet.

### Next Step

Owner runs `docs/ops/prompts/P0.1_CODEX.md` in Codex; advisor reviews with `/meterproof-advisor review P0.1`.

---

### Date

`2026-11-19`

### Task ID

`TASK-0002`

### Phase / Task

`P0.1 — Existing repo / pack / Git preflight`

### Files Touched

- `.gitignore`
- `docs/architecture/REPOSITORY_STRUCTURE.md`
- `docs/gates/G0/P0.1_receipt.md`
- `docs/milestones/core/P0.md`
- `docs/milestones/milestones.json`
- `docs/ops/PROJECT_STATUS.md`
- `docs/ops/REPO_OWNERSHIP_MAP.md`
- `tests/fixtures/README.md` (moved unchanged from `data/fixtures/`)
- `tests/fixtures/MP004_F1_SYNTHETIC.json` (moved unchanged from `data/fixtures/`)
- Removed empty `data/` tree after confirming it held only the two moved fixtures.
- `ai-agent-workspace-pack/_agent_ops/PROJECT_CONTEXT_CARD.md`, `CURRENT_TASK.md`, `SESSION_BRIEF.md`, `IMPLEMENTATION_LOG.md`

### What Changed / Evidence Produced

- Created the work-order branch from `main` after recording main SHA `2b5f2031c27103fc7f098da6cf073ee3bd547a1a`.
- Pack session check returned `OWNED`; embedded pack version `d4df794`; 145/145 pack hashes and 86/86 overlay-package hashes matched.
- Baseline installer dry run refused exactly the four setup conflicts and wrote nothing. Package-to-repository diffs confirmed each reason.
- Validator passed normally; the temporary-copy P0=`PASS` without G0 receipt negative control failed with exit 3.
- C-1 moved the two synthetic fixtures with identical before/after SHA-256. Hygiene moved from one expected `data/` finding to exit 0.
- A post-change dry run showed six conflicts (the baseline four plus the authorized `REPOSITORY_STRUCTURE.md` and `milestones.json` changes) and two `ADD` plans for the package's original `data/fixtures/` paths. It wrote nothing. The P0.1 Verification checkbox remains unchecked pending advisor review; do not apply the package.
- Updated P0 to `IN_PROGRESS`, created the ownership map and receipt, and recorded the required handoff state. No implementation code was added.

### Why

Owner-issued work order P0.1 independently verifies the bootstrap, establishes ownership, resolves the approved hygiene collision, and preserves honest evidence before review.

### Tests Run

```text
python ai-agent-workspace-pack/_agent_ops/tools/session_start.py --root . -> 0 (OWNED)
python -I - [temporary pack-manifest verifier] -> 0 (145 checked, 0 mismatches)
python -I - [temporary overlay-manifest verifier] -> 0 (86 checked, 0 mismatches)
python 'D:\DATA_ENGINEER\METERPROOF\METERPROOF_v3_4_Architecture_Milestones_Agent_Overlay\METERPROOF_v3_4_Execution_Overlay\install_overlay.py' --target . -> 1 (baseline expected refusal; four conflicts, no writes)
python tools/meterproof/validate_overlay.py -> 0 (baseline and after P0 status update)
temporary-copy validator negative control, P0=PASS without G0 receipt -> 3 (expected failure)
python ai-agent-workspace-pack/_agent_ops/tools/check_repo_hygiene.py --root . --ops-folder ai-agent-workspace-pack/_agent_ops -> 1 before C-1; 0 after/final
python 'D:\DATA_ENGINEER\METERPROOF\METERPROOF_v3_4_Architecture_Milestones_Agent_Overlay\METERPROOF_v3_4_Execution_Overlay\install_overlay.py' --target . -> 1 (post-change refusal; six conflicts, two ADD plans, no writes)
git diff --check -> 0
```

### Results

Pack integrity and baseline no-overwrite control passed. Final structural validator and hygiene check passed. Post-change installer reapplication is not safe to treat as idempotent: it would offer the relocated fixtures under `data/` and reports the authorized P0.1 status/layout edits as conflicts. No product suite or Core pipeline was run.

### Bugs Found

- No source-code bug. Found pre-identified C-1 and confirmed the overlay package still offers the moved fixture files for re-addition.

### Root Cause

The overlay package stores synthetic fixtures under `data/fixtures/`; the hygiene check rejects a root `data/` directory, while the additive installer offers any missing packaged files for addition.

### Fix Applied

Moved the two files unchanged to `tests/fixtures/`, removed the empty `data/` tree, updated the data-layout line and comment, and documented that package-level reinstallation behavior remains outside P0.1.

### Git Commit

Local work-order commit on `p0/p0.1-preflight`; SHA is reported in the final EXECUTION REPORT.

### Push Result

Not pushed; no push authorized.

### Remaining Risks

- The overlay still contains `data/fixtures/`; after the move its dry run plans two `ADD`s and does not meet the final idempotence expectation. P0.1 Verification remains unchecked; review and resolve before any future `--apply`.
- Java version was not observed because `java -version` remained running without output and was interrupted.

### Next Step

In Claude Code, run `/meterproof-advisor review P0.1`. Do not start P0.2 before review.

---

### Date

`2026-11-19`

### Task ID

`TASK-0003`

### Phase / Task

`Advisor review of P0.1 + WAVE-01 work order (P0.1 FIX1 -> P0.2 -> P0.3)`

### Files Touched

- `docs/ops/reviews/P0.1_REVIEW.md` (new)
- `docs/ops/prompts/WAVE-01_P0.2-P0.3_CODEX.md` (new)
- `docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md` (waves, skill-loading block, receipt status rule, exit-code rule)
- `.claude/skills/meterproof-advisor/SKILL.md` (`next wave`, wave review, skill-loading block in the template)
- `_agent_ops/IMPLEMENTATION_LOG.md`, `DECISION_LOG.md` (DEC-0006), `RISK_REGISTER.md` (RISK-0001, RISK-0003)

### What Changed / Evidence Produced

- Verdict P0.1: CHANGES_REQUESTED (small), with the fix-up as Step 0 of WAVE-01. F1: the receipt records the installer exit as 1; the code returns 2 and the advisor observed 2. F2: the Verification box can be closed because the installer refuses before any write. F3: stale status fields.
- WAVE-01 order: P0.2 decisions D1–D9 pre-approved by pasting; checkpoint after each subphase; skill loading per START_HERE tiers.

### Why

The owner asked for the next prompt, with explicit skill loading, and allowed larger waves.

### Tests Run

```text
python tools/meterproof/validate_overlay.py -> 0
python ai-agent-workspace-pack/_agent_ops/tools/check_repo_hygiene.py --root . --ops-folder ai-agent-workspace-pack/_agent_ops -> 0 (286 tracked, 0 artifacts)
PACK_MANIFEST.json check (temp script, python -I) -> 145 checked, 0 mismatches
install_overlay.py --target . (dry run) x2 -> exit 2 both; captures byte-identical; git status --porcelain empty
sha256sum tests/fixtures/* -> equal to REPO_OWNERSHIP_MAP.md values
git diff --check main...p0/p0.1-preflight -> 0
python: float 0.012+0.009 = 0.020999999999999998; Decimal = 0.0210; 0.125 HALF_EVEN 0.12 / HALF_UP 0.13 (controls used in WAVE-01)
```

### Results

P0.1 evidence is real and its scope was respected; the three fixes are recordkeeping, not rework.

### Bugs Found

- Receipt exit codes misrecorded (1 instead of 2), probably PowerShell `$?` boolean.

### Root Cause

The executor's shell reports a boolean failure flag rather than the process exit code.

### Fix Applied

Fix assigned to WAVE-01 Step 0; workflow now states that receipts carry process exit codes.

### Git Commit

None by the advisor. WAVE-01 Step 0 commits these advisor files unchanged (Commit A).

### Push Result

Not pushed.

### Remaining Risks

- LICENSE still undecided (RISK-0008); needed before P0.4/G0.
- Interpreter resolution differs between Codex and host shells (RISK-0003).

### Next Step

Owner pastes `docs/ops/prompts/WAVE-01_P0.2-P0.3_CODEX.md` into Codex; then `/meterproof-advisor review WAVE-01`.

---

### Date

`2026-11-19`

### Task ID

`TASK-0003`

### Phase / Task

`WAVE-01 Step 0 / P0.1 FIX1 — Checkpoint 0 stopped`

### Files Touched

- `ai-agent-workspace-pack/_agent_ops/CURRENT_TASK.md`
- `ai-agent-workspace-pack/_agent_ops/IMPLEMENTATION_LOG.md`

### What Changed / Evidence Produced

- Commit A created on `p0/p0.1-preflight`: `95be8bfe4bf5b934e9727784b534f1bbbd181bbb`, exactly the seven advisor-authored paths, committed unchanged.
- Ran the overlay dry run twice with `python <install_overlay.py> --target .` (PowerShell, no `--apply`). Both process exit codes were 2. Captured stdout/stderr hashes differed: `E5D38E9F316DC5813F0F7056FFA4D606790F4A3F1570F7A386CBF8EE36A71C97` and `D474EAAA63F469868F1B6DE75B6DED6BECF07DBB0A9F7872A0C70BB1452B5B5C`. The captures were written under the shell temp directory; a later shell invocation could not access that path to diff them.
- After both runs, `git status --porcelain=v1` was empty; no writes were observed. `PACK_MANIFEST.json` check returned `145 checked, 0 mismatches` (process exit 0).
- Read `install_overlay.py`: collision refusal returns 2 at lines 73–77 before the dry-run/apply gate at lines 80–82 and all file writes at lines 83–95.
- `CURRENT_TASK.md` now records the failed checkpoint and waits for owner direction.

### Why

The WAVE-01 order requires identical captures as part of Checkpoint 0 and says to stop and ask if a checkpoint fails. Therefore P0.2/P0.3 did not start.

### Tests Run

```text
python '<overlay install_overlay.py>' --target . x2 -> process exit 2 / 2; stdout+stderr SHA-256 values differ
PACK_MANIFEST.json verifier (python -I) -> 145 checked, 0 mismatches; exit 0
git status --porcelain=v1 after both runs -> empty
```

### Results

Checkpoint 0 failed on capture equality. The output mismatch cause is not established; no hypothesis is recorded as fact. No `--apply`, project-file edit, Commit B, branch switch, or P0.2/P0.3 work occurred.

### Bugs Found

- Required dry-run capture hashes did not match.

### Root Cause

Unknown; the saved captures could not be reopened from a subsequent shell invocation.

### Fix Applied

No Step 0 source/docs fix has been applied yet; awaiting owner direction after the failed checkpoint.

### Git Commit

Commit A: `95be8bfe4bf5b934e9727784b534f1bbbd181bbb`. No other commit made.

### Push Result

Not pushed; no push authorized.

### Remaining Risks

- Whether the mismatch reflects output ordering during combined stream capture or another source is unverified.

### Next Step

Wait for owner direction: rerun the two captures with a reliable native stdout/stderr merge, or leave the checkpoint for advisor review. Do not proceed to P0.2 unless Checkpoint 0 passes.
---

### Date

`2026-11-19`

### Task ID

`TASK-0003`

### Phase / Task

`WAVE-01 Step 0 / P0.1 FIX1 — authorized recapture still failed`

### Files Touched

- `ai-agent-workspace-pack/_agent_ops/CURRENT_TASK.md`
- `ai-agent-workspace-pack/_agent_ops/IMPLEMENTATION_LOG.md`

### What Changed / Evidence Produced

- Owner authorized one fresh pair using native stdout/stderr capture.
- PowerShell native redirection (`python <install_overlay.py> --target . > capture 2>&1`) returned process exit 2 for both runs. SHA-256 values: `387778C722C81DC1D0EB6369249852A43499A8A866767B054D6023077DC55653` and `D474EAAA63F469868F1B6DE75B6DED6BECF07DBB0A9F7872A0C70BB1452B5B5C`; not identical. Both files had 87 lines. The displayed line comparison shows the refusal block in different positions; full line-multiset equality was not established.
- Post-run Git status had the same pre-existing local `_agent_ops/IMPLEMENTATION_LOG.md` modification and no installer-created paths. Manifest recheck: 145 checked, 0 mismatches, exit 0.

### Why

The owner-authorized recapture still did not satisfy the required hash-equality condition, so Checkpoint 0 remains failed. The order requires stopping at a failed checkpoint.

### Tests Run

```text
python '<overlay install_overlay.py>' --target . x2 with PowerShell native `> capture 2>&1` -> process exit 2 / 2; capture hashes differ
PACK_MANIFEST.json verifier (python -I) -> 145 checked, 0 mismatches; exit 0
git status --porcelain=v1 -> no installer-created changes
```

### Results

No `--apply`, Step 0 project-file edit, Commit B, branch switch, or P0.2/P0.3 work occurred. No conclusion is made about whether the hash difference is solely stream order.

### Bugs Found

- Capture hash equality still fails under PowerShell native redirection.

### Root Cause

Not fully established; output order visibly differs around the stderr refusal block.

### Fix Applied

None. Await owner direction.

### Git Commit

Commit A: `95be8bfe4bf5b934e9727784b534f1bbbd181bbb`. No other commit made.

### Push Result

Not pushed; no push authorized.

### Remaining Risks

- Whether a process-level shared-handle capture yields identical bytes remains unverified.

### Next Step

Wait for owner direction: authorize a process-level shared-handle recapture or stop for advisor review. Do not proceed to P0.2 unless Checkpoint 0 passes.

---

### Date

`2026-11-19`

### Task ID

`TASK-0003`

### Phase / Task

`WAVE-01 Step 0 — P0.1 FIX1 completed after advisor capture clarification`

### Files Touched

- `docs/gates/G0/P0.1_receipt.md`
- `docs/ops/REPO_OWNERSHIP_MAP.md`
- `docs/milestones/core/P0.md`
- `docs/ops/PROJECT_STATUS.md`
- `ai-agent-workspace-pack/_agent_ops/DECISION_LOG.md`
- `ai-agent-workspace-pack/_agent_ops/RISK_REGISTER.md`
- `ai-agent-workspace-pack/_agent_ops/PROJECT_CONTEXT_CARD.md`
- `ai-agent-workspace-pack/_agent_ops/CURRENT_TASK.md`
- `ai-agent-workspace-pack/_agent_ops/SESSION_BRIEF.md`

### What Changed / Evidence Produced

- Corrected the two historical installer refusal rows from exit 1 to observed process exit 2. The shell was PowerShell 7.6.9; installer process statuses were captured with `$LASTEXITCODE`, not `$?`.
- Preserved the two earlier merged-capture mismatch attempts in the receipt. Per advisor clarification, redirected stdout and stderr separately with `PYTHONUNBUFFERED=1` and `python -u`: both runs exited 2; stdout SHA-256 matched (`F23FA1BCE8BEFBDEA0461BDEA48D53834E20D4CFF35F2DCA9D2C71E73C4F270A`); stderr SHA-256 matched (`C60AE641A8E3E398CC7437F768C781CD10713BB235B2B02553FA93352F45BD97`). Each stdout had 2 ADD plans; each stderr had the refusal heading plus 6 conflicts.
- Verified `install_overlay.py` returns on collisions at lines 73–77 before the apply gate and writes at lines 80–95. No `--apply` ran. The two `data/fixtures/` ADD entries are refused-run plan output, not writes.
- Added owner decision DEC-0007 and recorded the installer-retirement collision entry; added RISK-0010 to record that the external package still contains relocated fixtures while the installer is retired.
- Updated the P0.1 receipt, checked P0.1 Verification, changed the P0 evidence header and resume point, and marked the setup log verified by the P0.1 receipt.
- Pack manifest: 145 checked, 0 mismatches. Validator exit 0. Hygiene exit 0 (288 tracked files checked, 0 filesystem artifacts). `git diff --check` exit 0.

### Why

Complete the P0.1 review fixes and continue WAVE-01 only after the clarified idempotence evidence passed.

### Tests Run

```text
python -u '<install_overlay.py>' --target . with separate stdout/stderr captures x2 -> process exit 2 / 2; stdout and stderr hashes match independently
PACK_MANIFEST verifier (python -I) -> 145 checked, 0 mismatches; exit 0
python tools/meterproof/validate_overlay.py -> exit 0
python ai-agent-workspace-pack/_agent_ops/tools/check_repo_hygiene.py --root . --ops-folder ai-agent-workspace-pack/_agent_ops -> exit 0 (288 tracked, 0 artifacts)
git diff --check -> exit 0
```

### Results

Checkpoint 0 passed under the advisor clarification. The earlier merged-hash mismatches are retained and attributed to stdout buffering/stderr interleaving as clarified by the advisor; the sorted-line-set fallback could not be performed because the earlier temp directories were inaccessible from later invocations. P0.2/P0.3 have not started yet.

### Bugs Found

- The original PowerShell merged-capture hash comparison was invalid for idempotence because separate stdout/stderr buffering/interleaving changed merged ordering.

### Root Cause

Stdout is block-buffered when redirected while stderr is not; captured merged ordering varies. The advisor supplied the corrected per-stream criterion.

### Fix Applied

Receipt now records process exit codes and per-stream results; DEC-0007 retires the overlay installer for this repository after first import; no installer apply was performed.

### Git Commit

Commit A: `95be8bfe4bf5b934e9727784b534f1bbbd181bbb`. Commit B will contain the explicit Step 0 paths.

### Push Result

Not pushed; no push authorized.

### Remaining Risks

- The external overlay package continues to contain the two moved fixture paths; DEC-0007 forbids applying it here, and RISK-0010 records the mitigation.
- Java version remains unobserved as recorded in the receipt.

### Next Step

Run Commit B after reviewing the staged paths and passing required checks, then create `p0/wave-01-p0.2-p0.3` from the updated P0.1 branch.

---

### Date

`2026-11-19`

### Task ID

`TASK-0003`

### Phase / Task

`WAVE-01 Step 1 — P0.2 data authority and money contract`

### Files Touched

- `docs/contracts/DOMAIN_SPEC_v1.md`
- `docs/contracts/DOMAIN_AND_EVIDENCE_CONTRACT.md` (D9 gate-state line only)
- `contracts/jsonschema/source_receipt.v1.schema.json`
- `contracts/jsonschema/verification_decision.v1.schema.json`
- `contracts/jsonschema/published_read_report.v1.schema.json`
- `contracts/jsonschema/CHANGELOG.md`
- `tests/fixtures/contracts/F1_two_billed_attempts_one_request.json`
- `tests/fixtures/contracts/F2_unlinked_timeout.json`
- `tests/fixtures/contracts/F3_invoice_late_duplicate_wrong.json`
- `tests/fixtures/contracts/negative/N01–N20` and `schema_examples.json`
- `tests/contracts/test_contract_schemas.py`
- `tests/contracts/test_expected_facts.py`
- `tests/fixtures/README.md`
- `docs/research/openmeter-review.md`, `docs/research/lago-review.md`, `docs/research/OSS_REFERENCE_REGISTER.md` (Review cells only)
- `docs/gates/G0/P0.2_receipt.md`
- `docs/milestones/core/P0.md`, `docs/ops/PROJECT_STATUS.md`
- `ai-agent-workspace-pack/_agent_ops/PROJECT_CONTEXT_CARD.md`, `CURRENT_TASK.md`, `SESSION_BRIEF.md`

### What Changed / Evidence Produced

- Wrote contract v1 as a pre-release draft, including field authority, identities, half-open UTC period, source/outcome rules, outcome observations, verdict table, D5 money representation, D6 demo policy, D7 unknowns/OPEN-Q-1, D8 publication/origin and explicit non-claims.
- Updated three schemas for D4/D5/D8; `replay_manifest.v1` stays unchanged because it has no `*_usd` fields and no D4/D8 rule applies. Added per-change reasons, invariants and negative fixture IDs in the schema changelog.
- Added hand-worked F1/F2/F3 fixture cases and 20 negative fixtures. MP-004 base fixture hash remains `11234f3e1541f09f53240334daf08db4e165ac9cbc8dc72d7de1b1c43dd50832`.
- Test-first control against four schemas copied from main `2b5f2031c27103fc7f098da6cf073ee3bd547a1a`: old schema accepted N01-N06, N09-N14 and N16-N20; N07, N08 and N15 were already rejected. New schemas reject all 20 for the intended validator/property path.
- Contract suite passed 8 tests with Python 3.13.2: schema meta/positive/negative checks; F1/F2/F3 Decimal recomputation; float, rounding and digest controls; unlinked billed record remains unattributed/UNDETERMINED.
- Input manifest covers 29 schema/fixture JSON files; SHA-256 `371514f59812db55008371260384b79310c67a48458e918633f79f86147356dc`.
- OpenMeter review pinned at `55759ef876f6326d57550ca982f8ac131a9d13ff`; Lago and Lago API pinned at `1a30b73b951cc14e329605b1329207ffbb93fc8c` and `91c5d29b75faf6527bd1202dac7881cabad512bb`. Lago API checkout had two Windows long-path failures; reviewed relevant blobs via `git show`. No code copied.
- Validator exit 0; hygiene final exit 0 (288 tracked, 0 artifacts); `git diff --check` exit 0.

### Why

Implement the owner-pasted P0.2 decisions D1-D9 and create auditable synthetic contract evidence before P0.3.

### Tests Run

```text
Pre-change schema control (Draft202012 + FORMAT_CHECKER) -> exit 0; old accepted/rejected fixture IDs recorded in P0.2 receipt
uv run --no-project --python C:\Python313\python.exe --with jsonschema==4.23.0 --with rfc3339-validator==0.1.4 --with pytest==8.3.5 python -m pytest tests/contracts -q -> 8 passed, exit 0
python tools/meterproof/validate_overlay.py -> exit 0
python ai-agent-workspace-pack/_agent_ops/tools/check_repo_hygiene.py --root . --ops-folder ai-agent-workspace-pack/_agent_ops -> exit 0 (288 tracked; 0 artifacts)
git diff --check -> exit 0
```

### Results

All four P0.2 acceptance items have evidence in `docs/gates/G0/P0.2_receipt.md`. D1-D9 were implemented without a conflict with the frozen domain/source-cut rules. OPEN-Q-1 remains deferred to owner confirmation at G1/P1.2. P0.3 has not started.

### Bugs Found

- The required `uv --python 3.13` selector could not run under this Windows sandbox (Access Denied); explicit installed `C:\Python313\python.exe` worked. No project dependency or configuration was changed.

### Root Cause

Not fully established. The selector/cache path failed in this environment; explicit Python 3.13.2 with `UV_CACHE_DIR` under the authorized external temp root succeeded.

### Fix Applied

Recorded the actual uv command and interpreter. No package was added to project configuration or lockfiles.

### Git Commit

P0.2 commit is prepared by this work order and will be recorded in Git history after explicit staging and repo-map refresh.

### Push Result

Not pushed; no push authorized.

### Remaining Risks

- OPEN-Q-1 (unlinked billed provider record) requires owner confirmation at G1/P1.2.
- Lago API checkout was incomplete due two Windows filename-length errors; relevant pinned Git objects were readable and the limitation is documented.
- P0.2 schemas remain pre-release until advisor review/owner approval.

### Next Step

Stage explicit P0.2 paths, run `refresh_repo_map.py --root . --ops-folder ai-agent-workspace-pack/_agent_ops --stage`, review the staged map and commit P0.2; then begin P0.3.

---

### Date

`2026-11-19`

### Task ID

`TASK-0003`

### Phase / Task

`WAVE-01 P0.2 commit record`

### Files Touched

- `ai-agent-workspace-pack/_agent_ops/IMPLEMENTATION_LOG.md`
- `ai-agent-workspace-pack/_agent_ops/CURRENT_TASK.md`
- `ai-agent-workspace-pack/_agent_ops/SESSION_BRIEF.md`

### What Changed / Evidence Produced

- P0.2 committed on `p0/wave-01-p0.2-p0.3` as `5551b243aaed0c81d58aa650ce9e73e5f852ba3b` (`feat(p0.2): freeze contract v1 (spec, schemas, F1-F3, negative fixtures)`).
- Branch base remains P0.1 Commit B `f895e2d680d58257a9cd2f64c5f9cab356d19c1c`; post-commit worktree was clean.

### Why

Record the completed checkpoint and anchor the next WAVE-01 step.

### Tests Run

```text
git status --short --branch -> clean on p0/wave-01-p0.2-p0.3
```

### Results

Checkpoint 1 passed with all four evidence-backed P0.2 acceptance items. P0.3 is next; no G0 gate sign-off is claimed.

### Git Commit

`5551b243aaed0c81d58aa650ce9e73e5f852ba3b`

### Push Result

Not pushed; no push authorized.

### Next Step

Start P0.3 skill intake and architecture review under WAVE-01.

---

### Date

`2026-11-20`

### Task ID

`TASK-0003`

### Phase / Task

`WAVE-01 Step 2 — P0.3 architecture ADR and schema graph`

### Files Touched

- `docs/adr/ADR_001_INDEPENDENT_PROCESSING.md` through `ADR_005_OUTBOX_CDC_AND_TRANSPORT_IDENTITY.md`
- `docs/architecture/ERD.md`, `docs/architecture/LINEAGE_AND_TRACE.md`
- `docs/research/debezium-outbox-review.md`, `docs/research/OSS_REFERENCE_REGISTER.md` (Review cell #2 only)
- `docs/gates/G0/P0.3_receipt.md`
- `docs/gates/G0/P0.1_receipt.md`, `docs/gates/G0/P0.2_receipt.md` (final wave review handoff)
- `docs/milestones/core/P0.md`, `docs/ops/PROJECT_STATUS.md`
- `ai-agent-workspace-pack/_agent_ops/IMPLEMENTATION_LOG.md`, `PROJECT_CONTEXT_CARD.md`

### What Changed / Evidence Produced

- Expanded ADR-001–004 without changing their decisions; each is Proposed/review-ready with alternatives, criteria weights summing to 100, reversibility, pre-mortem, T-ID failures, invariants and reopen conditions.
- Added ADR-005 as a Proposed outbox/CDC/transport-identity decision. It compares the Debezium Outbox Event Router, direct receipt-table capture and app-side publishing; it rejects no-CDC under Core scope, separates source_event_id from Kafka topic/partition/offset, and covers snapshot/stream handoff, consumer idempotency and slot/WAL monitoring/recovery.
- Added a planned ERD with D2 identity keys, tenant-composite keys, append-only/mutable marks, a partial unique key for provider_generation_id and a field-to-column mapping for every v1 schema property. Added LINEAGE_AND_TRACE with trust boundaries, per-hop evidence/disposition and the F1 trace. Existing draw.io/.dot/.svg remain unchanged.
- Shallow-cloned debezium/debezium-examples at `dbac92d24c5f84f95d8a2799210433ef4739b31d`; only `outbox/` was read. Its example demonstrates transaction-coupled outbox events and event-ID consumer dedupe; its test does not demonstrate connector restart recovery.
- Claims audit: exact requested `rg` command exited 0 and returned 76 hits after including the P0.3 receipt. All hits were classified as qualified limitations, requirements, questions or audit metadata; 0 unqualified claims in owned artifacts. The external negative-control file was found (exit 0).
- F1 trace uses `R-001`, attempts A/B, generations A/B, costs 0.0120/0.0090, invoice 0.10 and charge 0.05; its synthetic MISMATCH is denied at publication. No runtime cut or report is claimed.
- Final P0.2 contract regression: 8 passed in Python 3.13.2. Validator exit 0; final hygiene exit 0 (319 tracked, 0 artifacts); `git diff --check` exit 0; editable diagram diff exit 0.

### Why

Complete the P0.3 design review artifacts and claims audit without changing the v3.1-v3.3 architecture meaning or implying unrun runtime guarantees.

### Tests Run

```text
uv run --no-project --python C:\Python313\python.exe --with jsonschema==4.23.0 --with rfc3339-validator==0.1.4 --with pytest==8.3.5 python -m pytest tests/contracts -q -> 8 passed, exit 0
rg -n -i 'exactly[- ]once|guarantee|completeness|real[- ]time|production[- ]ready' docs contracts README.md -> 76 hits classified, exit 0
negative-control rg on D:\Research\METERPROOF_WAVE01_OSS_20261119\claims-negative-control.txt -> found, exit 0
python tools/meterproof/validate_overlay.py -> exit 0
python ai-agent-workspace-pack/_agent_ops/tools/check_repo_hygiene.py --root . --ops-folder ai-agent-workspace-pack/_agent_ops -> exit 0 (319 tracked, 0 artifacts)
git diff --check -> exit 0
git diff --exit-code -- docs/architecture/METERPROOF_CORE_ATLAS_LITE.drawio docs/architecture/METERPROOF_ARCHITECTURE.dot docs/architecture/METERPROOF_ARCHITECTURE.svg -> exit 0
```

### Results

P0.3 acceptance evidence is complete; ADRs remain Proposed for owner acceptance at G0. The F1 trace terminates at a denied publication because the scoped verdict is MISMATCH, and no runtime pipeline claim is made. P0.4 and G0 sign-off remain outstanding.

### Bugs Found

- None in the design artifacts. The claims audit hits are qualified or procedural; no unqualified owned claim required a wording change.

### Root Cause

N/A — design/evidence review only.

### Fix Applied

No production code changed. Architecture decisions and trust boundaries are documented for advisor/owner review.

### Git Commit

P0.3 docs commit will be created on `p0/wave-01-p0.2-p0.3` with the work-order message; no push/merge authorized.

### Push Result

Not pushed; no push authorized.

### Remaining Risks

- OPEN-Q-1: unlinked billed provider records need owner confirmation at G1/P1.2.
- Actual source-cut/CDC/Flink/CAS behavior remains untested until the future implementation/lab subphases.

### Next Step

Run final validator/hygiene/pytest/status checks, commit P0.3 docs explicitly, resolve the managed-session Closure Receipt, then request `/meterproof-advisor review WAVE-01`.
---

### Date

`2026-11-20`

### Task ID

`TASK-0003`

### Phase / Task

`WAVE-01 Step 2 — P0.3 architecture ADR and schema graph completed`

### Files Touched

- `docs/adr/ADR_001_INDEPENDENT_PROCESSING.md`–`ADR_005_OUTBOX_CDC_AND_TRANSPORT_IDENTITY.md`
- `docs/architecture/ERD.md`, `docs/architecture/LINEAGE_AND_TRACE.md`
- `docs/research/debezium-outbox-review.md`, `docs/research/OSS_REFERENCE_REGISTER.md` (Review cell #2 only)
- `docs/gates/G0/P0.3_receipt.md`
- `docs/gates/G0/P0.1_receipt.md`, `docs/gates/G0/P0.2_receipt.md` (final WAVE-01 handoff)
- `docs/milestones/core/P0.md`, `docs/ops/PROJECT_STATUS.md`
- `ai-agent-workspace-pack/_agent_ops/IMPLEMENTATION_LOG.md`, `PROJECT_CONTEXT_CARD.md`

### What Changed / Evidence Produced

- Expanded ADR-001–004 without changing their decisions; each remains Proposed/review-ready with weighted criteria totals of 100, Option 0 plus alternatives, reversibility, pre-mortem, tests/T-IDs, invariants and reopen conditions.
- Added ADR-005 as a Proposed outbox/CDC/transport-identity decision. It compares the Outbox Event Router, receipt-table capture and app-side publishing; no-CDC is rejected under Core scope. It separates `source_event_id` from Kafka delivery coordinates and covers topic keys, snapshot/stream handoff, consumer idempotency, restart and WAL lifecycle.
- Added the planned ERD and lineage flow with trust boundaries, field-to-column map and F1 trace. Existing draw.io/.dot/.svg remain unchanged.
- Debezium shallow clone pinned to `dbac92d24c5f84f95d8a2799210433ef4739b31d`; only `outbox/` was read. The example demonstrates an outbox/router and event-ID consumer dedupe, but its test does not establish connector restart or sink recovery.
- Claims audit found 76 matching lines after including the audit receipt. All are qualified limitations, verification requirements, questions or procedural text; no unqualified claim appears in wave-owned files. The external negative control was found (exit 0).
- F1 trace uses `R-001`, attempts A/B, generations A/B, costs 0.0120/0.0090, invoice 0.10 and customer charge 0.05. It reaches a denied publication because of the scoped MISMATCH; no runtime cut or public report is claimed.

### Why

Complete P0.3 design artifacts and evidence while preserving the existing Core topology and avoiding unsupported runtime guarantees.

### Tests Run

```text
Final WAVE-01 contract regression: uv run --no-project --python C:\Python313\python.exe --with jsonschema==4.23.0 --with rfc3339-validator==0.1.4 --with pytest==8.3.5 python -m pytest tests/contracts -q -> 8 passed, exit 0
Claims audit rg pattern on docs contracts README.md -> 76 hits classified; exit 0
Negative-control rg scan outside repo -> expected phrase found; exit 0
git diff --exit-code -- docs/architecture/METERPROOF_CORE_ATLAS_LITE.drawio docs/architecture/METERPROOF_ARCHITECTURE.dot docs/architecture/METERPROOF_ARCHITECTURE.svg -> exit 0
python tools/meterproof/validate_overlay.py -> exit 0
python ai-agent-workspace-pack/_agent_ops/tools/check_repo_hygiene.py --root . --ops-folder ai-agent-workspace-pack/_agent_ops -> exit 0 (319 tracked; 0 artifacts)
git diff --check -> exit 0
```

### Results

All four P0.3 acceptance items are evidenced in `docs/gates/G0/P0.3_receipt.md`. ADRs are Proposed and await owner acceptance at G0. F1 trace ends at publication denial; no source cut, SQL/dbt/Flink execution, CAS write or public report is claimed. P0.4 and G0 sign-off remain outstanding.

### Bugs Found

- No unqualified claim was found in wave-owned files. Existing docs contain qualified constraints and unchecked acceptance statements as captured in the audit table.

### Root Cause

N/A — architecture and evidence-design review; no implementation behavior changed.

### Fix Applied

Documentation only. The existing editable diagrams and topology were preserved.

### Git Commit

P0.3 local documentation commit will be recorded after explicit staging; no repo-map refresh is needed because this slice changes no code.

### Push Result

Not pushed; no push authorized.

### Remaining Risks

- OPEN-Q-1 on unlinked billed provider records remains for owner confirmation at G1/P1.2.
- Source cut, CDC/Flink recovery, CAS and API behavior remain planned and unimplemented; T01–T12 receipts are not claimed by P0.3.

### Next Step

Commit P0.3 on `p0/wave-01-p0.2-p0.3`, run closure checks, then request advisor review of WAVE-01.

## 2026-12-02 ? WAVE-05 Amendment 01 P3.1 partial implementation and STOP

Exact amended start matched; OWNED; amendment unchanged commit 9ca02dc. Added
partial receipt-revision/admission migration, SQL/dbt temporal selection, raw
history oracle and provider-time checks. All changes remain uncommitted WIP.
Negative-before command exited 1 (7 failed/1 passed); the passing backdating
control is coverage only. Additional guards were implemented before their
negative controls; mandatory checkpoint STOP, no waiver. Offline round 1:
125 passed/8 failed; round 2:133 passed. Focused cut controls:14 passed. Broad
integration:61 passed/12 failed before final alignment. Separate populated
migration/dbt:2 passed. Stop-state support:145 passed. Ruff:15 findings.
Frozen-items diff exit0; no source feature commit/V2 approval. P3 BLOCKED;
Phases2?5 NOT_RUN. Source inventory SHA256
100b79f9317be5f5e68ae9d4d51019cf15d0dcef70fc02125be85a1edd65f43b; full logs and
WIP copies external under .meterproof/wave05/. Local lab teardown exit0; no
Meterproof containers/volumes; USD0, no provider/key/cloud/push/merge access.
Read P3.1 receipt for commands, byte-pin CRLF environment repair, remaining
gaps and exact advisor recovery point.

## Recovery 01 scope conflict — 2026-12-02 (current)

Recovery start matched branch/HEAD 7830d47 and all 27 inventory hashes exactly;
Docker reachable, no project resources. Recovery committed unchanged as 57f3600.
R2 requires fixing all 15 Ruff findings; R4 forbids touching services/spike_app/**.
Read-only Ruff confirms three findings in services/spike_app/provider_evidence.py:
I001, TRY004, FURB162 (recovery-protected-path-ruff.log). That file remains at
recorded SHA256 69ba8d86cb0f1a29e7adfad84f177c2ff0b7c3ebbd2c47e14f4ff5effa162195.
No lint exclusions were added to conceal them. P3.1 checkpoint remains BLOCKED
pending advisor resolution of R2/R4. No feature commit; Phases 2–5 NOT_RUN.
Original WIP preserved. Recovery edits: strengthened backdating test to admit a
forward revision first, then reject a backdated revision; Ruff corrections/format
in nine permitted files. No mutation-control success is claimed.
Fresh 0001->0005 succeeded. First unconfigured integration run:20 passed/60 skipped;
enabled run:66 passed/13 failed/1 skipped (not accepted). Six failures lack explicit
METERPROOF_DATABASE_URL; migration tests need clean ordering and current-head
expectations; invoice-import failures remain untriaged. Do not count these as
resolved. Supporting offline+P3 checks after edits:145 passed. Not full acceptance.
Logs: D:/DATA_ENGINEER/METERPROOF/.meterproof/wave05/recovery-*.log.
USD0; no provider/key/cloud/push/merge/extra branch/worktree. G1 condition OPEN.
RESUME_POINT: advisor resolves R2/R4 for the three protected-path lint findings;
then reverify live git/resources, complete R1 mutation table and R2 full ordered
fresh-DB acceptance (enabled diagnostic run used round1/3; do not restart stale
Recovery start assertion), checkpoint P3.1, continue P3.2–P3.4 and Phase5.

## Recovery 01 + addendum A checkpoint evidence (2026-12-02)

Current status: IN_PROGRESS; checkpoint close-out evidence collected, advisor review pending.
The earlier scope conflict and chronological-control STOP are superseded by Recovery01/A.
Addendum A committed unchanged at 5ffccc2. Source checkpoint SHA is the feature commit
containing this section; source was WIP while the commands below ran.

Commands use the four required external cache/env settings. Integration also uses
METERPROOF_DB_SMOKE=1, METERPROOF_DATABASE_URL, METERPROOF_SQL_DSN,
METERPROOF_POSTGRES_PASSWORD and external DBT_TARGET_PATH/DBT_LOG_PATH.
Logs below are under D:/DATA_ENGINEER/METERPROOF/.meterproof/wave05/.

- Fresh 0001->0005 upgrade: exit0. Full enabled integration: 80 passed,
  exit0 persisted in addendum-integration-r3.exit; addendum-integration-r3.log.
- Offline contracts/unit:133 passed, exit0; addendum-offline.log.
- Supplemental raw-write/concurrency suite:11 passed, exit0;
  addendum-direct-concurrent.log (five tests added after the 80-test run).
- Ruff check core/services/tools/tests/independent_oracle/infra/db:exit0;
  addendum-ruff.log. Format check104 files:exit0. Mypy43 production/tool/oracle
  files:exit0; addendum-mypy.log; MYPYPATH=tests/integration, documented exclusion.
- Migration harness updated head0005/evolution0006 and isolated each destructive
  migration probe in its own disposable database; dump/restore and transactional
  rollback evidence retained. Both invoice tests pass with explicit DSN.
- dbt regression build:16 models+115 tests, PASS131, no errors in external dbt.log.

Recovery-authorized mutation controls (each exit1 mutated, exit0 restored):

| Guard | Covering test | Mutation | Failing / restored log |
|---|---|---|---|
| Latest SQL revision | latest_equal_timestamp_revision_before_outcome_filter_and_old_cut_unchanged | reverse revision ordering | mutation-sql-latest.log / restored-sql-latest.log |
| Earliest APP anchor, half-open period | anchor_uses_earliest_intent_and_half_open_exact_boundaries | reverse anchor ordering | mutation-sql-anchor.log / restored-sql-anchor.log |
| Independent oracle latest revision | latest_equal_timestamp_revision_before_outcome_filter_and_old_cut_unchanged | reverse oracle rank comparison | mutation-oracle-latest.log / restored-oracle-latest.log |
| Reject revision backdating | new_revision_cannot_backdate_knowledge | replace DB backdating predicate with FALSE | mutation-backdating.log / restored-backdating.log |
| Revision UPDATE guard | revisions_reject_mutation[UPDATE] | disable named trigger | mutation-revision-UPDATE.log / restored-revision-guards.log |
| Revision DELETE guard | revisions_reject_mutation[DELETE] | disable named trigger | mutation-revision-DELETE.log / restored-revision-guards.log |
| Revision TRUNCATE guard | revisions_reject_mutation[TRUNCATE] | disable named trigger | mutation-revision-TRUNCATE.log / restored-revision-guards.log |

The strengthened backdating test first admits a forward correction (201), then
requires a backdated new revision to fail409 with no receipt/outbox. The mutant
returned201 instead of409. Mutated files/functions/triggers were restored.
Historical initial controls for correction identity and provider time remain
p31-before.log; they are not relabelled as mutation controls.

Read-only tester /root/p31_review inspected guards, pinned cuts and oracle;
no concrete blocker found, no tests run and no independent acceptance certification.
No report publication or sealed bundle yet. Membership/anchor IDs are pinned in
repeatable-read descriptors; live timestamp-only diagnostics are best effort.
RISK-0021 stays OPEN. SQL spike retains legacy semantics. G1 cost condition OPEN.
No frozen contracts/revisions touched; no provider/key/cloud/push/merge; USD0.
# P3.2 sealed bundle and database immutability receipt

Status: IN_PROGRESS  evidence complete; advisor review pending.
Source SHA: feature commit containing this receipt. Working base8a9503a.
USD0; no provider/key/cloud/push/merge. G3 unsigned; G1 condition OPEN.

Commands use the four external environment/cache settings; DB acceptance enables
METERPROOF_DB_SMOKE=1, DATABASE_URL and SQL_DSN plus local PostgreSQL password,
external DBT_LOG_PATH/TARGET_PATH. All logs under external .meterproof/wave05/.

| Check | Actual result | Evidence |
|---|---|---|
| Test before bundle implementation | module missing, exit2 | p32-before.log |
| DB lifecycle before0006 | direct COMPLETED insert wrongly accepted, exit1 | p32-db-before.log |
| Fresh0001->0006 and combined contracts/unit/integration |227passed,exit0,no skips|p32-fresh-acceptance.log/.exit|
| Final focused integrity+DB tests |11passed,exit0|p32-restored.log|
| Root junction guard before fix | wrongly accepted,exit1 |p32-root-link-before.log|
| Ruff/format |exit0,111files|tool output|
| Mypy production/tools/oracle |exit0,47files|tool output|
| Structural validator |exit0; structural only|tool output|
| Real CLI bundle verification |exit0|python -m tools.meterproof.verify_sealed_bundle external wave05/p32-sealed-evidence|

Bundle digest2cef363533dff45ae14a2f713bbbb1a067ab2c16b855206a2d98323566e9eac1.
Manifest c6e636517b760dc33a938cdaec88b1747405c9fda48fc60b9ec6325b18301e01.
SANDBOX local test receipt, no provider call. Manifest sql_git_sha8a9503a is the
committed P3.1 SQL version. Snapshot.json SHA ebbf700002b736c69abdfe995b5ee473ebb722f73f9e5c6121673a524654805e.
Postgres18.7,Python3.13.2,dbt1.11.17; lock9bac1ddec52ca8f9e44d5a22c7dd4b54fca4229ae47c2a56bbfe3b768a2cc656.

Negative controls: byte flip, missing file, extra file, descriptor digest corruption,
traversal, child junction and root junction, overwrite refusal. All execute;
no symlink privilege needed because Windows junctions are exercised. Each immutable
fact trigger individually disabled -> covering test exit1 -> restored. Logs
p32-mutation-trg_{source_manifests,batch_candidates,verification_decisions,report_versions}_immutable.log.
The truncate trigger family disabled -> exit1 (p32-mutation-truncate-family.log),
then restored11passed. Disabling only source_manifests truncate guard leaves the
cascade's other guards effective; that exploratory control passed and is not
claimed as a negative control. D6 direct SQL tests cover state insert, identity,
terminal mutation/delete/truncate, plus UPDATE/DELETE/TRUNCATE of protected facts.

0006 is additive;0001-0005 unchanged. Populated0004->head, compatible downgrade/
re-upgrade and revision-history refusal run in disposable migration databases;
all fresh/full regression migration tests green. P2 E2E lifecycle updated; its
full regression execution remains Phase5. dbt regression16models/115tests passed.

Sealing reads all raw snapshot rows inside the freezer repeatable-read transaction,
including pinned admission/revision IDs, bindings, policies, registry period,
exclusions and dbt vars. Descriptor hashes sorted unique paths, sizes and SHA256;
write to temporary directory, verify, Windows rename refusing overwrite. Loader
receives verified bytes. Schema includes typed P2 sidecar, not replay_manifest.v1.
No stream SHA fabricated; stream status NOT_RUN. No object-store dependency.
No claim that hashes/LSN establish provider completeness. Atomic no-overwrite
publication currently targets Windows; other OSes fail closed.

Read-only tester found no concrete blocker; no independent tests run. Derived
ownership index is reconstructed from exported authoritative receipts/attempts;
not separately exported. Full role-isolated replay is P3.3, not claimed here.

RESUME_POINT: P3.3 isolated role replay, N=5, policy comparison and row diff.
# P3.3 isolated deterministic replay receipt

Status: IN_PROGRESS  evidence complete; advisor review pending.
Tested source ae794e8 (source commits dae5104,89909ec,ae794e8). CLI wrapper
added at checkpoint; its help command executed. No gate signoff.

Final acceptance: pytest tests/integration/test_p3_isolated_replay.py -q,
exit0,1passed in74.34s; round3/3. p33-r3.log/.exit external wave05/.
Round1: five digests/role denials passed, then invalid live-mutation fixture
(missing required attempt ID)422; fixture aligned. Round2: five+post-live-mutation
passed, parent bundle link rejected as unsupported dbt var; moved parent to its
own hashed manifest field. No bypass/waiver used.

Artifacts external wave05/p33/f323b6d7f982422ea44abf9ef3cb6025/receipt.json:
bundle3dfc42f3ed6828e583e9789386be69ce59158fe8065c03f51e5ffac0153f23a2;
policy-v2 bundle0bdebfe8d1a5e24c9eebee0394b3466c6270c1c792c1abbae3414562194b273b.
All five isolated digests (including a concurrent pair), plus the sixth after a
real live APP append:0a0b5f815fefb8a0c9c544fe8286cbb9c4a5066850aeab56ae6e57998ff58a01.
Five distinct execution/input/output namespaces and separate target/log/profile
dirs; each role-denial.log records42501 on a live-table read. Ephemeral profiles
are removed and schemas/roles dropped after each execution; logs remain external.
Hand-computed facts:2 billed provider attempts0.01each => spend0.02; one logical
request =>1unit,charge0.05; invoice0.05,delta0.00. Policy-v2 changes only charge0.06
and delta-0.01. Row diff lists exactly customer_charge_usd and invoice_delta;
comparison status NOT_COMPARABLE across policies, analytical diff separate.

Integrity controls: resealed wrong code SHA, wrong lock hash and wrong dbt vars
each rejected before DB execution. Read-only review found untracked SQL admission:
p33-untracked-before.log shows an untracked model wrongly accepted; after fix,
p33-untracked-after.log shows rejection. Version check now includes tracked,
untracked and ignored dbt code/config paths. Verified descriptor bytes are reused
rather than reopening them for the bundle digest. Runtime versions and raw
receipt/outbox payload membership/digests are also checked. SQL sources all use
an injected isolation schema; no live source table is exposed to dbt role.

D9 same-generation/two-binding oracle fixture expects0.021 from0.012+0.009;
p33-oracle-binding-mutant.log exit1 when keys ignore bindings, restored log exit0.
Oracle remains stdlib-only; import guard passed in143-test offline support
(p33-support.log). Subsequent14focused checks passed. SQL/Flink stream half of
T10 NOT_RUN, remains P4. Source hashes prove sealed scope, never completeness.
RISK-0021 unchanged; no attempt-row backfill. USD0,no provider/key/cloud/push/merge.

RESUME_POINT: P3.4 publication fence, coverage evaluator and real T05/T06/T09.
# P3.4 immutable publication and real fault receipt

Status: IN_PROGRESS  evidence complete; advisor review pending. G3 unsigned.
Tested source5389157; initial source1c94346. No owner signature inferred.

Acceptance: fresh0001->0007; pytest tests/integration/test_p3_publication.py
plus tests/unit/test_publication_scope.py:13passed,exit0,107.08s,round2/3;
p34-r2.log/.exit external wave05/. Initial actual T05/T06/T09 round4passed
(p34-r1.log). Final support22passed; full configured Mypy111files,Ruff/format128
files pass. Typing/import-only alignment followed the actual fault run; Phase5
will run the entire suite against committed source again.

T05/T06 artifacts: external wave05/p34-final-receipt.json (copy of latest
p34/*/receipt.json). Initial bundle ec81821290a901c432ff4f4ccbdf2a8cbc1d47d31971444be19cba2621a32344.
v1 manifest1e931b843640320876b326c8f4443a31a4848b3124ae86ca1b7a7f9a503ff04b;
v2 manifestbd3084d6fd39568339b58e772e2e1a6330d780b085a6c248193010c7fafacb48.
All origins SYNTHETIC. Two confirmed0.01attempts,one logical unit,charge/invoice0.05.
Later correction0.002replaces one0.01 => v2 spend0.012. v1 wire JSON remains
byte-identical/addressable. Two real cuts/replays/verified publications, not
fabricated reports. Fences captured PENDING before computation; an older run
finishing after v1 loses with STALE_PUBLICATION and no new version.

T06: explicitly sealed mp004_wrong_bill_per_attempt selector, same declared
policy/source population. Actual dbt against isolated inputs produces DIFFERENT
on exactly billable_units,customer_charge_usd,invoice_delta versus unchanged
independent test oracle. Publisher refuses, pointer unchanged,report count2.
Code/lock/var mismatch controls remain separate P3.3 integrity controls.

T09: two READ COMMITTED connections capture the same initial fence0, two real
replays finalized independently. Winner's CAS held uncommitted; pg_stat_activity
records wait_event_type=Lock on the second connection. Winner commit -> stale
loser; winner abort -> waiter wins. Both end with exactly1report,pointer_version1.
Evidence p34-races/*/receipt.json. Independent-scope publication completes while
another scope's pointer row is locked. Composite FK rejects wrong-scope targets;
raw SQL rejects invented money and fresh-counter reuse of an old execution.
Rollback to older v1 increments fence to3,appends audit,retains both reports;
current/newer targets denied by Core and DB. Old fences stay stale afterwards.

Coverage evaluator uses sealed source IDs/counts, provider unknown/missing/unlinked
scope, invoice exports, unresolved attribution, exclusions and correction policy;
never expected-fixture labels. Missing evidence denies. Money is loaded from the
immutable canonical candidate,checked against its stored hash/policy and manifest.
Production Core consumes trusted independently computed oracle rows; it does not
import the test oracle. Atlas has no new writer surface.

Mutation controls (each mutated test exit1, restored exit0):
- Scope invoice selector,p34-scope-mutant/restored.log (two row orderings).
- Coverage fail-closed evaluator,p34-coverage-mutant/restored.log (six defects).
- DB report money,missing coverage,older-only rollback,captured publication fence,
  pre-computation execution capture and candidate policy: p34-db-{report,coverage,
  rollback,pointer-fence,execution,candidate}-{before,mutant,restored}.log.
  Each probe is transactional; all functions restored and all counterfactual DDL/
  writes rolled back. No evidence deletion committed.
- Missing-execution control began before implementation (p34-before.log).

Downgrade0007->0006 after publication refused before data change; six complete
publication table snapshots identical, SHA33c05530bc2ee25072714bd4a80b1aa1d86b181f3219b5d5d4ef495ccc2b64ca;
p34-downgrade-refusal.log. Revision0007 is now checkpoint-frozen. Earlier revisions
remain byte-identical. Runbook docs/runbooks/REPORT_ROLLBACK.md.

Read-only tester identified and rechecked fixes to scope invoice selection,
older-target rollback and DB publication-fence audit integrity; no remaining
issue in the bounded re-review. Root owns actual DB execution. Stream halfT10
and CDC/Flink faults remain P4. No provider completeness/global accuracy claim.
P1 snapshot adapter remains a legacy single-observation import; Core API revision
workflow is what the temporal correction evidence covers. G1 cost condition OPEN.

Full Mypy initially found duplicate conftest module names and one dynamic op
assignment in checkpoint-frozen0005. Imports unified to documented integration
MYPYPATH; tests annotated. Narrow module-only attr-defined override documents the
runtime-tested dynamic Alembic op substitution without editing frozen0005.
No dependency/lock or frozen-schema change. USD0,no provider/key/cloud/push/merge.

RESUME_POINT: Phase5 fresh full regression/E2E,final checks,unsigned G3 packet.

## 2026-12-02 CI-FIX
Owner-authorized config-only fix from f60b806. Baseline six missing sibling imports reproduced. Added integration mypy_path and only stub_openrouter exclusion (duplicate module discovery); seed helper needs no exclusion. Expanded CI Ruff/type scopes. Fresh external locked venv, no MYPYPATH: Ruff/format exit0 (102 files), final mypy exit0 (84 files), contracts/unit 142 passed, overlay/hygiene/ADR exit0. Hygiene warns about ignored bytecode directories. No source/deps/gates/Docker/push/merge. External report CI_FIX_REPORT.md.


## Live-state reconciliation at closeout

During final recordkeeping, HEAD advanced externally to f54cb32 (unsigned Phase5
packet); this continuation did not issue that commit. Its intended packet paths
are preserved. The protected fixture working bytes also changed externally from
the tested CRLF SHAcae50fc8c276fcdb62c5aa786df959104d0bb32a3392a0c471dcb74eecd9f95e
to LF SHA703a67d33e18881a08d06ef8a86054d7db83faf61f8ac5e57ff1c647a86eedc9.
No source or fixture bytes were changed by this closeout in response. The final
153/94/1 test results apply to source5c5cd2b with the historical pinned CRLF fixture.
They do not certify the currently normalized LF fixture against the old pin.
Owner/advisor confirmation of that external normalization was requested; no
approval or answer is inferred. The G1C merge/attribute repair remains owner work.

## Final claims audit and closure evidence

Claims scan:13changed documentation paths,25qualified matches; external
wave05/delivery-claims-hits.log. Matches are bounded VERIFIED-scope statements,
explicit completeness/exactly-once limitations, historical results or review
criteria; no unqualified product accuracy/savings claim found. External planted
negative control matched exit0 and was removed; delivery-claims-negative.log.

Closure Receipt:
- CURRENT_TASK: completed executor scope,final source/tests,next advisor command,
  teardown and external packet/fixture-state distinction recorded.
- SESSION_BRIEF: same final state and tested-source SHA; owner-only gate next.
- IMPLEMENTATION_LOG: appended executed final evidence; rotated three old entries
  to archive/IMPLEMENTATION_LOG_2026-12.md,retaining history and newest10entries.
- PROJECT_CONTEXT_CARD: checkpoint/final state,limits and live-state difference.
- DECISION_LOG: Recovery01/A authority and platform refinement; no policy waiver.
- RISK_REGISTER: RISK-0021 retained,legacy collector/platform/fixture limits recorded.
- REPO_MAP: refreshed with every source commit; final source5c5cd2b map verified
  unchanged for documentation-only closeout.
G3 remains unsigned,owner block blank,release boxes unchecked; G1 condition OPEN.


## Phase 5 local-main integration (2026-12-02; authoritative current state)

Owner explicitly authorized this records closeout and local main merge. Packet
f54cb32 and merge 1817047 incorporate main 21f2ed1. Source conflict: none;
pyproject.toml retains main's config-relative mypy_path/stub exclusion and the
branch's frozen-0005 override. Both implementation-log histories are retained.
G1 non-zero-cost condition is CLOSED by Dat: see G1_GATE_RECEIPT.md Owner decision
and G1C_receipt.md (SANDBOX provider total USD 0.00000099; bounded spike evidence).
G1 retains CONDITIONAL_GO. G3 remains IN_PROGRESS / UNSIGNED; owner decision blank,
release checklist unchecked. No P4 authorization, push or new provider call.
Main's -text fixture rule restores the historical committed CRLF bytes; earlier
closeout warnings about external normalization are superseded by this authorized
merge and post-merge offline checks. Historical OPEN/no-merge notes describe the
prior execution, not current condition state. WAVE-05 itself incurred USD 0.
RESUME_POINT: /meterproof-advisor review WAVE-05; Dat alone may sign G3.


### Post-merge verification at 1817047
All process exits are 0; logs and .exit files: external wave05/postmerge-*. Offline
contracts/unit: 164 passed, one existing Starlette warning. Ruff check/format
(project + independent_oracle + pipelines): green. Mypy: 112 files, no issues;
no MYPYPATH. Overlay (structural only), hygiene (zero artifacts), six ADRs: green.
Commands match merged .github/workflows/meterproof-ci.yml Python-check scopes.
DB/integration/E2E not rerun: no source conflict; final 94/1 evidence stays pinned
to 5c5cd2b. Docker and full remote CI not run in this records-only continuation.


Historical closeout entry (superseded by current integration above):

## 2026-12-02  WAVE-05 Recovery01/A final verification

Completed authorized recovery through P3.1-P3.4 and Phase5. AddendumA committed
unchanged5ffccc2; WIP preserved; checkpoints8a9503a,aad1a49,3fa537c,ab16988.
Finalsource5c5cd2bd430c7a3dcf5aee342976797bdccf58cc. Independent offline153passed;
fresh enabled integration94passed; separate fresh P2E2E1passed. Windows sealing10
controls and cached real Linux atomic no-overwrite controls passed. Ruff129,
Mypy112,validator/6ADRs,hygiene green. Final Gitleaks and claims audit references
inG3packet. Every pytest process exit separately persisted outside repository.
All controls and before/after evidence are linked in the four G3subphase receipts.
T05 retains v1bytes and replays old sealed cut after correction; T06realdbtmutant
is denied; T09realconnectionsblock,commit/abort,independentscopes and rollback.
BatchT10fiveequal+post-live-append;streamhalfNOT_RUN,P4. No gate approval inferred.
Resources torn down;label-filtered projectcontainer/volumeinventoriesempty.
ProtectedCRLFfixture unchangedSHAcae50fc8c276fcdb62c5aa786df959104d0bb32a3392a0c471dcb74eecd9f95e,
leftuncommittedforG1C. USD0,no provider/key/cloud/push/merge.
NextadvisorreviewWAVE-05;G1costconditionOPEN;G3unsigned,ownerblockblank.

## WAVE-05 FIX1 F1
Baseline sealed missing segment erroneously eligible; fix persists coverage JSON bound to import hash/period/tenant and seals it. 10 scoped tests pass; positive publication regression in progress. No provider calls or spend.

## FIX1 F2
2 failing-before and 2 passing-after real sealed/publication controls; historical cuts stable. Latest revisions/anchors drive current coverage. Logs fix2-before/after.log. USD0.

## FIX1 F3
Pinned ordinary period filtering is not incompleteness. Real sealed full-field comparison failed both periods before, passes after across unlinked/linked cuts and old-cut replay (6 tests incl4 unit controls). No dbt code change required: its independent period filtering already implements selected policy.

## FIX1 F4
2 real migration controls failed before and passed after; attempt-only binding backfilled, raw/API competing admissions rejected atomically; contradictory upgrade rolled back with no DDL. Migration0008 only.

## FIX1 F5
Three original controls survived corresponding guard removal; corrected reason-specific controls kill each mutant. Restored sealed suite10passed.

## FIX1 final acceptance harness compatibility
Real P2 E2E failed at protected0008 downgrade when resetting populated evidence. Test-only local opt-in schema reset retains all production migration guards. Corrected E2E1passed113.38s. Ruff/format136/Mypy117 green after test edit. Full freshDBintegration still running.

## 2026-12-03 FIX1 final acceptance
102 enabled integration tests passed in538.56s on a dedicated fresh database,
including T05/T06/T09/T10 and8new FIX1 cases. Fresh0001->0008 passed.
Offline164passed (one existing Starlette warning); P2E2E1passed113.38s.
Ruff/format136files,Mypy117files,structural overlay,6ADR scores,strict hygiene
(zero artifacts),pinned Gitleaks history/tree passed. Docker teardown exit0;
zero Meterproof containers/volumes remain; unrelated resources untouched.

Receipt:docs/gates/G3/WAVE-05_FIX1_receipt.md. Failed startup attempts retained and not accepted; dedicated102test fresh run is authoritative. G3unsigned,G1conditionCLOSED,USD0,no provider/push/merge.

## WAVE-05 FIX2 R1
Real importer/DB/sealed dbt/oracle subset control failed before fix (missing INVOICE_POPULATION_MISMATCH); after server-derived population and exact gate equality,2passed. Logs external wave05/fix2-r1-{before,after}.log. Ruff scoped passed. USD0.

## FIX2 R2-R4 checkpoint
R2 before2failed/1passed, committed SQL replay3passed. R3 race failed before,3passed after locking0008 downgrade only (explicit R3 exception; upgrade unchanged). R4 real legacyNULL reason mutation caught; no-generation/unlink discovered canonical JSON array-order persistence CheckViolation; canonical JSON payload fix makes revised control pass. Original R4 run4passed/1failed; corrected1passed. Offline164passed. Mypy121passes after test module-spec narrowing. Unit publication fixtures updated for new R1 evidence.

## WAVE-05 FIX2 final acceptance
CodeSHA6b963dc91dcab11d314b4bed60a269cd1e680a8b.110freshintegration/1skip plus explicit SQLrounding1passed,164offline,1E2E. CI Ruff/format140/Mypy121,overlay/6ADRs,strict hygiene0artifacts,pinned Gitleaks passed. R1-R4 negative controls and choices in docs/gates/G3/WAVE-05_FIX2_receipt.md. Resources removed;USD0,no provider/push/merge;G3unsigned. Next advisor FIX2 review.

## WAVE-05 FIX3 S1-S3 and final acceptance
Advisor commit `9397b0e`. S1 (`36710a9`): before (`fix3-s1-before.log`, exit 1: 6 failed), aligned `invoice_in_scope` from cut membership in `fct_customer_charge.sql` and independent `oracle.py`, plus `verification.py` fail-closed null guard (`INVOICE_NULL_AMOUNT_OR_DELTA`); after (`fix3-s1-after.log`, exit 0: 26 passed). S2 (`56b6c14`): before (`fix3-s2-before.log`, exit 1: 2 failed on timeout parity), aligned `fct_provider_spend.sql:78` independently with `oracle.py:226` (`but no linked provider receipt; cost is not inferred`); after (`fix3-s2-after.log`, exit 0: 7 passed). S3 (`4a12ac2`): before (`fix3-s3-before.log`, exit 1: 3 failed), sealed `invoice_scope.period_import_ids` in freezer `REPEATABLE READ` snapshot and enforced `UNDECLARED_INVOICE_IMPORT` in `coverage.py`; after (`fix3-s3-after.log`, exit 0: 17 passed). Final acceptance at `4a12ac2`: fresh DB (`fix3_accept`, 0001->0008) integration `117 passed` (0 skipped, `METERPROOF_SQL_DSN` set, incl. T05/T06/T09/T10), offline `166 passed`, separate fresh DB (`fix3_e2e`) P2 E2E `1 passed` (`81.33s`), CI Ruff/format (142 files), Mypy (123 files), overlay/6 ADRs, strict hygiene (0 artifacts), pinned Gitleaks git/dir exit 0. Meterproof Docker resources removed. Receipt: `docs/gates/G3/WAVE-05_FIX3_receipt.md`; G3 unsigned. USD 0; no provider/push/merge. Next: `/meterproof-advisor review WAVE-05 FIX3`.

## 2026-12-03 WAVE-06 Phase 0 only
Verified initial main 4f5b8a8 with exactly the order untracked, G3 owner signature and session ownership. Started Docker Desktop hidden; zero Meterproof resources, unrelated workload untouched. Commits 023c271/9adfc33/5060959 record order, P3 PASS/P4 IN_PROGRESS, DEC-0022 and neutral addendum. No P4 implementation/tests performed; no STOP condition established. External WAVE-06_EXECUTION_REPORT.md explicitly reports incomplete execution. Resume Phase 1 after live state re-verification. USD 0.

## 2026-12-03 WAVE-06 Phase 1 (P4.1)
Failing-before controls: `p41-before-unit.log` (exit 1, 3 failed) and `p41-before-db.log` (exit 1, 2 failed before `0009` outbox immutability and `p4_setup`). Added `0009_stream_outbox_and_sink.py` (`meterproof.outbox_events` delete/business-update trigger preserving `worker.py` bookkeeping + `meterproof_stream` schema), D2 compose caps, `pipelines/debezium/outbox-connector.json` + packaging-only `OutboxPreRouterSmt`/`OutboxPostRouterSmt` (`meterproof-outbox-smt-0.1.0.jar`, `OutboxSmtTest` 2 passed), `tools/meterproof/p4_setup.py` (least-privilege CDC/sink roles, fixed publication/slot, non-compacted 2-partition topics), `tools/meterproof/p4_cdc.py` (Connect orchestration, raw probe, scratch slot-loss refusal), and disposable reset alignment in `test_migration_smoke.py`/`test_p2_vertical_slice.py`. Passing logs: `p41-after-unit.log` (3 passed), `p41-db-migration.log` (4 passed), `p41-live-cdc.log` (5 passed in 123.65s: `0009` immutability, role denials, snapshot+WAL+bookkeeping-filter+kill/restart resume, isolated raw probe, scratch slot-loss refusal), `p41-golden-captures.json`, Ruff/format/Mypy (128 files), hygiene (0 artifacts), overlay/ADR/Gitleaks green. Tester V2 Round 2/3 PASS (`738bc9f0`). Receipt: `docs/gates/G4/P4.1_receipt.md` (D15 canonical effect deferred to P4.4). USD 0.

## 2026-12-03 WAVE-06 Phase 2 (P4.2)
Failing-before controls: `p42-before-unit.log` (exit 1) and `p42-before-int.log` (exit 1) before `tools/meterproof/p4_identities.py`. Added `pipelines/flink_java/contracts/{cdc_transport_envelope,offset_vector}.v1.schema.json`, `tools/meterproof/p4_identities.py` (extensible outer transport validation + strict frozen `source_receipt.v1` rejection/dead-letter persistence, `raw_delivery_audit`, Kafka offset-bound/expiry check, capped pause/resume drill, isolated probe additive DDL). Passing logs: `p42-after-unit.log` (`1 passed`), `p42-live-retention.log` (`4 passed in 61.00s`), `p42-retention-metrics.json` (WAL `396,896 -> 56` bytes, `10` rows, `0` gaps), `p42-kafka-expiry.json` (`OffsetUnavailableError`), Ruff/format/Mypy (`131` files), hygiene (0 artifacts), overlay/Gitleaks green. Tester V2 PASS (`2a24bc5b`). Receipt: `docs/gates/G4/P4.2_receipt.md` (D15 canonical effect deferred to P4.4). USD 0.


## WAVE-06 takeover D11 STOP  2026-12-03
HEAD remains 19c3b5e. Inherited D11 JAR submitted to pinned Flink: job df1dde535b3a0c495fbf33e57eb3ee3e FINISHED, 1 record, 7 completed checkpoints, latest 7 discarded. Terminal FINAL_COUNT=1 marker lacks execution/checkpoint/endpoint binding; no matching JDBC commit receipt. Terminal-marker binding assertion process exit 1. BLOCKED under D11 covering-completion evidence STOP; no runtime incompatibility conclusion. Source unchanged; inherited untracked pom.xml/src preserved. No P4.3 acceptance or Phase 4/5 claimed. Full commands/evidence in external reports/WAVE-06_EXECUTION_REPORT.md and wave06/p43-resume-*; USD 0, unrelated containers untouched, no cleanup/push/merge/signoff.
RESUME_POINT: repair execution-specific terminal/endpoint evidence and actual completed-checkpoint binding in CheckpointCompatibilityProbe, rebuild using pinned Maven container and rerun D11 before proceeding. Phase 5 must include owner-requested orchestration invariants.

## WAVE-06 D11 two-attempt escalation  2026-12-03
Earlier inherited-probe BLOCKED superseded by advisor clarification. Instrumented probe now built offline twice from source in pinned Maven/1GiB cap; both live attempts fail terminal-checkpoint deadline on unchanged Flink2.2.1. Attempt2 job0e21a24d1b965125b7bf1ad27e096fda FAILED; verification exit1; no terminal commit, no acceptance. Root cause remains probe/lifecycle, not proven runtime incompatibility. HEAD19c3b5e unchanged; Java work untracked/uncommitted. Report: external reports/WAVE-06_EXECUTION_REPORT.md with full hashes/commands/logs. USD0, no unrelated resource changes, no running probe, no cleanup/signoff.
RESUME_POINT: advisor reviews blocking endInput wait against snapshot/notification lifecycle and saved attempt1/2 evidence before next fix; remaining P4.3/P4.4/Phase5 including orchestration invariants still due.

### 2026-12-03 — D11 co-advisor nonblocking terminal checkpoint fix
Owner-authorized narrow escalation, solo single repo writer. Verified deadlock in inherited endInput under StreamOperatorWrapper.finish; removed mailbox/deadline wait, retained snapshot/notify lifecycle and fsynced execution/job/offset-bound CREATE_NEW commit. Added fail-closed verifier with external90s timeout/explicit cancel, and20unit controls. Corrected attempt1 accepted on pinned Flink2.2.1 + connector5.0.0-2.2; job91f1d87cb716ea72493b4e5ca8d15922 FINISHED, covering/notified checkpoint5 COMPLETED in REST, count1. Both required negative controls exit1, including disabled after-finish FINISHED without commit. Offline capped Maven build exit0 with inherited unrelated Java tests skipped;20verifier tests/Ruff/format/Mypy exit0. Source/POM/JAR hashes and full commands/resources in external report D11 co-advisor fix and wave06/p43-d11-fix-*.
Commit5750f6b contains only probe, unchanged reproducible POM, verifier/tests and mandatory generated map; explicit staging, refresh_repo_map --stage exit0. Three inherited untracked Java tests temporarily held externally for the map gate, restored with identical hashes; no other P4.3 content committed. Records updated but left uncommitted. USD0, no unrelated changes or deleted resources, no provider/key/host-JDK/push/merge/signoff. Task complete; full P4.3 still incomplete. No new architecture decision/risk: user explicitly allowed this operator alternative, existing no-recovery/JDBC limitations retained. RESUME_POINT: advisor reviews D11-only commit/evidence; separate executor rechecks live state and resumes remaining wave.

## P4.3 executed checkpoint  2026-12-03
Seven Java/JDBC tests, independent temporal/money logic, strict unchanged receipt/transport schemas, finite raw state, isolated inbox+candidate transactions, same-count recovery guard, actual TaskManager kill/re-read, and completed-checkpoint-bound receipts executed. Negative atomicity/coverage/transport controls detected. Source and artifact lineage in G4/P4.3 receipt and external master report. No gate or advisor signoff; P4.4/Phase5 still required. USD0; unchanged pins, unrelated workloads untouched.

## Phase4 STOP  2026-12-03
T04 finite within/beyond watermark evidence unresolved after2bounded attempts; all8pre-record observationsMIN despite FINISHED/EQUAL. Strict verifier1. Prior same-cut/order/T01/T03/T10 evidence remains scoped, not whole Phase4 acceptance. ReceiptG4/P4.4, external report/p44-t04-stop-evidence.json. No Phase4commit or Phase5/signoff. USD0; source/tests preserved uncommitted for review.
RESUME_POINT: advisor review source-reader activity/union/effective watermark interval and chosen corrected probe direction; no third attempt without escalation. Then finish outstanding Phase4/5 including Orchestration invariants.

## P4.4 executed final evidence (19:20 handback continuation)
Readable refactor verified8Java/JDBC tests; finalJAR T04bothorders finite7/3/1 and7/4/1 EQUAL; actualT03+baseline equality; T01duplicate;3freshT10; actualdisabled-idempotency negative detected and byte-identical canonical rebuild. Artifact evidence external wave06/p44-readable-final-validation/ and G4/P4.4 receipt. No gate/advisor approval inferred. PreviousSTOP superseded. NextPhase5 fullcleanstack regression/security/claims, unsignedG4packet/Orchestration invariants. USD0; no provider/key/push/merge; unrelateddataforge untouched.


## WAVE-06 final executor closeout: READY_FOR_REVIEW
P4.3commit38ccc1c/P4.4commitcaaeb94. Final readable-JAR T04bothorders/T03/T01/T10/idempotencynegative passed; source/JAR hashes and exact scripts external. Corrected clean-stack127integration/0skip,1P2E2E,205offline,8Java/JDBCtests; Ruff/format/Mypy143,overlay,6ADRs,hygiene,Gitleakshistory/tree,claims/negative green. Initial12failures are preserved diagnostics, not acceptance; test-only0008fixture and isolatedCDCdatabase align P4revision without weakening strict validation. G4packet unsignedIN_PROGRESS,ownerblank/releaseunchecked. Orchestration invariants delivered. Meterproof containers/volumes removed, external evidence retained,dataforge untouched. USD0/no provider/key/cloud/push/merge/signoff. Clean offline rebuild allentrypayloads identical to testedJAR; archiveSHA metadata difference disclosed.
RESUME_POINT: advisor reviews WAVE-06, owner alone decides/signs G4. No further executor work or nextmilestone starts without a new workorder.

WAVE-06 FIX1 F1: public CDC setup/deploy now guard missing/incompatible slot against retained Connect offsets before slotcreation/deployPUT. Explicitfreshcut invalidates oldidentity. Before2guardtestsfailed; after10unit/liveP4.1passed139.85s; initialscratchterminationrace corrected boundedly. Scopedstaticgreen; receiptG4/WAVE-06_FIX1_F1. USD0/no key/provider/push/merge, finalFIX1acceptance stillpendingF2-F4.

WAVE-06 FIX1 F2:0010durableterminalidentity, DBreceiptvalidatedreuse, recoverableforcedtemp/atomiccompletionpublication. Beforeterminalrepeat returnedtwoDBreceipts; after11tests0, actualafterDB+afterfilefaults finalizedrestore/count1/filevalid/EQUAL0. No-reusemutantfailsuniqueconstraint; originalbytesrestored/rebuild0. FirstactualnumericJsonNode equalitydefect corrected, secondactualrecoverygreen. Scope/limits inG4/WAVE-06_FIX1_F2receipt; remainingF3F4/finalregressionpending, USD0/dataforgeuntouched.

FIX1 F3: causal conditional-effect/stable-key control replaced arithmeticcorruption; no-crash1valid-hashrow/EQUAL0, SAMEvariantactualT03crash3valid-hashrows/1normalizedkey/process1 independentlydetected. Unitcontroltransform0; canonicalbytesrestoredfinally/rebuild11tests0; scopedstatic0. Earliercorruptionclaims superseded inD15/P4.4/G4. No provider/key/push/merge; remainingF4/finalvalidationpending.

FIX1 F4: wrongtenant/vectorfailingfirst2negativeassertions failed onoldpreflight; explicittenant+committedvector bindings now CutBlockedbeforeCorecomparator,17tests0/static0. ReceiptG4/WAVE-06_FIX1_F4. FinalJAR/regressionpending, USD0/no key/provider/push/merge/signoff.

FIX1 F1 remaining404namespacehole foundandclosed: captured-endpointinternalConnectoffsetscan replaces404emptyinference, publicsetup/deploy/freshfailclosed; newnamespace recoveryexplicit. Before2fail, after10unitgreen, actualdeleted-configscratchloss refusal/freshrecovery0; source/JARfinalsuiteindependentcontinues. AdditionalF1followupcommit necessary, not historyrewritten. USD0, dataforgeuntouched.


## WAVE-06 FIX1 closeout -- READY_FOR_REVIEW (2026-12-04)

F1-F4 and final regression are complete for advisor review. This supersedes earlier executor readiness and historical STOP entries; the advisor's original CHANGES_REQUESTED verdict is not itself changed by the executor.

- Code HEAD: `1d666b0`; F1 `638c327` + `1d666b0`, F2 `a1edb10` (map repair `a6cfc94`), F3 `4fc538d`, F4 `efc881e`. Per-item failing-before and passing-after evidence is in the FIX1 receipts and packet table.
- Final artifact: external `wave06/fix1-final-jar/final.jar`, SHA256 `d2e05ee64e88af731d9585824a296fb7945fe10d634a71e3ba5b3b8f1c9e7d88`; Java/POM tree `5105481ee984b53c8a4786044aef9e142036ff102c63f41949ac68953cb4d79a`. Final Phase 5 Maven rebuild has the same archive SHA and all entry payloads match (`fix1-phase5/artifact-check.json`). Earlier metadata-only rebuild differences remain disclosed, not generalized into a reproducibility guarantee.
- Final JAR: T04 both orders, T03 recovery, T01, three fresh T10 runs, and both terminal crash boundaries produced EQUAL with checkpoint/receipt binding. The corrected causal control passed without a crash and detected duplicate effects with the crash; the historical corruption mutant is excluded.
- Clean-stack regression: 127 integration tests (zero skipped), 1 P2 E2E, 218 offline, 11 Java/JDBC tests. CI-scoped Ruff/format/Mypy (148 files), overlay, six ADR checks and strict hygiene exited 0. Exact commands/exits: external `wave06/fix1-phase5/commands.json`.
- Pinned Gitleaks history and tree exited 0; synthetic negative exited 1 and scanned 80 bytes with one detection. Logs: `fix1-phase5/gitleaks-{history,tree,negative}.*`. No allowlist expansion. Claims audit and its negative are recorded in `fix1-phase5/claims-audit.json` (all matches reviewed as explicit limitations).
- Resource evidence: 198 bounded samples; highest sampled total including dataforge was 2.2323 GiB against 7.61 GiB. These are samples, not continuous peaks. All five project OOM flags were false. Authorized project teardown exited 0; project container/volume label queries are empty, dataforge remains healthy, external evidence retained.

G4 status remains IN_PROGRESS, owner signature blank, release boxes unchecked. USD 0; no host JDK, provider/key/cloud/paid calls, push, merge or signoff. Remaining limits: finite SYNTHETIC scope, unbounded TTL and cross-version recovery unproven; remote CI was not triggered. Orchestration invariants are in `docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md`.

RESUME_POINT: advisor reviews WAVE-06 FIX1 using `docs/ops/reviews/WAVE-06_REVIEW.md`, the four FIX1 receipts and unsigned G4 packet. Owner alone decides/signs G4. No next milestone execution is authorized by this closeout.


## WAVE-06 FIX1 requested Phase 5 repeat (2026-12-04)

Result: READY_FOR_REVIEW -- evidence only; advisor review and owner gate decision remain pending.

Unchanged source at `c2add44` was tested again from an empty project stack at the owner's explicit request. External evidence: `wave06/fix1-phase5-repeat-20261204-a/commands.json` with exact commands, process exits and durations. All stages exited 0: four Compose profiles, migration to 0010, 127 integration tests (zero skipped), 1 P2 E2E, 218 offline, 11 Java/JDBC tests, CI-scoped Ruff/format/Mypy, overlay, six ADR checks and strict hygiene. Pinned Maven container only; final Java/POM source hashes match the frozen final-JAR source, and every rebuilt JAR entry matches the designated fault-tested artifact (`artifact-check.json`). Any ZIP metadata difference is not a payload difference or an archive reproducibility guarantee.

| FIX1 item | Failing-before | Commit(s) | Passing-after / evidence |
|---|---|---|---|
| F1 real resume guard | Public resume and deleted-config controls failed | `638c327`, `1d666b0` | Live same-entry-point refusal and explicit fresh-cut recovery; `fix1-f1-*`; repeat integration includes P4.1 CDC |
| F2 recoverable terminal commit | Repeated receipt mismatch; no-reuse mutant fails | `a1edb10` (map repair `a6cfc94`) | Canonical numeric equality; after-DB/after-file finalized restore, one receipt/file, EQUAL; `fix1-f2-terminal-recovery2.*`, `fix1-final-jar/positive-results.json` |
| F3 causal replay control | Prior corruption control invalid | `4fc538d` | Same disabled boundary: no-crash EQUAL, crash duplicate valid-hash effects detected; final control evidence in `fix1-final-jar/` |
| F4 tenant/vector binding | Both mismatches incorrectly returned EQUAL | `efc881e` | Both block before comparison; final offline regression green |

Prior final-JAR T01/T03/T04 both orders/T10 and F2/F3 evidence remains bound to unchanged source; this repeat does not replace those fault runs. Pinned Gitleaks history/tree exited 0 and the synthetic control exited 1 (`security-commands.json`); no allowlist changes. Final claims audit and negative are in `claims-audit.json`. Resource sampler: 102 bounded samples, highest sampled aggregate 2.0029 GiB including unrelated containers versus 7.61 GiB; these are not continuous peaks. Project caps were unchanged and all OOM flags false. Authorized project-only teardown exited 0; zero project containers/volumes, same dataforge container healthy/untouched; external evidence retained.

G4 status remains IN_PROGRESS, owner signature blank and release boxes unchecked. USD 0; no host JDK, key/provider/cloud calls, push, merge or signoff. RESUME_POINT: advisor reviews WAVE-06 FIX1; owner alone decides/signs G4.


## WAVE-06 FIX2

Result: READY_FOR_REVIEW -- executor evidence complete; advisor review pending, G4 unsigned.

Residual R1: fresh CDC recovery now durably retires the old cut and descriptor before destructive recovery side effects. An external SQLite ledger records immutable retirement identities, a pending/ready recovery generation and explicit bindings for newly sealed descriptors. Public setup/deploy and comparison preflight consult the same ledger and refuse retired or unbound generations. `old_cut_invalidated` is read from the completed recorded generation. Historical artifacts are preserved. No Java, JAR, F2/F3/F4 binding logic, source schema or migration 0001-0010 was changed. No Maven was run.

| Item | Failing-before | Commit | Passing-after | Evidence |
|---|---|---|---|---|
| G1: durable cut retirement | Two DID NOT RAISE failures: old descriptor still EQUAL and old descriptor SHA accepted as new cut | `2266d46` | 29 focused tests; preflight, shared resume and deploy-only bypass mutants each fail with exit 1; live scratch old-binding refusal and new-binding acceptance; retirement remains enforced after Docker teardown | `fix2-before.*`, `fix2-targeted-commands.json`, `fix2-regression/cdc/fix2-retirement-live.json`, `retirement-after-teardown.json` |

Commands and process exits are in `wave06/fix2-regression/commands.json`. Clean-stack full integration: 127 passed, zero skipped, including the complete P4.1 live CDC suite and its same-public-path slot-loss/retirement drill. P2 E2E: 1 passed. Offline: 223 passed. CI-scoped Ruff, format, Mypy, overlay, six ADR checks and strict hygiene all exited 0. Targeted static checks and diagnostic-fixture corrections preceded live acceptance; no runtime bug attempt was hidden or retried. The initial P2 E2E invocation refused uncommitted helper source before business execution; it was preserved as `p2-e2e-uncommitted-precondition.*`. After validated source commit `2266d46`, the committed-source E2E rerun passed without altering its guard.

All nine saved accepted final-JAR scenarios were re-evaluated through the updated preflight, both before and after teardown: EQUAL in every case, none retired. Evidence: `fix2-saved-preflight.json` and the post-teardown log. The designated JAR SHA-256 remains `d2e05ee64e88af731d9585824a296fb7945fe10d634a71e3ba5b3b8f1c9e7d88`; Java/POM source tree remains `5105481ee984b53c8a4786044aef9e142036ff102c63f41949ac68953cb4d79a`. Accepted F2/F3/F4 and fault-run evidence is unchanged, not claimed as newly executed.

Pinned Gitleaks history/tree exited 0, synthetic negative exited 1. Final claims audit and its negative are recorded in the regression evidence. No allowlist expansion. Resource sampler: 199 bounded samples; highest sampled aggregate 1.9707 GiB including unrelated containers against 7.61 GiB. These are not continuous peaks. All five project OOM flags were false. Authorized project-only teardown exited 0; no project containers/volumes remain, and the same dataforge container is healthy and untouched. External evidence and retirement ledger are retained.

Limits: local single-writer SYNTHETIC lab only. Preserve the ledger with evidence; it is not a distributed fence or protection against an owner replacing control state. A pending recovery refuses reuse and requires evidence-based operator recovery. The scratch descriptor is transport-diagnostic, not business-comparison proof. USD 0; no host JDK, Maven, key/provider/cloud calls, push, merge or signoff. G4 status remains IN_PROGRESS, owner block blank and release boxes unchecked.

RESUME_POINT: advisor reviews WAVE-06 FIX2 and the unsigned G4 packet. Owner alone decides/signs G4.


## WAVE-06 FIX3 H1 implementation checkpoint (2026-12-04)
Owner order 28d497e committed as-is. Twelve public loss/empty/override entry-point cases reproduced DID NOT RAISE before; in-memory inherited-registry mutant fails the same twelve. Minimal registry bootstrap/path identity/explicit eligibility fix 7dba908 passes 43 focused and 237 offline tests; CI Ruff/format/Mypy151 green. Explicit lab bootstrap preserved every FIX2 recovery/binding; byte-copy evidence retained outside repo; nine saved final-JAR preflights EQUAL. Explicit scratch namespace selected before bootstrap; only two lines of p4_cdc runtime changed for this selection. No Java/JAR/migration changes, Maven/host JDK/provider/key/cloud/push/merge/signoff. Full clean-stack regression now running; not READY_FOR_REVIEW yet. External fix3-* commands and diagnostics retained. First runtime attempt only.


## WAVE-06 FIX3 H1 -- READY_FOR_REVIEW (2026-12-04)

Current code `7dba90840a9126118ba2683b0d68fe8dc3188c37`; scope H1 only. Explicit bootstrap/path identity/declared legacy eligibility replace read-created storage and blanket no-history admission. Twelve public loss/empty/other-path cases failed before, pass after, and fail under the inherited fail-open registry mutant. 43 focused / 237 offline tests, 127 live integration (zero skipped, including P4.1 retirement drill and three same-cut stream executions), 1 committed-source P2 E2E; CI static/overlay/ADR/hygiene and pinned Gitleaks controls green. Nine saved final-JAR scenarios remain EQUAL through updated preflight before/after teardown. Java/JAR/F2-F4/migrations unchanged; no Maven/host JDK.

Receipt and full evidence crosswalk: `docs/gates/G4/WAVE-06_FIX3_receipt.md`. External commands/hashes/cuts: `wave06/fix3-commands.json`, `fix3-source-hashes.json`, `fix3-regression/commands.json`, `stream-binding.json`, `retirement-after-teardown.json`. FIX2 history preserved. 101 bounded resource samples, sampled aggregate maximum 2.2919 GiB including unrelated containers (not a continuous peak); project OOM flags false. Project-only teardown complete, dataforge unchanged, external evidence retained. USD 0; no provider/key/cloud/push/merge/signoff. G4 IN_PROGRESS, owner blank/release boxes unchecked. All earlier FIX3-pending or historical readiness entries are superseded only for this executor evidence; advisor verdict/signoff is not inferred.

RESUME_POINT: advisor review WAVE-06 FIX3; owner alone decides G4. No next milestone work authorized.


## WAVE-07A Phase 0 (2026-12-04)
G4 signed PASS by Dat: docs/gates/G4/G4_GATE_RECEIPT.md. P5 IN_PROGRESS on p5/wave-07-p5; order fb24888. P5 acceptance NOT_RUN. USD 0 local Docker; no host JDK, provider/key/cloud, push/merge or gate signoff. Preserve wave06 and ledger. RESUME_POINT: finish Phase 0 records, then Phase 1 failing-first verifier and admission controls.


## WAVE-07A D3 boundary clarification STOP (2026-12-04)
Phase 0 records committed at 4b0ca82 and 2a341b8. P5 implementation NOT_RUN. D3 says Core never imports tools; existing core/replay/isolated.py:25-26 and seal_snapshot.py:15 import tools.meterproof. D10 names the narrower comparator/publication boundary. Replay behavior is frozen and replay writes are outside ALLOWED WRITES. The order expressly requires STOP for a decision conflicting with existing code. No import was changed. Evidence: external wave07/phase0-d3-boundary-stop.json. This is an order clarification, not a hard-bug attempt or claimed runtime failure.
RESUME_POINT: advisor clarifies that D3/D10 prohibit tools/oracle imports in the new comparator/publication modules while grandfathering existing frozen replay imports, or explicitly amends scope for a separate boundary refactor. After clarification, reverify git/resources, complete Phase 1 intake and implement failing-first verifier/proof/DB publication controls. No branch recreation or Phase 0 repeat. USD 0; all protected artifacts/resources retained and untouched.


## WAVE-07A Amendment 1 / Phase 1 first slice
Amendment 1 resolves D3 STOP: frozen replay imports grandfathered, new P5 Core code guarded. Added p5_diff.py (origin/case-qualified canonical field diff, absent versus NULL, duplicate rejection) and p5_result.py (three-way assembly, NULL-safe aggregates, overlapping membership NON_ADDITIVE). Nine focused tests including oracle import guard pass; Ruff and Mypy for five files pass. Before log p51-diff-before.log exits 2 for missing module. Aggregate tests are coverage only, not failing-first evidence. No proof adapter, P5 finalization or live acceptance yet; no Phase 1 checkpoint achieved.
RESUME_POINT: Phase 1 required intake, targeted failing-first preflight/proof and real DB publication controls; implement remaining D3/D4/D10/D12/D13, then proceed Phases 2-4. No technical STOP remains.


## WAVE-07A Phase 1 proof-binding helper (partial)
Added core/comparator/p5_preflight.py and tests/unit/test_p5_preflight.py. Tests demonstrate missing proof, stale execution and changed candidate binding refusal and bound-proof acceptance. This helper only checks bindings on an already validated runner proof; it is NOT a transport-proof validator. Full D4 adapter and D3 DB finalizer remain unimplemented. Failing-before collection exit 2: external wave07/p51-preflight-before.log; after exit 0: p51-preflight-after.log. Combined focused suite 13 passed: p51-second-slice-tests.log. Scoped Ruff/Mypy exited 0. No live stack/data execution this continuation.
RESUME_POINT: finish Phase 1 full proof adapter, publication-owned admission, real DB controls, schema, offline CI collection and evidence; then Phases 2-4. No technical STOP condition exists. Current task remains incomplete, prior premature turn endings do not revoke owner authorization.


## WAVE-07A Phase 1 admission/adapter implementation, pre-live checkpoint
Real DB admission: ten cases including divergence, missing/stale proof, EQUAL mismatch/unknown, positive publication and forced-EQUAL NULL controls. Unexpected runner ERROR initially mapped NOT_COMPARABLE (p51-internal-before.log, exit 1), corrected once and full suite green. Public proof negatives for LSN, one-partition offsets, policy version/hash, correction and five ledger states: ten pass, refusal stub returning DIFFERENT causes ten failures (p51-proof-negative-control.log, exit 1). Scratch ledger only under wave07; preserved lab ledger untouched. Combined focused suite 34 passed (p51-pre-live-tests.log); scoped Mypy eleven files green. New additive finalizer, proof adapter, schema and wave07-scoped runner preparation/execution added. New P5 runner transport checks reproduce P4 checks, use frozen HEAD/clean-source loader and current persisted JDBC reads. No live P5 three-way baseline accepted yet; P5.1 acceptance remains incomplete.
RESUME_POINT: committed-source live wave07 baseline through verify_execution, then finish P5.1 receipt before Phase 2 semantics/manual parity, Phase 3 mutations and Phase 4.


## WAVE-07A admission-time semantics STOP (current authority)

Date: 2026-12-04. Code 0cc7863299b9533882e8cc0a8c041d56d272cb36; Phase 1 is incomplete, no READY_FOR_REVIEW. Amendment 1 remains resolved.
Real wave07 execution p44-run-9556723aac71 reached FINISHED, completed checkpoint 2, finalized JDBC receipt and VALIDATED P5 transport proof. SQL/oracle include three receipts; Flink returns zero facts. Source first-observed times precede cut 2026-12-04T00:00:00Z but server admissions are 2026-12-04T03:39:32Z. CandidateEvaluator.java:51-52 filters both timestamps; written DOMAIN_SPEC D3 defines first-observed cutoff, P4 addendum says admitted evidence but does not specify admission cutoff versus sealed snapshot membership. D5 truth table does not settle this edge. D5 says STOP on an unsettled rule; no behavior correction or cut shift attempted.
Observed DIFFERENT/UNDETERMINED; actual publish() refused REPORT_ADMISSION_DENIED; report_count 0, pointer_version 0. Manifest 1e8266dd58c669456af18d88562ef5c9f9739272937ffe1ccd29afe168d55f2a; bundle 7ad4c9cdf60b1bfc5667f7683fa7382170d1665bd0cbbf201098278bf01e2647; descriptor af2ef3195a81c8ff551389db230b7cb1e84ba8ddf8dbe54c768f8ed63d0c7a9f; unchanged G4 JAR d2e05ee64e88af731d9585824a296fb7945fe10d634a71e3ba5b3b8f1c9e7d88.
Evidence outside repo: wave07/p51-admission-time-semantic-stop.json, p51-source-hashes.json, p51-live-attempt1.log, p51-live-attempt2.log, p44-d85d05072a/p44-run-9556723aac71/p5-verification.json (complete failing scope). First run's absent Kafka topics were fixed at 0cc7863; second run passed transport and exposed a distinct semantics question, not an unresolved repeat of that topic issue. Live duration second run 140.2615s. Two live executions total; no fix attempt for the unsettled semantic rule.
Scoped controls: 34 passed (p51-pre-live-tests.log), ten proof refusal controls fail under DIFFERENT stub (p51-proof-negative-control.log, exit 1), DB ERROR mapping failing-first corrected (p51-internal-before.log, exit 1; admission-after2 exit 0). Full Phase 4 NOT_RUN. Phase 2 manual reference/parity and Phase 3 mutations NOT_RUN; partial P5 semantics note documents the unresolved edge, not completed P5.2 acceptance.
Resource samples p51-final-resource-sample.txt and p51-oom.txt; no project OOM observed. Project-only full-profile teardown exit 0 (p51-stop-teardown.log), empty project container/volume labels, dataforge-postgres still running/untouched. wave06 ledger hash unchanged d272cf659d00039ed290435c689682b0b90f820b619e24f47efe2f4668ee0bb3. USD 0; no Java build or behavior correction, host JDK/key/provider/cloud/push/merge/signoff.
RESUME_POINT: advisor answers whether a receipt with first_observed_at <= as_known_at < admitted_at, admitted in the sealed snapshot, belongs in computation. After amendment, reverify git/resources, preserve all wave07 evidence/ledger, complete P5.1 acceptance and then Phase 2 manual parity; any Java correction requires D5 regressions before Phase 3 acceptance. If exclusion needs frozen replay changes, explicit amended scope is required. Do not recreate branch or rerun Phase 0.


## WAVE-07A Amendment 2 Java admission correction
Amendment 2 selects INCLUSION: sealed membership + first_observed_at cutoff, admission time only provenance. No SQL/dbt/oracle/temporal algorithms read for this Java correction. Targeted new Java case failed before: expected billable unit 1, got 0 (java-admission-before-test.log, exit 1; one assertion failure, no errors). Removed only admitted_at cutoff; retained required admission metadata. Pinned offline Maven/JDK17 1GiB build succeeded, 12 tests total, 3 JDBC tests skipped because no DB supplied (9 executed); 35.153s. New prospective healthy P5 JAR c9a7ac903a7f34de5c517e068cd873c90a4027f25157660b05172e2684c5d084, external wave07/java-admission-after/. All G4 JAR/evidence remains historical unchanged. Initial unquoted Maven property invocation is INVALID diagnostic, not failing-before business evidence.
RESUME_POINT: bind explicit corrected JAR to fresh P5 descriptor, rerun live P5.1 baseline then Phase 2 exact manual parity before Phase 3 mutants and required new-JAR T01/T03/T04 both orders/T10x3/both terminal boundaries. No checkpoint acceptance yet; no STOP remains.


## P5.1 checkpoint ? evidence complete for advisor review (2026-12-04)
Current authority supersedes historical STOP entries: Amendments 1 and 2 resolve them. No gate PASS is asserted. New finalizer/adapters/canonical diff/schema are implemented. Focused 34 controls cover decimal/array/order/duplicate/origin/NULL facts, proof rejection and real DB publisher admission. Missing/stale proof, divergent Flink with SQL=oracle, ERROR, EQUAL MISMATCH/UNDETERMINED and positive publication are exercised. Public wrong LSN/one-partition offset/policy version/hash/correction plus retired/pending/missing/empty/other-path ledger each produce NOT_COMPARABLE; returning DIFFERENT stub yields 10 failures. Source proof uses full P4 chain and persisted JDBC candidate/receipt. Full offline checkpoint initially found missing minLength in NEW verifier schema, fixed; 250 passed after (p51-offline-checkpoint-after.log).
Corrected Java admission rule has targeted assertion failing-before 1!=0 and pinned offline passing build, source 0167abd. Explicit JAR selection runner source b2ac85e. Live healthy run p44-c2b7b31d94/p44-run-95e7bafc0789: SQL/Flink/oracle EQUAL, business VERIFIED, actual scoped publish admitted (p51-live-publication.json), 131.3371s. Manifest eb9b441ca05a90291eb21b648c869cdfffb475c3dce56f25758e0651f088eeb6; bundle b91e6ef0bc011f07719aebdfe9643c8c290e808117e17c560cd1a103b9badbeb; descriptor dc0ddf9834fcf076160ad6bb95f3177a2fb01266f1d2d3c0f416f3c573c0a79f; healthy JAR c9a7ac903a7f34de5c517e068cd873c90a4027f25157660b05172e2684c5d084. Inputs/closure/proof/full diff retained in external wave07. Original failing live evidence untouched.
Limits: finite SYNTHETIC local execution, not completeness/accuracy claims; 3 JDBC Java tests skipped in offline build and must run later. Healthy multi-case semantics parity, mutation trials, mandatory corrected-JAR regressions and full Phase 4 remain outstanding, as pre-approved later-phase work. No end of wave or gate claim.
RESUME_POINT: Phase 2 manual reference/derivation and exact facts across independent SQL/Flink/oracle; establish healthy parity before Phase 3 mutations and corrected-JAR regressions, then Phase 4 closeout. Continue autonomously; no STOP exists.


## Phase 2 Java manual parity correction
Handwritten manual fixture has 13 explicit cases and derivation note; no production imports or generated business answers. P5ManualReferenceTest compares all fields against it. Aligned failing-before: 13 cases, 5 assertion failures, 0 errors (java-manual-before-aligned.log, exit 1). Initial fixture-only prefix typos for timeout/unlinked IDs corrected separately, original log retained. Corrections from written D5 note: infer correlation only by provider/account/generation; use latest revision before resolution; exact timeout diagnostics; retain unlinked-evidence items and unattributed cost. Full pinned offline Maven test/package exit 0, 25 tests total with 3 JDBC skips (22 executed), java-manual-after.log. No SQL/dbt/oracle/temporal algorithm was read while implementing Java. Healthy three-way manual parity still pending. Latest healthy P5 JAR SHA256: c2ad67b9cc41afbf74f99df42db5545c1b602d37e46d6016eb1036f4819627e6. All required Phase 3 corrected-JAR regressions must use this latest artifact.
RESUME_POINT: run independent oracle and SQL/dbt against the manual reference, correct failing-first independently from the note, then live Flink three-way manual parity; only then mutation suite and Phase 4.


## Phase 2 oracle manual parity correction
All 13 manual cases initially failed full-fact comparison (oracle-manual-before.log, exit 1); absence of counted_invoice_source_event_ids alone affected otherwise equal cases. Corrected pinned-cut oracle selection independently from the note: earliest logical APP anchor, account-qualified generation correlation, latest-revision-only resolution before period filtering, canonical unresolved items and explicit empty counted-invoice array. Legacy unpinned fixture behavior retained. After: 13 manual cases + oracle regression/import guard = 24 passed (oracle-manual-after1.log and final targeted rerun); 264 offline passed (oracle-full-offline.log). Scoped Ruff/Mypy four files green after local anchor-rank variable typing correction. No SQL/dbt implementation read for this oracle correction. No full three-way manual acceptance yet.
RESUME_POINT: construct isolated live raw-source manual population and run SQL/dbt against the hand answers; any correction failing-first in its own commit. Then live Flink manual parity, Phase 3 mutants/new-JAR regressions and Phase 4.


## Phase 2 APP-success period regression correction
Existing unchanged P3 regression exposed a real earlier overreach: provider spend uses earliest APP anchor, but customer-success units use their own occurred_at period. Handwritten strengthened case corrected to November units 1, charge .05, provider spend 0; earlier input/answers retained in git and external live evidence. Failing-first Java manual case now 1 assertion failure (java-app-period-before.log); corrected only APP period filter, full pinned offline package succeeded 25 tests, 3 JDBC skips (java-app-period-after.log, 33.050s). New healthy JAR 6e40ee93c8ccc1b356ed4341f2564f8098fef3ec993ff816ae08719efb7f3e34. Oracle failing-before 2 controls (APP period and unlinked NOT_BILLED diagnostic) and passing-after 25 targeted tests, import guard plus legacy tests; oracle-app-period-before/after logs. SQL saved valid execution compared to corrected manual answer differs on exact units/charge (sql-app-period-before.json/log, exit 1); independent dbt correction removes APP-anchor period override only. Full fresh P2/P3 regression and updated live parity remain required before Phase 2 checkpoint. No frozen replay behavior changed, no source semantics hidden in comparator.


WAVE-07A map repair: helper refused source mapping before commits 02b0be8 and 496b867 because other draft code was unstaged. Shell wrapper incorrectly continued to commit; no hook was bypassed, no history rewritten. Stage the now-checked mutation harness scaffolding, refresh map against complete index, and repair in next commit. Draft patches have not been applied/executed; no mutation acceptance claim. Further wrappers stop on nonzero check exits.


## Phase 2 checkpoint (2026-12-04, continued account)
Current corrected Java JAR 6e40ee93c8ccc1b356ed4341f2564f8098fef3ec993ff816ae08719efb7f3e34. Independent corrections in separate commits: Java 0167abd/7da61ba/02b0be8, oracle 4d78c11/496b867, SQL/dbt 642244c/41d1f04. Handworked 13 cases, derivation and full-fact comparisons. Stronger competing-anchor fixture originally incorrectly charged by anchor; unchanged P3 boundary test exposed that, manual answer and implementations corrected, before/after retained. Configured fresh P2/P3 regression then 126 passed/1 separately gated P5-proof skip (p23-regression-corrected.log, 668.50s); P5 proof controls separately executed earlier.
Latest exact live manual parity: manual-1e086f9629/p44-run-9406df974b70 all 12 .05 cases SQL/Flink/oracle EQUAL; manual-e7e7de3cc6/p44-run-871c6e5a7a54 half-even .025 case SQL/Flink/oracle EQUAL. Source da57d35, immutable source bindings inside each directory; manual-isolated-slot-fixed.log exit 0. Each expected field, unresolved/exclusion fact and missing/NULL distinction compared. New local DB/connector/slot uses independent scratch ledger; former lab DB retained, poison APP probe records not deleted or skipped. External module wrapper redirects replay DSN only; frozen loader and source hashes remain intact. Two transport setup failures (historical ledger selection, host-wide slot collision) are INVALID, not business or mutation kills. Protected wave06 untouched.
Phase 2 healthy parity complete for this declared 13-case population; corrected-JAR T01/T03/T04 both orders/T10x3 and both terminal boundaries are preapproved Phase 3 work, not claimed yet. No global completeness or accuracy claim. Phase 3 now active; mutation patches authored/rebound but not yet applied/executed. Scope helper source 10d6945 adds all-case oracle membership and explicit standalone DB/namespace/slot; scoped unit/static checks passed, no business algorithm changed.
RESUME_POINT: Phase 3 run external mutation population only after preserving baseline/cut hashes; all invalid trials remain INVALID; run mandatory latest-JAR recovery/order/duplicate/repeat suite, restore healthy baseline. Then Phase 4 full checks/security/claims/teardown. Continue, no STOP.


## Phase 3 mutation and latest-JAR checkpoint
Status: IN_PROGRESS -- evidence complete for advisor review, Phase 4 outstanding. No gate PASS.
All 11 external mutants detected: SQL4, Java3, comparator2, oracle2. Engine seven all VALIDATED proof + DIFFERENT + exact dependency keys + complete preserved failing-scope slices; repeated candidate digests/fields; actual publication refused and pointer 0 unchanged. Meta four fresh subprocesses verified imported path/file hash, failed intended assertions exit23 and passed restored source exit0. Initial CRLF patch-refusal trial INVALID, excluded from kills. No source mutants committed/applied to canonical tree. All patch/tree/output hashes, parent code SHAs and durations in external results/materialization/decision logs.
| Mutant | Status | Evidence |
|---|---|---|
| sql-bill-attempt | KILLED | wave07/engine-mutants/sql-bill-attempt/ |
| sql-round-half-up | KILLED | wave07/engine-mutants/sql-round-half-up/ |
| sql-closed-end | KILLED | wave07/engine-mutants/sql-closed-end/ |
| sql-wrong-revision-key | KILLED | wave07/engine-mutants/sql-wrong-revision-key/ |
| flink-skip-supersede | KILLED | wave07/engine-mutants/flink-skip-supersede/ |
| flink-reverse-anchor | KILLED | wave07/engine-mutants/flink-reverse-anchor/ |
| flink-drop-late-admitted | KILLED | wave07/engine-mutants/flink-drop-late-admitted/ |
| comparator-ignore-money | KILLED | wave07/python-mutants-2/comparator-ignore-money/ |
| comparator-always-equal | KILLED | wave07/python-mutants-2/comparator-always-equal/ |
| oracle-wrong-rounding | KILLED | wave07/python-mutants-2/oracle-wrong-rounding/ |
| oracle-inverted-period | KILLED | wave07/python-mutants-2/oracle-inverted-period/ |
T06: SQL bill-per-attempt exact two-attempts.billable_units/customer_charge fields; wrong rounding, closed-end and wrong revision-key each localized, P5 DB finalization blocked. T07: Flink supersede, reversed provider-anchor and dropped late-admitted evidence each executed twice with explicit distinct JAR/descriptor/execution and same differing dependency fields; preserved complete case, revisions, anchors, payload hashes and policy/period/cut in decision failure_slice. T11: four assertion meta-mutants fail intended tests and pass restored source, no import/build refusal counted.
Latest healthy JAR 6e40ee93c8ccc1b356ed4341f2564f8098fef3ec993ff816ae08719efb7f3e34: T04 both orders finite watermarks, both terminal boundaries, real T03, T10x3, T01 duplicate all EQUAL, nine scenario records under latest-jar-regressions/; completed suite marker and 629.4256s duration. Source-bound runs source 48da118, executable hash binding retained. Restored canonical SQL + healthy JAR baseline p44-run-2bb2d55427e1 EQUAL (restored-healthy-baseline.log/json). Canonical source hashes checked after every trial. Metrics: 11 KILLED/0 SURVIVED; false-VERIFIED 0/7, blocked publications7/7, exact-key localization7/7 on engine population only; p52-metrics.json. No unexecuted-baseline or production claim.
Local mutation loader is explicit env-gated test adapter, original SQL SHA retained, verifies parent dbt/lock equality plus sealed integrity/runtime checks; frozen load_verified_snapshot unchanged. Public normal P5 proof retains frozen loader; no silent fallback. Guard tests failing-before/passing-after recorded. Full current Ruff/format/Mypy pass, 18 focused harness controls pass. Full Phase 4 still outstanding.
RESUME_POINT: Phase 4 clean-stack full integration/P2 E2E/Java JDBC/full offline/static/overlay/ADR/hygiene/security/claims; reconcile records, preserve ledgers/evidence, project-only teardown and final documentation commit. Continue autonomously; no STOP.


## WAVE-07A Phase 4 takeover STOP (2026-12-04)
Status: STOPPED (no READY_FOR_REVIEW, no PASS, no WAVE-07A evidence commit). Code HEAD remains 506bcb7.
Prior runs recorded: wave07/phase4 failed integration (3 probe/scratch-ledger failures, 133 passed, 11 skipped) and gitleaks negative control; wave07/phase4b passed integration (146 passed, 1 skipped) after bootstrapping scratch ledger/env, stopped heavy services, and failed e2e (tests/e2e/test_p2_vertical_slice.py) on DIFFERENT ['F1-S.counted_invoice_source_event_ids', 'F2-S.counted_invoice_source_event_ids', 'F2-S.unresolved_items'] due to unconditional dbt updates in 642244c vs unpinned oracle call and SHA-pinned expected_P1.3_F2-S.json.
Takeover Phase 4c (wave07/phase4c/): pinned Docker Maven unit+JDBC 25/25 passed (0 skipped, incl. 3 JdbcRecoveryTest), offline contracts/unit 280 passed, CI ruff/format/mypy exit 0, overlay exit 0, ADR 6/6 exit 0, hygiene-ci exit 0, hygiene-strict exit 1 (2 local gitignored artifacts: pipelines/dbt/logs/dbt.log and .venv/Lib/site-packages/__pycache__/), pinned Gitleaks history/tree exit 0 and negative exit 1 (1 leak), claims audit negative matched and all hits explicit negations/limitations. All 5 project containers OOMKilled=false; project-only teardown exit 0; dataforge-postgres untouched; wave06/wave07 evidence and wave06 lab ledger (d272cf659d00039ed290435c689682b0b90f820b619e24f47efe2f4668ee0bb3) retained. USD 0; no business code or Phase 1-3 artifacts touched.
RESUME_POINT: advisor decides dbt unpinned-P1.3 compatibility vs updating test_p2_vertical_slice.py/P1.3 fixtures (and SQL mutation re-run if dbt changes), plus cleanup of gitignored .venv/ and pipelines/dbt/logs/dbt.log before re-running E2E/strict hygiene and committing WAVE-07A evidence.


## WAVE-07A Phase 4d E2E diagnosis -- STOP confirmed (2026-12-04)
Diagnostic trial (wave07/phase4d/, live db profile, code reverted cleanly) proved the P2 E2E failure is NOT merely a stale fixture:
1) Aligning SANDBOX (F1-S, F2-S) to pinned_cut + P5_SEMANTICS_NOTE made F1-S/F2-S pass, exposing SYNTHETIC F3 failure (wave07/phase4d/e2e.log, 54.01s).
2) Commit 642244c changed fct_provider_spend.sql:8 to source_kind in ('APP','PROVIDER'), causing invoice-only F3 (zero PROVIDER receipts, zero UNKNOWN_PROVIDER_OUTCOME) to emit known_provider_spend_usd="0.000000000000" instead of null, violating expected_P1.3_F3.json ("no provider amount or zero-cost claim is made") and test_p1_3_fixture_set.py:181-184.
3) Passing pinned_cut to oracle.py drops late receipt invoice-event-line-late inside select_history() before oracle.py:147 records F3_LATE_LINE_EXCLUDED.source_exclusions.
Remaining checks in phase4d (offline 280 passed, ruff-check, ruff-format, mypy, overlay, adr, hygiene-ci) exited 0; hygiene-strict exited 1 (pipelines/dbt/logs/dbt.log, .venv/); teardown exited 0; dataforge-postgres untouched.
RESUME_POINT: advisor authorizes business-code fix direction for dbt fct_provider_spend.sql:8 / mart_candidate.sql / oracle select_history late-exclusion + test_p2_vertical_slice.py (and affected SQL re-verification), plus gitignored artifact cleanup.


## WAVE-07A Amendment 3 STOP (2026-12-04)
Status: STOPPED under D-A3.1 and D-A3.4 before business-code edits.
- D-A3.6 completed: verified no running process uses .venv/, removed gitignored pipelines/dbt/logs/ and .venv/, strict hygiene now exits 0 (736 tracked files, 0 artifact findings).
- Audited accepted Flink populations: wave06 P4.3/P4.4/FIX1-3, wave07/p44-c2b7b31d94, wave07/p44-eb1c4b901d, and wave07/manual-1e086f9629 declare non-empty external_provider_scope; wave07/manual-e7e7de3cc6 (half-even, 0.025 manual parity) has ALL 6 external_provider_scope lists empty [] and 0 PROVIDER receipts, byte-identical in external_provider_scope to invoice-only F3 (p2.4-synthetic-baseline) because FROZEN freeze_manifest.py always writes that 6-key dict.
- Because dbt cannot distinguish F3 (must emit known_provider_spend_usd=null) from manual-e7e7de3cc6 half-even (p5_manual_reference.json, unchanged Flink CandidateEvaluator.java:194, and p5_verify.py expect "0.000000000000") without either changing FROZEN freeze_manifest.py/schema or changing half-even/Flink, both D-A3.1 ("cannot see declared scope without FROZEN contract change") and D-A3.4 ("if any accepted Flink population does not declare provider scope, STOP") require STOP.
RESUME_POINT: advisor decides between (a) half-even emitting null (updating p5_manual_reference.json + Java CandidateEvaluator.java + p5_verify.py) or (b) authorizing a manifest/freezer provider_scope_declared signal (true for half-even, false for F3), before executing D-A3.1..D-A3.5 and Phase 4 closeout.


## WAVE-07A FINAL AUTHORITY ? READY_FOR_REVIEW (2026-12-04)
This supersedes historical STOP/resume/checkpoint entries above, including the provisional concurrent-executor observation. The inherited phase4e runner was monitored to actual exit; no duplicate test runner or concurrent source writer was started. Amendments 1, 2 and 3 (including D-A3.8) govern final behavior. P5.1/P5.2 evidence complete for advisor review; P5/G5 remain IN_PROGRESS, not signed PASS. WAVE-07B scope is not executed.

Final business-code source 73c599297f615c89ad790a6f12b774320c5ee54f; mechanical lint/type cleanup 05c6e0d changes only import order, formatting and test annotations. Final JAR aec260b5fcc216af54177fd0a1f3d23f1bd316f433d35d1fd45121c4cced6117. Latest-suite source manifest 55a7b0dee61d1a398bb9b1379e82885de96559dc08ffa7ea61164a8bae8b58f5; sealed bundle 07b64a43cf74b0c4e90b976c9dffaf85c1bd843d129fa216ca5e695766cd159d; descriptor bba149ceb45fbd87b0f1cfc1d70407b72b38faf2f8ec3f1c7af77b3b170f7dfc. Source/JAR hashes and per-run snapshot/LSN, Kafka identity/vector, checkpoint/JDBC/coverage proof remain external; no accepted descriptor or wave06 evidence overwritten.

| Acceptance | Executed evidence under external wave07/ |
|---|---|
| Full fresh integration | phase4e/integration.log; 148 passed, 1 explicitly skipped; commands-part1.json exit0, 1311.913s process duration |
| P2 E2E | phase4e/e2e.log, exit0, 95.506s; frozen P1 expectations preserved, Amendment3 pinned presentation mapping only |
| Java offline/JDBC | phase4e/maven-unit-jdbc.log, pinned offline Docker/JDK17, 26 passed, 0 skipped, 32.023s |
| Final offline | final-closeout/offline.log: 284 passed, 1 warning |
| Full CI static | final-closeout/ruff-after.log, format-after.log, mypy-after.log exit0; Mypy176 files; final control annotations then configured SQL control2 passed |
| Overlay/ADR/strict hygiene | final-closeout/{overlay,adr,hygiene-final}.log exit0 |
| Current manual parity | phase4e/part2.log: 12 .05 cases + 1 .025 case exact SQL/Flink/oracle; scope-conditional provider facts per D-A3.8 |
| Latest-JAR faults | phase4e/latest-jar-regressions/positive-results.json: 9 EQUAL executions, T04bothorders finite evidence, both terminal boundaries, T03, T10x3, T01; suite completion marker present |
| SQL/Java mutations | phase4e/mutants/engine-results.json: 7 KILLED, VALIDATED proofs, exact keys/slices, reproducible fields and actual blocked publication/unchanged pointers |
| Comparator/oracle meta | phase4e/mutants/python-results.json: 4 KILLED, intended assertion failures and restored controls, imported file/hash checked |
| Restored baselines | phase4e/restored-baselines-final.json/log: 2 EQUAL, VALIDATED; external driver run_id repaired after guard refusal; no production guard weakened |
| Security/claims | final-closeout/security/commands.json: pinned Gitleaks history0/tree0/negative1; claims-audit.json reviewed 3 explicit negations/limitations, claims-negative.log exit1 |
| Cleanup | final-closeout/teardown.log exit0, project container/volume labels empty; dataforge-postgres running untouched; wave06 ledger hash retained |

Metrics apply only to the executed synthetic population: 11/11 valid mutants detected; engine false-VERIFIED0/7, unsafe publication refusals7/7, exact-key localization7/7. Initial invalid materialization/setup/invocation trials are excluded, not kills. Final metric source: p52-metrics-final.json. No production accuracy, savings or provider completeness claim.

Corrections and controls: original D3 STOP resolved Amendment1; Java admitted-time defect captured live/targeted failing-first and fixed per Amendment2; manual Java/oracle/dbt mismatches and APP-period regression captured before/after; E2E provider-scope/late-exclusion/presentation defects fixed independently per Amendment3. Empty provider scope means known_provider_spend_usd present NULL, optional provider array/unattributed keys absent (D-A3.8); no missing provider evidence represented as zero. Existing frozen schemas/freezer/replay and G4 JAR remain historical unchanged. Full source/tier/negative-control history retained in earlier receipt/report sections and external report backups.

Limitations: finite local SYNTHETIC scope, one integration test skipped (reported, not a zero-skip claim); legacy unpinned P1 presentation retained only as authorized offline compatibility. Seal-time membership is bundle-specific. Local ledger is not a distributed fence. Unbounded state TTL/cross-version recovery remain unproven. Resource samples are not continuous peaks; per-container caps unchanged. No paid/provider/key/cloud call, host JDK, push/merge or gate signoff. USD0.

RESUME_POINT: STOP WAVE-07A execution. Advisor reviews P5.1/P5.2 receipts and final external execution report, then owner may authorize separate WAVE-07B (P5.4 MP-004, P5.3 final T01?T12 and unsigned G5 packet). Do not execute WAVE-07B from this receipt.


## WAVE-07A FIX1 - P5 wrapper durable ERROR outcome (2026-12-04)
- Code commit: 1e9c026f72676ba0307f51ed053fab720e20b1c2 (branch p5/wave-07-p5).
- Fixed F1: verify_execution now enforces a TrustedContextError boundary on load_proof_snapshot, places descriptor read, oracle, proof validation, and completion read/parse in one post-context error boundary (CutBlocked/RetiredCutError -> NOT_COMPARABLE; unexpected failures -> ERROR with original type: message diagnostic without re-reading unavailable completion.json), and persists ERROR/diagnostic via finalize_p5_execution (optional None rows only when proof status is ERROR/NOT_COMPARABLE).
- Re-verification (unchanged semantics/JAR aec260b5.../mutation evidence reused under D13): failing-first wrapper-before.log (exit 1, 5 failed at 3ddf936), external negative control against 3ddf936 wrapper (exit 1, 11 failed, 2 passed), offline 290 passed (exit 0), P5 integration 27 passed (exit 0), Ruff/format/Mypy/overlay/ADR/strict hygiene exit 0, live healthy P5 execution on JAR aec260b5... (p44-0895777cdf / p44-run-e37ebfb25d4e -> EQUAL / VALIDATED / VERIFIED).
- Project containers torn down cleanly (exit 0); dataforge-postgres and wave06 ledger untouched; USD 0. P5/G5 remain IN_PROGRESS.
RESUME_POINT: Advisor reviews WAVE-07A FIX1 at 1e9c026 + docs commit; owner may then authorize WAVE-07B.


## WAVE-07B FIX1 (2026-12-05)
- **Order:** `docs/ops/prompts/WAVE-07B_FIX1.md` (F1–F4).
- **Commits:** `b2f9961` (`fix(p5.3): restore legacy finalizer verdict; R1 only on P5 path`), `a0bda1e` (`test(p5.3): strict T12 causal control`), `64e9cdd` (`chore(p5.3): successor freeze v5`), plus `docs(p5): WAVE-07B FIX1 evidence`.
- **Evidence:**
  - F1 failing-first: `wave07b/fix1/f1-legacy-before.log` (exit 1, 2 failed / 9 passed) -> `f1-legacy-after.log` (exit 0, 11 passed).
  - F4 failing-first: `wave07b/fix1/f4-503-probe-before-fix.log` (old control exit 0 on 503) -> `f4-503-probe-strict-fails.log` (new control exit 1 on 503).
  - Freeze v5 (`64e9cdd`) runs: `offline-contracts-unit` (`302 passed`), `dry-collect` (`12/12`), `T05` (`1 passed`), `T08` (`2 passed`), `T09` (`2 passed`), `T12` (`6 passed`), `f1-p5-controls` (`19 passed`), `f1-legacy-finalizer` (`21 passed`), `full-integration` (`165 passed, 0 failed, 0 skipped` with `METERPROOF_SQL_DSN`).
  - R6 provenance (`wave07b/r6-reuse-proof.json`), R9 receipts (`T05..T09, T11, T12`, `RUN_MATRIX.md`, `P5.3_receipt.md`, `p5-metrics.json`, `G5_GATE_RECEIPT.md`), CI/hygiene/Gitleaks/claims/teardown clean.
- **Outcome:** `READY_FOR_REVIEW` (`PENDING_OWNER_SIGNOFF`).


### Date

`2026-12-05`

### Task ID

`WAVE-08A` (`P6.1` + non-`obs` `P6.3`)

### Phase / Task

`P6 / WAVE-08A (Phase 0 + Phase 1 P6.1 + Phase 2 non-obs P6.3)`

### Files Touched

- Phase 0–1 (`5ffded9`..`f577d4f`): `docs/ops/prompts/WAVE-08_P6.md`, `docs/ops/prompts/WAVE-08_AMENDMENT-1.md`, `docs/milestones/core/P6.md`, `docs/milestones/milestones.json`, `core/publication/publisher.py`, `infra/db/versions/0011_read_model_and_least_privilege.py`, `services/verification_api/*`, `tools/meterproof/p6_read_model.py`, `docs/contracts/openapi/verification_api.v1.json`, `docs/contracts/openapi/CHANGELOG.md`, `docs/adr/ADR_007_READ_API_AND_OBSERVABILITY.md`, `infra/compose/{compose.yaml,Dockerfile.verify_api,.dockerignore}`, `tests/integration/{test_migration_smoke.py,test_p6_migration_0011.py,test_p6_verification_api.py,conftest.py}`, `tests/e2e/test_p2_vertical_slice.py`, `tests/unit/{test_p6_verification_openapi.py,test_p6_verification_ui.py}`, `docs/gates/G6/P6.1_receipt.md`
- Phase 2 (`047a2a2`, `13305a9`, plus docs commit): `services/ingestion_api/{app.py,hardening.py,invoice_imports.py}`, `tools/meterproof/p6_backup_restore.py`, `infra/compose/compose.p6-drill.yaml`, `docs/security/{THREAT_MODEL.md,SECURITY_MATRIX.md}`, `docs/architecture/TOOLCHAIN_PINS.md`, `tests/security/*`, `tests/integration/test_p6_backup_restore.py`, `docs/gates/G6/P6.3_receipt.md`, `docs/ops/PROJECT_STATUS.md`, `ai-agent-workspace-pack/_agent_ops/*`

### What Changed / Evidence Produced

- Built versioned read-only `verification_api` + escaped `/ui` + CSP + OpenAPI v1 + migration `0011` (`meterproof_read_model`, `meterproof_view_owner`, `meterproof_read`, SELECT RLS), preserving `0001..0010`, `core/replay/`, and `core/comparator/`.
- Implemented non-`obs` `P6.3` controls: RLS cross-tenant + pooled switch + disabled-policy causal drill, API rate/body/JSON/key-prohibition & guarded CSV hardening, fresh-cluster `pg_dump`/restore parity, `THREAT_MODEL.md`, `SECURITY_MATRIX.md`, Gitleaks/Trivy positive & negative scans, receipts `P6.1_receipt.md` and `P6.3_receipt.md`.
- Marked `SEC-13` (`obs`-coupled WAL pressure & Prometheus alerts), `P6.2`, `P6.4`, and `G6_GATE_RECEIPT.md` explicitly `PENDING`.

### Why

WAVE-08A dispatch (`WAVE-08_P6.md` Rev 2 + `WAVE-08_AMENDMENT-1.md`).

### Tests Run

```text
uv run --locked pytest tests/contracts tests/unit -q  # -> 313 passed (exit 0)
uv run --locked pytest tests/contracts tests/unit tests/security -m "not integration" -q  # -> 316 passed, 14 deselected (exit 0)
uv run --locked pytest tests/integration/test_migration_smoke.py -v  # -> 4 passed at 0010 + 4 passed at 0011 (exit 0)
uv run --locked pytest tests/integration/test_db_contract.py -v  # -> 18 passed on fresh DB (exit 0)
uv run --locked pytest tests/integration/test_p6_backup_restore.py tests/integration/test_p6_migration_0011.py tests/integration/test_p6_verification_api.py tests/security -v  # -> 23 passed (exit 0)
uv run --locked pytest tests/integration tests/security -v  # -> 167 passed, 17 skipped (no cdc/stream), 4 triaged/resolved
gitleaks git/dir (exit 0) + synthetic neg (exit 1); Trivy neg (exit 1), reqs (exit 0, 1 MEDIUM dev pytest), images (upstream Debian/gosu CVEs recorded)
ruff check, ruff format --check, mypy, validate_overlay, check_adr_scores, check_repo_hygiene, compose config  # -> exit 0
```

### Results

WAVE-08A READY_FOR_REVIEW; `INTEGRITY_MATCH=1` across protected artifacts; clean Docker teardown; `dataforge-postgres` untouched; USD 0.

### Bugs Found

- CSV formula bypass with non-tab/space leading control character (`\x01+evil`) hit `CSV_CONTROL_CHARACTER_REJECTED` before `CSV_FORMULA_INJECTION_REJECTED`.
- `Path.__new__` hook in fixture routing failed on Python 3.13 uninitialized `WindowsPath`; replaced with `Path.__init__` and moved above `isolate_p4_transport_population` after catching a 167-byte write to `wave06/transport-database.json` (cleaned back to exact `before` snapshot).
- False-positive secret test literal in `test_p6_hardening.py` caught by Gitleaks and fixed by amending local unpushed Phase 2 commit.
- `test_p6_backup_restore` needed isolated `corrupt_probe` DB and `--exclude-schema=dbt_* / r_*_in / r_*_out` when source DB held prior test scratch schemas.

### Root Cause

- CSV check stripped only specific whitespace chars before formula check; Python 3.13 initializes `_raw_paths` in `Path.__init__`; fixture ordering put `isolate_p4_transport_population` first; whole-DB `pg_dump` included test scratch schemas.

### Fix Applied

- Stripped all leading ASCII `<= 32` or `127` before formula prefix check; moved and switched routing hook to `Path.__init__`; amended test marker; added `--exclude-schema` and isolated `corrupt_probe` DB (`047a2a2`, `13305a9`).

### Git Commit

`13305a9` + docs closeout commit on `p6/wave-08-p6`

### Push Result

Not pushed (local-only per constraints).

### Date

`2026-12-05`

### Task ID

`WAVE-08A-FIX1`

### Phase / Task

`P6.1 + non-obs P6.3 remediation (F01-F09)`

### Files Touched

- `docs/ops/prompts/WAVE-08A_FIX1.md`
- `services/verification_api/{app.py,limits.py,sanitize.py,storage.py}`
- `tools/meterproof/{p6_read_model.py,p6_backup_restore.py}`
- `infra/db/versions/0011_read_model_and_least_privilege.py`
- `services/ingestion_api/{app.py,auth.py,hardening.py,invoice_imports.py}`
- `tests/unit/test_p6_sanitization.py`
- `tests/integration/{test_p6_migration_0011.py,test_p6_verification_api.py,test_p6_backup_restore.py}`
- `tests/security/test_p6_hardening.py`
- `docs/gates/G6/{P6.1_receipt.md,P6.3_receipt.md}`, `docs/security/SECURITY_MATRIX.md`, `docs/milestones/core/P6.md`, `docs/ops/PROJECT_STATUS.md`, `_agent_ops/{HANDOFF.md,IMPLEMENTATION_LOG.md,REPO_MAP.md}`

### Summary

Remediated co-advisor review findings F01-F09 on `p6/wave-08-p6` (`e0492db..b901db1`) with failing-before and passing-after controls for each finding (`wave08/fix1/f01..f06-{before,after}.log`), full protected `cdc`+`stream` integration+security regression (`191 passed, 0 failed, 0 skipped`, `wave08/fix1/f07-full-regression.log`), offline contracts/unit (`327 passed`) & security (`332 passed`), CI lint/format/mypy/overlay/ADR/hygiene/Gitleaks checks, F09 per-file SHA-256 baseline (`0` diffs across `wave06`/`wave07`/`wave07b` + ledger), and clean project-only teardown (`dataforge-postgres` untouched, USD 0).

### Git Commit

`e0492db`, `a628502`, `5153c6f`, `173c08f`, `4852b44`, `b901db1` + FIX1 docs commit on `p6/wave-08-p6`

### Push Result

Not pushed (local-only per constraints).

## WAVE-08A FIX1 executor handoff verification (2026-12-05)

- Tested source SHA: `b901db1ce807e5403c25a52b98c1667a8eba2a63`; local docs evidence commit `c8f0b9b` is present. FIX1 receipts keep this code SHA separate from later documentation commits.
- F08 failing-first validation against the original `b901db1` receipts: exit 1, 19 invalid hash lengths/mismatches/abbreviated SHA-256 values (`wave08/fix1/f08-before.log`). Refreshed bindings: 29 artifact hashes are full 64-hex values and match the declared file objects; all pinned image/JAR digests are full; exit 0 (`wave08/fix1/f08-after.log`).
- Final CI-equivalent checks: Ruff check/format, mypy (213 source files), overlay, ADR scores (ADR-007 Option A 4.90), and strict hygiene pass; logs under `wave08/fix1/{ruff-check,ruff-format,mypy,overlay,adr,hygiene-strict}.log`.
- Gitleaks final history/tree scans exit 0; synthetic PAT negative control detects one finding and exits 1 as expected. An absolute-root tree invocation hit the configured `PACK_MANIFEST.json` path allowlist false positive; rerunning from the repo working directory was clean. Logs: `gitleaks-git-verified.log`, `gitleaks-dir-final.log`, `gitleaks-neg-verified.log`.
- F07: 191 passed, 0 failed, 0 skipped at the tested SHA; both Connect-dependent P4 tests passed. F09: manifests match with zero per-file diffs; prior Phase 2 `INTEGRITY_MATCH=1` was only a metadata match and is now labeled accordingly.
- Project-only `docker compose ... down -v --remove-orphans` exit 0; no `meterproof` containers or volumes remain; `dataforge-postgres` remains healthy. USD 0; no provider/key/cloud calls, host JDK, push, merge, PASS, or signoff.

## 2026-12-06 — WAVE-08A FIX2 executor closeout

### Date
`2026-12-06`

### Task ID
`WAVE-08A_FIX2`

### Phase / Task
`P6.1 R01/R04; non-obs P6.3 R02/R03; documentation closeout`

### Files Touched
- `services/verification_api/sanitize.py`, `tools/meterproof/p6_read_model.py`, `services/ingestion_api/invoice_imports.py`, `tools/meterproof/p6_backup_restore.py`
- P6 sanitization, verification API, hardening, RLS, and backup/restore tests
- `docs/ops/prompts/WAVE-08A_FIX2.md`, P6.1/P6.3 receipts, P6 milestone/status, and project-owned `_agent_ops` records

### What Changed / Evidence Produced
- R01 accepts only allowlisted diagnostic reason codes with fixed rendered templates; the read boundary filters directly planted values across JSON/HTML. R02 hard-link no-clobber installation is coordinated with the database transaction. R03 compares normalized column, type, and default ACLs in addition to existing scoped maps. R04 binds OpenAPI bytes to the Git object and validates receipt artifacts with `git show <ref>:<path>`.
- Source commits: R01 `e3a4f91` (includes the FIX2 order), R02 `71e0516`, R03 `0119bba`; tested source SHA `0119bbaf97343e1c8f507ba78eb7829185c1b0db`.

### Why
Close the four residual co-advisor findings R01-R04 and stop for advisor review without WAVE-08B, signoff, gate PASS, push, or merge.

### Tests Run
- FIX1 source replay: `r01-before-exact.log`; FIX2 sanitization: `r01-after-pinned.log`, `r01-api-after.log`.
- R02 concurrency/F05: `r02-before.log`, `r02-after.log`.
- R03 restored-only grant: `r03-before.log`, `r03-after.log`.
- R04 receipt validator: `r04-before.log`, `r04-after.log` (`--ref 0119bbaf97343e1c8f507ba78eb7829185c1b0db`).
- Offline tests: `offline-contracts-unit.log`; P6 full-profile integration/security: `p6-full-profile-integration-security.log`.
- CI checks: `ruff-check.log`, `ruff-format.log`, `mypy-after.log`, `overlay-final.log`, `adr-final.log`, `hygiene-strict-final.log`.
- Gitleaks: `gitleaks-git.log`, `gitleaks-dir-final.log`, `gitleaks-negative-control.log`.
- Historical per-file manifests: `before-db-controls-manifest.json`, `after-full-profile-sha256-manifest.json`, `final-manifest-diff.json`.

### Results
- R01 before: 5 failed / 2 passed; after: 20 sanitization tests passed and 1 real API integration test passed.
- R02 before: both concurrent imports succeeded; after: 2 controls passed, with one winner and one rejected loser, no loser rows, and no staging file.
- R03 before: verifier accepted the restored-only column grant; after: real restore test passed, including fail-before-revoke and verify-after-revoke.
- R04 before: one OpenAPI object hash mismatch; after: 0 receipt hash errors.
- Offline contracts/unit: 333 passed (one Starlette deprecation warning). P6 full-profile integration/security: 27 passed. Ruff check/format and Mypy (213 files) passed; overlay and ADR checks passed.
- F09 before/after: 0 diffs across 169,604 files plus the ledger. Pinned Gitleaks history/tree scans found no leaks; the synthetic negative control detected one expected finding. Full 191+ regression not rerun because changes stayed within the authorized FIX2 P6/API/restore/test scope.
- USD 0; no provider/key/cloud calls or host JDK. Owned Compose project removed; `dataforge-postgres` remained healthy and untouched. Obs-dependent work remains pending.
- Strict hygiene reports four session-generated `__pycache__` directories. Removal awaits the user confirmation required by the repo-hygiene skill; strict hygiene has not passed.

### Bugs Found
R01 metadata disclosure; R02 check-then-replace coverage race; R03 missing restored column ACL comparison; R04 CRLF-bound OpenAPI digest.

### Root Cause
Free-text incident metadata was not structured, coverage destination installation was an overwriting check-then-rename, restore snapshots omitted column/default ACLs, and receipt validation used checkout bytes for the OpenAPI digest.

### Fix Applied
Fixed-template diagnostic codes and read filtering; atomic no-clobber hard-link install inside the wrapper-owned transaction; normalized column/type/default ACL comparison; working-receipt validator using Git-object artifact bytes and external file bytes.

### Git Commit
R01 `e3a4f91`; R02 `71e0516`; R03 `0119bba`; documentation closeout commit pending.

### Push Result
Not pushed. No merge, gate PASS, or owner signoff.

## 2026-12-06 — WAVE-08A FIX2 documentation closeout status

### Date
`2026-12-06`

### Task ID
`WAVE-08A_FIX2_CLOSEOUT`

### Phase / Task
`Documentation and external execution report closeout`

### Files Touched
- `docs/gates/G6/P6.1_receipt.md`, `docs/gates/G6/P6.3_receipt.md`, `docs/milestones/core/P6.md`, `docs/ops/PROJECT_STATUS.md`
- Project-owned `_agent_ops` records and the external WAVE-08A execution report

### What Changed / Evidence Produced
- Local documentation commit `3da33e34c68e1ae5ac0fd5c5145c86b61c484327` records FIX2 evidence separately from tested source SHA `0119bbaf97343e1c8f507ba78eb7829185c1b0db`.
- External report now has the FIX2 findings table and ends `Result: STOPPED` pending permission to remove four session-generated cache folders for strict hygiene.

### Why
Keep the closeout truthful while the repo-hygiene skill confirmation remains unanswered.

### Tests Run
```text
No new tests; all FIX2 test and integrity evidence is in the preceding WAVE-08A FIX2 execution-log entry.
```

### Results
Tracked docs and closeout report are complete; strict hygiene remains unpassed. No cache folder was removed without authorization.

### Bugs Found
None beyond the four already remediated FIX2 findings; hygiene stop is an approval dependency, not a product defect.

### Root Cause
Not applicable.

### Fix Applied
Documentation/status closeout only.

### Git Commit
`3da33e34c68e1ae5ac0fd5c5145c86b61c484327` (documentation closeout; local-only).

### Push Result
Not pushed. No merge, gate PASS, or owner signoff.
