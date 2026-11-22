# Repo Map / Ban do ma nguon

Generated file. Do not hand-edit; regenerate with
`python ai-agent-workspace-pack/_agent_ops/tools/generate_repo_map.py --root . --output ai-agent-workspace-pack/_agent_ops/REPO_MAP.md --force`.

Read this BEFORE grepping the repository. It answers "where does the code
live" and "what breaks if I touch this" in one Tier-1 read.

## Last Verified Commit

`11ff1b7`

## Indexed Source Fingerprint

`sha256:39:a9e80bbab3f7b9f86b3aafcc75ab4f063eec16940b79cad6f2cb70b5009ca874`

## Snapshot

- Branch: `p1/wave-03-p1.1-g1`
- Generated: `2026-11-21`
- Code files indexed: 39
- Stack: Python

## Modules

`Inbound` counts imports coming from OUTSIDE the module: higher means more
code depends on it, so changes there travel further.

| Module | Files | Inbound | Entry points |
| --- | --- | --- | --- |
| `services` | 13 | 12 | `services/spike_app/app.py`, `services/spike_app/server.py` |
| `tools` | 4 | 2 | - |
| `independent_oracle` | 2 | 2 | - |
| `tests` | 18 | 0 | - |
| `infra` | 2 | 0 | - |

## Hot Files (widest blast radius)

Ranked by fan-in. Treat an edit here as cross-module until proven otherwise.

| File | Imported by | Imports |
| --- | --- | --- |
| `services/spike_app/client_support.py` | 10 | 0 |
| `services/spike_app/openrouter_client.py` | 8 | 5 |
| `services/spike_app/app.py` | 4 | 2 |
| `independent_oracle/__init__.py` | 2 | 1 |
| `services/spike_app/evidence_ledger.py` | 2 | 1 |
| `services/spike_app/http_transport.py` | 2 | 1 |
| `services/spike_app/provider_evidence.py` | 2 | 0 |
| `tests/integration/stub_openrouter.py` | 2 | 0 |
| `independent_oracle/oracle.py` | 1 | 0 |
| `services/spike_app/client_config.py` | 1 | 1 |
| `services/spike_app/key_usage.py` | 1 | 2 |
| `services/spike_app/live_lookup.py` | 1 | 3 |
| `services/spike_app/live_run.py` | 1 | 4 |
| `services/spike_app/server.py` | 1 | 2 |
| `services/spike_app/streaming.py` | 1 | 1 |

## Symbol Graph

302 symbols, 547 edges (exact 211, heuristic 301, ambiguous 35, weak 0).

### Most-called symbols

| Symbol | Called by | Where |
| --- | --- | --- |
| `OpenRouterClient` | 18 | `services/spike_app/openrouter_client.py:61` |
| `utc_timestamp` | 17 | `services/spike_app/client_support.py:33` |
| `StubOpenRouterServer` | 14 | `tests/integration/stub_openrouter.py:79` |
| `settings` | 14 | `tests/unit/test_openrouter_client.py:29` |
| `OpenRouterClient.free_model_allowlist` | 10 | `services/spike_app/openrouter_client.py:141` |
| `StubReply` | 10 | `tests/integration/stub_openrouter.py:17` |
| `StubState.queue` | 9 | `tests/integration/stub_openrouter.py:67` |
| `SpikeApp.handle_request` | 8 | `services/spike_app/app.py:89` |
| `KeyUsageReader.read` | 8 | `services/spike_app/key_usage.py:21` |
| `OpenRouterClient.select_fallback_models` | 8 | `services/spike_app/openrouter_client.py:191` |
| `ClientSettings.from_env_file` | 7 | `services/spike_app/client_config.py:31` |
| `ProviderResponseError` | 7 | `services/spike_app/client_support.py:109` |

Query it instead of grepping:

```bash
python ai-agent-workspace-pack/_agent_ops/tools/explore.py --root . --symbol <name>    # callers, callees, flow
python ai-agent-workspace-pack/_agent_ops/tools/explore.py --root . --impact <name>    # blast radius + tests (ambiguous: use Cls.method)
python ai-agent-workspace-pack/_agent_ops/tools/explore.py --root . --path <a> <b>     # how a reaches b
```

## Entry Points

- `services/spike_app/app.py`
- `services/spike_app/server.py`

## Oversized Files

Files past 400 lines. Long files are where agents lose the thread and
where unrelated responsibilities collect. Split along a responsibility
boundary before adding to one of these.

| File | Lines |
| --- | --- |
| `tools/meterproof/p1_spike.py` | 654 |
| `services/spike_app/live_lookup.py` | 529 |
| `tests/unit/test_openrouter_client.py` | 435 |
| `independent_oracle/oracle.py` | 418 |

## Isolated Files

13 file(s) have no resolved local imports in either direction.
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
