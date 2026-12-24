"""Scoped publication fences, immutable candidates/coverage and CAS pointers."""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None
TABLES = ("publication_executions", "candidate_payloads", "coverage_evidence", "pointer_movements")


def upgrade() -> None:
    op.execute("""
ALTER TABLE meterproof.report_versions ADD CONSTRAINT uq_report_scope_target
 UNIQUE(tenant_id,scope,billing_period_id,origin,report_version_id);
CREATE TABLE meterproof.report_pointers(
 tenant_id text NOT NULL,scope text NOT NULL,billing_period_id text NOT NULL,origin text NOT NULL,
 current_report_version_id text,pointer_version bigint NOT NULL DEFAULT 0 CHECK(pointer_version>=0),
 movement_kind text NOT NULL DEFAULT 'PUBLISH' CHECK(movement_kind IN ('PUBLISH','ROLLBACK')),
 PRIMARY KEY(tenant_id,scope,billing_period_id,origin),
 FOREIGN KEY(tenant_id,scope,billing_period_id,origin,current_report_version_id)
 REFERENCES meterproof.report_versions(tenant_id,scope,billing_period_id,origin,report_version_id));
CREATE TABLE meterproof.publication_executions(
 tenant_id text NOT NULL,run_id text NOT NULL,scope text NOT NULL,billing_period_id text NOT NULL,
 origin text NOT NULL,expected_pointer_version bigint NOT NULL CHECK(expected_pointer_version>=0),
 captured_at timestamptz NOT NULL DEFAULT clock_timestamp(),PRIMARY KEY(tenant_id,run_id,scope),
 FOREIGN KEY(tenant_id,run_id) REFERENCES meterproof.replay_runs(tenant_id,run_id));
CREATE TABLE meterproof.candidate_payloads(
 tenant_id text NOT NULL,run_id text NOT NULL,candidate_id text NOT NULL,
 canonical_payload text NOT NULL,payload jsonb NOT NULL,policy_version text NOT NULL,
 PRIMARY KEY(tenant_id,run_id,candidate_id),
 CHECK(canonical_payload::jsonb=payload),
 FOREIGN KEY(tenant_id,run_id,candidate_id) REFERENCES meterproof.batch_candidates(tenant_id,run_id,candidate_id));
CREATE TABLE meterproof.coverage_evidence(
 tenant_id text NOT NULL,manifest_sha256 text NOT NULL,scope text NOT NULL,evidence jsonb NOT NULL,
 PRIMARY KEY(tenant_id,manifest_sha256,scope),
 FOREIGN KEY(tenant_id,manifest_sha256) REFERENCES meterproof.source_manifests(tenant_id,manifest_sha256),
 CHECK(jsonb_typeof(evidence)='object' AND evidence ?& ARRAY['manifest_sha256','passed','receipt_ids','unresolved_items','source_exclusions','correction_policy']));
CREATE TABLE meterproof.pointer_movements(
 movement_id bigserial PRIMARY KEY,tenant_id text NOT NULL,scope text NOT NULL,
 billing_period_id text NOT NULL,origin text NOT NULL,from_report_version_id text,
 to_report_version_id text NOT NULL,pointer_version bigint NOT NULL,
 movement_kind text NOT NULL,moved_at timestamptz NOT NULL DEFAULT clock_timestamp());
CREATE FUNCTION meterproof.guard_execution_fence() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NOT EXISTS(SELECT 1 FROM meterproof.replay_runs r
 JOIN meterproof.source_manifests m ON m.tenant_id=r.tenant_id AND m.manifest_sha256=r.manifest_sha256
 JOIN meterproof.report_pointers p ON p.tenant_id=m.tenant_id AND p.billing_period_id=m.billing_period_id AND p.origin=m.origin AND p.scope=NEW.scope
 WHERE r.tenant_id=NEW.tenant_id AND r.run_id=NEW.run_id AND r.state='PENDING'
 AND r.started_at IS NULL AND m.billing_period_id=NEW.billing_period_id AND m.origin=NEW.origin
 AND p.pointer_version=NEW.expected_pointer_version
 AND NOT EXISTS(SELECT 1 FROM meterproof.batch_candidates b WHERE b.tenant_id=r.tenant_id AND b.run_id=r.run_id)) THEN
 RAISE EXCEPTION 'fence must precede computation' USING ERRCODE='55000'; END IF;
 NEW.captured_at:=clock_timestamp(); RETURN NEW;
END $$;
CREATE TRIGGER trg_execution_fence BEFORE INSERT ON meterproof.publication_executions FOR EACH ROW EXECUTE FUNCTION meterproof.guard_execution_fence();
CREATE FUNCTION meterproof.guard_candidate_payload() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NOT EXISTS(SELECT 1 FROM meterproof.batch_candidates b
 JOIN meterproof.replay_runs r USING(tenant_id,run_id)
 JOIN meterproof.source_manifests m ON m.tenant_id=r.tenant_id AND m.manifest_sha256=r.manifest_sha256
 WHERE b.tenant_id=NEW.tenant_id AND b.run_id=NEW.run_id AND b.candidate_id=NEW.candidate_id
 AND r.state='COMPLETED' AND m.sql_git_sha=b.sql_git_sha AND m.price_policy_version=NEW.policy_version
 AND b.output_sha256=encode(sha256(convert_to(NEW.canonical_payload,'UTF8')),'hex')) THEN
 RAISE EXCEPTION 'candidate payload binding differs' USING ERRCODE='55000'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER trg_candidate_payload BEFORE INSERT ON meterproof.candidate_payloads FOR EACH ROW EXECUTE FUNCTION meterproof.guard_candidate_payload();
CREATE FUNCTION meterproof.guard_report_admission() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE facts jsonb;
BEGIN
 SELECT row_value->'facts' INTO facts
 FROM meterproof.verification_decisions d
 JOIN meterproof.replay_runs r USING(tenant_id,run_id)
 JOIN meterproof.source_manifests m ON m.tenant_id=r.tenant_id AND m.manifest_sha256=r.manifest_sha256
 JOIN meterproof.candidate_payloads c ON c.tenant_id=d.tenant_id AND c.run_id=d.run_id AND c.candidate_id=d.batch_candidate_id
 JOIN meterproof.coverage_evidence e ON e.tenant_id=d.tenant_id AND e.manifest_sha256=d.manifest_sha256 AND e.scope=d.scope
 JOIN meterproof.publication_executions f ON f.tenant_id=d.tenant_id AND f.run_id=d.run_id AND f.scope=d.scope
 CROSS JOIN LATERAL jsonb_array_elements(c.payload) row_value
 WHERE d.tenant_id=NEW.tenant_id AND d.run_id=NEW.run_id AND d.scope=NEW.scope
 AND r.state='COMPLETED' AND d.business_verdict='VERIFIED' AND d.comparison_status='EQUAL'
 AND d.published_eligible AND d.unresolved_items='[]'::jsonb
 AND r.manifest_sha256=d.manifest_sha256 AND d.manifest_sha256=NEW.source_manifest_sha256
 AND m.origin=NEW.origin AND m.billing_period_id=NEW.billing_period_id
 AND d.origin=NEW.origin AND f.origin=NEW.origin AND f.billing_period_id=NEW.billing_period_id
 AND m.price_policy_version=d.policy_version AND c.policy_version=d.policy_version
 AND e.evidence->>'manifest_sha256'=d.manifest_sha256 AND e.evidence->'passed'='true'::jsonb
 AND e.evidence->'unresolved_items'='[]'::jsonb AND e.evidence->'source_exclusions'='[]'::jsonb
 AND row_value->>'case_id'=NEW.scope AND row_value->>'origin'=NEW.origin;
 IF facts IS NULL OR coalesce((facts->>'invoice_delta')::numeric,0)<>0
 OR NEW.known_provider_spend_usd IS DISTINCT FROM (facts->>'known_provider_spend_usd')::numeric
 OR NEW.customer_charge_usd IS DISTINCT FROM (facts->>'customer_charge_usd')::numeric
 OR NEW.invoice_amount_usd IS DISTINCT FROM (facts->>'invoice_amount_usd')::numeric THEN
 RAISE EXCEPTION 'REPORT_ADMISSION_DENIED' USING ERRCODE='55000'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER trg_report_admission BEFORE INSERT ON meterproof.report_versions FOR EACH ROW EXECUTE FUNCTION meterproof.guard_report_admission();
CREATE FUNCTION meterproof.guard_pointer_movement() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='INSERT' THEN
  IF NEW.pointer_version<>0 OR NEW.current_report_version_id IS NOT NULL THEN RAISE EXCEPTION 'pointer must initialize empty' USING ERRCODE='55000'; END IF;
 ELSIF TG_OP='DELETE' THEN RAISE EXCEPTION 'pointer cannot be deleted' USING ERRCODE='55000';
 ELSE
  IF (NEW.tenant_id,NEW.scope,NEW.billing_period_id,NEW.origin) IS DISTINCT FROM (OLD.tenant_id,OLD.scope,OLD.billing_period_id,OLD.origin)
  OR NEW.pointer_version<>OLD.pointer_version+1 OR NEW.current_report_version_id IS NULL THEN RAISE EXCEPTION 'invalid pointer movement' USING ERRCODE='55000'; END IF;
  IF NEW.movement_kind='ROLLBACK' AND NOT EXISTS(
   SELECT 1 FROM meterproof.report_versions target JOIN meterproof.report_versions current ON current.tenant_id=target.tenant_id
   WHERE target.tenant_id=NEW.tenant_id AND target.report_version_id=NEW.current_report_version_id
   AND current.report_version_id=OLD.current_report_version_id AND target.published_at<current.published_at) THEN
   RAISE EXCEPTION 'rollback requires an older version' USING ERRCODE='55000'; END IF;
  IF NEW.movement_kind='PUBLISH' AND NOT EXISTS(
   SELECT 1 FROM meterproof.report_versions target
   JOIN meterproof.publication_executions e ON e.tenant_id=target.tenant_id AND e.run_id=target.run_id AND e.scope=target.scope
   WHERE target.tenant_id=NEW.tenant_id AND target.report_version_id=NEW.current_report_version_id
   AND e.billing_period_id=NEW.billing_period_id AND e.origin=NEW.origin
   AND e.expected_pointer_version=OLD.pointer_version) THEN
   RAISE EXCEPTION 'publication pointer fence differs' USING ERRCODE='55000'; END IF;
 END IF; RETURN NEW;
END $$;
CREATE TRIGGER trg_pointer_guard BEFORE INSERT OR UPDATE OR DELETE ON meterproof.report_pointers FOR EACH ROW EXECUTE FUNCTION meterproof.guard_pointer_movement();
CREATE FUNCTION meterproof.audit_pointer_movement() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 INSERT INTO meterproof.pointer_movements(tenant_id,scope,billing_period_id,origin,from_report_version_id,to_report_version_id,pointer_version,movement_kind)
 VALUES(NEW.tenant_id,NEW.scope,NEW.billing_period_id,NEW.origin,OLD.current_report_version_id,NEW.current_report_version_id,NEW.pointer_version,NEW.movement_kind);
 RETURN NEW;
END $$;
CREATE TRIGGER trg_pointer_audit AFTER UPDATE ON meterproof.report_pointers FOR EACH ROW EXECUTE FUNCTION meterproof.audit_pointer_movement();
CREATE TRIGGER trg_pointer_no_truncate BEFORE TRUNCATE ON meterproof.report_pointers FOR EACH STATEMENT EXECUTE FUNCTION meterproof.reject_append_only_mutation();
""")
    for table in TABLES:
        op.execute(
            f"CREATE TRIGGER trg_{table}_immutable BEFORE UPDATE OR DELETE ON meterproof.{table} FOR EACH ROW EXECUTE FUNCTION meterproof.reject_append_only_mutation(); CREATE TRIGGER trg_{table}_no_truncate BEFORE TRUNCATE ON meterproof.{table} FOR EACH STATEMENT EXECUTE FUNCTION meterproof.reject_append_only_mutation();"
        )


def downgrade() -> None:
    op.execute("""
DO $$ BEGIN
 IF EXISTS(SELECT 1 FROM meterproof.publication_executions)
 OR EXISTS(SELECT 1 FROM meterproof.candidate_payloads)
 OR EXISTS(SELECT 1 FROM meterproof.coverage_evidence)
 OR EXISTS(SELECT 1 FROM meterproof.pointer_movements) THEN
 RAISE EXCEPTION '0007 downgrade would lose publication history'; END IF;
END $$;
DROP TABLE meterproof.pointer_movements;
DROP TABLE meterproof.report_pointers;
DROP TRIGGER trg_report_admission ON meterproof.report_versions;
DROP FUNCTION meterproof.guard_report_admission();
DROP FUNCTION meterproof.guard_pointer_movement();
DROP FUNCTION meterproof.audit_pointer_movement();
DROP TABLE meterproof.publication_executions;
DROP FUNCTION meterproof.guard_execution_fence();
DROP TABLE meterproof.candidate_payloads;
DROP FUNCTION meterproof.guard_candidate_payload();
DROP TABLE meterproof.coverage_evidence;
ALTER TABLE meterproof.report_versions DROP CONSTRAINT uq_report_scope_target;
""")
