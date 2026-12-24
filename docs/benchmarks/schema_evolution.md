# Schema Registry Governance and Schema-Evolution DLQ Isolation

## Summary

This report documents one local Docker run of deploy-time schema governance with Apache-2.0
Apicurio Registry 3.4.1 and live schema-failure isolation through Debezium, Kafka, and a
`streaming-dlq` Flink `CandidateJob`. All records are `SYNTHETIC`; no production, pilot, customer,
or provider data was used.

The observed run proved four things on the live stack:

1. Apicurio Registry 3.4.1 (KafkaSQL storage) registered `source_receipt.v1` and
   `cdc_transport_envelope.v1` in group `meterproof`, with `COMPATIBILITY=BACKWARD` and
   `VALIDITY=FULL` read back from the registry.
2. Adding optional nullable `bench_trace_id` to the closed `source_receipt.v1` schema passed a
   dry-run (`HTTP 200`) and registered as version `2`. Adding a required
   `bench_required_break` property as version `3` was rejected (`HTTP 400`,
   `RuleViolationException`, rule type `COMPATIBILITY`, cause `/required/10`) by both dry-run and
   real registration, and the artifact stayed at versions `["1", "2"]` with latest `2`.
3. Adding an optional nullable `source_identity.bench_note` property to the open
   (`additionalProperties: true`) transport envelope was rejected by the same `BACKWARD` rule with
   cause `/properties/source_identity/properties` ("The 'properties' constraints were narrowed to
   accept fewer objects."). The envelope artifact stayed at version `1`. This differs from the
   design assumption that a named optional property on an open object would pass; the measured
   response is recorded below and in `docs/benchmarks/assets/t13_schema_evolution_results.json`.
4. In the live `streaming-dlq` Flink job, healthy H1 was admitted; after
   `ALTER TABLE meterproof.outbox_events ADD COLUMN bench_note text`, healthy H2 was admitted by
   the same Flink job ID with `numRestarts=0`; a hash-valid but schema-breaking B1 payload was
   absent from `stream_inbox` and appeared in `meterproof.dlq.schema_violations` with reason code
   `INVALID_RECEIPT`; healthy H3 was then admitted while the job remained `RUNNING` and completed
   28 checkpoints.

Raw observed responses and live state are in
`docs/benchmarks/assets/t13_schema_evolution_results.json`.

## Architecture Decision

- **Registry role:** Apicurio Registry is a deploy-time governance service, not a per-record
  runtime dependency in the Flink path. Kafka messages remain plain JSON
  (`JsonConverter schemas.enable=false`, `RawDeserializer` to `String`), so the frozen wire format
  and existing sealed-replay path are unchanged.
- **Storage:** KafkaSQL (`APICURIO_STORAGE_KIND=kafkasql`) stores registry state in Kafka topics so
  the registry survives restarts without adding a database dependency. The pinned Compose service
  sets `APICURIO_KAFKASQL_BOOTSTRAP_SERVERS=kafka:9092` and
  `APICURIO_KAFKASQL_TOPIC=meterproof_apicurio_journal`; on a clean stack Apicurio created the
  journal, snapshots, and events topics with `cleanup.policy=delete`, `retention.ms=-1`, and
  `retention.bytes=-1`, which passed its startup verification. The T13 harness also pre-creates the
  journal, snapshots, events, and DLQ topics idempotently.
- **Compose isolation:** `apicurio` exists only under `profiles: [schema-registry]`, binds
  `127.0.0.1:8086` to container `8080`, has `mem_limit: 768m` and `cpus: 1.0`, and depends on the
  healthy Kafka service. Kafka is selectable by the `schema-registry` profile so the profile can
  be configured and started independently. No database or init service is added for the registry.
- **Image pin:** `apicurio/apicurio-registry:3.4.1@sha256:b60915d376d026340cb677286017e4f1df9351a3e4f95acbe63e0d43ab7dd962`,
  Apache-2.0, `1,156,818,256` bytes locally; `/apis/registry/v3/system/info` returned
  `version=3.4.1`.
- **Flink isolation:** `SchemaGuardOperator` runs upstream of `CandidateOperator` only when
  `METERPROOF_FLINK_MODE=streaming-dlq`. Schema failures in the declared reason set are written as
  canonical `meterproof.dlq.v1` JSON to the `dlq` side output and then to Kafka topic
  `meterproof.dlq.schema_violations` through `KafkaSink` with `DeliveryGuarantee.AT_LEAST_ONCE`
  (Kafka key `tenant_id|source_kind|source_event_id`). Unlisted validation failures propagate and
  fail the job closed. The default sealed replay branch is unchanged.
- **Dependency note:** Compiling the Flink `KafkaSink`/`DeliveryGuarantee` typed API requires the
  Flink 2.2.1 `flink-connector-base` provided dependency; the class is already present in the
  pinned Flink runtime distribution. No new runtime image or connector jar was added to the
  shaded application jar.

## Observed Registry Governance

Endpoints used under `http://127.0.0.1:8086/apis/registry/v3`:

- `GET /groups/meterproof`, `POST /groups`
- `POST /groups/meterproof/artifacts`
- `POST /groups/meterproof/artifacts/{id}/rules`, `GET .../rules/{ruleType}`
- `POST /groups/meterproof/artifacts/{id}/versions?dryRun=true` and `POST .../versions`
- `GET /groups/meterproof/artifacts/{id}/versions`

| Artifact | Rule configured | Read-back | Compatible v2 attempt | Result |
|---|---|---|---|---|
| `source_receipt.v1` | `COMPATIBILITY=BACKWARD`, `VALIDITY=FULL` | `{"ruleType":"COMPATIBILITY","config":"BACKWARD"}`, `{"ruleType":"VALIDITY","config":"FULL"}` | Add optional nullable `bench_trace_id` property | Dry-run `HTTP 200`; real registration `HTTP 200`; versions `["1","2"]`, latest `2` |
| `source_receipt.v1` | same | same | Add required `bench_required_break` as version `3` | Dry-run `HTTP 400`; real attempt `HTTP 400`; `RuleViolationException`, `ruleViolation.ruleType=COMPATIBILITY`, cause context `/required/10`, description "A property was made 'required'."; versions stay `["1","2"]` |
| `cdc_transport_envelope.v1` | `COMPATIBILITY=BACKWARD`, `VALIDITY=FULL` | same rule shapes | Add optional nullable `source_identity.bench_note` property | Dry-run `HTTP 400`; real attempt `HTTP 400`; `RuleViolationException`, `ruleViolation.ruleType=COMPATIBILITY`, cause context `/properties/source_identity/properties`, description "The 'properties' constraints were narrowed to accept fewer objects."; versions stay `["1"]`, latest `1` |

The source schemas were read directly from repository files, without copies:
`contracts/jsonschema/source_receipt.v1.schema.json` (SHA-256
`e549c05f4b7c40ff295622573586754385fcc2b05b634888c4981ab1d3bb7ba9`) and
`pipelines/flink_java/contracts/cdc_transport_envelope.v1.schema.json` (SHA-256
`9e7a8ff57165879876afbc79cebfec6f2dedf8d8ff2af22c85c35a62eaa36793`).

**Compatibility finding:** Apicurio 3.4.1's JSON-Schema compatibility checker flags any newly
named property inside an `additionalProperties: true` object as a narrowing of the `properties`
constraint, even when the named property is optional. The closed `source_receipt.v1` schema
(`additionalProperties: false`) accepts an optional property as a backward-compatible release. The
open envelope schema remains extensible at runtime through `additionalProperties: true` and
unknown transport header fields, but a named property cannot be added through this registry's
`BACKWARD` check without choosing a different evolution policy. This was observed, not assumed.

## Live T13 Schema-Evolution and DLQ Evidence

Environment: pinned Flink 2.2.1 Java 17 image, Kafka 4.3.2, Debezium Connect 3.7.1.Final,
PostgreSQL 18.7, Apicurio Registry 3.4.1, all on the local Docker stack with
`--profile full --profile schema-registry`. The synthetic tenant was
`t13-tenant-d60db33edd`; Flink job ID was `f7d21ed2aa8ae58be05fcb3b85ad9ae8` with job name
`meterproof-independent-candidate-streaming-dlq`.

| Step | Mutation / event | Observed result |
|---|---|---|
| H1 | Healthy APP `REQUEST_INTENT` receipt (`t13-tenant-d60db33edd-h1`) | Admitted to `stream_inbox` (`first_topic=meterproof.app.events.v1`, partition `0`, offset `0`); raw audit disposition `ADMITTED`; Flink job `RUNNING`, `numRestarts=0` |
| Table evolution | `ALTER TABLE meterproof.outbox_events ADD COLUMN bench_note text` | Applied; Debezium connector remained `RUNNING` |
| H2 | Healthy APP receipt (`t13-tenant-d60db33edd-h2`) | Admitted to `stream_inbox` after the DDL change (partition `0`, offset `1`); same job ID `f7d21ed2aa8ae58be05fcb3b85ad9ae8`, `RUNNING`, `numRestarts=0`, no loss |
| B1 | Hash-valid receipt with `occurred_at` changed from ISO string to integer `1763200800` | Absent from `stream_inbox`; DLQ key `t13-tenant-d60db33edd\|APP\|t13-tenant-d60db33edd-b1`; DLQ value `{"dlq_schema":"meterproof.dlq.v1","reason_code":"INVALID_RECEIPT","error_detail":"frozen schema rejected receipt","source_topic":"meterproof.app.events.v1","partition":0,"offset":2,...}` |
| H3 | Healthy APP receipt (`t13-tenant-d60db33edd-h3`) | Admitted to `stream_inbox` (partition `0`, offset `3`) after B1 isolation; job still `RUNNING`, same job ID, `numRestarts=0`; checkpoints continued to ID `28` (latest completed, `state_size=4793` bytes) |

Final sanitized counts: `stream_inbox` contained exactly H1, H2, and H3; `raw_delivery_audit` had
`ADMITTED=3`; B1 never entered `stream_inbox`. Flink REST checkpoint counts were `completed=28`,
`total=35`, `failed=6`; JobManager logs show the six failed triggers occurred during the first
seconds of task deployment (`Not all required tasks are currently running`), while completed
checkpoints continued through capture. The job reported `numRestarts=0` throughout, and
`PATCH /jobs/{id}?mode=cancel` returned `HTTP 202` after evidence capture.

## Schema Governance Flow

1. **Register immutable base versions.** Register `source_receipt.v1` and
   `cdc_transport_envelope.v1` from repository files as `artifactType=JSON`,
   `contentType=application/json`.
2. **Configure group-scoped rules.** Configure `COMPATIBILITY=BACKWARD` and `VALIDITY=FULL` on
   each artifact, then read both rules back.
3. **Dry-run before commit.** Submit candidate versions with `?dryRun=true`; only promote a
   compatible candidate with a normal version POST.
4. **Record rejection context.** Parse `RuleViolationException` responses (`ruleViolation.ruleType`
   and `causes[].context` / `description`) rather than discarding the response.
5. **Keep runtime validation independent.** Flink validates each record against the frozen schema
   embedded in the job artifact. Registry governance prevents incompatible schema releases at
   deployment time; it does not add a per-record network lookup to the Flink hot path.

## DLQ Isolation Design

- `SchemaGuardOperator` parses the `RawDeserializer` wrapper, calls
  `ReceiptValidator.parseAndValidate`, and routes only the declared schema/transport failure set
  (`INVALID_TRANSPORT_ENVELOPE`, `UNKNOWN_RECEIPT_FIELD`, `INVALID_RECEIPT`,
  `INVALID_SOURCE_OUTCOME`, `INVALID_RECORD`, `UNKNOWN_SCHEMA_VERSION`) to the `dlq` side output.
- The DLQ record uses canonical JSON `{dlq_schema, reason_code, error_detail, source_topic,
  partition, offset, raw_record, detected_at_epoch_ms}` with key
  `tenant_id|source_kind|source_event_id`.
- The side output is written with `KafkaSink` to `meterproof.dlq.schema_violations` using
  `DeliveryGuarantee.AT_LEAST_ONCE`; checkpointing flushes the producer, so a DLQ write failure
  propagates and prevents the checkpoint from advancing past a poison record.
- `METERPROOF_FLINK_MODE=streaming-dlq` selects an unbounded Kafka `KafkaSource` (consumer group
  `meterproof-streaming-dlq`, committed-offset start with `LATEST` fallback) and routes validated
  main output to the existing `CandidateOperator`. Unset or any other value leaves the sealed
  replay branch byte-identical in behavior.

## Limitations and Honest Caveats

1. **JSON, not Avro or binary schema IDs.** The lab uses plain JSON payloads and JSON Schema
   (Draft 2020-12). No Avro converter, schema-ID wire header, or client serializer registry lookup
   is introduced.
2. **Deploy-time governance only.** Flink never calls Apicurio per record. Schema enforcement
   inside Flink uses the frozen schema embedded in the job artifact; a changed payload contract
   requires a new job/validator release.
3. **Open-object property nuance.** Adding an optional named property to an
   `additionalProperties: true` object was rejected by Apicurio 3.4.1's `BACKWARD` checker as a
   properties narrowing. That is recorded as an observed compatibility-rule limit; open transport
   envelopes remain runtime-extensible via existing unknown-field handling.
4. **Streaming mode is not sealed-replay evidence.** The `streaming-dlq` lab mode consumes from an
   unbounded Kafka consumer group and does not claim source-cut sealing, snapshot equality, or
   replay determinism of sealed jobs.
5. **At-least-once DLQ delivery.** The `KafkaSink` is configured for at-least-once delivery;
   duplicate DLQ records are possible if the job restores from a checkpoint after the producer
   flush. The live T13 run observed one DLQ record for B1, but no replay/deduplication claim is
   made.
6. **Local loopback lab.** The registry binds loopback only and has no authentication, matching
   the local-only Compose posture. It is not a public deployment.
7. **Synthetic data only.** No provider API calls, paid services, or customer data were used;
   external cost was USD 0.

## Reproducible Commands

Run from the repository root with the locked Python environment, the digest-pinned Docker images,
and a temporary host directory outside the repository for checkpoints:

```sh
docker compose -f infra/compose/compose.yaml --profile full --profile schema-registry up -d --wait --pull never
python -B -m alembic -c infra/db/alembic.ini upgrade head
METERPROOF_SCHEMA_REGISTRY_SMOKE=1 SET_LOCAL_PASSWORDS_AND_PATHS_FOR_YOUR_SHELL \
  python -B -m pytest tests/integration/test_t13_schema_evolution.py -q
docker compose -f infra/compose/compose.yaml --profile full --profile schema-registry down -v --remove-orphans
```

Offline checks used for this change:

```sh
python -B -m pytest tests/contracts tests/unit -q
ruff check infra core services tools tests independent_oracle pipelines
ruff format --check infra core services tools tests independent_oracle pipelines
mypy infra core services tools tests
docker compose -f infra/compose/compose.yaml --profile full config --quiet
python -B tools/meterproof/claims_audit.py --root .
git diff --check
```
