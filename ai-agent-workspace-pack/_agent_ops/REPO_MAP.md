# Repo Map / Ban do ma nguon

Generated file. Do not hand-edit; regenerate with
`python ai-agent-workspace-pack/_agent_ops/tools/generate_repo_map.py --root . --output ai-agent-workspace-pack/_agent_ops/REPO_MAP.md --force`.

Read this BEFORE grepping the repository. It answers "where does the code
live" and "what breaks if I touch this" in one Tier-1 read.

## Last Verified Commit

`ae794e8`

## Indexed Source Fingerprint

`sha256:107:ef10bbf7c0e705220960ab079e9a98029fb4435323af014be926f95fa53bfd04`

## Snapshot

- Branch: `p3/wave-05-p3.1-p3.4`
- Generated: `2026-12-02`
- Code files indexed: 107
- Stack: Python

## Modules

`Inbound` counts imports coming from OUTSIDE the module: higher means more
code depends on it, so changes there travel further.

| Module | Files | Inbound | Entry points |
| --- | --- | --- | --- |
| `services` | 25 | 40 | `services/ingestion_api/__main__.py`, `services/ingestion_api/app.py`, `services/spike_app/app.py` |
| `core` | 12 | 30 | - |
| `tools` | 10 | 14 | - |
| `independent_oracle` | 3 | 5 | - |
| `tests` | 50 | 0 | - |
| `infra` | 7 | 0 | - |

## Hot Files (widest blast radius)

Ranked by fan-in. Treat an edit here as cross-module until proven otherwise.

| File | Imported by | Imports |
| --- | --- | --- |
| `services/spike_app/client_support.py` | 11 | 0 |
| `tools/meterproof/freeze_manifest.py` | 11 | 4 |
| `services/spike_app/openrouter_client.py` | 8 | 5 |
| `tests/integration/conftest.py` | 8 | 2 |
| `core/replay/sealed_bundle.py` | 7 | 0 |
| `services/ingestion_api/contracts.py` | 7 | 0 |
| `core/evidence/adapters/invoice_csv.py` | 6 | 1 |
| `services/durable_worker/worker.py` | 6 | 1 |
| `core/evidence/adapters/common.py` | 5 | 0 |
| `independent_oracle/__init__.py` | 5 | 1 |
| `services/ingestion_api/auth.py` | 5 | 0 |
| `core/comparator/__init__.py` | 4 | 0 |
| `services/ingestion_api/generation_guard.py` | 4 | 0 |
| `services/ingestion_api/storage.py` | 4 | 3 |
| `services/spike_app/app.py` | 4 | 2 |

## Symbol Graph

630 symbols, 1426 edges (exact 495, heuristic 688, ambiguous 243, weak 0).

### Routes

- `GET /healthz` -> `services/ingestion_api/app.py:77` create_app.healthz
- `GET /v1/source-receipts/{source_receipt_id}` -> `services/ingestion_api/app.py:169` create_app.read_source_receipt
- `POST /v1/source-receipts` -> `services/ingestion_api/app.py:93` create_app.create_source_receipt

### Most-called symbols

| Symbol | Called by | Where |
| --- | --- | --- |
| `downgrade.Capture.execute` | 102 | `infra/db/versions/0005_temporal_revisions.py:205` |
| `_freeze.execute` | 102 | `tests/unit/test_freeze_policy_guards.py:53` |
| `APIHarness.post` | 35 | `tests/integration/conftest.py:144` |
| `APIHarness.receipt` | 29 | `tests/integration/conftest.py:67` |
| `OpenRouterClient` | 18 | `services/spike_app/openrouter_client.py:61` |
| `utc_timestamp` | 17 | `services/spike_app/client_support.py:33` |
| `token` | 15 | `tests/integration/test_db_contract.py:29` |
| `AdapterError` | 14 | `core/evidence/adapters/common.py:32` |
| `StubOpenRouterServer` | 14 | `tests/integration/stub_openrouter.py:79` |
| `settings` | 14 | `tests/unit/test_openrouter_client.py:30` |
| `insert_request_intent` | 12 | `tests/integration/test_db_contract.py:37` |
| `process_event_once` | 11 | `services/durable_worker/worker.py:265` |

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
| `tests/e2e/test_p2_vertical_slice.py` | 1041 |
| `tests/integration/test_db_contract.py` | 693 |
| `tools/meterproof/p1_spike.py` | 552 |
| `services/spike_app/live_lookup.py` | 529 |
| `tools/meterproof/freeze_manifest.py` | 486 |
| `infra/db/versions/0002_core_schema.py` | 468 |
| `independent_oracle/oracle.py` | 448 |
| `tests/unit/test_openrouter_client.py` | 436 |
| `tests/integration/test_dbt_seed_fixture.py` | 405 |

## Isolated Files

22 file(s) have no resolved local imports in either direction.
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
