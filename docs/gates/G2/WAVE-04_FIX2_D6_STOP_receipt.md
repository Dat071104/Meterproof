# WAVE-04 FIX2 / Amendment 01 — D6 STOP receipt

Status: BLOCKED before Phase 3; G2 remains IN_PROGRESS, unsigned, advisor FIX2
review pending. Date: 2026-12-02. Executor: Codex. USD 0, zero provider calls.

## Completed checkpoints

- Exact amended start verified: branch p2/wave-04-p2.1-g2 at
  fbaf96a38ddbd42b2d259fe3c1ca0eeb47b93294; exactly four STOP records plus Amendment 01.
  session_start reported owned memory (OWNED); no HANDOFF.md exists.
  Docker 29.9.3 reachable; zero project containers/volumes.
- Phase 0: STOP records dbb269a; amendment unchanged d0113ca.
- Phase 1: 144732ac820e5211ee1ba01ea0fbd345112a0b1a, scoped tester V2 PASS;
  2/3 rounds, 51 passed. See P2.2_receipt.md FIX2 section.
- Phase 2: 7d8d096f24f4ef1812165e638a5036e7d429f426, scoped tester V2 PASS;
  1/3 rounds, 111 passed (contracts/unit plus invoice persistence).
  See P2.3_receipt.md FIX2 section.

## Explicit D6 precondition

Work order: **"If the manifest/sidecar does not carry both values -> STOP."**
The values are selected `unit_price_usd` and `effective_from`.

The production freezer sidecar has both at freeze_manifest.py:341-345.
However, the dbt-consumed manual sidecar built by
tests/integration/test_dbt_seed_fixture.py:165-184 has no `price_policy` key.
The returned variables send this same dict to dbt as `source_manifest`.
The live policy row contains a price/effective date, but obtaining them from
that row would not be evidence that they were frozen in this sidecar.

Read-only precondition command, after setting the work order environment:

```python
import ast
import sys
from pathlib import Path
path = Path('tests/integration/test_dbt_seed_fixture.py')
tree = ast.parse(path.read_text())
for node in ast.walk(tree):
    if (isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)
            and node.target.id == 'manifest' and isinstance(node.value, ast.Dict)):
        keys = [key.value for key in node.value.keys if isinstance(key, ast.Constant)]
        print(f'{path}:{node.lineno}: dbt fixture source_manifest keys = {keys}')
        if 'price_policy' not in keys:
            print('D6 STOP: dbt-consumed sidecar lacks price_policy.unit_price_usd and price_policy.effective_from')
            sys.exit(3)
raise RuntimeError('fixture manifest assignment not found')
```

Actual Python process exit **3**, captured as `$LASTEXITCODE` in PowerShell;
log `D:/DATA_ENGINEER/METERPROOF/.meterproof/logs/fix2_d6_precondition.log`.
Tester /root/phase1_verifier independently reviewed the code/log and confirmed
the STOP. This is a precondition failure, not an F7 regression or acceptance round.
Amendment 01 replaces D7 only; D6's explicit STOP is still effective.

## Per-F evidence

Commands use `uv run --locked --offline --group api --group db --group test
--group lint --group dbt python -m pytest -p no:cacheprovider ... -q`.
All logs below are under D:/DATA_ENGINEER/METERPROOF/.meterproof/logs/.

| F | Failing before | Fix commit | Passing after |
|---|---|---|---|
| F1 | phase1_before: API 201 vs 409; worker/SQL DID NOT RAISE | 144732a | phase1_round2, API/worker/direct SQL controls |
| F2 | phase1_before: API accepted re-observation; worker PENDING/1/UniqueViolation | 144732a | phase1_round2: 409 with zero writes; real unique violation DEAD/1/coded reason |
| F3 | phase1_before: required migration precheck message absent | 144732a | phase1_round2: populated 0002 rejects with exact message; empty upgrade/downgrade/upgrade |
| F4 | phase1_before: FORGED markers appear in log messages | 144732a | phase1_round2: raw value absent, SHA prefix and length |
| F5 | phase2_before: 4 inconsistent snapshots DID NOT RAISE | 7d8d096 | phase2_round1: all controls pass; unchanged coverage tests retained |
| F6 | phase2_before: BOM wrong code; empty expected segments DID NOT RAISE | 7d8d096 | phase2_round1: both pass plus encoding/header/row/timestamp/log tests |
| F7 | f7_db_before: 2 mutations DID NOT RAISE | 144732a (DB trigger only) | phase1_round2: both DB controls pass; dbt guard NOT_RUN, blocked D6 |
| F8 | NOT_RUN; prior D7 STOP resolved by Amendment 01 | none | NOT_RUN |
| F9 | NOT_RUN | none | NOT_RUN |
| F10 | NOT_RUN; STOP records are not milestone reconciliation | none | NOT_RUN |
| F11 | NOT_RUN | none | NOT_RUN |

