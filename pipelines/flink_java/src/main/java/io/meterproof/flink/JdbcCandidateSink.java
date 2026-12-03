package io.meterproof.flink;

import com.fasterxml.jackson.databind.JsonNode;
import java.sql.*;
import java.util.*;

/** One serial writer: inbox + every affected candidate in one PostgreSQL transaction. */
final class JdbcCandidateSink implements AutoCloseable {
  private final Connection db;
  private final SidecarConfig cfg;

  JdbcCandidateSink(SidecarConfig cfg) throws Exception {
    this.cfg = cfg;
    db =
        DriverManager.getConnection(
            System.getenv("METERPROOF_SINK_JDBC_URL"),
            System.getenv("METERPROOF_SINK_PG_USER"),
            System.getenv("METERPROOF_SINK_PG_PASSWORD"));
    db.setAutoCommit(false);
  }

  private String execution() {
    return cfg.root().path("execution_id").asText();
  }

  private int execute(String sql, Object... args) throws SQLException {
    try (PreparedStatement statement = db.prepareStatement(sql)) {
      for (int i = 0; i < args.length; i++) statement.setObject(i + 1, args[i]);
      return statement.executeUpdate();
    }
  }

  /**
   * A restored partial state must cover every previously committed identity before effects advance.
   */
  boolean apply(
      ValidatedReceipt delivery,
      Collection<ValidatedReceipt> rebuilt,
      Map<String, CandidateResult> results,
      String readAttempt)
      throws Exception {
    try {
      if (!reconstructionCovered(delivery, rebuilt, readAttempt)) return false;
      int inserted = insertInbox(rebuilt);
      auditDelivery(delivery, readAttempt, inserted > 0 ? "ADMITTED" : "DUPLICATE_DELIVERY");
      if (inserted > 0)
        for (var entry : results.entrySet()) upsert(entry.getKey(), entry.getValue());
      db.commit();
      return true;
    } catch (Exception e) {
      db.rollback();
      throw e;
    }
  }

  private boolean reconstructionCovered(
      ValidatedReceipt delivery, Collection<ValidatedReceipt> rebuilt, String readAttempt)
      throws Exception {
    Map<String, ValidatedReceipt> available = new HashMap<>();
    for (ValidatedReceipt r : rebuilt) available.put(r.identity(), r);
    try (PreparedStatement q =
        db.prepareStatement(
            "SELECT tenant_id,source_kind,source_event_id,source_receipt_id,payload_sha256 FROM"
                + " meterproof_stream.stream_inbox WHERE execution_id=?")) {
      q.setString(1, execution());
      try (ResultSet rows = q.executeQuery()) {
        while (rows.next()) {
          String key =
              JsonSupport.canonical(
                  JsonSupport.JSON.valueToTree(
                      List.of(rows.getString(1), rows.getString(2), rows.getString(3))));
          ValidatedReceipt r = available.get(key);
          if (r == null) {
            db.rollback();
            auditDelivery(delivery, readAttempt, "ADMITTED");
            db.commit();
            return false;
          }
          if (!rows.getString(4).equals(r.sourceReceiptId())
              || !rows.getString(5)
                  .equals(r.envelope().path("source_identity").path("payload_sha256").asText()))
            throw new IllegalArgumentException("inbox payload identity conflict");
        }
      }
    }
    return true;
  }

  private int insertInbox(Collection<ValidatedReceipt> rebuilt) throws SQLException {
    int inserted = 0;
    for (ValidatedReceipt r : rebuilt)
      inserted +=
          execute(
              "INSERT INTO"
                  + " meterproof_stream.stream_inbox(execution_id,tenant_id,source_kind,source_event_id,source_receipt_id,payload_sha256,first_topic,first_partition,first_offset)"
                  + " VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",
              execution(),
              r.field("tenant_id"),
              r.field("source_kind"),
              r.field("source_event_id"),
              r.sourceReceiptId(),
              r.envelope().path("source_identity").path("payload_sha256").asText(),
              r.topic(),
              r.partition(),
              r.offset());
    return inserted;
  }

