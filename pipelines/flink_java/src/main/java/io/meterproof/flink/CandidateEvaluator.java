package io.meterproof.flink;

import com.fasterxml.jackson.databind.*;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.math.*;
import java.time.Instant;
import java.util.*;

/** Independent implementation of DOMAIN_SPEC D3-D7 and stream addendum temporal rules. */
public final class CandidateEvaluator {
  private static Instant at(ValidatedReceipt r, String field) {
    return Instant.parse(r.field(field));
  }

  private static boolean inPeriod(Instant instant, SidecarConfig cfg) {
    return !instant.isBefore(
            Instant.parse(cfg.root().path("billing_period").path("start").asText()))
        && instant.isBefore(Instant.parse(cfg.root().path("billing_period").path("end").asText()));
  }

  private static int revisionCompare(ValidatedReceipt a, ValidatedReceipt b, SidecarConfig cfg) {
    int compare = at(a, "first_observed_at").compareTo(at(b, "first_observed_at"));
    return compare != 0
        ? compare
        : Integer.compare(
            cfg.meta(a.sourceReceiptId()).path("revision_number").asInt(),
            cfg.meta(b.sourceReceiptId()).path("revision_number").asInt());
  }

  public static CandidateResult evaluateCase(
      String caseId, List<ValidatedReceipt> raw, SidecarConfig cfg) {
    var unique = admitted(caseId, raw, cfg);
    var selected = select(unique, cfg);
    var evaluation = new Evaluation(caseId, cfg, raw, unique, selected);
    evaluation.providers();
    evaluation.appAndInvoice();
    return evaluation.finish();
  }

  private static Map<String, ValidatedReceipt> admitted(
      String caseId, List<ValidatedReceipt> raw, SidecarConfig cfg) {
    Set<String> members = new HashSet<>();
    cfg.root().path("candidate_receipt_ids").path(caseId).forEach(id -> members.add(id.asText()));
    Instant cut = Instant.parse(cfg.root().path("as_known_at").asText());
    Map<String, ValidatedReceipt> unique = new TreeMap<>();
    for (ValidatedReceipt r : raw) {
      if (!members.contains(r.sourceReceiptId())) continue;
      JsonSupport.require(cfg.tenantId().equals(r.field("tenant_id")), "tenant differs");
      JsonNode meta = cfg.meta(r.sourceReceiptId());
      JsonSupport.require(meta.hasNonNull("admitted_at"), "missing metadata");
      // The seal proves admission; v1 knowledge membership uses first_observed_at only.
      if (at(r, "first_observed_at").isAfter(cut)) continue;
      ValidatedReceipt previous = unique.putIfAbsent(r.identity(), r);
      if (previous != null)
        JsonSupport.require(previous.payload().equals(r.payload()), "payload conflict");
    }
    return unique;
  }

  private record Selection(
      Map<String, ValidatedReceipt> anchors, Map<String, ValidatedReceipt> providers) {}

  private static Selection select(Map<String, ValidatedReceipt> unique, SidecarConfig cfg) {
    Map<String, ValidatedReceipt> anchors = new HashMap<>(), providers = new TreeMap<>();
    Comparator<ValidatedReceipt> anchorOrder =
        Comparator.comparing((ValidatedReceipt r) -> at(r, "occurred_at"))
            .thenComparing(r -> at(r, "first_observed_at"))
            .thenComparing(ValidatedReceipt::sourceReceiptId);
    for (ValidatedReceipt r : unique.values()) {
      if ("APP".equals(r.field("source_kind")))
        anchors.merge(
            r.field("logical_request_id"), r, (a, b) -> anchorOrder.compare(a, b) <= 0 ? a : b);
      if ("PROVIDER".equals(r.field("source_kind"))) {
        JsonNode meta = cfg.meta(r.sourceReceiptId());
        JsonSupport.require(
            meta.hasNonNull("provider_id")
                && meta.hasNonNull("provider_account_ref")
                && meta.path("revision_number").asInt() > 0,
            "missing provider binding/revision");
        String key =
            JsonSupport.canonical(
                JsonSupport.JSON.valueToTree(
                    List.of(
                        meta.path("provider_id").asText(),
                        meta.path("provider_account_ref").asText(),
                        r.field("provider_generation_id"))));
        providers.merge(key, r, (a, b) -> revisionCompare(a, b, cfg) >= 0 ? a : b);
      }
    }
    return new Selection(anchors, providers);
  }

  private static final class Evaluation {
    private final String caseId;
    private final SidecarConfig cfg;
    private final List<ValidatedReceipt> raw;
    private final Map<String, ValidatedReceipt> unique, anchors, providers;
    Set<String> successes = new TreeSet<>(),
        resolvedAttempts = new HashSet<>(),
        generations = new TreeSet<>(),
        unresolved = new TreeSet<>(),
        invoiceIds = new TreeSet<>();
    BigDecimal spend = BigDecimal.ZERO, unattributed = BigDecimal.ZERO, invoice = BigDecimal.ZERO;
    boolean invoiceSeen = false;

    Evaluation(
        String caseId,
        SidecarConfig cfg,
        List<ValidatedReceipt> raw,
        Map<String, ValidatedReceipt> unique,
        Selection selection) {
      this.caseId = caseId;
      this.cfg = cfg;
      this.raw = raw;
      this.unique = unique;
      this.anchors = selection.anchors();
      this.providers = selection.providers();
    }

