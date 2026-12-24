package io.meterproof.flink;

import com.fasterxml.jackson.databind.*;
import java.nio.file.*;
import java.time.Duration;
import java.util.*;
import org.apache.flink.api.common.eventtime.WatermarkStrategy;
import org.apache.flink.configuration.*;
import org.apache.flink.connector.kafka.source.KafkaSource;
import org.apache.flink.connector.kafka.source.enumerator.initializer.OffsetsInitializer;
import org.apache.flink.runtime.state.*;
import org.apache.flink.streaming.api.environment.StreamExecutionEnvironment;
import org.apache.flink.streaming.api.operators.*;
import org.apache.kafka.common.TopicPartition;

final class CandidateSources {
  static org.apache.flink.streaming.api.datastream.DataStream<String> build(
      StreamExecutionEnvironment env,
      SidecarConfig cfg,
      Map<TopicPartition, Long> starts,
      Map<TopicPartition, Long> ends,
      String order) {
    org.apache.flink.streaming.api.datastream.DataStream<String> inputs = null;
    Set<String> topics = new TreeSet<>();
    for (TopicPartition tp : starts.keySet()) topics.add(tp.topic());
    // One real bounded KafkaSource per topic permits deterministic test consumption delays.
    for (String topic : topics) {
      List<TopicPartition> partitions =
          starts.keySet().stream()
              .filter(tp -> tp.topic().equals(topic))
              .filter(tp -> order == null || order.isEmpty() || ends.get(tp) > starts.get(tp))
              .sorted(Comparator.comparingInt(TopicPartition::partition).reversed())
              .toList();
      if (partitions.isEmpty()) continue;
      int groups = order != null && !order.isEmpty() ? partitions.size() : 1;
      for (int group = 0; group < groups; group++) {
        Set<TopicPartition> selected =
            groups == 1 ? new HashSet<>(partitions) : Set.of(partitions.get(group));
        var stream = createStream(env, cfg, starts, ends, order, topic, group, selected);
        inputs = inputs == null ? stream : inputs.union(stream);
      }
    }
    return inputs;
  }

  private static org.apache.flink.streaming.api.datastream.DataStreamSource<String> createStream(
      StreamExecutionEnvironment env,
      SidecarConfig cfg,
      Map<TopicPartition, Long> starts,
      Map<TopicPartition, Long> ends,
      String order,
      String topic,
      int group,
      Set<TopicPartition> selected) {
    Map<TopicPartition, Long> topicStarts = new HashMap<>(), topicEnds = new HashMap<>();
    for (TopicPartition tp : selected) {
      topicStarts.put(tp, starts.get(tp));
      topicEnds.put(tp, ends.get(tp));
    }
    KafkaSource<String> source =
        KafkaSource.<String>builder()
            .setBootstrapServers("kafka:9092")
            .setGroupId(
                "meterproof-"
                    + cfg.root().path("execution_id").asText()
                    + "-"
                    + topic
                    + "-"
                    + group)
            .setPartitions(new HashSet<>(topicStarts.keySet()))
            .setStartingOffsets(
                OffsetsInitializer.offsets(
                    topicStarts, org.apache.kafka.clients.consumer.OffsetResetStrategy.NONE))
            .setBounded(OffsetsInitializer.offsets(topicEnds))
            .setDeserializer(new RawDeserializer())
            .build();
    boolean gated =
        (System.getenv("METERPROOF_P4_HOLD_EVENT") != null
                && !System.getenv("METERPROOF_P4_HOLD_EVENT").isEmpty())
            || (order != null && !order.isEmpty());
    var stream =
        env.fromSource(
            gated ? new CheckpointGatedKafkaSource(source, topic, group * 2000L) : source,
            watermarks(),
            "sealed-kafka-" + topic + "-" + group);
    return stream;
  }

  /** Unbounded streaming source for the DLQ-isolation lab mode; never used by sealed replay. */
  static org.apache.flink.streaming.api.datastream.DataStream<String> buildStreamingDlq(
      StreamExecutionEnvironment env) {
    KafkaSource<String> source =
        KafkaSource.<String>builder()
            .setBootstrapServers("kafka:9092")
            .setGroupId("meterproof-streaming-dlq")
            .setTopics(
                List.of(
                    "meterproof.app.events.v1",
                    "meterproof.provider.observations.v1",
                    "meterproof.invoice.observations.v1"))
            .setStartingOffsets(
                OffsetsInitializer.committedOffsets(
                    org.apache.kafka.clients.consumer.OffsetResetStrategy.LATEST))
            .setDeserializer(new RawDeserializer())
            .build();
    return env.fromSource(source, watermarks(), "streaming-dlq-kafka");
  }

  private static WatermarkStrategy<String> watermarks() {
    return WatermarkStrategy.<String>forBoundedOutOfOrderness(Duration.ofSeconds(5))
        .withIdleness(Duration.ofSeconds(1))
        .withTimestampAssigner(
            (raw, previous) -> {
              try {
                return java.time.Instant.parse(
                        JsonSupport.JSON
                            .readTree(JsonSupport.JSON.readTree(raw).path("raw").asText())
                            .path("payload")
                            .path("occurred_at")
                            .asText())
                    .toEpochMilli();
              } catch (Exception invalid) {
                return Long.MIN_VALUE;
              }
            });
  }
}
