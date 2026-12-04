# Repo Map / Ban do ma nguon

Generated file. Do not hand-edit; regenerate with
`python ai-agent-workspace-pack/_agent_ops/tools/generate_repo_map.py --root . --output ai-agent-workspace-pack/_agent_ops/REPO_MAP.md --force`.

Read this BEFORE grepping the repository. It answers "where does the code
live" and "what breaks if I touch this" in one Tier-1 read.

## Last Verified Commit

`229f132`

## Indexed Source Fingerprint

`sha256:217:c072c05f237083c67e2f1d87b010d1505ab516a803c23f623f685e14165c2964`

## Snapshot

- Branch: `p5/wave-07-p5`
- Generated: `2026-12-05`
- Code files indexed: 217
- Stack: Python

## Modules

`Inbound` counts imports coming from OUTSIDE the module: higher means more
code depends on it, so changes there travel further.

| Module | Files | Inbound | Entry points |
| --- | --- | --- | --- |
| `core` | 19 | 114 | - |
| `services` | 26 | 85 | `services/ingestion_api/__main__.py`, `services/ingestion_api/app.py`, `services/spike_app/app.py` |
| `tools` | 37 | 46 | - |
| `independent_oracle` | 3 | 8 | - |
| `tests` | 91 | 1 | - |
| `pipelines` | 30 | 0 | - |
| `infra` | 11 | 0 | - |

## Hot Files (widest blast radius)

Ranked by fan-in. Treat an edit here as cross-module until proven otherwise.

| File | Imported by | Imports |
| --- | --- | --- |
| `core/comparator/__init__.py` | 28 | 0 |
| `tests/integration/conftest.py` | 21 | 2 |
| `services/durable_worker/worker.py` | 19 | 1 |
| `services/ingestion_api/contracts.py` | 19 | 0 |
| `tools/meterproof/freeze_manifest.py` | 19 | 5 |
| `core/replay/isolated.py` | 16 | 4 |
| `core/replay/sealed_bundle.py` | 16 | 1 |
| `tools/meterproof/p4_handshake.py` | 16 | 2 |
| `tools/meterproof/p4_setup.py` | 14 | 2 |
| `core/evidence/adapters/invoice_csv.py` | 12 | 1 |
| `services/spike_app/client_support.py` | 12 | 0 |
| `core/publication/publisher.py` | 11 | 0 |
| `core/publication/verification.py` | 11 | 4 |
| `services/ingestion_api/auth.py` | 11 | 0 |
| `tests/integration/p3_support.py` | 11 | 7 |

## Symbol Graph

1164 symbols, 3275 edges (exact 720, heuristic 1627, ambiguous 494, weak 434).

### Routes

- `GET /healthz` -> `services/ingestion_api/app.py:77` create_app.healthz
- `GET /v1/source-receipts/{source_receipt_id}` -> `services/ingestion_api/app.py:169` create_app.read_source_receipt
- `POST /v1/source-receipts` -> `services/ingestion_api/app.py:93` create_app.create_source_receipt

### Most-called symbols

| Symbol | Called by | Where |
| --- | --- | --- |
| `Database.fetchone` | 100 | `tests/unit/test_p4_resume_guard.py:32` |
| `test_resume_rejects_coordinates_that_cannot_cover_stored_offset.SlotDatabase.fetchone` | 100 | `tests/unit/test_p4_resume_guard.py:69` |
| `_DummyConn.fetchone` | 100 | `tests/unit/test_p5_verify_boundary.py:139` |
| `APIHarness.post` | 45 | `tests/integration/conftest.py:144` |
| `run` | 40 | `services/spike_app/g1c_paid.py:86` |
| `canonical_sha256` | 34 | `core/comparator/__init__.py:71` |
| `APIHarness.receipt` | 34 | `tests/integration/conftest.py:67` |
| `Database.transaction` | 34 | `tests/unit/test_p4_resume_guard.py:25` |
| `_DummyConn.transaction` | 34 | `tests/unit/test_p5_verify_boundary.py:133` |
| `CompletionFiles.validate` | 28 | `pipelines/flink_java/src/main/java/io/meterproof/flink/CompletionFiles.java:38` |
| `CoverageClosure.validate` | 27 | `pipelines/flink_java/src/main/java/io/meterproof/flink/CoverageClosure.java:8` |
| `process_event_once` | 27 | `services/durable_worker/worker.py:265` |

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
| `tests/e2e/test_p2_vertical_slice.py` | 1110 |
| `tools/meterproof/p4_cdc.py` | 923 |
| `tools/meterproof/p4_identities.py` | 838 |
| `tools/meterproof/p5_mp004.py` | 702 |
| `tests/integration/test_db_contract.py` | 693 |
| `tools/meterproof/p1_spike.py` | 552 |
| `tests/integration/test_p4_cdc.py` | 545 |
| `services/spike_app/live_lookup.py` | 529 |
| `tools/meterproof/freeze_manifest.py` | 525 |
| `independent_oracle/oracle.py` | 512 |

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
