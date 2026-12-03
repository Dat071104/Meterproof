package io.meterproof.flink;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.time.Duration;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import org.apache.flink.api.common.RuntimeExecutionMode;
import org.apache.flink.api.common.eventtime.WatermarkStrategy;
import org.apache.flink.api.common.serialization.SimpleStringSchema;
import org.apache.flink.configuration.CheckpointingOptions;
import org.apache.flink.configuration.Configuration;
import org.apache.flink.configuration.ExternalizedCheckpointRetention;
import org.apache.flink.configuration.RestartStrategyOptions;
import org.apache.flink.connector.kafka.source.KafkaSource;
import org.apache.flink.connector.kafka.source.enumerator.initializer.OffsetsInitializer;
import org.apache.flink.core.execution.CheckpointingMode;
import org.apache.flink.streaming.api.environment.StreamExecutionEnvironment;
import org.apache.kafka.common.TopicPartition;

/**
 * D11 pinned-version compatibility probe for Flink 2.2.1 + flink-connector-kafka 5.0.0-2.2.
 *
 * <p>Tests explicit STREAMING mode, bounded KafkaSource offsets, checkpointing after tasks finish,
 * and a durable notifyCheckpointComplete record covering non-blocking endInput finalization.
 * This lifecycle probe does not certify the P4.3 JDBC sink or recovery.
 */
public class CheckpointCompatibilityProbe {
    public static void main(String[] args) throws Exception {
        Map<String, String> params = parseArgs(args);
        String bootstrap = params.getOrDefault("bootstrap-servers", "kafka:9092");
        String topic = params.get("topic");
        int partition = Integer.parseInt(params.getOrDefault("partition", "0"));
        long startOffset = Long.parseLong(params.getOrDefault("start-offset", "0"));
        long endOffset = Long.parseLong(params.getOrDefault("end-offset", "1"));
        if (topic == null || !topic.matches("[A-Za-z0-9._-]+")
                || partition < 0 || startOffset < 0 || endOffset < startOffset) {
            throw new IllegalArgumentException("valid topic/partition and [start,end) required");
        }
        String checkpointDir =
                params.getOrDefault("checkpoint-dir", "file:///opt/meterproof/checkpoints/probe");
        long checkpointIntervalMs =
                Long.parseLong(params.getOrDefault("checkpoint-interval-ms", "500"));
        String executionId = params.get("execution-id");
        if (executionId == null || !executionId.matches("[A-Za-z0-9-]+")) throw new IllegalArgumentException("execution-id required");
        String evidenceFile =
                params.getOrDefault(
                        "evidence-file", "/opt/meterproof/checkpoints/probe-evidence");

        Configuration config = new Configuration();
        config.set(CheckpointingOptions.CHECKPOINTS_DIRECTORY, checkpointDir);
        config.set(
                CheckpointingOptions.CHECKPOINTING_INTERVAL,
                Duration.ofMillis(checkpointIntervalMs));
        config.set(
                CheckpointingOptions.CHECKPOINTING_CONSISTENCY_MODE, CheckpointingMode.EXACTLY_ONCE);
        config.set(
                CheckpointingOptions.EXTERNALIZED_CHECKPOINT_RETENTION,
                ExternalizedCheckpointRetention.RETAIN_ON_CANCELLATION);
        // false is exposed only for the D11 negative control.
        String afterFinish = params.getOrDefault("checkpoints-after-finish", "true");
        if (!afterFinish.equals("true") && !afterFinish.equals("false")) {
            throw new IllegalArgumentException("checkpoints-after-finish must be true or false");
        }
        config.set(CheckpointingOptions.ENABLE_CHECKPOINTS_AFTER_TASKS_FINISH,
                Boolean.parseBoolean(afterFinish));
        config.set(RestartStrategyOptions.RESTART_STRATEGY, "fixed-delay");
        config.set(RestartStrategyOptions.RESTART_STRATEGY_FIXED_DELAY_ATTEMPTS, 0);
        config.set(
                RestartStrategyOptions.RESTART_STRATEGY_FIXED_DELAY_DELAY, Duration.ofSeconds(1));

        StreamExecutionEnvironment env = StreamExecutionEnvironment.getExecutionEnvironment();
        env.setRuntimeMode(RuntimeExecutionMode.STREAMING);
        env.setParallelism(1);
        env.configure(config);

        TopicPartition tp = new TopicPartition(topic, partition);
        Map<TopicPartition, Long> startMap = Map.of(tp, startOffset);
        Map<TopicPartition, Long> endMap = Map.of(tp, endOffset);

        KafkaSource<String> source =
                KafkaSource.<String>builder()
                        .setBootstrapServers(bootstrap)
                        .setGroupId("meterproof-d11-probe")
                        .setPartitions(java.util.Set.of(tp))
                        .setStartingOffsets(OffsetsInitializer.offsets(startMap, org.apache.kafka.clients.consumer.OffsetResetStrategy.NONE))
                        .setBounded(OffsetsInitializer.offsets(endMap))
                        .setValueOnlyDeserializer(new SimpleStringSchema(StandardCharsets.UTF_8))
                        .build();

        env.fromSource(source, WatermarkStrategy.noWatermarks(), "probe-kafka-source")
                .transform("probe-finalization", org.apache.flink.api.common.typeinfo.Types.STRING,
                    new FinalizationOperator(executionId, evidenceFile, topic, partition,
                            startOffset, endOffset));

        env.execute("meterproof-d11-checkpoint-probe");
    }

