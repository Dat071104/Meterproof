package io.meterproof.flink;

import com.fasterxml.jackson.databind.JsonNode;
import java.sql.*;
import java.util.*;

/** One serial writer: inbox + every affected candidate in one PostgreSQL transaction. */
final class JdbcCandidateSink implements AutoCloseable {
  private final Connection db;
  private final SidecarConfig cfg;
  private Map<String, InboxEntry> committedInbox;
  private String verifiedReadAttempt;
  private boolean recoveryVerified;
  private int inboxSelectCount;
  private int inboxInsertExecCount;
  private int candidateUpsertCount;
  private PreparedStatement insertInboxStmt;
  private PreparedStatement auditDeliveryStmt;
  private PreparedStatement upsertCandidateStmt;

  private record InboxEntry(String sourceReceiptId, String payloadSha256) {}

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

  int inboxSelectCount() {
    return inboxSelectCount;
  }

  int inboxInsertExecCount() {
    return inboxInsertExecCount;
  }

  int candidateUpsertCount() {
    return candidateUpsertCount;
  }

  private static String payloadSha256(ValidatedReceipt r) {
    return r.envelope().path("source_identity").path("payload_sha256").asText();
  }

  private void invalidateInboxCache() {
    committedInbox = null;
    verifiedReadAttempt = null;
    recoveryVerified = false;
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
      List<ValidatedReceipt> toInsert;
      if (recoveryVerified && Objects.equals(verifiedReadAttempt, readAttempt)) {
        InboxEntry existing =
            committedInbox == null ? null : committedInbox.get(delivery.identity());
        if (existing != null) {
          if (!existing.sourceReceiptId().equals(delivery.sourceReceiptId())
              || !existing.payloadSha256().equals(payloadSha256(delivery)))
            throw new IllegalArgumentException("inbox payload identity conflict");
          toInsert = List.of();
        } else {
          toInsert = List.of(delivery);
        }
      } else {
        if (committedInbox == null || !Objects.equals(verifiedReadAttempt, readAttempt))
          committedInbox = loadCommittedInbox();
        Map<String, ValidatedReceipt> available = new HashMap<>();
        for (ValidatedReceipt r : rebuilt) available.put(r.identity(), r);
        for (var entry : committedInbox.entrySet()) {
          ValidatedReceipt r = available.get(entry.getKey());
          if (r == null) {
            db.rollback();
            auditDelivery(delivery, readAttempt, "ADMITTED");
            db.commit();
            invalidateInboxCache();
            return false;
          }
          if (!entry.getValue().sourceReceiptId().equals(r.sourceReceiptId())
              || !entry.getValue().payloadSha256().equals(payloadSha256(r)))
            throw new IllegalArgumentException("inbox payload identity conflict");
        }
        List<ValidatedReceipt> delta = new ArrayList<>();
        Set<String> known = new HashSet<>(committedInbox.keySet());
        for (ValidatedReceipt r : rebuilt) if (known.add(r.identity())) delta.add(r);
        toInsert = delta;
      }
      int inserted = insertInboxBatch(toInsert);
      auditDelivery(delivery, readAttempt, inserted > 0 ? "ADMITTED" : "DUPLICATE_DELIVERY");
      if (inserted > 0)
        for (var entry : results.entrySet()) upsert(entry.getKey(), entry.getValue());
      db.commit();
      if (committedInbox == null) committedInbox = new HashMap<>();
      for (ValidatedReceipt r : toInsert)
        committedInbox.put(
            r.identity(), new InboxEntry(r.sourceReceiptId(), payloadSha256(r)));
      recoveryVerified = true;
      verifiedReadAttempt = readAttempt;
      return true;
    } catch (Exception e) {
      invalidateInboxCache();
      db.rollback();
      throw e;
    }
  }

  private Map<String, InboxEntry> loadCommittedInbox() throws SQLException {
    Map<String, InboxEntry> loaded = new HashMap<>();
    try (PreparedStatement q =
        db.prepareStatement(
            "SELECT tenant_id,source_kind,source_event_id,source_receipt_id,payload_sha256 FROM"
                + " meterproof_stream.stream_inbox WHERE execution_id=?")) {
      q.setString(1, execution());
      inboxSelectCount++;
      try (ResultSet rows = q.executeQuery()) {
        while (rows.next()) {
          String key =
              JsonSupport.canonical(
                  JsonSupport.JSON.valueToTree(
                      List.of(rows.getString(1), rows.getString(2), rows.getString(3))));
          loaded.put(key, new InboxEntry(rows.getString(4), rows.getString(5)));
        }
      }
    }
    return loaded;
  }

  private PreparedStatement insertInboxStatement() throws SQLException {
    if (insertInboxStmt == null)
      insertInboxStmt =
          db.prepareStatement(
              "INSERT INTO"
                  + " meterproof_stream.stream_inbox(execution_id,tenant_id,source_kind,source_event_id,source_receipt_id,payload_sha256,first_topic,first_partition,first_offset)"
                  + " VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING");
    return insertInboxStmt;
  }

  private void bindInbox(PreparedStatement statement, ValidatedReceipt r) throws SQLException {
    statement.setString(1, execution());
    statement.setString(2, r.field("tenant_id"));
    statement.setString(3, r.field("source_kind"));
    statement.setString(4, r.field("source_event_id"));
    statement.setString(5, r.sourceReceiptId());
    statement.setString(6, payloadSha256(r));
    statement.setString(7, r.topic());
    statement.setInt(8, r.partition());
    statement.setLong(9, r.offset());
  }

  private int insertInboxBatch(Collection<ValidatedReceipt> rows) throws SQLException {
    if (rows.isEmpty()) return 0;
    PreparedStatement statement = insertInboxStatement();
    int inserted = 0;
    if (rows.size() == 1) {
      bindInbox(statement, rows.iterator().next());
      inserted = statement.executeUpdate();
      inboxInsertExecCount++;
    } else {
      statement.clearBatch();
      for (ValidatedReceipt r : rows) {
        bindInbox(statement, r);
        statement.addBatch();
      }
      int[] counts = statement.executeBatch();
      inboxInsertExecCount += rows.size();
      for (int count : counts) {
        if (count == Statement.SUCCESS_NO_INFO) inserted++;
        else if (count > 0) inserted += count;
      }
    }
    return inserted;
  }

  private PreparedStatement auditDeliveryStatement() throws SQLException {
    if (auditDeliveryStmt == null)
      auditDeliveryStmt =
          db.prepareStatement(
              "INSERT INTO"
                  + " meterproof_stream.raw_delivery_audit(execution_id,read_attempt_id,topic,partition,kafka_offset,tenant_id,source_kind,source_event_id,source_receipt_id,payload_sha256,debezium_op,debezium_snapshot,debezium_lsn,debezium_tx_id,in_scope,disposition)"
                  + " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,true,?) ON CONFLICT DO NOTHING");
    return auditDeliveryStmt;
  }

  private void auditDelivery(ValidatedReceipt r, String readAttempt, String disposition)
      throws SQLException {
    PreparedStatement statement = auditDeliveryStatement();
    JsonNode d = r.envelope().path("debezium");
    statement.setString(1, execution());
    statement.setString(2, readAttempt);
    statement.setString(3, r.topic());
    statement.setInt(4, r.partition());
    statement.setLong(5, r.offset());
    statement.setString(6, r.field("tenant_id"));
    statement.setString(7, r.field("source_kind"));
    statement.setString(8, r.field("source_event_id"));
    statement.setString(9, r.sourceReceiptId());
    statement.setString(10, payloadSha256(r));
    statement.setString(11, JsonSupport.text(d, "op"));
    statement.setString(12, JsonSupport.text(d, "snapshot"));
    if (d.path("lsn").isNumber()) statement.setLong(13, d.path("lsn").asLong());
    else statement.setNull(13, Types.BIGINT);
    if (d.path("tx_id").isNumber()) statement.setLong(14, d.path("tx_id").asLong());
    else statement.setNull(14, Types.BIGINT);
    statement.setString(15, disposition);
    statement.executeUpdate();
  }

  private PreparedStatement upsertCandidateStatement() throws SQLException {
    if (upsertCandidateStmt == null)
      upsertCandidateStmt =
          db.prepareStatement(
              "INSERT INTO"
                  + " meterproof_stream.stream_candidates(execution_id,tenant_id,origin,billing_period_id,price_policy_version,case_id,descriptor_sha256,source_manifest_sha256,facts,candidate_sha256,applied_event_count)"
                  + " VALUES (?,?,?,?,?,?,?,?,?::jsonb,?,?) ON"
                  + " CONFLICT(execution_id,tenant_id,origin,billing_period_id,price_policy_version,case_id)"
                  + " DO UPDATE SET"
                  + " facts=excluded.facts,candidate_sha256=excluded.candidate_sha256,applied_event_count=excluded.applied_event_count");
    return upsertCandidateStmt;
  }

  private void upsert(String caseId, CandidateResult result) throws SQLException {
    PreparedStatement statement = upsertCandidateStatement();
    statement.setString(1, execution());
    statement.setString(2, cfg.tenantId());
    statement.setString(3, cfg.root().path("origin").asText());
    statement.setString(4, cfg.root().path("billing_period").path("billing_period_id").asText());
    statement.setString(5, cfg.root().path("price_policy").path("price_policy_version").asText());
    statement.setString(6, caseId);
    statement.setString(7, cfg.root().path("descriptor_sha256").asText());
    statement.setString(8, cfg.root().path("source_manifest_sha256").asText());
    statement.setString(9, JsonSupport.canonical(result.facts()));
    statement.setString(10, result.candidateSha256());
    statement.setInt(11, result.appliedEventCount());
    statement.executeUpdate();
    candidateUpsertCount++;
  }

  void flushCandidates(Map<String, CandidateResult> results, String readAttempt)
      throws SQLException {
    if (results.isEmpty()) return;
    if (!recoveryVerified || !Objects.equals(verifiedReadAttempt, readAttempt)) return;
    try {
      for (var entry : results.entrySet()) upsert(entry.getKey(), entry.getValue());
      db.commit();
    } catch (Exception e) {
      invalidateInboxCache();
      db.rollback();
      if (e instanceof SQLException sql) throw sql;
      if (e instanceof RuntimeException runtime) throw runtime;
      throw new SQLException(e);
    }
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

  record TerminalReceipt(long sequence, long completedCheckpoint, String jobId) {}

  long commitReceipt(String digest, JsonNode endpoints, long watermark) throws Exception {
    return commitReceipt(digest, endpoints, watermark, 1, 1, "jdbc-unit").sequence();
  }

  TerminalReceipt commitReceipt(
      String digest,
      JsonNode endpoints,
      long watermark,
      long covering,
      long completed,
      String jobId)
      throws Exception {
    verifyPersisted(digest, watermark);
    try {
      execute(
          "INSERT INTO meterproof_stream.sink_commit_receipts "
              + "(execution_id,tenant_id,descriptor_sha256,source_manifest_sha256,case_count,canonical_digest,last_committed_offset_vector,finalized_watermark_ms,covering_checkpoint_id,completed_checkpoint_id,flink_job_id)"
              + " VALUES (?,?,?,?,?,?,?::jsonb,?,?,?,?) ON CONFLICT DO NOTHING",
          execution(),
          cfg.tenantId(),
          cfg.root().path("descriptor_sha256").asText(),
          cfg.root().path("source_manifest_sha256").asText(),
          cfg.caseIds().size(),
          digest,
          JsonSupport.canonical(endpoints),
          watermark,
          covering,
          completed,
          jobId);
      TerminalReceipt receipt =
          resolveTerminal(digest, endpoints, watermark, covering, completed, jobId);
      db.commit();
      return receipt;
    } catch (Exception failure) {
      db.rollback();
      throw failure;
    }
  }

  private TerminalReceipt resolveTerminal(
      String digest,
      JsonNode endpoints,
      long watermark,
      long covering,
      long completed,
      String jobId)
      throws Exception {
    try (var query =
        db.prepareStatement(
            "SELECT"
                + " commit_seq,tenant_id,source_manifest_sha256,case_count,canonical_digest,last_committed_offset_vector,finalized_watermark_ms,completed_checkpoint_id,flink_job_id"
                + " FROM meterproof_stream.sink_commit_receipts WHERE execution_id=? AND"
                + " descriptor_sha256=? AND covering_checkpoint_id=?")) {
      query.setString(1, execution());
      query.setString(2, cfg.root().path("descriptor_sha256").asText());
      query.setLong(3, covering);
      try (var row = query.executeQuery()) {
        JsonSupport.require(row.next(), "durable terminal receipt missing");
        boolean equal =
            cfg.tenantId().equals(row.getString(2))
                && cfg.root().path("source_manifest_sha256").asText().equals(row.getString(3))
                && cfg.caseIds().size() == row.getInt(4)
                && digest.equals(row.getString(5))
                && JsonSupport.JSON.readTree(row.getString(6)).equals(endpoints)
                && watermark == row.getLong(7)
                && row.getLong(8) >= covering
                && row.getLong(8) <= completed
                && jobId.equals(row.getString(9));
        JsonSupport.require(equal, "existing terminal receipt conflicts with finalized execution");
        return new TerminalReceipt(row.getLong(1), row.getLong(8), row.getString(9));
      }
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

  private void closeStatement(PreparedStatement statement) {
    if (statement == null) return;
    try {
      statement.close();
    } catch (SQLException ignored) {
      // Database closure below remains the authoritative teardown boundary.
    }
  }

  public void close() throws SQLException {
    try {
      closeStatement(insertInboxStmt);
      closeStatement(auditDeliveryStmt);
      closeStatement(upsertCandidateStmt);
      insertInboxStmt = null;
      auditDeliveryStmt = null;
      upsertCandidateStmt = null;
    } finally {
      db.close();
    }
  }
}