  private void auditDelivery(ValidatedReceipt r, String readAttempt, String disposition)
      throws SQLException {
    JsonNode d = r.envelope().path("debezium");
    execute(
        "INSERT INTO"
            + " meterproof_stream.raw_delivery_audit(execution_id,read_attempt_id,topic,partition,kafka_offset,tenant_id,source_kind,source_event_id,source_receipt_id,payload_sha256,debezium_op,debezium_snapshot,debezium_lsn,debezium_tx_id,in_scope,disposition)"
            + " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,true,?) ON CONFLICT DO NOTHING",
        execution(),
        readAttempt,
        r.topic(),
        r.partition(),
        r.offset(),
        r.field("tenant_id"),
        r.field("source_kind"),
        r.field("source_event_id"),
        r.sourceReceiptId(),
        r.envelope().path("source_identity").path("payload_sha256").asText(),
        JsonSupport.text(d, "op"),
        JsonSupport.text(d, "snapshot"),
        d.path("lsn").isNumber() ? d.path("lsn").asLong() : null,
        d.path("tx_id").isNumber() ? d.path("tx_id").asLong() : null,
        disposition);
  }

  private void upsert(String caseId, CandidateResult result) throws SQLException {
    execute(
        "INSERT INTO"
            + " meterproof_stream.stream_candidates(execution_id,tenant_id,origin,billing_period_id,price_policy_version,case_id,descriptor_sha256,source_manifest_sha256,facts,candidate_sha256,applied_event_count)"
            + " VALUES (?,?,?,?,?,?,?,?,?::jsonb,?,?) ON"
            + " CONFLICT(execution_id,tenant_id,origin,billing_period_id,price_policy_version,case_id)"
            + " DO UPDATE SET"
            + " facts=excluded.facts,candidate_sha256=excluded.candidate_sha256,applied_event_count=excluded.applied_event_count",
        execution(),
        cfg.tenantId(),
        cfg.root().path("origin").asText(),
        cfg.root().path("billing_period").path("billing_period_id").asText(),
        cfg.root().path("price_policy").path("price_policy_version").asText(),
        caseId,
        cfg.root().path("descriptor_sha256").asText(),
        cfg.root().path("source_manifest_sha256").asText(),
        JsonSupport.canonical(result.facts()),
        result.candidateSha256(),
        result.appliedEventCount());
  }

  void reject(
      String topic, int partition, long offset, String raw, String reason, String readAttempt)
      throws Exception {
    try {
      JsonNode record;
      try {
        record = JsonSupport.JSON.readTree(raw);
      } catch (Exception invalid) {
        record = JsonSupport.JSON.createObjectNode();
      }
      JsonNode identity = record.path("source_identity"), payload = record.path("payload");
      execute(
          "INSERT INTO"
              + " meterproof_stream.stream_dead_letters(execution_id,read_attempt_id,topic,partition,kafka_offset,reason_code,error_detail,raw_record)"
              + " VALUES (?,?,?,?,?,?,?,?::jsonb)",
          execution(),
          readAttempt,
          topic,
          partition,
          offset,
          reason,
          "strict input validation rejected record",
          JsonSupport.canonical(JsonSupport.JSON.valueToTree(raw)));
      execute(
          "INSERT INTO"
              + " meterproof_stream.raw_delivery_audit(execution_id,read_attempt_id,topic,partition,kafka_offset,tenant_id,source_kind,source_event_id,source_receipt_id,payload_sha256,in_scope,disposition)"
              + " VALUES (?,?,?,?,?,?,?,?,?,?,true,'REJECTED') ON CONFLICT DO NOTHING",
          execution(),
          readAttempt,
          topic,
          partition,
          offset,
          identity.path("tenant_id").asText("UNAVAILABLE"),
          identity.path("source_kind").asText("UNAVAILABLE"),
          identity.path("source_event_id").asText("UNAVAILABLE"),
          JsonSupport.text(payload, "source_receipt_id"),
          identity.path("payload_sha256").asText("UNAVAILABLE"));
      db.commit();
    } catch (Exception e) {
      db.rollback();
      throw e;
    }
  }

