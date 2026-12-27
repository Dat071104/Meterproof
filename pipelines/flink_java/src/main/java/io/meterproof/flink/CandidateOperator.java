package io.meterproof.flink;

import com.fasterxml.jackson.databind.*;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.nio.file.*;
import java.time.Duration;
import java.util.*;
import org.apache.flink.configuration.*;
import org.apache.flink.runtime.state.*;
import org.apache.flink.streaming.api.operators.*;

final class CandidateOperator extends AbstractStreamOperator<String>
    implements OneInputStreamOperator<String, String>, BoundedOneInput {
  private final String sidecar, bounds, evidence;
  private transient SidecarConfig cfg;
  private transient JdbcCandidateSink sink;
  private transient org.apache.flink.api.common.state.ListState<String> state;
  private transient org.apache.flink.api.common.state.ListState<String> terminalState;
  private final List<String> deliveries = new ArrayList<>();
  private transient Map<String, ValidatedReceipt> observations;
  private transient Map<String, List<String>> casesByReceiptId;
  private transient Map<String, List<ValidatedReceipt>> observationsByCase;
  private transient Set<String> dirtyCases;
  private transient JsonNode boundsNode;
  private transient Path timingDir;
  private transient Map<String, Long> progress;
  private String readAttempt;
  private long watermark = Long.MIN_VALUE;
  private boolean finalized;
  private long covering = -1;
  private boolean committed;
  private long lastCompleted = -1;
  private static final int DEFERRED_MIN_OBSERVATIONS = 64;

  CandidateOperator(String sidecar, String bounds, String evidence) {
    this.sidecar = sidecar;
    this.bounds = bounds;
    this.evidence = evidence;
  }

  public void initializeState(StateInitializationContext context) throws Exception {
    super.initializeState(context);
    cfg = SidecarConfig.fromJson(sidecar);
    boundsNode = JsonSupport.JSON.readTree(bounds);
    casesByReceiptId = buildCasesByReceiptId(cfg);
    state =
        context
            .getOperatorStateStore()
            .getListState(
                new org.apache.flink.api.common.state.ListStateDescriptor<>(
                    "raw-observations", String.class));
    terminalState =
        context
            .getOperatorStateStore()
            .getListState(
                new org.apache.flink.api.common.state.ListStateDescriptor<>(
                    "candidate-terminal", String.class));
    observations = new TreeMap<>();
    observationsByCase = new HashMap<>();
    for (String caseId : cfg.caseIds()) observationsByCase.put(caseId, new ArrayList<>());
    dirtyCases = new HashSet<>();
    progress = new TreeMap<>();
    readAttempt = UUID.randomUUID().toString();
    timingDir =
        Path.of(evidence, cfg.root().path("execution_id").asText(), "event-time", readAttempt);
    Files.createDirectories(timingDir);
    for (String raw : state.get()) {
      deliveries.add(raw);
      rebuild(raw);
    }
    for (var entry : observationsByCase.entrySet()) {
      if (entry.getValue().size() > DEFERRED_MIN_OBSERVATIONS) dirtyCases.add(entry.getKey());
    }
    for (String terminal : terminalState.get()) {
      JsonNode saved = JsonSupport.JSON.readTree(terminal);
      JsonSupport.require(
          saved.path("execution_id").asText().equals(cfg.root().path("execution_id").asText()),
          "restored execution differs");
      finalized = saved.path("finalized").asBoolean();
      covering = saved.path("covering_checkpoint_id").asLong(-1);
      watermark = saved.path("watermark_ms").asLong(Long.MIN_VALUE);
      if (finalized) {
        Path restored =
            Path.of(evidence, cfg.root().path("execution_id").asText(), "restored-finalized.json");
        Files.createDirectories(restored.getParent());
        CompletionFiles.publish(restored, saved);
      }
    }
  }

  public void open() throws Exception {
    super.open();
    sink = new JdbcCandidateSink(cfg);
  }

  private ValidatedReceipt rebuild(String raw) throws Exception {
    JsonNode d = JsonSupport.JSON.readTree(raw);
    String topic = d.path("topic").asText();
    int partition = d.path("partition").asInt();
    long offset = d.path("offset").asLong();
    ValidatedReceipt receipt =
        ReceiptValidator.parseAndValidate(topic, partition, offset, d.path("raw").asText());
    progress.put(topic + ":" + partition, offset + 1);
    if (!cfg.tenantId().equals(receipt.field("tenant_id"))) return receipt;
    JsonNode meta = cfg.meta(receipt.sourceReceiptId());
    JsonSupport.require(!meta.isMissingNode(), "undeclared in-scope event");
    JsonSupport.require(
        meta.path("payload_sha256")
            .asText()
            .equals(receipt.envelope().path("source_identity").path("payload_sha256").asText()),
        "sealed payload differs");
    ValidatedReceipt previous = observations.putIfAbsent(receipt.identity(), receipt);
    if (previous != null)
      JsonSupport.require(previous.payload().equals(receipt.payload()), "changed payload");
    else
      for (String caseId : casesByReceiptId.getOrDefault(receipt.sourceReceiptId(), List.of()))
        observationsByCase.computeIfAbsent(caseId, k -> new ArrayList<>()).add(receipt);
    progress.put(topic + ":" + partition, offset + 1);
    return receipt;
  }

  static Map<String, List<String>> buildCasesByReceiptId(SidecarConfig cfg) {
    Map<String, List<String>> index = new HashMap<>();
    cfg.root()
        .path("candidate_receipt_ids")
        .fields()
        .forEachRemaining(
            entry -> {
              String caseId = entry.getKey();
              for (JsonNode id : entry.getValue())
                index.computeIfAbsent(id.asText(), k -> new ArrayList<>()).add(caseId);
            });
    return index;
  }

  static Map<String, CandidateResult> evaluateAffectedCases(
      String receiptId,
      Map<String, List<String>> casesByReceiptId,
      Map<String, List<ValidatedReceipt>> observationsByCase,
      SidecarConfig cfg) {
    Map<String, CandidateResult> out = new TreeMap<>();
    for (String caseId : casesByReceiptId.getOrDefault(receiptId, List.of()))
      out.put(
          caseId,
          CandidateEvaluator.evaluateCase(
              caseId, observationsByCase.getOrDefault(caseId, List.of()), cfg));
    return out;
  }

  private Map<String, CandidateResult> results() {
    Map<String, CandidateResult> out = new TreeMap<>();
    for (String id : cfg.caseIds())
      out.put(
          id,
          CandidateEvaluator.evaluateCase(
              id, observationsByCase.getOrDefault(id, List.of()), cfg));
    return out;
  }

  public void processElement(
      org.apache.flink.streaming.runtime.streamrecord.StreamRecord<String> record)
      throws Exception {
    ValidatedReceipt r;
    try {
      r = rebuild(record.getValue());
    } catch (Exception failure) {
      JsonNode d = JsonSupport.JSON.readTree(record.getValue());
      sink.reject(
          d.path("topic").asText(),
          d.path("partition").asInt(),
          d.path("offset").asLong(),
          d.path("raw").asText(),
          failure instanceof ReceiptValidationException
              ? ((ReceiptValidationException) failure).reasonCode()
              : "SOURCE_CUT_REJECTED",
          readAttempt);
      throw failure;
    }
    if (timingDir == null) {
      timingDir =
          Path.of(evidence, cfg.root().path("execution_id").asText(), "event-time", readAttempt);
      Files.createDirectories(timingDir);
    }
    ObjectNode observed = JsonSupport.JSON.createObjectNode();
    observed.put("source_receipt_id", r.sourceReceiptId());
    observed.put("source_kind", r.field("source_kind"));
    observed.put("occurred_at_ms", java.time.Instant.parse(r.field("occurred_at")).toEpochMilli());
    observed.put("watermark_before_ms", watermark);
    observed.set(
        "ignored_transport_fields", JsonSupport.JSON.valueToTree(r.unknownEnvelopeFields()));
    Files.writeString(
        timingDir.resolve(
            JsonSupport.sha(r.topic() + ":" + r.partition() + ":" + r.offset()) + ".json"),
        JsonSupport.canonical(observed),
        StandardOpenOption.CREATE_NEW);
    deliveries.add(record.getValue());
    if (!cfg.tenantId().equals(r.field("tenant_id"))) {
      sink.auditOutOfScope(r, readAttempt);
      return;
    }
    String holdEvent = System.getenv("METERPROOF_P4_HOLD_EVENT");
    boolean hold = holdEvent != null && holdEvent.equals(r.field("source_event_id"));
    boolean applied =
        sink.apply(r, observations.values(), affectedResults(r.sourceReceiptId(), hold), readAttempt);
    if (!applied) {
      for (String caseId : casesByReceiptId.getOrDefault(r.sourceReceiptId(), List.of())) {
        if (observationsByCase.getOrDefault(caseId, List.of()).size()
            > DEFERRED_MIN_OBSERVATIONS) {
          dirtyCases.add(caseId);
        }
      }
    }
    testCommitBarrier(r);
  }

  private Map<String, CandidateResult> affectedResults(String receiptId, boolean holdEvent) {
    Map<String, CandidateResult> out = new TreeMap<>();
    List<String> affected = casesByReceiptId.getOrDefault(receiptId, List.of());
    for (String caseId : affected) {
      List<ValidatedReceipt> slice =
          observationsByCase.getOrDefault(caseId, List.of());
      boolean defer = slice.size() > DEFERRED_MIN_OBSERVATIONS;
      boolean boundary = slice.size() % DEFERRED_MIN_OBSERVATIONS == 0;
      if (!defer || boundary || holdEvent) {
        out.put(caseId, CandidateEvaluator.evaluateCase(caseId, slice, cfg));
        dirtyCases.remove(caseId);
      } else {
        dirtyCases.add(caseId);
      }
    }
    if (holdEvent)
      for (String caseId : new ArrayList<>(dirtyCases)) {
        List<ValidatedReceipt> slice = observationsByCase.getOrDefault(caseId, List.of());
        out.put(caseId, CandidateEvaluator.evaluateCase(caseId, slice, cfg));
        dirtyCases.remove(caseId);
      }
    return out;
  }

  private void flushDirtyCandidates() throws Exception {
    if (dirtyCases == null || dirtyCases.isEmpty() || sink == null) return;
    Map<String, CandidateResult> flush = new TreeMap<>();
    for (String caseId : new ArrayList<>(dirtyCases))
      flush.put(
          caseId,
          CandidateEvaluator.evaluateCase(
              caseId, observationsByCase.getOrDefault(caseId, List.of()), cfg));
    sink.flushCandidates(flush, readAttempt);
    dirtyCases.clear();
  }

  /**
   * T03-only blocking crash barrier: deliberately prevents checkpointing after JDBC commit. This
   * bounded fault injection never runs in endInput or finish.
   */
  private void testCommitBarrier(ValidatedReceipt r) throws Exception {
    if (!r.field("source_event_id").equals(System.getenv("METERPROOF_P4_HOLD_EVENT"))) return;
    Path directory = Path.of(evidence, cfg.root().path("execution_id").asText());
    Files.createDirectories(directory);
    Path marker = directory.resolve("COMMIT.json");
    if (Files.exists(marker)) return;
    ObjectNode body = JsonSupport.JSON.createObjectNode();
    body.put("execution_id", cfg.root().path("execution_id").asText());
    body.put("event_id", r.field("source_event_id"));
    body.put("topic", r.topic());
    body.put("partition", r.partition());
    body.put("offset", r.offset());
    body.put("read_attempt_id", readAttempt);
    try (var channel =
        java.nio.channels.FileChannel.open(
            marker, StandardOpenOption.CREATE_NEW, StandardOpenOption.WRITE)) {
      var bytes = java.nio.charset.StandardCharsets.UTF_8.encode(JsonSupport.canonical(body));
      while (bytes.hasRemaining()) channel.write(bytes);
      channel.force(true);
    }
    long deadline = System.nanoTime() + Duration.ofSeconds(90).toNanos();
    while (!Files.exists(directory.resolve("release"))) {
      if (System.nanoTime() > deadline)
        throw new IllegalStateException("test commit barrier deadline");
      Thread.sleep(200);
    }
  }

  @Override
  public void processWatermark(org.apache.flink.streaming.api.watermark.Watermark value)
      throws Exception {
    watermark = value.getTimestamp();
    super.processWatermark(value);
  }

  public void endInput() throws Exception {
    JsonNode vector = boundsNode;
    for (JsonNode p : vector) {
      long start = p.path("start").asLong(), end = p.path("end").asLong();
      if (end > start)
        JsonSupport.require(
            progress.getOrDefault(p.path("topic").asText() + ":" + p.path("partition").asInt(), -1L)
                == end,
            "endpoint not covered");
    }
    Set<String> expected = new TreeSet<>();
    cfg.root().path("receipt_metadata").fieldNames().forEachRemaining(expected::add);
    Set<String> observed = new TreeSet<>();
    observations.values().forEach(r -> observed.add(r.sourceReceiptId()));
    JsonSupport.require(expected.equals(observed), "sealed membership differs");
    if (!observations.isEmpty())
      JsonSupport.require(
          sink.apply(
              observations.values().iterator().next(),
              observations.values(),
              results(),
              readAttempt),
          "inbox state not reconstructed");
    flushDirtyCandidates();
    JsonSupport.require(watermark == Long.MAX_VALUE, "terminal event-time watermark not observed");
    CoverageClosure.validate(observations.values(), cfg);
    sink.finalizeCandidates(watermark);
    finalized = true;
  }

  public void snapshotState(StateSnapshotContext context) throws Exception {
    flushDirtyCandidates();
    super.snapshotState(context);
    if (finalized && covering < 0) covering = context.getCheckpointId();
    state.update(deliveries);
    ObjectNode terminal = JsonSupport.JSON.createObjectNode();
    terminal.put("execution_id", cfg.root().path("execution_id").asText());
    terminal.put("finalized", finalized);
    terminal.put("watermark_ms", watermark);
    terminal.put("covering_checkpoint_id", covering);
    terminal.set("endpoints", boundsNode);
    terminalState.update(List.of(JsonSupport.canonical(terminal)));
    ObjectNode snapshot = terminal.deepCopy();
    snapshot.put("snapshot_checkpoint_id", context.getCheckpointId());
    snapshot.set("observed_progress", JsonSupport.JSON.valueToTree(progress));
    snapshot.put("raw_count", deliveries.size());
    Path directory = Path.of(evidence, cfg.root().path("execution_id").asText(), "snapshots");
    Files.createDirectories(directory);
    Files.writeString(
        directory.resolve("checkpoint-" + context.getCheckpointId() + ".json"),
        JsonSupport.canonical(snapshot),
        StandardOpenOption.CREATE_NEW);
  }

  public void notifyCheckpointComplete(long checkpointId) throws Exception {
    super.notifyCheckpointComplete(checkpointId);
    lastCompleted = checkpointId;
    if (!finalized || covering < 0 || checkpointId < covering || committed) return;
    var rows = candidateRows();
    String digest = JsonSupport.sha(JsonSupport.canonical(rows));
    String jobId = getContainingTask().getEnvironment().getJobID().toString();
    var terminal =
        sink.commitReceipt(
            digest, boundsNode, watermark, covering, checkpointId, jobId);
    terminalFault("after-db");
    long seq = terminal.sequence();
    ObjectNode receipt = JsonSupport.JSON.createObjectNode();
    receipt.put("execution_id", cfg.root().path("execution_id").asText());
    receipt.put("descriptor_sha256", cfg.root().path("descriptor_sha256").asText());
    receipt.put("source_manifest_sha256", cfg.root().path("source_manifest_sha256").asText());
    receipt.put("job_id", getContainingTask().getEnvironment().getJobID().toString());
    receipt.put("covering_checkpoint_id", covering);
    receipt.put("checkpoint_id", terminal.completedCheckpoint());
    receipt.put("covering_snapshot_finalized", true);
    receipt.put("finalized", true);
    receipt.put("final_watermark_ms", watermark);
    receipt.put("sink_commit_seq", seq);
    receipt.put("canonical_digest", digest);
    receipt.set("endpoints", boundsNode);
    receipt.set("candidates", rows);
    Path directory = Path.of(evidence, cfg.root().path("execution_id").asText());
    Files.createDirectories(directory);
    CompletionFiles.publish(directory.resolve("completion.json"), receipt);
    terminalFault("after-file");
    committed = true;
  }

  private void terminalFault(String boundary) throws Exception {
    if (!boundary.equals(System.getenv("METERPROOF_P4_TERMINAL_FAULT"))) return;
    Path marker =
        Path.of(evidence, cfg.root().path("execution_id").asText(), "fault-" + boundary + ".once");
    Files.createDirectories(marker.getParent());
    if (Files.exists(marker)) return;
    Files.writeString(
        marker, "terminal fault after durable boundary", StandardOpenOption.CREATE_NEW);
    throw new IllegalStateException("test terminal crash " + boundary);
  }

  private com.fasterxml.jackson.databind.node.ArrayNode candidateRows() {
    var rows = JsonSupport.JSON.createArrayNode();
    for (var entry : results().entrySet()) {
      ObjectNode row = rows.addObject();
      row.put("case_id", entry.getKey());
      row.put("origin", cfg.root().path("origin").asText());
      row.set("facts", entry.getValue().facts());
    }
    return rows;
  }

  public void close() throws Exception {
    if (sink != null) sink.close();
    super.close();
  }
}
