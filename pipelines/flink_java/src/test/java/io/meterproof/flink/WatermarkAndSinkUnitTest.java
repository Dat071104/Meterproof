package io.meterproof.flink;

import static io.meterproof.flink.SidecarAndReceiptValidationTest.signSidecar;
import static io.meterproof.flink.SidecarAndReceiptValidationTest.validEnvelopeJson;
import static io.meterproof.flink.SidecarAndReceiptValidationTest.validSidecarNode;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.fasterxml.jackson.databind.node.ObjectNode;
import java.time.Duration;
import java.util.List;
import org.apache.flink.api.common.eventtime.WatermarkStrategy;
import org.junit.jupiter.api.Test;

class WatermarkAndSinkUnitTest {
    @Test
    void boundedWatermarkAndLateAdmittedEventCorrectionRecomputesCandidate() throws Exception {
        WatermarkStrategy<ValidatedReceipt> strategy =
                WatermarkAndClosurePolicy.boundedWatermarkStrategy();
        assertEquals(Duration.ofSeconds(5), WatermarkAndClosurePolicy.MAX_OUT_OF_ORDERNESS);
        assertEquals(Duration.ofSeconds(1), WatermarkAndClosurePolicy.PARTITION_IDLENESS);
        assertTrue(strategy != null);

        ObjectNode sidecar = validSidecarNode();
        ObjectNode cases = (ObjectNode) sidecar.get("candidate_receipt_ids");
        cases.removeAll();
        cases.putArray("CASE-LATE").add("r-timeout").add("r-late-prov");
        ((ObjectNode) sidecar.get("candidate_source_exclusions")).removeAll().putArray("CASE-LATE");
        ObjectNode meta = ((ObjectNode) sidecar.get("receipt_metadata"));
        meta.removeAll();
        meta.putObject("r-timeout")
                .putNull("provider_id")
                .putNull("provider_account_ref")
                .put("admitted_at", "2026-11-15T10:00:01Z")
                .putNull("revision_number")
                .putNull("invoice_import_id");
        meta.putObject("r-late-prov")
                .put("provider_id", "openrouter")
                .put("provider_account_ref", "acct-1")
                .put("admitted_at", "2026-11-15T10:00:25Z")
                .put("revision_number", 1)
                .putNull("invoice_import_id");
        SidecarConfig cfg = SidecarConfig.fromJson(signSidecar(sidecar));

        ValidatedReceipt appTimeout =
                FixtureEnvelope.parse(
                        "meterproof.cdc.app",
                        0,
                        1L,
                        validEnvelopeJson(null, null)
                                .replace("r-app-1", "r-timeout")
                                .replace("APP_OBSERVED_SUCCESS", "UNKNOWN_PROVIDER_OUTCOME"));
        // Step 1: before late event arrives (watermark moved past 10:00:20) -> unresolved
        CandidateResult initial =
                CandidateEvaluator.evaluateCase("CASE-LATE", List.of(appTimeout), cfg);
        assertEquals(1, initial.unresolvedItems().size());

        // Step 2: late admitted provider receipt arrives at 10:00:25 (>5s watermark bound, within cut)
        String provJson =
                validEnvelopeJson(null, null)
                        .replace("\"source_kind\": \"APP\"", "\"source_kind\": \"PROVIDER\"")
                        .replace("r-app-1", "r-late-prov")
                        .replace("app-event-1", "prov-event-late")
                        .replace("\"provider_generation_id\": null", "\"provider_generation_id\": \"gen-late\"")
                        .replace("2026-11-15T10:00:01Z", "2026-11-15T10:00:25Z")
                        .replace("APP_OBSERVED_SUCCESS", "PROVIDER_CONFIRMED_BILLED")
                        .replace("\"known_provider_cost_usd\": null", "\"known_provider_cost_usd\": \"0.0150\"")
                        .replace(
                                "\"provider_amount_evidence_id\": null",
                                "\"provider_amount_evidence_id\": \"ev-late\"");
        ValidatedReceipt lateProv =
                FixtureEnvelope.parse("meterproof.cdc.provider", 0, 2L, provJson);

        CandidateResult corrected =
                CandidateEvaluator.evaluateCase("CASE-LATE", List.of(appTimeout, lateProv), cfg);
        assertEquals(0, corrected.unresolvedItems().size());
        assertEquals(List.of("gen-late"), corrected.providerGenerationIdsCounted());
        assertNotEquals(initial.candidateSha256(), corrected.candidateSha256());
    }

}
