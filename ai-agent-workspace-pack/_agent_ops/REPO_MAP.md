# Repo Map / Ban do ma nguon

Generated file. Do not hand-edit; regenerate with
`python ai-agent-workspace-pack/_agent_ops/tools/generate_repo_map.py --root . --output ai-agent-workspace-pack/_agent_ops/REPO_MAP.md --force`.

Read this BEFORE grepping the repository. It answers "where does the code
live" and "what breaks if I touch this" in one Tier-1 read.

## Last Verified Commit

`a1edb10`

## Indexed Source Fingerprint

`sha256:178:da6740d97d7d5cdc64e767450cf7fa057eb69b18afb2566db446e4e486ecf5ab`

## Snapshot

- Branch: `p4/wave-06-p4.1-p4.4`
- Generated: `2026-12-03`
- Code files indexed: 178
- Stack: Python

## Modules

`Inbound` counts imports coming from OUTSIDE the module: higher means more
code depends on it, so changes there travel further.

| Module | Files | Inbound | Entry points |
| --- | --- | --- | --- |
| `core` | 16 | 73 | - |
| `services` | 26 | 70 | `services/ingestion_api/__main__.py`, `services/ingestion_api/app.py`, `services/spike_app/app.py` |
| `tools` | 23 | 24 | - |
| `independent_oracle` | 3 | 6 | - |
| `tests` | 70 | 0 | - |
| `pipelines` | 29 | 0 | - |
| `infra` | 11 | 0 | - |

## Hot Files (widest blast radius)

Ranked by fan-in. Treat an edit here as cross-module until proven otherwise.

| File | Imported by | Imports |
| --- | --- | --- |
| `tests/integration/conftest.py` | 18 | 2 |
| `services/durable_worker/worker.py` | 15 | 1 |
| `services/ingestion_api/contracts.py` | 15 | 0 |
| `tools/meterproof/freeze_manifest.py` | 13 | 5 |
| `core/comparator/__init__.py` | 12 | 0 |
| `core/replay/isolated.py` | 12 | 4 |
| `services/spike_app/client_support.py` | 12 | 0 |
| `core/evidence/adapters/invoice_csv.py` | 10 | 1 |
| `core/replay/sealed_bundle.py` | 10 | 1 |
| `services/spike_app/openrouter_client.py` | 10 | 5 |
| `services/ingestion_api/auth.py` | 9 | 0 |
| `tests/integration/p3_support.py` | 9 | 7 |
| `tools/meterproof/p4_setup.py` | 9 | 1 |
| `core/publication/publisher.py` | 8 | 0 |
| `core/publication/verification.py` | 8 | 2 |

## Symbol Graph

1005 symbols, 3126 edges (exact 628, heuristic 1205, ambiguous 869, weak 424).

### Routes

- `GET /healthz` -> `services/ingestion_api/app.py:77` create_app.healthz
- `GET /v1/source-receipts/{source_receipt_id}` -> `services/ingestion_api/app.py:169` create_app.read_source_receipt
- `POST /v1/source-receipts` -> `services/ingestion_api/app.py:93` create_app.create_source_receipt

### Most-called symbols

| Symbol | Called by | Where |
| --- | --- | --- |
| `JdbcCandidateSink.execute` | 164 | `pipelines/flink_java/src/main/java/io/meterproof/flink/JdbcCandidateSink.java:26` |
| `downgrade.Capture.execute` | 157 | `infra/db/versions/0005_temporal_revisions.py:205` |
| `_freeze.execute` | 157 | `tests/unit/test_freeze_policy_guards.py:53` |
| `Database.execute` | 157 | `tests/unit/test_p4_resume_guard.py:20` |
| `Database.fetchone` | 81 | `tests/unit/test_p4_resume_guard.py:24` |
| `test_resume_rejects_coordinates_that_cannot_cover_stored_offset.SlotDatabase.fetchone` | 81 | `tests/unit/test_p4_resume_guard.py:61` |
| `APIHarness.post` | 41 | `tests/integration/conftest.py:144` |
| `run` | 32 | `services/spike_app/g1c_paid.py:86` |
| `APIHarness.receipt` | 32 | `tests/integration/conftest.py:67` |
| `Database.transaction` | 32 | `tests/unit/test_p4_resume_guard.py:17` |
| `CompletionFiles.validate` | 24 | `pipelines/flink_java/src/main/java/io/meterproof/flink/CompletionFiles.java:38` |
| `CoverageClosure.validate` | 23 | `pipelines/flink_java/src/main/java/io/meterproof/flink/CoverageClosure.java:8` |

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

## Oversized Files

Files past 400 lines. Long files are where agents lose the thread and
where unrelated responsibilities collect. Split along a responsibility
boundary before adding to one of these.

| File | Lines |
| --- | --- |
| `tests/e2e/test_p2_vertical_slice.py` | 1049 |
| `tools/meterproof/p4_identities.py` | 838 |
| `tools/meterproof/p4_cdc.py` | 813 |
| `tests/integration/test_db_contract.py` | 693 |
| `tools/meterproof/p1_spike.py` | 552 |
| `tests/integration/test_p4_cdc.py` | 534 |
| `services/spike_app/live_lookup.py` | 529 |
| `tools/meterproof/freeze_manifest.py` | 525 |
| `infra/db/versions/0002_core_schema.py` | 468 |
| `independent_oracle/oracle.py` | 460 |

## Isolated Files

57 file(s) have no resolved local imports in either direction.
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
