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

## WAVE-06 FIX2: local CDC recovery retirement

The explicit fresh-recovery operation records the retired connector namespace, old source cut identity and descriptor SHA-256, new cut identity, and a unique recovery generation in a local SQLite ledger before deleting connector configuration/offsets or creating the replacement slot. The default ledger is `D:/DATA_ENGINEER/METERPROOF/.meterproof/wave06/cdc-cut-registry.sqlite3`; `METERPROOF_P4_CUT_REGISTRY` selects an isolated ledger for tests. All tools for one lab must use the same ledger. Keep it with the external evidence, outside the disposable Compose volumes, and preserve it across teardown and restore. Do not remove or replace it to bypass a retirement. If it is lost, restore the control evidence before resuming a recovered namespace.

Retirement identities and descriptor-generation bindings are immutable. Retirement is committed with SQLite synchronous FULL before recovery side effects. A failed recovery remains pending and refuses reuse; it does not silently reactivate the old cut. After successful initialization, `seal_recovery_descriptor` seals a new v1 descriptor and records its binding to the current recovery generation. Historical descriptor and completion files are retained unchanged. This is a P4 local control binding, not a change to source receipt, Java, or completion schemas.

`ensure_p4_database_setup`, the connector deploy guard, and `verify_descriptor` consult the same ledger. A recovered namespace requires an explicit registered `cut_binding` on setup/deploy; use `deploy_connector_config` for that operation. Old cut/descriptor reuse or a missing, pending, stale, or conflicting generation is refused with a typed error. Comparison maps the refusal to `CutBlocked` before the unchanged comparator is called. Namespaces with no recovery history retain the accepted legacy v1 behavior.

The raw scratch drill uses a diagnostic descriptor to exercise transport retirement, not to establish a business source manifest or SQL/Java agreement. The unit boundary test uses matching business candidate inputs and proves EQUAL before retirement, rejection afterward, and EQUAL for a newly sealed generation. Saved final-JAR business scenarios are independently re-evaluated through the updated preflight.
