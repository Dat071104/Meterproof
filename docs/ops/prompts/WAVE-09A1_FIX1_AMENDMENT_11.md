# WAVE-09A1 FIX1 Amendment 11 — Bounded retry for vanished-container race in Docker stats sampler

Advisor, 2026-12-22. Binding addition to WAVE-09A1_FIX1_AMENDMENT_10.md; everything there, in Amendments 1–9,
FIX1 and WAVE-09_P7.md (Rev 2, H1–H19), still applies unless replaced here. Requires owner ratification before
dispatch.

## Adjudication (advisor)

Live progress at Checkpoint 3.15: r7a, r7b, r7c and r7d live groups were accepted (4/7 groups, 8/14 cases).
The fresh r7e attempts are retained non-acceptance: `r7e-attempt-1` failed before case execution on a Windows
long-path error in `git apply`, `r7e-attempt-2` scored `INVALID_SETUP / MISSING_JAR_BUILD_PROVENANCE` after
real Java/Flink/Core evidence, and `r7e-attempt-3` failed at finalization on a resource-supervisor `docker
stats` EOF. `r7f-attempt-1` and `r7g-attempt-1` were never launched.

`r7e-attempt-3` passed runner-level execution for BOTH Java/Flink mutant cases
(`p7-sd-01-flink-skip-supersede-covered` and `t07-flink-skip-supersede`): offline Maven build, real Flink
run, `check_setup_conformance == VALID/OK`, Core verdicts, realized scores, evaluator decisions, valid
bundles and C4 diff = 0; 45/45 resource samples had `oom_killed_any = false` and >= 238.38 GB free disk.
Finalization then raised `IntegrityError: Resource supervisor failure: ['resource_sample_error: docker stats
resource sample failed (1): EOF\n']` after `run_summary.json` was written.

| Location | Fact |
|---|---|
| `tools/meterproof/p7_integrity.py` | `sample_docker_stats()` captures `docker ps -q` IDs, then runs `docker stats --no-stream *ids` and `docker inspect *ids` with zero retry on transient vanished-container races. |
| Live `r7e-attempt-3` | Ephemeral `--rm` Maven build container `thirsty_goldstine` exited `0` and auto-removed itself between `docker ps -q` and `docker stats --no-stream *ids` (`17:26:20Z` gap between samples 19 and 20). Docker Desktop exited `1` with `EOF`, or could emit `No such container` / `No such object`, or `-- / --` memory while exiting. |
| `tools/meterproof/p7_reproduce.py` | `run_supervised_compose_interval` records `resource_sample_error` and raises `IntegrityError: Resource supervisor failure` at finalization. |

This is a Docker sampler TOCTOU race, not a route-evidence, comparison, label, scorer, provenance or frozen-code
defect. Do not relax the scorer, route contract, OOM/disk/daemon fail-closed checks or frozen code. r7a–r7d
accepted results stand; `r7e-attempt-1..3` remain retained non-acceptance untouched.

