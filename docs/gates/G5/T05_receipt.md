# T05 Evidence Receipt — Immutable V0, Late-Correction V1, Old-Version Read, and Negative Admission

Status: IN_PROGRESS - evidence complete; advisor review pending

| Field | Observed value |
|---|---|
| Row / Gate / Tier | `T05` / `G5 / P5.3` / `DB+Temporal` |
| Fresh or reused | fresh at Freeze v5 `64e9cdd1b2b4af7d7bbbb3a931f39660fd9a8311` (rerun after F1 restored legacy `finalize_execution`) |
| Origin | `SYNTHETIC` |
| Freeze SHA & artifact hashes | `64e9cdd1b2b4af7d7bbbb3a931f39660fd9a8311` ; `core/publication/verification.py` `f8f9b885da684f5e42ebc90fd689a2d433c09dba27241ed7d8211f40c945f81d`, `tests/integration/test_p3_publication.py` `31b8718153f2673a79b15836ad101eb92236094f1efb55e2ce29e40d67c12a73`; artifacts `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave07b\regression\wave07b\regression\wave05\p34\dab4e1602a0e43c190f75959ab396028` (`receipt.json`, `v1`, `v2`, `sql-mutant`); logs `wave07b/tmatrix-v5/T05.log`, `wave07b/tmatrix-v5/T05-result.json` |
| Command & exit code | `uv run --locked python -m tools.meterproof.p5_tmatrix --row T05 --output-dir D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b/tmatrix-v5 --wave-root D:/DATA_ENGINEER/METERPROOF/.meterproof/wave07b` -> exit `0` (`110.482s`, 1 item(s), skips: `0`) |
| Seed / input | `test_p3_publication::test_t05_t06_real_replay_publication_and_history` (real PostgreSQL + sealed replay + late correction receipt `first_observed_at=2026-11-30T23:00:00Z` + test-only SQL mutant; artifact dir `D:\DATA_ENGINEER\METERPROOF\.meterproof\wave07b\regression\wave07b\regression\wave05\p34\dab4e1602a0e43c190f75959ab396028`) |
| Manifest / Bundle / Descriptor hashes | V0 (`v1`): manifest `f571ed8e1a7422ff93608d176c9a01d91618c4b41b74d56a00cd59fff402937f`, bundle `c888bd9e38bd4b548df61fc5bfa2fa5c2e02d41acd70432b3cf91d1f2b9f046a`; V1 (`v2`): manifest `3b20ba832f266e3aebaf445b2391ea2547e10d9134cf2c789fb8466e5f64c909`, bundle `6b4c9e3c4ae37d80bdec2ae1f21a6bc72de46677b803c5cf4e66e586993693bc`; SQL mutant (`sql-mutant`): manifest `03206490f94b035b46c108de17645959286a5de91cbbb1641352aa414330c86d`, bundle `8448185e3df58ebdef2aec87f6cfb6998076649bdcbf68eee0cd143fd62d2f22`; descriptor: NOT_APPLICABLE — DB+Temporal tier (`replay_bundle` + PostgreSQL Core publisher, no Flink descriptor) |
| Source and provider coverage | V0 (`v1`) and V1 (`v2`) both `evidence_state=COMPLETE`, `coverage.passed=true`, `unresolved_items=[]`, `source_exclusions=[]`; V0 report `a1b001d06dcd4d348159b4b3dc02690f` (`known_provider_spend_usd=0.020000000000`), V1 report `ada62e667f544589b7048b1edd71e5ea` (`known_provider_spend_usd=0.012000000000`) |
| Correction / knowledge boundary | V0 (`v1`) `as_known_at=2026-12-01T00:00:00Z`, V1 (`v2`) `as_known_at=2026-12-01T00:00:00Z` (same knowledge-cut default in `p3_support.freeze`; late-admitted correction receipt `first_observed_at=2026-11-30T23:00:00Z <= 2026-12-01T00:00:00Z` appended into `v2`'s sealed `receipt_ids` without changing `v1` candidate digest `4ed26b7ca59eac64ed934532fec37e4d32dd18aa1d34ffe8dab1fe0d19ea544e`) |
| Kafka identities and vector | NOT_APPLICABLE — DB+Temporal tier (`replay_bundle` + PostgreSQL Core publisher without Kafka transport) |
| Completed checkpoint & sink receipt | NOT_APPLICABLE — DB+Temporal tier (PostgreSQL `meterproof.report_versions` + `meterproof.report_pointers`; V0 report `a1b001d06dcd4d348159b4b3dc02690f`, V1 report `ada62e667f544589b7048b1edd71e5ea`, pointer movements count `3` after rollback test) |
| Execution environment | Local Docker Compose (`postgres:18.7@sha256:eb63372c...`), Python 3.13.2 (`uv --locked`), dbt-core 1.11.17; namespace `wave07b`, USD 0, `SYNTHETIC` |
| Expected | V0 immutable after V1 publication, V1 replaces active pointer cleanly, old V0 byte-readable, stale/mutant/invalid-rollback admission denied |
| Observed | `1 passed, 4 deselected in 109.41s` (wrapper `110.482s`, exit `0`, `wave07b/tmatrix-v5/T05.log`); also passed in `f1-legacy-finalizer` and `full-integration` at `64e9cdd1b2b4af7d7bbbb3a931f39660fd9a8311` |
| Negative control | Stale fence `StalePublication`; SQL mutant `DIFFERENT` (`affected_business_keys=['billable_units', 'customer_charge_usd', 'invoice_delta']`, `business_verdict=UNDETERMINED`, `published_eligible=false`) + `PublicationDenied`; invalid forward rollback denied leaving V0/V1 untouched |
| Limitations | Local PostgreSQL Core publication tier without Flink transport; uses legacy `finalize_execution` restored byte-for-byte to `ca68f2d` under F1 |
| Reviewer status | `PENDING` (advisor review and owner signoff pending) |
| Exact next command | `uv run --locked pytest tests/integration/test_p3_publication.py -k test_t05_t06_real_replay_publication_and_history -v` |
