# Repo Map / Ban do ma nguon

Generated file. Do not hand-edit; regenerate with
`python ai-agent-workspace-pack/_agent_ops/tools/generate_repo_map.py --root . --output ai-agent-workspace-pack/_agent_ops/REPO_MAP.md --force`.

Read this BEFORE grepping the repository. It answers "where does the code
live" and "what breaks if I touch this" in one Tier-1 read.

## Last Verified Commit

`47f6b00`

## Indexed Source Fingerprint

`sha256:294:f2361945e3b4f000bae431a5f4b369fff2ad6a1b15847cff5731e3f71eb884a0`

## Snapshot

- Branch: `p7/wave-09-p7`
- Generated: `2026-12-09`
- Code files indexed: 294
- Stack: Python

## Modules

`Inbound` counts imports coming from OUTSIDE the module: higher means more
code depends on it, so changes there travel further.

| Module | Files | Inbound | Entry points |
| --- | --- | --- | --- |
| `core` | 23 | 173 | - |
| `services` | 38 | 126 | `services/ingestion_api/__main__.py`, `services/ingestion_api/app.py`, `services/spike_app/app.py` |
| `tools` | 65 | 82 | - |
| `independent_oracle` | 3 | 9 | - |
| `tests` | 123 | 1 | - |
| `pipelines` | 30 | 0 | - |
| `infra` | 12 | 0 | - |

## Hot Files (widest blast radius)

Ranked by fan-in. Treat an edit here as cross-module until proven otherwise.

| File | Imported by | Imports |
| --- | --- | --- |
| `core/comparator/__init__.py` | 31 | 0 |
| `tests/integration/conftest.py` | 28 | 3 |
| `core/replay/isolated.py` | 26 | 4 |
| `core/publication/publisher.py` | 25 | 0 |
| `services/durable_worker/worker.py` | 23 | 1 |
| `services/ingestion_api/contracts.py` | 20 | 0 |
| `tools/meterproof/freeze_manifest.py` | 20 | 5 |
| `core/replay/sealed_bundle.py` | 19 | 1 |
| `tools/meterproof/p4_handshake.py` | 19 | 2 |
| `tools/meterproof/p4_setup.py` | 18 | 2 |
| `core/evidence/adapters/invoice_csv.py` | 17 | 1 |
| `core/publication/verification.py` | 16 | 4 |
| `tests/integration/p3_support.py` | 15 | 7 |
| `services/ingestion_api/app.py` | 14 | 8 |
| `tools/meterproof/p4_cdc.py` | 14 | 4 |

## Symbol Graph

1878 symbols, 5046 edges (exact 1224, heuristic 2488, ambiguous 855, weak 479).

### Routes

- `GET /` -> `services/verification_api/app.py:587` create_app.root_redirect
- `GET /healthz` -> `services/ingestion_api/app.py:265` create_app.healthz
- `GET /healthz` -> `services/verification_api/app.py:329` create_app.healthz
- `GET /readyz` -> `services/verification_api/app.py:342` create_app.readyz
- `GET /ui` -> `services/verification_api/app.py:591` create_app.ui_reports
- `GET /ui/coverage` -> `services/verification_api/app.py:663` create_app.ui_coverage
- `GET /ui/incidents` -> `services/verification_api/app.py:630` create_app.ui_incidents
- `GET /ui/incidents/{incident_id}` -> `services/verification_api/app.py:643` create_app.ui_incident_detail
- `GET /ui/reports/{report_version_id}` -> `services/verification_api/app.py:608` create_app.ui_report_detail
- `GET /v1/coverage-and-limits` -> `services/verification_api/app.py:567` create_app.coverage_and_limits
- `GET /v1/incidents` -> `services/verification_api/app.py:519` create_app.list_incidents
- `GET /v1/incidents/{incident_id}` -> `services/verification_api/app.py:547` create_app.read_incident
- `GET /v1/reports` -> `services/verification_api/app.py:368` create_app.list_reports
- `GET /v1/reports/current` -> `services/verification_api/app.py:403` create_app.read_current_report
- `GET /v1/reports/{report_version_id}` -> `services/verification_api/app.py:435` create_app.read_report_version
- _... 5 more_

