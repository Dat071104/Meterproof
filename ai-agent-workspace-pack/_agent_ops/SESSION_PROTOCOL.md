# Managed Session Protocol / Giao thuc phien quan ly

Use this file as the durable operating contract for one target repository. It
keeps the agent anchored without requiring it to load every context file on
every turn.

## Scope of Managed Session Permission

Starting a session with `@start-here` authorizes only the creation and updates
of files inside `ai-agent-workspace-pack/_agent_ops/`. It does **not** authorize source, configuration,
dependency, git, commit, push, destructive, or external-service changes. Those
still require the normal confirmation rules.

Use `@start-here --no-ops <goal>` for a chat-only/router-only session that must
not create or update `ai-agent-workspace-pack/_agent_ops/`.

## Session Start: Root Agent Only

1. Read the target repository's `AGENTS.md` or equivalent always-on rules.
2. Run the deterministic checks. Prefer the script; it is read-only:

   ```bash
   python ai-agent-workspace-pack/_agent_ops/tools/session_start.py --root .
   ```

   It reports git state, what changed since the memory was last verified,
   whether `REPO_MAP.md` is stale, unfilled template placeholders, whether the
   implementation log needs rotating, and **who owns this memory**. Unless it
   says the memory is owned by this project (or the folder is new), the memory
   is unproven -- FOREIGN, UNVERIFIED (history cannot be shown, or the stamp is
   damaged) or UNSTAMPED (legacy) -- and it prints only that block and the init
   commands, skipping every section that would read the memory:
   do not resume that task, brief, handoff or rules. Ask the user, then run the
   `init_project_ops.py ... --reset-memory` (complete backup under
   `ai-agent-workspace-pack/_agent_ops/backups/<timestamp>/`, then fresh templates) or `--claim-memory`
   command it prints. Nothing is lost: reset backs up every file first.
   If it reports CONTINUATION, read `ai-agent-workspace-pack/_agent_ops/HANDOFF.md` before anything else
   and set its Status to `consumed` once absorbed.

   **Fallback when Python is unavailable** -- do these by hand:
   `git status --short`; `git rev-parse --short HEAD`; compare HEAD against the
   `Last Verified Commit` in `SESSION_BRIEF.md` and run
   `git log --oneline <sha>..HEAD`; skim `SESSION_BRIEF.md` and
   `CURRENT_TASK.md` for `<placeholder>` text still unfilled.
3. Ensure `ai-agent-workspace-pack/_agent_ops/` exists. If it is absent and managed-session permission
   applies, initialize it with the workspace-pack helper without overwriting
   existing files.
4. Read only `ai-agent-workspace-pack/_agent_ops/SESSION_BRIEF.md`, `ai-agent-workspace-pack/_agent_ops/OPERATING_RULES.md`,
   and -- if a task is already in progress -- `ai-agent-workspace-pack/_agent_ops/CURRENT_TASK.md`.
   Read `ai-agent-workspace-pack/_agent_ops/REPO_MAP.md` before grepping the repository for code. Read
   the project context card, phase cards, decision log, risk register, or
   implementation log only when the active task needs them. `ai-agent-workspace-pack/_agent_ops/INDEX.md`
   lists the full read order.
5. Return a compact **Session Receipt** before substantive work:
   - understood goal and non-goals;
   - context read and important context missing;
   - recommended team and token/risk level;
   - proposed work mode (`solo`, `auto`, `parallel`, or `sequential`);
   - the one clarification or confirmation needed, if any.

The root agent must re-anchor to the Original Goal and Constraints in
`SESSION_BRIEF.md` before an edit, a scope expansion, or a final conclusion.
If they conflict with the current request, stop and ask the user rather than
silently choosing a new direction.

## Work Modes

| Mode | Use when | Behavior |
| --- | --- | --- |
| `solo` | One small, contained task | Root completes it directly. |
| `auto` | Default | Root chooses the least costly useful mode after inspection. |
| `parallel` | At least two independent, read-only workstreams and real child-agent spawning is available | Root spawns 2-4 bounded agents, then merges their evidence. |
| `sequential` | Workstreams depend on each other or native spawning is unavailable | Root runs the same role checks in order in one session. Do not claim parallel execution. |

