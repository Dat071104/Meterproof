"""Add meterproof_read_model schema, security-barrier views, least-privilege roles, and SELECT RLS."""

from __future__ import annotations

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

_VIEWS = (
    "v_published_reports",
    "v_report_pointers",
    "v_pointer_movements",
    "v_published_scope_summaries",
    "v_approved_incidents",
    "v_demo_tenants",
)

_RLS_TABLES = (
    "meterproof.report_versions",
    "meterproof.report_pointers",
    "meterproof.pointer_movements",
    "meterproof_read_model.tenant_demo_settings",
    "meterproof_read_model.published_scope_summaries",
    "meterproof_read_model.incident_summaries",
)


def upgrade() -> None:
    op.execute(
        """
DO $$
DECLARE
    v_role_name text;
    v_expected_comment text;
    v_require_nologin boolean;
    v_role record;
    v_db_oid oid;
BEGIN
    SELECT oid INTO v_db_oid FROM pg_database WHERE datname = current_database();

    FOR v_role_name, v_expected_comment, v_require_nologin IN
        VALUES
            ('meterproof_view_owner', 'meterproof:managed_role:p6_view_owner:v1', true),
            ('meterproof_read', 'meterproof:managed_role:p6_read:v1', false)
    LOOP
        SELECT oid, rolsuper, rolinherit, rolcreaterole, rolcreatedb, rolcanlogin, rolreplication, rolbypassrls
          INTO v_role
          FROM pg_roles
         WHERE rolname = v_role_name;

        IF NOT FOUND THEN
            EXECUTE format(
                'CREATE ROLE %I NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS',
                v_role_name
            );
            EXECUTE format(
                'COMMENT ON ROLE %I IS %L',
                v_role_name,
                v_expected_comment
            );
        ELSE
            IF shobj_description(v_role.oid, 'pg_authid') IS DISTINCT FROM v_expected_comment THEN
                RAISE EXCEPTION 'refusing unowned or unmarked role collision for %', v_role_name
                    USING ERRCODE = '55000';
            END IF;

            IF v_role.rolsuper OR v_role.rolinherit OR v_role.rolcreaterole
               OR v_role.rolcreatedb OR v_role.rolreplication OR v_role.rolbypassrls
               OR (v_require_nologin AND v_role.rolcanlogin) THEN
                RAISE EXCEPTION 'unsafe existing role attributes for %', v_role_name
                    USING ERRCODE = '55000';
            END IF;

            IF EXISTS (
                SELECT 1
                  FROM pg_auth_members m
                 WHERE m.member = v_role.oid OR m.roleid = v_role.oid
            ) THEN
                RAISE EXCEPTION '% must not hold or grant role memberships', v_role_name
                    USING ERRCODE = '55000';
            END IF;

            IF EXISTS (
                SELECT 1
                  FROM pg_db_role_setting s
                 WHERE s.setrole = v_role.oid
                   AND s.setdatabase IN (0, v_db_oid)
            ) THEN
                RAISE EXCEPTION '% must not have pre-existing role settings', v_role_name
                    USING ERRCODE = '55000';
            END IF;

            IF EXISTS (SELECT 1 FROM pg_database d WHERE d.datdba = v_role.oid)
               OR EXISTS (SELECT 1 FROM pg_namespace n WHERE n.nspowner = v_role.oid)
               OR EXISTS (SELECT 1 FROM pg_class c WHERE c.relowner = v_role.oid)
               OR EXISTS (SELECT 1 FROM pg_proc p WHERE p.proowner = v_role.oid)
               OR EXISTS (SELECT 1 FROM pg_type t WHERE t.typowner = v_role.oid) THEN
                RAISE EXCEPTION '% must not own existing database objects', v_role_name
                    USING ERRCODE = '55000';
            END IF;

            IF EXISTS (
                SELECT 1
                  FROM pg_default_acl da
                 WHERE da.defaclrole = v_role.oid
                    OR EXISTS (
                        SELECT 1
                          FROM aclexplode(da.defaclacl) a
                         WHERE a.grantee = v_role.oid
                    )
            ) THEN
                RAISE EXCEPTION '% must not have pre-existing default privileges', v_role_name
                    USING ERRCODE = '55000';
            END IF;

            IF EXISTS (
                SELECT 1
                  FROM pg_database d
                 WHERE d.datname = current_database()
                   AND d.datacl IS NOT NULL
                   AND EXISTS (SELECT 1 FROM aclexplode(d.datacl) a WHERE a.grantee = v_role.oid)
            ) OR EXISTS (
                SELECT 1
                  FROM pg_namespace n
                 WHERE n.nspacl IS NOT NULL
                   AND EXISTS (SELECT 1 FROM aclexplode(n.nspacl) a WHERE a.grantee = v_role.oid)
            ) OR EXISTS (
                SELECT 1
                  FROM pg_class c
                 WHERE c.relacl IS NOT NULL
                   AND EXISTS (SELECT 1 FROM aclexplode(c.relacl) a WHERE a.grantee = v_role.oid)
            ) OR EXISTS (
                SELECT 1
                  FROM pg_attribute att
                 WHERE att.attacl IS NOT NULL
                   AND EXISTS (SELECT 1 FROM aclexplode(att.attacl) a WHERE a.grantee = v_role.oid)
            ) OR EXISTS (
                SELECT 1
                  FROM pg_proc p
                 WHERE p.proacl IS NOT NULL
                   AND EXISTS (SELECT 1 FROM aclexplode(p.proacl) a WHERE a.grantee = v_role.oid)
            ) OR EXISTS (
                SELECT 1
                  FROM pg_type t
                 WHERE t.typacl IS NOT NULL
                   AND EXISTS (SELECT 1 FROM aclexplode(t.typacl) a WHERE a.grantee = v_role.oid)
            ) THEN
                RAISE EXCEPTION '% has unexpected pre-existing privileges in current database', v_role_name
                    USING ERRCODE = '55000';
            END IF;
        END IF;
    END LOOP;
END $$;

CREATE SCHEMA meterproof_read_model;
REVOKE ALL ON SCHEMA meterproof_read_model FROM PUBLIC;

CREATE TABLE meterproof_read_model.tenant_demo_settings (
    tenant_id text PRIMARY KEY,
    public_demo boolean NOT NULL DEFAULT false,
    allowed_origins text[] NOT NULL DEFAULT ARRAY['SYNTHETIC']::text[]
        CHECK (allowed_origins = ARRAY['SYNTHETIC']::text[]),
    seeded_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE meterproof_read_model.published_scope_summaries (
    tenant_id text NOT NULL,
    report_version_id text NOT NULL,
    run_id text NOT NULL,
    scope text NOT NULL,
    billing_period_id text NOT NULL,
    origin text NOT NULL CHECK (origin IN ('PRODUCTION', 'PILOT', 'SANDBOX', 'SYNTHETIC')),
    source_manifest_sha256 text NOT NULL CHECK (source_manifest_sha256 ~ '^[0-9a-f]{64}$'),
    comparison_status text NOT NULL CHECK (comparison_status = 'EQUAL'),
    business_verdict text NOT NULL CHECK (business_verdict = 'VERIFIED'),
    coverage_passed boolean NOT NULL CHECK (coverage_passed = true),
    unresolved_count integer NOT NULL DEFAULT 0 CHECK (unresolved_count = 0),
    exclusion_count integer NOT NULL DEFAULT 0 CHECK (exclusion_count >= 0),
    receipt_count integer NOT NULL DEFAULT 0 CHECK (receipt_count >= 0),
    evidence_state text NOT NULL CHECK (evidence_state = 'COMPLETE'),
    profile_disclosure text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, report_version_id),
    CONSTRAINT fk_scope_summary_report_version
        FOREIGN KEY (tenant_id, report_version_id)
        REFERENCES meterproof.report_versions (tenant_id, report_version_id)
);

CREATE TABLE meterproof_read_model.incident_summaries (
    tenant_id text NOT NULL,
    incident_id text NOT NULL,
    run_id text NOT NULL,
    scope text NOT NULL,
    billing_period_id text NOT NULL,
    origin text NOT NULL CHECK (origin IN ('PRODUCTION', 'PILOT', 'SANDBOX', 'SYNTHETIC')),
    source_manifest_sha256 text NOT NULL CHECK (source_manifest_sha256 ~ '^[0-9a-f]{64}$'),
    comparison_status text NOT NULL CHECK (
        comparison_status IN ('DIFFERENT', 'NOT_COMPARABLE', 'ERROR', 'EQUAL')
    ),
    business_verdict text NOT NULL CHECK (
        business_verdict IN ('MISMATCH', 'INCOMPLETE', 'UNDETERMINED')
    ),
    published_eligible boolean NOT NULL DEFAULT false CHECK (published_eligible = false),
    non_billing_label text NOT NULL DEFAULT 'UNPUBLISHED_NON_BILLING_EVIDENCE'
        CHECK (non_billing_label = 'UNPUBLISHED_NON_BILLING_EVIDENCE'),
    approved_for_explorer boolean NOT NULL DEFAULT false,
    approved_by text,
    approved_at timestamptz,
    affected_business_keys jsonb NOT NULL DEFAULT '[]'::jsonb
        CHECK (jsonb_typeof(affected_business_keys) = 'array'),
    coverage_reasons jsonb NOT NULL DEFAULT '[]'::jsonb
        CHECK (jsonb_typeof(coverage_reasons) = 'array'),
    diff_digest text CHECK (diff_digest IS NULL OR diff_digest ~ '^[0-9a-f]{64}$'),
    sanitized_slice jsonb NOT NULL DEFAULT '[]'::jsonb
        CHECK (jsonb_typeof(sanitized_slice) = 'array'),
    redacted_references jsonb NOT NULL DEFAULT '[]'::jsonb
        CHECK (jsonb_typeof(redacted_references) = 'array'),
    summary_note text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, incident_id),
    CONSTRAINT uq_incident_summary_run_scope UNIQUE (tenant_id, run_id, scope)
);

REVOKE ALL ON ALL TABLES IN SCHEMA meterproof_read_model FROM PUBLIC;

CREATE VIEW meterproof_read_model.v_published_reports
WITH (security_barrier = true) AS
SELECT
    rv.tenant_id,
    rv.report_version_id,
    rv.run_id,
    rv.scope,
    rv.source_manifest_sha256,
    rv.origin,
    rv.business_verdict,
    rv.published_at,
    rv.billing_period_id,
    rv.coverage_note,
    rv.source_refs,
    rv.known_provider_spend_usd,
    rv.customer_charge_usd,
    rv.invoice_amount_usd,
    (rp.current_report_version_id = rv.report_version_id) AS is_current,
    rp.pointer_version AS current_pointer_version,
    rp.movement_kind AS current_movement_kind,
    (
        SELECT pm.from_report_version_id
          FROM meterproof.pointer_movements pm
         WHERE pm.tenant_id = rv.tenant_id
           AND pm.scope = rv.scope
           AND pm.billing_period_id = rv.billing_period_id
           AND pm.origin = rv.origin
           AND pm.to_report_version_id = rv.report_version_id
         ORDER BY pm.movement_id DESC
         LIMIT 1
    ) AS previous_report_version_id
FROM meterproof.report_versions rv
LEFT JOIN meterproof.report_pointers rp
  ON rp.tenant_id = rv.tenant_id
 AND rp.scope = rv.scope
 AND rp.billing_period_id = rv.billing_period_id
 AND rp.origin = rv.origin;

CREATE VIEW meterproof_read_model.v_report_pointers
WITH (security_barrier = true) AS
SELECT
    tenant_id,
    scope,
    billing_period_id,
    origin,
    current_report_version_id,
    pointer_version,
    movement_kind
FROM meterproof.report_pointers;

CREATE VIEW meterproof_read_model.v_pointer_movements
WITH (security_barrier = true) AS
SELECT
    movement_id,
    tenant_id,
    scope,
    billing_period_id,
    origin,
    from_report_version_id,
    to_report_version_id,
    pointer_version,
    movement_kind,
    moved_at
FROM meterproof.pointer_movements;

CREATE VIEW meterproof_read_model.v_published_scope_summaries
WITH (security_barrier = true) AS
SELECT
    tenant_id,
    report_version_id,
    run_id,
    scope,
    billing_period_id,
    origin,
    source_manifest_sha256,
    comparison_status,
    business_verdict,
    coverage_passed,
    unresolved_count,
    exclusion_count,
    receipt_count,
    evidence_state,
    profile_disclosure,
    created_at
FROM meterproof_read_model.published_scope_summaries;

CREATE VIEW meterproof_read_model.v_approved_incidents
WITH (security_barrier = true) AS
SELECT
    tenant_id,
    incident_id,
    run_id,
    scope,
    billing_period_id,
    origin,
    source_manifest_sha256,
    comparison_status,
    business_verdict,
    published_eligible,
    non_billing_label,
    approved_by,
    approved_at,
    affected_business_keys,
    coverage_reasons,
    diff_digest,
    sanitized_slice,
    redacted_references,
    summary_note,
    created_at
FROM meterproof_read_model.incident_summaries
WHERE approved_for_explorer = true;

CREATE VIEW meterproof_read_model.v_demo_tenants
WITH (security_barrier = true) AS
SELECT
    tenant_id,
    public_demo,
    allowed_origins,
    seeded_at
FROM meterproof_read_model.tenant_demo_settings
WHERE public_demo = true;

GRANT USAGE ON SCHEMA meterproof TO meterproof_view_owner;
GRANT USAGE ON SCHEMA meterproof_read_model TO meterproof_view_owner;
GRANT SELECT ON
    meterproof.report_versions,
    meterproof.report_pointers,
    meterproof.pointer_movements
TO meterproof_view_owner;
GRANT SELECT ON
    meterproof_read_model.tenant_demo_settings,
    meterproof_read_model.published_scope_summaries,
    meterproof_read_model.incident_summaries
TO meterproof_view_owner;
"""
    )
    for view_name in _VIEWS:
        op.execute(f"ALTER VIEW meterproof_read_model.{view_name} OWNER TO meterproof_view_owner;")
        op.execute(f"REVOKE ALL ON meterproof_read_model.{view_name} FROM PUBLIC;")

    op.execute(
        """
DO $$
BEGIN
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO meterproof_read', current_database());
END $$;
GRANT USAGE ON SCHEMA meterproof_read_model TO meterproof_read;
GRANT SELECT ON
    meterproof_read_model.v_published_reports,
    meterproof_read_model.v_report_pointers,
    meterproof_read_model.v_pointer_movements,
    meterproof_read_model.v_published_scope_summaries,
    meterproof_read_model.v_approved_incidents,
    meterproof_read_model.v_demo_tenants
TO meterproof_read;
"""
    )

    for table_name in _RLS_TABLES:
        op.execute(f"ALTER TABLE {table_name} ENABLE ROW LEVEL SECURITY;")
        op.execute(
            f"""
CREATE POLICY p6_view_owner_tenant_select ON {table_name}
    FOR SELECT TO meterproof_view_owner
    USING (tenant_id = NULLIF(current_setting('meterproof.tenant_id', true), ''));
"""
        )


