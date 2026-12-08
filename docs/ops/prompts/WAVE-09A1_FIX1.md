# WAVE-09A1 FIX1 — P7.1 hardening + P7.2 replacement preregistration lock (v2)

Advisor, 2026-12-08. Binding addition to docs/ops/prompts/WAVE-09_P7.md (Rev 2, H1–H19) and
docs/ops/prompts/WAVE-09A1_AMENDMENT_1.md; everything there still applies unless replaced here.

Inputs (read all before writing):
- docs/ops/reviews/WAVE-09A1_REVIEW.md (advisor verdict; findings A1–A3).
- D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-09A1_COADVISOR_REVIEW.md (Sol xhigh; M1–M11, S1–S7 with
  file:line at 0e05a1a). Every M and S item is ACCEPTED by the advisor and is binding here. Its "Fix:" text is the
  required direction.

Branch: p7/wave-09-p7 @ 0e05a1a. Executor: Hydrogen high (only writer). USD 0, no push / merge / tag / PASS.

```text
F0 Start.
   - Verify branch/HEAD 0e05a1a, clean tree except the untracked advisor files WAVE-09A1_FIX1.md and
     docs/ops/reviews/WAVE-09A1_REVIEW.md. Commit both unchanged: "docs(advisor): WAVE-09A1 review and FIX1 order".
   - The v1 lock 43874bf stays in history untouched. Do not edit docs/benchmark/labels.v1.json or PROTOCOL.md v1 text
     in place: v2 lives in new files (labels.v2.json, PROTOCOL.md gets an appended "v2 replacement lock" section or a
     PROTOCOL_v2.md — pick one, state it) plus a DEVIATIONS.md listing every v1 -> v2 change with its finding id.

PART P — P7.1 hardening (M8, M9, M10, M11, S3, S4, S5, S7, advisor A1–A3). Rounds max 3 (H18).
   P1 M8 + M9: evidence index parses receipts at the selected Git ref, validates completeness and metadata
      correspondence, receipt-specific role/assertion adapters (no default FRESH; unknowns with reasons). Golden tests
      for P0.1, G1, G5 T-row, G6 (historical vs current), P6.2. Regenerate the index; frozen receipts unchanged.
   P2 M10 + S7: every owned compose interval in p7_reproduce runs inside the host-side integrity/resource supervisor
      (before/after C4 pair in finally, periodic resource samples, absolute group deadline per H18); failed attempts
      keep their logs in unique attempt directories; timeouts persist partial output. Failing-first unit controls.
   P3 M11 + S5 + A1–A3: REPRODUCE.md becomes an exact procedure for an outside reader: explicit `Set-Location` into the
      clean clone, a `$PY313` variable instead of a hard-coded interpreter path, all env/DSN/connector/slot/path setup,
      expected artifact locations. JAR identity must be checkable WITHOUT a private binary: commit the reference JAR's
      sha256 + entry inventory digest (in-repo JSON) and make tier-c always emit jar-identity status against it; the
      optional frozen-JAR byte comparison stays as an extra. Tier B summary must record every step's exit code and the
      probe assertions (A2). Remove or relabel the stale "Observed Self-Reproduction Run" claims (60.91 s Tier A at
      37e4ce9 = NOT_RETAINED); cite retained per-SHA evidence only; label resource numbers as samples, not peaks.
   P4 S3: schema inventory verify-docs compares structured relation/column/role/policy declarations, or the claim is
      narrowed to exactly what is checked. Deletion/attribute-change negative controls.
   P5 S4: sanitize the published evidence index (keys and values) with placeholders; recursive scan test.
   P6 Rerun cheap verification: offline Tier A in a FRESH clone at the Part P SHA (offline, reusing wave09 caches) and
      the new unit controls. Do NOT rerun Tier B/C here; the advisor reruns all tiers independently afterwards.
   Commit(s): "fix(p7.1): ..." with explicit paths. Update P7.1_receipt.md honestly (independent verification still
   PENDING). CHECKPOINT.

PART L — P7.2 replacement preregistration lock v2 (M1–M7, S1, S2, S6, S5 for P7.2). Rounds max 3 (H18).
   L1 M1: implement the committed cohort orchestrator (tools/meterproof/p7_bench_run*.py) that, through FROZEN
      interfaces only, produces for every primary case: sealed input, SQL candidate (and B0 via p7_bench_sql dbt build
      with its own pre-computation Core fence), real Flink candidate, genuine Core P5 decision and publication attempt
      evidence; capture before bootstrap/teardown; H16 routing; the P2 supervisor; exact case order, identity rules,
      seeds, retry accounting, failed-run retention; protocol/evaluator/collector byte verification at run start/end.
      Wire the LF/CRLF-aware P7 materializer (DEC-0035) into the mutant routes instead of frozen materialize_mutant where
      the frozen byte check would reject the checkout.
   L2 M2: fix SV01–SV08 (and audit every case) so inputs and gold share explicit, bijective, tested identity rules;
      field-level construction references per gold value (authoring record).
   L3 M3 + M4 + S2: scorer rejects duplicate/extra/missing keys and empty gold; metrics use realized scores (keep
      predictions alongside), require the complete declared paired cohort, STOP on missing required arms, localization
      denominator = detected cases per evaluator. Causal controls for each.
   L4 M5: setup conformance binds materialization, source revision/tree, JAR/build provenance, canonical patch digest
      and protocol hashes per case; missing proof = INVALID_SETUP. Tests incl. wrong JAR/tree and non-line-ending change.
   L5 M6: explicit parent/family clustering across classes; publish observation and family counts separately; recount
      H8 honestly. If fewer than 10 fully covered SHOULD_VERIFY families are actually executable, record the shortfall;
      never pad.
   L6 M7: collector takes one consistent read-only snapshot with full provenance (tenant/run/scope/period/origin/
      manifest/SQL execution/stream execution), keeps candidate_payload and pointer history, and returns NOT_MEASURED
      unless bound attempt/exception evidence exists for DENIED/STALE/NOT_ATTEMPTED.
   L7 S1 + S6: B1 missing vs NULL sentinels and currency/unit/disjointness validation; transitive import-closure test
      with a two-hop negative control.
   L8 Feasibility (authorized, bounded): before the v2 lock you MAY run at most TWO live FEASIBILITY_PROBE cases
      end-to-end with the L1 orchestrator (one healthy control, one mutant), under the P2 supervisor and H18 limits,
      evidence under wave09\09a\p7.2\feasibility\. They are marked FEASIBILITY_PROBE, disclosed with outcomes, and
      excluded from confirmatory observations. Use them to measure per-case wall time and produce a cohort schedule
      estimate (groups, expected hours, checkpoint points) in the protocol. Fix orchestration defects they reveal BEFORE
      locking. Do not run the cohort.
   L9 Commit the replacement lock together (protocol v2, labels.v2.json, manifest, orchestrator, collectors,
      evaluators, scorer, metrics, tests, DEVIATIONS.md, schedule): "feat(p7.2): replacement preregistration lock v2".
      Update P7.2_receipt.md to the actual code (S5). CHECKPOINT.

F9 Close: Phase 4A checks again (offline contracts/unit, ruff/format/mypy, overlay/ADR/strict hygiene, Gitleaks +
   negative control, claims audit + negative control, evidence-index validator), records (_agent_ops, PROJECT_STATUS,
   DEC entry for the v2 lock), project-only teardown, final C4 pair. Commit "docs(p7): WAVE-09A1 FIX1 evidence".
   Report: append a "FIX1" section to D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-09A1_EXECUTION_REPORT.md
   with a finding-by-finding table (M1–M11, S1–S7, A1–A3 -> commit, test, evidence path, status). End with
   "Stage: WAVE-09A1 FIX1 LOCK_REVIEW_REQUESTED" then "Result: READY_FOR_REVIEW"; any STOP -> "Result: STOPPED".

STOP IF (in addition to the order's list): a fix needs a FROZEN change; a feasibility probe shows the primary cohort
cannot be produced through frozen interfaces (record what is missing, STOP, do not redesign the cohort silently);
any C4 difference; a finding survives two evidence-based attempts.
```
