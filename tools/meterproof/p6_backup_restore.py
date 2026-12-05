"""G8 logical DB backup, fresh-cluster restore, and security/parity verification."""

from __future__ import annotations

import asyncio
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

import httpx
import psycopg
from psycopg import sql

from core.publication.publisher import read_report
from services.verification_api.app import create_app as create_verification_app
from tools.meterproof.p6_read_model import provision_ephemeral_read_login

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


def ensure_cluster_roles_for_restore(restored_admin_dsn: str, *, read_password: str) -> str:
    """Safely recreate documented P6 read/view-owner roles in a fresh PostgreSQL cluster."""
    dsn = _normalize_dsn(restored_admin_dsn)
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
        if (
            conn.execute("SELECT 1 FROM pg_roles WHERE rolname = 'meterproof_read'").fetchone()
            is None
        ):
            conn.execute(
                "CREATE ROLE meterproof_read "
                "NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS"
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


def _snapshot_triggers(conn: psycopg.Connection[Any]) -> list[tuple[str, str, str]]:
    return [
        (str(r[0]), str(r[1]), str(r[2]))
        for r in conn.execute(
            "SELECT n.nspname, c.relname, t.tgname "
            "FROM pg_trigger t "
            "JOIN pg_class c ON c.oid = t.tgrelid "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE NOT t.tgisinternal AND n.nspname IN ('meterproof', 'meterproof_stream', 'meterproof_read_model') "
            "ORDER BY 1, 2, 3"
        ).fetchall()
    ]


def _snapshot_sequences(conn: psycopg.Connection[Any]) -> dict[str, tuple[int, bool]]:
    seqs = [
        (str(r[0]), str(r[1]))
        for r in conn.execute(
            "SELECT sequence_schema, sequence_name FROM information_schema.sequences "
            "WHERE sequence_schema IN ('meterproof', 'meterproof_stream', 'meterproof_read_model') "
            "ORDER BY 1, 2"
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

        # View ownership and security_barrier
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

        # Base table denial for meterproof_read
        for denied_table in (
            "meterproof.source_receipts",
            "meterproof.outbox_events",
            "meterproof.report_versions",
            "meterproof_read_model.incident_summaries",
        ):
            if dst.execute(
                "SELECT has_table_privilege('meterproof_read', %s, 'SELECT')",
                (denied_table,),
            ).fetchone() != (False,):
                raise RestoreVerificationError(
                    f"meterproof_read unexpectedly has SELECT on {denied_table}"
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

        # Triggers & sequences parity
        if _snapshot_triggers(src) != _snapshot_triggers(dst):
            raise RestoreVerificationError("trigger set differs after restore")
        if _snapshot_sequences(src) != _snapshot_sequences(dst):
            raise RestoreVerificationError("sequence state differs after restore")

        # Canonical read_report bytes for EVERY published report version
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

        wire_reports_by_version: dict[str, str] = {}
        for t_id, ver_id in src_versions:
            s_bytes = json.dumps(read_report(src, t_id, ver_id), sort_keys=True)
            d_bytes = json.dumps(read_report(dst, t_id, ver_id), sort_keys=True)
            if s_bytes != d_bytes:
                raise RestoreVerificationError(f"read_report bytes differ for {t_id}/{ver_id}")
            if t_id == tenant_id:
                wire_reports_by_version[ver_id] = d_bytes

        # Pointer & movement history parity
        for query, label in (
            (
                (
                    "SELECT tenant_id, scope, billing_period_id, origin, current_report_version_id, "
                    "pointer_version, movement_kind FROM meterproof.report_pointers ORDER BY 1,2,3,4"
                ),
                "report_pointers",
            ),
            (
                (
                    "SELECT movement_id, tenant_id, scope, billing_period_id, origin, "
                    "from_report_version_id, to_report_version_id, pointer_version, movement_kind "
                    "FROM meterproof.pointer_movements ORDER BY movement_id"
                ),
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

    # Exercise verification_api against restored DB as actual limited meterproof_read login.
    import os

    prev_db = os.environ.get("METERPROOF_VERIFICATION_DATABASE_URL")
    prev_cli = os.environ.get("METERPROOF_VERIFICATION_API_CLIENTS_FILE")
    prev_demo = os.environ.pop("METERPROOF_PUBLIC_DEMO_TENANT", None)
    try:
        os.environ["METERPROOF_VERIFICATION_DATABASE_URL"] = r_dsn
        os.environ["METERPROOF_VERIFICATION_API_CLIENTS_FILE"] = str(read_clients_file)
        vapp = create_verification_app()

        async def _check_api() -> None:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=vapp), base_url="http://restored.test"
            ) as cli:
                if (await cli.get("/readyz")).status_code != 200:
                    raise RestoreVerificationError("restored /readyz failed")
                for ver_id, expected_json in wire_reports_by_version.items():
                    resp = await cli.get(
                        f"/v1/reports/{ver_id}",
                        headers={"Authorization": f"Bearer {read_token}"},
                    )
                    if (
                        resp.status_code != 200
                        or json.dumps(resp.json(), sort_keys=True) != expected_json
                    ):
                        raise RestoreVerificationError(f"verification_api mismatch on {ver_id}")
                # Unauthenticated private request -> 404
                if (await cli.get("/v1/reports")).status_code != 404:
                    raise RestoreVerificationError("expected 404 for unauthenticated private read")
                # Cross-tenant query via RLS check with unset setting -> 0 rows
                with psycopg.connect(r_dsn) as rconn, rconn.transaction():
                    if rconn.execute(
                        "SELECT count(*) FROM meterproof_read_model.v_published_reports"
                    ).fetchone() != (0,):
                        raise RestoreVerificationError("unset tenant returned rows on restored DB")
                    rconn.execute(
                        "SELECT set_config('meterproof.tenant_id', %s, true)", (foreign_tenant_id,)
                    )
                    foreign_rows = rconn.execute(
                        "SELECT report_version_id FROM meterproof_read_model.v_published_reports"
                    ).fetchall()
                    if any(r[0] in wire_reports_by_version for r in foreign_rows):
                        raise RestoreVerificationError("foreign tenant saw tenant_id reports")

        asyncio.run(_check_api())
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
