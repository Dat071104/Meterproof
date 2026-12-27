package io.meterproof.flink;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.fasterxml.jackson.databind.node.ObjectNode;
import java.lang.reflect.InvocationHandler;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.lang.reflect.Proxy;
import java.sql.Connection;
import java.sql.Driver;
import java.sql.DriverManager;
import java.sql.DriverPropertyInfo;
import java.sql.PreparedStatement;
import java.sql.SQLException;
import java.sql.SQLFeatureNotSupportedException;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Properties;
import java.util.Set;
import java.util.UUID;
import java.util.logging.Logger;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;

/** WAVE-19B white-box/JDBC performance and recovery-cache invariants. */
class CandidateSinkPerformanceTest {
  private static final int BENCH_N = 2000;
  private static final int STEADY_N = 100;

  private static SidecarConfig sidecar(String executionId, Map<String, List<String>> caseReceipts)
      throws Exception {
    ObjectNode root = SidecarAndReceiptValidationTest.validSidecarNode();
    root.put("execution_id", executionId);
    ObjectNode cases = (ObjectNode) root.get("candidate_receipt_ids");
    ObjectNode exclusions = (ObjectNode) root.get("candidate_source_exclusions");
    ObjectNode metadata = (ObjectNode) root.get("receipt_metadata");
    ObjectNode template = (ObjectNode) metadata.get("r-app-1").deepCopy();
    cases.removeAll();
    exclusions.removeAll();
    metadata.removeAll();
    Set<String> receiptIds = new LinkedHashSet<>();
    for (var entry : caseReceipts.entrySet()) {
      var ids = cases.putArray(entry.getKey());
      entry.getValue().forEach(ids::add);
      exclusions.putArray(entry.getKey());
      receiptIds.addAll(entry.getValue());
    }
    for (String receiptId : receiptIds) metadata.set(receiptId, template.deepCopy());
    return SidecarConfig.fromJson(SidecarAndReceiptValidationTest.signSidecar(root));
  }

  private static ValidatedReceipt receipt(
      String receiptId, String eventId, String logicalRequestId, int partition, long offset)
      throws Exception {
    return receipt(receiptId, eventId, logicalRequestId, partition, offset, "APP_OBSERVED_SUCCESS");
  }

  private static ValidatedReceipt receipt(
      String receiptId,
      String eventId,
      String logicalRequestId,
      int partition,
      long offset,
      String outcome)
      throws Exception {
    String raw =
        SidecarAndReceiptValidationTest.validEnvelopeJson(null, null)
            .replace("\"r-app-1\"", "\"" + receiptId + "\"")
            .replace("\"app-event-1\"", "\"" + eventId + "\"")
            .replace("\"R-1\"", "\"" + logicalRequestId + "\"")
            .replace("\"APP_OBSERVED_SUCCESS\"", "\"" + outcome + "\"");
    return FixtureEnvelope.parse("meterproof.app.events.v1", partition, offset, raw);
  }

  private static Map<String, CandidateResult> result(
      String caseId, List<ValidatedReceipt> observations, SidecarConfig cfg) {
    return Map.of(caseId, CandidateEvaluator.evaluateCase(caseId, observations, cfg));
  }

  private static int queryInt(String executionId, String sql) throws SQLException {
    try (Connection db =
            DriverManager.getConnection(
                System.getenv("METERPROOF_SINK_JDBC_URL"),
                System.getenv("METERPROOF_SINK_PG_USER"),
                System.getenv("METERPROOF_SINK_PG_PASSWORD"));
        PreparedStatement query = db.prepareStatement(sql)) {
      query.setString(1, executionId);
      try (var row = query.executeQuery()) {
        assertTrue(row.next());
        return row.getInt(1);
      }
    }
  }

