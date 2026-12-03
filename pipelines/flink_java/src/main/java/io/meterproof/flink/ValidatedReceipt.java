package io.meterproof.flink;

import com.fasterxml.jackson.databind.JsonNode;
import java.util.List;

public record ValidatedReceipt(
    String topic,
    int partition,
    long offset,
    JsonNode envelope,
    JsonNode payload,
    List<String> unknownEnvelopeFields)
    implements java.io.Serializable {
  public String sourceReceiptId() {
    return payload.path("source_receipt_id").asText();
  }

  public String field(String key) {
    return JsonSupport.text(payload, key);
  }

  public String identity() {
    return JsonSupport.canonical(
        JsonSupport.JSON.valueToTree(
            List.of(field("tenant_id"), field("source_kind"), field("source_event_id"))));
  }
}
