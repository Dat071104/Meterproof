# Repo Map / Ban do ma nguon

Generated file. Do not hand-edit; regenerate with
`python ai-agent-workspace-pack/_agent_ops/tools/generate_repo_map.py --root . --output ai-agent-workspace-pack/_agent_ops/REPO_MAP.md --force`.

Read this BEFORE grepping the repository. It answers "where does the code
live" and "what breaks if I touch this" in one Tier-1 read.

## Last Verified Commit

`5750f6b`

## Indexed Source Fingerprint

`sha256:163:d969ffc7200ea79471663c6c46fd13c364b9afd69e79f8962b2b27c4ab6b1915`

## Snapshot

- Branch: `p4/wave-06-p4.1-p4.4`
- Generated: `2026-12-03`
- Code files indexed: 163
- Stack: Python

## Modules

`Inbound` counts imports coming from OUTSIDE the module: higher means more
code depends on it, so changes there travel further.

| Module | Files | Inbound | Entry points |
| --- | --- | --- | --- |
| `services` | 26 | 65 | `services/ingestion_api/__main__.py`, `services/ingestion_api/app.py`, `services/spike_app/app.py` |
| `core` | 16 | 65 | - |
| `tools` | 18 | 21 | - |
| `independent_oracle` | 3 | 6 | - |
| `tests` | 67 | 0 | - |
| `pipelines` | 23 | 0 | - |
| `infra` | 10 | 0 | - |

## Hot Files (widest blast radius)

Ranked by fan-in. Treat an edit here as cross-module until proven otherwise.

| File | Imported by | Imports |
| --- | --- | --- |
| `tests/integration/conftest.py` | 18 | 2 |
| `services/durable_worker/worker.py` | 14 | 1 |
| `services/ingestion_api/contracts.py` | 14 | 0 |
| `services/spike_app/client_support.py` | 12 | 0 |
| `tools/meterproof/freeze_manifest.py` | 12 | 5 |
| `core/replay/isolated.py` | 11 | 4 |
| `services/spike_app/openrouter_client.py` | 10 | 5 |
| `core/comparator/__init__.py` | 9 | 0 |
| `core/evidence/adapters/invoice_csv.py` | 9 | 1 |
| `tests/integration/p3_support.py` | 9 | 7 |
| `core/publication/publisher.py` | 8 | 0 |
| `core/publication/verification.py` | 8 | 2 |
| `core/replay/sealed_bundle.py` | 8 | 1 |
| `services/ingestion_api/auth.py` | 8 | 0 |
| `services/ingestion_api/storage.py` | 7 | 3 |

## Symbol Graph

900 symbols, 2482 edges (exact 587, heuristic 1086, ambiguous 535, weak 274).

### Routes

- `GET /healthz` -> `services/ingestion_api/app.py:77` create_app.healthz
- `GET /v1/source-receipts/{source_receipt_id}` -> `services/ingestion_api/app.py:169` create_app.read_source_receipt
- `POST /v1/source-receipts` -> `services/ingestion_api/app.py:93` create_app.create_source_receipt

### Most-called symbols

| Symbol | Called by | Where |
| --- | --- | --- |
| `JdbcCandidateSink.execute` | 155 | `pipelines/flink_java/src/main/java/io/meterproof/flink/JdbcCandidateSink.java:12` |
| `downgrade.Capture.execute` | 149 | `infra/db/versions/0005_temporal_revisions.py:205` |
| `_freeze.execute` | 149 | `tests/unit/test_freeze_policy_guards.py:53` |
| `APIHarness.post` | 41 | `tests/integration/conftest.py:144` |
| `APIHarness.receipt` | 32 | `tests/integration/conftest.py:67` |
| `run` | 29 | `services/spike_app/g1c_paid.py:86` |
| `CoverageClosure.validate` | 21 | `pipelines/flink_java/src/main/java/io/meterproof/flink/CoverageClosure.java:7` |
| `process_event_once` | 20 | `services/durable_worker/worker.py:265` |
| `APIHarness.get` | 19 | `tests/integration/conftest.py:147` |
| `utc_timestamp` | 18 | `services/spike_app/client_support.py:33` |
| `OpenRouterClient` | 18 | `services/spike_app/openrouter_client.py:61` |
| `FakeClock.sleep` | 18 | `tests/integration/test_spike_app.py:32` |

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
| `tools/meterproof/p4_cdc.py` | 700 |
| `tests/integration/test_db_contract.py` | 693 |
| `tools/meterproof/p1_spike.py` | 552 |
| `tests/integration/test_p4_cdc.py` | 534 |
| `services/spike_app/live_lookup.py` | 529 |
| `tools/meterproof/freeze_manifest.py` | 525 |
| `infra/db/versions/0002_core_schema.py` | 468 |
| `independent_oracle/oracle.py` | 460 |

## Isolated Files

48 file(s) have no resolved local imports in either direction.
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