  private static String queryText(String executionId, String sql) throws SQLException {
    try (Connection db =
            DriverManager.getConnection(
                System.getenv("METERPROOF_SINK_JDBC_URL"),
                System.getenv("METERPROOF_SINK_PG_USER"),
                System.getenv("METERPROOF_SINK_PG_PASSWORD"));
        PreparedStatement query = db.prepareStatement(sql)) {
      query.setString(1, executionId);
      try (var row = query.executeQuery()) {
        assertTrue(row.next());
        return row.getString(1);
      }
    }
  }

  @Test
  void offlineSingleCaseBenchN2000TimingIsMeasured() throws Exception {
    String execution = "bench-n2000-" + UUID.randomUUID();
    List<String> receiptIds = new ArrayList<>();
    for (int i = 0; i < BENCH_N; i++) receiptIds.add("r-bench-" + i);
    SidecarConfig cfg = sidecar(execution, Map.of("BENCH", receiptIds));
    List<ValidatedReceipt> observations = new ArrayList<>();
    for (int i = 0; i < BENCH_N; i++)
      observations.add(receipt("r-bench-" + i, "bench-event-" + i, "REQ-" + i, 0, i));

    long singleStart = System.nanoTime();
    CandidateResult full = CandidateEvaluator.evaluateCase("BENCH", observations, cfg);
    long singleNs = System.nanoTime() - singleStart;

    long totalStart = System.nanoTime();
    for (int k = 1; k <= BENCH_N; k++)
      CandidateEvaluator.evaluateCase("BENCH", observations.subList(0, k), cfg);
    long totalNs = System.nanoTime() - totalStart;

    System.out.println(
        "WAVE19B_BENCH_N2000 single_evaluate_ms="
            + String.format(java.util.Locale.ROOT, "%.3f", singleNs / 1_000_000.0)
            + " total_per_record_evaluate_ms="
            + String.format(java.util.Locale.ROOT, "%.3f", totalNs / 1_000_000.0));
    assertEquals(BENCH_N, full.facts().path("billable_units").asInt());
  }

  @Test
  void operatorIndexesReceiptsToCasesAndEvaluatesOnlyAffectedCases() throws Exception {
    String execution = "operator-index-" + UUID.randomUUID();
    SidecarConfig cfg =
        sidecar(
            execution,
            Map.of(
                "CASE-A", List.of("r-a", "r-shared"),
                "CASE-B", List.of("r-shared", "r-b")));
    ValidatedReceipt a = receipt("r-a", "event-a", "REQ-A", 0, 0);
    ValidatedReceipt shared = receipt("r-shared", "event-shared", "REQ-S", 0, 1);
    ValidatedReceipt b = receipt("r-b", "event-b", "REQ-B", 0, 2);

    Map<String, List<String>> index = CandidateOperator.buildCasesByReceiptId(cfg);
    assertTrue(index.get("r-a").contains("CASE-A"));
    assertTrue(index.get("r-b").contains("CASE-B"));
    assertTrue(index.get("r-shared").containsAll(List.of("CASE-A", "CASE-B")));

    Map<String, List<ValidatedReceipt>> byCase = new LinkedHashMap<>();
    byCase.put("CASE-A", List.of(a, shared));
    byCase.put("CASE-B", List.of(shared, b));
    Map<String, CandidateResult> onlyA =
        CandidateOperator.evaluateAffectedCases("r-a", index, byCase, cfg);
    assertEquals(Set.of("CASE-A"), onlyA.keySet());
    assertEquals(
        CandidateEvaluator.evaluateCase("CASE-A", List.of(a, shared), cfg).facts(),
        onlyA.get("CASE-A").facts());
    Map<String, CandidateResult> sharedCases =
        CandidateOperator.evaluateAffectedCases("r-shared", index, byCase, cfg);
    assertEquals(Set.of("CASE-A", "CASE-B"), sharedCases.keySet());
    assertEquals(
        CandidateEvaluator.evaluateCase("CASE-B", List.of(shared, b), cfg).facts(),
        sharedCases.get("CASE-B").facts());
    Map<String, CandidateResult> none =
        CandidateOperator.evaluateAffectedCases("r-unassigned", index, byCase, cfg);
    assertTrue(none.isEmpty());
  }

