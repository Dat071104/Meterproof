# P4 stream addendum

Authority: DOMAIN_SPEC_v1.md, DOMAIN_AND_EVIDENCE_CONTRACT.md and DEC-0021
(in ai-agent-workspace-pack/_agent_ops/DECISION_LOG.md). This restates existing
semantics; it does not amend the frozen v1 contracts.

- PROVIDER: latest admitted revision ordered by first_observed_at, then DB-allocated revision_number.
- APP anchor: earliest admitted APP receipt ordered by occurred_at, first_observed_at, source_receipt_id.
- Select the revision BEFORE period attribution/filtering; linked PROVIDER period attribution follows the admitted APP anchor; half-open [start,end) on money; ordinary period filtering is not an incompleteness exclusion.
- Unresolved obligations are cut-scoped and fail closed; timeouts/unlinked provider evidence stay UNDETERMINED items, never zero cost; whole-import invoice coverage per the P3 coverage rules.

Java receives receipt bodies through real Kafka and may receive, from the same
sealed snapshot via a packaging-only, hash-bound sidecar: raw provider bindings
(provider_id, provider_account_ref), admission/revision facts, invoice
import/coverage facts, price-policy values and case membership. Missing required
metadata BLOCKS; no live DB lookup, no inferred binding. Java independently
selects revisions, links anchors, computes amounts and unresolved items. It must
not consume SQL-selected anchor_receipt_ids, selected winners, SQL facts or
oracle answers. dbt, sql_spike, oracle and core/replay/temporal.py are excluded
as Java algorithm sources.

## ADR-005 source-qualified inbox clarification

P4 uses (execution_id, tenant_id, source_kind, source_event_id) for inbox identity.
Fresh independent replays receive fresh execution_id values; recovery retains
its execution_id. This preserves the outbox source-qualified primary key and
prevents cross-source event-id collisions. At-least-once delivery with
idempotent effects is the intended boundary; transport coordinates remain audit
metadata outside source_receipt.v1. The stream produces candidates only.
