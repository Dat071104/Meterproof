package io.meterproof.flink;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.*;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class CompletionFilesTest {
  @TempDir Path directory;

  @Test
  void repeatedPublicationReusesMatchingCompleteFileAndRejectsConflict() throws Exception {
    var row = JsonSupport.JSON.createObjectNode();
    row.put("execution_id", "same-execution");
    row.put("sink_commit_seq", 7L);
    row.put("checkpoint_id", 5L);
    Path target = directory.resolve("completion.json");
    CompletionFiles.publish(target, row);
    byte[] first = Files.readAllBytes(target);
    CompletionFiles.publish(target, row);
    assertArrayEquals(first, Files.readAllBytes(target));
    row.put("sink_commit_seq", 8);
    assertThrows(java.io.IOException.class, () -> CompletionFiles.publish(target, row));
    assertArrayEquals(first, Files.readAllBytes(target));
  }

  @Test
  void orphanTemporaryWriteDoesNotPreventCompletePublication() throws Exception {
    Files.writeString(directory.resolve("completion.json.interrupted.tmp"), "partial");
    var row = JsonSupport.JSON.createObjectNode().put("execution_id", "restored");
    CompletionFiles.publish(directory.resolve("completion.json"), row);
    assertEquals(
        row, JsonSupport.JSON.readTree(Files.readString(directory.resolve("completion.json"))));
  }
}
