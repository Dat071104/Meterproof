package io.meterproof.flink;

import static io.meterproof.flink.SidecarAndReceiptValidationTest.signSidecar;
import static io.meterproof.flink.SidecarAndReceiptValidationTest.validSidecarNode;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.math.BigDecimal;
import java.util.List;
import org.junit.jupiter.api.Test;

class TemporalAndMoneyEvaluatorTest {
  private static final ObjectMapper MAPPER = new ObjectMapper();

  private static ValidatedReceipt makeReceipt(
      String sourceReceiptId,
      String sourceEventId,
      String sourceKind,
      String logicalRequestId,
      String attemptId,
      String generationId,
      String occurredAt,
      String firstObservedAt,
      String outcome,
      String providerCostUsd,
      String invoiceAmountUsd,
      long offset)
      throws Exception {
    ObjectNode env = MAPPER.createObjectNode();
    env.put("schema_version", "1");
    env.put("tenant_id", "demo-tenant");
    env.put("origin", "SYNTHETIC");
    env.put("source_kind", sourceKind);
    env.put("source_event_id", sourceEventId);
    env.put("source_receipt_id", sourceReceiptId);
    env.put("payload_sha256", "c".repeat(64));
    env.put("debezium_op", "c");
    env.put("debezium_snapshot", "false");
    env.put("debezium_lsn", 100 + offset);
    env.put("debezium_tx_id", 10 + offset);
    env.put("debezium_ts_ms", 1700000000000L + offset);
    ObjectNode payload = env.putObject("payload");
    payload.put("schema_version", "1");
    payload.put("source_receipt_id", sourceReceiptId);
    payload.put("source_event_id", sourceEventId);
    payload.put("origin", "SYNTHETIC");
    payload.put("source_kind", sourceKind);
    payload.put("tenant_id", "demo-tenant");
    if (logicalRequestId == null) {
      payload.putNull("logical_request_id");
    } else {
      payload.put("logical_request_id", logicalRequestId);
    }
    if (attemptId == null) {
      payload.putNull("provider_attempt_id");
    } else {
      payload.put("provider_attempt_id", attemptId);
    }
    if (generationId == null) {
      payload.putNull("provider_generation_id");
    } else {
      payload.put("provider_generation_id", generationId);
    }
    payload.put("occurred_at", occurredAt);
    payload.put("first_observed_at", firstObservedAt);
    payload.put("outcome", outcome);
    if (providerCostUsd == null) {
      payload.putNull("known_provider_cost_usd");
      payload.putNull("provider_amount_evidence_id");
    } else {
      payload.put("known_provider_cost_usd", providerCostUsd);
      payload.put("provider_amount_evidence_id", "ev-" + sourceReceiptId);
    }
    payload.put("billing_period_id", "2026-11-01_UTC");
    if ("PROVIDER".equals(sourceKind)) {
      payload.put("source_reference", generationId);
    } else {
      payload.putNull("source_reference");
    }
    payload.put("redaction_status", "SANITIZED");
    if ("INVOICE".equals(sourceKind)) {
      payload.put("invoice_amount_usd", invoiceAmountUsd);
      payload.put("source_reference", "inv-ref-" + sourceEventId);
    }
    return FixtureEnvelope.parse(
        "meterproof.cdc." + sourceKind.toLowerCase(), 0, offset, MAPPER.writeValueAsString(env));
  }

  private static void addMeta(
      ObjectNode sidecar,
      String receiptId,
      String providerId,
      String accountRef,
      String admittedAt,
      Integer revisionNumber,
      String invoiceImportId) {
    ObjectNode meta = ((ObjectNode) sidecar.get("receipt_metadata")).putObject(receiptId);
    if (providerId == null) {
      meta.putNull("provider_id");
    } else {
      meta.put("provider_id", providerId);
    }
    if (accountRef == null) {
      meta.putNull("provider_account_ref");
    } else {
      meta.put("provider_account_ref", accountRef);
    }
    meta.put("admitted_at", admittedAt);
    if (revisionNumber == null) {
      meta.putNull("revision_number");
    } else {
      meta.put("revision_number", revisionNumber);
    }
    if (invoiceImportId == null) {
      meta.putNull("invoice_import_id");
    } else {
      meta.put("invoice_import_id", invoiceImportId);
    }
  }

