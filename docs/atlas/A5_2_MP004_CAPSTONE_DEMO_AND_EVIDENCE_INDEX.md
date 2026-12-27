# Atlas A5.2 — Incident-Driven MP-004 Capstone Demo & Evidence Index

**Status:** `IN_PROGRESS` (unsigned `AG5` `PENDING_OWNER_SIGNOFF`). Offline `SYNTHETIC` only, `USD 0`, zero Docker containers, zero network/API/LLM/cloud calls, no `.env`/key reads, no new dependencies.

## Reproducible offline demo

All commands run from the repository root with the locked venv and `PYTHONDONTWRITEBYTECODE=1`:

```powershell
$env:PYTHONDONTWRITEBYTECODE="1"
$py = "D:\DATA_ENGINEER\METERPROOF\.meterproof\wave11\venv\Scripts\python.exe"
& $py -B -m pytest -p no:cacheprovider tests/atlas/test_a5_unified_ux.py tests/atlas/test_a5_mp004_capstone_demo.py -q --no-header
& $py -B -c "import json; from products.atlas.capstone_demo import run_unified_e2e_walkthrough; r=run_unified_e2e_walkthrough(); print(r['trace_sha256'], [s['step_id'] for s in r['steps']])"
```

Core Docker/Compose reproduction (prior executed G5/G7 evidence, not re-run in this offline wave) is documented in `docs/REPRODUCE.md` (Tiers A/B/C).

## Capstone fixtures (`products/atlas/capstone_demo.py`)

`MP004_CAPSTONE_TENANT = "tenant-mp004"`; `build_mp004_capstone_dataset()` returns `SYNTHETIC` read-only fixtures aligned with the executed facts/digests:

- `rep-mp004-v0` (`MP004-BILLED` V0, `pointer_status=SUPERSEDED` semantic metadata after V1, `business_verdict=VERIFIED`, spend `0.020000000000`, customer charge `0.05`, invoice `0.050000000000`, delta `0.000000000000`, billable units `1`, `origin=SYNTHETIC`, manifest `ff1d8c72...`).
- `rep-mp004-v1` (`MP004-BILLED` V1, `pointer_status=CURRENT`, late provider metadata correction `$0.008 -> $0.009`, spend `0.021000000000`, customer charge `0.05`, invoice `0.050000000000`, delta `0.000000000000`, billable units `1`, `origin=SYNTHETIC`, manifest `b48afc6f...`).
- `inc-mp004-sql-mutant` (Stage 3 blocked SQL pricing mutant: `comparison_status=DIFFERENT`, `business_verdict=UNDETERMINED`, `UNPUBLISHED_NON_BILLING_EVIDENCE`, `published_eligible=false`, affected keys `MP004-BILLED.customer_charge_usd` and `MP004-BILLED.invoice_delta`, sanitized slice SQL `0.10` vs Flink/oracle `0.05` and SQL `-0.050000000000` vs `0.000000000000`).
- `inc-mp004-timeout` (Stage 0 genuine unattributable timeout: `comparison_status=EQUAL`, `business_verdict=UNDETERMINED`, `UNPUBLISHED_NON_BILLING_EVIDENCE`, `published_eligible=false`, `known_provider_spend_usd=0.000000000000` with explicit `UNKNOWN_PROVIDER_OUTCOME`, `billable_units=0`, `resolved_as_verified=false` — never inferred as verified zero).

## Real Core in-process proof (`tests/atlas/test_a5_mp004_capstone_demo.py`)

The A5.2 test wires the real unmodified `services.verification_api.app.create_app()` and Core `core.publication.publisher.serialize_published_report` (seeded with the pinned MP-004 `SYNTHETIC` store) to `create_atlas_app(..., analyst=...)` through `VerificationApiClient` and an in-process sync bridge over `httpx.ASGITransport` (offline, `USD 0`). The offline in-process proof uses **monkeypatched read-store helpers** (no PostgreSQL/RLS database layer) inside the real unmodified `verification_api` app; the baseline-path snapshot covers `/v1/reports`, `/v1/reports/rep-mp004-v0`, `/v1/reports/rep-mp004-v1`, `/v1/reports/rep-mp004-v1/coverage`, `/v1/incidents`, `/v1/incidents/inc-mp004-sql-mutant`, and `/v1/incidents/inc-mp004-timeout` plus the Core serializer for V0/V1.

Observed guarantees:

1. **Core passes independently without Atlas:** baseline SHA-256 digests captured for `/v1/reports`, `/v1/reports/rep-mp004-v0`, `/v1/reports/rep-mp004-v1`, `/v1/reports/rep-mp004-v1/coverage`, `/v1/incidents/inc-mp004-sql-mutant`, and `serialize_published_report` for V0 and V1 BEFORE Atlas is instantiated.
2. **MP-004 narrative E2E through Atlas over the real Core read API:** `run_unified_e2e_walkthrough` confirms V0 `0.020000000000` → V1 `0.021000000000`, charge `0.05`, blocked SQL mutant `0.10` vs `0.05`, timeout `ABSTAINED` (`NO_EVIDENCE`), stale V0 warning, timeout draft (`UNKNOWN_PROVIDER_OUTCOME`), and claim-to-capsule deep-links. Frozen `atlas_answer.v1` `abstention_reason` enum constraint: `NO_EVIDENCE` is used for the unattributable timeout `UNDETERMINED` provider outcome, while `NOT_COMPARABLE` stays strictly for `comparison_status == "NOT_COMPARABLE"` source-cut comparability failures.
3. **Agent cannot change money state:** executes AI Q&A, AI incident draft, malicious `POST`/`PUT`/`DELETE` write requests, prompt injection, and a simulated Atlas LLM outage, then re-reads every Core endpoint and serializer -> **100% byte-identical SHA-256 digests** to the Atlas-absent baseline.
4. **Negative control:** a one-cent mutation (`customer_charge_usd 0.05 -> 0.04`) changes the serialized digest and fails equality; a one-byte response mutation also changes its digest, proving the invariance check is non-vacuous.

