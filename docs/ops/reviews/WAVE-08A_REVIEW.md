ADVISOR REVIEW: WAVE-08A (Phase 0, P6.1, non-obs P6.3). ACCEPTED

**Reviewed:** branch `p6/wave-08-p6` @ `36d1a7c` (tested source `647bf93`), against G5 main @ `a7ff5d5`. Advisor, 2026-12-06.

**Scope:**
- `docs/ops/prompts/WAVE-08_P6.md`, Rev 2 (F1–F14, G1–G19, DISPATCH SPLIT G18);
- `WAVE-08_AMENDMENT-1.md`;
- `WAVE-08A_FIX1.md`, `WAVE-08A_FIX2.md`, `WAVE-08A_FIX3.md`.

## Executors

| Stage | Executor | Commits |
|---|---|---|
| Phase 0–2 and FIX1 F01–F06 | Gemini 4 Hydrogen high | through `b901db1` |
| FIX1 F07–F09 and closeout | Codex `gpt-6-luna` max, under the owner's standing quota-fallback rule | `c8f0b9b`, `93bdd84`, `db3ea63` |
| FIX2 R01–R04 | Luna max | `e3a4f91`, `71e0516`, `0119bba`, docs `3da33e3`..`28ab204` |
| FIX3 | Codex `gpt-6.1-sol` xhigh, as escalated hard-bug fixer | `5451574`, `98bbb99`, `f547f59`, `647bf93`, docs `36d1a7c` |

Hydrogen ran out of AGY credits during FIX1, so Luna took over. FIX3 was escalated to Sol because the F05→R02 line had failed two executor attempts. At each handoff the previous writer was confirmed `done` before the next one started, so there was a single writer throughout.

## Co-advisor reviews

Sol xhigh, read-only, a fresh session each time:

| Review | Result |
|---|---|
| `WAVE-08_ORDER_CRITIQUE.md` | Folded into the order as G1–G19. |
| `WAVE-08A_COADVISOR_REVIEW.md` | P6.1 and P6.3 CHANGES_REQUIRED: 7 MAJOR, 2 MINOR (F01–F09). |
| `WAVE-08A_FIX1_COADVISOR_REVIEW.md` | 5 findings CLOSED, 4 PARTIAL. Residual R01–R03 MAJOR, R04 MINOR. |
| `WAVE-08A_FIX2_COADVISOR_REVIEW.md` | R01 and R04 CLOSED. R02 PARTIAL (MAJOR). New N01–N03 MINOR. P6.1 APPROVE_WITH_MINORS. |
| `WAVE-08A_FIX3_COADVISOR_REVIEW.md` | R02, N01, N02, N03 CLOSED. **P6.1 APPROVE. P6.3-non-obs APPROVE_WITH_MINORS.** One MINOR (DEC-0025 attribution), fixed in this review commit. |

## Advisor overall check (executed)

**Offline checks.** I ran `git archive 36d1a7c` into a scratch directory, `uv sync --locked --all-groups`, then the CI-path commands from `.github/workflows/meterproof-ci.yml`. Every command exited 0:
- `ruff check` and `ruff format --check`: 235 files
- `mypy`: 215 files
- pytest contracts and unit: **346 passed**
- `validate_overlay --target .`, `check_adr_scores --root .`, `check_repo_hygiene --root . --warn-only-artifacts`

I ran the same checks at `db3ea63` (FIX1 closeout). They were also all 0, with 327 passed.

**Strict hygiene at `28ab204`.** The FIX2 executor's sandbox blocked deletion of four ignored `__pycache__` directories (10 `.pyc` files) that its own session had generated. I verified their contents, removed them, and reran strict `check_repo_hygiene --root .`: 0 findings, exit 0. This is recorded in the execution report.

**Executor evidence accepted on co-advisor verification:**
- FIX1 full writer regression at `b901db1`, run fresh with the `full` profile (cdc and stream), `METERPROOF_SQL_DSN`, P5 proof smoke and the healthy JAR `cbafb8fa…`: **191 passed, 0 failed, 0 skipped**. Both Connect-dependent P4 tests passed.
- FIX2 and FIX3 changed only P6 wrapper, restore and test paths. Under the order's scoped exemption, each ran a fresh full-profile P6 integration and security suite instead of the full regression: FIX2 27 passed, FIX3 **28 passed / 0 / 0**.
- Per-file SHA-256 manifests of wave06, wave07 and wave07b plus the ledger, taken before and after every Compose run: **0 diffs**. Counts are 12,824 / 76,157 / 80,623. The manifest SHA is `81cdd126…`; the ledger SHA is `d272cf65…`.
- Gitleaks, pinned and network-disabled: history and tree scans clean; the synthetic negative control detects its planted token.
- Each wave ended with a project-only teardown. `dataforge-postgres` was untouched. USD 0.

**Frozen paths.** Unchanged: 0001–0010 migrations (byte-identical to `a7ff5d5`), the CSV evidence adapter, replay and comparator, dbt and Flink business code, and the publisher CAS/admission logic. The G1 serializer extraction is byte-equivalence tested.

## What is accepted

**P6.1:**
- A read-only `/v1` verification API with a separate read registry and no downgrade from an invalid credential to anonymous.
- Anonymous access bound to the SYNTHETIC `public_demo` tenant.
- Operator-approved incident projections with structured metadata only: reason codes and typed substitutions. All absolute path forms, UNC, `file:` URIs and free-text prompts are rejected at write time and stripped at read time.
- The OpenAPI contract at `docs/contracts/openapi/verification_api.v1.json`.
- An escaped demo UI with a CSP.

**P6.3 (non-obs):**
- Migration 0011 adds the `meterproof_read_model` schema and RLS. It reuses an existing role only after an inventory check plus a provenance marker. Planted-collision upgrade tests run on a real cluster, and in-0011 rollback has been proven.
- Bounded streaming body reads.
- Canonical rate-limit keys, with bounded LRU/TTL stores for unauthenticated traffic.
- The CSV import wrapper is rejection-only. It installs coverage with no-clobber publication, and each claimant holds a reservation until its own transaction outcome is known.
- Backup/restore verification compares:
  - trigger enabled state and definitions, and function definitions;
  - schema, relation, column, type, function and default ACL maps, normalized independently of order;
  - policies, full pointer and movement history, and sequences.
  It also runs restored-login controls on two tenants, with negative controls for a disabled trigger, an extra grant and a column grant.

## Limitations carried forward (disclosed in receipts)

- A process crash can leave a coverage reservation behind. Later claimants wait a bounded 30 s, then are rejected; the reservation is never stolen, so the operator must recover it. Host crash and ambiguous commit acknowledgement are not claimed.
- File locking was executed on Windows only. The Linux semantics are source-reasoned only.
- Restore is logical DB/report recovery only. It does not claim whole-system CDC/Flink recovery or cluster-wide role/database/tablespace parity.
- HIGH/CRITICAL OS CVEs in the pinned `postgres:18.7` and `python:3.13.9-slim` base images remain OPEN for P6.4.
- Still pending for WAVE-08B:
  - SEC-13 obs and WAL drills;
  - P6.2 observability;
  - P6.4 local-demo release;
  - the unsigned G6 packet.

## Decision

WAVE-08A is **ACCEPTED** at `36d1a7c` plus this review commit. No gate is passed; G6 remains IN_PROGRESS.

The owner authorized P6 as a whole ("ok làm P6 đi"), and G18 says WAVE-08B is "dispatched separately after the advisor review". On that basis the advisor dispatches WAVE-08B on the same branch, from this checkpoint.