  @Test
  @EnabledIfEnvironmentVariable(named = "METERPROOF_JDBC_SMOKE", matches = "1")
  void steadyStateN100UsesSingleInboxSelectAndNInsertExecutions() throws Exception {
    String execution = "jdbc-steady-" + UUID.randomUUID();
    List<String> receiptIds = new ArrayList<>();
    for (int i = 0; i < STEADY_N; i++) receiptIds.add("r-speed-" + i);
    SidecarConfig cfg = sidecar(execution, Map.of("PERF-CASE", receiptIds));
    List<ValidatedReceipt> observations = new ArrayList<>();
    for (int i = 0; i < STEADY_N; i++)
      observations.add(receipt("r-speed-" + i, "speed-event-" + i, "SPEED-" + i, 0, i));

    SqlCounts counts = new SqlCounts();
    Driver original = installCountingDriver(counts);
    JdbcCandidateSink sink;
    try {
      sink = new JdbcCandidateSink(cfg);
    } finally {
      restoreCountingDriver(original);
    }
    try (sink) {
      for (int i = 0; i < STEADY_N; i++) {
        List<ValidatedReceipt> rebuilt = new ArrayList<>(observations.subList(0, i + 1));
        assertTrue(
            sink.apply(
                observations.get(i),
                rebuilt,
                result("PERF-CASE", rebuilt, cfg),
                "perf-attempt"));
      }
      System.out.println(
          "WAVE19B_STEADY_N100 sqlSelects="
              + counts.inboxSelects
              + " sqlInsertExecs="
              + counts.inboxInsertExecs);
      assertEquals(1, counts.inboxSelects, "steady-state inbox must be selected once");
      assertEquals(STEADY_N, counts.inboxInsertExecs, "each new receipt inserts once");
      assertEquals(1, sink.inboxSelectCount());
      assertEquals(STEADY_N, sink.inboxInsertExecCount());
      assertEquals(STEADY_N, sink.candidateUpsertCount());
      assertEquals(
          STEADY_N,
          queryInt(
              execution,
              "SELECT count(*) FROM meterproof_stream.stream_inbox WHERE execution_id=?"));
    }
  }

  @Test
  @EnabledIfEnvironmentVariable(named = "METERPROOF_JDBC_SMOKE", matches = "1")
  void deferredLargeCaseFlushMatchesCanonicalDigestAfterFinalize() throws Exception {
    int deferredN = 130;
    String execution = "jdbc-deferred-" + UUID.randomUUID();
    List<String> receiptIds = new ArrayList<>();
    for (int i = 0; i < deferredN; i++) receiptIds.add("r-defer-" + i);
    SidecarConfig cfg = sidecar(execution, Map.of("BENCH", receiptIds));
    List<ValidatedReceipt> observations = new ArrayList<>();
    for (int i = 0; i < deferredN; i++)
      observations.add(receipt("r-defer-" + i, "defer-event-" + i, "DEFER-" + i, 0, i));

    try (JdbcCandidateSink sink = new JdbcCandidateSink(cfg)) {
      for (int i = 0; i < deferredN; i++) {
        List<ValidatedReceipt> rebuilt = new ArrayList<>(observations.subList(0, i + 1));
        assertTrue(sink.apply(observations.get(i), rebuilt, Map.of(), "defer-attempt"));
      }
      assertEquals(
          0,
          queryInt(
              execution,
              "SELECT count(*) FROM meterproof_stream.stream_candidates WHERE execution_id=?"));
      CandidateResult finalResult = CandidateEvaluator.evaluateCase("BENCH", observations, cfg);
      // Unverified read attempt must never flush deferred candidates.
      sink.flushCandidates(Map.of("BENCH", finalResult), "unverified-attempt");
      assertEquals(
          0,
          queryInt(
              execution,
              "SELECT count(*) FROM meterproof_stream.stream_candidates WHERE execution_id=?"));
      sink.flushCandidates(Map.of("BENCH", finalResult), "defer-attempt");
      sink.finalizeCandidates(Long.MAX_VALUE);
      var rows = JsonSupport.JSON.createArrayNode();
      ObjectNode row = rows.addObject();
      row.put("case_id", "BENCH");
      row.put("origin", cfg.root().path("origin").asText());
      row.set("facts", finalResult.facts());
      String digest = JsonSupport.sha(JsonSupport.canonical(rows));
      long sequence =
          sink.commitReceipt(digest, JsonSupport.JSON.createArrayNode(), Long.MAX_VALUE);
      assertTrue(sequence > 0);
      assertEquals(
          1,
          queryInt(
              execution,
              "SELECT count(*) FROM meterproof_stream.stream_candidates WHERE execution_id=?"
                  + " AND finalized"));
      assertEquals(
          digest,
          queryText(
              execution,
              "SELECT canonical_digest FROM meterproof_stream.sink_commit_receipts WHERE"
                  + " execution_id=?"));
    }
  }

