package io.meterproof.flink;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.nio.charset.StandardCharsets;
import java.util.Set;
import org.apache.flink.api.common.typeinfo.TypeHint;
import org.apache.flink.api.common.typeinfo.TypeInformation;
import org.apache.flink.api.java.tuple.Tuple2;
import org.apache.flink.connector.base.DeliveryGuarantee;
import org.apache.flink.connector.kafka.sink.KafkaRecordSerializationSchema;
import org.apache.flink.connector.kafka.sink.KafkaSink;
import org.apache.flink.streaming.api.functions.ProcessFunction;
import org.apache.flink.util.Collector;
import org.apache.flink.util.OutputTag;
import org.apache.kafka.clients.producer.ProducerRecord;

/**
 * Schema-failure isolation guard upstream of {@link CandidateOperator}.
 *
 * <p>Validated records pass unchanged. Listed schema/transport validation failures are emitted
 * only to the {@code dlq} side output and never reach the sink or throw in the task. Unexpected
 * failures propagate so the job fails closed instead of silently dropping data.
 */
final class SchemaGuardOperator extends ProcessFunction<String, String> {
  static final String DLQ_SCHEMA = "meterproof.dlq.v1";
  static final String DLQ_TOPIC = "meterproof.dlq.schema_violations";

  static final OutputTag<Tuple2<String, String>> DLQ_TAG =
      new OutputTag<>("dlq", TypeInformation.of(new TypeHint<Tuple2<String, String>>() {}));

  private static final Set<String> DLQ_REASONS =
      Set.of(
          "INVALID_TRANSPORT_ENVELOPE",
          "UNKNOWN_RECEIPT_FIELD",
          "INVALID_RECEIPT",
          "INVALID_SOURCE_OUTCOME",
          "INVALID_RECORD",
          "UNKNOWN_SCHEMA_VERSION");

  @Override
  public void processElement(String wrapperJson, Context context, Collector<String> out)
      throws Exception {
    String topic;
    int partition;
    long offset;
    String raw;
    try {
      JsonNode wrapper = JsonSupport.JSON.readTree(wrapperJson);
      if (!wrapper.isObject() || !wrapper.path("raw").isTextual()) {
        throw new IllegalArgumentException("raw wrapper requires textual raw field");
      }
      topic = wrapper.path("topic").asText();
      partition = wrapper.path("partition").asInt();
      offset = wrapper.path("offset").asLong();
      raw = wrapper.path("raw").asText();
    } catch (Exception malformedWrapper) {
      emitDlq(
          context,
          "INVALID_RECORD",
          malformedWrapper.toString(),
          null,
          null,
          null,
          wrapperJson,
          "unknown|unknown|unknown");
      return;
    }

    try {
      ReceiptValidator.parseAndValidate(topic, partition, offset, raw);
    } catch (ReceiptValidationException failure) {
      if (!DLQ_REASONS.contains(failure.reasonCode())) {
        throw failure;
      }
      emitDlq(
          context,
          failure.reasonCode(),
          failure.getMessage(),
          topic,
          partition,
          offset,
          raw,
          dlqKey(raw));
      return;
    }
    out.collect(wrapperJson);
  }

  private static void emitDlq(
      Context context,
      String reasonCode,
      String errorDetail,
      String topic,
      Integer partition,
      Long offset,
      String rawRecord,
      String key) {
    ObjectNode payload = JsonSupport.JSON.createObjectNode();
    payload.put("dlq_schema", DLQ_SCHEMA);
    payload.put("reason_code", reasonCode);
    payload.put("error_detail", errorDetail == null ? "" : errorDetail);
    if (topic == null) {
      payload.putNull("source_topic");
    } else {
      payload.put("source_topic", topic);
    }
    if (partition == null) {
      payload.putNull("partition");
    } else {
      payload.put("partition", partition);
    }
    if (offset == null) {
      payload.putNull("offset");
    } else {
      payload.put("offset", offset);
    }
    payload.put("raw_record", rawRecord);
    payload.put("detected_at_epoch_ms", System.currentTimeMillis());
    context.output(DLQ_TAG, Tuple2.of(key, JsonSupport.canonical(payload)));
  }

  private static String dlqKey(String raw) {
    try {
      JsonNode record = JsonSupport.JSON.readTree(raw);
      JsonNode identity = record.path("source_identity");
      JsonNode payload = record.path("payload");
      String tenant = firstText(identity, payload, "tenant_id");
      String sourceKind = firstText(identity, payload, "source_kind");
      String sourceEventId = firstText(identity, payload, "source_event_id");
      return tenant + "|" + sourceKind + "|" + sourceEventId;
    } catch (Exception invalid) {
      return "unknown|unknown|unknown";
    }
  }

  private static String firstText(JsonNode identity, JsonNode payload, String field) {
    for (JsonNode candidate : new JsonNode[] {identity, payload}) {
      String value = JsonSupport.text(candidate, field);
      if (value != null && !value.isEmpty()) {
        return value;
      }
    }
    return "unknown";
  }

  static KafkaSink<Tuple2<String, String>> dlqSink() {
    return KafkaSink.<Tuple2<String, String>>builder()
        .setBootstrapServers("kafka:9092")
        .setDeliveryGuarantee(DeliveryGuarantee.AT_LEAST_ONCE)
        .setRecordSerializer(new DlqRecordSerializer(DLQ_TOPIC))
        .build();
  }

  private static final class DlqRecordSerializer
      implements KafkaRecordSerializationSchema<Tuple2<String, String>> {
    private final String topic;

    DlqRecordSerializer(String topic) {
      this.topic = topic;
    }

    @Override
    public ProducerRecord<byte[], byte[]> serialize(
        Tuple2<String, String> element, KafkaSinkContext context, Long timestamp) {
      return new ProducerRecord<>(
          topic,
          element.f0.getBytes(StandardCharsets.UTF_8),
          element.f1.getBytes(StandardCharsets.UTF_8));
    }
  }
}
