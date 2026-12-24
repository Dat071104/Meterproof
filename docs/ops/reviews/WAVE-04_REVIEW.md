# ADVISOR REVIEW — WAVE-04 (P2.1–P2.4, R-D4, G2 packet)

Reviewed: branch `p2/wave-04-p2.1-g2` @ `6b30fe0` (source tip `adf651a`) vs `p1/wave-03-p1.1-g1` @ `3d9561d` vs `main` @ `26bb764`.
Reviewer: Claude Code (advisor), 2026-12-02. Independent read-only lanes run in Orca: Lane A GPT-6.1 Sol xhigh (P2.1/P2.2), Lane B GPT-6 Luna max (P2.4 + independence), Lane C Gemini 4 Hydrogen (P2.3). Every MAJOR below was re-traced by the advisor in code; lane findings that did not survive are listed at the end.

## Checks I re-ran (scratch venv outside the repo, `uv run --locked`)

| Command | Result |
|---|---|
| `python -m pytest -p no:cacheprovider tests/contracts tests/unit -q` | exit 0, **96 passed** (matches D2) |
| `ruff check --no-cache infra core services tools tests` / `ruff format --check` | exit 0 / exit 0, 83 files |
| `mypy infra core services tools tests` (MYPYPATH=tests/integration, two helpers excluded) | exit 0, 70 files |
| `validate_overlay.py`; `check_repo_hygiene.py` | exit 0; exit 0, 0 artifacts |
| `git show adf651a` (R-D4) | only annotations, `type: ignore[import-untyped]`, removed blank lines |
| `git status --short` before/after | clean |

Not re-run: Docker integration (49+1 skip) and the vertical-slice E2E — accepted from the receipts' external logs; the executor reruns them in FIX2.

## Verdicts

| Item | Verdict | Blocking findings |
|---|---|---|
| P2.1 schema/constraints | **APPROVE stands** (P2.1_REVIEW) | A2 touches the observation index; its resolution is owned by FIX2 F2 and may add revision 0004 |
| P2.2 ingest/outbox/worker | **CHANGES_REQUESTED** | A1, A2 |
| P2.3 provider/invoice adapters | **CHANGES_REQUESTED** | C1 |
| P2.4 SQL/dbt reference | **CHANGES_REQUESTED** | B1, B2, B3 |
| R-D4 lint/type debt | **APPROVE** | — |
| G2 packet | **NOT_READY** (see `G2_GATE_REVIEW.md`) | all of the above |

What holds (verified): server-derived provider binding — body identity fields rejected, tenant checked before persistence, `hmac.compare_digest`, fail-closed on missing/unknown credentials (`services/ingestion_api/auth.py`); receipt + outbox written in one transaction; all SQL parameterized; five append-only tables with mutation triggers; fault tests use real subprocess exits; SQL/dbt, oracle and SQL spike share no reducer; the comparator only canonicalizes and compares; MP-004 is a real mutant (an always-EQUAL comparator fails the test) and the exercised path persists `published_eligible=false`; candidate digests are canonical and ordered by case ID.

## Findings

### MAJOR (block G2)

- **A1** `services/ingestion_api/storage.py:89-114` and `services/durable_worker/normalizer.py:50-70` — `INSERT … ON CONFLICT (tenant_id, provider_attempt_id) DO NOTHING`, then the re-read compares request and binding but **not** `provider_generation_id`. Sequence: two generation-free `REQUEST_INTENT` receipts create attempts X and Y with null generation; APP receipts then link generation G to X and to Y. Both are accepted; the attempt rows stay null, so `uq_provider_attempt_generation` and `enforce_provider_generation_attempt_link()` (0002:318-431, fire only on `provider_attempts`/`provider_observations`) never see G twice. `source_receipts` has no cross-attempt generation guard (only `uq_source_receipt_generation_link` per receipt). dbt test `linked_provider_receipts_match_attempt_generation.sql` checks PROVIDER vs APP on the *same* attempt only. One generation → two attempts violates the generation identity rule and INV-01 cardinality. Fix → FIX2 F1.
- **A2** `services/durable_worker/normalizer.py:191-200` with `infra/db/versions/0002_core_schema.py:179-181` — `uq_provider_observation_generation` allows one observation per (provider, account, generation) ever, but the worker's `ON CONFLICT (tenant_id, source_receipt_id)` does not cover that index. A later, valid PROVIDER receipt for an already-observed G (re-observation, or unlinked → linked) is accepted by the API (202) and then fails in the worker on every retry until DEAD. Accepted evidence silently becomes a poison job. Fix → FIX2 F2 (decision D1).
- **C1** `core/evidence/adapters/openrouter_generation.py:60-70,163-165` with `core/evidence/adapters/common.py:118-143` — APP observations with `provider_generation_id: null` are skipped (`continue`) and never reconciled with `unknown_register`; `covered_generation_ids` is shape-checked only. If the register omits an L3 timeout, coverage returns `COMPLETE` instead of `UNDETERMINED`. INV-04/INV-06 fail-open on inconsistent inputs. Fix → FIX2 F5.
- **B1** `pipelines/dbt/models/staging/stg_price_policies.sql:5-13` with `0002_core_schema.py:51-58` — dbt selects the live policy row by version/currency/rounding and uses its current `unit_price_usd`; the frozen manifest's price and effective date are not compared, and `price_policies` has **no** append-only trigger. Updating the row after freeze changes the candidate under the same manifest. INV-05/INV-07. Fix → FIX2 F7.
- **B2** `tools/meterproof/freeze_manifest.py:234-245` — APP and PROVIDER generation sets are collected by `provider_generation_id` only. RISK-0020 makes several provider accounts per tenant the supported configuration and the contract scopes generation IDs per account, so a collision can mark a missing generation as retrieved (false coverage). `replay_manifest.v1` types these as strings, so the fix is fail-closed (D3). The oracle has the same id-only keying (`independent_oracle/oracle.py:210`), but there it fails safe (lower spend or conflict → DIFFERENT/UNDETERMINED); it is deferred to P3 (D4). Fix → FIX2 F9.
- **B3** `tools/meterproof/freeze_manifest.py:510-511` — any non-empty `correction_window_policy` is accepted while dbt always applies `first_observed_at <= as_known_at` (`stg_source_receipts.sql:40`). A manifest can declare one policy while the candidate uses another. INV-06/INV-07. Fix → FIX2 F8.

