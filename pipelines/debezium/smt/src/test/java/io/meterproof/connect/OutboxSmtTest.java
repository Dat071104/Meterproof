package io.meterproof.connect;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.Map;
import org.apache.kafka.connect.data.Schema;
import org.apache.kafka.connect.data.SchemaBuilder;
import org.apache.kafka.connect.data.Struct;
import org.apache.kafka.connect.errors.DataException;
import org.apache.kafka.connect.header.ConnectHeaders;
import org.apache.kafka.connect.source.SourceRecord;
import org.junit.jupiter.api.Test;

class OutboxSmtTest {
    private static final Schema SOURCE_SCHEMA =
            SchemaBuilder.struct()
                    .field("snapshot", Schema.OPTIONAL_STRING_SCHEMA)
                    .field("lsn", Schema.OPTIONAL_INT64_SCHEMA)
                    .field("txId", Schema.OPTIONAL_INT64_SCHEMA)
                    .field("ts_ms", Schema.OPTIONAL_INT64_SCHEMA)
                    .build();

    private static final Schema ENVELOPE_SCHEMA =
            SchemaBuilder.struct()
                    .field("op", Schema.STRING_SCHEMA)
                    .field("source", SOURCE_SCHEMA)
                    .build();

    @Test
    void preRouterFiltersUpdatesAndPreservesSnapshotNullProvenance() {
        OutboxPreRouterSmt<SourceRecord> pre = new OutboxPreRouterSmt<>();

        Struct updateEnvelope =
                new Struct(ENVELOPE_SCHEMA)
                        .put("op", "u")
                        .put(
                                "source",
                                new Struct(SOURCE_SCHEMA)
                                        .put("snapshot", "false")
                                        .put("lsn", 100L)
                                        .put("txId", 42L)
                                        .put("ts_ms", 1000L));
        SourceRecord updateRecord =
                new SourceRecord(null, null, "db.meterproof.outbox_events", null, ENVELOPE_SCHEMA, updateEnvelope);
        assertNull(pre.apply(updateRecord));

        Struct snapEnvelope =
                new Struct(ENVELOPE_SCHEMA)
                        .put("op", "r")
                        .put(
                                "source",
                                new Struct(SOURCE_SCHEMA)
                                        .put("snapshot", "true")
                                        .put("lsn", 200L)
                                        .put("txId", null)
                                        .put("ts_ms", 2000L));
        SourceRecord snapRecord =
                new SourceRecord(null, null, "db.meterproof.outbox_events", null, ENVELOPE_SCHEMA, snapEnvelope);
        SourceRecord out = pre.apply(snapRecord);
        assertEquals("r", out.headers().lastWithName(OutboxPreRouterSmt.HDR_OP).value());
        assertEquals("true", out.headers().lastWithName(OutboxPreRouterSmt.HDR_SNAPSHOT).value());
        assertEquals(200L, out.headers().lastWithName(OutboxPreRouterSmt.HDR_LSN).value());
        assertNull(out.headers().lastWithName(OutboxPreRouterSmt.HDR_TXID).value());
        assertEquals(
                "unavailable_in_snapshot",
                out.headers().lastWithName(OutboxPreRouterSmt.HDR_TXID_PROVENANCE).value());

        Schema heartbeatSchema = SchemaBuilder.struct().field("ts_ms", Schema.INT64_SCHEMA).build();
        SourceRecord heartbeat =
                new SourceRecord(
                        null,
                        null,
                        "__debezium-heartbeat.meterproof_cdc",
                        null,
                        heartbeatSchema,
                        new Struct(heartbeatSchema).put("ts_ms", 12345L));
        assertEquals(heartbeat, pre.apply(heartbeat));
        assertEquals(heartbeat, new OutboxPostRouterSmt<SourceRecord>().apply(heartbeat));
    }

    @Test
    @SuppressWarnings("unchecked")
    void postRouterMapsTopicsKeysAndPreservesNullPayloadFields() {
        OutboxPostRouterSmt<SourceRecord> post = new OutboxPostRouterSmt<>();

        ConnectHeaders headers = new ConnectHeaders();
        headers.addString("mp_tenant_id", "t-1");
        headers.addString("mp_source_kind", "INVOICE");
        headers.addString("mp_source_event_id", "evt-inv-1");
        headers.addString("mp_payload_sha256", "a".repeat(64));
        headers.addString("mp_invoice_import_id", "imp-1");
        headers.addString("eventType", "source.received");
        headers.addString(OutboxPreRouterSmt.HDR_OP, "c");
        headers.addString(OutboxPreRouterSmt.HDR_SNAPSHOT, "false");
        headers.addLong(OutboxPreRouterSmt.HDR_LSN, 555L);
        headers.addString(OutboxPreRouterSmt.HDR_LSN_PROVENANCE, "source.lsn");
        headers.addLong(OutboxPreRouterSmt.HDR_TXID, 88L);
        headers.addString(OutboxPreRouterSmt.HDR_TXID_PROVENANCE, "source.txId");
        headers.addLong(OutboxPreRouterSmt.HDR_TS_MS, 3000L);

        String payloadJson =
                "{\"source_receipt_id\":\"rcpt-1\",\"logical_request_id\":null,\"billing_period_id\":\"2026-11-01_UTC\"}";
        SourceRecord routed =
                new SourceRecord(
                        null,
                        null,
                        "meterproof.outbox.INVOICE",
                        null,
                        Schema.STRING_SCHEMA,
                        "imp-1",
                        Schema.STRING_SCHEMA,
                        payloadJson,
                        3000L,
                        headers);
        SourceRecord result = post.apply(routed);
        assertEquals("meterproof.invoice.observations.v1", result.topic());
        Map<String, Object> key = (Map<String, Object>) result.key();
        assertEquals(
                Map.of("tenant_id", "t-1", "billing_period_id", "2026-11-01_UTC", "source_event_id", "evt-inv-1"),
                key);
        Map<String, Object> env = (Map<String, Object>) result.value();
        Map<String, Object> body = (Map<String, Object>) env.get("payload");
        assertTrue(body.containsKey("logical_request_id"));
        assertNull(body.get("logical_request_id"));

        ConnectHeaders badHeaders = new ConnectHeaders();
        badHeaders.addString("mp_tenant_id", "t-1");
        badHeaders.addString("mp_source_kind", "UNKNOWN");
        badHeaders.addString("mp_source_event_id", "evt-bad");
        badHeaders.addString("mp_payload_sha256", "a".repeat(64));
        badHeaders.addString(OutboxPreRouterSmt.HDR_OP, "c");
        badHeaders.addString(OutboxPreRouterSmt.HDR_LSN_PROVENANCE, "source.lsn");
        badHeaders.addString(OutboxPreRouterSmt.HDR_TXID_PROVENANCE, "source.txId");
        SourceRecord bad =
                new SourceRecord(
                        null,
                        null,
                        "meterproof.outbox.UNKNOWN",
                        null,
                        Schema.STRING_SCHEMA,
                        "k",
                        Schema.STRING_SCHEMA,
                        payloadJson,
                        3000L,
                        badHeaders);
        assertThrows(DataException.class, () -> post.apply(bad));
    }
}