### Most-called symbols

| Symbol | Called by | Where |
| --- | --- | --- |
| `run` | 96 | `services/spike_app/g1c_paid.py:86` |
| `test_identical_claimant_survives_publishers_real_commit_failure.run` | 95 | `tests/security/test_p6_coverage_claims.py:109` |
| `CatalogRows.fetchall` | 61 | `tests/unit/test_p6_acl_normalization.py:22` |
| `test_ensure_metrics_role_refuses_unowned_or_privileged_collision_before_alter._FakeRes.fetchall` | 61 | `tests/unit/test_p6_observability.py:757` |
| `test_exporter_omits_db_series_on_pg_failure_and_restores_nonzero_counters._FakeDbResult.fetchall` | 61 | `tests/unit/test_p6_observability.py:672` |
| `test_p6_trace_uses_sealed_cut_binds_p5_proof_and_handles_no_artifact_cli._FakeResult.fetchall` | 61 | `tests/unit/test_p6_observability.py:343` |
| `FakeClock.monotonic` | 58 | `tests/integration/test_spike_app.py:29` |
| `APIHarness.post` | 56 | `tests/integration/conftest.py:144` |
| `Database.transaction` | 53 | `tests/unit/test_p4_resume_guard.py:25` |
| `_DummyConn.transaction` | 53 | `tests/unit/test_p5_verify_boundary.py:134` |
| `_VerdictConn.transaction` | 53 | `tests/unit/test_p5_verify_boundary.py:176` |
| `test_ensure_metrics_role_refuses_unowned_or_privileged_collision_before_alter._FakeAdminConn.transaction` | 53 | `tests/unit/test_p6_observability.py:774` |

Query it instead of grepping:

```bash
python ai-agent-workspace-pack/_agent_ops/tools/explore.py --root . --symbol <name>    # callers, callees, flow
python ai-agent-workspace-pack/_agent_ops/tools/explore.py --root . --impact <name>    # blast radius + tests (ambiguous: use Cls.method)
python ai-agent-workspace-pack/_agent_ops/tools/explore.py --root . --path <a> <b>     # how a reaches b
```

## Entry Points

- `services/ingestion_api/__main__.py`
- `services/ingestion_api/app.py`
- `services/spike_app/app.py`
- `services/spike_app/server.py`
- `services/verification_api/__main__.py`
- `services/verification_api/app.py`

## Oversized Files

Files past 400 lines. Long files are where agents lose the thread and
where unrelated responsibilities collect. Split along a responsibility
boundary before adding to one of these.

| File | Lines |
| --- | --- |
| `tools/meterproof/p7_reproduce.py` | 1676 |
| `tools/meterproof/p6_runbook_verify.py` | 1431 |
| `tools/meterproof/p6_phase3_drills.py` | 1339 |
| `tools/meterproof/p7_bench_run.py` | 1217 |
| `tests/e2e/test_p2_vertical_slice.py` | 1124 |
| `tools/meterproof/p7_evidence_index.py` | 1116 |
| `tools/meterproof/p6_load.py` | 1115 |
| `tools/meterproof/p6_exporter.py` | 1048 |
| `tests/unit/test_p6_observability.py` | 1046 |
| `tests/security/test_p6_hardening.py` | 1029 |

## Isolated Files

61 file(s) have no resolved local imports in either direction.
They are listed only on demand -- enumerating them here would recreate the
context bloat this map exists to prevent.

## Drill Down

This map is deliberately shallow. For the affected zone of a specific change:

```bash
python ai-agent-workspace-pack/_agent_ops/tools/scan_deps.py --root . --seed "<keyword>" --hops 2 --output markdown
```

## Limits

- Covers `.py`, `.js`, `.jsx`, `.ts`, `.tsx`, `.java`, `.cs` only. Java and C#
  are regex-extracted (not parsed): their calls are always `weak`, and C#
  has no file import edges because `using` names namespaces, not files.
- Relative imports resolve exactly. Absolute Python imports and JS path
  aliases are inferred by probing parent directories, so they can be wrong;
  package imports (`react`, `numpy`) are not followed at all.
- Dynamic imports, DI wiring, and runtime registries are invisible here.
  Verify before claiming a file is unused.
