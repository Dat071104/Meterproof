# Repo Map / Ban do ma nguon

Generated file. Do not hand-edit; regenerate with
`python ai-agent-workspace-pack/_agent_ops/tools/generate_repo_map.py --root . --output ai-agent-workspace-pack/_agent_ops/REPO_MAP.md --force`.

Read this BEFORE grepping the repository. It answers "where does the code
live" and "what breaks if I touch this" in one Tier-1 read.

## Last Verified Commit

`98bbb99`

## Indexed Source Fingerprint

`sha256:249:7eccc9958240a6e7892a563ec71223329149034465c1f814f7e491fcd40d424a`

## Snapshot

- Branch: `p6/wave-08-p6`
- Generated: `2026-12-06`
- Code files indexed: 249
- Stack: Python

## Modules

`Inbound` counts imports coming from OUTSIDE the module: higher means more
code depends on it, so changes there travel further.

| Module | Files | Inbound | Entry points |
| --- | --- | --- | --- |
| `core` | 19 | 144 | - |
| `services` | 36 | 111 | `services/ingestion_api/__main__.py`, `services/ingestion_api/app.py`, `services/spike_app/app.py` |
| `tools` | 42 | 54 | - |
| `independent_oracle` | 3 | 8 | - |
| `tests` | 107 | 1 | - |
| `pipelines` | 30 | 0 | - |
| `infra` | 12 | 0 | - |

## Hot Files (widest blast radius)

Ranked by fan-in. Treat an edit here as cross-module until proven otherwise.

| File | Imported by | Imports |
| --- | --- | --- |
| `core/comparator/__init__.py` | 30 | 0 |
| `tests/integration/conftest.py` | 27 | 3 |
| `core/replay/isolated.py` | 23 | 4 |
| `core/publication/publisher.py` | 21 | 0 |
| `services/durable_worker/worker.py` | 21 | 1 |
| `core/replay/sealed_bundle.py` | 19 | 1 |
| `services/ingestion_api/contracts.py` | 19 | 0 |
| `tools/meterproof/freeze_manifest.py` | 19 | 5 |
| `tools/meterproof/p4_handshake.py` | 18 | 2 |
| `core/evidence/adapters/invoice_csv.py` | 15 | 1 |
| `core/publication/verification.py` | 15 | 4 |
| `tests/integration/p3_support.py` | 15 | 7 |
| `tools/meterproof/p4_setup.py` | 15 | 2 |
| `services/ingestion_api/auth.py` | 13 | 0 |
| `services/spike_app/client_support.py` | 12 | 0 |

## Symbol Graph

1416 symbols, 4281 edges (exact 887, heuristic 1999, ambiguous 918, weak 477).

### Routes

- `GET /` -> `services/verification_api/app.py:534` create_app.root_redirect
- `GET /healthz` -> `services/ingestion_api/app.py:188` create_app.healthz
- `GET /healthz` -> `services/verification_api/app.py:276` create_app.healthz
- `GET /readyz` -> `services/verification_api/app.py:289` create_app.readyz
- `GET /ui` -> `services/verification_api/app.py:538` create_app.ui_reports
- `GET /ui/coverage` -> `services/verification_api/app.py:610` create_app.ui_coverage
- `GET /ui/incidents` -> `services/verification_api/app.py:577` create_app.ui_incidents
- `GET /ui/incidents/{incident_id}` -> `services/verification_api/app.py:590` create_app.ui_incident_detail
- `GET /ui/reports/{report_version_id}` -> `services/verification_api/app.py:555` create_app.ui_report_detail
- `GET /v1/coverage-and-limits` -> `services/verification_api/app.py:514` create_app.coverage_and_limits
- `GET /v1/incidents` -> `services/verification_api/app.py:466` create_app.list_incidents
- `GET /v1/incidents/{incident_id}` -> `services/verification_api/app.py:494` create_app.read_incident
- `GET /v1/reports` -> `services/verification_api/app.py:315` create_app.list_reports
- `GET /v1/reports/current` -> `services/verification_api/app.py:350` create_app.read_current_report
- `GET /v1/reports/{report_version_id}` -> `services/verification_api/app.py:382` create_app.read_report_version
- _... 5 more_

### Most-called symbols

| Symbol | Called by | Where |
| --- | --- | --- |
| `Database.fetchone` | 125 | `tests/unit/test_p4_resume_guard.py:32` |
| `test_resume_rejects_coordinates_that_cannot_cover_stored_offset.SlotDatabase.fetchone` | 125 | `tests/unit/test_p4_resume_guard.py:69` |
| `_DummyConn.fetchone` | 125 | `tests/unit/test_p5_verify_boundary.py:140` |
| `_VerdictConn.fetchone` | 125 | `tests/unit/test_p5_verify_boundary.py:183` |
| `run` | 62 | `services/spike_app/g1c_paid.py:86` |
| `test_identical_claimant_survives_publishers_real_commit_failure.run` | 61 | `tests/security/test_p6_coverage_claims.py:100` |
| `APIHarness.post` | 51 | `tests/integration/conftest.py:144` |
| `CatalogRows.fetchall` | 50 | `tests/unit/test_p6_acl_normalization.py:22` |
| `Database.transaction` | 46 | `tests/unit/test_p4_resume_guard.py:25` |
| `_DummyConn.transaction` | 46 | `tests/unit/test_p5_verify_boundary.py:134` |
| `_VerdictConn.transaction` | 46 | `tests/unit/test_p5_verify_boundary.py:176` |
| `APIHarness.receipt` | 40 | `tests/integration/conftest.py:67` |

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
| `tests/e2e/test_p2_vertical_slice.py` | 1111 |
| `tests/security/test_p6_hardening.py` | 1029 |
| `tools/meterproof/p4_cdc.py` | 923 |
| `tools/meterproof/p5_tmatrix_live.py` | 864 |
| `tools/meterproof/p4_identities.py` | 838 |
| `tools/meterproof/p6_backup_restore.py` | 774 |
| `tools/meterproof/p5_mp004.py` | 702 |
| `tests/integration/test_db_contract.py` | 693 |
| `services/verification_api/app.py` | 630 |
| `tests/integration/test_p6_verification_api.py` | 611 |

## Isolated Files

60 file(s) have no resolved local imports in either direction.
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
