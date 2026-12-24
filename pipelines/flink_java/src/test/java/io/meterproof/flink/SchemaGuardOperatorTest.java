package io.meterproof.flink;

import static io.meterproof.flink.SidecarAndReceiptValidationTest.validEnvelopeJson;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.util.ArrayList;
import java.util.List;
import org.apache.flink.api.java.tuple.Tuple2;
import org.apache.flink.streaming.api.TimerService;
import org.apache.flink.streaming.api.functions.ProcessFunction;
import org.apache.flink.util.Collector;
import org.apache.flink.util.OutputTag;
import org.junit.jupiter.api.Test;

class SchemaGuardOperatorTest {
  private static ObjectNode oldStyleFixture() throws Exception {
    return (ObjectNode) JsonSupport.JSON.readTree(validEnvelopeJson(null, null));
  }

  private static ObjectNode envelope(ObjectNode old, boolean unknownEnvelopeField) {
    ObjectNode env = JsonSupport.JSON.createObjectNode();
    env.put("envelope_schema", "meterproof.cdc.transport.v1");
    ObjectNode identity = env.putObject("source_identity");
    for (String key : List.of("tenant_id", "source_kind", "source_event_id")) {
      identity.set(key, old.get(key));
    }
    identity.put("payload_sha256", JsonSupport.sha(JsonSupport.canonical(old.path("payload"))));
    ObjectNode debezium = env.putObject("debezium");
    debezium.put("op", "c");
    debezium.put("snapshot", "false");
    debezium.put("lsn", 123);
    debezium.put("tx_id", 77);
    debezium.put("lsn_provenance", "source.lsn");
    debezium.put("tx_id_provenance", "source.txId");
    debezium.put("ts_ms", 1700000000000L);
    env.set("payload", old.path("payload"));
    if (unknownEnvelopeField) {
      env.put("probe_note", "extensible-v1");
    }
    return env;
  }

  private static String wrapper(
      String topic, int partition, long offset, String raw) throws Exception {
    ObjectNode node = JsonSupport.JSON.createObjectNode();
    node.put("topic", topic);
    node.put("partition", partition);
    node.put("offset", offset);
    node.put("raw", raw);
    return JsonSupport.JSON.writeValueAsString(node);
  }

  private static final class RecordingContext
      extends ProcessFunction<String, String>.Context {
    final List<Tuple2<OutputTag<?>, Object>> sideOutputs = new ArrayList<>();

    RecordingContext(SchemaGuardOperator owner) {
      owner.super();
    }

    @Override
    public Long timestamp() {
      return 0L;
    }

    @Override
    public TimerService timerService() {
      return null;
    }

    @Override
    public <X> void output(OutputTag<X> outputTag, X value) {
      sideOutputs.add(Tuple2.of(outputTag, value));
    }
  }

  private static final class RecordingCollector implements Collector<String> {
    final List<String> values = new ArrayList<>();

    @Override
    public void collect(String record) {
      values.add(record);
    }

    @Override
    public void close() {}
  }

  private static final class Result {
    final RecordingContext context;
    final RecordingCollector collector;

    Result(RecordingContext context, RecordingCollector collector) {
      this.context = context;
      this.collector = collector;
    }

    List<Tuple2<String, String>> dlqOutputs() {
      List<Tuple2<String, String>> out = new ArrayList<>();
      for (Tuple2<OutputTag<?>, Object> entry : context.sideOutputs) {
        assertEquals(SchemaGuardOperator.DLQ_TAG, entry.f0);
        @SuppressWarnings("unchecked")
        Tuple2<String, String> value = (Tuple2<String, String>) entry.f1;
        out.add(value);
      }
      return out;
    }
  }

  private static Result run(SchemaGuardOperator operator, String wrapperJson) throws Exception {
    RecordingContext context = new RecordingContext(operator);
    RecordingCollector collector = new RecordingCollector();
    operator.processElement(wrapperJson, context, collector);
    return new Result(context, collector);
  }