  @Test
  @EnabledIfEnvironmentVariable(named = "METERPROOF_JDBC_SMOKE", matches = "1")
  void duplicateConflictRollbackAndAttemptChangeMaintainCacheInvariants() throws Exception {
    String execution = "jdbc-invariance-" + UUID.randomUUID();
    SidecarConfig cfg =
        sidecar(execution, Map.of("CASE-1", List.of("r-a", "r-b", "r-c")));
    ValidatedReceipt a = receipt("r-a", "event-a", "REQ-A", 0, 0);
    ValidatedReceipt aDuplicate = receipt("r-a", "event-a", "REQ-A", 0, 100);
    ValidatedReceipt aTampered =
        receipt("r-a", "event-a", "REQ-A", 0, 101, "APP_OBSERVED_FAILURE");
    ValidatedReceipt b = receipt("r-b", "event-b", "REQ-B", 0, 1);
    ValidatedReceipt c = receipt("r-c", "event-c", "REQ-C", 0, 2);

    SqlCounts counts = new SqlCounts();
    Driver original = installCountingDriver(counts);
    JdbcCandidateSink sink;
    try {
      sink = new JdbcCandidateSink(cfg);
    } finally {
      restoreCountingDriver(original);
    }
    try (sink) {
      assertTrue(sink.apply(a, List.of(a), result("CASE-1", List.of(a), cfg), "att-1"));
      assertEquals(1, counts.inboxSelects);
      assertEquals(1, counts.inboxInsertExecs);
      assertEquals(1, sink.inboxSelectCount());
      assertEquals(1, sink.inboxInsertExecCount());

      // Duplicate delivery in the same attempt at a new transport coordinate.
      assertTrue(
          sink.apply(
              aDuplicate,
              List.of(a),
              result("CASE-1", List.of(a), cfg),
              "att-1"));
      assertEquals(1, counts.inboxSelects, "duplicate must not re-select inbox");
      assertEquals(1, counts.inboxInsertExecs, "duplicate must not insert inbox row");
      assertEquals(1, sink.inboxSelectCount());
      assertEquals(1, sink.inboxInsertExecCount());
      assertEquals(
          1,
          queryInt(
              execution,
              "SELECT count(*) FROM meterproof_stream.raw_delivery_audit WHERE execution_id=?"
                  + " AND disposition='DUPLICATE_DELIVERY' AND read_attempt_id='att-1' AND"
                  + " kafka_offset=100"));

      // Tampered duplicate in the same attempt must conflict, roll back and invalidate cache.
      IllegalArgumentException conflict =
          assertThrows(
              IllegalArgumentException.class,
              () ->
                  sink.apply(
                      aTampered,
                      List.of(aTampered),
                      result("CASE-1", List.of(aTampered), cfg),
                      "att-1"));
      assertEquals("inbox payload identity conflict", conflict.getMessage());
      assertEquals(1, counts.inboxSelects);
      assertEquals(1, sink.inboxSelectCount());
      assertEquals(
          1,
          queryInt(
              execution,
              "SELECT count(*) FROM meterproof_stream.stream_inbox WHERE execution_id=?"));

      // Cache invalidation after conflict forces one DB reload on the next call.
      assertTrue(
          sink.apply(
              b,
              List.of(a, b),
              result("CASE-1", List.of(a, b), cfg),
              "att-1"));
      assertEquals(2, counts.inboxSelects, "conflict invalidation must reload inbox");
      assertEquals(2, counts.inboxInsertExecs);
      assertEquals(2, sink.inboxSelectCount());
      assertEquals(2, sink.inboxInsertExecCount());
      assertEquals(
          2,
          queryInt(
              execution,
              "SELECT count(*) FROM meterproof_stream.stream_inbox WHERE execution_id=?"));

      // Failed candidate transaction rolls back the pending inbox identity and invalidates cache.
      CandidateResult validAbc = CandidateEvaluator.evaluateCase("CASE-1", List.of(a, b, c), cfg);
      CandidateResult invalid = new CandidateResult(validAbc.facts(), -1);
      assertThrows(
          SQLException.class,
          () -> sink.apply(c, List.of(a, b, c), Map.of("CASE-1", invalid), "att-1"));
      assertEquals(
          2,
          queryInt(
              execution,
              "SELECT count(*) FROM meterproof_stream.stream_inbox WHERE execution_id=?"));
      assertEquals(
          2,
          queryInt(
              execution,
              "SELECT (facts->>'billable_units')::int FROM meterproof_stream.stream_candidates"
                  + " WHERE execution_id=?"));

      // Cache invalidation after rollback forces a reload before the next successful apply.
      assertTrue(
          sink.apply(
              b,
              List.of(a, b),
              result("CASE-1", List.of(a, b), cfg),
              "att-1"));
      assertEquals(3, counts.inboxSelects, "rollback invalidation must reload inbox");

      // Attempt change must reload DB state even when the cached inbox looks complete.
      assertTrue(
          sink.apply(
              b,
              List.of(a, b),
              result("CASE-1", List.of(a, b), cfg),
              "att-2"));
      assertEquals(4, counts.inboxSelects, "attempt change must reload inbox");
      assertEquals(4, sink.inboxSelectCount());
      assertEquals(
          1,
          queryInt(
              execution,
              "SELECT count(*) FROM meterproof_stream.raw_delivery_audit WHERE execution_id=?"
                  + " AND disposition='DUPLICATE_DELIVERY' AND read_attempt_id='att-2' AND"
                  + " kafka_offset=1"));

      // Partial restored population missing committed r-b must be rejected without effects.
      assertFalse(
          sink.apply(
              a,
              List.of(a),
              result("CASE-1", List.of(a), cfg),
              "att-3"));
      assertEquals(5, counts.inboxSelects, "attempt change recovery checks partial population");
      assertEquals(5, sink.inboxSelectCount());
      assertEquals(
          2,
          queryInt(
              execution,
              "SELECT count(*) FROM meterproof_stream.stream_inbox WHERE execution_id=?"));
      assertEquals(
          2,
          queryInt(
              execution,
              "SELECT (facts->>'billable_units')::int FROM meterproof_stream.stream_candidates"
                  + " WHERE execution_id=?"));
    }
  }