def downgrade() -> None:
    # Remove database-local views, RLS policies, grants, and read-model schema in order.
    # Cluster-global roles (meterproof_read, meterproof_view_owner) are retained so sibling
    # databases in the same PostgreSQL cluster remain intact; operators drop unused roles
    # explicitly at cluster teardown.
    for view_name in _VIEWS:
        op.execute(f"REVOKE ALL ON meterproof_read_model.{view_name} FROM meterproof_read;")
    op.execute(
        """
REVOKE USAGE ON SCHEMA meterproof_read_model FROM meterproof_read;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'meterproof_read') THEN
        EXECUTE format('REVOKE CONNECT ON DATABASE %I FROM meterproof_read', current_database());
    END IF;
END $$;
"""
    )
    for view_name in reversed(_VIEWS):
        op.execute(f"DROP VIEW meterproof_read_model.{view_name};")

    for table_name in _RLS_TABLES:
        op.execute(f"DROP POLICY p6_view_owner_tenant_select ON {table_name};")
        op.execute(f"ALTER TABLE {table_name} DISABLE ROW LEVEL SECURITY;")

    op.execute(
        """
REVOKE SELECT ON
    meterproof.report_versions,
    meterproof.report_pointers,
    meterproof.pointer_movements
FROM meterproof_view_owner;
REVOKE USAGE ON SCHEMA meterproof FROM meterproof_view_owner;
DROP TABLE meterproof_read_model.incident_summaries;
DROP TABLE meterproof_read_model.published_scope_summaries;
DROP TABLE meterproof_read_model.tenant_demo_settings;
REVOKE USAGE ON SCHEMA meterproof_read_model FROM meterproof_view_owner;
DROP SCHEMA meterproof_read_model;
"""
    )