  @Test
  void validEnvelopePassesUnchangedWithNoSideOutput() throws Exception {
    String raw = JsonSupport.JSON.writeValueAsString(envelope(oldStyleFixture(), false));
    String wrapper = wrapper("meterproof.app.events.v1", 0, 11L, raw);
    Result result = run(new SchemaGuardOperator(), wrapper);
    assertEquals(List.of(wrapper), result.collector.values);
    assertTrue(result.context.sideOutputs.isEmpty());
  }

  @Test
  void unknownEnvelopeFieldPassesBecauseTransportSchemaIsExtensible() throws Exception {
    String raw = JsonSupport.JSON.writeValueAsString(envelope(oldStyleFixture(), true));
    String wrapper = wrapper("meterproof.app.events.v1", 1, 12L, raw);
    Result result = run(new SchemaGuardOperator(), wrapper);
    assertEquals(List.of(wrapper), result.collector.values);
    assertTrue(result.context.sideOutputs.isEmpty());
  }

  @Test
  void hashValidTypeBrokenPayloadRoutesOnlyToDlqWithoutThrowing() throws Exception {
    ObjectNode old = oldStyleFixture();
    ObjectNode payload = (ObjectNode) old.get("payload");
    payload.put("occurred_at", 1700000000000L);
    String raw = JsonSupport.JSON.writeValueAsString(envelope(old, false));
    String wrapper = wrapper("meterproof.app.events.v1", 2, 42L, raw);

    Result result = run(new SchemaGuardOperator(), wrapper);
    assertTrue(result.collector.values.isEmpty());
    List<Tuple2<String, String>> dlq = result.dlqOutputs();
    assertEquals(1, dlq.size());
    assertEquals("demo-tenant|APP|app-event-1", dlq.get(0).f0);
    JsonNode body = JsonSupport.JSON.readTree(dlq.get(0).f1);
    assertEquals("meterproof.dlq.v1", body.path("dlq_schema").asText());
    assertEquals("INVALID_RECEIPT", body.path("reason_code").asText());
    assertEquals("meterproof.app.events.v1", body.path("source_topic").asText());
    assertEquals(2, body.path("partition").asInt());
    assertEquals(42L, body.path("offset").asLong());
    assertEquals(raw, body.path("raw_record").asText());
    assertFalse(body.path("error_detail").asText().isEmpty());
    assertTrue(body.path("detected_at_epoch_ms").asLong() > 0L);
  }

  @Test
  void malformedWrapperRoutesToDlqInvalidRecord() throws Exception {
    Result result = run(new SchemaGuardOperator(), "{not-a-json-wrapper");
    assertTrue(result.collector.values.isEmpty());
    List<Tuple2<String, String>> dlq = result.dlqOutputs();
    assertEquals(1, dlq.size());
    assertEquals("unknown|unknown|unknown", dlq.get(0).f0);
    JsonNode body = JsonSupport.JSON.readTree(dlq.get(0).f1);
    assertEquals("INVALID_RECORD", body.path("reason_code").asText());
    assertTrue(body.path("source_topic").isNull());
    assertNotNull(body.path("raw_record").asText());
  }

  @Test
  void malformedRawPayloadRoutesToDlqInvalidRecord() throws Exception {
    String wrapper = wrapper("meterproof.app.events.v1", 0, 7L, "{broken");
    Result result = run(new SchemaGuardOperator(), wrapper);
    assertTrue(result.collector.values.isEmpty());
    List<Tuple2<String, String>> dlq = result.dlqOutputs();
    assertEquals(1, dlq.size());
    JsonNode body = JsonSupport.JSON.readTree(dlq.get(0).f1);
    assertEquals("INVALID_RECORD", body.path("reason_code").asText());
  }

  @Test
  void unlistedValidationFailurePropagatesFailClosed() throws Exception {
    ObjectNode env = envelope(oldStyleFixture(), false);
    ((ObjectNode) env.get("source_identity")).put("payload_sha256", "0".repeat(64));
    String raw = JsonSupport.JSON.writeValueAsString(env);
    String wrapper = wrapper("meterproof.app.events.v1", 0, 9L, raw);
    ReceiptValidationException failure =
        assertThrows(
            ReceiptValidationException.class, () -> run(new SchemaGuardOperator(), wrapper));
    assertEquals("PAYLOAD_HASH_DIFFERS", failure.reasonCode());
  }
}
