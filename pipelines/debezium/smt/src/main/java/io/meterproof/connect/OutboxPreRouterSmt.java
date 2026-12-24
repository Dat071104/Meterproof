package io.meterproof.connect;

import java.util.Map;
import org.apache.kafka.common.config.ConfigDef;
import org.apache.kafka.connect.connector.ConnectRecord;
import org.apache.kafka.connect.data.Field;
import org.apache.kafka.connect.data.Schema;
import org.apache.kafka.connect.data.Struct;
import org.apache.kafka.connect.errors.DataException;
import org.apache.kafka.connect.header.Headers;
import org.apache.kafka.connect.transforms.Transformation;

/**
 * Packaging-only pre-router SMT for meterproof.outbox_events.
 *
 * <p>Filters worker bookkeeping UPDATEs (op='u') before Debezium's EventRouter and preserves
 * Debezium op, snapshot, LSN, and txId metadata in Kafka headers so EventRouter does not drop
 * transport provenance. Contains zero billing or selection logic.
 */
public class OutboxPreRouterSmt<R extends ConnectRecord<R>> implements Transformation<R> {
    public static final String HDR_OP = "mp_dbz_op";
    public static final String HDR_SNAPSHOT = "mp_dbz_snapshot";
    public static final String HDR_LSN = "mp_dbz_lsn";
    public static final String HDR_LSN_PROVENANCE = "mp_dbz_lsn_provenance";
    public static final String HDR_TXID = "mp_dbz_txid";
    public static final String HDR_TXID_PROVENANCE = "mp_dbz_txid_provenance";
    public static final String HDR_TS_MS = "mp_dbz_ts_ms";

    @Override
    public R apply(R record) {
        if (record == null || record.value() == null) {
            return null;
        }
        if (record.topic() != null && record.topic().startsWith("__debezium-heartbeat")) {
            return record;
        }
        Object rawValue = record.value();
        if (!(rawValue instanceof Struct envelope)) {
            throw new DataException("Expected Struct Debezium envelope for outbox pre-router");
        }
        String op = envelope.getString("op");
        if ("u".equals(op) || "d".equals(op)) {
            return null;
        }
        if (!"r".equals(op) && !"c".equals(op)) {
            throw new DataException("Unsupported Debezium outbox operation: " + op);
        }

        Struct source = envelope.getStruct("source");
        if (source == null) {
            throw new DataException("Missing Debezium source metadata struct");
        }

        String snapshot = extractString(source, "snapshot");
        Long lsn = extractLong(source, "lsn");
        Long txId = extractLong(source, "txId");
        Long tsMs = extractLong(source, "ts_ms");

        Headers headers = record.headers().duplicate();
        headers.addString(HDR_OP, op);
        if (snapshot != null) {
            headers.addString(HDR_SNAPSHOT, snapshot);
        } else {
            headers.add(HDR_SNAPSHOT, null, Schema.OPTIONAL_STRING_SCHEMA);
        }
        if (lsn != null) {
            headers.addLong(HDR_LSN, lsn);
            headers.addString(HDR_LSN_PROVENANCE, "source.lsn");
        } else {
            headers.add(HDR_LSN, null, Schema.OPTIONAL_INT64_SCHEMA);
            headers.addString(HDR_LSN_PROVENANCE, "unavailable_in_snapshot");
        }
        if (txId != null) {
            headers.addLong(HDR_TXID, txId);
            headers.addString(HDR_TXID_PROVENANCE, "source.txId");
        } else {
            headers.add(HDR_TXID, null, Schema.OPTIONAL_INT64_SCHEMA);
            headers.addString(HDR_TXID_PROVENANCE, "unavailable_in_snapshot");
        }
        if (tsMs != null) {
            headers.addLong(HDR_TS_MS, tsMs);
        } else {
            headers.add(HDR_TS_MS, null, Schema.OPTIONAL_INT64_SCHEMA);
        }

        return record.newRecord(
                record.topic(),
                record.kafkaPartition(),
                record.keySchema(),
                record.key(),
                record.valueSchema(),
                record.value(),
                record.timestamp(),
                headers);
    }

    private static String extractString(Struct struct, String fieldName) {
        Field field = struct.schema().field(fieldName);
        if (field == null) {
            return null;
        }
        Object val = struct.get(field);
        return val == null ? null : val.toString();
    }

    private static Long extractLong(Struct struct, String fieldName) {
        Field field = struct.schema().field(fieldName);
        if (field == null) {
            return null;
        }
        Object val = struct.get(field);
        if (val == null) {
            return null;
        }
        if (val instanceof Number number) {
            return number.longValue();
        }
        throw new DataException("Expected numeric field " + fieldName + " in source struct");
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