    private static Map<String, String> parseArgs(String[] args) {
        Map<String, String> out = new HashMap<>();
        for (int i = 0; i + 1 < args.length; i += 2) {
            if (args[i].startsWith("--")) {
                out.put(args[i].substring(2), args[i + 1]);
            }
        }
        return out;
    }

    /** Terminal state is snapshotted before its durable completion record is written. */
    private static class FinalizationOperator extends org.apache.flink.streaming.api.operators.AbstractStreamOperator<String>
            implements org.apache.flink.streaming.api.operators.OneInputStreamOperator<String, String>,
                       org.apache.flink.streaming.api.operators.BoundedOneInput {
        private final String executionId;
        private final String evidenceDir;
        private final long expectedCount;
        private final String topic;
        private final int partition;
        private final long startOffset;
        private final long endOffset;
        private long count;
        private boolean finalized;
        private long coveringCheckpoint = -1;
        private boolean committed;
        private transient org.apache.flink.api.common.state.ListState<String> terminalState;

        FinalizationOperator(String executionId, String evidenceDir, String topic, int partition,
                long startOffset, long endOffset) {
            this.executionId = executionId;
            this.evidenceDir = evidenceDir;
            this.topic = topic;
            this.partition = partition;
            this.startOffset = startOffset;
            this.endOffset = endOffset;
            this.expectedCount = endOffset - startOffset;
        }

        @Override
        public void initializeState(org.apache.flink.runtime.state.StateInitializationContext context) throws Exception {
            super.initializeState(context);
            terminalState = context.getOperatorStateStore().getListState(
                new org.apache.flink.api.common.state.ListStateDescriptor<>("terminal-finalization", String.class));
        }

        @Override
        public void processElement(org.apache.flink.streaming.runtime.streamrecord.StreamRecord<String> record) {
            count++;
        }

        @Override
        public void snapshotState(org.apache.flink.runtime.state.StateSnapshotContext context) throws Exception {
            super.snapshotState(context);
            if (finalized && coveringCheckpoint < 0) {
                coveringCheckpoint = context.getCheckpointId();
            }
            terminalState.update(List.of(executionId + ":" + count + ":" + finalized
                    + ":" + coveringCheckpoint));
        }

        @Override
        public void notifyCheckpointComplete(long checkpointId) throws Exception {
            super.notifyCheckpointComplete(checkpointId);
            if (!finalized || coveringCheckpoint < 0 || checkpointId < coveringCheckpoint || committed) return;
            String body = "{\"execution_id\":\"" + executionId
                + "\",\"job_id\":\"" + getContainingTask().getEnvironment().getJobID()
                + "\",\"covering_checkpoint_id\":" + coveringCheckpoint
                + ",\"checkpoint_id\":" + checkpointId + ",\"final_count\":" + count
                + ",\"topic\":\"" + topic + "\",\"partition\":" + partition
                + ",\"start_offset\":" + startOffset + ",\"end_offset\":" + endOffset
                + ",\"covering_snapshot_finalized\":true,\"finalized\":true}\n";
            Path directory = Path.of(evidenceDir, executionId);
            Files.createDirectories(directory);
            durableWrite(directory.resolve("commit.json"), body);
            try (java.nio.channels.FileChannel channel = java.nio.channels.FileChannel.open(
                    directory, StandardOpenOption.READ)) {
                channel.force(true);
            }
            committed = true;
        }

        private static void durableWrite(Path path, String body) throws IOException {
            try (java.nio.channels.FileChannel channel = java.nio.channels.FileChannel.open(path,
                    StandardOpenOption.CREATE_NEW, StandardOpenOption.WRITE)) {
                java.nio.ByteBuffer bytes = StandardCharsets.UTF_8.encode(body);
                while (bytes.hasRemaining()) channel.write(bytes);
                channel.force(true);
            }
        }

        @Override
        public void endInput() throws Exception {
            if (count != expectedCount) throw new IllegalStateException("endpoint count not covered: " + count);
            finalized = true;
            // FLIP-147 takes the final checkpoint after finish/endInput return.
            // Waiting here prevents snapshotState and notifyCheckpointComplete from running.
        }
    }
}
