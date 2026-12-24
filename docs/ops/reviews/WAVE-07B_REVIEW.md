ADVISOR REVIEW — WAVE-07B (P5.3–P5.4 and the unsigned G5 packet) — ACCEPTED

**Reviewed:** branch `p5/wave-07-p5` @ `97a2cc5` against WAVE-07A accepted @ `ca68f2d`. Advisor, 2026-12-05.

**Scope:**
- `docs/ops/prompts/WAVE-07B_P5.3-P5.4.md` (Rev 2: E1–E12, R1–R9);
- `WAVE-07B_AMENDMENT-1.md`;
- `WAVE-07B_FIX1.md`.

**Executor:** Gemini 4 Hydrogen high. When the first account ran out of credits, the owner switched accounts.

**Co-advisor:** Sol xhigh, read-only, a fresh session each time:
- order critique: `WAVE-07B_ORDER_CRITIQUE.md`. It found 4 MUST-FIX and 5 SHOULD issues, folded into the order as R1–R9.
- wave review: `WAVE-07B_COADVISOR_REVIEW.md`. P5.3 CHANGES_REQUIRED, P5.4 APPROVE, packet CHANGES_REQUIRED. It found 1 MAJOR and 3 MINOR issues.
- fix re-review: `WAVE-07B_FIX1_COADVISOR_REVIEW.md`. All four findings F1–F4 RESOLVED. P5.3 APPROVE, P5.4 APPROVE, packet READY_FOR_REVIEW. One new non-blocking MINOR (N1) was found and is fixed in this review commit.

## Advisor overall check (executed)

**CI-scoped commands.** For each of `5eb96e6` and `6795d6d`/`97a2cc5`, I ran `git archive` into a scratch directory, then `uv sync --locked --all-groups`, then the CI-scoped commands.

At `5eb96e6`:
- `ruff check`: 0
- `ruff format --check`: 0 (210 files)
- `mypy`: 0 (190 files)
- pytest contracts+unit: 0 (300 passed)
- `validate_overlay`, ADR scores, hygiene: 0

At `97a2cc5`, the co-advisor's fresh offline run gave 302 passed.

**Frozen paths:** `git diff ca68f2d 5eb96e6` over these paths is empty:
- the P1 sandbox fixtures;
- the v1 schemas;
- the migrations;
- `pipelines/sql_spike`;
- `core/replay`;
- `freeze_manifest.py`;
- `core/comparator`;
- `publisher.py`.

The only change in `core/publication/verification.py` is R1. After FIX1, R1 applies only to the P5 path; legacy `finalize_execution` is byte-identical to `ca68f2d`.

**Reviewer clean-environment replay of MP-004.** This is the P5.4 Verification step: `docs/gates/G5/MP-004/REVIEWER_REPLAY.md`.
- It ran from a new detached clone at `97a2cc5` on a fresh stack with JAR `cbafb8fa…`, and exited 0.
- 155 business, verdict, count and pointer fields are equal to the executor freeze run.
- The only differences are runtime identities: bundle, LSN, manifest and timestamps.
- Teardown was clean.

## Decisions taken during the wave

These are advisor decisions; the owner may override them.

- **R1 freeze exception.** This was authorized by the owner when the order was launched. P5 classifies a specifically evidenced, known missing mandatory segment as INCOMPLETE. A genuine timeout remains UNDETERMINED. The legacy finalizer is unchanged, as restored by FIX1.
- **F-07B-1 ruling.** P5_SEMANTICS_NOTE:62 makes the late-knowledge exclusion apply to every source kind. The dbt filter (`f9d5b33`) and the Java emission (`1da96fc`) were corrected failing-first under the order's FROZEN exception for defects measured against the written semantics. The oracle was already correct. The corrected build is the new healthy JAR `cbafb8fa…`, which supersedes `aec260b5…` for new runs; old runs are never relabelled.
- **Amendment 1.** The dbt reference-cut test expected only the INVOICE exclusion, which matched the old defect. It now also expects the two missing items, `app_late` and `provider_late`. The money facts are unchanged, and the independent oracle cross-check matches.

## Per deliverable

| Deliverable | Verdict | Evidence |
|---|---|---|
| P5.4 MP-004 | ACCEPT | See the summary below the table. |
| P5.3 T01–T12 | ACCEPT | See the summary below the table. |
| Phase 4 and FIX1 | ACCEPT | Full integration at v5: 165 passed / 0 failed / 0 skipped, with `METERPROOF_SQL_DSN` set. P2 E2E passed. Docker Maven 27/0/0. Offline 302 passed. Static checks green. Gitleaks history and tree clean; the negative control was detected (exit 1). Claims audit clean; the negative control was detected. Project-only teardown. |

**P5.4 MP-004.** The two scopes run on separate manifests.

- **Covered scope:**
  - Provider attempt A was billed but its app response was dropped. Retry B carries a distinct attempt identifier.
  - The duplicate delivery was retained and produced one effect.
  - V0 was VERIFIED with full invoice coverage.
  - A SQL pricing mutant gave DIFFERENT on exact keys, plus a failure slice, and its publication was denied.
  - V1 was published under the stored fence 1. A stale republish raised StalePublication. V0 read by version is byte-identical.
- **Timeout scope:** it stays UNDETERMINED and is never published.
- **Reproduction:** the executor reproduced the results on a clean stack (business digests equal), and the reviewer replay reproduced them as well.
- **Capsule:** redacted.
- **R4:** the historical replay procedure is documented.

**P5.3 T01–T12.** Each row has a runnable selector, a receipt, and full R9 provenance. All rows pass at their bound freeze:
- v3 or v5, with JAR `cbafb8fa…`;
- T11 is reused from `eae4119` with a function-level R6 proof.

Specific rows:
- T03 has a real crash, a recovery, and an external disabled-idempotency mutant JAR. The no-crash run produced 1 effect; the crash run produced 3.
- T04: both event orders, with finite within/beyond watermark evidence.
- T10: three fresh SQL replays plus three fresh streams, with one shared digest.
- T12: real API authentication, and a strict causal control (FIX1 F4).

Mutation results:
- 8/8 engine mutants killed: 4 SQL, 3 Java, and 1 MP-004.
- 4/4 meta-mutants killed.
- No false VERIFIED.
- Every mutant publication was blocked.
- The 7 manual-population trials are disclosed with `coverage.passed=false`. MP-004 is the eligible-baseline control.

## Carry-overs (MINOR / RISK)

- The oracle keeps its legacy unpinned profile.
- `p4_cdc.py` has not been split.
- Five long Java lines remain.
- CDC ingestion lag and diff micro-timing are NOT_MEASURED.
- The SQLite ledger is local only.
- Unbounded state TTL and cross-version recovery are unproven.
- T12 proves application isolation, not database row-level security (RLS).
- Remote CI has not run, because pushing was not authorized.

## Result

WAVE-07B and FIX1 are accepted at `97a2cc5`. The gate review is in `docs/ops/reviews/G5_GATE_REVIEW.md`.
