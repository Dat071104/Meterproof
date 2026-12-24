package io.meterproof.flink;

import java.time.Duration;
import org.apache.flink.api.common.eventtime.WatermarkStrategy;

final class WatermarkAndClosurePolicy {
  static final Duration MAX_OUT_OF_ORDERNESS = Duration.ofSeconds(5),
      PARTITION_IDLENESS = Duration.ofSeconds(1);

  static WatermarkStrategy<ValidatedReceipt> boundedWatermarkStrategy() {
    return WatermarkStrategy.<ValidatedReceipt>forBoundedOutOfOrderness(MAX_OUT_OF_ORDERNESS)
        .withIdleness(PARTITION_IDLENESS)
        .withTimestampAssigner(
            (r, previous) -> java.time.Instant.parse(r.field("occurred_at")).toEpochMilli());
  }
}
