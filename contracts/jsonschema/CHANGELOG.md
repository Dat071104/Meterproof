# JSON Schema Changelog — v1 pre-release drafts

The four v1 schemas remain pre-release drafts until P0.2 is approved. These changes are confined to the P0.2 work order; after approval, new contract changes require a new version file.

| Schema / contract | Change | Reason | Invariant | Negative fixture |
|---|---|---|---|---|
| `source_receipt.v1.schema.json` | Add source-kind/outcome conditional rules for APP, PROVIDER, and INVOICE; paired provider linkage; require billed provider cost/evidence; add invoice period/reference/amount and null provider fields. | Allow unlinked invoice/provider observations while preventing unsupported source/outcome combinations and incomplete billed/invoice receipts. | D2, D4 | N05–N11 and N16–N19 (N07/N08 were already rejected by the pre-change schema; N09/N10 and N16/N17 use legacy-shaped baseline instances). |
| `source_receipt.v1.schema.json` | Tighten `known_provider_cost_usd` to the 12+12 decimal string pattern; add `invoice_amount_usd` with the same pattern. | Preserve exact observed amounts within the declared numeric representation; reject over-scale values rather than round. | D5 / INV-05 | N12 and N20; N10 proves the old schema accepted an invoice with no invoice amount. |
| `verification_decision.v1.schema.json` | Require `origin`; require eligible publication to be VERIFIED and EQUAL; require VERIFIED decisions to be EQUAL with an explicit empty `unresolved_items`. | Encode source-origin and publication/decision implications that were previously unenforced. | D8 / INV-06 | N01–N04 (N01–N03 use legacy instances without the new origin property for old-schema controls). |
| `verification_decision.v1.schema.json` | For `business_verdict = VERIFIED`, require `policy_version` to be a non-empty string. | Missing policy means the calculation scope cannot be VERIFIED (DOMAIN_SPEC_v1.md §23; C6). | C6 | N34. |
| `published_read_report.v1.schema.json` | Make `business_verdict` const `VERIFIED`; apply D5 to every `*_usd` property. | Only a covered VERIFIED candidate may be published; published money must keep exact declared precision. | D5, D8 / INV-05, INV-06 | N13–N14. |
| `replay_manifest.v1.schema.json` | Keep the field set unchanged; require non-empty values for unformatted string fields and string-array items. | Reject empty source identities, references and exclusions without changing the frozen source-cut shape. | D2, D7, SOURCE_CUT_PROTOCOL §§8, 12 | Schema traversal control in `test_unformatted_strings_and_string_array_items_are_nonempty`. |

### WAVE-01 FIX1 — pre-release contract corrections

| Schema / contract | Change | Reason | Invariant | Negative fixture / control |
|---|---|---|---|---|
| `verification_decision.v1.schema.json` | Add the DEC-0008 two-axis rule: `DIFFERENT`, `NOT_COMPARABLE` and `ERROR` allow only `INCOMPLETE` or `UNDETERMINED`; retain the existing EQUAL requirements for `VERIFIED`. | Candidate disagreement or an incomparable cut cannot be reported as a business mismatch. | D8, SOURCE_CUT_PROTOCOL §9 | N21–N23; positive EQUAL+MISMATCH and DIFFERENT+UNDETERMINED decisions. |
| All four v1 schemas | Add `minLength: 1` to unformatted string and nullable-string schema nodes and to string-array items; leave every `required` list unchanged. | Prevent empty identities, references, scopes, coverage notes and array entries. | D2, INV-01, INV-04, INV-06 | N24–N28 and schema traversal control. |
| `source_receipt.v1.schema.json` | Restrict APP/PROVIDER field authority; APP provider generation is a correlation hint, not cost evidence; app cost/evidence fields are absent or null, invoice amount is absent; PROVIDER invoice amount is absent; NOT_BILLED cost is absent or null. | Prevent source-authority crossover while preserving the frozen D5 money pattern. | D2, D4, D5, INV-02, INV-05 | N29–N32. |
| `published_read_report.v1.schema.json` | Keep the frozen D5 pattern and add a nested two-fractional-digit constraint to `customer_charge_usd`. | Enforce the cent-rounded published customer charge representation. | D5, INV-05 | N33. |

D9 also updates only the Gate state line in `docs/contracts/DOMAIN_AND_EVIDENCE_CONTRACT.md` to include the validator's `HUMAN_CONDITIONAL_GO` state; this contract-line change is not a JSON Schema change and has no JSON negative fixture.

### WAVE-05 P3.2
Add sealed_manifest_bundle.v1 for the typed P2 sidecar/snapshot payload. The enclosing bundle.json lists sorted unique paths, sizes and SHA256 values; its digest excludes only bundle_digest. Existing v1 contracts unchanged. Hashes prove sealed-byte integrity, never provider completeness.

