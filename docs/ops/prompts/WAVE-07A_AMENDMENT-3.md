# WAVE-07A Amendment 3: P2 E2E regression fix direction

Status: ADVISOR DECISION (2026-12-04), answering the executor STOP recorded in
`4e38897` / `05aa987`. The owner may override it. The order's FROZEN list,
ALLOWED WRITES, limits and STOP IF rules all still apply. Behavior corrections
remain D5/D6 corrections: failing-first, against the written semantics.

## Findings accepted

| Id | Defect | Classification |
|---|---|---|
| A | `fct_provider_spend.sql:8` (`642244c`) treats any in-cut APP receipt as provider scope. An APP-only case with no declared provider scope (F3) then emits `known_provider_spend_usd = 0`. | Business regression. DOMAIN_SPEC_v1:71 forbids presenting missing provider evidence as a known zero. The oracle rule is correct: provider scope is in scope only when it is declared or an in-cut PROVIDER receipt exists. |
| B | With a pinned cut, the oracle's `select_history()` filters history to `cut.receipt_ids` before the `first_observed_at > as_known_at` exclusion check. The late-knowledge exclusion item is lost, while dbt (`int_candidate_source_exclusions.sql`) still emits it. | Oracle defect on the P5 (pinned) path. P5_SEMANTICS_NOTE:62 requires the exclusion item. |
| C | The P2 E2E calls the oracle without a pinned cut. It therefore gets the oracle's legacy P1.3 presentation (`attempt <id>: ... no provider_generation_id; cost is not inferred`; `counted_invoice_source_event_ids` absent when the invoice is out of scope). dbt is always manifest-bound and emits the pinned presentation. | Test-path defect, not a business-value difference. The business values are identical; only the presentation differs. |

## Decisions

**D-A3.1 (fix A in dbt).**
- Fix `provider_scope.is_in_scope` failing-first. The new rule: the manifest
  declares `external_provider_scope` for the run, or the case has an in-cut
  PROVIDER receipt. This is the oracle's rule (`provider_scope` declared, or
  PROVIDER evidence present).
- An APP receipt alone never creates provider scope. This includes
  `APP_OBSERVED_SUCCESS` and `UNKNOWN_PROVIDER_OUTCOME`.
- If dbt cannot see the declared scope without a FROZEN contract or migration
  change, STOP.
- Add a SQL negative control: an APP-only case with no declared scope must
  emit no provider-spend facts. Record the failing-before and passing-after
  logs.

**D-A3.2 (fix B in the oracle).**
- On the pinned path, emit the P5_SEMANTICS_NOTE:62 exclusion item for every
  receipt present in the sealed history whose `first_observed_at` is after the
  cut.
- Such a receipt must still not count toward any total.
- Do not change the Amendment-2 inclusion rule
  (`first_observed_at <= as_known_at < admitted_at` is included).
- Use a failing-first unit test on the F3 late line with a pinned cut.

**D-A3.3 (fix C in the test, not in business code).**
- Change `tests/e2e/test_p2_vertical_slice.py` so the oracle runs with the same
  pinned cut that `freeze_manifest` produces. dbt is always cut-bound, so this
  compares like with like.
- Keep asserting business values exactly from the FROZEN
  `expected_P1.3_*.json` files. Do not edit those files or
  `P1.3_MANIFEST.sha256`.
- Presentation differences may be bridged only by one explicit mapping table in
  the test. That table may hold only:
  - the legacy timeout wording mapped to the P5_SEMANTICS_NOTE:59-60 wording;
  - an absent `counted_invoice_source_event_ids` mapped to `[]`.
- The table must cite P5_SEMANTICS_NOTE and assert that no other field
  changes.
- No business code may produce two presentations of the same fact on the same
  path.

**D-A3.4 (records).**
- Add a short "Presentation profiles" note to P5_SEMANTICS_NOTE. The note must
  say:
  - The unpinned legacy branch of the oracle survives only for offline
    P1-fixture replay (`test_oracle_replay.py`).
  - The pinned profile is canonical for P4+.
  - Business values are identical across the two profiles.
- Record this as a RISK, to be unified in a later wave by owner decision.
- Also record as a RISK that Java emits provider-spend facts unconditionally.
  That is correct only when provider scope is declared. List every accepted
  Flink population (manual fixture, T-suite, P4) and show it declares provider
  scope. If any population does not, STOP.

**D-A3.5 (re-verification, serial, latest healthy JAR `6e40ee93…`, Java unchanged).**
Rerun, in order:
1. Offline contracts/unit tests.
2. The new negative controls.
3. Full integration (P2/P3/P4).
4. The P2 E2E.
5. The 13-case manual three-way parity on fresh namespaces.
6. The latest-JAR suite (T04 in both orders, both terminal boundaries, T03,
   T10 three times, T01), because its SQL side changed.
