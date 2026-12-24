package io.meterproof.flink;

import com.fasterxml.jackson.databind.JsonNode;
import java.util.List;

public record CandidateResult(JsonNode facts, int appliedEventCount) {
  public int billableUnits() {
    return facts.path("billable_units").asInt();
  }

  public String customerChargeUsd() {
    return facts.path("customer_charge_usd").asText();
  }

  public String knownProviderSpendUsd() {
    return facts.path("known_provider_spend_usd").asText();
  }

  public String unattributedKnownSpendUsd() {
    return facts.path("unattributed_known_spend_usd").asText();
  }

  public String invoiceAmountUsd() {
    return facts.path("invoice_amount_usd").isNull()
        ? null
        : facts.path("invoice_amount_usd").asText();
  }

  public String invoiceDelta() {
    return facts.path("invoice_delta").isNull() ? null : facts.path("invoice_delta").asText();
  }

  private List<String> strings(String key) {
    return JsonSupport.JSON.convertValue(
        facts.path(key), new com.fasterxml.jackson.core.type.TypeReference<List<String>>() {});
  }

  public List<String> providerGenerationIdsCounted() {
    return strings("provider_generation_ids_counted");
  }

  public List<String> unresolvedItems() {
    return strings("unresolved_items");
  }

  public List<String> sourceExclusions() {
    return strings("source_exclusions");
  }

  public List<String> countedInvoiceSourceEventIds() {
    return strings("counted_invoice_source_event_ids");
  }

  public String candidateSha256() {
    return JsonSupport.sha(JsonSupport.canonical(facts));
  }
}
