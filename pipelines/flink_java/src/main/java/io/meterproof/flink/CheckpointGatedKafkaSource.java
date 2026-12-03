package io.meterproof.flink;

import java.util.*;
import java.util.concurrent.CompletableFuture;
import org.apache.flink.api.connector.source.*;
import org.apache.flink.connector.kafka.source.KafkaSource;
import org.apache.flink.connector.kafka.source.enumerator.KafkaSourceEnumState;
import org.apache.flink.connector.kafka.source.split.KafkaPartitionSplit;
import org.apache.flink.core.io.*;

/** Test-only nonblocking availability gate. A real checkpoint completes before first poll. */
final class CheckpointGatedKafkaSource
    implements Source<String, KafkaPartitionSplit, KafkaSourceEnumState> {
  private final KafkaSource<String> delegate;
  private final String topic;
  private final long localDelayMillis;

  CheckpointGatedKafkaSource(KafkaSource<String> delegate) {
    this(delegate, "");
  }

  CheckpointGatedKafkaSource(KafkaSource<String> delegate, String topic) {
    this(delegate, topic, 0);
  }

  CheckpointGatedKafkaSource(KafkaSource<String> delegate, String topic, long delay) {
    this.delegate = delegate;
    this.topic = topic;
    this.localDelayMillis = delay;
  }

  public Boundedness getBoundedness() {
    return delegate.getBoundedness();
  }

  public SplitEnumerator<KafkaPartitionSplit, KafkaSourceEnumState> createEnumerator(
      SplitEnumeratorContext<KafkaPartitionSplit> context) throws Exception {
    return delegate.createEnumerator(context);
  }

  public SplitEnumerator<KafkaPartitionSplit, KafkaSourceEnumState> restoreEnumerator(
      SplitEnumeratorContext<KafkaPartitionSplit> context, KafkaSourceEnumState state)
      throws Exception {
    return delegate.restoreEnumerator(context, state);
  }

  public SimpleVersionedSerializer<KafkaPartitionSplit> getSplitSerializer() {
    return delegate.getSplitSerializer();
  }

  public SimpleVersionedSerializer<KafkaSourceEnumState> getEnumeratorCheckpointSerializer() {
    return delegate.getEnumeratorCheckpointSerializer();
  }

  public SourceReader<String, KafkaPartitionSplit> createReader(SourceReaderContext context)
      throws Exception {
    return new GatedReader(delegate.createReader(context));
  }

  private final class GatedReader implements SourceReader<String, KafkaPartitionSplit> {
    private final SourceReader<String, KafkaPartitionSplit> reader;

    GatedReader(SourceReader<String, KafkaPartitionSplit> reader) {
      this.reader = reader;
    }

    private final CompletableFuture<Void> ready = new CompletableFuture<>();
    private CompletableFuture<Void> delay = CompletableFuture.completedFuture(null);
    private boolean scheduled;
    private boolean endPending;
    private CompletableFuture<Void> endReady;
    private long emitted;
    private TrackingOutput tracked;

    public void start() {
      reader.start();
    }

    public InputStatus pollNext(ReaderOutput<String> output) throws Exception {
      if (!ready.isDone() || !delay.isDone()) return InputStatus.NOTHING_AVAILABLE;
      if (endPending) {
        if (endReady.isDone()) return InputStatus.END_OF_INPUT;
        return InputStatus.NOTHING_AVAILABLE;
      }
      // Kafka caches split outputs; keep one tracker across polls as well.
      if (tracked == null) tracked = new TrackingOutput(output);
      long before = tracked.count;
      InputStatus result = reader.pollNext(tracked);
      String order = System.getenv("METERPROOF_P4_CONSUME_ORDER");
      if (result == InputStatus.END_OF_INPUT && order != null && !order.isEmpty()) {
        endPending = true;
        endReady = new CompletableFuture<>();
        int index = Arrays.asList(order.split(",")).indexOf(topic);
        long hold = (order.split(",").length - index) * 8000L + 2000;
        CompletableFuture.delayedExecutor(hold, java.util.concurrent.TimeUnit.MILLISECONDS)
            .execute(() -> endReady.complete(null));
        return InputStatus.NOTHING_AVAILABLE;
      }
      if (tracked.count > before && order != null && !order.isEmpty()) {
        emitted += tracked.count - before;
        // Ordered test only: let periodic watermarks run between records. After the
        // first APP record, yield to both provider partitions before the far-future
        // APP boundary record. This reuses the sealed Kafka inputs without new rows.
        long pause = topic.equals("meterproof.app.events.v1") && emitted == 1 ? 12000L : 250L;
        delay = new CompletableFuture<>();
        CompletableFuture<Void> pending = delay;
        CompletableFuture.delayedExecutor(pause, java.util.concurrent.TimeUnit.MILLISECONDS)
            .execute(() -> pending.complete(null));
        return InputStatus.NOTHING_AVAILABLE;
      }
      return result;
    }

    public List<KafkaPartitionSplit> snapshotState(long checkpointId) {
      return reader.snapshotState(checkpointId);
    }

    public CompletableFuture<Void> isAvailable() {
      if (!ready.isDone()) return ready;
      if (endPending) return endReady;
      return delay.isDone() ? reader.isAvailable() : delay;
    }

    public void addSplits(List<KafkaPartitionSplit> splits) {
      reader.addSplits(splits);
    }

    public void notifyNoMoreSplits() {
      reader.notifyNoMoreSplits();
    }

    public void handleSourceEvents(SourceEvent event) {
      reader.handleSourceEvents(event);
    }

    public void notifyCheckpointComplete(long id) throws Exception {
      reader.notifyCheckpointComplete(id);
      if (!scheduled) {
        scheduled = true;
        String order = System.getenv("METERPROOF_P4_CONSUME_ORDER");
        int index = order == null ? 0 : Arrays.asList(order.split(",")).indexOf(topic);
        if (index * 8000L + localDelayMillis > 0) {
          delay = new CompletableFuture<>();
          CompletableFuture<Void> pending = delay;
          CompletableFuture.delayedExecutor(
                  Math.max(0, index) * 8000L + localDelayMillis,
                  java.util.concurrent.TimeUnit.MILLISECONDS)
              .execute(() -> pending.complete(null));
        }
        ready.complete(null);
      }
    }

    public void notifyCheckpointAborted(long id) throws Exception {
      reader.notifyCheckpointAborted(id);
    }

    public void pauseOrResumeSplits(Collection<String> pause, Collection<String> resume) {
      reader.pauseOrResumeSplits(pause, resume);
    }

    public void close() throws Exception {
      reader.close();
    }
  }

  /** Observe actual emissions, including Kafka's per-split outputs. Holds never signal activity. */
  private static final class TrackingOutput implements ReaderOutput<String> {
    private final ReaderOutput<String> delegate;
    private long count;

    TrackingOutput(ReaderOutput<String> delegate) {
      this.delegate = delegate;
    }

    public void collect(String value) {
      count++;
      delegate.markActive();
      delegate.collect(value);
    }

    public void collect(String value, long timestamp) {
      count++;
      delegate.markActive();
      delegate.collect(value, timestamp);
    }

    public void emitWatermark(org.apache.flink.api.common.eventtime.Watermark watermark) {
      delegate.emitWatermark(watermark);
    }

    public void markIdle() {
      delegate.markIdle();
    }

    public void markActive() {
      /* Activity is signalled only by collect. */
    }

    public SourceOutput<String> createOutputForSplit(String split) {
      SourceOutput<String> target = delegate.createOutputForSplit(split);
      return new SourceOutput<>() {
        public void collect(String value) {
          count++;
          target.markActive();
          target.collect(value);
        }

        public void collect(String value, long timestamp) {
          count++;
          target.markActive();
          target.collect(value, timestamp);
        }

        public void emitWatermark(org.apache.flink.api.common.eventtime.Watermark watermark) {
          target.emitWatermark(watermark);
        }

        public void markIdle() {
          target.markIdle();
        }

        public void markActive() {
          /* Activity is signalled only by collect. */
        }
      };
    }

    public void releaseOutputForSplit(String split) {
      delegate.releaseOutputForSplit(split);
    }
  }
}
