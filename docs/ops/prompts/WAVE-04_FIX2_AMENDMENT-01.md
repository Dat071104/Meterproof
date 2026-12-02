# WAVE-04 FIX2 — Amendment 01 (resolves the D7 STOP)

Advisor, 2026-12-02. Codex stopped correctly at the D7 precondition (`docs/gates/G2/WAVE-04_FIX2_STOP_receipt.md`,
HEAD `fbaf96a`): two correction-policy strings exist besides the freezer default.

Evidence (advisor `git grep` at `fbaf96a`):
- `tools/meterproof/freeze_manifest.py:123` default `first-observed-at-as-known-at-cut-v1` — the value every manifest
  frozen through the freezer (P2.4 E2E, both baselines, MP-004) carries.
- `tests/integration/test_dbt_seed_fixture.py:354` `first-observed-at-test-cut` — a hand-inserted `source_manifests` row
  in a P2.4 test; it feeds dbt directly.
- `tests/fixtures/contracts/schema_examples.json:84` `freeze at source cut` — a P0.2 schema self-check example.
  `replay_manifest.v1` types the field as any non-empty string (`replay_manifest.v1.schema.json:212-215`); this example
  is never frozen or fed to dbt.

This amendment wins over the FIX2 order where they differ. Everything else in `WAVE-04_FIX2_CODEX.md` is unchanged,
including all round budgets (no rounds were consumed).

```text
@start-here Execute METERPROOF WAVE-04 FIX2 with Amendment 01.

Read the fenced order in docs/ops/prompts/WAVE-04_FIX2_CODEX.md, then this amendment. The amendment wins where they
differ.

START STATE (replaces the FIX2 START STATE; anything else -> STOP)
- HEAD fbaf96a on p2/wave-04-p2.1-g2.
- Uncommitted: exactly your STOP records (docs/gates/G2/WAVE-04_FIX2_STOP_receipt.md, docs/ops/PROJECT_STATUS.md,
  ai-agent-workspace-pack/_agent_ops/IMPLEMENTATION_LOG.md, ai-agent-workspace-pack/_agent_ops/PROJECT_CONTEXT_CARD.md)
  and this amendment file.
- No meterproof containers/volumes; Docker reachable.

D7' (replaces D7)
- The single supported value is the freezer default "first-observed-at-as-known-at-cut-v1". Define it once as a
  constant in tools/meterproof/freeze_manifest.py; the freezer rejects any other value (ManifestError).
- dbt asserts the manifest's correction_window_policy equals the same literal (guard pattern as in D6). Keep the
  literal in one dbt place (a var in dbt_project.yml or one macro) and add a unit test that the Python constant and
  the dbt literal are identical, so they cannot drift.
- tests/integration/test_dbt_seed_fixture.py:354: change 'first-observed-at-test-cut' to the canonical value (it is a
  P2.4 test input, in scope). Add a dbt negative control that a manifest row carrying any other value fails the guard.
- tests/fixtures/contracts/schema_examples.json stays UNCHANGED: replay_manifest.v1 stays permissive (frozen contract);
  the engine restriction lives in the freezer and dbt. Record this split in the P2.4 receipt limitations.

PHASE 0 (replaces FIX2 Phase 0)
[ ] Session start (OWNED), START STATE, ENVIRONMENT.
[ ] Commit your STOP records: "docs(fix2): record D7 precondition STOP".
[ ] Commit this amendment unchanged: "docs(advisor): FIX2 amendment 01 (D7')".
[ ] Then run FIX2 Phases 1-5 as written, with D7' in place of D7. The STOP receipt stays as history; the P2.4 receipt
    links to it.
```
