package io.meterproof.flink;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.SerializationFeature;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.HexFormat;
import java.util.Map;
import org.junit.jupiter.api.Test;

class SidecarAndReceiptValidationTest {
    private static final ObjectMapper MAPPER =
            new ObjectMapper().configure(SerializationFeature.ORDER_MAP_ENTRIES_BY_KEYS, true);

    static String signSidecar(ObjectNode root) throws Exception {
        ObjectNode unsigned = root.deepCopy();
        unsigned.remove("sidecar_sha256");
        byte[] canonical =
                MAPPER.writeValueAsString(MAPPER.treeToValue(unsigned, Object.class))
                        .getBytes(StandardCharsets.UTF_8);
        byte[] digest = MessageDigest.getInstance("SHA-256").digest(canonical);
        String hex = HexFormat.of().formatHex(digest);
        root.put("sidecar_sha256", hex);
        return MAPPER.writeValueAsString(root);
    }

    static ObjectNode validSidecarNode() throws Exception {
        String base =
                """
                {
                  "schema": "meterproof.p4.flink-sidecar.v1",
                  "execution_id": "exec-001",
                  "descriptor_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                  "source_manifest_sha256": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
                  "tenant_id": "demo-tenant",
                  "origin": "SYNTHETIC",
                  "billing_period": {
                    "billing_period_id": "2026-11-01_UTC",
                    "start": "2026-11-01T00:00:00Z",
                    "end": "2026-12-01T00:00:00Z",
                    "time_zone": "UTC"
                  },
                  "as_known_at": "2026-12-01T00:00:00Z",
                  "price_policy": {
                    "price_policy_version": "demo-v1",
                    "unit_price_usd": "0.05",
                    "currency": "USD",
                    "rounding_mode": "ROUND_HALF_EVEN"
                  },
                  "candidate_receipt_ids": {
                    "CASE-1": ["r-app-1", "r-prov-1"]
                  },
                  "candidate_source_exclusions": {
                    "CASE-1": []
                  },
                  "receipt_metadata": {
                    "r-app-1": {
                      "provider_id": null,
                      "provider_account_ref": null,
                      "admitted_at": "2026-11-15T10:00:01Z",
                      "revision_number": null,
                      "invoice_import_id": null
                    },
                    "r-prov-1": {
                      "provider_id": "openrouter",
                      "provider_account_ref": "acct-1",
                      "admitted_at": "2026-11-15T10:00:02Z",
                      "revision_number": 1,
                      "invoice_import_id": null
                    }
                  },
                  "invoice_imports": {}
                }
                """;
        return (ObjectNode) MAPPER.readTree(base);
    }

    static String validEnvelopeJson(String extraEnvelopeField, String extraPayloadField) {
        String extraEnv = extraEnvelopeField == null ? "" : ",\n  " + extraEnvelopeField;
        String extraPay = extraPayloadField == null ? "" : ",\n    " + extraPayloadField;
        return """
                {
                  "schema_version": "1",
                  "tenant_id": "demo-tenant",
                  "origin": "SYNTHETIC",
                  "source_kind": "APP",
                  "source_event_id": "app-event-1",
                  "source_receipt_id": "r-app-1",
                  "payload_sha256": "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc",
                  "debezium_op": "c",
                  "debezium_snapshot": "false",
                  "debezium_lsn": 12345,
                  "debezium_tx_id": 77,
                  "debezium_ts_ms": 1700000000000%s,
                  "payload": {
                    "schema_version": "1",
                    "source_receipt_id": "r-app-1",
                    "source_event_id": "app-event-1",
                    "origin": "SYNTHETIC",
                    "source_kind": "APP",
                    "tenant_id": "demo-tenant",
                    "logical_request_id": "R-1",
                    "provider_attempt_id": "att-1",
                    "provider_generation_id": null,
                    "occurred_at": "2026-11-15T10:00:00Z",
                    "first_observed_at": "2026-11-15T10:00:01Z",
                    "outcome": "APP_OBSERVED_SUCCESS",
                    "known_provider_cost_usd": null,
                    "provider_amount_evidence_id": null,
                    "billing_period_id": "2026-11-01_UTC",
                    "source_reference": null,
                    "redaction_status": "SANITIZED"%s
                  }
                }
                """
                .formatted(extraEnv, extraPay);
    }

