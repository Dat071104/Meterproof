# ADR-008 — Apicurio Registry schema governance and env-gated DLQ isolation

## Status

Proposed (local lab).

## Context

METERPROOF streaming topics currently carry plain JSON (`JsonConverter schemas.enable=false`,
`RawDeserializer` to `String`). Schema evolution is needed for the outbox/envelope contract without
changing the sealed replay path, the wire format, or existing Compose profiles. A bad record today
is written to the database DLQ by `CandidateOperator` and rethrown, which can restart the job; the
streaming lab needs an upstream guard that isolates schema violations while leaving normal records
and the default sealed path unchanged.

## Decision

1. Add Apicurio Registry 3.4.1 as an optional `schema-registry` Compose profile service
   (`apicurio/apicurio-registry:3.4.1@sha256:b60915d376d026340cb677286017e4f1df9351a3e4f95acbe63e0d43ab7dd962`,
   Apache-2.0, `mem_limit: 768m`, loopback port `8086`). Use KafkaSQL storage against the existing
   Kafka service with journal topic `meterproof_apicurio_journal`; do not add a database dependency
   or an init container.
2. Keep schema governance deploy-time only: register repository JSON Schemas in group `meterproof`,
   configure `COMPATIBILITY=BACKWARD` and `VALIDITY=FULL`, support dry-run validation before
   version registration, and parse `RuleViolationException` causes into structured evidence.
   Provide a stdlib HTTP client at `tools/meterproof/schema_registry.py`.
3. Add `SchemaGuardOperator` upstream of `CandidateOperator` in the Flink job only when
   `METERPROOF_FLINK_MODE=streaming-dlq`. Route the declared validation failure set to a `dlq` side
   output serialized as canonical `meterproof.dlq.v1` JSON and written with a `KafkaSink` using
   `DeliveryGuarantee.AT_LEAST_ONCE` to `meterproof.dlq.schema_violations`; propagate all other
   failures fail-closed. Leave the sealed replay branch unchanged.
4. Pin the Flink `flink-connector-base:2.2.1` dependency as `provided` so the `KafkaSink` typed API
   compiles; the class is already part of the pinned Flink runtime distribution.

## Consequences

- Existing Compose profiles (`db`, `cdc`, `stream`, `full`, `obs`) are unchanged in service
  composition. Kafka is also selectable by the `schema-registry` profile so the registry profile
  can resolve its `depends_on` Kafka health dependency.
- The registry is not in the per-record data path; Flink continues to validate against its
  embedded frozen schema. A payload schema change remains a versioned contract/job release.
- Apicurio 3.4.1's `BACKWARD` check accepts an optional nullable property addition on the closed
  `source_receipt.v1` schema, but rejects a named optional property addition on an
  `additionalProperties: true` envelope object as a properties narrowing. This is documented as an
  observed compatibility-checker limit; open envelopes remain runtime-extensible.
- The streaming-dlq lab mode is at-least-once and is not sealed-replay evidence; duplicate DLQ
  records can occur after restore from checkpoint.

## Reopen conditions

Reopen if a per-record schema lookup is required, if the registry must run with authentication or
outside loopback, if Avro/binary schema encoding is adopted, or if a compatibility policy other
than `BACKWARD` is needed for open transport envelopes.
