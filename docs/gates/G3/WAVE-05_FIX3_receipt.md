# WAVE-05 FIX3 executor receipt

Status: IN_PROGRESS — executor evidence complete; advisor review pending. G3 unsigned.
Code SHA: `4a12ac223613a88893266e0ee270e351b87a0149`. Branch: `p3/wave-05-p3.1-p3.4`. Origin: SYNTHETIC (plus SANDBOX historical P1/P2 E2E slice). USD 0.

## Item evidence

| Item | Commit | Expected / observed | Evidence (external `wave05/` directory) |
| --- | --- | --- | --- |
| Advisor order | `9397b0e` | Committed `docs/ops/reviews/WAVE-05_REVIEW.md` and `docs/ops/prompts/WAVE-05_FIX3_CODEX.md` unchanged before source edits. | git log `9397b0e` |
| S1 (R2-N1 MAJOR) | `36710a9` | All-out-of-period in-cut invoice import must yield `invoice_in_scope=true`, `invoice_amount_usd=0.000000000000`, `invoice_delta=0-customer_charge_usd`, `counted_invoice_source_event_ids=[]`, `comparison_status=EQUAL`; non-zero charge denies publication (`MISMATCH`), zero charge allows `VERIFIED`; defense in depth in `core/publication/verification.py` fails closed (`UNDETERMINED`, `INVOICE_NULL_AMOUNT_OR_DELTA`) when an in-scope invoice has `NULL` `invoice_amount_usd` or `invoice_delta`. Before: 6 failed (`DIFFERENT` on `counted_invoice_source_event_ids`; null totals erroneously returned `VERIFIED`; oracle returned `None`). After: 26 passed. | `fix3-s1-before.log` (exit 1); `fix3-s1-after.log` (exit 0) |
| S2 (R2-N2 MINOR) | `56b6c14` | Unresolved generation-bearing timeout wording aligned independently between `pipelines/dbt/models/facts/fct_provider_spend.sql:78` and `independent_oracle/oracle.py:226` (`... but no linked provider receipt; cost is not inferred`), asserting `comparison_status == "EQUAL"` in `test_fix1_resolution.py` and `test_fix2_period.py` (including new `in_period_timeout` case). Before: 2 failed (`DIFFERENT` on `unresolved_items`). After: 7 passed. | `fix3-s2-before.log` (exit 1); `fix3-s2-after.log` (exit 0) |
| S3 (R1b MAJOR) | `4a12ac2` | Freezer seals all admitted invoice imports for tenant/origin/billing period at cut (`invoice_scope.period_import_ids`) inside the same `REPEATABLE READ` snapshot; `evaluate_coverage` denies `UNDECLARED_INVOICE_IMPORT` unless all are declared and pass R1 per-import population equality. Same-period X+Y: selecting X only in full denies (`UNDECLARED_INVOICE_IMPORT`, report/pointer unchanged); selecting both X+Y publishes `VERIFIED`; another-period (`2026-10-01_UTC`) and post-cut (`2026-12-02`) imports ignored. Before: 3 failed (`KeyError` / `passed=True`). After: 17 passed. | `fix3-s3-before.log` (exit 1); `fix3-s3-after.log` (exit 0) |

## Choices and limitations

