package io.meterproof.flink;

import com.fasterxml.jackson.databind.JsonNode;
import java.util.*;

/** Checks raw import populations before monetary period filtering. Never selects winners. */
final class CoverageClosure {
  static void validate(Collection<ValidatedReceipt> receipts, SidecarConfig cfg) {
    Map<String, Set<String>> imports = new HashMap<>();
    for (ValidatedReceipt r : receipts) {
      if (!"INVOICE".equals(r.field("source_kind"))) continue;
      String id = JsonSupport.text(cfg.meta(r.sourceReceiptId()), "invoice_import_id");
      JsonSupport.require(
          id != null && cfg.root().path("invoice_imports").has(id),
          "invoice import metadata missing");
      imports.computeIfAbsent(id, ignored -> new TreeSet<>()).add(r.field("source_event_id"));
    }
    var definitions = cfg.root().path("invoice_imports").fields();
    while (definitions.hasNext()) {
      var entry = definitions.next();
      JsonNode metadata = entry.getValue();
      JsonSupport.require(
          metadata.path("export_sha256").asText().matches("[0-9a-f]{64}"),
          "invoice export binding missing");
      JsonSupport.require(
          "COMPLETE".equals(metadata.path("coverage_evidence").path("status").asText()),
          "invoice coverage incomplete");
      Set<String> expected = new TreeSet<>();
      for (JsonNode id : metadata.path("expected_source_event_ids"))
        JsonSupport.require(expected.add(id.asText()), "duplicate import identity");
      JsonSupport.require(
          !expected.isEmpty() && expected.equals(imports.get(entry.getKey())),
          "whole-import population differs before period filtering");
    }
  }
}
