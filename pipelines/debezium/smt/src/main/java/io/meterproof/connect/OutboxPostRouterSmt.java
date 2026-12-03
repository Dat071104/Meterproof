package io.meterproof.connect;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.util.LinkedHashMap;
import java.util.Map;
import org.apache.kafka.common.config.ConfigDef;
import org.apache.kafka.connect.connector.ConnectRecord;
import org.apache.kafka.connect.errors.DataException;
import org.apache.kafka.connect.header.Header;
import org.apache.kafka.connect.header.Headers;
import org.apache.kafka.connect.transforms.Transformation;

/**
 * Packaging-only post-router SMT for meterproof.outbox_events.
 *
 * <p>Maps ADR-005 source_kind values to versioned topics, constructs composite ADR-005 Kafka keys,
 * and wraps the untouched receipt payload inside a transport envelope carrying Debezium provenance.
 */
public class OutboxPostRouterSmt<R extends ConnectRecord<R>> implements Transformation<R> {
    private static final ObjectMapper MAPPER = new ObjectMapper();
    private static final TypeReference<LinkedHashMap<String, Object>> MAP_TYPE =
            new TypeReference<>() {};
    private static final Map<String, String> TOPIC_BY_SOURCE_KIND =
            Map.of(
                    "APP", "meterproof.app.events.v1",
                    "PROVIDER", "meterproof.provider.observations.v1",
                    "INVOICE", "meterproof.invoice.observations.v1");

    @Override
    public R apply(R record) {
        if (record == null || record.value() == null) {
            return null;
        }
        if (record.topic() != null && record.topic().startsWith("__debezium-heartbeat")) {
            return record;
        }
        Headers headers = record.headers();
        String tenantId = requireHeaderString(headers, "mp_tenant_id");
        String sourceKind = requireHeaderString(headers, "mp_source_kind");
        String sourceEventId = requireHeaderString(headers, "mp_source_event_id");
        String payloadSha256 = requireHeaderString(headers, "mp_payload_sha256");
        String invoiceImportId = optionalHeaderString(headers, "mp_invoice_import_id");
        String eventType = optionalHeaderString(headers, "mp_event_type");
        if (eventType == null) {
            eventType = optionalHeaderString(headers, "eventType");
        }

        String targetTopic = TOPIC_BY_SOURCE_KIND.get(sourceKind);
        if (targetTopic == null) {
            throw new DataException("Unsupported source_kind for ADR-005 routing: " + sourceKind);
        }

        Map<String, Object> payloadMap = parsePayload(record.value());
        Map<String, Object> keyMap = buildAdr005Key(tenantId, sourceKind, sourceEventId, payloadMap);

        Map<String, Object> sourceIdentity = new LinkedHashMap<>();
        sourceIdentity.put("tenant_id", tenantId);
        sourceIdentity.put("source_kind", sourceKind);
        sourceIdentity.put("source_event_id", sourceEventId);
        sourceIdentity.put("event_type", eventType);
        sourceIdentity.put("payload_sha256", payloadSha256);
        sourceIdentity.put("invoice_import_id", invoiceImportId);

        Map<String, Object> debeziumMeta = new LinkedHashMap<>();
        debeziumMeta.put("op", requireHeaderString(headers, OutboxPreRouterSmt.HDR_OP));
        debeziumMeta.put("snapshot", optionalHeaderString(headers, OutboxPreRouterSmt.HDR_SNAPSHOT));
        debeziumMeta.put("lsn", optionalHeaderLong(headers, OutboxPreRouterSmt.HDR_LSN));
        debeziumMeta.put(
                "lsn_provenance",
                requireHeaderString(headers, OutboxPreRouterSmt.HDR_LSN_PROVENANCE));
        debeziumMeta.put("tx_id", optionalHeaderLong(headers, OutboxPreRouterSmt.HDR_TXID));
        debeziumMeta.put(
                "tx_id_provenance",
                requireHeaderString(headers, OutboxPreRouterSmt.HDR_TXID_PROVENANCE));
        debeziumMeta.put("ts_ms", optionalHeaderLong(headers, OutboxPreRouterSmt.HDR_TS_MS));

        Map<String, Object> envelope = new LinkedHashMap<>();
        envelope.put("envelope_schema", "meterproof.cdc.transport.v1");
        envelope.put("source_identity", sourceIdentity);
        envelope.put("debezium", debeziumMeta);
        envelope.put("payload", payloadMap);

        return record.newRecord(
                targetTopic,
                null,
                null,
                keyMap,
                null,
                envelope,
                record.timestamp(),
                headers);
    }

    private static Map<String, Object> parsePayload(Object value) {
        if (!(value instanceof String jsonText)) {
            throw new DataException(
                    "Expected JSON string payload from EventRouter with table.expand.json.payload=false");
        }
        try {
            return MAPPER.readValue(jsonText, MAP_TYPE);
        } catch (IOException exc) {
            throw new DataException("Failed to parse outbox payload JSON", exc);
        }
    }

    private static Map<String, Object> buildAdr005Key(
            String tenantId,
            String sourceKind,
            String sourceEventId,
            Map<String, Object> payload) {
        Map<String, Object> key = new LinkedHashMap<>();
        key.put("tenant_id", tenantId);
        switch (sourceKind) {
            case "APP" -> {
                String logicalRequestId = requirePayloadString(payload, "logical_request_id");
                key.put("logical_request_id", logicalRequestId);
            }
            case "PROVIDER" -> key.put("source_event_id", sourceEventId);
            case "INVOICE" -> {
                String billingPeriodId = requirePayloadString(payload, "billing_period_id");
                key.put("billing_period_id", billingPeriodId);
                key.put("source_event_id", sourceEventId);
            }
            default -> throw new DataException("Unsupported source_kind: " + sourceKind);
        }
        return key;
    }

    private static String requirePayloadString(Map<String, Object> payload, String key) {
        Object val = payload.get(key);
        if (!(val instanceof String text) || text.isEmpty()) {
            throw new DataException("Missing required payload key field: " + key);
        }
        return text;
    }

    private static String requireHeaderString(Headers headers, String name) {
        String val = optionalHeaderString(headers, name);
        if (val == null || val.isEmpty()) {
            throw new DataException("Missing required header: " + name);
        }
        return val;
    }

    private static String optionalHeaderString(Headers headers, String name) {
        Header header = headers.lastWithName(name);
        if (header == null || header.value() == null) {
            return null;
        }
        return header.value().toString();
    }

    private static Long optionalHeaderLong(Headers headers, String name) {
        Header header = headers.lastWithName(name);
        if (header == null || header.value() == null) {
            return null;
        }
        Object val = header.value();
        if (val instanceof Number number) {
            return number.longValue();
        }
        throw new DataException("Expected numeric header " + name);
    }

    @Override
    public ConfigDef config() {
        return new ConfigDef();
    }

    @Override
    public void close() {}

    @Override
    public void configure(Map<String, ?> configs) {}
}