  @Test
  void sealedMemberObservedBeforeCutCountsDespiteLaterAdmission() throws Exception {
    ObjectNode sidecar = validSidecarNode();
    ObjectNode cases = (ObjectNode) sidecar.get("candidate_receipt_ids");
    cases.removeAll();
    cases.putArray("ADMISSION-EDGE").add("app-before-cut");
    ((ObjectNode) sidecar.get("candidate_source_exclusions")).putArray("ADMISSION-EDGE");
    addMeta(sidecar, "app-before-cut", "openrouter", "acct-1",
        "2026-12-04T03:39:32Z", null, null);
    ValidatedReceipt app = makeReceipt("app-before-cut", "app-event-before-cut", "APP",
        "request-1", "attempt-1", null, "2026-11-15T10:00:00Z",
        "2026-11-15T10:00:01Z", "APP_OBSERVED_SUCCESS", null, null, 1);
    CandidateResult result = CandidateEvaluator.evaluateCase("ADMISSION-EDGE", List.of(app),
        SidecarConfig.fromJson(signSidecar(sidecar)));
    assertEquals(1, result.facts().path("billable_units").asInt());
    assertEquals("0.05", result.facts().path("customer_charge_usd").asText());
  }

  @Test
  void equalTimeProviderRevisionsAndCrossPeriodAnchorAndHalfOpenAndUnresolved() throws Exception {
    ObjectNode sidecar = validSidecarNode();
    ObjectNode cases = (ObjectNode) sidecar.get("candidate_receipt_ids");
    cases.removeAll();
    ArrayNode ids = cases.putArray("CASE-D7");
    List<String> allIds =
        List.of(
            "app-anchor-late-id",
            "app-anchor-early-id",
            "app-timeout-unresolved",
            "prov-rev-1",
            "prov-rev-2",
            "app-prev-period",
            "prov-cross-period-in-nov",
            "prov-unlinked",
            "inv-ok",
            "inv-after-cut");
    allIds.forEach(ids::add);
    ((ObjectNode) sidecar.get("candidate_source_exclusions"))
        .removeAll()
        .putArray("CASE-D7")
        .add(
            "inv-ev-after-cut: first_observed_at 2026-12-03T00:00:00Z is after source cut"
                + " 2026-12-01T00:00:00Z");

    ((ObjectNode) sidecar.get("receipt_metadata")).removeAll();
    addMeta(sidecar, "app-anchor-late-id", null, null, "2026-11-15T10:00:01Z", null, null);
    addMeta(sidecar, "app-anchor-early-id", null, null, "2026-11-15T10:00:01Z", null, null);
    addMeta(sidecar, "app-timeout-unresolved", null, null, "2026-11-15T10:00:01Z", null, null);
    addMeta(sidecar, "prov-rev-1", "openrouter", "acct-1", "2026-11-15T10:00:05Z", 1, null);
    addMeta(sidecar, "prov-rev-2", "openrouter", "acct-1", "2026-11-15T10:00:05Z", 2, null);
    addMeta(sidecar, "app-prev-period", null, null, "2026-10-31T23:59:59Z", null, null);
    addMeta(
        sidecar,
        "prov-cross-period-in-nov",
        "openrouter",
        "acct-1",
        "2026-11-01T00:00:01Z",
        1,
        null);
    addMeta(sidecar, "prov-unlinked", "openrouter", "acct-1", "2026-11-10T00:00:01Z", 1, null);
    addMeta(sidecar, "inv-ok", null, null, "2026-11-20T00:00:00Z", null, "imp-1");
    addMeta(sidecar, "inv-after-cut", null, null, "2026-12-03T00:00:00Z", null, "imp-1");

    ObjectNode imp = ((ObjectNode) sidecar.get("invoice_imports")).putObject("imp-1");
    imp.put("invoice_import_id", "imp-1");
    imp.put("billing_period_id", "2026-11-01_UTC");
    imp.put("export_sha256", "d".repeat(64));
    imp.putObject("coverage_evidence").put("status", "COMPLETE");
    imp.putArray("expected_source_event_ids").add("inv-ev-ok").add("inv-ev-after-cut");

    SidecarConfig cfg = SidecarConfig.fromJson(signSidecar(sidecar));

    List<ValidatedReceipt> receipts =
        List.of(
            // Equal occurred_at/first_observed_at tie-broken by source_receipt_id
            makeReceipt(
                "app-anchor-late-id",
                "e1",
                "APP",
                "R-1",
                "att-1",
                null,
                "2026-11-15T10:00:00Z",
                "2026-11-15T10:00:01Z",
                "APP_OBSERVED_SUCCESS",
                null,
                null,
                1),
            makeReceipt(
                "app-anchor-early-id",
                "e2",
                "APP",
                "R-1",
                "att-1",
                null,
                "2026-11-15T10:00:00Z",
                "2026-11-15T10:00:01Z",
                "REQUEST_INTENT",
                null,
                null,
                2),
            // Timeout with no linked provider -> unresolved_items (never 0 cost)
            makeReceipt(
                "app-timeout-unresolved",
                "e3",
                "APP",
                "R-TIMEOUT",
                "att-timeout",
                null,
                "2026-11-15T10:00:00Z",
                "2026-11-15T10:00:01Z",
                "UNKNOWN_PROVIDER_OUTCOME",
                null,
                null,
                3),
            // Equal first_observed_at provider revisions: rev 2 wins over rev 1
            makeReceipt(
                "prov-rev-1",
                "e4",
                "PROVIDER",
                "R-1",
                "att-1",
                "gen-1",
                "2026-11-15T10:00:00Z",
                "2026-11-15T10:00:05Z",
                "PROVIDER_CONFIRMED_BILLED",
                "0.0100",
                null,
                4),
            makeReceipt(
                "prov-rev-2",
                "e5",
                "PROVIDER",
                "R-1",
                "att-1",
                "gen-1",
                "2026-11-15T10:00:00Z",
                "2026-11-15T10:00:05Z",
                "PROVIDER_CONFIRMED_BILLED",
                "0.0250",
                null,
                5),
            // Cross-period: APP anchor in October -> linked provider in Nov moves to Oct (filtered
            // out)
            makeReceipt(
                "app-prev-period",
                "e6",
                "APP",
                "R-OCT",
                "att-oct",
                null,
                "2026-10-31T23:59:59Z",
                "2026-10-31T23:59:59Z",
                "APP_OBSERVED_SUCCESS",
                null,
                null,
                6),
            makeReceipt(
                "prov-cross-period-in-nov",
                "e7",
                "PROVIDER",
                "R-OCT",
                "att-oct",
                "gen-oct",
                "2026-11-01T00:00:00Z",
                "2026-11-01T00:00:01Z",
                "PROVIDER_CONFIRMED_BILLED",
                "0.9900",
                null,
                7),
            // Unlinked in-period provider -> unattributed_known_spend_usd
            makeReceipt(
                "prov-unlinked",
                "e8",
                "PROVIDER",
                null,
                null,
                "gen-unlinked",
                "2026-11-10T00:00:00Z",
                "2026-11-10T00:00:01Z",
                "PROVIDER_CONFIRMED_BILLED",
                "0.0040",
                null,
                8),
            // Invoice inside period & after cut (half-open boundary test too)
            makeReceipt(
                "inv-ok",
                "inv-ev-ok",
                "INVOICE",
                null,
                null,
                null,
                "2026-11-20T00:00:00Z",
                "2026-11-20T00:00:00Z",
                "INVOICE_OBSERVED",
                null,
                "0.05",
                9),
            makeReceipt(
                "inv-after-cut",
                "inv-ev-after-cut",
                "INVOICE",
                null,
                null,
                null,
                "2026-11-30T23:59:59Z",
                "2026-12-03T00:00:00Z",
                "INVOICE_OBSERVED",
                null,
                "0.02",
                10));

    CandidateResult result = CandidateEvaluator.evaluateCase("CASE-D7", receipts, cfg);
    assertEquals(1, result.billableUnits());
    assertEquals("0.05", result.customerChargeUsd());
    assertEquals(
        0, new BigDecimal("0.0290").compareTo(new BigDecimal(result.knownProviderSpendUsd())));
    assertEquals(
        0, new BigDecimal("0.0040").compareTo(new BigDecimal(result.unattributedKnownSpendUsd())));
    assertEquals(List.of("gen-1", "gen-unlinked"), result.providerGenerationIdsCounted());
    assertEquals(List.of(
        "UNLINKED_PROVIDER_EVIDENCE: provider openrouter, account acct-1, generation gen-unlinked",
        "att-timeout: UNKNOWN_PROVIDER_OUTCOME with no linked provider receipt"), result.unresolvedItems());
    assertEquals(1, result.sourceExclusions().size());
    assertEquals(List.of("inv-ev-ok"), result.countedInvoiceSourceEventIds());
    assertEquals(0, new BigDecimal("0.05").compareTo(new BigDecimal(result.invoiceAmountUsd())));
    assertEquals(0, new BigDecimal("0.00").compareTo(new BigDecimal(result.invoiceDelta())));
  }

