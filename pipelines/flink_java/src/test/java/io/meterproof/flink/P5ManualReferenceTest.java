package io.meterproof.flink;

import static io.meterproof.flink.SidecarAndReceiptValidationTest.signSidecar;
import static io.meterproof.flink.SidecarAndReceiptValidationTest.validSidecarNode;
import static org.junit.jupiter.api.Assertions.assertEquals;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.stream.Stream;
import org.junit.jupiter.api.DynamicTest;
import org.junit.jupiter.api.TestFactory;

/** Answers come from hand-worked JSON, never from another implementation. */
class P5ManualReferenceTest {
  @TestFactory
  Stream<DynamicTest> manualReference() throws Exception {
    JsonNode reference = JsonSupport.JSON.readTree(
        Files.readString(Path.of("../../tests/fault/p5_manual_reference.json")));
    List<DynamicTest> tests = new ArrayList<>();
    for (JsonNode item : reference.path("cases")) {
      tests.add(DynamicTest.dynamicTest(item.path("case_id").asText(), () -> {
        String id = item.path("case_id").asText();
        ObjectNode sidecar = validSidecarNode();
        sidecar.set("billing_period", reference.path("billing_period"));
        sidecar.put("as_known_at", reference.path("as_known_at").asText());
        ((ObjectNode) sidecar.path("price_policy")).put("unit_price_usd", item.path("unit_price_usd").asText());
        ObjectNode memberships = (ObjectNode) sidecar.path("candidate_receipt_ids");
        memberships.removeAll();
        var ids = memberships.putArray(id);
        ObjectNode metadata = (ObjectNode) sidecar.path("receipt_metadata");
        metadata.removeAll();
        ((ObjectNode) sidecar.path("candidate_source_exclusions")).removeAll().putArray(id);
        ObjectNode extScope = sidecar.putObject("external_provider_scope");
        var unknownIds = extScope.putArray("unknown_attempt_ids");
        var provIds = extScope.putArray("provider_receipt_ids");
        String price = item.path("unit_price_usd").asText();
        for (JsonNode peer : reference.path("cases")) {
          if (!price.equals(peer.path("unit_price_usd").asText())) continue;
          for (JsonNode r : peer.path("receipts")) {
            JsonNode body = r.path("body");
            if ("PROVIDER".equals(body.path("source_kind").asText())) {
              provIds.add(body.path("source_receipt_id").asText());
            } else if ("UNKNOWN_PROVIDER_OUTCOME".equals(body.path("outcome").asText())
                && body.hasNonNull("provider_attempt_id")) {
              unknownIds.add(body.path("provider_attempt_id").asText());
            }
          }
        }
        List<ValidatedReceipt> receipts = new ArrayList<>();
        int offset = 0;
        for (JsonNode raw : item.path("receipts")) {
          ObjectNode body = raw.path("body").deepCopy();
          body.put("tenant_id", "demo-tenant");
          String receipt = body.path("source_receipt_id").asText();
          ids.add(receipt);
          metadata.set(receipt, raw.path("metadata"));
          receipts.add(new ValidatedReceipt("manual", 0, offset++, body, body, List.of()));
        }
        CandidateResult result = CandidateEvaluator.evaluateCase(id, receipts,
            SidecarConfig.fromJson(signSidecar(sidecar)));
        assertEquals(item.path("expected_facts"), result.facts());
      }));
    }
    return tests.stream();
  }
}
