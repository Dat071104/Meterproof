# T08 Evidence Receipt — Provider Incomplete Segment (R1 INCOMPLETE) vs Unknown Timeout (UNDETERMINED)

Status: IN_PROGRESS - evidence complete; advisor review pending

| Field | Observed value |
|---|---|
| Row / Gate / Tier | `T08` / `G5 / P5.3` / `DB+Fixture+Oracle` |
| Fresh or reused | fresh at Freeze v5 `64e9cdd1b2b4af7d7bbbb3a931f39660fd9a8311` (rerun per F1/F2 after F1 `verification.py` fix) |
| Origin | `SYNTHETIC` |
| Freeze SHA & artifact hashes | `64e9cdd1b2b4af7d7bbbb3a931f39660fd9a8311` ; `core/publication/verification.py` `f8f9b885da684f5e42ebc90fd689a2d433c09dba27241ed7d8211f40c945f81d`, `tests/integration/test_p5_t08_evidence.py` `c5cb14e7910435c65ecfa70029292937c44544ad5a3c1b728f3d0a18dced859d`; logs `wave07b/tmatrix-v5/T08.log`, `wave07b/tmatrix-v5/T08-result.json` |
| Command & exit code | `uv run --locked python -m tools.meterproof.p5_tmatrix --row T08 --output-dir D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b/tmatrix-v5 --wave-root D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b` -> exit `0` (`37.723s`, 2 item(s), skips: `0`) |
| Seed / input | `incomplete-segment` (`expected_segments=('invoice-2026-11', 'invoice-2026-11-missing')`, dir `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave07b\t08\f702670d2f0b41cd86d9d09f222d6038`) vs `unknown-timeout` (`UNKNOWN_PROVIDER_OUTCOME` without generation, dir `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave07b\t08\2dd7083587b948229733afb9bde52c69`) |
| Manifest / Bundle / Descriptor hashes | `incomplete-segment`: manifest `c988e5a7e6a5171bafdf78f225ca8fe5c0cbf66328d354f843d4cf8c8ae403d6`, bundle `2843ad788fc238af34616c150f6e9ae2fff28e9ead5f06459993c9671e8bbf17`, dir `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave07b\t08\f702670d2f0b41cd86d9d09f222d6038\sealed`; `unknown-timeout`: manifest `196d1af74bf1133d5c94c6bf4988f3cecdd922ef5bae28b04da191ca39010e8d`, bundle `c724d34d686748100272a9458f0ad8b371c8e68f648d8db4f7926fb06e24346a`, dir `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave07b\t08\2dd7083587b948229733afb9bde52c69\sealed`; descriptor: NOT_APPLICABLE — DB+Fixture+Oracle tier (R1 explicit DB/fixture scope without Flink descriptor) |
| Source and provider coverage | Persisted `invoice_imports.coverage_evidence` for `incomplete-segment` has `evidence_state=INCOMPLETE`, `segments.missing=['invoice-2026-11-missing']`, `INCOMPLETE_INVOICE_COVERAGE` in `unresolved_items`; `unknown-timeout` has `evidence_state=COMPLETE` and `PROVIDER_SCOPE_unknown_attempt_ids` + `UNKNOWN_PROVIDER_OUTCOME` unresolved |
| Correction / knowledge boundary | `as_known_at=2026-12-01T00:00:00Z` |
| Kafka identities and vector | NOT_APPLICABLE — R1 explicitly specifies DB/fixture tier for `T08` (no claimed live Flink proof for `incomplete-segment`) |
| Completed checkpoint & sink receipt | NOT_APPLICABLE — DB+Fixture+Oracle tier (`finalize_p5_execution` + Core `publish()`) |
| Execution environment | Local Docker Compose (`postgres:18.7@sha256:eb63372c...`), Python 3.13.2 (`uv --locked`), dbt-core 1.11.17; namespace `wave07b`, USD 0, `SYNTHETIC` |
| Expected | Known subtotals retained (`$0.05` customer/invoice); `incomplete-segment` -> `INCOMPLETE`; `unknown-timeout` -> `UNDETERMINED` (no fake `$0.00` inference); `PublicationDenied` for both |
| Observed | `2 passed in 36.82s` (wrapper `37.723s`, exit `0`, `wave07b/tmatrix-v5/T08.log`); also passed in `f1-p5-controls` and `full-integration` at `64e9cdd1b2b4af7d7bbbb3a931f39660fd9a8311`; failing-before R1 controls preserved in `wave07b/r1-incomplete-unit-before.log` & `r1-incomplete-db-before.log` |
| Negative control | Publication denied (`PublicationDenied`) for both incomplete segment and unknown timeout; `report_versions=0` and `pointer_version=0` unchanged |
| Limitations | DB/fixture tier only per R1; non-Flink scope does not claim completed Flink execution for missing invoice segment |
| Reviewer status | `PENDING` (advisor review and owner signoff pending) |
| Exact next command | `uv run --locked pytest tests/integration/test_p5_t08_evidence.py -v` |
