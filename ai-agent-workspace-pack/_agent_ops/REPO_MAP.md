# Repo Map / Ban do ma nguon

Generated file. Do not hand-edit; regenerate with
`python ai-agent-workspace-pack/_agent_ops/tools/generate_repo_map.py --root . --output ai-agent-workspace-pack/_agent_ops/REPO_MAP.md --force`.

Read this BEFORE grepping the repository. It answers "where does the code
live" and "what breaks if I touch this" in one Tier-1 read.

## Last Verified Commit

`b21a370`

## Indexed Source Fingerprint

`sha256:85:266ce372a724514a048fd29643e3aad7c848f449f89c4f7a444c3af3bbfe1f77`

## Snapshot

- Branch: `p2/wave-04-p2.1-g2`
- Generated: `2026-12-02`
- Code files indexed: 85
- Stack: Python

## Modules

`Inbound` counts imports coming from OUTSIDE the module: higher means more
code depends on it, so changes there travel further.

| Module | Files | Inbound | Entry points |
| --- | --- | --- | --- |
| `services` | 25 | 29 | `services/ingestion_api/__main__.py`, `services/ingestion_api/app.py`, `services/spike_app/app.py` |
| `core` | 6 | 14 | - |
| `tools` | 6 | 8 | - |
| `independent_oracle` | 2 | 3 | - |
| `tests` | 41 | 0 | - |
| `infra` | 5 | 0 | - |

## Hot Files (widest blast radius)

Ranked by fan-in. Treat an edit here as cross-module until proven otherwise.

| File | Imported by | Imports |
| --- | --- | --- |
| `services/spike_app/client_support.py` | 11 | 0 |
| `services/spike_app/openrouter_client.py` | 8 | 5 |
| `services/ingestion_api/contracts.py` | 6 | 0 |
| `core/evidence/adapters/common.py` | 5 | 0 |
| `core/evidence/adapters/invoice_csv.py` | 5 | 1 |
| `tools/meterproof/freeze_manifest.py` | 5 | 1 |
| `services/durable_worker/worker.py` | 4 | 1 |
| `services/spike_app/app.py` | 4 | 2 |
| `core/comparator/__init__.py` | 3 | 0 |
| `core/evidence/adapters/openrouter_generation.py` | 3 | 1 |
| `independent_oracle/__init__.py` | 3 | 1 |
| `services/ingestion_api/app.py` | 3 | 4 |
| `services/ingestion_api/auth.py` | 3 | 0 |
| `services/ingestion_api/generation_guard.py` | 3 | 0 |
| `services/durable_worker/normalizer.py` | 2 | 2 |

## Symbol Graph

570 symbols, 1116 edges (exact 469, heuristic 608, ambiguous 39, weak 0).

### Routes

- `GET /healthz` -> `services/ingestion_api/app.py:78` create_app.healthz
- `GET /v1/source-receipts/{source_receipt_id}` -> `services/ingestion_api/app.py:173` create_app.read_source_receipt
- `POST /v1/source-receipts` -> `services/ingestion_api/app.py:94` create_app.create_source_receipt

### Most-called symbols

| Symbol | Called by | Where |
| --- | --- | --- |
| `_freeze.execute` | 80 | `tests/unit/test_freeze_policy_guards.py:53` |
| `APIHarness.post` | 21 | `tests/integration/conftest.py:112` |
| `OpenRouterClient` | 18 | `services/spike_app/openrouter_client.py:61` |
| `APIHarness.receipt` | 18 | `tests/integration/conftest.py:35` |
| `utc_timestamp` | 17 | `services/spike_app/client_support.py:33` |
| `token` | 15 | `tests/integration/test_db_contract.py:29` |
| `AdapterError` | 14 | `core/evidence/adapters/common.py:32` |
| `StubOpenRouterServer` | 14 | `tests/integration/stub_openrouter.py:79` |
| `settings` | 14 | `tests/unit/test_openrouter_client.py:30` |
| `insert_request_intent` | 12 | `tests/integration/test_db_contract.py:37` |
| `OpenRouterClient.free_model_allowlist` | 10 | `services/spike_app/openrouter_client.py:141` |
| `StubReply` | 10 | `tests/integration/stub_openrouter.py:17` |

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
| `tests/e2e/test_p2_vertical_slice.py` | 1031 |
| `tests/integration/test_db_contract.py` | 693 |
| `tools/meterproof/freeze_manifest.py` | 670 |
| `tools/meterproof/p1_spike.py` | 552 |
| `services/spike_app/live_lookup.py` | 529 |
| `infra/db/versions/0002_core_schema.py` | 468 |
| `tests/unit/test_openrouter_client.py` | 436 |
| `independent_oracle/oracle.py` | 418 |
| `tests/integration/test_dbt_seed_fixture.py` | 405 |

## Isolated Files

20 file(s) have no resolved local imports in either direction.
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
