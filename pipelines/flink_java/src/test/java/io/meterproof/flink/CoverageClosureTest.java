package io.meterproof.flink;

import static org.junit.jupiter.api.Assertions.*;

import com.fasterxml.jackson.databind.node.ObjectNode;
import java.util.List;
import org.junit.jupiter.api.Test;

class CoverageClosureTest {
  @Test
  void missingKnownWholeImportBlocksBeforePeriodFiltering() throws Exception {
    ObjectNode root = SidecarAndReceiptValidationTest.validSidecarNode();
    ObjectNode imp = ((ObjectNode) root.get("invoice_imports")).putObject("import-1");
    imp.put("export_sha256", "d".repeat(64));
    imp.putObject("coverage_evidence").put("status", "COMPLETE");
    imp.putArray("expected_source_event_ids").add("missing-known-event");
    SidecarConfig cfg = SidecarConfig.fromJson(SidecarAndReceiptValidationTest.signSidecar(root));
    assertThrows(IllegalArgumentException.class, () -> CoverageClosure.validate(List.of(), cfg));
    root.withObject("/invoice_imports").removeAll();
    assertDoesNotThrow(
        () ->
            CoverageClosure.validate(
                List.of(),
                SidecarConfig.fromJson(SidecarAndReceiptValidationTest.signSidecar(root))));
  }
}