## MP-004 Capstone Evidence Index

| Stage | Core executed evidence (prior, cited not re-run offline) | Atlas A5 read-only verification |
|---|---|---|
| Stage 0 timeout | `docs/gates/G5/MP-004/facts_and_digests.json` (`scope_b_timeout`, digest `c220984e64cbe17d9ec50687e56b22b3909b4a0d0b24f9688adba0a30e83e54a`), `diff_and_slice.json` (`failure_slice`), `trace.md`, `docs/gates/G5/P5.4_receipt.md`, `docs/gates/G7/P7.1_receipt.md`, `docs/case_study/INCIDENT_WALKTHROUGH.md`, `docs/gates/G5/MP-004/REVIEWER_REPLAY.md` | `inc-mp004-timeout`; `/atlas/ui/investigate?...&incident_id=inc-mp004-timeout` -> `ABSTAINED`/`NO_EVIDENCE`; read-only timeout draft (`UNKNOWN_PROVIDER_OUTCOME`); E2E steps `timeout-abstention`, `ai-read-only-timeout-draft` |
| Stage 1 V0 | `docs/gates/G5/MP-004/hashes.json` (V0 manifest `ff1d8c72...`, bundle `239d0a66...`), `facts_and_digests.json` (`scope_a_v0`, spend `0.020000000000`), `trace.md` | `rep-mp004-v0`; `/atlas/ui/reports/rep-mp004-v0`, stale V0 investigation warning, cross-version compare |
| Stage 2 late correction | `docs/gates/G5/MP-004/facts_and_digests.json` (`scope_a_v1`, late `$0.009` revision, spend `0.021000000000`), `diff_and_slice.json` (`source_receipts` includes `mp004-rcpt-prov-b-v2`), `docs/gates/G5/MP-004/REVIEWER_REPLAY.md` | `rep-mp004-v1`; `/atlas/ui/reports/rep-mp004-v1`, AI grounded V1 spend claim `0.021000000000` |
| Stage 3 blocked SQL mutant | `docs/gates/G5/MP-004/facts_and_digests.json` (`scope_a_mutant`, `DIFFERENT`/`UNDETERMINED`, diff digest `96150727...`), `hashes.json` (mutant patch `16fb3363...`), `diff_and_slice.json` (`sql = 0.10` vs `flink/oracle = 0.05`) | `inc-mp004-sql-mutant`; incident detail + read-only draft UI; E2E steps `blocked-mutant-incident-detail`, `ai-read-only-incident-draft` |
| Stage 4 V1 CAS restore & stale refusal | `docs/gates/G5/MP-004/facts_and_digests.json` (`scope_a_v1`, `final_pointer_version=2`, `final_report_count=2`, `stale_republish_refused=true`, `v0_bytes_unchanged=true`), `docs/gates/G5/MP-004/trace.md`, `docs/case_study/INCIDENT_WALKTHROUGH.md` | `rep-mp004-v1` CURRENT, V0 NOT_CURRENT_VERSION stale warning; could-not-republish behavior documented (not re-executed offline) |
| Cloud Session 1 walkthrough | `docs/walkthrough/CLOUD_SESSION_1_WALKTHROUGH.md` and committed screenshots: `docs/screenshots/cloud_session_1/01_verify_api_ui.png`, `03_prometheus_targets.png`, `04_prometheus_alerts.png`, `05b_grafana_dashboard_1.png`, `06_lite_linux_html_report.png` | Prior executed VM evidence cited, not re-run offline in A5 |
| Atlas A5 UI/API routes & tests | n/a (Atlas side) | `/atlas/ui/*`, `/atlas/v1/analyst/answer`, `/atlas/v1/incidents/{id}/draft`, `tests/atlas/test_a5_unified_ux.py`, `tests/atlas/test_a5_mp004_capstone_demo.py`, `docs/atlas/A5_1_UNIFIED_READ_ONLY_UX.md` |

## Explicit honesty boundary

- **Unified demo tenant (`n1`):** Real Core MP-004 keeps `mp004-covered-synthetic` and `mp004-timeout-synthetic` as two disjoint tenants (`docs/gates/G5/MP-004/facts_and_digests.json`); `capstone_demo.py` intentionally combines both scopes under the synthetic demo tenant `tenant-mp004` for the unified capstone walkthrough.
- Core G5/G7 Docker runs and Cloud Session 1 VM runs are **prior executed evidence** cited by file path and recorded hashes; they are not re-executed in this offline Atlas A5 wave.
- Atlas A5 walkthroughs run offline in-process with `SYNTHETIC` fixtures, `USD 0`, zero network/Docker/cloud/LLM calls.
- Multi-container Docker Compose `NI-11` remains `NOT_RUN`; `A5` remains `IN_PROGRESS`; `AG5` remains unsigned `PENDING_OWNER_SIGNOFF`; proposed tag `atlas-v1.0.0` was not created.