### MINOR (fix in FIX2, do not block alone)

- **A3** `infra/db/versions/0003_provider_source_binding.py:31-37` — the validated `ck_source_receipt_provider_binding_generation` makes `0002 → 0003` fail on any populated DB with generation receipts; `test_migration_smoke.py:135` drops core tables before upgrading, so this path is untested. No populated 0002 database exists (pre-release), so: fail fast with an explicit message + populated test → F3.
- **A4** `services/ingestion_api/app.py:121`, `services/durable_worker/worker.py:250` — caller-controlled `source_event_id` (newlines allowed by the frozen schema) is logged raw → log-line forgery. INV-10 log integrity → F4.
- **C5** `core/evidence/adapters/invoice_csv.py:66-69,118-125` — a UTF-8 BOM is reported as `INVALID_CSV_HEADER` instead of `INVALID_CSV_ENCODING` (`INVOICE_CSV_v1.md:10`); empty `expected_segments` yields `COMPLETE`; no negative tests for `INVALID_CSV_ENCODING/HEADER/ROW`, `INVALID_TIMESTAMP` or invoice log redaction → F6.
- **C2** `core/evidence/adapters/openrouter_generation.py:248` — PROVIDER `occurred_at` takes the APP time. This **follows** `docs/contracts/FIELD_ORIGIN_MAP.md:18` ("app's UTC clock … not provider creation time") and is tested, but differs from the P1.2 builder (`services/spike_app/provider_evidence.py:124-125`, provider `created_at`) and from `DOMAIN_SPEC_v1.md:17` ("source event time"). Not a P2.3 defect; contract ambiguity → decision D5, reconciled in P3.1.
- **C4** `openrouter_generation.py:204,223-227` — an unlinked provider record makes the whole snapshot `INVALID_SNAPSHOT` (fail-closed) instead of an unattributed `UNDETERMINED` item (DEC-0013). The P1.2 snapshot has none. Limitation line + P3 item, no code change now.
- **R-D4** — `jsonschema # type: ignore[import-untyped]` instead of a stub package; acceptable.

### Lane findings not upheld or re-scoped
- Lane A asked to reopen P2.1 for A2: re-scoped — the index is a valid P2 policy once the API rejects instead of poisoning (D1); history moves to P3.1.
- Lane A rated A3 MAJOR: downgraded — no populated database exists; fail-fast + test is sufficient pre-release.
- Lane C rated C2 MAJOR: downgraded — the adapter follows FIELD_ORIGIN_MAP; the conflict is between contracts.

## Acceptance checks
| Item | Evidence | State |
|---|---|---|
| P2.2 auth/binding, atomic outbox, crash tests | `docs/gates/G2/P2.2_receipt.md` | ok for tested paths; A1/A2 sequences missing |
| P2.3 UNDETERMINED/INCOMPLETE controls | `docs/gates/G2/P2.3_receipt.md` | ok for given register; C1 inconsistency path missing |
| P2.4 dbt 16 models/115 tests, two baselines, MP-004 | `docs/gates/G2/P2.4_receipt.md` | ok; B1/B3 negative controls missing |
| R-D4 behavior-free | commit `adf651a` | ok |

## Owner decisions needed
None beyond reading D1–D5 in the fix order (owner may veto any before pasting/launch). No cost, push or merge involved.

## Next
Execute `docs/ops/prompts/WAVE-04_FIX2_CODEX.md` on the same branch, then `/meterproof-advisor review WAVE-04-FIX2` and `gate G2`.
