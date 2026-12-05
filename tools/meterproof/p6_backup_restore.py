"""G8 logical DB backup, fresh-cluster restore, and security/parity verification."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import subprocess
from pathlib import Path
from typing import Any

import httpx
import psycopg
from psycopg import sql

from core.publication.publisher import read_report
from services.verification_api.app import create_app as create_verification_app
from tools.meterproof.p6_read_model import provision_ephemeral_read_login

_SCHEMAS = ("meterproof", "meterproof_stream", "meterproof_read_model")
_EXPECTED_VIEWS = (
    "v_published_reports",
    "v_report_pointers",
    "v_pointer_movements",
    "v_published_scope_summaries",
    "v_approved_incidents",
    "v_demo_tenants",
)
_EXPECTED_RLS_TABLES = (
    ("meterproof", "report_versions"),
    ("meterproof", "report_pointers"),
    ("meterproof", "pointer_movements"),
    ("meterproof_read_model", "tenant_demo_settings"),
    ("meterproof_read_model", "published_scope_summaries"),
    ("meterproof_read_model", "incident_summaries"),
)


class RestoreVerificationError(AssertionError):
    """Restored database failed parity, ownership, grant, RLS, trigger, or API verification."""


def _normalize_dsn(dsn: str) -> str:
    return dsn.replace("postgresql+psycopg://", "postgresql://", 1)


def pg_dump_consistent(
    *,
    compose_file: Path,
    pg_service: str,
    pg_user: str,
    pg_db: str,
    output_dump_path: Path,
    exclude_schemas: tuple[str, ...] = ("dbt_*", "r_*_in", "r_*_out"),
) -> str:
    """Create a transaction-consistent pg_dump -Fc archive and return its SHA-256."""
    output_dump_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "docker",
        "compose",
        "-f",
        str(compose_file),
        "exec",
        "-T",
        pg_service,
        "pg_dump",
        "-Fc",
        "-U",
        pg_user,
        "-d",
        pg_db,
    ]
    for pattern in exclude_schemas:
        cmd.extend(["--exclude-schema", pattern])
    res = subprocess.run(cmd, capture_output=True, check=False)
    if res.returncode != 0 or not res.stdout:
        raise RuntimeError(f"pg_dump failed: {res.stderr.decode(errors='replace')}")
    output_dump_path.write_bytes(res.stdout)
    return hashlib.sha256(res.stdout).hexdigest()


def ensure_cluster_roles_for_restore(
    restored_admin_dsn: str,
    *,
    read_password: str,
    source_admin_dsn: str | None = None,
) -> str:
    """Safely recreate documented P6/P4 roles in a fresh PostgreSQL cluster."""
    dsn = _normalize_dsn(restored_admin_dsn)
    optional_p4_roles: dict[str, bool] = {}
    if source_admin_dsn is not None:
        with psycopg.connect(_normalize_dsn(source_admin_dsn)) as src:
            for role_name, rep_flag in src.execute(
                "SELECT rolname, rolreplication FROM pg_roles "
                "WHERE rolname IN ('meterproof_cdc_reader', 'meterproof_stream_sink')"
            ).fetchall():
                optional_p4_roles[str(role_name)] = bool(rep_flag)

    with psycopg.connect(dsn) as conn, conn.transaction():
        if (
            conn.execute(
                "SELECT 1 FROM pg_roles WHERE rolname = 'meterproof_view_owner'"
            ).fetchone()
            is None
        ):
            conn.execute(
                "CREATE ROLE meterproof_view_owner "
                "NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS"
            )
        conn.execute(
            "COMMENT ON ROLE meterproof_view_owner IS 'meterproof:managed_role:p6_view_owner:v1'"
        )
        if (
            conn.execute("SELECT 1 FROM pg_roles WHERE rolname = 'meterproof_read'").fetchone()
            is None
        ):
            conn.execute(
                "CREATE ROLE meterproof_read "
                "NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS"
            )
        conn.execute("COMMENT ON ROLE meterproof_read IS 'meterproof:managed_role:p6_read:v1'")
        for p4_role, has_rep in sorted(optional_p4_roles.items()):
            if (
                conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (p4_role,)).fetchone()
                is None
            ):
                rep_clause = "REPLICATION" if has_rep else "NOREPLICATION"
                conn.execute(
                    sql.SQL(
                        f"CREATE ROLE {{}} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                        f"NOINHERIT {rep_clause} NOBYPASSRLS"
                    ).format(sql.Identifier(p4_role))
                )
        db_row = conn.execute("SELECT current_database()").fetchone()
        assert db_row is not None
        conn.execute(
            sql.SQL("GRANT CONNECT ON DATABASE {} TO meterproof_read").format(
                sql.Identifier(str(db_row[0]))
            )
        )
    return provision_ephemeral_read_login(dsn, password=read_password)


def pg_restore_into_cluster(
    *,
    compose_file: Path,
    project_name: str,
    pg_service: str,
    pg_user: str,
    pg_db: str,
    dump_path: Path,
) -> subprocess.CompletedProcess[bytes]:
    """Copy a custom-format dump into the drill container and run pg_restore preserving ownership/ACLs."""
    ps_res = subprocess.run(
        ["docker", "compose", "-p", project_name, "-f", str(compose_file), "ps", "-q", pg_service],
        capture_output=True,
        text=True,
        check=False,
    )
    container_id = ps_res.stdout.strip()
    if ps_res.returncode != 0 or not container_id:
        raise RuntimeError(f"could not locate drill container: {ps_res.stderr}")
    cp_res = subprocess.run(
        ["docker", "cp", str(dump_path), f"{container_id}:/tmp/meterproof-p6-restore.dump"],
        capture_output=True,
        check=False,
    )
    if cp_res.returncode != 0:
        raise RuntimeError(f"docker cp failed: {cp_res.stderr.decode(errors='replace')}")
    return subprocess.run(
        [
            "docker",
            "compose",
            "-p",
            project_name,
            "-f",
            str(compose_file),
            "exec",
            "-T",
            pg_service,
            "pg_restore",
            "--exit-on-error",
            "-U",
            pg_user,
            "-d",
            pg_db,
            "/tmp/meterproof-p6-restore.dump",
        ],
        capture_output=True,
        check=False,
    )


def _snapshot_triggers(
    conn: psycopg.Connection[Any],
) -> list[tuple[str, str, str, str, str, str, str, str]]:
    return [
        (
            str(r[0]),
            str(r[1]),
            str(r[2]),
            str(r[3]),
            str(r[4]),
            str(r[5]),
            str(r[6]),
            str(r[7]),
        )
        for r in conn.execute(
            "SELECT n.nspname, c.relname, t.tgname, t.tgenabled::text, "
            "       pg_get_triggerdef(t.oid, true), fn.nspname, p.proname, "
            "       pg_get_functiondef(p.oid) "
            "FROM pg_trigger t "
            "JOIN pg_class c ON c.oid = t.tgrelid "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "JOIN pg_proc p ON p.oid = t.tgfoid "
            "JOIN pg_namespace fn ON fn.oid = p.pronamespace "
            "WHERE NOT t.tgisinternal AND n.nspname = ANY(%s) "
            "ORDER BY 1, 2, 3",
            (list(_SCHEMAS),),
        ).fetchall()
    ]


def _snapshot_functions(
    conn: psycopg.Connection[Any],
) -> list[tuple[str, str, str, str, str, tuple[str, ...]]]:
    return [
        (str(r[0]), str(r[1]), str(r[2]), str(r[3]), str(r[4]), tuple(r[5] or ()))
        for r in conn.execute(
            "SELECT n.nspname, p.proname, pg_get_userbyid(p.proowner), "
            "       pg_get_function_identity_arguments(p.oid), pg_get_functiondef(p.oid), "
            "       COALESCE(("
            "           SELECT array_agg(concat_ws(':', "
            "               CASE WHEN a.grantee = 0 THEN 'PUBLIC' ELSE pg_get_userbyid(a.grantee)::text END, "
            "               a.privilege_type, a.is_grantable::text, pg_get_userbyid(a.grantor)::text) ORDER BY 1) "
            "           FROM aclexplode(COALESCE(p.proacl, acldefault('f'::\"char\", p.proowner))) a"
            "       ), ARRAY[]::text[]) "
            "FROM pg_proc p "
            "JOIN pg_namespace n ON n.oid = p.pronamespace "
            "WHERE n.nspname = ANY(%s) "
            "ORDER BY 1, 2, 4",
            (list(_SCHEMAS),),
        ).fetchall()
    ]


def _snapshot_schemas(conn: psycopg.Connection[Any]) -> list[tuple[str, str, tuple[str, ...]]]:
    return [
        (str(r[0]), str(r[1]), tuple(r[2] or ()))
        for r in conn.execute(
            "SELECT n.nspname, pg_get_userbyid(n.nspowner), "
            "       COALESCE(("
            "           SELECT array_agg(concat_ws(':', "
            "               CASE WHEN a.grantee = 0 THEN 'PUBLIC' ELSE pg_get_userbyid(a.grantee)::text END, "
            "               a.privilege_type, a.is_grantable::text, pg_get_userbyid(a.grantor)::text) ORDER BY 1) "
            "           FROM aclexplode(COALESCE(n.nspacl, acldefault('n'::\"char\", n.nspowner))) a"
            "       ), ARRAY[]::text[]) "
            "FROM pg_namespace n "
            "WHERE n.nspname = ANY(%s) "
            "ORDER BY 1",
            (list(_SCHEMAS),),
        ).fetchall()
    ]


def _snapshot_relations(
    conn: psycopg.Connection[Any],
) -> list[tuple[str, str, str, str, bool, bool, tuple[str, ...], tuple[str, ...]]]:
    return [
        (
            str(r[0]),
            str(r[1]),
            str(r[2]),
            str(r[3]),
            bool(r[4]),
            bool(r[5]),
            tuple(sorted(r[6] or ())),
            tuple(r[7] or ()),
        )
        for r in conn.execute(
            "SELECT n.nspname, c.relname, c.relkind::text, pg_get_userbyid(c.relowner), "
            "       c.relrowsecurity, c.relforcerowsecurity, c.reloptions, "
            "       COALESCE(("
            "           SELECT array_agg(concat_ws(':', "
            "               CASE WHEN a.grantee = 0 THEN 'PUBLIC' ELSE pg_get_userbyid(a.grantee)::text END, "
            "               a.privilege_type, a.is_grantable::text, pg_get_userbyid(a.grantor)::text) ORDER BY 1) "
            "           FROM aclexplode(COALESCE(c.relacl, acldefault(CASE WHEN c.relkind = 'S' THEN 's'::\"char\" ELSE 'r'::\"char\" END, c.relowner))) a"
            "       ), ARRAY[]::text[]) "
            "FROM pg_class c "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = ANY(%s) AND c.relkind IN ('r', 'p', 'v', 'm', 'S', 'f') "
            "ORDER BY 1, 2",
            (list(_SCHEMAS),),
        ).fetchall()
    ]


def _snapshot_column_acls(
    conn: psycopg.Connection[Any],
) -> list[tuple[str, str, str, tuple[str, ...]]]:
    return [
        (str(r[0]), str(r[1]), str(r[2]), tuple(r[3] or ()))
        for r in conn.execute(
            "SELECT n.nspname, c.relname, a.attname, "
            "       COALESCE(("
            "           SELECT array_agg(concat_ws(':', "
            "               CASE WHEN acl.grantee = 0 THEN 'PUBLIC' "
            "                    ELSE pg_get_userbyid(acl.grantee)::text END, "
            "               acl.privilege_type, acl.is_grantable::text, "
            "               pg_get_userbyid(acl.grantor)::text) ORDER BY 1) "
            "           FROM aclexplode(a.attacl) acl"
            "       ), ARRAY[]::text[]) "
            "FROM pg_attribute a "
            "JOIN pg_class c ON c.oid = a.attrelid "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = ANY(%s) AND a.attnum > 0 AND NOT a.attisdropped "
            "ORDER BY 1, 2, 3",
            (list(_SCHEMAS),),
        ).fetchall()
    ]


def _snapshot_types(
    conn: psycopg.Connection[Any],
) -> list[tuple[str, str, str, tuple[str, ...]]]:
    return [
        (str(r[0]), str(r[1]), str(r[2]), tuple(r[3] or ()))
        for r in conn.execute(
            "SELECT n.nspname, t.typname, pg_get_userbyid(t.typowner), "
            "       COALESCE(("
            "           SELECT array_agg(concat_ws(':', "
            "               CASE WHEN acl.grantee = 0 THEN 'PUBLIC' "
            "                    ELSE pg_get_userbyid(acl.grantee)::text END, "
            "               acl.privilege_type, acl.is_grantable::text, "
            "               pg_get_userbyid(acl.grantor)::text) ORDER BY 1) "
            "           FROM aclexplode(COALESCE(t.typacl, "
            "               acldefault('T'::\"char\", t.typowner))) acl"
            "       ), ARRAY[]::text[]) "
            "FROM pg_type t "
            "JOIN pg_namespace n ON n.oid = t.typnamespace "
            "WHERE n.nspname = ANY(%s) AND t.typisdefined "
            "ORDER BY 1, 2",
            (list(_SCHEMAS),),
        ).fetchall()
    ]


def _snapshot_default_acls(
    conn: psycopg.Connection[Any],
) -> list[tuple[str, str, str, tuple[str, ...]]]:
    return [
        (str(r[0]), str(r[1]), str(r[2]), tuple(r[3] or ()))
        for r in conn.execute(
            "SELECT COALESCE(n.nspname, 'GLOBAL'), pg_get_userbyid(d.defaclrole), "
            "       d.defaclobjtype::text, "
            "       COALESCE(("
            "           SELECT array_agg(concat_ws(':', "
            "               CASE WHEN acl.grantee = 0 THEN 'PUBLIC' "
            "                    ELSE pg_get_userbyid(acl.grantee)::text END, "
            "               acl.privilege_type, acl.is_grantable::text, "
            "               pg_get_userbyid(acl.grantor)::text) ORDER BY 1) "
            "           FROM aclexplode(d.defaclacl) acl"
            "       ), ARRAY[]::text[]) "
            "FROM pg_default_acl d "
            "LEFT JOIN pg_namespace n ON n.oid = d.defaclnamespace "
            "WHERE d.defaclnamespace = 0 OR n.nspname = ANY(%s) "
            "ORDER BY 1, 2, 3",
            (list(_SCHEMAS),),
        ).fetchall()
    ]


def _snapshot_policies(
    conn: psycopg.Connection[Any],
) -> list[tuple[str, str, str, str, tuple[str, ...], str, str | None, str | None]]:
    return [
        (
            str(r[0]),
            str(r[1]),
            str(r[2]),
            str(r[3]),
            tuple(sorted(str(role) for role in (r[4] or ()))),
            str(r[5]),
            None if r[6] is None else str(r[6]),
            None if r[7] is None else str(r[7]),
        )
        for r in conn.execute(
            "SELECT schemaname, tablename, policyname, permissive, roles, cmd, qual, with_check "
            "FROM pg_policies "
            "WHERE schemaname = ANY(%s) "
            "ORDER BY 1, 2, 3",
            (list(_SCHEMAS),),
        ).fetchall()
    ]


def _snapshot_sequences(conn: psycopg.Connection[Any]) -> dict[str, tuple[int, bool]]:
    seqs = [
        (str(r[0]), str(r[1]))
        for r in conn.execute(
            "SELECT sequence_schema, sequence_name FROM information_schema.sequences "
            "WHERE sequence_schema = ANY(%s) ORDER BY 1, 2",
            (list(_SCHEMAS),),
        ).fetchall()
    ]
    out: dict[str, tuple[int, bool]] = {}
    for schema_name, seq_name in seqs:
        row = conn.execute(
            sql.SQL("SELECT last_value, is_called FROM {}.{}").format(
                sql.Identifier(schema_name), sql.Identifier(seq_name)
            )
        ).fetchone()
        assert row is not None
        out[f"{schema_name}.{seq_name}"] = (int(row[0]), bool(row[1]))
    return out


def verify_restored_database(
    *,
    source_admin_dsn: str,
    restored_admin_dsn: str,
    restored_read_dsn: str,
    tenant_id: str,
    foreign_tenant_id: str,
    read_clients_file: Path,
    read_token: str,
    foreign_read_token: str | None = None,
) -> dict[str, Any]:
    """Verify data parity, roles, ownership, grants, RLS, triggers, sequences, and API reads."""
    src_dsn = _normalize_dsn(source_admin_dsn)
    dst_dsn = _normalize_dsn(restored_admin_dsn)
    r_dsn = _normalize_dsn(restored_read_dsn)

    with psycopg.connect(src_dsn) as src, psycopg.connect(dst_dsn) as dst:
        src_rev = src.execute("SELECT version_num FROM public.alembic_version").fetchone()
        dst_rev = dst.execute("SELECT version_num FROM public.alembic_version").fetchone()
        if src_rev != dst_rev:
            raise RestoreVerificationError(f"alembic mismatch: {src_rev} vs {dst_rev}")

        # Roles and attributes
        for role_name, require_nologin in (
            ("meterproof_view_owner", True),
            ("meterproof_read", False),
        ):
            attrs = dst.execute(
                "SELECT rolsuper, rolinherit, rolcreaterole, rolcreatedb, rolcanlogin, rolreplication, rolbypassrls "
                "FROM pg_roles WHERE rolname = %s",
                (role_name,),
            ).fetchone()
            if attrs is None:
                raise RestoreVerificationError(f"missing role {role_name}")
            if attrs[0] or attrs[1] or attrs[2] or attrs[3] or attrs[5] or attrs[6]:
                raise RestoreVerificationError(f"unsafe attributes on {role_name}: {attrs}")
            if require_nologin and attrs[4]:
                raise RestoreVerificationError(f"{role_name} must remain NOLOGIN")

        # Complete schema, relation ownership/ACL, policy, trigger, function, and sequence parity.
        if _snapshot_schemas(src) != _snapshot_schemas(dst):
            raise RestoreVerificationError("schema ownership or ACL map differs after restore")
        if _snapshot_relations(src) != _snapshot_relations(dst):
            raise RestoreVerificationError(
                "relation ownership, options, or ACL map differs after restore"
            )
        if _snapshot_column_acls(src) != _snapshot_column_acls(dst):
            raise RestoreVerificationError("column ACL map differs after restore")
        if _snapshot_types(src) != _snapshot_types(dst):
            raise RestoreVerificationError("type ownership or ACL map differs after restore")
        if _snapshot_default_acls(src) != _snapshot_default_acls(dst):
            raise RestoreVerificationError("default ACL map differs after restore")
        if _snapshot_policies(src) != _snapshot_policies(dst):
            raise RestoreVerificationError("RLS policy map differs after restore")
        if _snapshot_triggers(src) != _snapshot_triggers(dst):
            raise RestoreVerificationError("trigger state or definitions differ after restore")
        if _snapshot_functions(src) != _snapshot_functions(dst):
            raise RestoreVerificationError("function definitions or ACLs differ after restore")
        if _snapshot_sequences(src) != _snapshot_sequences(dst):
            raise RestoreVerificationError("sequence state differs after restore")

        # Explicit view ownership, security_barrier, and least-privilege checks for meterproof_read.
        for view_name in _EXPECTED_VIEWS:
            row = dst.execute(
                "SELECT pg_get_userbyid(c.relowner), c.reloptions "
                "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = 'meterproof_read_model' AND c.relname = %s AND c.relkind = 'v'",
                (view_name,),
            ).fetchone()
            if row is None:
                raise RestoreVerificationError(f"missing view meterproof_read_model.{view_name}")
            if row[0] != "meterproof_view_owner":
                raise RestoreVerificationError(f"view {view_name} owner is {row[0]}")
            if not row[1] or "security_barrier=true" not in list(row[1]):
                raise RestoreVerificationError(f"view {view_name} missing security_barrier=true")
            has_sel = dst.execute(
                "SELECT has_table_privilege('meterproof_read', %s, 'SELECT')",
                (f"meterproof_read_model.{view_name}",),
            ).fetchone()
            if has_sel != (True,):
                raise RestoreVerificationError(f"meterproof_read lacks SELECT on {view_name}")

        # Base table denial across every table in meterproof / meterproof_stream / meterproof_read_model.
        all_tables = dst.execute(
            "SELECT schemaname, tablename FROM pg_tables WHERE schemaname = ANY(%s) ORDER BY 1, 2",
            (list(_SCHEMAS),),
        ).fetchall()
        for schema_name, table_name in all_tables:
            fq_table = f"{schema_name}.{table_name}"
            for priv in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                if dst.execute(
                    "SELECT has_table_privilege('meterproof_read', %s, %s)",
                    (fq_table, priv),
                ).fetchone() != (False,):
                    raise RestoreVerificationError(
                        f"meterproof_read unexpectedly has {priv} on {fq_table}"
                    )

        # RLS enabled + policy present on all 6 tables
        for schema_name, table_name in _EXPECTED_RLS_TABLES:
            rls_row = dst.execute(
                "SELECT c.relrowsecurity, c.relforcerowsecurity "
                "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = %s AND c.relname = %s",
                (schema_name, table_name),
            ).fetchone()
            if rls_row != (True, False):
                raise RestoreVerificationError(
                    f"RLS flags mismatch on {schema_name}.{table_name}: {rls_row}"
                )
            pol = dst.execute(
                "SELECT 1 FROM pg_policies WHERE schemaname=%s AND tablename=%s "
                "AND policyname='p6_view_owner_tenant_select' AND cmd='SELECT'",
                (schema_name, table_name),
            ).fetchone()
            if pol is None:
                raise RestoreVerificationError(
                    f"missing RLS policy p6_view_owner_tenant_select on {schema_name}.{table_name}"
                )

        # Canonical read_report bytes for EVERY published report version across BOTH tenants.
        src_versions = [
            (str(r[0]), str(r[1]))
            for r in src.execute(
                "SELECT tenant_id, report_version_id FROM meterproof.report_versions ORDER BY 1, 2"
            ).fetchall()
        ]
        dst_versions = [
            (str(r[0]), str(r[1]))
            for r in dst.execute(
                "SELECT tenant_id, report_version_id FROM meterproof.report_versions ORDER BY 1, 2"
            ).fetchall()
        ]
        if src_versions != dst_versions or not src_versions:
            raise RestoreVerificationError("report_versions inventory mismatch")

        wire_reports_by_tenant: dict[str, dict[str, str]] = {}
        for t_id, ver_id in src_versions:
            s_bytes = json.dumps(read_report(src, t_id, ver_id), sort_keys=True)
            d_bytes = json.dumps(read_report(dst, t_id, ver_id), sort_keys=True)
            if s_bytes != d_bytes:
                raise RestoreVerificationError(f"read_report bytes differ for {t_id}/{ver_id}")
            wire_reports_by_tenant.setdefault(t_id, {})[ver_id] = d_bytes

        if not wire_reports_by_tenant.get(tenant_id):
            raise RestoreVerificationError(f"primary tenant {tenant_id} has no restored reports")
        if not wire_reports_by_tenant.get(foreign_tenant_id):
            raise RestoreVerificationError(
                f"foreign tenant {foreign_tenant_id} has no restored reports"
            )

        # Full pointer, movement history, manifests, candidates, and incident rows parity.
        for query, label in (
            (
                "SELECT * FROM meterproof.report_pointers ORDER BY tenant_id, scope, billing_period_id, origin",
                "report_pointers",
            ),
            (
                "SELECT * FROM meterproof.pointer_movements ORDER BY movement_id",
                "pointer_movements",
            ),
            (
                "SELECT tenant_id, run_id, manifest_sha256 FROM meterproof.source_manifests ORDER BY 1,2",
                "source_manifests",
            ),
            (
                "SELECT tenant_id, run_id, candidate_id, output_sha256 FROM meterproof.batch_candidates ORDER BY 1,2,3",
                "batch_candidates",
            ),
            (
                (
                    "SELECT tenant_id, incident_id, diff_digest, approved_for_explorer "
                    "FROM meterproof_read_model.incident_summaries ORDER BY 1,2"
                ),
                "incident_summaries",
            ),
        ):
            if src.execute(query).fetchall() != dst.execute(query).fetchall():
                raise RestoreVerificationError(f"{label} rows differ after restore")

        # Restored writer CAS / immutability triggers must still enforce on dst!
        sample_ver_id = next(iter(wire_reports_by_tenant[tenant_id]))
        for bad_write_sql, params, desc in (
            (
                (
                    "UPDATE meterproof.report_versions SET coverage_note = 'tampered' "
                    "WHERE tenant_id = %s AND report_version_id = %s"
                ),
                (tenant_id, sample_ver_id),
                "report_versions immutability UPDATE",
            ),
            (
                "DELETE FROM meterproof.report_versions WHERE tenant_id = %s AND report_version_id = %s",
                (tenant_id, sample_ver_id),
                "report_versions immutability DELETE",
            ),
            (
                "UPDATE meterproof.pointer_movements SET movement_kind = 'ROLLBACK' WHERE tenant_id = %s",
                (tenant_id,),
                "pointer_movements immutability UPDATE",
            ),
            (
                "UPDATE meterproof.report_pointers SET pointer_version = 0 WHERE tenant_id = %s",
                (tenant_id,),
                "report_pointers CAS monotonic trigger",
            ),
        ):
            enforced = False
            try:
                with dst.transaction():
                    dst.execute(bad_write_sql, params)
            except psycopg.errors.ObjectNotInPrerequisiteState:
                enforced = True
            if not enforced:
                raise RestoreVerificationError(f"restored DB trigger failed to reject {desc}")

    # Exercise verification_api and direct meterproof_read security controls on restored DB.
    prev_db = os.environ.get("METERPROOF_VERIFICATION_DATABASE_URL")
    prev_cli = os.environ.get("METERPROOF_VERIFICATION_API_CLIENTS_FILE")
    prev_demo = os.environ.pop("METERPROOF_PUBLIC_DEMO_TENANT", None)
    try:
        os.environ["METERPROOF_VERIFICATION_DATABASE_URL"] = r_dsn
        os.environ["METERPROOF_VERIFICATION_API_CLIENTS_FILE"] = str(read_clients_file)
        vapp = create_verification_app()
        own_reports = wire_reports_by_tenant[tenant_id]
        foreign_reports = wire_reports_by_tenant[foreign_tenant_id]

        async def _check_api() -> None:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=vapp), base_url="http://restored.test"
            ) as cli:
                if (await cli.get("/readyz")).status_code != 200:
                    raise RestoreVerificationError("restored /readyz failed")
                for ver_id, expected_json in own_reports.items():
                    resp = await cli.get(
                        f"/v1/reports/{ver_id}",
                        headers={"Authorization": f"Bearer {read_token}"},
                    )
                    if (
                        resp.status_code != 200
                        or json.dumps(resp.json(), sort_keys=True) != expected_json
                    ):
                        raise RestoreVerificationError(f"verification_api mismatch on {ver_id}")
                for f_ver_id in foreign_reports:
                    if (
                        await cli.get(
                            f"/v1/reports/{f_ver_id}",
                            headers={"Authorization": f"Bearer {read_token}"},
                        )
                    ).status_code != 404:
                        raise RestoreVerificationError(
                            f"own read_token accessed foreign report {f_ver_id}"
                        )
                if foreign_read_token is not None:
                    for f_ver_id, expected_json in foreign_reports.items():
                        f_resp = await cli.get(
                            f"/v1/reports/{f_ver_id}",
                            headers={"Authorization": f"Bearer {foreign_read_token}"},
                        )
                        if (
                            f_resp.status_code != 200
                            or json.dumps(f_resp.json(), sort_keys=True) != expected_json
                        ):
                            raise RestoreVerificationError(
                                f"foreign verification_api mismatch on {f_ver_id}"
                            )
                    for o_ver_id in own_reports:
                        if (
                            await cli.get(
                                f"/v1/reports/{o_ver_id}",
                                headers={"Authorization": f"Bearer {foreign_read_token}"},
                            )
                        ).status_code != 404:
                            raise RestoreVerificationError(
                                f"foreign read_token accessed own report {o_ver_id}"
                            )
                # Unauthenticated private request -> 404
                if (await cli.get("/v1/reports")).status_code != 404:
                    raise RestoreVerificationError("expected 404 for unauthenticated private read")

        asyncio.run(_check_api())

        # Restored-login SQL security controls: own / foreign / unset + write & SET ROLE denial.
        with psycopg.connect(r_dsn) as rconn:
            with rconn.transaction():
                if rconn.execute(
                    "SELECT count(*) FROM meterproof_read_model.v_published_reports"
                ).fetchone() != (0,):
                    raise RestoreVerificationError("unset tenant returned rows on restored DB")
                rconn.execute("SELECT set_config('meterproof.tenant_id', '', true)")
                if rconn.execute(
                    "SELECT count(*) FROM meterproof_read_model.v_published_reports"
                ).fetchone() != (0,):
                    raise RestoreVerificationError("empty tenant returned rows on restored DB")

            with rconn.transaction():
                rconn.execute("SELECT set_config('meterproof.tenant_id', %s, true)", (tenant_id,))
                own_tenants = {
                    r[0]
                    for r in rconn.execute(
                        "SELECT tenant_id FROM meterproof_read_model.v_published_reports"
                    ).fetchall()
                }
                if own_tenants != {tenant_id}:
                    raise RestoreVerificationError(
                        f"own tenant query returned {own_tenants} instead of {{{tenant_id}}}"
                    )

            with rconn.transaction():
                rconn.execute(
                    "SELECT set_config('meterproof.tenant_id', %s, true)", (foreign_tenant_id,)
                )
                foreign_tenants = {
                    r[0]
                    for r in rconn.execute(
                        "SELECT tenant_id FROM meterproof_read_model.v_published_reports"
                    ).fetchall()
                }
                if foreign_tenants != {foreign_tenant_id}:
                    raise RestoreVerificationError(
                        f"foreign tenant query returned {foreign_tenants}"
                    )

            for denied_sql in (
                "SET ROLE meterproof_view_owner",
                "INSERT INTO meterproof_read_model.tenant_demo_settings(tenant_id) VALUES ('evil')",
                "DELETE FROM meterproof_read_model.v_demo_tenants WHERE false",
                "UPDATE meterproof.report_versions SET coverage_note = 'evil' WHERE false",
                "DELETE FROM meterproof.report_versions WHERE false",
            ):
                denied = False
                try:
                    with rconn.transaction():
                        rconn.execute(denied_sql)
                except psycopg.errors.InsufficientPrivilege:
                    denied = True
                if not denied:
                    raise RestoreVerificationError(f"meterproof_read was not denied: {denied_sql}")
    finally:
        if prev_db is None:
            os.environ.pop("METERPROOF_VERIFICATION_DATABASE_URL", None)
        else:
            os.environ["METERPROOF_VERIFICATION_DATABASE_URL"] = prev_db
        if prev_cli is None:
            os.environ.pop("METERPROOF_VERIFICATION_API_CLIENTS_FILE", None)
        else:
            os.environ["METERPROOF_VERIFICATION_API_CLIENTS_FILE"] = prev_cli
        if prev_demo is not None:
            os.environ["METERPROOF_PUBLIC_DEMO_TENANT"] = prev_demo

    return {
        "verified": True,
        "alembic_version": dst_rev[0] if dst_rev else None,
        "verified_report_versions": len(src_versions),
        "scope_limit": "Logical DB/report recovery only; sealed bundles, Flink checkpoints, Kafka/Connect offsets, and external SQLite ledger require separate recovery receipts.",
    }
