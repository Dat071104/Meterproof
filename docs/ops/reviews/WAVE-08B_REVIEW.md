ADVISOR REVIEW: WAVE-08B (P6.2 observability, obs-dependent P6.3/SEC-13, P6.4 local-demo release, unsigned G6 packet). ACCEPTED WITH ONE DISCLOSED RESIDUAL

**Reviewed:** branch `p6/wave-08-p6` @ `a96de3d`, against main @ `a7ff5d5`. Advisor, 2026-12-08.

**Tested source SHAs**, each kept separate from its docs commits:

| Stage | Tested source SHA |
|---|---|
| Phase 3 | `ede634f` |
| P6.4 | `e495101` |
| FIX1 (full C3) | `0f6c094` |
| FIX2 | `fae1bf6` |
| FIX3 | `520f4b2` |
| FIX4 | `0a9c38f` |

**Scope:**
- `WAVE-08B_DISPATCH.md` and `WAVE-08B_AMENDMENT-1.md`;
- `WAVE-08B_FIX1.md` through `WAVE-08B_FIX4.md`;
- `WAVE-08B_FIX3_AMENDMENT-1.md` and `WAVE-08B_D1_DOCFIX.md`;
- WAVE-08 Rev 2 (PHASE 3/4, F7–F14, G9–G19).

## Executors

| Stage | Executor | Notes |
|---|---|---|
| Phase 3, P6.4, E2E reset fix | Gemini 4 Hydrogen high | 10 `fix(p6.2)` commits against a 3-round plan. Advisor-ratified in FIX1 (process only). |
| Phase 4 closeout | Codex `gpt-6-luna` max | Owner's standing quota-fallback rule. |
| FIX1 (F01–F11), FIX2 (R1–R7), D1 doc fix | Gemini 4 Hydrogen high | |
| FIX3 (N1–N5) + Amendment 1, FIX4 (M1, M2, N1) | Codex `gpt-6.1-sol` xhigh, as escalated hard-bug fixer | F03, F06 and F08 had each failed two executor attempts. |

At every handoff the previous writer was confirmed `done` before the next one started, so there was a single writer throughout. Three machine/Orca restarts interrupted live runs. Each interrupted run was torn down project-only and rerun fresh. No interrupted run is used as acceptance evidence.

## Co-advisor reviews

Sol xhigh, a fresh read-only session each time. Reports are in `.meterproof/reports/`.

| Review | Result |
|---|---|
| `WAVE-08B_COADVISOR_REVIEW.md` | CHANGES_REQUIRED: 10 MAJOR and 1 MINOR (F01–F11). |
| `WAVE-08B_FIX1_COADVISOR_REVIEW.md` | F01, F02, F04, F05, F07, F10 and F11 CLOSED. R1–R4 MAJOR, R5–R7 MINOR. |
| `WAVE-08B_FIX2_COADVISOR_REVIEW.md` | R2, R5, R6 and R7 CLOSED. N1–N3 MAJOR, N4 and N5 MINOR. |
| `WAVE-08B_FIX3_COADVISOR_REVIEW.md` | N2–N5 CLOSED. N1 PARTIAL. M1 MAJOR, M2 MINOR. P6.4 APPROVE. |
| `WAVE-08B_FIX4_COADVISOR_REVIEW.md` | M1 and M2 CLOSED. **0 new BLOCKER, 0 new MAJOR**, 1 MINOR (D1, fixed in `a96de3d`). N1 PARTIAL: only the empirical checkpoint/query reservation remains. G6 packet APPROVE_WITH_MINORS and ready for gate review. |

## Advisor overall check (executed)

At each READY point I ran `git archive <HEAD>` into a scratch directory, `uv sync --locked --all-groups`, then the CI-path commands from `.github/workflows/meterproof-ci.yml`. Every command exited 0 at every point:

| Head | ruff/format files | mypy files | contracts + unit passed |
|---|---:|---:|---:|
| `c444550` (FIX1) | 254 | 234 | 371 |
| `7edd485` (FIX2) | 254 | 234 | 380 |
| `7099073` (FIX3) | 259 | 239 | 406 |
| `16421fd` (FIX4) | 260 | 240 | 414 |

Each point also passed `validate_overlay --target .`, `check_adr_scores --root .` and `check_repo_hygiene` (warn-only in the export, strict in the live repository).

I also confirmed the following directly:

- **FIX1 full writer regression (C3)** at `0f6c094`: fresh `full` profile, healthy JAR `cbafb8fa…`, **202 passed, 0 failed, 0 skipped**.
- **P2 E2E:** 1 passed. **MP-004:** COMPLETE.
- **C4:** `integrity_match: true`, 0 diffs.
- **The first FIX1 attempt** had 1 failure. Its log shows a runner environment omission (`UV_PROJECT_ENVIRONMENT`), not a product failure. The rerun is the accepted evidence.
- **Scoped C3 exemption.** FIX2, FIX3 and FIX4 changed no file under `services/`, `core/`, `app.py` or the migrations. I verified this with `git diff --stat`. The order's scoped exemption from a fresh C3 run therefore applies.
- **The one `tools/meterproof/p6_exporter.py` change** in FIX4 adds an optional `deadline` parameter. With its default (`None`), the code keeps the accepted plain `psycopg.connect` path.
- **The `.gitleaks.toml` allowlist** (`0f6c094`) is an AND of the single path `^tools/meterproof/p6_phase3_drills\.py$` and the anchored secret `^MeterproofApi429Rate$`. It is advisor-ratified (FIX2 R7) and cannot mask another token or path.

