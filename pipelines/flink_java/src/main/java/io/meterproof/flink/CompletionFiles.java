package io.meterproof.flink;

import com.fasterxml.jackson.databind.JsonNode;
import java.io.IOException;
import java.nio.channels.FileChannel;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.UUID;

/** Durable, recoverable terminal publication; never accepts conflicting existing contents. */
final class CompletionFiles {
  static void publish(Path path, JsonNode receipt) throws IOException {
    Files.createDirectories(path.getParent());
    if (Files.exists(path)) {
      validate(path, receipt);
      return;
    }
    Path temporary = path.resolveSibling(path.getFileName() + "." + UUID.randomUUID() + ".tmp");
    try (FileChannel channel =
        FileChannel.open(temporary, StandardOpenOption.CREATE_NEW, StandardOpenOption.WRITE)) {
      var bytes = StandardCharsets.UTF_8.encode(JsonSupport.canonical(receipt));
      while (bytes.hasRemaining()) channel.write(bytes);
      channel.force(true);
    }
    // Serial executor ownership is enforced by the durable execution identity.
    if (Files.exists(path)) {
      validate(path, receipt);
      Files.delete(temporary);
      return;
    }
    Files.move(temporary, path, StandardCopyOption.ATOMIC_MOVE);
    try (FileChannel directory = FileChannel.open(path.getParent(), StandardOpenOption.READ)) {
      directory.force(true);
    }
    validate(path, receipt);
  }

  private static void validate(Path path, JsonNode receipt) throws IOException {
    JsonNode existing = JsonSupport.JSON.readTree(Files.readString(path));
    if (!JsonSupport.canonical(existing).equals(JsonSupport.canonical(receipt)))
      throw new IOException("existing completion conflicts with durable terminal receipt");
  }
}
