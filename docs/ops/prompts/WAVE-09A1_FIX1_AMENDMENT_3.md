# WAVE-09A1 FIX1 Amendment 3 — adjudication of the T06/T07 batch-population conflict (E2 STOP)

Advisor, 2026-12-09. Binding addition to WAVE-09A1_FIX1_AMENDMENT_2.md (Rev 2); everything there, in FIX1,
Amendment 1 and WAVE-09_P7.md (Rev 2, H1–H19) still applies unless replaced here.

Context: Luna max stopped at E2 (execution report, Checkpoint 2.5, RISK-0030). Seven T06/T07 cases were recorded
ROUTE_INFEASIBLE because each declares a 13-key `batch_population_keys` union while frozen `prepare_manual` produces
either the 12-row `.05` population or the 1-row `.025` population, and one manifest/decision binds one policy/candidate.

## Adjudication (advisor)

The conflict is an internal inconsistency of one derived field in the unlocked `labels.v2.json`, not a case contract
that requires redefinition. Evidence (labels.v2.json at eb995f2; `<EVIDENCE_ROOT>/wave09/09a/fix1-continuation-2/e2/
capability-audit/population-audit.txt`):

| Field (per T06/T07 case) | Value | Agrees with frozen prepare_manual? |
|---|---|---|
| `sealed_population` | `p5_manual_reference population=0.05` (6 cases) or `=0.025` (t06-sql-round-half-up) | yes |
| `candidate_scope` / `scored_population_keys` | the population's case ids (e.g. `half-even` for the .025 case) | yes |
| `gold_rows` | 12 rows (.05 cases) / 1 row (.025 case) | yes |
| `batch_population_keys` | 13-key union of both populations | **no** |

The sealed input, scored keys, hand-derived gold, class, intervention, mutant identity and expected outcome all
describe one single-population execution per case. Only `batch_population_keys` disagrees. Correcting that field to the
case's own sealed population changes no scientific content of the case, no gold value and no class, and uses no
evaluated output (no T06/T07 P7.2 output exists). It is therefore a pre-lock label correction disclosed in
DEVIATIONS.md, not a case redefinition and not cohort narrowing. The 30-case cohort is unchanged.

```text
G1 Label correction (failing-first).
   - Add a validator + unit control over ALL cases in labels.v2.json: batch_population_keys must equal exactly the key
     set of the case's sealed_population (derived from the frozen population definition, e.g. prepare_manual's
     unit_price filter for p5_manual_reference, citing its file:line), must contain scored_population_keys, and every
     gold row key must be in scored_population_keys. It must FAIL on the current file (expect exactly the seven
     T06/T07 locations: lines 3815, 3958, 4359, 4820, 5206, 5597, 6118) and report any other case it finds.
   - Correct only batch_population_keys of the failing cases to their sealed population key set. Do not touch gold,
     scored keys, class, facets, intervention, mutant or patch identities. If the validator flags any case whose fix
     would require changing anything other than batch_population_keys, STOP (that would be a real redefinition).
   - Record the correction in DEVIATIONS.md (L9) as finding E2-POP-1 with the before/after key counts and the
     validator log; retain the E2 audit evidence unchanged. Close RISK-0030 only after the validator passes.
   - Commit: "fix(p7.2): align T06/T07 batch population keys with sealed populations" (explicit paths; the label file
     is data, repo-map refresh only if code changed).

G2 Resume Amendment 2 at E2 (same single integrated cycle; counters unchanged: E4 0/7 invocations, 0/14 cases;
   M7 live re-check still pending at r7a). Continue the capability table: re-assess the seven T06/T07 rows with the
   corrected keys, update eb995f2's table in a new commit, then implement the route compositions, E3, E4, E5 (L9),
   F9 and E6 exactly as written in Amendment 2. Every other Amendment 2 STOP condition still applies; a genuine
   frozen-change requirement is still a STOP.
```

Report: continue the "FIX1 continuation 2 (Luna max)" section (new checkpoints 2.6+); keep earlier checkpoints. End
with "Stage: WAVE-09A1 FIX1 LOCK_REVIEW_REQUESTED" then "Result: READY_FOR_REVIEW"; any STOP -> "Result: STOPPED".
