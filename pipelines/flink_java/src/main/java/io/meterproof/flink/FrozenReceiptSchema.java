package io.meterproof.flink;

import com.fasterxml.jackson.databind.JsonNode;
import java.time.OffsetDateTime;

/** Evaluates the keywords used by the frozen source_receipt.v1 schema, loaded unchanged. */
final class FrozenReceiptSchema {
  static boolean valid(JsonNode value, JsonNode schema) {
    if (schema.has("const") && !value.equals(schema.get("const"))) return false;
    if (schema.has("enum")) {
      boolean found = false;
      for (JsonNode option : schema.get("enum")) found |= value.equals(option);
      if (!found) return false;
    }
    if (schema.has("type")) {
      boolean match = false;
      JsonNode types = schema.get("type");
      if (types.isArray()) {
        for (JsonNode type : types) match |= type(value, type.asText());
      } else match = type(value, types.asText());
      if (!match) return false;
    }
    if (value.isTextual()) {
      if (value.textValue().length() < schema.path("minLength").asInt(0)) return false;
      if (schema.has("pattern") && !value.textValue().matches(schema.get("pattern").asText()))
        return false;
      if ("date-time".equals(schema.path("format").asText()))
        try {
          OffsetDateTime.parse(value.textValue());
        } catch (Exception e) {
          return false;
        }
    }
    if (value.isObject()) {
      for (JsonNode key : schema.path("required")) if (!value.has(key.asText())) return false;
      var keys = value.fieldNames();
      while (keys.hasNext()) {
        String key = keys.next();
        JsonNode property = schema.path("properties").get(key);
        if (property != null && !valid(value.get(key), property)) return false;
        if (property == null
            && schema.has("additionalProperties")
            && !schema.get("additionalProperties").asBoolean()) return false;
      }
    }
    for (JsonNode child : schema.path("allOf")) if (!valid(value, child)) return false;
    if (schema.has("oneOf")) {
      int matches = 0;
      for (JsonNode child : schema.get("oneOf")) if (valid(value, child)) matches++;
      if (matches != 1) return false;
    }
    if (schema.has("not") && valid(value, schema.get("not"))) return false;
    if (schema.has("if")
        && valid(value, schema.get("if"))
        && schema.has("then")
        && !valid(value, schema.get("then"))) return false;
    return true;
  }

  private static boolean type(JsonNode n, String type) {
    return switch (type) {
      case "object" -> n.isObject();
      case "string" -> n.isTextual();
      case "null" -> n.isNull();
      case "integer" -> n.isIntegralNumber();
      default ->
          throw new IllegalArgumentException("unsupported frozen schema keyword type " + type);
    };
  }
}
