ADVISOR REVIEW — WAVE-07A (P5.1-P5.2) — ACCEPTED

**Reviewed:** branch `p5/wave-07-p5` @ `6795d6d` vs main @ `1f0286b`. Advisor review, 2026-12-04.

**Scope:**

- Base order: `docs/ops/prompts/WAVE-07A_P5.1-P5.2_CODEX.md`.
- Amendments 1–3 (D-A3.1..D-A3.8).
- `WAVE-07A_FIX1.md`.

**Executors:**

- Codex Sol medium: Phases 0–3 and the start of Phase 4.
- Gemini 4 Hydrogen high: Phase 4 takeover after a quota handoff, Amendment 3 and FIX1.

**Co-advisor reviews** (Sol xhigh, read-only, a fresh session each time):

- `D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-07A_COADVISOR_REVIEW.md`:
  - P5.1 CHANGES_REQUIRED (F1 MAJOR).
  - P5.2 APPROVE.
  - Phase 4 APPROVE.
- `D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-07A_FIX1_COADVISOR_REVIEW.md`:
  - F1 RESOLVED.
  - P5.1 APPROVE.
  - 0 BLOCKER / 0 MAJOR / 0 MINOR.

## Advisor overall check (executed)

**CI-scoped commands.** For each of `3ddf936` and `6795d6d`, I ran
`git archive` into a scratch directory, then `uv sync --locked --all-groups`,
then the CI-scoped commands.

| Check | `3ddf936` | `6795d6d` |
|---|---|---|
| `ruff check` | 0 | 0 |
| `ruff format --check` | 0 (196 files) | 0 (198 files) |
| `mypy` | 0 (176 files) | 0 (178 files) |
| pytest contracts+unit | 0 (284 passed) | 0 (290 passed) |
| `validate_overlay` | 0 | 0 |
| `check_adr_scores` | 0 | not re-run |
| hygiene | 0 | 0 |

**Frozen paths.** I ran:

```
git diff 1f0286b 3ddf936 -- tests/fixtures/p1_sandbox 'contracts/jsonschema/*.v1.schema.json' \
  tests/fixtures/contracts/schema_examples.json infra/db/versions pipelines/sql_spike core/replay \
  tools/meterproof/freeze_manifest.py
```

The only change in those paths is the authorized NEW `verifier_diff.v1.schema.json`.

`git diff 3ddf936 6795d6d -- core/comparator core/publication/publisher.py` is empty.

## Decisions taken during the wave (advisor; the owner may override)

**Amendment 1.** The no-tools/no-oracle import rule applies only to new P5
modules. The legacy replay imports are grandfathered, recorded as a RISK, and
covered by a guard test.

**Amendment 2.** A receipt is a member of the cut when both of these hold:

- `first_observed_at <= as_known_at < admitted_at`;
- the receipt is admitted in the sealed snapshot.

The Java admitted-at cutoff was removed failing-first.

**Amendment 3 / D-A3.7 / D-A3.8.** These fix the P2 E2E regressions that
Phase 2 introduced.

- **Provider scope.** The rule is the same in dbt, the oracle and Java. Provider
  scope applies when either of these holds:
  - at least one `external_provider_scope` list is non-empty;
  - an in-cut PROVIDER receipt exists.

  Otherwise `known_provider_spend_usd` is NULL and the other two provider keys
  are absent. Missing provider evidence is never shown as zero spend.
- **Late receipts.** On the pinned path, the oracle reports post-cut exclusions.
- **P2 E2E.** The test runs the oracle on the pinned cut. A test-only mapping
  table bridges exactly two presentation differences. The frozen P1.3 expected
  facts and their manifest stay byte-identical.

## Per subphase

| Subphase | Verdict | Evidence |
|---|---|---|
| P5.1 | ACCEPT | Comparable-scope preflight, NOT_COMPARABLE/ERROR mapping and `verifier_diff.v1`. `finalize_p5_execution` admits only EQUAL with passing coverage. FIX1 persists ERROR for every wrapper failure after the trusted context (failing-first 5 fail; negative control 11/13 fail; 27 integration passed; live EQUAL/VERIFIED on JAR `aec260b5…`). |
| P5.2 | ACCEPT | Semantics note and a 13-case manual reference with three-way exact parity (SQL / live Flink / oracle). There are 11/11 valid mutants killed: SQL 4, Java 3, comparator 2, oracle 2. On the 7 engine mutants: false-VERIFIED 0/7, publications blocked 7/7, exact-key localization 7/7. The final latest-JAR suite gave 9 EQUAL results (T04 both orders, both terminal boundaries, T03, T10 x3, T01). |
| Phase 4 | ACCEPT | Integration 148 passed, 1 disclosed skip. P2 E2E passed. Docker Maven 26 passed. Gitleaks 0/0/1. The claims audit came with its negative control. Teardown was clean. One concurrent-runner interruption is disclosed: the affected logs are marked INVALID and were rerun cleanly. |

The final healthy JAR is `aec260b5fcc216af54177fd0a1f3d23f1bd316f433d35d1fd45121c4cced6117`. The accepted G4 JAR `d2e05ee6…` is preserved unchanged as historical evidence.

## Carry-overs (MINOR / RISK, into WAVE-07B or later)

- The oracle keeps a legacy unpinned presentation profile, used only for
  offline P1-fixture replay. Unifying it needs an owner decision.
- The legacy replay imports are grandfathered (Amendment 1).
- Seal-time membership is bundle-specific.
- The local ledger is not a distributed fence.
- Unbounded state TTL and cross-version recovery are unproven.
- `p4_cdc.py` is oversized, and Java has 5 lines over 200 characters
  (WAVE-06 MINORs).

## Result

WAVE-07A is accepted at `6795d6d`. P5 and G5 remain IN_PROGRESS, and no gate is marked PASS.

The next order is WAVE-07B:

- P5.4 MP-004;
- P5.3 final T01–T12;
- metrics;
- the unsigned G5 packet.

WAVE-07B starts after the owner authorizes it.