- `pipelines/dbt/models/facts/fct_customer_charge.sql` and `independent_oracle/oracle.py` remain completely independent implementations (`independent_oracle` imports only Python stdlib and `independent_oracle.temporal`; verified by `test_oracle_import_guard.py`).
- `DEC-0021` temporal semantics remain intact: `invoice_in_scope` comes from candidate membership in the source cut (`first_observed_at <= as_known_at`), while invoice line amounts and `counted_invoice_source_event_ids` apply half-open `[start, end)` filtering.
- `core/publication/verification.py` checks in-scope invoice nullability (`INVOICE_NULL_AMOUNT_OR_DELTA`) in both `invoice_matches` and `finalize_execution`, failing closed before `report_versions`/`report_pointers` without editing frozen `0001-0007`, `0008` upgrade path, frozen v1 schemas, or `pipelines/sql_spike/`.
- `tests/integration/p3_support.py` `oracle_for` removed its redundant `scope.invoice_included` override so the oracle independently derives `invoice_in_scope` from cut membership.
- `tools/meterproof/invoice_population.py` `period_invoice_imports` seals admitted imports joining `invoice_imports`, `outbox_events`, `source_receipts`, and `source_admissions` at `first_observed_at <= cutoff` inside the freezer's `REPEATABLE READ` transaction.
- No paid API/provider/key/cloud operations, push, merge, or gate signoff. Batch replay evidence does not certify unrun Kafka/Flink drills (P4) or global provider completeness.
- DB integration and E2E ran against Docker Compose PostgreSQL on host port `55432` (Windows excluded ranges cover `54329`/`54339`) using external `DBT_TARGET_PATH`, `DBT_LOG_PATH`, `UV_PROJECT_ENVIRONMENT`, `UV_CACHE_DIR`, and `MYPY_CACHE_DIR`.

## Final executed acceptance

Production code SHA: `4a12ac223613a88893266e0ee270e351b87a0149`.
Logs and exit files: `D:/DATA_ENGINEER/METERPROOF/.meterproof/wave05/fix3-*`.

| Command / tier | Observed |
| --- | --- |
| Fresh DB `fix3_accept`; `alembic upgrade head` (`0001` through `0008`) | exit 0; `fix3-fresh-createdb.log`, `fix3-fresh-migrate.log` |
| `uv run --locked pytest tests/integration -q` (with `METERPROOF_SQL_DSN` set) | `117 passed` (0 skipped); exit 0; `fix3-fresh-integration.log` |
| `uv run --locked pytest tests/e2e/test_p2_vertical_slice.py -q` (separate fresh DB `fix3_e2e`) | `1 passed in 81.33s`; exit 0; `fix3-final-e2e.log` |
| `uv run --locked pytest tests/contracts tests/unit -q` | `166 passed, 1 warning` (existing Starlette deprecation); exit 0; `fix3-fresh-offline.log` |
| `uv run --locked ruff check infra core services tools tests independent_oracle pipelines` | exit 0; `fix3-fresh-ruff.log` |
| `uv run --locked ruff format --check infra core services tools tests independent_oracle pipelines` | `142 files already formatted`; exit 0; `fix3-fresh-format.log` |
| `uv run --locked mypy --cache-dir D:/DATA_ENGINEER/METERPROOF/.meterproof/wave05/fix3-mypy-cache infra core services tools tests` | `Success: no issues found in 123 source files`; exit 0; `fix3-fresh-mypy.log` |
| `uv run --locked python tools/meterproof/validate_overlay.py --target .` | structural PASS; exit 0; `fix3-fresh-overlay.log` |
| `uv run --locked python tools/meterproof/check_adr_scores.py --root .` | 6 ADRs PASS; exit 0; `fix3-fresh-adr.log` |
| Strict `check_repo_hygiene.py --root .` (no `--warn-only-artifacts`) | 602 tracked files, 0 artifacts; exit 0; `fix3-fresh-hygiene.log` |
| CI-pinned Gitleaks `v8.30.1@sha256:c00b6bd0...` `git` and `dir` (`--config .gitleaks.toml --redact=100 --exit-code 1`) | git: 147 commits, 0 leaks (exit 0); dir: ~6.25 MB, 0 leaks (exit 0); `fix3-fresh-gitleaks-{git,dir}.log` |
| `docker compose -f infra/compose/compose.yaml --profile db down -v --remove-orphans` | exit 0; zero `meterproof` containers/volumes remain; `dataforge-postgres` untouched; `fix3-teardown.log` |

