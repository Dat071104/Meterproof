package io.meterproof.flink;

import com.fasterxml.jackson.databind.*;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.time.Instant;
import java.util.*;

public record SidecarConfig(JsonNode root) implements java.io.Serializable {
  private static final Set<String> FIELDS =
      Set.of(
          "schema",
          "execution_id",
          "descriptor_sha256",
          "source_manifest_sha256",
          "tenant_id",
          "origin",
          "billing_period",
          "as_known_at",
          "price_policy",
          "candidate_receipt_ids",
          "candidate_source_exclusions",
          "receipt_metadata",
          "invoice_imports",
          "sidecar_sha256");

  private static final Set<String> OPTIONAL_FIELDS = Set.of("external_provider_scope");

  public static SidecarConfig fromJson(String raw) {
    try {
      ObjectNode node = (ObjectNode) JsonSupport.JSON.readTree(raw);
      validateShapeAndHash(node);
      validateScopeAndPolicy(node);
      for (JsonNode ids : node.path("candidate_receipt_ids"))
        for (JsonNode id : ids) {
          JsonNode meta = node.path("receipt_metadata").path(id.asText());
          if (!meta.hasNonNull("admitted_at"))
            throw new SidecarValidationException("missing admission metadata");
          Instant.parse(meta.path("admitted_at").asText());
        }
      return new SidecarConfig(node);
    } catch (SidecarValidationException e) {
      throw e;
    } catch (Exception e) {
      throw new SidecarValidationException(e.toString());
    }
  }

  private static void validateShapeAndHash(ObjectNode node) {
    node.fieldNames()
        .forEachRemaining(
            k -> {
              if (!FIELDS.contains(k) && !OPTIONAL_FIELDS.contains(k))
                throw new SidecarValidationException("undeclared sidecar field: " + k);
            });
    for (String k : FIELDS)
      if (!node.hasNonNull(k)) throw new SidecarValidationException("missing " + k);
    String digest = node.remove("sidecar_sha256").asText();
    if (!digest.equals(JsonSupport.sha(JsonSupport.canonical(node))))
      throw new SidecarValidationException("sidecar digest differs");
    node.put("sidecar_sha256", digest);
  }

  private static void validateScopeAndPolicy(ObjectNode node) {
    if (!"meterproof.p4.flink-sidecar.v1".equals(node.path("schema").asText()))
      throw new SidecarValidationException("unknown sidecar schema");
    if (!Set.of("SYNTHETIC", "SANDBOX").contains(node.path("origin").asText()))
      throw new SidecarValidationException("lab origin required");
    Instant.parse(node.path("as_known_at").asText());
    JsonNode policy = node.path("price_policy");
    if (!"USD".equals(policy.path("currency").asText())
        || !"ROUND_HALF_EVEN".equals(policy.path("rounding_mode").asText())
        || !policy.path("unit_price_usd").asText().matches("(0|[1-9][0-9]{0,11})(\\.[0-9]{1,12})?"))
      throw new SidecarValidationException("unsupported price policy");
    if (!Instant.parse(node.path("billing_period").path("start").asText())
        .isBefore(Instant.parse(node.path("billing_period").path("end").asText())))
      throw new SidecarValidationException("invalid period");
    if (!node.path("candidate_receipt_ids").isObject()
        || node.path("candidate_receipt_ids").isEmpty())
      throw new SidecarValidationException("case membership missing");
    if (!node.path("descriptor_sha256").asText().matches("[0-9a-f]{64}")
        || !node.path("source_manifest_sha256").asText().matches("[0-9a-f]{64}"))
      throw new SidecarValidationException("invalid digest");
    if (node.has("external_provider_scope")) {
      JsonNode scope = node.get("external_provider_scope");
      if (!scope.isObject()) {
        throw new SidecarValidationException("external_provider_scope must be an object");
      }
      scope
          .fields()
          .forEachRemaining(
              entry -> {
                if (!entry.getValue().isArray()) {
                  throw new SidecarValidationException(
                      "external_provider_scope entries must be arrays");
                }
                entry
                    .getValue()
                    .forEach(
                        item -> {
                          if (!item.isTextual() && !item.isObject()) {
                            throw new SidecarValidationException(
                                "external_provider_scope items must be strings or objects");
                          }
                        });
              });
    }
  }

  public boolean hasExternalProviderScope() {
    JsonNode scope = root.path("external_provider_scope");
    if (!scope.isObject()) {
      return false;
    }
    var fields = scope.fields();
    while (fields.hasNext()) {
      JsonNode items = fields.next().getValue();
      if (items.isArray() && !items.isEmpty()) {
        return true;
      }
    }
    return false;
  }

  public String tenantId() {
    return root.path("tenant_id").asText();
  }

  public JsonNode meta(String receiptId) {
    return root.path("receipt_metadata").path(receiptId);
  }

  public List<String> caseIds() {
    List<String> out = new ArrayList<>();
    root.path("candidate_receipt_ids").fieldNames().forEachRemaining(out::add);
    Collections.sort(out);
    return out;
  }
}