  private static final class SqlCounts {
    int inboxSelects;
    int inboxInsertExecs;
  }

  private static Driver installCountingDriver(SqlCounts counts) throws SQLException {
    Driver original = DriverManager.getDriver("jdbc:postgresql://postgres:5432/meterproof");
    DriverManager.deregisterDriver(original);
    DriverManager.registerDriver(new CountingDriver(counts));
    return original;
  }

  private static void restoreCountingDriver(Driver original) throws SQLException {
    boolean alreadyRegistered = false;
    for (Driver driver : Collections.list(DriverManager.getDrivers())) {
      if (driver instanceof CountingDriver) DriverManager.deregisterDriver(driver);
      else if (original != null && driver == original) alreadyRegistered = true;
    }
    if (original != null && !alreadyRegistered) DriverManager.registerDriver(original);
  }

  private static final class CountingDriver implements Driver {
    private final org.postgresql.Driver delegate = new org.postgresql.Driver();
    private final SqlCounts counts;

    CountingDriver(SqlCounts counts) {
      this.counts = counts;
    }

    @Override
    public Connection connect(String url, Properties info) throws SQLException {
      if (!acceptsURL(url)) return null;
      Connection real = delegate.connect(url, info);
      if (real == null) return null;
      InvocationHandler handler =
          (proxy, method, args) -> {
            Object result = invoke(real, method, args);
            if (method.getName().startsWith("prepareStatement")
                && args != null
                && args.length > 0
                && args[0] instanceof String sql)
              return wrapStatement((PreparedStatement) result, sql, counts);
            return result;
          };
      return (Connection)
          Proxy.newProxyInstance(
              CandidateSinkPerformanceTest.class.getClassLoader(),
              new Class<?>[] {Connection.class},
              handler);
    }

