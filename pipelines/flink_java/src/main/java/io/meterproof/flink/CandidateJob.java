package io.meterproof.flink;

import com.fasterxml.jackson.databind.*;
import java.nio.file.*;
import java.time.Duration;
import java.util.*;
import org.apache.flink.api.common.RuntimeExecutionMode;
import org.apache.flink.api.common.typeinfo.Types;
import org.apache.flink.configuration.*;
import org.apache.flink.runtime.state.*;
import org.apache.flink.streaming.api.environment.StreamExecutionEnvironment;
import org.apache.flink.streaming.api.operators.*;
import org.apache.kafka.common.TopicPartition;

/** Finite sealed replay. No live source DB reads, no publication, no state TTL. */
public final class CandidateJob {
  public static void main(String[] args) throws Exception {
    if (args.length != 3)
      throw new IllegalArgumentException("sidecar path, bounds path, evidence directory required");
    String sidecar = Files.readString(Path.of(args[0]));
    SidecarConfig cfg = SidecarConfig.fromJson(sidecar);
    String bounds = Files.readString(Path.of(args[1]));
    JsonNode vector = JsonSupport.JSON.readTree(bounds);
    Map<TopicPartition, Long> starts = new HashMap<>(), ends = new HashMap<>();
    for (JsonNode p : vector) {
      TopicPartition tp = new TopicPartition(p.path("topic").asText(), p.path("partition").asInt());
      JsonSupport.require(!starts.containsKey(tp), "duplicate partition");
      long start = p.path("start").asLong(-1), end = p.path("end").asLong(-1);
      JsonSupport.require(start >= 0 && end >= start, "invalid bounds");
      starts.put(tp, start);
      ends.put(tp, end);
    }
    Configuration config = checkpointConfiguration();
    StreamExecutionEnvironment env = StreamExecutionEnvironment.getExecutionEnvironment();
    env.setRuntimeMode(RuntimeExecutionMode.STREAMING);
    env.setParallelism(1);
    env.configure(config);
    String order = System.getenv("METERPROOF_P4_CONSUME_ORDER");
    // Explicit ordered-test interval; the production 5 s bound / 1 s idleness stay unchanged.
    if (order != null && !order.isEmpty()) env.getConfig().setAutoWatermarkInterval(50L);
    if ("streaming-dlq".equals(System.getenv("METERPROOF_FLINK_MODE"))) {
      // Env-gated streaming mode: schema failures route to the DLQ side output; default sealed
      // replay path below is unchanged.
      var source = CandidateSources.buildStreamingDlq(env);
      var guarded = source.process(new SchemaGuardOperator());
      guarded.getSideOutput(SchemaGuardOperator.DLQ_TAG).sinkTo(SchemaGuardOperator.dlqSink());
      guarded.transform(
          "independent-candidate", Types.STRING, new CandidateOperator(sidecar, bounds, args[2]));
      env.execute("meterproof-independent-candidate-streaming-dlq");
      return;
    }
    var inputs = CandidateSources.build(env, cfg, starts, ends, order);
    if (inputs == null) throw new IllegalArgumentException("no source partitions");
    inputs.transform(
        "independent-candidate", Types.STRING, new CandidateOperator(sidecar, bounds, args[2]));
    env.execute("meterproof-independent-candidate");
  }

  private static Configuration checkpointConfiguration() {
    Configuration config = new Configuration();
    config.set(
        CheckpointingOptions.CHECKPOINTS_DIRECTORY, "file:///opt/meterproof/checkpoints/candidate");
    config.set(CheckpointingOptions.CHECKPOINTING_INTERVAL, Duration.ofMillis(500));
    config.set(CheckpointingOptions.ENABLE_CHECKPOINTS_AFTER_TASKS_FINISH, true);
    config.set(RestartStrategyOptions.RESTART_STRATEGY, "fixed-delay");
    config.set(RestartStrategyOptions.RESTART_STRATEGY_FIXED_DELAY_ATTEMPTS, 3);
    config.set(RestartStrategyOptions.RESTART_STRATEGY_FIXED_DELAY_DELAY, Duration.ofSeconds(5));
    config.set(
        CheckpointingOptions.EXTERNALIZED_CHECKPOINT_RETENTION,
        ExternalizedCheckpointRetention.RETAIN_ON_CANCELLATION);
    return config;
  }
}