Do not spawn merely because a request contains two checklist items. A workstream
is independent only when it has a distinct question, bounded paths, and no
shared write target. Native support is capability-detected from the current
harness; model or product names alone are not proof.

When a user clearly asks to use/spawn subagents, the root internally routes the
request as `@work auto --prefer-subagents`; do not ask them to repeat a command.
Recognize contextual equivalents such as "spawn/use subagents", "delegate to
child agents", "gọi/dùng/chia agent con", or "làm/chạy song song bằng agents".
Do not trigger from a mere mention or a general discussion of subagents. First
recommend `parallel`, `sequential`, or `solo` with the reason and cost; actual
fan-out still follows the confirmation rule above.

## Subagent Contract

Real subagents exist for four roles: `tester` and `repo_hygiene_reviewer`
(read-only), `bug_hunter` (read-only, probes one fix direction), and `bug_fixer`
(workspace-write, applies the confirmed fix). Large audit: run `tester` +
`repo_hygiene_reviewer` in parallel, then merge. Hard bug: run several
`bug_hunter` in parallel to probe fix directions, then a single `bug_fixer` after
confirmation. Adapters: `.codex/agents/*.toml` for Codex and
`.claude/agents/*.md` for Claude Code; they point back to the team folders, whose
`SKILL.md` files are the single source of truth. Never present sequential role
checks as parallel work.

The root agent owns planning, user communication, git, external side effects,
context updates, evidence synthesis, and the final recommendation. It sends
each subagent a compact context capsule:

- goal, non-goals, and relevant `AGENTS.md` constraints;
- one assigned question plus allowed paths;
- exact `ai-agent-workspace-pack/_agent_ops/` files to read, if any;
- expected evidence and stop condition;
- no writes to `ai-agent-workspace-pack/_agent_ops/`, no commit, push, or destructive action.

Default to read-only subagents. Do not run concurrent writers in one workspace.
After evidence is merged, use one writer lane for source changes. The root must
warn about token cost and ask before a costly fan-out unless the user has
explicitly approved autonomous parallel work for the current task.

## Working Memory During a Task: `CURRENT_TASK.md`

`SESSION_BRIEF.md` is session-level. `CURRENT_TASK.md` is task-level, and it is
what survives when the conversation context is compacted mid-task. Overwrite it;
never append.

Update it after each meaningful step, not only at the end:

| Event | What to record |
| --- | --- |
| The task starts, waits on a user answer, or finishes | set `## Status`: `in-progress`, `blocked` (waiting on the user), `complete`, or `idle`; `session_start.py` reads it, and a `complete` task is not resumed as live work |
| A file was edited | add it to Files Touched So Far |
| A hypothesis or approach was disproved | add it to Ruled Out / Already Tried, with the evidence |
| The user answered a question | remove it from Open Questions and record the answer's effect |
| The next action changed | rewrite Next Concrete Step |

The **Ruled Out** section carries the most weight. After a context compaction an
agent will otherwise retry an approach that was already disproved, spending
tokens to rediscover a known dead end.

## Context Update / Closure Gate: Root Agent Only

Before reporting a meaningful task as complete, update the smallest applicable
set of `ai-agent-workspace-pack/_agent_ops/` files:

| Change | Required record |
| --- | --- |
| Each meaningful step within a task | `CURRENT_TASK.md`: files touched, dead ends, next step |
| Every managed session | `SESSION_BRIEF.md`: active state, next step, `Last Verified Commit` |
| Meaningful implementation, test, audit, gate, or verification evidence -- including a negative result that changes the next action | append to `IMPLEMENTATION_LOG.md` |
| Durable project/milestone state changed, including a gate being accepted, rejected, or blocked | `PROJECT_CONTEXT_CARD.md` |
| Decision with material trade-offs | `DECISION_LOG.md` |
| New or changed material risk | `RISK_REGISTER.md` |
| A local commit contains staged project code | after tests, run refresh_repo_map.py with --stage; it rebuilds code_index.json and REPO_MAP.md once, then stages only REPO_MAP.md |

### Prompt-Independence Invariant