    @Override
    public boolean acceptsURL(String url) {
      return delegate.acceptsURL(url);
    }

    @Override
    public DriverPropertyInfo[] getPropertyInfo(String url, Properties info) throws SQLException {
      return delegate.getPropertyInfo(url, info);
    }

    @Override
    public int getMajorVersion() {
      return delegate.getMajorVersion();
    }

    @Override
    public int getMinorVersion() {
      return delegate.getMinorVersion();
    }

    @Override
    public boolean jdbcCompliant() {
      return delegate.jdbcCompliant();
    }

    @Override
    public Logger getParentLogger() throws SQLFeatureNotSupportedException {
      return delegate.getParentLogger();
    }
  }

  private static PreparedStatement wrapStatement(
      PreparedStatement real, String sql, SqlCounts counts) {
    boolean inboxSelect =
        sql.stripLeading().startsWith("SELECT") && sql.contains("meterproof_stream.stream_inbox");
    boolean inboxInsert = sql.contains("INSERT INTO meterproof_stream.stream_inbox");
    int[] batchSize = {0};
    InvocationHandler handler =
        (proxy, method, args) -> {
          String name = method.getName();
          if (inboxInsert && "addBatch".equals(name) && (args == null || args.length == 0)) {
            invoke(real, method, args);
            batchSize[0]++;
            return null;
          }
          if (inboxInsert && "clearBatch".equals(name)) {
            Object result = invoke(real, method, args);
            batchSize[0] = 0;
            return result;
          }
          Object result = invoke(real, method, args);
          if (inboxSelect && "executeQuery".equals(name)) counts.inboxSelects++;
          if (inboxInsert && "executeUpdate".equals(name)) counts.inboxInsertExecs++;
          if (inboxInsert && "executeBatch".equals(name)) {
            counts.inboxInsertExecs += batchSize[0];
            batchSize[0] = 0;
          }
          return result;
        };
    return (PreparedStatement)
        Proxy.newProxyInstance(
            CandidateSinkPerformanceTest.class.getClassLoader(),
            new Class<?>[] {PreparedStatement.class},
            handler);
  }

  private static Object invoke(Object target, Method method, Object[] args) throws Throwable {
    try {
      return method.invoke(target, args);
    } catch (InvocationTargetException e) {
      throw e.getCause();
    }
  }
}
