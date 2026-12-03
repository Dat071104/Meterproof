package io.meterproof.flink;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import static org.junit.jupiter.api.Assertions.*;
import java.sql.*;
import java.util.*;
import com.fasterxml.jackson.databind.node.ObjectNode;
@EnabledIfEnvironmentVariable(named="METERPROOF_JDBC_SMOKE",matches="1")
class JdbcRecoveryTest {
 @Test void sameCountDifferentPopulationCannotOverwriteNewerCandidate()throws Exception{
  ObjectNode sidecar=SidecarAndReceiptValidationTest.validSidecarNode();String execution="jdbc-recovery-"+UUID.randomUUID();sidecar.put("execution_id",execution);
  var cases=(ObjectNode)sidecar.get("candidate_receipt_ids");cases.removeAll();cases.putArray("CASE-1").add("r-a").add("r-b").add("r-c").add("r-prov-1");
  var metadata=(ObjectNode)sidecar.get("receipt_metadata");var template=metadata.get("r-app-1").deepCopy();var providerTemplate=metadata.get("r-prov-1").deepCopy();metadata.removeAll();metadata.set("r-prov-1",providerTemplate);for(String id:List.of("r-a","r-b","r-c"))metadata.set(id,template.deepCopy());
  SidecarConfig cfg=SidecarConfig.fromJson(SidecarAndReceiptValidationTest.signSidecar(sidecar));
  var a=FixtureEnvelope.parse("meterproof.app.events.v1",0,0,SidecarAndReceiptValidationTest.validEnvelopeJson(null,null).replace("r-app-1","r-a").replace("app-event-1","event-a"));
  var b=FixtureEnvelope.parse("meterproof.app.events.v1",1,0,SidecarAndReceiptValidationTest.validEnvelopeJson(null,null).replace("r-app-1","r-b").replace("app-event-1","event-b").replace("R-1","R-B"));
  var c=FixtureEnvelope.parse("meterproof.app.events.v1",0,1,SidecarAndReceiptValidationTest.validEnvelopeJson(null,null).replace("r-app-1","r-c").replace("app-event-1","event-c").replace("APP_OBSERVED_SUCCESS","APP_OBSERVED_FAILURE"));
  try(var sink=new JdbcCandidateSink(cfg)){
   sink.apply(a,List.of(a),Map.of("CASE-1",CandidateEvaluator.evaluateCase("CASE-1",List.of(a),cfg)),"read-before");
   sink.apply(b,List.of(a,b),Map.of("CASE-1",CandidateEvaluator.evaluateCase("CASE-1",List.of(a,b),cfg)),"read-before");
   // Checkpoint restored only A; C from another partition arrives before replayed B.
   sink.apply(c,List.of(a,c),Map.of("CASE-1",CandidateEvaluator.evaluateCase("CASE-1",List.of(a,c),cfg)),"read-restored");
   try(var db=DriverManager.getConnection(System.getenv("METERPROOF_SINK_JDBC_URL"),System.getenv("METERPROOF_SINK_PG_USER"),System.getenv("METERPROOF_SINK_PG_PASSWORD"));var q=db.prepareStatement("SELECT facts->>'billable_units' FROM meterproof_stream.stream_candidates WHERE execution_id=?")){
    q.setString(1,execution);try(var row=q.executeQuery()){assertTrue(row.next());assertEquals("2",row.getString(1),"same-count stale partial aggregate must never overwrite committed A+B");}
   }
   assertTrue(sink.apply(b,List.of(a,b,c),Map.of("CASE-1",CandidateEvaluator.evaluateCase("CASE-1",List.of(a,b,c),cfg)),"read-restored"));
   try(var db=DriverManager.getConnection(System.getenv("METERPROOF_SINK_JDBC_URL"),System.getenv("METERPROOF_SINK_PG_USER"),System.getenv("METERPROOF_SINK_PG_PASSWORD"));var q=db.prepareStatement("SELECT count(*) FROM meterproof_stream.stream_inbox WHERE execution_id=?")){
    q.setString(1,execution);try(var row=q.executeQuery()){assertTrue(row.next());assertEquals(3,row.getInt(1),"deferred C commits when replayed B rebuilds state");}
   }
   var d=FixtureEnvelope.parse("meterproof.app.events.v1",0,2,SidecarAndReceiptValidationTest.validEnvelopeJson(null,null).replace("r-app-1","r-d").replace("app-event-1","event-d"));
   var invalid=new CandidateResult(CandidateEvaluator.evaluateCase("CASE-1",List.of(a,b,c),cfg).facts(),-1);
   assertThrows(SQLException.class,()->sink.apply(d,List.of(a,b,c,d),Map.of("CASE-1",invalid),"rollback-probe"));
   var changed=FixtureEnvelope.parse("meterproof.app.events.v1",0,0,SidecarAndReceiptValidationTest.validEnvelopeJson(null,null).replace("r-app-1","r-a").replace("app-event-1","event-a").replace("APP_OBSERVED_SUCCESS","APP_OBSERVED_FAILURE"));
   assertThrows(IllegalArgumentException.class,()->sink.apply(changed,List.of(changed,b,c),Map.of(),"conflict-probe"));
   try(var db=DriverManager.getConnection(System.getenv("METERPROOF_SINK_JDBC_URL"),System.getenv("METERPROOF_SINK_PG_USER"),System.getenv("METERPROOF_SINK_PG_PASSWORD"));var q=db.prepareStatement("SELECT count(*) FROM meterproof_stream.stream_inbox WHERE execution_id=?")){
    q.setString(1,execution);try(var row=q.executeQuery()){assertTrue(row.next());assertEquals(3,row.getInt(1),"failed candidate transaction must roll back new inbox identity");}
    for(String sql:List.of("SELECT count(*) FROM meterproof.source_receipts","INSERT INTO meterproof.verification_decisions DEFAULT VALUES","UPDATE meterproof.report_pointers SET pointer_version=pointer_version WHERE false","INSERT INTO meterproof.report_versions DEFAULT VALUES")){
     SQLException denied=assertThrows(SQLException.class,()->{try(var statement=db.createStatement()){statement.execute(sql);}});assertEquals("42501",denied.getSQLState());
    }
   }

   String providerRaw=SidecarAndReceiptValidationTest.validEnvelopeJson(null,null)
    .replace("\"source_kind\": \"APP\"","\"source_kind\": \"PROVIDER\"")
    .replace("r-app-1","r-prov-1").replace("app-event-1","event-a")
    .replace("\"provider_generation_id\": null","\"provider_generation_id\": \"gen-shared\"")
    .replace("APP_OBSERVED_SUCCESS","PROVIDER_CONFIRMED_BILLED")
    .replace("\"known_provider_cost_usd\": null","\"known_provider_cost_usd\": \"0.01\"")
    .replace("\"provider_amount_evidence_id\": null","\"provider_amount_evidence_id\": \"evidence-shared\"");
   var provider=FixtureEnvelope.parse("meterproof.provider.observations.v1",0,3,providerRaw);
   var full=List.of(a,b,c,provider);
   var result=Map.of("CASE-1",CandidateEvaluator.evaluateCase("CASE-1",full,cfg));
   assertTrue(sink.apply(provider,full,result,"cross-source"));
   assertTrue(sink.apply(provider,full,result,"duplicate-source"));
   try(var db=DriverManager.getConnection(System.getenv("METERPROOF_SINK_JDBC_URL"),System.getenv("METERPROOF_SINK_PG_USER"),System.getenv("METERPROOF_SINK_PG_PASSWORD"));var q=db.prepareStatement("SELECT count(*) FROM meterproof_stream.stream_inbox WHERE execution_id=?")){
    q.setString(1,execution);try(var row=q.executeQuery()){assertTrue(row.next());assertEquals(4,row.getInt(1),"APP and PROVIDER event-a are distinct inbox identities; replay is idempotent");}
   }
  }
 }
}
