# WAVE-09A1 FIX1 Amendment 4 — advisor continuation after the r7a environment STOP

Advisor, 2026-12-09. Binding addition to WAVE-09A1_FIX1_AMENDMENT_3.md and Amendment 2 (Rev 2); everything there, in
FIX1, Amendment 1 and WAVE-09_P7.md (Rev 2, H1–H19) still applies unless replaced here.

Context: Luna max stopped E4 at r7a (execution report, Checkpoint 2.22 and the final STOP receipt). The corrected
retry `probe-r7/r7a-attempt-3` reached case p7-sv-01-single-success, which failed in 0.944 s with
`PackageNotFoundError: No package metadata was found for dbt-core`. Runner native exit 1; C4 diff 0
(d664b27d…); protocol end-check matched; project teardown complete; dataforge untouched. The STOP was correct under
Amendment 2 ("an E4 invocation fails after its one corrected retry").

## Adjudication (advisor)

Root cause is a launcher-environment regression, not an M7, C4, route, label or frozen-code issue, and it does not
require a package download:

| Evidence | Value |
|---|---|
| `probe-r7/r7a-attempt-3/r7a/runner-launch.json` `python` | `C:\Users\ADMIN\miniconda3\python.exe` (base interpreter) |
| `probe-r7/r7a-attempt-3/r7a/h16/` | no uv project environment was created |
| r6 precedent (execution report, Checkpoint lines for `probe-r6-h16-attempt-2`) | copied the retained P7.1 wave09 uv cache into the fresh H16 root, then `uv sync --locked --offline --all-groups --python <3.13.9>` exited 0, 76 locked packages, no network |
| `probe-r6-h16-attempt-2/uv-env/Lib/site-packages` | contains `dbt_core-1.11.17.dist-info` |
| `tools/meterproof/p5_mutation_adapter.py:91` | `importlib.metadata.version("dbt-core")` (where the case failed) |

Exporting `UV_PROJECT_ENVIRONMENT` has no effect when the runner is started by a bare interpreter. The two r7a
launcher failures (attempt 2: file-path import; attempt 3: interpreter outside the locked environment) both occurred
before any dbt build, SQL/Flink row, Core decision or M7 collector call. M7 stays CORRECTED OFFLINE / LIVE NOT
MEASURED. The advisor records an explicit continuation here; this is not a waiver of any other STOP condition.

```text
K1 Runtime-environment admission guard (failing-first, p7 code only; frozen runners untouched).
   - In the p7 runner's preflight, BEFORE C4-before capture, Compose bootstrap or any case: refuse admission unless
     (a) sys.prefix resolves to the exported UV_PROJECT_ENVIRONMENT, (b) the interpreter version equals the recorded
     explicit Python patch, and (c) every distribution the selected routes import or query by metadata (at least
     dbt-core, dbt-postgres, psycopg; derive the rest from the route modules, cite file:line) is installed at the
     exact version pinned in uv.lock. On refusal exit non-zero with ENVIRONMENT_NOT_ADMITTED and start no Docker or
     C4 work. Record sys.executable, sys.prefix, Python patch and the checked distribution versions in the run
     evidence.
   - Unit controls must FAIL before the change and pass after: base-interpreter prefix, missing dbt-core metadata,
     version drift against uv.lock, and the admitted case. Keep the existing 92 tests green.
   - Commit: "fix(p7.2): admit runner only inside the locked uv environment" (explicit paths, repo-map refresh).

K2 Environment per invocation (replaces the r7a-attempt-3 launch form).
   - Fresh H16 root per invocation as before. Copy (never use in place) the retained P7.1 cache
     <EVIDENCE_ROOT>/wave09/09a/p7.1/repro-work/uv-cache into that root, then
     `uv sync --locked --offline --all-groups --python <explicit Python 3.13.9 path>` with UV_PROJECT_ENVIRONMENT and
     UV_CACHE_DIR pointing at the fresh root. Any network acquisition, unresolved package or non-zero sync = STOP (no
     download is authorized).
   - Launch from the repository root with `<fresh uv-env>\Scripts\python.exe -B -m tools.meterproof.p7_bench_run …`
     (or `uv run --locked --offline --no-sync python -B -m …` with the same exports). K1 must admit the run.

K3 Counters and budget (advisor continuation; recorded, not silent).
   - r7a-attempt-2 and r7a-attempt-3 stay retained as non-acceptance. Record the SV01 attempt as one executed but
     non-accepting case attempt (environment refusal class); it does not consume a matrix slot because no business
     logic ran.
   - Authorize exactly one further r7a launch in `probe-r7/r7a-attempt-4` after K1 and K2. It has no corrected retry
     for launcher or environment causes: any such failure there is STOP. Invocations r7b–r7g keep Amendment 2's
     single corrected retry for a new orchestration root cause.
   - Matrix cap unchanged: 7 groups x 2 cases. Fresh outer E4 budget of 5 active hours starting when K2 begins
     (prior active time recorded, not erased). H18 monitored-live time stays cumulative (about 00:13:49 used); the
     four-hour mandatory checkpoint is unchanged. 60-minute group deadlines unchanged.

K4 Resume Amendment 2 E4 at r7a-attempt-4, then r7b–r7g serially, exactly as written there. Immediate STOP on M7's
   live failure, any C4 difference, protected-path write, resource breach, frozen-change requirement or exhausted
   allowance. If shapes remain uncovered after r7g (expected: nine), STOP with the coverage table and per-invocation
   wall times so the advisor can scope a supplemental authorization; do not start L9.
```

Report: continue the "FIX1 continuation 2 (Luna max)" section (new checkpoints 2.23+); keep earlier checkpoints. End
with "Stage: WAVE-09A1 FIX1 LOCK_REVIEW_REQUESTED" then "Result: READY_FOR_REVIEW"; any STOP -> "Result: STOPPED".
