# Repo Map / Ban do ma nguon

Generated file. Do not hand-edit; regenerate with
`python ai-agent-workspace-pack/_agent_ops/tools/generate_repo_map.py --root . --output ai-agent-workspace-pack/_agent_ops/REPO_MAP.md --force`.

Read this BEFORE grepping the repository. It answers "where does the code
live" and "what breaks if I touch this" in one Tier-1 read.

## Last Verified Commit

`b155aa8`

## Indexed Source Fingerprint

`sha256:65:8501b86029e488a25ad60855f1b3c82cc3c3479b784106023be76c5e224f0dfd`

## Snapshot

- Branch: `p2/wave-04-p2.1-g2`
- Generated: `2026-12-02`
- Code files indexed: 65
- Stack: Python

## Modules

`Inbound` counts imports coming from OUTSIDE the module: higher means more
code depends on it, so changes there travel further.

| Module | Files | Inbound | Entry points |
| --- | --- | --- | --- |
| `services` | 23 | 16 | `services/ingestion_api/__main__.py`, `services/ingestion_api/app.py`, `services/spike_app/app.py` |
| `core` | 5 | 4 | - |
| `tools` | 4 | 2 | - |
| `independent_oracle` | 2 | 2 | - |
| `tests` | 27 | 0 | - |
| `infra` | 4 | 0 | - |

## Hot Files (widest blast radius)

Ranked by fan-in. Treat an edit here as cross-module until proven otherwise.

| File | Imported by | Imports |
| --- | --- | --- |
| `services/spike_app/client_support.py` | 10 | 0 |
| `services/spike_app/openrouter_client.py` | 8 | 5 |
| `core/evidence/adapters/common.py` | 4 | 0 |
| `services/spike_app/app.py` | 4 | 2 |
| `services/ingestion_api/app.py` | 3 | 3 |
| `services/ingestion_api/contracts.py` | 3 | 0 |
| `independent_oracle/__init__.py` | 2 | 1 |
| `services/durable_worker/worker.py` | 2 | 1 |
| `services/ingestion_api/auth.py` | 2 | 0 |
| `services/spike_app/evidence_ledger.py` | 2 | 1 |
| `services/spike_app/http_transport.py` | 2 | 1 |
| `services/spike_app/provider_evidence.py` | 2 | 0 |
| `tests/integration/stub_openrouter.py` | 2 | 0 |
| `core/evidence/adapters/invoice_csv.py` | 1 | 1 |
| `core/evidence/adapters/openrouter_generation.py` | 1 | 1 |

## Symbol Graph

464 symbols, 813 edges (exact 376, heuristic 400, ambiguous 37, weak 0).

### Routes

- `GET /healthz` -> `services/ingestion_api/app.py:75` create_app.healthz
- `GET /v1/source-receipts/{source_receipt_id}` -> `services/ingestion_api/app.py:162` create_app.read_source_receipt
- `POST /v1/source-receipts` -> `services/ingestion_api/app.py:91` create_app.create_source_receipt

### Most-called symbols

| Symbol | Called by | Where |
| --- | --- | --- |
| `OpenRouterClient` | 18 | `services/spike_app/openrouter_client.py:61` |
| `utc_timestamp` | 17 | `services/spike_app/client_support.py:33` |
| `token` | 15 | `tests/integration/test_db_contract.py:29` |
| `StubOpenRouterServer` | 14 | `tests/integration/stub_openrouter.py:79` |
| `settings` | 14 | `tests/unit/test_openrouter_client.py:29` |
| `AdapterError` | 13 | `core/evidence/adapters/common.py:32` |
| `APIHarness.post` | 12 | `tests/integration/conftest.py:112` |
| `insert_request_intent` | 12 | `tests/integration/test_db_contract.py:37` |
| `APIHarness.receipt` | 11 | `tests/integration/conftest.py:35` |
| `OpenRouterClient.free_model_allowlist` | 10 | `services/spike_app/openrouter_client.py:141` |
| `StubReply` | 10 | `tests/integration/stub_openrouter.py:17` |
| `StubState.queue` | 9 | `tests/integration/stub_openrouter.py:67` |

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
| `tests/integration/test_db_contract.py` | 682 |
| `tools/meterproof/p1_spike.py` | 654 |
| `services/spike_app/live_lookup.py` | 529 |
| `infra/db/versions/0002_core_schema.py` | 468 |
| `tests/unit/test_openrouter_client.py` | 435 |
| `independent_oracle/oracle.py` | 418 |

## Isolated Files

23 file(s) have no resolved local imports in either direction.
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
