# WAVE-05 FIX2 executor receipt

Status: IN_PROGRESS ? final acceptance underway; advisor review pending. G3 unsigned.
Code SHA: `6b963dc91dcab11d314b4bed60a269cd1e680a8b`. Branch: p3/wave-05-p3.1-p3.4. Origin: SYNTHETIC. USD 0.

## Item evidence

| Item | Expected / observed | Evidence (external wave05 directory) |
| --- | --- | --- |
| R1 | COMPLETE A+B with caller selecting A must deny; baseline failed missing population reason. Server-derived admitted map and exact three-way identity equality: 2 controls pass, subset cannot change report/pointer; full import publishes. | fix2-r1-before.log; fix2-r1-after.log |
| R2 | Full-field parity for invoice start/end/outside-period and unresolved/resolved cross-period timeouts. Before: 2 failed/1 passed; after: 3 passed. Cut-level obligations still deny. | fix2-r2-before.log; fix2-r2-after.log |
| R3 | Check/DROP race must exclude invoice writer; before failed (writer committed coverage), after 3 passed including populated refusal and NULL roundtrip. | fix2-r3-before.log; fix2-r3-after.log |
| R4 | Durable otherwise-COMPLETE legacy NULL specifically yields ABSENT_INVOICE_COVERAGE; wrong-reason mutant caught. No-generation timeout and later unlink must persist UNDETERMINED. Initial 4 pass/1 failure exposed canonical/raw JSON ordering constraint; canonical payload fix: corrected control passed. | fix2-r4-mutation.log; fix2-r4-after.log; fix2-r4-corrected.log |

## Choices and limitations

R3's explicit downgrade-path instruction is the narrow exception to the general frozen migration rule: only 0008 downgrade gains a transaction-held SHARE ROW EXCLUSIVE lock before the check. Upgrade semantics/storage unchanged; no 0009 required. Race scheduling calls the real downgrade body with real connections, injecting the writer precisely after its check; serial refusal/roundtrip additionally use actual Alembic CLI.

R2 requires a committed clean SQL tree for sealed replay, so its after-check followed its commit; all 3 passed. The independent stdlib oracle already implements the period predicates; only SQL required correction. No shared reducer added. DEC-0021 appended, history retained.

R4's later unlink exposed a real persistence bug: canonical text sorts unordered reason arrays while raw JSON preserved order. JSON persistence now derives from the exact canonical bytes, preserving DB integrity checks.

Acceptance also required updating synthetic publication unit fixtures with R1 population evidence and narrowing an optional importlib spec in the race test for Mypy.

No paid API/provider/key/cloud operations, push, merge or gate signoff. Batch replay evidence does not certify unrun Kafka/Flink drills or global completeness. Windows excluded54329/54339; initial controls used55439, final E2E uses approved55432. Ignored local dbt profile uses environment overrides for the fresh database. Initial acceptance connection failures retained; clean rerun pending.

## Final acceptance

Pending: full fresh DB integration, P2 E2E, T05/T06/T09/T10, CI static checks, overlay/ADR, strict hygiene, pinned Gitleaks, teardown. Manifest/cut inventory and final outcomes appended after execution.

## Final executed acceptance

Production code SHA: `6b963dc91dcab11d314b4bed60a269cd1e680a8b`.
Logs and exit files: `D:/DATA_ENGINEER/METERPROOF/.meterproof/wave05/fix2-*`.

| Command / tier | Observed |
| --- | --- |
| Fresh DB fix2_fresh; Alembic upgrade head (0001 through0008) | exit0 |
| uv run --locked pytest tests/integration -q | 110 passed,1 skipped; exit0; fix2-fresh-integration.log |
| SQL rounding with explicit METERPROOF_SQL_DSN | 1 passed; exit0; fix2-final-sql-rounding.log (covers the above skip) |
| uv run --locked pytest tests/e2e/test_p2_vertical_slice.py -q; configured separate fresh DBfix2_e2e | 1 passed90.08s; exit0; fix2-final-e2e.log |
| uv run --locked pytest tests/contracts tests/unit -q | 164passed; exit0; fix2-fresh-offline.log |
| uv run --locked ruff check infra core services tools tests independent_oracle pipelines | exit0; fix2-fresh-ruff.log |
| uv run --locked ruff format --check infra core services tools tests independent_oracle pipelines | 140files; exit0; fix2-fresh-format.log |
| uv run --locked mypy --cache-dir <external> infra core services tools tests | 121files; exit0; fix2-fresh-mypy.log |
| uv run --locked python tools/meterproof/validate_overlay.py --target . | structural PASS; exit0 |
| uv run --locked python tools/meterproof/check_adr_scores.py --root . | 6ADRs; exit0 |
| strict check_repo_hygiene.py --root . (no warn-only flag) | zero artifacts; exit0 |
| CI-pinned Gitleaks8.30.1 image/digest, git and dir, --config .gitleaks.toml --redact=100 --exit-code1 | both exit0, no leaks |
| docker compose -f infra/compose/compose.yaml --profile db down -v --remove-orphans | exit0; no Meterproof containers/volumes remain; unrelated dataforge-postgres untouched |

T05/T06/T09/T10 are included in the fresh full integration run: test_p3_publication.py (late history, SQL mutant, CAS/concurrency) and test_p3_isolated_replay.py (five replays, concurrent pair, live mutation, deterministic digest). No extra test rerun is claimed.

Initial full run103passed/1skipped/7failed on ignored dbt profile connection setup is retained in fix2-integration.log. Unconfigured E2E attempts stopped before execution on missing external log setting; accepted E2E is exclusively fix2-final-e2e.log/.exit. These setup failures are not acceptance. The final fresh integration result supersedes them.

## Source-cut and manifest evidence

`fix2-manifest-inventory.json` contains 24 current-code sealed manifests: exact admitted receipt sets, pinned PostgreSQL/admission source cut, external provider obligations, whole-import invoice population and durable coverage. All SYNTHETIC; coverage is only for the declared scope.

- Manifest `5d48fa9f13a40474573a4eb3f25a2eefdab79d46a21316dfc81a93db88022a0c`; cutoff `2026-12-01T00:00:00Z`; sealed snapshot `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave05\fix2-population\9cc0f911350d4f969c68034ddbd763b9\bundle\snapshot.json`.
- Manifest `d3f50709f33a4b44f027324cdb5558ea1350e2026c30aa824532cf7fcd52f121`; cutoff `2027-01-01T00:00:00Z`; sealed snapshot `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave05\fix2-period\cdc57de5dfeb4c97837b66ec0f43428b\bundle\snapshot.json`.
- Manifest `d4f4eb684ffdff6fe28d60effd613858aeb29641e75554a5ffcbdd7991d467e6`; cutoff `2026-12-01T00:00:00Z`; sealed snapshot `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave05\fix2\8b7d9c7d45504bc58279441e7f7a0dd8\old\snapshot.json`.

Final status: IN_PROGRESS ? executor evidence complete, advisor review pending. G3 IN_PROGRESS/UNSIGNED; owner decision untouched. No Flink/CDC recovery or global-completeness guarantee is added. No provider calls, spend, push or merge.
