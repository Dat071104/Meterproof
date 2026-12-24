package io.meterproof.flink;

import com.fasterxml.jackson.databind.JsonNode;
import java.util.*;

public final class ReceiptValidator {
  private static final JsonNode SCHEMA;
  private static final JsonNode TRANSPORT;

  static {
    try (var stream =
        ReceiptValidator.class.getResourceAsStream("/source_receipt.v1.schema.json")) {
      if (stream == null) throw new IllegalStateException("frozen receipt schema missing");
      SCHEMA = JsonSupport.JSON.readTree(stream);
    } catch (Exception e) {
      throw new ExceptionInInitializerError(e);
    }
  }

  static {
    try (var stream =
        ReceiptValidator.class.getResourceAsStream("/cdc_transport_envelope.v1.schema.json")) {
      if (stream == null) throw new IllegalStateException("transport schema missing");
      TRANSPORT = JsonSupport.JSON.readTree(stream);
    } catch (Exception e) {
      throw new ExceptionInInitializerError(e);
    }
  }

  private static final Set<String> ENVELOPE =
      Set.of("envelope_schema", "source_identity", "debezium", "payload");

  public static ValidatedReceipt parseAndValidate(
      String topic, int partition, long offset, String raw) {
    try {
      JsonNode envelope = JsonSupport.JSON.readTree(raw), payload = envelope.path("payload");
      if (!FrozenReceiptSchema.valid(envelope, TRANSPORT))
        throw new ReceiptValidationException(
            "INVALID_TRANSPORT_ENVELOPE", "transport schema rejected envelope");
      validatePayload(payload);
      if (!"meterproof.cdc.transport.v1".equals(envelope.path("envelope_schema").asText()))
        throw new ReceiptValidationException("UNKNOWN_ENVELOPE_SCHEMA", "envelope schema");
      for (String key : List.of("tenant_id", "source_kind", "source_event_id"))
        if (!payload.path(key).equals(envelope.path("source_identity").path(key)))
          throw new ReceiptValidationException("IDENTITY_DIFFERS", key);
      if (!envelope.path("source_identity").path("payload_sha256").asText().matches("[0-9a-f]{64}"))
        throw new ReceiptValidationException("INVALID_HASH", "payload hash");
      if (!JsonSupport.sha(JsonSupport.canonical(payload))
          .equals(envelope.path("source_identity").path("payload_sha256").asText()))
        throw new ReceiptValidationException("PAYLOAD_HASH_DIFFERS", "payload hash differs");
      List<String> unknown = new ArrayList<>();
      envelope
          .fieldNames()
          .forEachRemaining(
              k -> {
                if (!ENVELOPE.contains(k)) unknown.add(k);
              });
      return new ValidatedReceipt(topic, partition, offset, envelope, payload, unknown);
    } catch (ReceiptValidationException e) {
      throw e;
    } catch (Exception e) {
      throw new ReceiptValidationException("INVALID_RECORD", e.toString());
    }
  }

  private static void validatePayload(JsonNode payload) {
    if (!payload.isObject())
      throw new ReceiptValidationException("INVALID_RECEIPT", "object required");
    var keys = payload.fieldNames();
    while (keys.hasNext()) {
      String k = keys.next();
      if (!SCHEMA.path("properties").has(k))
        throw new ReceiptValidationException(
            Set.of("transport_delivery_id", "kafka_offset", "topic", "partition").contains(k)
                ? "TRANSPORT_ID_IN_RECEIPT"
                : "UNKNOWN_RECEIPT_FIELD",
            k);
    }
    if (!"1".equals(payload.path("schema_version").asText()))
      throw new ReceiptValidationException("UNKNOWN_SCHEMA_VERSION", "receipt schema");
    String source = payload.path("source_kind").asText(),
        outcome = payload.path("outcome").asText();
    boolean pair =
        switch (source) {
          case "APP" ->
              Set.of(
                      "REQUEST_INTENT",
                      "APP_OBSERVED_SUCCESS",
                      "APP_OBSERVED_FAILURE",
                      "UNKNOWN_PROVIDER_OUTCOME")
                  .contains(outcome);
          case "PROVIDER" ->
              Set.of("PROVIDER_CONFIRMED_BILLED", "PROVIDER_CONFIRMED_NOT_BILLED")
                  .contains(outcome);
          case "INVOICE" -> outcome.equals("INVOICE_OBSERVED");
          default -> false;
        };
    if (!pair)
      throw new ReceiptValidationException("INVALID_SOURCE_OUTCOME", "source/outcome pair");
    if (!FrozenReceiptSchema.valid(payload, SCHEMA))
      throw new ReceiptValidationException("INVALID_RECEIPT", "frozen schema rejected receipt");
  }
}