**Executor evidence accepted on co-advisor verification:**

- **Live Phase 3 at `0a9c38f`.**
  - All 10 alerts fire and resolve live against real Prometheus. Each also has a causal control: with a wrong rule, the expected-firing assertion fails.
  - Three fresh E2E trials and three T03 recovery trials ran, with the `n>=20` percentile guard.
  - Offset-derived lag samples are timestamped.
- **WAL drill, unchanged caps.** Caps: 128 MiB, one shared 120 s envelope, ≤1 MiB per paused DML batch, one `wal_segment_size` per switch, >16 MiB pressure. The co-advisor checked all 324 series observations independently.

  | Run | Total | Headroom | Generated WAL |
  |---|---:|---:|---:|
  | Causal | 41.99 s | 78.0 s | 67.6 MB |
  | Healthy | 56.47 s | 63.5 s | 67.6 MB |
  | Healthy repeat | 52.50 s | 67.5 s | 67.6 MB |

  Each run included:
  - exported-snapshot fresh-cut recovery, reconciled by row IDs and hashes;
  - continued old-slot refusal;
  - admission before every DML, switch, checkpoint, slot and snapshot operation;
  - one absolute deadline covering setup, container checks and alert waits;
  - a real slow-setup abort, which persisted its series.
- **Runbooks:** all eight traversed, **34 PASSED / 0 PENDING / 0 FAILED**. Credential rotation shows, for 4 DB roles and 2 bearer tokens: old credential accepted → rotate → old rejected and new accepted.
- **SEC-13 live tests:** 9 passed, including the positive N1 case and the small-budget refusal.
- **Claims audit:** 20 passed. The negation guard rejects every reviewer mutant (the original 6, the 4 `but` mutants, the 2 FIX2 reviewer mutants, semicolon/yet and enumeration). Legitimate scoped limitations pass.
- **Receipt bindings:** 283, with 0 hash errors. Pinned Gitleaks scans of history and tree are clean, and the synthetic negative control detected its planted token.
- **C4:** complete Compose-lifecycle brackets, 0 diffs over 12,824 / 76,157 / 80,623 files plus the ledger. The ledger SHA is `d272cf65…`.
- **Every run** ended with a project-only teardown. `dataforge-postgres` was untouched. USD 0.

## What is accepted

**P6.2:**
- The `p6_trace` lineage is bound to sealed-cut receipt IDs and hashes and to the report's own P5 proof. Sibling and recovery executions are labelled, and a missing proof shows as unavailable.
- Metric and log labels are bounded, with an `unmatched` sentinel. No raw path appears.
- The exporter fails closed: it omits a series rather than emitting a false zero, and has a source-unavailable alert.
- Nine alerts plus the lost-observation alert, each with a causal control.
- A fixed-seed load test, recovery trials, eight executed runbooks, and lag defined and labelled as offset-derived.

**P6.3 obs / SEC-13:**
- An admission-checked, bounded WAL pressure drill with slot-loss refusal and fresh-cut recovery.
- `meterproof_metrics` role reuse refuses unowned or unsafe collisions, covering memberships, ownership, ACLs and the provenance marker, with real-cluster rollback. Migration 0011 is unchanged.

**P6.4:**
- `compose.p6-demo.yaml`, local only, with the obs profile and a 64-hex Prometheus digest.
- N → N-1 application rollback, and a runtime egress boundary.
- Project-owned teardown, and claims that match the local topology.
- The C1 per-group residual-risk table, presented for owner disposition.

**Amendment 1:** the E2E reset helper's DATABASE-ACL revoke, exactly as authorized, with its mutation note and operational note.

## Residuals carried to G6 (disclosed in the receipts)

1. **N1, empirical checkpoint/query reservation.** The 256 KiB checkpoint/query WAL cost is an empirical reservation, not a derived and enforced worst-case bound. SEC-13's hard-bound claim covers the enforced items only. The co-advisor keeps P6.2 and P6.3-obs at CHANGES_REQUIRED on this single point. This needs an owner disposition.
2. **C1 base-image CVEs.** 174 HIGH/CRITICAL rows across 8 equivalence groups remain OPEN. No newer upstream digest was available at no cost, so the pins are unchanged. This needs an owner decision per group.
3. **The FPW model and deadline** cover the controlled append-only fixture. They do not cover arbitrary databases, unrelated writers or hard real-time OS scheduling.
4. **The Phase 3 round-budget deviation** (10 commits against 3 rounds) is advisor-ratified as a process deviation only. The owner may override it.

## Decision

WAVE-08B is **ACCEPTED** at `a96de3d`, with residual 1 disclosed for owner disposition. No gate is passed. G6 goes to the advisor gate review (`G6_GATE_REVIEW.md`).