    @Test
    void sidecarRejectsTamperedDigestAndMissingMetadataAndDisallowedSqlAnswers()
            throws Exception {
        ObjectNode valid = validSidecarNode();
        String signed = signSidecar(valid);
        SidecarConfig parsed = SidecarConfig.fromJson(signed);
        assertEquals("demo-tenant", parsed.tenantId());

        ObjectNode tampered = (ObjectNode) MAPPER.readTree(signed);
        tampered.put("execution_id", "exec-evil");
        assertThrows(
                SidecarValidationException.class,
                () -> SidecarConfig.fromJson(MAPPER.writeValueAsString(tampered)));

        ObjectNode missingAdmitted = validSidecarNode();
        ((ObjectNode) missingAdmitted.get("receipt_metadata").get("r-app-1"))
                .putNull("admitted_at");
        String missingAdmittedJson = signSidecar(missingAdmitted);
        assertThrows(
                SidecarValidationException.class,
                () -> SidecarConfig.fromJson(missingAdmittedJson));

        ObjectNode sqlWinnerLeak = validSidecarNode();
        sqlWinnerLeak.putPOJO("anchor_receipt_ids", Map.of("R-1", "r-app-1"));
        String leakJson = signSidecar(sqlWinnerLeak);
        assertThrows(SidecarValidationException.class, () -> SidecarConfig.fromJson(leakJson));
    }

    @Test
    void strictReceiptValidationRejectsFrozenSchemaViolationsWhileAllowingTransportExtensions()
            throws Exception {
        String withExtraEnvelope = validEnvelopeJson("\"probe_note\": \"extensible-v1\"", null);
        ValidatedReceipt ok =
                FixtureEnvelope.parse("meterproof.cdc.app", 0, 1L, withExtraEnvelope);
        assertEquals("r-app-1", ok.sourceReceiptId());
        assertTrue(ok.unknownEnvelopeFields().contains("probe_note"));

        String unknownReceiptField = validEnvelopeJson(null, "\"rogue_field\": 1");
        ReceiptValidationException ex1 =
                assertThrows(
                        ReceiptValidationException.class,
                        () ->
                                FixtureEnvelope.parse(
                                        "meterproof.cdc.app", 0, 2L, unknownReceiptField));
        assertEquals("UNKNOWN_RECEIPT_FIELD", ex1.reasonCode());

        String transportLeak = validEnvelopeJson(null, "\"kafka_offset\": 99");
        ReceiptValidationException ex2 =
                assertThrows(
                        ReceiptValidationException.class,
                        () ->
                                FixtureEnvelope.parse(
                                        "meterproof.cdc.app", 0, 3L, transportLeak));
        assertEquals("TRANSPORT_ID_IN_RECEIPT", ex2.reasonCode());

        String badOutcome = validEnvelopeJson(null, "\"invalid_extra\": true")
                .replace("\"APP_OBSERVED_SUCCESS\"", "\"PROVIDER_CONFIRMED_BILLED\"")
                .replace(",\n    \"invalid_extra\": true", "");
        ReceiptValidationException ex3 =
                assertThrows(
                        ReceiptValidationException.class,
                        () ->
                                FixtureEnvelope.parse(
                                        "meterproof.cdc.app", 0, 4L, badOutcome));
        assertEquals("INVALID_SOURCE_OUTCOME", ex3.reasonCode());
    }

    @Test
    void transportProvenanceIsRequiredBeforeAdmission() throws Exception {
        var valid = FixtureEnvelope.parse("meterproof.app.events.v1",0,1L,validEnvelopeJson(null,null));
        ObjectNode envelope = (ObjectNode) valid.envelope().deepCopy();
        envelope.putObject("debezium");
        assertThrows(ReceiptValidationException.class, () -> ReceiptValidator.parseAndValidate("meterproof.app.events.v1",0,1L,MAPPER.writeValueAsString(envelope)));
    }
}