T05/T06/T09/T10 are included in the fresh full integration run (`test_p3_publication.py` and `test_p3_isolated_replay.py`). Frozen paths diff (`git diff --name-status 12cffd8..4a12ac2 -- infra/db/ contracts/jsonschema/ pipelines/sql_spike/`): empty.

## Source-cut and manifest evidence

`fix3-manifest-inventory.json` records the FIX3 sealed control manifests (plus `fix3_accept` DB stored 34 `4a12ac2` manifests out of 43 total `source_manifests` rows). All FIX3 sealed controls are `SYNTHETIC`; coverage applies strictly to the declared scope.

- S1 non-zero charge out-of-period (`MISMATCH`): manifest `5c4650c34f84df323659e631ed2f8cff27920a3b96ffc4c3e8e6fd9c6c8112fb`; cutoff `2026-12-01T00:00:00Z`; snapshot `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave05\fix3-s1\7f7a07efc7944a3bb3d44790aa4e56d1\bundle\snapshot.json`.
- S1 zero charge out-of-period (`VERIFIED`): manifest `ba463a5a43535a1fb47591e9e5c3c178877d63619c5f9531a5bdb748beea9817`; cutoff `2026-12-01T00:00:00Z`; snapshot `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave05\fix3-s1\c7e909cccdfe4e5f9ab13e09705a0e04\bundle\snapshot.json`.
- S1 defense-in-depth null totals (`UNDETERMINED`, `INVOICE_NULL_AMOUNT_OR_DELTA`): manifest `35d9aef4cfbcb0982ba2f265389031894d361a7e51eb2407dfebe6cd85e86b0d`; cutoff `2026-12-01T00:00:00Z`; snapshot `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave05\fix3-s1-null\b20d6e43108a4c45bf1a6210aa329d88\bundle\snapshot.json`.
- S3 same-period X+Y with only X selected (`UNDETERMINED`, `UNDECLARED_INVOICE_IMPORT`): manifest `9c17e1db7500bde1a982fdc01b83dce8d8e295b010e2a9c0f6c2408f3b331033`; cutoff `2026-12-01T00:00:00Z`; snapshot `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave05\fix3-s3\7773604ba0274f2492f6e867ef1b23ea\bundle\snapshot.json`.
- S3 same-period X+Y with both X+Y selected (`VERIFIED`, other-period/post-cut ignored): manifest `e26e38272d48f69b7ed7575a921672f1f4ca3f2dbb95ab3dacf58ed716373388`; cutoff `2026-12-01T00:00:00Z`; snapshot `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave05\fix3-s3\7f958b7d32e043ea91a990b8bb08afa5\bundle\snapshot.json`.
- P2 E2E (`fix3-e2e-artifacts/p2.4-vertical-slice/summary.json`): repeated SANDBOX digest `b6e14cce91ed1546667ca956c05c49bb16355755675bee75b6231c165a6b6822` (manifests `8c096a592320efb17a5df0a7487f50c2ef3db9c575113c5b591c258f538fd92f`, `c5c73594ce07a2d910fa1fc360a7615b4b3c6566d6dd6ed0aa064b439d576759`); repeated SYNTHETIC digest `3438040df4c4e1b7e6e126817b4991ab1a9add1662860232aeae630f95f4110f` (manifests `797456d3d67f6a83387943b4da70a97caabb45ceebf960a7d88a7371a347fcdd`, `5aab8d51adae5c290aa0218127c1198a0092d3a49c17d21fbf53461ff4e5beef`); MP-004 `DIFFERENT` on `F1-S.billable_units`, `F1-S.customer_charge_usd` (manifest `da21e5563a44bc8628581b29e26dc8ff82d83ea392aaecc77adfa0feced004b5`).

Final status: IN_PROGRESS — executor evidence complete; advisor review pending. G3 IN_PROGRESS/UNSIGNED; owner decision untouched. No Flink/CDC recovery or global-completeness guarantee is added. No provider calls, spend, push, or merge.