```text
A11-P1 (OpenCode opencode2/deepseek-v4.1-flash, sole writer under Antigravity coordination; failing-first)
   - In tools/meterproof/p7_integrity.py add narrow pure helper `_is_transient_container_vanish_error(stderr)`
     returning True ONLY for ephemeral container disappearance errors (stripped/any-line `eof` case-insensitive;
     or `no such container` / `no such object` / `is not running`), explicitly excluding daemon-down and
     connection errors (`cannot connect to the docker daemon`, `daemon is not running`, `permission denied`).
   - Keep `sample_docker_stats(*, max_attempts: int = 3, retry_delay_s: float = 0.5)` backward-compatible
     (keyword-only defaults; validate `max_attempts >= 1`, `retry_delay_s >= 0.0`). On retryable transient
     `docker stats`/`docker inspect` failures or Docker `-- / --` placeholder memory, sleep `retry_delay_s`
     (if > 0) and re-run from a fresh `docker ps -q`. Never retry `docker ps -q` failures, non-transient Docker
     errors, or other malformed memory strings; raise RuntimeError when transient errors exhaust retries or
     placeholder memory persists on the final attempt. Include `transient_retry_count: attempt - 1` in the
     returned dict only when `attempt > 1`.
   - Failing-first unit controls in tests/unit/test_p7_integrity.py: transient EOF on stats, transient
     `No such object` on inspect, transient `-- / --` placeholder memory; negative controls proving persistent
     EOF exhausts retries with RuntimeError, non-transient daemon/permission errors raise on attempt 1 with
     zero retries, persistent/malformed memory raises, and surviving-container `OOMKilled=true` is still
     flagged after a retry.
   - Full P7 unit suite, Ruff check, Ruff format --check, Mypy and git diff --check all native 0; refresh
     repo-map. Commit (explicit paths): "fix(p7.2): retry transient vanished-container race in docker stats
     sampler". Completed at 9c0a441c2290e04a7ea11d3c6ca3e3a7b4c391ea.

A11-P2 (OpenCode, same lane; docs only)
   - Record Amendment 11 and A11-P1 handoff in docs/ops/prompts/WAVE-09A1_FIX1_AMENDMENT_11.md,
     ai-agent-workspace-pack/_agent_ops/{HANDOFF.md,IMPLEMENTATION_LOG.md,PROJECT_CONTEXT_CARD.md} and
     docs/ops/PROJECT_STATUS.md; validate_overlay and git diff --check native 0. Commit (explicit paths):
     "docs(ops): record amendment 11 and A11-P1 handoff".

A11-P3 (executor) Re-rehearse ALL SEVEN r7a-r7g offline on the A11-P1 code commit
   9c0a441c2290e04a7ea11d3c6ca3e3a7b4c391ea (and its ops HEAD).
   `p7_integrity.py` is in `route_lock_inventory()`, so Amendment 6 M3 applies to the full seven-group matrix.
   Use fresh rehearsal roots under probe-r7 (do not reuse or edit earlier rehearsal roots); each `--rehearse`
   must remain strictly offline (no Docker or Docker Desktop required), exit native 0, and produce and
   validate both setup-contract.json and evidence-contract.json with their journal hashes. Any failure is
   STOP for advisor replan.

A11-P4 (executor) Start Docker Desktop before live runs. After A11-P3 is 7/7, resume live execution serially:
   - r7a, r7b, r7c and r7d are already accepted (4/7 groups, 8/14 cases); do not rerun them.
   - r7e-attempt-1, r7e-attempt-2 and r7e-attempt-3 are retained non-acceptance. Use exactly one fresh live
     r7e-attempt-4 launch on the A11-P1 commit and re-pinned ops HEAD.
   - Only after r7e is accepted, run fresh r7f-attempt-1 and r7g-attempt-1 serially (next unused attempt
     numbers). Same STOP rules as Amendment 7 N3 and Amendment 8 P4/P5: any route-evidence or comparison
     defect in p7 code, or any other new root cause, is STOP for advisor replan; Amendment 2's single corrected
     retry remains only for a new orchestration root cause.
   - After r7g, preserve the planned COVERAGE_SHORTFALL STOP (the nine incompatible shapes if still uncovered).
     Do not proceed to L9, F9 or the P7.2 cohort. No PASS or gate signature.

Clocks and counters (owner-authorized):
   - M2 plumbing corrections: 4/5 total, explicitly counting Amendment 11; manifest-path remains 1/2.
   - E4: fresh 8-hour window anchored from the next `live_started` (first `live_started` of A11-P4 /
     r7e-attempt-4); dev and rehearsal time is outside E4.
   - H18: 7-hour ceiling unchanged (07:00:00), 03:23:11.832 (12191.832 s) carried; the 4-hour checkpoint
     (14400 s) is 00:36:48.168 (2208.168 s) ahead; 03:36:48.168 remaining until ceiling.
   - Cost: USD 0; OpenCode Free (`opencode2`, DeepSeek V4.1 Flash 1214 Free / Muse Ember 1.1 Free, no fast
     variant) under Antigravity coordination.
   - No push/merge/amend/rebase; no gate PASS/signature.
```

Report: same execution report, new checkpoints after 3.15; record A11-P1 fail-before and pass-after evidence,
changed files, full P7/Ruff/format/Mypy/diff exits, the exact A11-P3 rehearsal receipts on 9c0a441, and the
serial A11-P4 live outcomes. End with "Stage: WAVE-09A1 FIX1 LOCK_REVIEW_REQUESTED" then
"Result: READY_FOR_REVIEW"; any STOP -> "Result: STOPPED".