The task prompt controls the requested deliverable and source scope. It does
**not** decide whether project memory must be updated. In a managed session,
derive closure records from the work actually performed and the evidence it
produced -- never from a list of files in the prompt.

- A missing implementation-log, project-context-card, or decision-log reference
  in a task prompt is never a valid reason to skip a triggered record.
- "Smallest applicable" means **all and only** the records whose table trigger
  occurred. It does not mean only the files the prompt named.
- Start-here with no-ops is the explicit chat-only exception. If the user
  explicitly forbids an otherwise required update, honor that constraint and
  report it as blocked by user direction -- never as not needed.

Do not update unrelated files mechanically. Keep the implementation log factual
and append-only; never put secrets, private data, or unverified claims in any
ops file. Context updates are never staged, committed, or pushed automatically,
except the explicit commit-time repo-map refresh: it stages only the generated
REPO_MAP.md for an already-authorized source commit.

### Commit-Time Repo Map Gate

For every authorized local commit containing staged project code:

1. Run the relevant tests first.
2. Stage the intended source files explicitly.
3. Run the refresh_repo_map.py helper with --stage from ai-agent-workspace-pack/_agent_ops/tools.
4. Review the generated map diff and Git status, then commit.

The helper rebuilds the ignored code index and the tracked Repo Map exactly
once. It refuses to proceed if unstaged or untracked code would make the map
describe a different state than the commit. An opt-in managed pre-commit hook
enforces the repo-map safety gate; never bypass it with --no-verify.

### Closure Receipt (required output)

A prose reminder to "update the smallest applicable set" is easy to skip. Use
this completion order instead: classify actual work against the table, write
every triggered durable record, then print this block before any meaningful
completion report.

Before printing it, run `python ai-agent-workspace-pack/_agent_ops/tools/closure_check.py --root .`
(add `--compact` for a short task). It is read-only: it drafts the rows it can
prove (code changed since `Last Verified Commit`, which ops files were touched)
and marks the rest `MISSING`, `decide` or `unverified`. Resolve every such row,
writing the record first when a trigger fired.

- `--compact` changes presentation only: rows proven updated fold into one line;
  every `decide`, `unverified` and `MISSING` row is still listed and still has to
  be resolved.
- Exit 0 does NOT mean the obligations are met; `--strict` exits 2 while any row
  is `MISSING`.
- The tool is advisory; the receipt remains the agent's statement of what was
  actually written.

```text
Closure Receipt
- CURRENT_TASK.md      : updated (files touched, next step) | not needed (<why>)
- IMPLEMENTATION_LOG.md: appended <date>/<task>             | not needed (<why>)
- SESSION_BRIEF.md     : state + Last Verified Commit -> <sha> | not needed (<why>)
- PROJECT_CONTEXT_CARD : updated (<what>)                   | not needed (<why>)
- DECISION_LOG.md      : DEC-00NN added                     | not needed (<why>)
- RISK_REGISTER.md     : RISK-00NN added/changed            | not needed (<why>)
- REPO_MAP.md          : regenerated                        | not needed (<why>)
```

Rules:

- Every row must resolve to either *updated, with what changed* or *not needed,
  with the reason*. Silently omitting a row is a protocol violation.
- "not needed" is a legitimate answer for most rows on most tasks. The point is
  a deliberate decision on each, not a mechanical update of all.