Exact log names: fix2_phase1_before.log (exit1,9failed), fix2_f7_db_before.log
(exit1,2failed), fix2_phase1_round1.log (exit1,45passed6failed),
fix2_phase1_round2.log (exit0,51passed), fix2_phase2_before.log
(exit1,6failed5passed), fix2_phase2_round1.log (exit0,111passed),
fix2_phase1_mypy.log (exit0,18 files). Phase 1 Ruff and Phase 2 Ruff/Mypy
(5 files) exited 0 in captured task output. Five already-passing F6 controls
are added coverage, not test-first negative controls.

Phase 3: 0/3 acceptance rounds; Phase 4: 0/2; Phase 5 NOT_RUN. No dbt build,
new frozen replay, E2E/MP-004, full ordered integration, project-wide quality,
Gitleaks history/tree or claims negative control was run for final FIX2 acceptance.
No new source-cut/manifest SHA exists for FIX2; do not reuse historical hashes
or green counts as evidence for these new commits.

## Scope, limitations and teardown

- Source_receipt.v1, replay_manifest.v1, schema_examples.json, revision 0002,
  independent_oracle/** and pipelines/sql_spike/** unchanged vs fbaf96a
  (`git diff --exit-code ...` exit0). Amendment's seed policy edit is pending
  Phase 3, not silently applied before D6 is resolved.
- RISK-0022 and OPEN-Q-2/DEC-0018 recorded. P3 card input is documentation only;
  P3 remains NOT_STARTED. F7's installed DB trigger alone does not pin dbt to
  frozen price values. D7' engine checks and cross-binding rejection are pending.
- Read-only tester V2 PASS for completed phases is code/log review only, no
  independent test execution; its initial internally inconsistent Phase 1 FAIL
  was explicitly corrected after re-reading the actual index-violation test.
- `uv sync --locked --group api --group db --group test --group lint --group dbt`
  exited 0 after the first offline DB command lacked cached psycopg-binary.
  Only approved locked PyPI packages downloaded; lock/dependencies unchanged.
- `docker compose -f infra/compose/compose.yaml --profile db down -v --remove-orphans`
  exit0, fix2_d6_teardown.log. Label-filtered project container/volume lists empty.
- STOP closeout validator exit0 (structural only), hygiene exit0 (528 tracked,
  zero artifacts); logs fix2_d6_validator.log and fix2_d6_hygiene.log.
- No key file read, provider/API/cloud call, spend, push, merge, branch or worktree.

## RESUME_POINT

Obtain an advisor/owner amendment resolving D6 for the manual dbt sidecar:
authorize adding the fixture's frozen unit_price_usd/effective_from and updating
its canonical digest, then retain the required fail-closed dbt controls for
missing/mismatched price values. Do not infer that change while D6 says STOP.
The amended start must name the actual HEAD/branch/dirty state. Re-run
`git status --short`, `git rev-parse HEAD`, `git branch --show-current`,
`docker info` and label-filtered Meterproof resource checks, then resume Phase 3
with D7'. Historical D7 STOP remains at WAVE-04_FIX2_STOP_receipt.md.

## Closure Receipt

- CURRENT_TASK.md: updated with committed checkpoints, blocked D6, files and exact resume.
- IMPLEMENTATION_LOG.md: appended Amendment01 Phase1, Phase2 and D6 STOP/closure evidence.
- SESSION_BRIEF.md: updated active task, current source7d8d096, D6 STOP and next step.
- PROJECT_CONTEXT_CARD.md: updated durable partial state and gate/resource/cost limits.
- DECISION_LOG.md: DEC-0018 records pre-approved D1/D5/D7' split and OPEN-Q-2.
- RISK_REGISTER.md: RISK-0022 added; RISK-0021 unchanged.
- REPO_MAP.md: regenerated/staged with both authorized source commits.

closure_check --compact --since fbaf96a exit0; its two ignored-file mtime-only
rows were manually resolved by reading CURRENT_TASK and SESSION_BRIEF. This
is recordkeeping, not acceptance. Skills read: bug-fix-team/SKILL.md,
meterproof-architecture/SKILL.md, meterproof-failure-drills/SKILL.md,
meterproof-evidence/SKILL.md, meterproof-differential-replay/SKILL.md.
Templates/guidelines read: build-team/PONYTAIL_RULES.md,
build-team/SELF_REVIEW_CHECKLIST.md, _agent_ops/SESSION_PROTOCOL.md.
No other skills read. git diff --check exit0 at STOP closeout.