    void providers() {
      for (ValidatedReceipt r : providers.values()) {
        String logical = r.field("logical_request_id"), attempt = r.field("provider_attempt_id");
        if (logical == null) {
          ValidatedReceipt correlated = correlatedApp(r);
          if (correlated != null) {
            logical = correlated.field("logical_request_id");
            attempt = correlated.field("provider_attempt_id");
          }
        }
        if (attempt != null) resolvedAttempts.add(attempt);
        ValidatedReceipt anchor = logical == null ? null : anchors.get(logical);
        if (logical != null && anchor == null) {
          unresolved.add("missing_app_anchor:" + logical);
          continue;
        }
        Instant effective = anchor == null ? at(r, "occurred_at") : at(anchor, "occurred_at");
        if (!inPeriod(effective, cfg)) continue;
        if (logical == null) {
          JsonNode meta = cfg.meta(r.sourceReceiptId());
          unresolved.add("UNLINKED_PROVIDER_EVIDENCE: provider " + meta.path("provider_id").asText()
              + ", account " + meta.path("provider_account_ref").asText()
              + ", generation " + r.field("provider_generation_id"));
        }
        if ("PROVIDER_CONFIRMED_BILLED".equals(r.field("outcome"))) {
          BigDecimal amount = new BigDecimal(r.field("known_provider_cost_usd"));
          spend = spend.add(amount);
          generations.add(r.field("provider_generation_id"));
          if (logical == null) unattributed = unattributed.add(amount);
        }
      }
    }

    private ValidatedReceipt correlatedApp(ValidatedReceipt provider) {
      JsonNode binding = cfg.meta(provider.sourceReceiptId());
      for (ValidatedReceipt app : unique.values()) {
        if (!"APP".equals(app.field("source_kind"))
            || !Objects.equals(provider.field("provider_generation_id"), app.field("provider_generation_id")))
          continue;
        JsonNode appBinding = cfg.meta(app.sourceReceiptId());
        if (binding.path("provider_id").equals(appBinding.path("provider_id"))
            && binding.path("provider_account_ref").equals(appBinding.path("provider_account_ref")))
          return app;
      }
      return null;
    }

    void appAndInvoice() {
      for (ValidatedReceipt r : unique.values()) {
        if ("APP".equals(r.field("source_kind"))) {
          if (!inPeriod(at(r, "occurred_at"), cfg)) continue;
          if ("APP_OBSERVED_SUCCESS".equals(r.field("outcome")))
            successes.add(r.field("logical_request_id"));
          if ("UNKNOWN_PROVIDER_OUTCOME".equals(r.field("outcome"))
              && !resolvedAttempts.contains(r.field("provider_attempt_id")))
            unresolved.add(r.field("provider_attempt_id") + ": UNKNOWN_PROVIDER_OUTCOME "
                + (r.field("provider_generation_id") == null
                    ? "with no linked provider receipt"
                    : "with provider_generation_id " + r.field("provider_generation_id")
                        + " but no linked provider receipt; cost is not inferred"));
        }
        if ("INVOICE".equals(r.field("source_kind")) && inPeriod(at(r, "occurred_at"), cfg)) {
          invoice = invoice.add(new BigDecimal(r.field("invoice_amount_usd")));
          invoiceSeen = true;
          invoiceIds.add(r.field("source_event_id"));
        }
      }
    }

    CandidateResult finish() {
      BigDecimal charge =
          new BigDecimal(cfg.root().path("price_policy").path("unit_price_usd").asText())
              .multiply(BigDecimal.valueOf(successes.size()))
              .setScale(2, RoundingMode.HALF_EVEN);
      boolean hasProviderScope =
          cfg.hasExternalProviderScope()
              || unique.values().stream()
                  .anyMatch(r -> "PROVIDER".equals(r.field("source_kind")));
      ObjectNode facts = JsonSupport.JSON.createObjectNode();
      facts.put("billable_units", successes.size());
      facts.put("customer_charge_usd", charge.toPlainString());
      if (hasProviderScope) {
        facts.put("known_provider_spend_usd", spend.setScale(12).toPlainString());
        facts.put("unattributed_known_spend_usd", unattributed.setScale(12).toPlainString());
        facts.set("provider_generation_ids_counted", JsonSupport.JSON.valueToTree(generations));
      } else {
        facts.putNull("known_provider_spend_usd");
      }
      if (invoiceSeen) {
        facts.put("invoice_amount_usd", invoice.setScale(12).toPlainString());
        facts.put("invoice_delta", invoice.subtract(charge).setScale(12).toPlainString());
      } else {
        facts.putNull("invoice_amount_usd");
        facts.putNull("invoice_delta");
      }
      facts.set("unresolved_items", JsonSupport.JSON.valueToTree(unresolved));
      facts.set("counted_invoice_source_event_ids", JsonSupport.JSON.valueToTree(invoiceIds));
      Set<String> exclusions = new TreeSet<>();
      cfg.root().path("candidate_source_exclusions").path(caseId)
          .forEach(item -> exclusions.add(item.asText()));
      Set<String> members = new HashSet<>();
      cfg.root().path("candidate_receipt_ids").path(caseId)
          .forEach(id -> members.add(id.asText()));
      Instant cut = Instant.parse(cfg.root().path("as_known_at").asText());
      String cutText = cut.toString();
      for (ValidatedReceipt r : raw) {
        if (members.contains(r.sourceReceiptId()) && at(r, "first_observed_at").isAfter(cut)) {
          exclusions.add(r.field("source_event_id") + ": first_observed_at "
              + r.field("first_observed_at") + " is after source cut " + cutText);
        }
      }
      facts.set("source_exclusions", JsonSupport.JSON.valueToTree(exclusions));
      return new CandidateResult(facts, unique.size());
    }
  }
}
