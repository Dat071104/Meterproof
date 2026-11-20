# Repo Map / Ban do ma nguon

Generated file. Do not hand-edit; regenerate with
`python ai-agent-workspace-pack/_agent_ops/tools/generate_repo_map.py --root . --output ai-agent-workspace-pack/_agent_ops/REPO_MAP.md --force`.

Read this BEFORE grepping the repository. It answers "where does the code
live" and "what breaks if I touch this" in one Tier-1 read.

## Last Verified Commit

`e2dd3cd`

## Indexed Source Fingerprint

`sha256:26:b0db524468ac5005aca652823c81945440e0ca98b8d7b6e4e6aa276a5f0e6263`

## Snapshot

- Branch: `p1/wave-03-p1.1-g1`
- Generated: `2026-11-21`
- Code files indexed: 26
- Stack: Python

## Modules

`Inbound` counts imports coming from OUTSIDE the module: higher means more
code depends on it, so changes there travel further.

| Module | Files | Inbound | Entry points |
| --- | --- | --- | --- |
| `services` | 11 | 9 | `services/spike_app/app.py`, `services/spike_app/server.py` |
| `tools` | 3 | 1 | - |
| `tests` | 10 | 0 | - |
| `infra` | 2 | 0 | - |

## Hot Files (widest blast radius)

Ranked by fan-in. Treat an edit here as cross-module until proven otherwise.

| File | Imported by | Imports |
| --- | --- | --- |
| `services/spike_app/client_support.py` | 8 | 0 |
| `services/spike_app/openrouter_client.py` | 7 | 5 |
| `services/spike_app/app.py` | 4 | 2 |
| `services/spike_app/evidence_ledger.py` | 2 | 1 |
| `services/spike_app/http_transport.py` | 2 | 1 |
| `tests/integration/stub_openrouter.py` | 2 | 0 |
| `services/spike_app/client_config.py` | 1 | 1 |
| `services/spike_app/key_usage.py` | 1 | 2 |
| `services/spike_app/live_run.py` | 1 | 4 |
| `services/spike_app/server.py` | 1 | 2 |
| `services/spike_app/streaming.py` | 1 | 1 |
| `tools/meterproof/check_adr_scores.py` | 1 | 0 |

## Symbol Graph

192 symbols, 361 edges (exact 113, heuristic 223, ambiguous 25, weak 0).

### Most-called symbols

| Symbol | Called by | Where |
| --- | --- | --- |
| `utc_timestamp` | 15 | `services/spike_app/client_support.py:33` |
| `StubOpenRouterServer` | 14 | `tests/integration/stub_openrouter.py:79` |
| `OpenRouterClient` | 12 | `services/spike_app/openrouter_client.py:60` |
| `StubReply` | 9 | `tests/integration/stub_openrouter.py:17` |
| `SpikeApp.handle_request` | 8 | `services/spike_app/app.py:89` |
| `KeyUsageReader.read` | 8 | `services/spike_app/key_usage.py:21` |
| `StubState.queue` | 8 | `tests/integration/stub_openrouter.py:67` |
| `settings` | 8 | `tests/unit/test_openrouter_client.py:29` |
| `ProviderResponseError` | 7 | `services/spike_app/client_support.py:109` |
| `load_json` | 7 | `tests/contracts/test_contract_schemas.py:13` |
| `StubState.call_count` | 7 | `tests/integration/stub_openrouter.py:74` |
| `load_events` | 7 | `tests/integration/test_spike_app.py:55` |

Query it instead of grepping:

```bash
python ai-agent-workspace-pack/_agent_ops/tools/explore.py --root . --symbol <name>    # callers, callees, flow
python ai-agent-workspace-pack/_agent_ops/tools/explore.py --root . --impact <name>    # blast radius + tests (ambiguous: use Cls.method)
python ai-agent-workspace-pack/_agent_ops/tools/explore.py --root . --path <a> <b>     # how a reaches b
```

## Entry Points

- `services/spike_app/app.py`
- `services/spike_app/server.py`

## Isolated Files

9 file(s) have no resolved local imports in either direction.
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