- A not-needed reason must identify the missing trigger (for example,
  "routing-only: no implementation, test, audit, gate, or verification
  evidence"). "The prompt did not ask for this file" is invalid.
- If an explicit user instruction blocks an otherwise triggered write, say
  "blocked by user direction (<constraint>)"; do not label the record
  not needed.
- Compact form: print each updated row on its own line, but not-needed rows
  that share the same missing trigger may share ONE line, for example
  `- DECISION_LOG, RISK_REGISTER, PROJECT_CONTEXT_CARD: not needed (no trade-off, no new risk, no milestone)`.
  Every ops file must still appear by name.
- The receipt states what was actually written. Do not list a file as updated
  before writing it.
- Routing, questions, and read-only reports do not need a receipt. Anything that
  changed code, produced test/audit evidence, or settled a decision does.

## Log Rotation

`IMPLEMENTATION_LOG.md` is append-only and would otherwise grow without bound --
turning the folder that exists to save context into a context cost of its own.

- Keep the newest 10 entries in the active log.
- Older entries move to `ai-agent-workspace-pack/_agent_ops/archive/IMPLEMENTATION_LOG_<YYYY-MM>.md`.
- `ai-agent-workspace-pack/_agent_ops/LOG_SUMMARY.md` becomes the Tier-1 read; the full log drops to
  Tier 3.

```bash
python ai-agent-workspace-pack/_agent_ops/tools/summarize_implementation_log.py \
    --log ai-agent-workspace-pack/_agent_ops/IMPLEMENTATION_LOG.md \
    --rotate --keep 10 --output ai-agent-workspace-pack/_agent_ops/LOG_SUMMARY.md --force
```

**Fallback when Python is unavailable:** cut the oldest entries out of the log by
hand into the archive file, keeping the log's title and entry template at the
top. Never delete entries; archiving is a move, not a cleanup.

## User-Advisor Contract

The agent remains an advisor, not an autonomous guesser. It must explain what
it understood, identify missing context, recommend the least risky useful path,
and ask one focused question when an answer would materially change scope,
risk, or cost. It should suggest a work mode and explain its benefit/cost; the
user may accept, change, or decline that suggestion.

## Closure Receipt - WAVE-09A1 FIX1 continuation 2 E2 STOP (2026-12-09)

- HANDOFF.md: updated current handoff to E2 ROUTE_INFEASIBLE STOP; r6 history preserved.
- CURRENT_TASK.md: updated with the four continuation commits, exact seven-case blocker and RESUME_POINT.
- IMPLEMENTATION_LOG.md: appended E0/E1/E2 verification, commits, C4 result, STOP reason and RESUME_POINT; rotated to the newest 10 active entries.
- archive/IMPLEMENTATION_LOG_2026-12.md: received the one older active entry through the documented rotation helper; prior archive bytes were preserved and appended.
- LOG_SUMMARY.md: regenerated after rotation; the prior local summary was copied to the fresh E2 audit evidence directory before overwrite.
- SESSION_BRIEF.md: updated state, constraints, Last Verified Commit and RESUME_POINT to `eb995f2`.
- PROJECT_CONTEXT_CARD.md: prepended the current E2 STOP and durable evidence state.
- DECISION_LOG.md: not needed; no discretionary decision was made. Owner/advisor adjudication is required before any case-contract change.
- RISK_REGISTER.md: updated RISK-0029's remediation status and added RISK-0030 for the T06/T07 population/projection conflict; RISK-0028 remains OPEN.
- REPO_MAP.md: not needed after the E1 code commit; the E2 table and closeout edits are documentation/ops only. Repo map refresh at `8c152740` remains valid for code.
- SESSION_PROTOCOL.md: appended this closure receipt.
- PROJECT_STATUS.md: updated current P7 execution status and exact next step; P7 remains IN_PROGRESS, with no G7 PASS/signoff.

RESUME_POINT: No further route work under this authorization. A new scoped order must resolve the T06/T07 case contract and authorize any revised route scope.


## Closure Receipt - WAVE-09A1 FIX1 continuation 2 E3 / E4 matrix (2026-12-09)

- `HANDOFF.md`: current state advanced from adjudicated E2 STOP to E3 committed / E4 matrix pending; earlier E2 and r6 STOP records retained.
- `CURRENT_TASK.md` and `SESSION_BRIEF.md`: updated branch/HEAD, commits, E3 evidence, 14-case plan, remaining nine-shape shortfall and exact RESUME_POINT; these are gitignored session records, content reviewed.
- `IMPLEMENTATION_LOG.md`: appended E3 route/build/matrix evidence and rotated one oldest entry to `archive/IMPLEMENTATION_LOG_2026-12.md`; the active log keeps the newest 10 entries. The prior `LOG_SUMMARY.md` bytes were preserved at `wave09/09a/fix1-continuation-2/g2/e3-closeout-4/LOG_SUMMARY-before-rotation.md`; the helper regenerated `LOG_SUMMARY.md` (native exit 0, log `implementation-log-rotation.log`).
- `archive/IMPLEMENTATION_LOG_2026-12.md` and `LOG_SUMMARY.md`: archive appended by the documented rotation helper; summary regenerated only after preserving prior bytes.
- `PROJECT_CONTEXT_CARD.md`: prepended current E3/E4 status; E2 adjudication history retained.
- `RISK_REGISTER.md`: RISK-0029 remains OPEN with E3/r7/coverage shortfall note; RISK-0030 remains CLOSED; RISK-0028 remains OPEN.
- `PROJECT_STATUS.md`: prepended current P7 E3/E4 status; P7 IN_PROGRESS, P7.2 cohort NOT_RUN, G7 unsigned.
- `DECISION_LOG.md`: no executor decision or case redefinition was made; no new owner decision entry.
- `REPO_MAP.md`: refreshed with `--stage` and committed with E3 code at `acc7a0c`; later changes here are docs/status only.
- Git: E3 code commit `acc7a0c` and matrix commit `38a5105`, both explicit-path commits with Codex trailers; no remote action.

RESUME_POINT: Start with the exact `P7.2_R7_COVERAGE_MATRIX.md`, check runner/process and resources, then decide live admission using the unchanged cap and stop rules.


## Closure Receipt - E4 coverage lock and live preflight (2026-12-09)

- `HANDOFF.md`, `CURRENT_TASK.md`, `SESSION_BRIEF.md`, `PROJECT_CONTEXT_CARD.md`, `RISK_REGISTER.md` and `docs/ops/PROJECT_STATUS.md` now point to `1260b13`, E4 r7 pending, and the explicit nine-shape post-budget shortfall.
- `IMPLEMENTATION_LOG.md`: appended preflight evidence. The previous active `LOG_SUMMARY.md` was copied to `g2/e3-closeout-7/LOG_SUMMARY-before-rotation.md` before the documented rotation helper; rotate to newest 10 and archive any displaced entry without deleting history.
- `DECISION_LOG.md`: no new discretionary decision. The nine-shape shortfall and supplemental STOP are an evidence-based application of Amendment 2's fixed cap.
- `REPO_MAP.md`: matrix runtime-lock code commit `1260b13` refreshed the map with `--stage`; later mutations are ops/docs only.
- Git remains local on `p7/wave-09-p7`; no push, merge, tag, signoff or PASS.

RESUME_POINT: Only the seven committed matrix invocations are authorized. Before each, verify runner identity/ownership and fresh H16 paths; after each, retain P2/C4/resource and teardown results. Any immediate STOP blocks the next group. No L9 before coverage completion; the documented residual shapes require STOP after r7g.


## Closure Receipt - final E3 lock / E4 r7 admission preflight (2026-12-09)

- HEAD is `53a81363ae4f91451cb6debb0f6d8173058313ec`; route hardening/coverage runtime lock committed explicitly and tested.
- `HANDOFF.md`, `CURRENT_TASK.md`, `SESSION_BRIEF.md`, `PROJECT_CONTEXT_CARD.md`, `RISK_REGISTER.md`, `PROJECT_STATUS.md` and `IMPLEMENTATION_LOG.md` updated for E3 final / E4 0-of-7 state. Prior E2 STOP/r6 history preserved.
- Prior `LOG_SUMMARY.md` bytes saved in `g2/e3-closeout-7/LOG_SUMMARY-before-rotation.md`; implementation log rotation is completed separately with the documented helper.
- E4 matrix and offline build receipts are committed/retained; route shortfall after the 14-case budget is explicit and blocks L9 without supplemental authorization.
- C4 is enforced per H17 supervisor for live invocations; no live invocation, protected write or Compose stack has started at this checkpoint.

RESUME_POINT: recheck surviving runner and Meterproof/dataforge state, then run only r7a. H16 export, C4/resource bracket, one-attempt-per-case, and project-only teardown are required. Keep the final report current after each invocation.


## Closure Receipt - final route hardening and E4 invocation admission (2026-12-09)

- `HANDOFF.md`, `CURRENT_TASK.md`, `SESSION_BRIEF.md`, `PROJECT_CONTEXT_CARD.md`, `PROJECT_STATUS.md`, `RISK_REGISTER.md`, and `IMPLEMENTATION_LOG.md` updated to HEAD `53a8136`, 0/7, 0/14, and r7a next.
- `IMPLEMENTATION_LOG.md` has one new E4 entry and now requires rotation; prior `LOG_SUMMARY.md` bytes are preserved at `g2/e3-closeout-9/LOG_SUMMARY-before-rotation.md` before the helper rotates/updates the summary.
- `docs/benchmark/P7.2_ROUTE_CAPABILITY_TABLE.md` is current to E3; `P7.2_R7_COVERAGE_MATRIX.md` is committed and locked. Matrix shortfall remains an explicit STOP before L9.
- No live runner/Compose stack has started. C4 supervision, P2 resources, H16 exports and teardown remain mandatory per actual invocation.

RESUME_POINT: Verify no surviving runner/Meterproof resources immediately before r7a, then execute the exact committed pair. Preserve every invocation directory and record timing/results. Stop after r7g if coverage gaps remain.

## Closure Receipt - restart recovery and fresh r7a admission (2026-12-09)

- H17 first verified the prior C4 PID and P7 runner were absent before any retry. The interrupted probe-r7/r7a directory is unchanged and non-acceptance; no case was executed.
- Advisor ruling: inactive window approx. 17:05–20:05 +07:00 excluded from E4 outer/monitored time. Active elapsed at 20:26:02 was 01:44:36; remaining 03:15:23; monitored live 0/4h.
- H17 resource/ownership checks exited 0; no Meterproof containers/volumes, dataforge-postgres healthy/untouched, >2 GiB free on host and Docker, no OOM. Fresh C4 in r7a-attempt-2 compares to the retained baseline with diff_count 0.
- Fresh H16 validation passed with Python 3.13.9; local pinned Compose images and frozen JAR matched; port 54339 was free/outside exclusions; API-client override absent. No live r7 invocation has begun.
- Execution report has Checkpoint 2.15 with outage evidence, counters, findings, receipts and exact resume path. Handoff/status and implementation log now point to the fresh attempt. No repo-map refresh was required (ops-only edits).
- Git remains local on p7/wave-09-p7; no push, merge, tag, signoff, PASS or cohort run.

RESUME_POINT: Immediately before launch, recheck process/resource ownership and port, then export the full fresh H16 set under probe-r7/r7a-attempt-2/r7a/h16/. Run only r7a's exact two cases under P2/C4/H18 and project-only teardown. After r7g, unresolved matrix shapes are a STOP before L9.
## Closure Receipt - r7a package-entry startup failure (2026-12-09)

- Actual file-path runner process exited native1 before case execution with ModuleNotFoundError for tools.meterproof.p7_bench_manifest; no runner output folder/Compose startup/publication occurred.
- Project-only teardown native0; post-failure C4 capture/compare native0, integrity_match true, diff_count0; no Meterproof resources; dataforge healthy/untouched; H18 disk/memory/OOM passed.
- Offline failing-first/causal evidence: failed file-path entry is retained in attempt2 console log; fresh attempt3 H16 native0, module import native0, and python -m runner --help native0.
- E4 status: runner process starts1, matrix slots admitted0/7, cases0/14, corrected retry consumed0/1, monitored time0/4h. Outage-adjusted active elapsed02:08:32 / 5h, remaining02:51:28.
- Execution report appended Checkpoint2.17; route code/source and matrix are unchanged. No repo-map refresh required.

RESUME_POINT: Use only fresh attempt3 H16, recheck H17/H18/port, invoke the committed r7a pair from the repo root with python -m tools.meterproof.p7_bench_run. This is the one corrected retry for this startup root cause; stop on any second failure or immediate gate.
## Closure Receipt - WAVE-09A1 E4 STOP at r7a (2026-12-09)

- The outage-interrupted 17:01 preflight was preserved as non-acceptance and consumed no retry. The file-path launcher then failed pre-case; its one corrected retry used Python 3.13 package-module form.
- Corrected r7a native exit1 after 828.769s. Only SV01 attempt1 ran and failed in 0.944s before DBT because dbt-core package metadata was absent; MNV02 was not started. No bundle, B1 decision, SQL, Flink or publication evidence.
- Runner protocol end-check matched. Before/after C4 diff0; no cleanup errors. Runner did not write bracket_summary/resource-postflight after the propagated failure; independent post-run resource check exited0, disk reserve preserved, aggregate memory 33,596,375 B, OOM false, Meterproof resources0, dataforge healthy/untouched.
- Final counters: runner process starts2; r7a matrix slot attempted1/7 and accepted0/7; cases1/14; corrected retry1/1 consumed; monitored group13:49; outage-adjusted outer elapsed02:29:24 with02:30:36 remaining at stop.
- Execution report final section records STOPPED. No r7b-r7g, P7.2 cohort, L9, F9, E6, PASS or review request. Untracked Amendment 4 appeared after STOP and was not executed or staged.

RESUME_POINT: Authorization consumed. Preserve all E4 evidence. A future owner-authorized scoped order must address offline dbt-core availability and nine uncovered route shapes; reverify branch/process/resources/C4 before any new action.
## Closure Receipt - Amendment 4 K1 runtime environment admission (2026-12-09)

- Dat owner-ratified Amendment 4 at approximately 21:30 +07; no Sol critique round. K1 source/tests/repo map committed at 8c3c49d.
- Failing-first: missing-guard regression exited1; base Python3.13.9 prefix mismatch and absent dbt-core metadata reproduced.
- Guard refuses wrong sys.prefix, wrong Python patch, missing distribution metadata and exact version drift before C4/Compose/cases. It records interpreter/prefix/patch and all 11 distribution pins. K1 controls include CLI nonzero refusal/evidence and no C4/Docker calls.
- Verification: 100 P7 tests across 10 modules; Ruff, format, Mypy (2 files), git diff check exit0. Actual UV verifier admitted Python3.13.9 and all exact package versions.
- K1 verifier cache is separate under g2/k1-checks-1; copied cache manifest matches retained P7.1 source (7446 files, 155754208 bytes); locked offline all-groups sync native0 in 7.132s. It is not a K2 invocation; new five-hour clock has not started.
- Counters retained: prior E4 active02:29:24; H18 monitored-live00:13:49; attempt3 is one executed non-accepting environment-refusal case attempt, zero matrix slots. No new live runner.

RESUME_POINT: Begin K2 with fresh attempt4 cache copy; that copy starts new 5-hour active budget. Sync locked/offline/all groups with explicit Python3.13.9. Any unavailable cached artifact, network need or nonzero sync is STOP. Then fresh H16/H17/H18/port/C4 before exactly one r7a-attempt-4 using uv-env Python; no launcher/environment retry.
## Closure Receipt - Amendment 4 K2 attempt4 offline environment (2026-12-09)

- K2 new outer budget began 2026-12-09 22:25:56 +07 at the attempt4-specific cache copy. Copy status robocopy1 means successful copied files; 7,446 files /155,754,208 B; source and destination content manifests match SHA 8f7f5f9015f06c231704af4c89800b65a34ba005b4a364ee5fbb6ffacd83d421.
- Required command uv sync --locked --offline --all-groups --python C:\Users\ADMIN\miniconda3\python.exe exited0; 77 resolved, 76 installed, 6.019s. No network/download. Sync log 346c066f5bd6d89d26a6caafd4102809cd8b88fbc828f8e48e980f0b36d2504b7.
- Actual attempt4 H16/runtime admission exited0 under h16/uv-env/Scripts/python.exe; sys.prefix equals UV_PROJECT_ENVIRONMENT; Python3.13.9; 11 exact locked distributions; local DB 127.0.0.1:54339/meterproof; API-client override absent. Admission receipt SHA 3dd24709d21c27098ee85e7b197c81bb79bb8c506cc394507d3f5301d52cbec8.
- A first post-sync shell path assertion reported the venv interpreter missing before calling the guard. The runner remained unstarted; direct path inspection subsequently confirmed the file exists and reports Python3.13.9, then full H16/guard validation passed in a fresh evidence directory. Preserve the earlier empty post-sync-admission directory. No launcher retry has been consumed because K3 has not launched.
- At 22:38:20, K2 elapsed00:12:24, remaining04:47:36. Prior E4 active02:29:24 and monitored-live00:13:49 remain. No matrix slot or case executed; no Docker/C4/runner action yet.

RESUME_POINT: Fresh prelaunch resource/ownership/port/image/JAR and C4 bracket, H16 export under attempt4; then exactly one r7a attempt using the active uv-env Python. No launcher/environment retry.
## Closure Receipt - Amendment 4 K2 passed; K3 r7a prelaunch (2026-12-09)

- K2 cache copy/sync passed: 7,446 files /155,754,208 bytes with exact source/copy SHA identity; locked offline all-groups uv sync native0 in6.019s, no download/network.
- Actual H16/K1 runtime admission in attempt4 venv passed native0 for Python3.13.9, sys.prefix=UV_PROJECT_ENVIRONMENT and 11 exact uv.lock distribution pins. Database is local, unique connector/slot are bound, H16 write paths are within fresh attempt4, temp dirs are fresh/empty and API-client override absent.
- Fresh attempt4 C4 capture/compare native0, integrity_match=true, diff_count0; secret path count1 excludes openrouter.env without reading. H18 resource helper native0: host/Docker disk reserves hold; aggregate memory31,666,995B, OOM false; no Meterproof containers/volumes; dataforge-postgres healthy untouched.
- TCP54339 is outside current excluded ranges and listener-free; local pinned Compose, Maven and disk-probe images verify, frozen healthy JAR identity matches.
- One H16 shell assertion briefly reported missing venv Python before guard invocation; direct verification found the expected interpreter, and the later complete H16/runtime admission passed. This did not invoke the runner, C4, Docker or a case; the directory/log is retained and no K3 launch/retry was consumed.
- At 23:00:26, new K2 outer elapsed00:34:30/5h, remaining04:25:30; prior E4 active02:29:24 remains separate and H18 monitored-live00:13:49 is cumulative. Exactly one K3 attempt4 r7a is authorized, with no launcher/environment retry.

RESUME_POINT: Commit the current K2 ops closeout. Immediately before K3, recheck clean branch/head, runner/C4 absence, resources, port, local images and JAR, and re-export H16 in the launch shell. Use attempt4 uv-env Python -B -m tools.meterproof.p7_bench_run and only the committed r7a pair, explicit healthy JAR, bootstrap/teardown and P2/C4/H18. Any launcher/environment/M7/C4/path/resource failure is STOP. If r7a passes, continue r7b-r7g serially; after r7g, uncovered shapes require STOP before L9.
## Closure Receipt - Amendment 4 K3 STOP at attempt4 launch (2026-12-09)

- K1/K2 passed under owner-ratified Amendment4. Attempt4's one K3 launch began23:29:43 +07 and exited native2 after1.447s. Launch script passed null $root for --protected-root instead of initialized $protectedRoot. Argparse stopped before run_benchmark/K1 admission/C4 supervisor/Compose/cases. Console SHA AF23EEBAF63AC44BBADA4580E9EE6D6EACD1C6B332FDDAD3618C221D7AEAC08D8; journal shows protected_root null; runner output absent.
- K3 allowance1/1 consumed, no retry. Attempt4 cases0; attempt3's earlier SV01 environment-refusal remains non-acceptance, no matrix slot. No K4, r7b-r7g, cohort, L9, F9, PASS or review.
- Post-failure H17 capture/compare native0, C4 diff0; after-manifest SHA 777DC3065E079AC0828664A6D15F604020F89AD9190BAFD918E9A3A7D0B9ED98; diff SHA D664B27D1AD7216FC0A6F8F17391026E162BF3D8EAD5A11EC0A2BB0D47CB1622. Independent resource/memory checks native0, Meterproof resources0, dataforge healthy untouched, OOM false.
- At23:38:24 K2 outer elapsed01:12:28, remaining03:47:32. Prior E4 active02:29:24; H18 monitored-live00:13:49.
- Execution report Checkpoint2.32 ends Result: STOPPED.

RESUME_POINT: K3 consumed and STOPPED. Preserve all attempt4 launch helpers/logs and post-failure C4/resources. Do not run another group or cohort. A new owner-ratified scope is required.