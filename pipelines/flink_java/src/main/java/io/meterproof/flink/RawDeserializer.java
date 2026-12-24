package io.meterproof.flink;

import com.fasterxml.jackson.databind.*;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.nio.file.*;
import java.util.*;
import org.apache.flink.api.common.typeinfo.Types;
import org.apache.flink.configuration.*;
import org.apache.flink.connector.kafka.source.reader.deserializer.KafkaRecordDeserializationSchema;
import org.apache.flink.runtime.state.*;
import org.apache.flink.streaming.api.operators.*;

final class RawDeserializer implements KafkaRecordDeserializationSchema<String> {
  public org.apache.flink.api.common.typeinfo.TypeInformation<String> getProducedType() {
    return Types.STRING;
  }

  public void deserialize(
      org.apache.kafka.clients.consumer.ConsumerRecord<byte[], byte[]> record,
      org.apache.flink.util.Collector<String> out)
      throws java.io.IOException {
    ObjectNode node = JsonSupport.JSON.createObjectNode();
    node.put("topic", record.topic());
    node.put("partition", record.partition());
    node.put("offset", record.offset());
    node.put(
        "raw",
        record.value() == null
            ? null
            : new String(record.value(), java.nio.charset.StandardCharsets.UTF_8));
    out.collect(JsonSupport.JSON.writeValueAsString(node));
  }
}
