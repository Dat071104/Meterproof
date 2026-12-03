package io.meterproof.flink;
import com.fasterxml.jackson.databind.*;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.nio.file.*;
import java.time.Duration;
import java.util.*;
import org.apache.flink.api.common.RuntimeExecutionMode;
import org.apache.flink.api.common.typeinfo.Types;
import org.apache.flink.api.common.eventtime.WatermarkStrategy;
import org.apache.flink.configuration.*;
import org.apache.flink.connector.kafka.source.KafkaSource;
import org.apache.flink.connector.kafka.source.enumerator.initializer.OffsetsInitializer;
import org.apache.flink.connector.kafka.source.reader.deserializer.KafkaRecordDeserializationSchema;
import org.apache.flink.streaming.api.environment.StreamExecutionEnvironment;
import org.apache.flink.streaming.api.operators.*;
import org.apache.flink.runtime.state.*;
import org.apache.kafka.common.TopicPartition;
/** Finite sealed replay. No live source DB reads, no publication, no state TTL. */
public final class CandidateJob {
 public static void main(String[] args)throws Exception{
  if(args.length!=3)throw new IllegalArgumentException("sidecar path, bounds path, evidence directory required");
  String sidecar=Files.readString(Path.of(args[0]));SidecarConfig cfg=SidecarConfig.fromJson(sidecar);
  String bounds=Files.readString(Path.of(args[1]));JsonNode vector=JsonSupport.JSON.readTree(bounds);
  Map<TopicPartition,Long> starts=new HashMap<>(),ends=new HashMap<>();
  for(JsonNode p:vector){TopicPartition tp=new TopicPartition(p.path("topic").asText(),p.path("partition").asInt());JsonSupport.require(!starts.containsKey(tp),"duplicate partition");long start=p.path("start").asLong(-1),end=p.path("end").asLong(-1);JsonSupport.require(start>=0&&end>=start,"invalid bounds");starts.put(tp,start);ends.put(tp,end);}
  Configuration config=new Configuration();config.set(CheckpointingOptions.CHECKPOINTS_DIRECTORY,"file:///opt/meterproof/checkpoints/candidate");config.set(CheckpointingOptions.CHECKPOINTING_INTERVAL,Duration.ofMillis(500));config.set(CheckpointingOptions.ENABLE_CHECKPOINTS_AFTER_TASKS_FINISH,true);config.set(RestartStrategyOptions.RESTART_STRATEGY,"fixed-delay");config.set(RestartStrategyOptions.RESTART_STRATEGY_FIXED_DELAY_ATTEMPTS,3);
  config.set(RestartStrategyOptions.RESTART_STRATEGY_FIXED_DELAY_DELAY,Duration.ofSeconds(5));
  config.set(CheckpointingOptions.EXTERNALIZED_CHECKPOINT_RETENTION,ExternalizedCheckpointRetention.RETAIN_ON_CANCELLATION);
  StreamExecutionEnvironment env=StreamExecutionEnvironment.getExecutionEnvironment();env.setRuntimeMode(RuntimeExecutionMode.STREAMING);env.setParallelism(1);env.configure(config);
  KafkaSource<String> source=KafkaSource.<String>builder().setBootstrapServers("kafka:9092").setGroupId("meterproof-"+cfg.root().path("execution_id").asText()).setPartitions(new HashSet<>(starts.keySet())).setStartingOffsets(OffsetsInitializer.offsets(starts,org.apache.kafka.clients.consumer.OffsetResetStrategy.NONE)).setBounded(OffsetsInitializer.offsets(ends)).setDeserializer(new RawDeserializer()).build();
  env.fromSource(source,WatermarkStrategy.<String>forBoundedOutOfOrderness(Duration.ofSeconds(5)).withIdleness(Duration.ofSeconds(1)).withTimestampAssigner((raw,previous)->{try{return java.time.Instant.parse(JsonSupport.JSON.readTree(JsonSupport.JSON.readTree(raw).path("raw").asText()).path("payload").path("occurred_at").asText()).toEpochMilli();}catch(Exception invalid){return Long.MIN_VALUE;}}),"sealed-kafka")
   .transform("independent-candidate",Types.STRING,new CandidateOperator(sidecar,bounds,args[2]));
  env.execute("meterproof-independent-candidate");
 }
 static class RawDeserializer implements KafkaRecordDeserializationSchema<String>{
  public org.apache.flink.api.common.typeinfo.TypeInformation<String> getProducedType(){return Types.STRING;}
  public void deserialize(org.apache.kafka.clients.consumer.ConsumerRecord<byte[],byte[]> record,org.apache.flink.util.Collector<String> out)throws java.io.IOException{
   ObjectNode node=JsonSupport.JSON.createObjectNode();node.put("topic",record.topic());node.put("partition",record.partition());node.put("offset",record.offset());node.put("raw",record.value()==null?null:new String(record.value(),java.nio.charset.StandardCharsets.UTF_8));out.collect(JsonSupport.JSON.writeValueAsString(node));
  }
 }
 static class CandidateOperator extends AbstractStreamOperator<String> implements OneInputStreamOperator<String,String>,BoundedOneInput{
  private final String sidecar,bounds,evidence;private transient SidecarConfig cfg;private transient JdbcCandidateSink sink;private transient org.apache.flink.api.common.state.ListState<String> state;private transient org.apache.flink.api.common.state.ListState<String> terminalState;
  private final List<String> deliveries=new ArrayList<>();private transient Map<String,ValidatedReceipt> observations;private transient Map<String,Long> progress;private String readAttempt;private long watermark=Long.MIN_VALUE;private boolean finalized;private long covering=-1;private boolean committed;
  CandidateOperator(String sidecar,String bounds,String evidence){this.sidecar=sidecar;this.bounds=bounds;this.evidence=evidence;}
  public void initializeState(StateInitializationContext context)throws Exception{
   super.initializeState(context);cfg=SidecarConfig.fromJson(sidecar);state=context.getOperatorStateStore().getListState(new org.apache.flink.api.common.state.ListStateDescriptor<>("raw-observations",String.class));terminalState=context.getOperatorStateStore().getListState(new org.apache.flink.api.common.state.ListStateDescriptor<>("candidate-terminal",String.class));
   observations=new TreeMap<>();progress=new TreeMap<>();readAttempt=UUID.randomUUID().toString();
   for(String raw:state.get()){deliveries.add(raw);rebuild(raw);}
   for(String terminal:terminalState.get()){JsonNode saved=JsonSupport.JSON.readTree(terminal);JsonSupport.require(saved.path("execution_id").asText().equals(cfg.root().path("execution_id").asText()),"restored execution differs");finalized=saved.path("finalized").asBoolean();covering=saved.path("covering_checkpoint_id").asLong(-1);watermark=saved.path("watermark_ms").asLong(Long.MIN_VALUE);}
  }
  public void open()throws Exception{super.open();sink=new JdbcCandidateSink(cfg);}
  private ValidatedReceipt rebuild(String raw)throws Exception{
   JsonNode d=JsonSupport.JSON.readTree(raw);String topic=d.path("topic").asText();int partition=d.path("partition").asInt();long offset=d.path("offset").asLong();
   ValidatedReceipt receipt=ReceiptValidator.parseAndValidate(topic,partition,offset,d.path("raw").asText());
   progress.put(topic+":"+partition,offset+1);
   if(!cfg.tenantId().equals(receipt.field("tenant_id")))return receipt;
   JsonNode meta=cfg.meta(receipt.sourceReceiptId());JsonSupport.require(!meta.isMissingNode(),"undeclared in-scope event");JsonSupport.require(meta.path("payload_sha256").asText().equals(receipt.envelope().path("source_identity").path("payload_sha256").asText()),"sealed payload differs");
   ValidatedReceipt previous=observations.putIfAbsent(receipt.identity(),receipt);if(previous!=null)JsonSupport.require(previous.payload().equals(receipt.payload()),"changed payload");progress.put(topic+":"+partition,offset+1);return receipt;
  }
  private Map<String,CandidateResult> results(){Map<String,CandidateResult> out=new TreeMap<>();for(String id:cfg.caseIds())out.put(id,CandidateEvaluator.evaluateCase(id,new ArrayList<>(observations.values()),cfg));return out;}
  public void processElement(org.apache.flink.streaming.runtime.streamrecord.StreamRecord<String> record)throws Exception{
   ValidatedReceipt r;
   try{r=rebuild(record.getValue());}catch(Exception failure){JsonNode d=JsonSupport.JSON.readTree(record.getValue());sink.reject(d.path("topic").asText(),d.path("partition").asInt(),d.path("offset").asLong(),d.path("raw").asText(),failure instanceof ReceiptValidationException?((ReceiptValidationException)failure).reasonCode():"SOURCE_CUT_REJECTED",readAttempt);throw failure;}
   deliveries.add(record.getValue());if(!cfg.tenantId().equals(r.field("tenant_id"))){sink.auditOutOfScope(r,readAttempt);return;}sink.apply(r,observations.values(),results(),readAttempt);testCommitBarrier(r);
  }
  /** Test-only crash window: the externally durable marker precedes a bounded barrier. */
  private void testCommitBarrier(ValidatedReceipt r)throws Exception{
   if(!r.field("source_event_id").equals(System.getenv("METERPROOF_P4_HOLD_EVENT")))return;
   Path directory=Path.of(evidence,cfg.root().path("execution_id").asText());Files.createDirectories(directory);
   Path marker=directory.resolve("COMMIT.json");if(Files.exists(marker))return;
   ObjectNode body=JsonSupport.JSON.createObjectNode();body.put("execution_id",cfg.root().path("execution_id").asText());body.put("event_id",r.field("source_event_id"));body.put("topic",r.topic());body.put("partition",r.partition());body.put("offset",r.offset());body.put("read_attempt_id",readAttempt);
   try(var channel=java.nio.channels.FileChannel.open(marker,StandardOpenOption.CREATE_NEW,StandardOpenOption.WRITE)){var bytes=java.nio.charset.StandardCharsets.UTF_8.encode(JsonSupport.canonical(body));while(bytes.hasRemaining())channel.write(bytes);channel.force(true);}
   long deadline=System.nanoTime()+Duration.ofSeconds(90).toNanos();
   while(!Files.exists(directory.resolve("release"))){if(System.nanoTime()>deadline)throw new IllegalStateException("test commit barrier deadline");Thread.sleep(200);}
  }
  @Override public void processWatermark(org.apache.flink.streaming.api.watermark.Watermark value)throws Exception{watermark=value.getTimestamp();super.processWatermark(value);}
  public void endInput()throws Exception{
   JsonNode vector=JsonSupport.JSON.readTree(bounds);for(JsonNode p:vector){long start=p.path("start").asLong(),end=p.path("end").asLong();if(end>start)JsonSupport.require(progress.getOrDefault(p.path("topic").asText()+":"+p.path("partition").asInt(),-1L)==end,"endpoint not covered");}
   Set<String> expected=new TreeSet<>();cfg.root().path("receipt_metadata").fieldNames().forEachRemaining(expected::add);Set<String> observed=new TreeSet<>();observations.values().forEach(r->observed.add(r.sourceReceiptId()));JsonSupport.require(expected.equals(observed),"sealed membership differs");
   if(!observations.isEmpty())JsonSupport.require(sink.apply(observations.values().iterator().next(),observations.values(),results(),readAttempt),"inbox state not reconstructed");
   JsonSupport.require(watermark==Long.MAX_VALUE,"terminal event-time watermark not observed");
   CoverageClosure.validate(observations.values(),cfg);
   sink.finalizeCandidates(watermark);finalized=true;
  }
  public void snapshotState(StateSnapshotContext context)throws Exception{super.snapshotState(context);if(finalized&&covering<0)covering=context.getCheckpointId();state.update(deliveries);ObjectNode terminal=JsonSupport.JSON.createObjectNode();terminal.put("execution_id",cfg.root().path("execution_id").asText());terminal.put("finalized",finalized);terminal.put("watermark_ms",watermark);terminal.put("covering_checkpoint_id",covering);terminal.set("endpoints",JsonSupport.JSON.readTree(bounds));terminalState.update(List.of(JsonSupport.canonical(terminal)));
   ObjectNode snapshot=terminal.deepCopy();snapshot.put("snapshot_checkpoint_id",context.getCheckpointId());snapshot.set("observed_progress",JsonSupport.JSON.valueToTree(progress));snapshot.put("raw_count",deliveries.size());
   Path directory=Path.of(evidence,cfg.root().path("execution_id").asText(),"snapshots");Files.createDirectories(directory);Files.writeString(directory.resolve("checkpoint-"+context.getCheckpointId()+".json"),JsonSupport.canonical(snapshot),StandardOpenOption.CREATE_NEW);
  }
  public void notifyCheckpointComplete(long checkpointId)throws Exception{
   super.notifyCheckpointComplete(checkpointId);if(!finalized||covering<0||checkpointId<covering||committed)return;
   var rows=JsonSupport.JSON.createArrayNode();for(var entry:results().entrySet()){ObjectNode row=rows.addObject();row.put("case_id",entry.getKey());row.put("origin",cfg.root().path("origin").asText());row.set("facts",entry.getValue().facts());}
   String digest=JsonSupport.sha(JsonSupport.canonical(rows));long seq=sink.commitReceipt(digest,JsonSupport.JSON.readTree(bounds),watermark);ObjectNode receipt=JsonSupport.JSON.createObjectNode();receipt.put("execution_id",cfg.root().path("execution_id").asText());receipt.put("job_id",getContainingTask().getEnvironment().getJobID().toString());receipt.put("covering_checkpoint_id",covering);receipt.put("checkpoint_id",checkpointId);receipt.put("covering_snapshot_finalized",true);receipt.put("finalized",true);receipt.put("final_watermark_ms",watermark);receipt.put("sink_commit_seq",seq);receipt.put("canonical_digest",digest);receipt.set("endpoints",JsonSupport.JSON.readTree(bounds));receipt.set("candidates",rows);
   Path directory=Path.of(evidence,cfg.root().path("execution_id").asText());Files.createDirectories(directory);try(var channel=java.nio.channels.FileChannel.open(directory.resolve("completion.json"),StandardOpenOption.CREATE_NEW,StandardOpenOption.WRITE)){var bytes=java.nio.charset.StandardCharsets.UTF_8.encode(JsonSupport.canonical(receipt));while(bytes.hasRemaining())channel.write(bytes);channel.force(true);}committed=true;
  }
  public void close()throws Exception{if(sink!=null)sink.close();super.close();}
 }
}
