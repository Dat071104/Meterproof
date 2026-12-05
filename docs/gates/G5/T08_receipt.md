# T08 Evidence Receipt — Provider Incomplete Segment (R1 INCOMPLETE) vs Unknown Timeout (UNDETERMINED)

Status: IN_PROGRESS - evidence complete; advisor review pending

| Field | Observed value |
|---|---|
| Row / Gate / Tier | `T08` / `G5 / P5.3` / `DB+Fixture+Oracle` |
| Fresh or reused | reused from `eae41194a4366f0841081946a6024766e3ab48cc`, binding proof: `wave07b/r6-reuse-proof.json` (zero code/fixture change across all 7 bound files) |
| Origin | `SYNTHETIC` |
| Freeze SHA & artifact hashes | `eae41194a4366f0841081946a6024766e3ab48cc` ; Bound SHA-256 identical at `2a4a2c70586eb9c881dfd978f98e2f1d527647e3` (`core/publication/verification.py` `ee319e1d55d6976c05b20a35428769775ed7fd0ce134ee5db97a0eebc1f68ba2`, `test_p5_t08_evidence.py` `c5cb14e7910435c65ecfa70029292937c44544ad5a3c1b728f3d0a18dced859d`) |
| Command & exit code | `uv run --locked pytest -c pyproject.toml tests/integration/test_p5_t08_evidence.py -v` -> exit `0` (`39.613s`, 2 item(s), skips: `0`) |
| Seed / input | `incomplete-segment` (`expected_segments=('invoice-2026-11', 'invoice-2026-11-missing')`) vs `unknown-timeout` (`UNKNOWN_PROVIDER_OUTCOME` without generation) |
| Manifest / Bundle / Descriptor hashes | Dynamically sealed manifests/bundles per parametrized DB test (`wave07b/t08/`) |
| Source and provider coverage | Persisted `invoice_imports` missing segment names missing segment ID for `INCOMPLETE`; unresolved timeout attempt retained for `UNDETERMINED` |
| Correction / knowledge boundary | `as_known_at=2026-12-01T00:00:00Z` |
| Kafka identities and vector | NOT_APPLICABLE — R1 explicitly specifies DB/fixture tier for `T08` (`no claimed live Flink proof for incomplete-segment`) |
| Completed checkpoint & sink receipt | NOT_APPLICABLE — DB+Fixture tier (`finalize_p5_execution` + Core `publish()`) |
| Execution environment | Local Docker Compose (`postgres:18.7@sha256:eb63372c...`), Python 3.13.2 (`uv --locked`), dbt-core 1.11.17; namespace `wave07b`, USD 0, `SYNTHETIC` |
| Expected | Known subtotals retained (`$0.05` customer/invoice); `incomplete-segment` -> `INCOMPLETE`; `unknown-timeout` -> `UNDETERMINED` (no fake `$0.00` inference); `PublicationDenied` for both |
| Observed | `2 passed in 37.29s` (`T08.log`); failing-before R1 controls preserved in `wave07b/r1-incomplete-unit-before.log` & `r1-incomplete-db-before.log` |
| Negative control | Publication denied (`PublicationDenied`) for both incomplete segment and unknown timeout; pointer and report history unchanged |
| Limitations | DB/fixture tier only per R1; non-Flink scope does not claim completed Flink execution for missing invoice segment |
| Reviewer status | `PENDING` (advisor review and owner signoff pending) |
| Exact next command | `uv run --locked pytest tests/integration/test_p5_t08_evidence.py -v` |
