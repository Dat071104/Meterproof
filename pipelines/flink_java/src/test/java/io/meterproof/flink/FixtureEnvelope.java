package io.meterproof.flink;

import com.fasterxml.jackson.databind.node.ObjectNode;

/** Align inherited hand-built fixtures to the real router's transport shape and hash. */
final class FixtureEnvelope {
  static ValidatedReceipt parse(String topic, int partition, long offset, String raw)
      throws Exception {
    ObjectNode old = (ObjectNode) JsonSupport.JSON.readTree(raw);
    ObjectNode env = JsonSupport.JSON.createObjectNode();
    env.put("envelope_schema", "meterproof.cdc.transport.v1");
    ObjectNode identity = env.putObject("source_identity");
    for (String key : java.util.List.of("tenant_id", "source_kind", "source_event_id"))
      identity.set(key, old.get(key));
    identity.put("payload_sha256", JsonSupport.sha(JsonSupport.canonical(old.path("payload"))));
    ObjectNode debezium = env.putObject("debezium");
    debezium.put("op", "c");
    debezium.put("snapshot", "false");
    debezium.put("lsn", 123);
    debezium.put("tx_id", 77);
    debezium.put("lsn_provenance", "source.lsn");
    debezium.put("tx_id_provenance", "source.txId");
    env.set("payload", old.path("payload"));
    if (old.has("probe_note")) env.set("probe_note", old.get("probe_note"));
    return ReceiptValidator.parseAndValidate(
        topic, partition, offset, JsonSupport.JSON.writeValueAsString(env));
  }
}