## WAVE-07A additive verifier diff
Added verifier_diff.v1.schema.json: separate comparison/business axes, explicit coverage, row and aggregate diagnostics. Existing v1 files unchanged.

### WAVE-10 L0.2 — additive Lite local audit report schema
Added `lite_audit_report.v1.schema.json` for the Lite local-export audit report contract: fixed `LITE_LOCAL_EXPORT_ONLY` guarantee tier, `core_streaming_replay_executed: false`, explicit origin/period/coverage/totals/findings, mandatory non-empty weakened-guarantees notice, and an `allOf`/`if`/`then` rule forbidding `VERIFIED_LOCAL_SCOPE` when `coverage.unlinked_timeouts_count > 0`. Existing frozen Core v1 schema files are unchanged. Negative controls live in `tests/contracts/test_lite_audit_report_schema.py` (Core replay true, unlinked-timeout verified overclaim, numeric float money, missing notice, unknown extra top-level property, missing source IDs, missing timezone or wrong period boundary).

### WAVE-10 FIX1 — `lite_audit_report.v1` pre-release corrections
Corrected `lite_audit_report.v1.schema.json` in place because it was never approved or released:
- `totals.known_provider_spend`, `totals.customer_charge`, and `totals.invoice_amount` are required nullable fixed-point USD strings (`null` = not established, never zero); `invoice_covered: true` requires non-null `invoice_amount` and `false` requires `null`; covered provider/app flags require their non-null totals.
- Added required `coverage.invoice_supplied`; `false` requires `invoice_covered: false` and at least one exclusion entry stating no invoice was supplied; a supplied but uncovered invoice cannot be `VERIFIED_LOCAL_SCOPE`.
- Added verdict conditions: `VERIFIED_LOCAL_SCOPE` requires `app_logs_covered: true`, `provider_records_covered: true`, timeout count `0`, and valid invoice handling; `MISMATCH` and `UNDETERMINED` require at least one finding; `INCOMPLETE` requires at least one exclusion entry.
- Negative and closest-accepted controls plus mutation checks live in `tests/contracts/test_lite_audit_report_schema.py`; fixtures include `valid_verified_without_invoice.json` and `valid_incomplete_partial_invoice.json`. Existing frozen Core v1 schema files remain unchanged.

### WAVE-10 FIX2 — `lite_audit_report.v1` complete semantics before LG0 freeze
Completed the pre-release Lite audit report contract in place before gate freeze (existing frozen Core v1 schemas remain unchanged):
- Money: Core D5 unsigned pattern `^(0|[1-9][0-9]{0,11})(\.[0-9]{1,12})?$`; required `totals.currency = USD`; canonical 2-decimal `customer_charge` and 12-decimal other report amounts; negative/credit input unsupported and exit `4`.
- Billing/audit: required `policy_version`, `generator_version`, and `totals.billable_units`; billable units are distinct in-period logical requests with an `APP_OBSERVED_SUCCESS`, customer charge is one final rounding to cents; `totals.unattributed_provider_spend` added and paired with known provider spend; audit-period/population/linkage/duplicate/not-billed semantics defined in `L0_2`.
- Coverage/verdict: coverage-gap condition forces `INCOMPLETE`; `MISMATCH` is only invoice difference under full coverage and zero timeouts; timeout forces non-final verdict plus `unlinked_timeout`; exact precedence `exit 4 > INCOMPLETE > UNDETERMINED > MISMATCH > VERIFIED_LOCAL_SCOPE`.
- Findings: required `severity` and `suggestion`; enumerated categories with fixed `ERROR`/`WARNING`/`INFO` pairing; `VERIFIED_LOCAL_SCOPE` allows only `INFO`, `UNDETERMINED` requires non-`coverage_gap` warning, `INCOMPLETE` requires `coverage_gap` plus exclusion.
- Provenance: required `generator_version` and `inputs` with exact roles `app_logs`, `provider_records`, `policy` and conditional `invoice`, lowercase SHA-256, accepted/excluded counts, no paths/timestamps.
- Non-blank free-text/ID strings; fixtures rewritten plus worked-example fixtures; rule and conditional-mutation controls in `tests/contracts/test_lite_audit_report_{schema,rules,mutations}.py`.