  @Test
  void emptyProviderScopeAndNoProviderReceiptsEmitsNullSpend() throws Exception {
    ObjectNode sidecar = validSidecarNode();
    ObjectNode cases = (ObjectNode) sidecar.get("candidate_receipt_ids");
    cases.removeAll();
    cases.putArray("APP-ONLY-SCOPE").add("app-only-1");
    ((ObjectNode) sidecar.get("candidate_source_exclusions")).putArray("APP-ONLY-SCOPE");
    addMeta(sidecar, "app-only-1", "openrouter", "acct-1",
        "2026-12-04T03:39:32Z", null, null);
    ValidatedReceipt app = makeReceipt("app-only-1", "ev-app-only-1", "APP",
        "req-app-only", "att-app-only", null, "2026-11-15T10:00:00Z",
        "2026-11-15T10:00:01Z", "APP_OBSERVED_SUCCESS", null, null, 1);
    CandidateResult result = CandidateEvaluator.evaluateCase("APP-ONLY-SCOPE", List.of(app),
        SidecarConfig.fromJson(signSidecar(sidecar)));
    assertTrue(result.facts().has("known_provider_spend_usd"));
    assertTrue(result.facts().get("known_provider_spend_usd").isNull());
    assertFalse(result.facts().has("unattributed_known_spend_usd"));
    assertFalse(result.facts().has("provider_generation_ids_counted"));

    ObjectNode emptyScope = sidecar.putObject("external_provider_scope");
    emptyScope.putArray("expected_generation_ids");
    emptyScope.putArray("expected_attempt_ids");
    emptyScope.putArray("unknown_attempt_ids");
    emptyScope.putArray("expected_logical_ids");
    emptyScope.putArray("provider_receipt_ids");
    emptyScope.putArray("expected_receipt_ids");
    ValidatedReceipt unknownApp = makeReceipt("app-only-1", "ev-app-only-1", "APP",
        "req-app-only", "att-app-only", null, "2026-11-15T10:00:00Z",
        "2026-11-15T10:00:01Z", "UNKNOWN_PROVIDER_OUTCOME", null, null, 2);
    CandidateResult unknownResult = CandidateEvaluator.evaluateCase("APP-ONLY-SCOPE",
        List.of(unknownApp), SidecarConfig.fromJson(signSidecar(sidecar)));
    assertTrue(unknownResult.facts().has("known_provider_spend_usd"));
    assertTrue(unknownResult.facts().get("known_provider_spend_usd").isNull());
    assertFalse(unknownResult.facts().has("unattributed_known_spend_usd"));
    assertFalse(unknownResult.facts().has("provider_generation_ids_counted"));

    ObjectNode binding = emptyScope.putArray("provider_account_bindings").addObject();
    binding.put("provider_id", "openrouter");
    binding.put("provider_account_ref", "acct-1");
    CandidateResult scopedResult = CandidateEvaluator.evaluateCase("APP-ONLY-SCOPE",
        List.of(app), SidecarConfig.fromJson(signSidecar(sidecar)));
    assertEquals("0.000000000000", scopedResult.facts().get("known_provider_spend_usd").asText());
    assertEquals("0.000000000000", scopedResult.facts().get("unattributed_known_spend_usd").asText());
    assertEquals(0, scopedResult.facts().get("provider_generation_ids_counted").size());
  }

