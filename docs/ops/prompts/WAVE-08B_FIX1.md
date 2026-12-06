# WAVE-08B FIX1: observability boundaries, lineage, WAL bounds, alert causality, runbooks, load lag, claims audit, CVE reachability, metrics role, demo digest

**Executor:** Gemini 4 Hydrogen high. The owner has switched AGY accounts. If credits run out, the standing fallback is Codex `gpt-6-luna` max. You are the only writer.

**Branch:** `p6/wave-08-p6` @ `5a82e03`. Do not create a new branch.

**Source:** findings F01–F11 in `D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-08B_COADVISOR_REVIEW.md`. Read it first. Every finding has a file:line reference, a failure scenario or probe, and a fix direction. The advisor accepts all eleven as stated.

**Governing rules (unchanged):** `WAVE-08B_DISPATCH.md` and Amendment 1, plus WAVE-08 Rev 2: FROZEN, ALLOWED WRITES, LIMITS, STOP IF, GIT AND COST, G7, G9–G19. Accepted WAVE-08A code stays unchanged, except where F01 requires a change: request-metrics wiring in both `app.py` files and in `core/observability`.

**Phase 3 round budget, advisor ratification.** Phase 3 used ten fix commits against a 3-round plan. The co-advisor's audit found no loosened threshold, no mock substituted for a live signal, and no skipped assertion. The advisor therefore ratifies the ten commits as a disclosed process deviation. This ratification covers process only. It does not make incomplete evidence acceptable. Record it in the P6.2 receipt and in the G6 packet as "advisor-ratified". The owner may override at signoff.

This FIX1 gets a fresh budget: two evidence-based attempts per finding, then STOP with a RESUME_POINT.

**Rules:**

- Every change starts with a failing-first or causal control. Turn the reviewer's probes into committed tests.
- Put the before and after logs under `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave08\wave08b\fix1\`.
- Run Python with `-B`. If cache deletion is blocked, record the paths and continue.

## Fixes

**F01 (MAJOR): bounded metric and log labels.**
- Use route templates plus an `unmatched` sentinel. Never store a raw path in metrics or in completion logs, including on rejected and 429 requests.
- Controls:
  - 10,000 adversarial paths produce a bounded series count;
  - a path canary never appears in `/metrics` or in the JSON logs.

**F02 (MAJOR): `p6_trace` lineage.**
- Derive receipt membership from the sealed cut's receipt IDs and hashes, not from publication time.
- Bind the report to its own P5 proof and execution. Label sibling or recovery executions separately. Mark a missing proof as unavailable.
- Controls:
  - a receipt outside the cut is excluded;
  - several executions for the same manifest are distinguished;
  - the no-artifact CLI path is covered.

**F03 (MAJOR): hard WAL and disk bounds (G7).**
- Measure actual LSN and WAL growth, including segment switches.
- Enforce per-batch and statement or time budgets.
- Check a reserve on Docker's data disk and on unrelated resources before and during the drill.
- Persist the before, during and after series for disk, LSN and generated WAL.
- After the slot-loss refusal, execute the explicit fresh snapshot or cut recovery.
- If any bound cannot be established live, keep that SEC-13 item PENDING. Do not overclaim.

**F04 (MAJOR): per-alert causal controls.**
- For each of the nine alerts, run its real signal against a wrong or disabled rule. The expected-firing assertion must fail. Then restore the rule and show it passes.
- Include the WAL control: a healthy consumer with no sustained pressure must not fire the alert, checked against live Prometheus.

**F05 (MAJOR): exporter unavailability.**
- When collection fails, do not emit zero backlog, DLQ or commit values. Omit the series or mark it unknown.
- Gate the dependent alerts on source availability, and add an alert for lost observation.
- Test the failure and the restoration with non-zero prior counters.

**F06 (MAJOR): runbooks.**
- Fix the commands (`recorded_at`, and an existing readiness endpoint).
- Execute all eight procedures and record the output and exit code of every step. For credential rotation, show old-credential rejection and new-credential acceptance.
- Crosswalk each procedure to its log, and separate provisioning from rotation.

**F07 (MAJOR): consumer lag during load.**
- Sample a real, explicitly named group, or a clearly defined offset-derived lag, with timestamped numeric observations during load and recovery.
- If that is not obtainable, mark it NOT_MEASURED and keep F9 incomplete.

**F08 (MAJOR): claims-audit negative controls.**
- Add an independent mutant per forbidden affirmative claim class: production-ready, exactly-once guaranteed, 100% accurate or globally complete, guaranteed availability, money saved or synthetic savings. Each mutant keeps all valid disclosures, and each must fail.
- Scoped legitimate verdicts and explicit limitations must still pass.

**F09 (MAJOR): base-image CVE reachability (C1).**
- First, patch where feasible. A newer digest-pinned patch release of `postgres:18.x` and `python:3.13.x-slim` may be pulled at no cost. Record the acquisition. Rerun the affected image tests.
- For every remaining HIGH or CRITICAL CVE, record the affected binary or module, whether it is present on any entrypoint or runtime path, the privileges and the configuration. Use justified equivalence groups, for example "binary not invoked by any service entrypoint", backed by evidence such as process lists and entrypoint inspection. Keep explicit unknowns.
- Present the residual risks for an explicit owner disposition in the G6 packet. Do not present inventory alone as reachability work.

**F10 (MAJOR): `meterproof_metrics` role reuse.**
- Before altering anything, refuse unowned or unsafe collisions, checking memberships, ownership, ACLs and the provenance marker. Alternatively, use a uniquely owned disposable role.
- Add real-cluster collision and rollback controls. Do not weaken 0011.

**F11 (MINOR): demo Prometheus digest.**
- Use the verified 64-hex digest in `compose.p6-demo.yaml` and `TOOLCHAIN_PINS.md`.
- Execute the demo `obs` profile end to end, including exporter connectivity, and add a regression check for the profile.

## Regression and close

**Rerun (with tested SHAs kept separate from docs commits):**

- offline contracts and unit tests;
- the P6.2 observability and live tests, and the alert drills, with the new controls;
- the SEC-13 drills;
- the demo lifecycle, including the obs profile;
- CI-path ruff, format and mypy;
- overlay, ADR and strict hygiene checks;
- Gitleaks plus its negative control;
- `validate_receipt_hashes.py --ref <tested SHA>`.

**Full writer regression:** F01 touches both `app.py` files and `core/observability`, so rerun the FULL writer regression (C3 pattern, fresh full profile, 198 or more tests, zero failures) and the P2/MP-004 E2E.

**C4 manifests:** take them before and after every Compose run. They must show 0 diffs.

**Records:** update the P6.2, P6.3 and P6.4 receipts, the unsigned G6 packet (status stays `PENDING_OWNER_SIGNOFF`, boxes and owner block stay blank), `P6.md`, `PROJECT_STATUS` and the `_agent_ops` records.

**Commits:** explicit paths, one concern per commit. Refresh the repo map with `--stage` before code commits. Do a project-only teardown.

**Limits:**

- USD 0.
- No push, merge, signoff or PASS.
- No provider, key or cloud calls. Never read `openrouter.env`.
- No host JDK.
- Leave `dataforge-postgres` untouched.
- wave06, wave07 and wave07b are read-only.
- Image pulls are allowed only under F09 (patched bases) and F11, and each must be recorded.

**Report:** append a "FIX1" section to `D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-08B_EXECUTION_REPORT.md`. For each of F01–F11, give the commit, the control, and the before and after log paths. Refresh it at each checkpoint with a RESUME_POINT. The last line must be `Result: READY_FOR_REVIEW` or `Result: STOPPED`.