### WAVE-10 FIX3 — close remaining Lite contract ambiguities before LG0 freeze
Closed review F1–F10 in place before any freeze (existing frozen Core v1 schemas unchanged):
- Linkage (G1/G5): resolve provider links against every valid app row before period filtering (attempt ID and generation hint); records linked to an out-of-period attempt are excluded/counted/disclosed with no finding or spend; cross-mechanism claims (app hint vs explicit attempt ID) yield no link with `conflicting_link` plus `unattributed_provider_spend`; `source_ids` follow G7.
- Identity/generation (G3/G4): `app_logs.v1` deduplicates on `source_event_id` comparing content without `source_receipt_id` (one `source_receipt_id` with two `source_event_id` values exits `4`); `provider_records.v1` on `source_receipt_id` then same-generation merge (differing outcome/cost exits `4`, equal merges once with `duplicate_ignored`, two different non-null attempt IDs yield `conflicting_link`); `invoice_export.v1` on `(invoice_id, invoice_line_id)`. Identical duplicates count once with `duplicate_ignored` and count in `rows_excluded`.
- Pipeline/rounding/wording (G2/G6/G10): numbered pipeline orders normalization before coalescing (statusless failure then success is success with `outcome_normalized` INFO); `policy.v1.rounding` accepts only `ROUND_HALF_EVEN`; empty CSV cell means absent for optional fields; `observed_at` requires RFC 3339 offset; `--partial invoice` without `--invoice` exits `4`.
- Schema guards (G8): added three conditional rules — `invoice-difference-requires-covered-invoice`, `invoice-difference-requires-customer-charge`, `unlinked-timeout-finding-requires-timeout-count` — with rejected plus closest-accepted controls and mutation entries (`25/25` conditional rules covered).
- Worked examples/fixtures (G9/G1/G4/G5/G6): corrected attempt IDs and `source_ids` in all existing fixtures; added `valid_out_of_period_link_excluded.json`, `valid_same_generation_duplicate.json`, `valid_cross_mechanism_conflict.json`, `valid_statusless_failure_then_success.json` (11 valid fixtures total).

### WAVE-12 A0.3 — additive atlas_answer.v1 schema

Added `atlas_answer.v1.schema.json` for Atlas evidence-grounded answers: fixed `schema_version = "atlas_answer.v1"`, read-only citation-bound claims, `additionalProperties: false` on every object, non-blank strings, four read-only claim source tools only, OpenRouter `:free` free-tier model consts and `usage.usd_cost = "0.00"`, five disclosure consts, ANSWERED/ABSTAINED/REFUSED abstention guards, `APPROVED_INCIDENT` non-billing label + `published_eligible = false`, and `PUBLISHED_REPORT` non-empty `report_version_id` + 64-hex `source_manifest_sha256`. Existing frozen Core v1 and Lite v1 schemas are unchanged. Negative controls, closest-accepted controls, policy checks, and the conditional/const mutation suite live in `tests/contracts/test_atlas_answer_{schema,rules,mutations}.py` and `tests/fixtures/contracts/atlas_answer/`.

### WAVE-12 FIX1 — `atlas_answer.v1` pre-release hardening (closes review M1–M5, m1/m5/m6)

Hardened the unapproved draft in place (existing frozen Core v1 and Lite v1 schemas unchanged; code commit `6af77567c6795f30b3d0176ba8f1058884293a26` (+ style normalization `d5a87e7`)):

- Added top-level required `usage` (so every answer carries `usage.usd_cost = "0.00"`) and required `claims[].source_tool`; added conditional rule `numeric-and-verdict-claims-require-deterministic-tool` requiring `computed_by: "DETERMINISTIC_TOOL"` for `METRIC_VALUE` and `VERDICT_STATEMENT` claims.
- Tightened `model.model_id` to `^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+:free$` and added sibling `not` newline guards rejecting `\r`/`\n` in `model_id`, SHA-256 fields (`sha256_hex` / `nullable_sha256_hex` / `cache_key`), `claim_id`, and `citation_id`. The schema `:free` regex is necessary-not-sufficient; runtime enforcement must additionally check the pinned A0.4 allowlist (documented in `docs/atlas/A0_3_AI_CLAIM_POLICY.md`).
- Added `uniqueItems: true` to `claims[].citation_ids`; broadened `PUBLISHED_REPORT` citation guards to `PUBLISHED_REPORT`/`COVERAGE_SUMMARY`/`EVIDENCE_CAPSULE` requiring non-null `report_version_id` and 64-hex `source_manifest_sha256` (leaving `COVERAGE_AND_LIMITS` nullable); added `unknown-reason-requires-null-metric-value` so a string `unknown_reason` requires `metric_value: null` (unknown never zero).
- Mutation suite now isolates 27/27 rules (10 conditional-rule removals + 17 const/pattern/required relaxations) with negative and closest-accepted controls; 4 valid fixtures validate; targeted schema/rules/mutations/boundary suites `99 passed`; full contract/unit/Lite suites `166 / 753 (1 warning) / 193 passed`.

### WAVE-13 Phase 0 — additive Atlas v1 artifact schemas

