# Contributing to METERPROOF

Thank you for helping improve METERPROOF. This repository is developed and
verified **offline** on a local-only branch. Please read this guide and
`SECURITY.md` before opening an issue or pull request.

## Development prerequisites

- **Python 3.13** (tested locally with `3.13.9`).
- A locked `uv` / virtual environment for the repository (for example the
  maintained local venv). Do not install or upgrade dependencies casually.
- Run Python with bytecode writing disabled (`PYTHONDONTWRITEBYTECODE=1`,
  `python -B`), pytest with `-p no:cacheprovider`, ruff with `--no-cache`, and
  mypy with `--cache-dir=NUL`/`--cache-dir=...` so no `.pytest_cache`,
  `.ruff_cache`, `__pycache__`, or `.mypy_cache` directories are left in the
  repository root.

## Offline verification commands

From the repository root, using the locked Python 3.13 environment:

```text
python -B -m pytest -p no:cacheprovider tests/lite -q --no-header
python -B -m ruff check --no-cache infra core services tools tests independent_oracle pipelines products packaging/lite
python -B -m ruff format --no-cache --check infra core services tools tests independent_oracle pipelines products packaging/lite
python -B -m mypy --cache-dir=NUL infra core services independent_oracle products tests tools packaging/lite
python -B tools/meterproof/check_adr_scores.py --root .
# Surface B internal checkouts only (when AGENTS.md and ai-agent-workspace-pack/ are present):
python -B tools/meterproof/validate_overlay.py --target .
python -B ai-agent-workspace-pack/scripts/check_repo_hygiene.py --root .
```

Release preparation for Lite is offline and writes artifacts **outside** the
repository working tree:

```text
python -B packaging/lite/release_prep.py --out-dir <external-dir> --source-commit <sha>
```

## Package boundaries and dependencies

METERPROOF enforces strict **package boundary** isolation:

- `products/lite/**` must never import `core.comparator`, `core.replay`,
  `core.publication`, `services`, `pipelines`, `independent_oracle`,
  `products.atlas`, database clients, or any network/`importlib` module.
  Diagnostics probes dependencies through direct imports only.
- `core/**`, `services/**`, `pipelines/**`, `independent_oracle/**`, and
  `tools/meterproof/**` must never import `products.lite` or `products.atlas`.
- `products/atlas/**` is read-only and must never write Core state or financial
  truth.

Validate boundaries with:

```text
python -B -m pytest -p no:cacheprovider tests/unit/test_lite_package_boundaries.py tests/unit/test_atlas_package_boundaries.py -q --no-header
```

There must be **no new dependencies** without an explicit ADR and Owner approval.
`pyproject.toml`, `uv.lock`, and `contracts/jsonschema/**` are frozen unless a
governed change explicitly authorizes them.

## Secret and PII hygiene

Contributions must contain **zero secrets and zero customer PII**. Never commit
or paste provider API keys, bearer tokens, `.env` files, real customer invoices,
raw production prompts, or personal data. Use only `SYNTHETIC` fixtures with
fabricated identifiers and amounts. Security reports follow the zero-custody
process in `SECURITY.md`; never open a public issue containing real secrets.

## License

METERPROOF is licensed under the **Apache-2.0** License. By contributing, you
agree that your contributions are licensed under the terms in the root
[`LICENSE`](LICENSE) file.
