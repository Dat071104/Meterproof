# Pull Request Template

## Summary

Describe the change and link the relevant milestone/receipt when applicable.

## Offline verification checklist

- [ ] I ran the relevant tests offline with Python 3.13 and `-p no:cacheprovider` (for example `python -B -m pytest -p no:cacheprovider tests/lite -q --no-header`).
- [ ] I ran the import boundary check: `check_lite_import_boundaries(ROOT) == []` via `python -B -m pytest -p no:cacheprovider tests/unit/test_lite_package_boundaries.py -q --no-header` (and no `products.lite`/`products.atlas` imports in Core/pipelines/oracle/tools).
- [ ] I verified no new dependencies were added; `pyproject.toml` and `uv.lock` remain untouched unless explicitly authorized by an ADR.
- [ ] I ran lint/format/type checks offline (`ruff check --no-cache`, `ruff format --no-cache --check`, `mypy --cache-dir=NUL`).
- [ ] I ran `python -B tools/meterproof/validate_overlay.py --target .`, `check_adr_scores.py --root .`, and `check_repo_hygiene.py --root .`.
- [ ] Gate paperwork, when applicable, keeps unsigned gates honest and does not claim `PASS` without explicit Owner signoff.

## Zero-custody security and PII hygiene

- [ ] This PR contains zero secrets and zero customer PII: no provider API keys, bearer tokens, `.env` files, raw billing exports, customer invoices, raw production prompts, or customer data.
- [ ] Fixtures and examples are `SYNTHETIC` only with fabricated identifiers and amounts.
- [ ] The zero-custody rule and `SECURITY.md` reporting process are respected. Support rubric triage: P0 security/correctness silent wrong verdict, P1 crash or exit `4` regression, P2 adapter/UX enhancement, out-of-scope Core/enterprise hosting.

## Honesty and claims check

- [ ] No fabricated users, customers, interviews, adoption, or money-saved claims; Lite remains `LITE_LOCAL_EXPORT_ONLY` with `core_streaming_replay_executed: false`.
- [ ] Limitations are explicit: macOS is `NOT_RUN`, remote CI is `NOT_RUN` before push, `U0.2` is `NOT_STARTED`, `L1.4` is `NOT_RUN`, PyPI publication is `NOT_PUBLISHED`, and proposed release tags are `NOT created`.
- [ ] Unknown outcomes (`INCOMPLETE`, `UNDETERMINED`, unlinked timeouts) are never described as verified or zero.

## License

- [ ] I agree my contribution is licensed under the repository's Apache-2.0 `LICENSE`.