Added two additive Draft 2020-12 schemas; existing frozen Core v1, Lite v1, and `atlas_answer.v1` schemas are unchanged:

- `atlas_report_metrics.v1.schema.json` (`https://meterproof.local/contracts/jsonschema/atlas_report_metrics.v1.schema.json`): requires 7-field `binding_key`, `pointer_status` enum (`CURRENT`, `NOT_CURRENT_VERSION`, `UNKNOWN_POINTER_STATUS`), `stale_warning` (must be `true` for non-current pointers), `published_eligible: true`, `evidence_state` (verbatim companion enum for the A0.2 `report.coverage_passed + evidence_state` row), and exactly the 18 canonical `report.*` metric keys. Every metric object enforces `value/state/unit/unknown_reason`; `UNKNOWN` requires `value: null` + 8-value `unknown_reason`, `KNOWN` requires non-null value + `unknown_reason: null`, unit-specific value typing (`USD`/`RATIO` decimal strings, `COUNT` non-negative integers, `BOOL` booleans, `ENUM` non-blank strings), and the eight `NOT_PROJECTED_IN_V1` keys are locked in v1 to `UNKNOWN` / `SOURCE_NOT_PROJECTED_IN_V1`.
- `atlas_evidence_capsule.v1.schema.json` (`https://meterproof.local/contracts/jsonschema/atlas_evidence_capsule.v1.schema.json`): requires `schema_version = "atlas_evidence_capsule.v1"`, 7-field `binding_key`, `pointer_status`, `evidence_state`, `coverage_passed`, `redaction_note = "SANITIZED_ALLOWLIST_ONLY_NO_RAW_PAYLOAD"`, typed lineage `nodes` (`KPI`, `REPORT_VERSION`, `COVERAGE_CUT`, `SOURCE_REF`, `POINTER_LINEAGE`), directed typed `edges`, and allowlisted `source_refs` fields only (`source_ref`, `source_kind`, `source_manifest_sha256`, `scope`, `observed_at`). `additionalProperties: false` everywhere and allowlist-only `source_refs` explicitly forbid raw payloads, prompts, completions, keys, and invoice lines.
- Negative/mutation tests: `tests/contracts/test_atlas_v1_artifacts.py` (15 tests; every object schema node forbids extra properties; 12/12 titled conditional rules killed by single-rule-isolated in-memory mutations); valid fixtures in `tests/fixtures/contracts/atlas_v1/` (`valid_report_metrics_complete.json`, `valid_report_metrics_invoice_absent.json`, `valid_report_metrics_stale.json`, `valid_evidence_capsule.json`).

### WAVE-13 FIX1 — pre-release hardening of `atlas_report_metrics.v1` and `atlas_evidence_capsule.v1` (closes review M3 and m8)

Hardened both unapproved draft schemas in place (existing frozen Core v1, Lite v1, and `atlas_answer.v1` schemas are unchanged):

- Replaced `patternProperties` on `metrics` with explicit literal `properties` for all 18 canonical `report.*` keys (`required` all 18, `additionalProperties: false`) so trailing-newline shadow duplicate keys are rejected.
- Added sibling newline/control guards (`not` patterns for `[\r\n]` and `\x00`–`\x1f`/`\x7f`) to every string, decimal, ID, and hash definition across both schemas; ASCII control characters are rejected in `bounded_id`, `non_blank_string`, `source_ref`, and `nullable_bounded_id`.
- Enforced unsigned exact-scale decimals on `report.known_provider_spend_usd` (12 dp), `report.customer_charge_usd` (2 dp), and `report.invoice_amount_usd` (12 dp); `report.spend_vs_invoice_discrepancy_usd` remains signed with 12 dp; negative zero is forbidden.
- Added conditional semantic rules: `VERIFIED` requires `coverage_passed: true`, `comparison_status: "EQUAL"`, and `evidence_state: "COMPLETE"`; `UNKNOWN` invoice requires `UNKNOWN` discrepancy; non-`COMPLETE` evidence requires `published_eligible: false`; `COMPLETE` evidence requires `published_eligible: true`.
- Evidence capsule: `nullable_bounded_id` bounded to 128 chars with control/newline guards; added bounded 256-char `source_ref_string` for node/source-ref fields; `uniqueItems: true` on `nodes` and `edges`; KPI/REPORT_VERSION/COVERAGE_CUT/SOURCE_REF/POINTER_LINEAGE nodes reject extraneous fields of other node types; top-level `coverage_passed` aligned to strict boolean; added optional top-level `previous_report_version_id` lineage binding.
- Mutation helper removes an empty `allOf` key so every single-rule-relaxed mutant remains a valid Draft 2020-12 schema (`check_schema` verified per mutant); additional explicit positive/negative controls cover all new rules and scales.