  void auditOutOfScope(ValidatedReceipt r, String readAttempt) throws Exception {
    try {
      execute(
          "INSERT INTO"
              + " meterproof_stream.raw_delivery_audit(execution_id,read_attempt_id,topic,partition,kafka_offset,tenant_id,source_kind,source_event_id,source_receipt_id,payload_sha256,in_scope,disposition)"
              + " VALUES (?,?,?,?,?,?,?,?,?,?,false,'OUT_OF_SCOPE') ON CONFLICT DO NOTHING",
          execution(),
          readAttempt,
          r.topic(),
          r.partition(),
          r.offset(),
          r.field("tenant_id"),
          r.field("source_kind"),
          r.field("source_event_id"),
          r.sourceReceiptId(),
          r.envelope().path("source_identity").path("payload_sha256").asText());
      db.commit();
    } catch (Exception e) {
      db.rollback();
      throw e;
    }
  }

  void finalizeCandidates(long watermark) throws Exception {
    try {
      execute(
          "UPDATE meterproof_stream.stream_candidates SET finalized=true,finalized_watermark_ms=?"
              + " WHERE execution_id=? AND NOT finalized",
          watermark,
          execution());
      db.commit();
    } catch (Exception e) {
      db.rollback();
      throw e;
    }
  }

  long commitReceipt(String digest, JsonNode endpoints, long watermark) throws Exception {
    verifyPersisted(digest, watermark);
    try (PreparedStatement s =
        db.prepareStatement(
            "INSERT INTO"
                + " meterproof_stream.sink_commit_receipts(execution_id,tenant_id,descriptor_sha256,source_manifest_sha256,case_count,canonical_digest,last_committed_offset_vector,finalized_watermark_ms)"
                + " VALUES (?,?,?,?,?,?,?::jsonb,?) RETURNING commit_seq")) {
      s.setString(1, execution());
      s.setString(2, cfg.tenantId());
      s.setString(3, cfg.root().path("descriptor_sha256").asText());
      s.setString(4, cfg.root().path("source_manifest_sha256").asText());
      s.setInt(5, cfg.caseIds().size());
      s.setString(6, digest);
      s.setString(7, JsonSupport.canonical(endpoints));
      s.setLong(8, watermark);
      try (ResultSet row = s.executeQuery()) {
        row.next();
        long seq = row.getLong(1);
        db.commit();
        return seq;
      }
    } catch (Exception e) {
      db.rollback();
      throw e;
    }
  }

  private void verifyPersisted(String digest, long watermark) throws Exception {
    var persisted = JsonSupport.JSON.createArrayNode();
    List<String> cases = new ArrayList<>();
    try (PreparedStatement q =
        db.prepareStatement(
            "SELECT case_id,origin,facts,candidate_sha256,finalized,finalized_watermark_ms FROM"
                + " meterproof_stream.stream_candidates WHERE execution_id=? ORDER BY case_id")) {
      q.setString(1, execution());
      try (ResultSet rs = q.executeQuery()) {
        while (rs.next()) {
          JsonNode facts = JsonSupport.JSON.readTree(rs.getString(3));
          JsonSupport.require(
              rs.getBoolean(5) && rs.getLong(6) == watermark, "sink candidate not finalized");
          JsonSupport.require(
              JsonSupport.sha(JsonSupport.canonical(facts)).equals(rs.getString(4)),
              "persisted fact digest differs");
          cases.add(rs.getString(1));
          var row = persisted.addObject();
          row.put("case_id", rs.getString(1));
          row.put("origin", rs.getString(2));
          row.set("facts", facts);
        }
      }
      JsonSupport.require(cases.equals(cfg.caseIds()), "persisted candidate membership differs");
      JsonSupport.require(
          JsonSupport.sha(JsonSupport.canonical(persisted)).equals(digest),
          "persisted candidate facts differ from state");
    } catch (Exception failure) {
      db.rollback();
      throw failure;
    }
  }

  public void close() throws SQLException {
    db.close();
  }
}