7. The four SQL mutants and the four Python meta-mutants. Rebind the patches to
   the new target bytes; an INVALID run is never a kill.
8. Restore the healthy baseline.

Update P5.2_receipt, p52 metrics and the report with the new SHAs and logs. Do
not delete the old evidence; mark it superseded.

**D-A3.6 (strict hygiene).** You may delete the gitignored, regenerable local
artifacts `pipelines/dbt/logs/` and the checkout-root `.venv/`. The project
environment is `.meterproof/uv-env`. First confirm that no running process uses
`.venv/`. Then rerun strict hygiene.

## Commits and close

- Commit each fix separately with explicit paths:
  - `fix(p5.2): dbt provider scope requires declared scope or provider evidence`
  - `fix(p5.2): oracle reports post-cut exclusions on the pinned path`
  - `test(p2): run e2e oracle on the pinned cut with presentation mapping`
- Commit this amendment with the first fix.
- Then finish Phase 4 per the order: records, project-only teardown,
  `docs(p5): WAVE-07A evidence`, `Result: READY_FOR_REVIEW`.
- Each defect gets two evidence-based attempts. After that, STOP with a
  RESUME_POINT.

## D-A3.7: provider-scope rule settled (answers the STOP in `c4ae5b5`; supersedes the rule text in D-A3.1 and the Java RISK in D-A3.4)

The executor showed that FROZEN `freeze_manifest.py` always emits the 6-key
`external_provider_scope` object. The mere presence of that object therefore
cannot mean "declared". The rule below uses only that frozen output, so
`freeze_manifest.py` stays frozen.

**Rule (identical in dbt, the oracle and Java).** A case's provider-spend facts
are `known_provider_spend_usd`, `unattributed_known_spend_usd` and
`provider_generation_ids_counted`. Emit them exactly when either condition
holds:
- (i) the run's `external_provider_scope` has at least one non-empty list;
- (ii) the case has an in-cut PROVIDER receipt.

Otherwise omit all three keys. Never emit `0` or `[]` for them.

Why: with no provider coverage and no provider evidence, spend is unknown, not
zero (DOMAIN_SPEC_v1:71). This matches the frozen P1.3 F3 expected facts.

**Consequences, all authorized as failing-first D5 corrections:**
- **dbt** `fct_provider_spend.sql`: use the rule above.
- **Oracle:** decide provider scope by "any non-empty list in `provider_scope`
  OR PROVIDER evidence", not by key presence. `p5_verify.py` passes the whole
  manifest object, so key presence is meaningless there. Keep the P1 fixtures'
  results unchanged. F1-S and F2-S carry non-empty scope; F3 has none.
- **Java** `CandidateEvaluator.finish()`:
  - Omit the three keys when the rule is false.
  - Add a Java unit test with an APP-only, empty-scope case. Record its
    failing-before result.
  - Build the new JAR with Docker Maven only.
  - Record the new JAR hash. It becomes the healthy P5 JAR and supersedes
    `6e40ee93…`.
  - Every accepted Flink population, P4 and wave06 included, has non-empty
    scope (your `check_scopes.py` audit). Their outputs must stay byte-identical.
    Prove this on at least the Phase 3 latest-JAR suite. Otherwise STOP.
- **Manual reference** (`tests/fault/p5_manual_reference.json` +
  `P5_MANUAL_DERIVATION.md`): correct the half-even `0.025` case so its three
  provider-spend keys are absent. Record the derivation change with this rule
  and the DOMAIN_SPEC_v1:71 citation. Keep the old answer in git history.
- **D-A3.4 Java RISK:** no longer needed. Record instead that the rule is
  shared across all three implementations.

**D-A3.5 re-verification:**
- It now runs on the new JAR.
- Add the three Java mutants, rebound to the new source bytes.
- The latest-JAR suite and manual parity (both runs) must be rerun on the new
  JAR.

**Commits.** Keep one commit per implementation:
- `fix(p5.2): dbt ...`
- `fix(p5.2): oracle ...`
- `fix(p5.2): Java provider-spend facts only under provider scope`
- `fix(p5.2): manual reference half-even provider scope`

The rest of Amendment 3 is unchanged. Two evidence-based attempts per defect,
then STOP.

## D-A3.8 — exact key shape (answers the STOP after D-A3.7; option 1)
When the D-A3.7 rule is false, the provider-spend facts take this exact shape:
- `known_provider_spend_usd` is PRESENT with JSON `null`.
- `unattributed_known_spend_usd` and `provider_generation_ids_counted` are ABSENT.

This is the shape in the frozen `expected_P1.3_F3.json` and in `mart_candidate.sql:42`. It applies in the oracle (pinned and unpinned), dbt and Java, and in the corrected half-even manual answer. No extra E2E mapping row and no P1 fixture change are needed. "Omit all three keys" in D-A3.7 is corrected to this shape. Everything else in D-A3.7 still applies.
