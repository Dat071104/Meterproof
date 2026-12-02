# WAVE-04 FIX2 — Amendment 02 (resolves the D6 STOP)

Advisor, 2026-12-02. Codex stopped correctly at the D6 precondition (`docs/gates/G2/WAVE-04_FIX2_D6_STOP_receipt.md`,
HEAD `8fa979b`). Phases 0–2 are committed (`dbb269a`, `d0113ca`, `144732a`, `7d8d096`); F7's DB trigger is in
revision 0004.

Evidence (advisor read at `8fa979b`):
- The production freezer sidecar already carries the frozen policy: `tools/meterproof/freeze_manifest.py:341-346`
  (`price_policy.{currency, unit_price_usd, rounding_mode, effective_from}`) and `correction_window_policy` (`:369`),
  both covered by `manifest_sha256`.
- dbt reads that sidecar through `var("source_manifest")` (`pipelines/dbt/macros/source_manifest_sidecar.sql`,
  `stg_source_manifest.sql`). `source_manifests` has no price/effective_from column, so the sidecar is the only frozen
  copy of the price.
- The hand-built P2.4 test sidecar (`tests/integration/test_dbt_seed_fixture.py:165-184`) lacks `price_policy` and
  `correction_window_policy`. It is a test input that drifted from the freezer, not a contract gap.

This amendment wins over the FIX2 order and Amendment 01 where they differ. Round budgets are unchanged (Phase 3 0/3,
Phase 4 0/2).

```text
@start-here Execute METERPROOF WAVE-04 FIX2 from Phase 3, with Amendments 01 and 02.

Read the fenced order in docs/ops/prompts/WAVE-04_FIX2_CODEX.md, then WAVE-04_FIX2_AMENDMENT-01.md, then this file.
Later amendments win where they differ. Read docs/gates/G2/WAVE-04_FIX2_D6_STOP_receipt.md for the resume point.

START STATE (replaces earlier START STATEs; anything else -> STOP)
- HEAD 8fa979b on p2/wave-04-p2.1-g2.
- Uncommitted: exactly this amendment file.
- No meterproof containers/volumes; Docker reachable (start Docker Desktop and wait up to 5 minutes if not).

D6' (replaces the STOP clause of D6; the 0004 trigger part is already done)
- The frozen values come from the sidecar `price_policy` object, the same shape the freezer writes
  (freeze_manifest.py:341-346). dbt never takes price or effective_from from the live row alone.
- stg_source_manifest exposes the sidecar's price_policy.unit_price_usd, price_policy.effective_from and
  correction_window_policy (plus currency/rounding_mode if needed). stg_price_policies adds a division guard (same
  pattern as policy_selection_guard): selected.unit_price_usd = frozen unit_price_usd::numeric AND
  selected.effective_from = frozen effective_from::timestamptz. Compare as numeric/timestamptz, not text. A missing
  key yields NULL and must fail the guard (fail-closed).
- tests/integration/test_dbt_seed_fixture.py (P2.4 test input, in scope): add to the manifest dict, before the digest
  is computed, `price_policy` = {"currency": "USD", "unit_price_usd": "0.050000000000",
  "rounding_mode": "ROUND_HALF_EVEN", "effective_from": "2026-11-01T00:00:00Z"} (matching the inserted
  price_policies row) and `correction_window_policy` = the canonical constant value. manifest_sha256 is recomputed by
  the existing code; the inserted source_manifests row keeps using that digest. Also apply Amendment 01's change to the
  row's correction_window_policy.
- dbt negative controls (each must fail on the named guard, shown by model name / error in the log, not by an
  unrelated failure): (a) sidecar unit_price_usd differs from the row; (b) sidecar effective_from differs; (c)
  sidecar without price_policy; (d) a non-canonical correction_window_policy in the sidecar or the row (D7').
  Build each variant with a self-consistent digest (parametrize the fixture), so only the guard can reject it.

D7' addition
- The dbt correction-policy guard checks BOTH the source_manifests row column and the sidecar value against the one
  dbt literal. Everything else in Amendment 01 D7' stands.

Fixture-alignment rule (prevents a third precondition STOP)
- If a Phase 3-5 precondition fails ONLY because a hand-built test fixture lacks a field the production freezer
  already emits, align the fixture to the freezer output, record it in the P2.4 receipt, and continue. STOP is still
  required if production code, a frozen contract (source_receipt.v1, replay_manifest.v1), revision 0002,
  independent_oracle/** or pipelines/sql_spike/** would need to change.

PHASE 3' (replaces the Phase 0 of this run)
[ ] Session start (OWNED), START STATE, ENVIRONMENT (as in the FIX2 order; uv may sync the locked set from PyPI).
[ ] Commit this amendment unchanged: "docs(advisor): FIX2 amendment 02 (D6')".
[ ] Run FIX2 Phases 3, 4 and 5 as written, with D6' and D7' in place. Test-first still applies: show each new dbt guard
    and unit test failing on the unfixed code before the fix. The D6 STOP receipt stays as history; the P2.4 receipt
    links to it.
[ ] Final report to D:\DATA_ENGINEER\METERPROOF\.meterproof\reports\WAVE-04_FIX2_EXECUTION_REPORT.md (overwrite; keep a
    short "earlier runs" section listing the two STOP receipts and Phase 1/2 SHAs).
```