  @Test
  void postCutAppReceiptEmitsCanonicalSourceExclusion() throws Exception {
    ObjectNode sidecar = validSidecarNode();
    ObjectNode cases = (ObjectNode) sidecar.get("candidate_receipt_ids");
    cases.removeAll();
    cases.putArray("POSTCUT-APP").add("app-postcut-1");
    ((ObjectNode) sidecar.get("candidate_source_exclusions")).putArray("POSTCUT-APP");
    addMeta(sidecar, "app-postcut-1", "openrouter", "acct-1",
        "2026-12-03T00:00:01Z", null, null);
    ValidatedReceipt postcutApp = makeReceipt("app-postcut-1", "ev-app-postcut-1", "APP",
        "req-postcut", "att-postcut", null, "2026-11-20T00:00:00Z",
        "2026-12-03T00:00:00Z", "APP_OBSERVED_SUCCESS", null, null, 1);
    CandidateResult result = CandidateEvaluator.evaluateCase("POSTCUT-APP", List.of(postcutApp),
        SidecarConfig.fromJson(signSidecar(sidecar)));
    assertEquals(
        List.of("ev-app-postcut-1: first_observed_at 2026-12-03T00:00:00Z is after source cut 2026-12-01T00:00:00Z"),
        result.sourceExclusions());
  }
}
