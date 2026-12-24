"""G5 cluster-safe migration 0011 acceptance tests (fresh, populated, rollback, multi-DB, role safety)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from conftest import DATABASE_URL
from p3_support import freeze, oracle_for, seed
from psycopg import sql

from core.publication.publisher import begin_execution, publish
from core.publication.verification import finalize_execution
from core.replay.isolated import load_verified_snapshot, replay_bundle

ROOT = Path(__file__).resolve().parents[2]
DB_DIR = ROOT / "infra" / "db"
DRILL_COMPOSE = ROOT / "infra" / "compose" / "compose.p6-drill.yaml"
VIEW_OWNER_ROLE_COMMENT = "meterproof:managed_role:p6_view_owner:v1"
READ_ROLE_ROLE_COMMENT = "meterproof:managed_role:p6_read:v1"

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.getenv("METERPROOF_DB_SMOKE") != "1", reason="local DB opt-in"),
]


def _alembic(url: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "infra/db/alembic.ini", *args],
        cwd=ROOT,
        env={**os.environ, "METERPROOF_DATABASE_URL": url},
        capture_output=True,
        text=True,
        check=False,
    )


def _create_temp_db(prefix: str) -> tuple[str, str]:
    name = f"{prefix}_{uuid4().hex[:12]}"
    base = DATABASE_URL.rsplit("/", 1)[0]
    with psycopg.connect(base + "/postgres", autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    return name, f"{base}/{name}"


def _drop_temp_db(name: str) -> None:
    base = DATABASE_URL.rsplit("/", 1)[0]
    with psycopg.connect(base + "/postgres", autocommit=True) as admin:
        admin.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
        )


def _core_table_hashes(dsn: str) -> dict[str, tuple[int, str]]:
    with psycopg.connect(dsn) as conn:
        tables = [
            row[0]
            for row in conn.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'meterproof' ORDER BY tablename"
            ).fetchall()
        ]
        result: dict[str, tuple[int, str]] = {}
        for table_name in tables:
            row = conn.execute(
                sql.SQL(
                    "SELECT count(*), COALESCE(MD5(STRING_AGG(TO_JSONB(t)::text, E'\\n' "
                    "ORDER BY TO_JSONB(t)::text)), MD5('')) FROM meterproof.{} AS t"
                ).format(sql.Identifier(table_name))
            ).fetchone()
            assert row is not None
            result[table_name] = (int(row[0]), str(row[1]))
    return result


def test_0011_fresh_upgrade_downgrade_upgrade_and_multi_db_role_reuse() -> None:
    db1_name, db1_url = _create_temp_db("p6_m0011_a")
    db2_name, db2_url = _create_temp_db("p6_m0011_b")
    try:
        for url in (db1_url, db2_url):
            res = _alembic(url, "upgrade", "0011")
            assert res.returncode == 0, res.stderr

        # Downgrade DB1 to 0010: removes DB1 views/policies/schema without breaking DB2 or roles.
        down = _alembic(db1_url, "downgrade", "0010")
        assert down.returncode == 0, down.stderr

        with psycopg.connect(db1_url) as conn1:
            assert conn1.execute(
                "SELECT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = 'meterproof_read_model')"
            ).fetchone() == (False,)
            assert conn1.execute("SELECT version_num FROM public.alembic_version").fetchone() == (
                "0010",
            )

        with psycopg.connect(db2_url) as conn2:
            assert conn2.execute(
                "SELECT count(*) FROM information_schema.views WHERE table_schema = 'meterproof_read_model'"
            ).fetchone() == (6,)
            assert conn2.execute(
                "SELECT count(*) FROM pg_roles WHERE rolname IN ('meterproof_read', 'meterproof_view_owner')"
            ).fetchone() == (2,)

        # Re-upgrade DB1 to 0011 reusing cluster roles cleanly.
        reup = _alembic(db1_url, "upgrade", "0011")
        assert reup.returncode == 0, reup.stderr
    finally:
        _drop_temp_db(db1_name)
        _drop_temp_db(db2_name)


def test_0011_populated_0010_upgrade_preserves_historical_hashes(
    api_harness, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import conftest
    import p3_support

    db_name, db_url = _create_temp_db("p6_m0011_pop")
    try:
        assert _alembic(db_url, "upgrade", "0010").returncode == 0
        monkeypatch.setenv("METERPROOF_DATABASE_URL", db_url)
        monkeypatch.setattr(conftest, "DATABASE_URL", db_url)
        monkeypatch.setattr(p3_support, "DATABASE_URL", db_url)
        artifacts = tmp_path / "pop"
        artifacts.mkdir()
        population = seed(api_harness, artifacts)
        bundle = artifacts / "v1"
        frozen, _ = freeze(population, bundle)
        snapshot = load_verified_snapshot(bundle, ROOT)
        with psycopg.connect(db_url) as db:
            run_id = begin_execution(db, frozen.manifest, "P3-F1")
        candidate = replay_bundle(bundle, ROOT, db_url, artifacts, run_id=run_id)
        with psycopg.connect(db_url) as db:
            decision = finalize_execution(
                db, snapshot, candidate, run_id, "P3-F1", oracle_for(snapshot)
            )
            assert decision["published_eligible"]
            published = publish(db, tenant_id=population["tenant"], run_id=run_id, scope="P3-F1")

        before = _core_table_hashes(db_url)
        up = _alembic(db_url, "upgrade", "0011")
        assert up.returncode == 0, up.stderr
        after = _core_table_hashes(db_url)
        assert after == before

        with psycopg.connect(db_url) as db:
            row = db.execute(
                "SELECT report_version_id FROM meterproof.report_versions WHERE tenant_id=%s",
                (population["tenant"],),
            ).fetchone()
            assert row == (published["report_version_id"],)
    finally:
        _drop_temp_db(db_name)


def test_0011_actual_mid_migration_failure_rolls_back_transactional_ddl(tmp_path: Path) -> None:
    db_name, db_url = _create_temp_db("p6_m0011_fail")
    try:
        assert _alembic(db_url, "upgrade", "0010").returncode == 0
        clone = tmp_path / "db"
        shutil.copytree(DB_DIR, clone)
        rev_0011 = clone / "versions" / "0011_read_model_and_least_privilege.py"
        original_text = rev_0011.read_text(encoding="utf-8")
        marker = "\ndef downgrade() -> None:"
        assert marker in original_text
        injected = original_text.replace(
            marker,
            "\n    op.execute('SELECT meterproof_intentionally_invalid(')\n" + marker,
            1,
        )
        rev_0011.write_text(injected, encoding="utf-8")

        res = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", str(clone / "alembic.ini"), "upgrade", "0011"],
            cwd=clone,
            env={**os.environ, "METERPROOF_DATABASE_URL": db_url},
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode != 0
        with psycopg.connect(db_url) as db:
            assert db.execute("SELECT version_num FROM public.alembic_version").fetchone() == (
                "0010",
            )
            assert db.execute(
                "SELECT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = 'meterproof_read_model')"
            ).fetchone() == (False,)
            assert db.execute(
                "SELECT c.relrowsecurity FROM pg_class c "
                "JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = 'meterproof' AND c.relname = 'report_versions'"
            ).fetchone() == (False,)
            assert (
                db.execute(
                    "SELECT 1 FROM pg_policies "
                    "WHERE schemaname = 'meterproof' AND tablename = 'report_versions' "
                    "AND policyname = 'p6_view_owner_tenant_select'"
                ).fetchone()
                is None
            )
    finally:
        _drop_temp_db(db_name)


def test_0011_real_upgrade_refuses_unsafe_role_collisions_in_disposable_cluster() -> None:
    drill_project = f"meterproof_p6_m0011_{uuid4().hex[:8]}"
    drill_port = "54341"
    drill_env = {**os.environ, "METERPROOF_DRILL_POSTGRES_PORT": drill_port}
    drill_dsn = (
        f"postgresql://meterproof_local:meterproof_local_only@127.0.0.1:{drill_port}/meterproof"
    )
    helper_role = f"helper_grp_{uuid4().hex[:8]}"

    up_cluster = subprocess.run(
        [
            "docker",
            "compose",
            "-p",
            drill_project,
            "-f",
            str(DRILL_COMPOSE),
            "up",
            "-d",
            "--wait",
        ],
        env=drill_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert up_cluster.returncode == 0, up_cluster.stderr

    def _reset_drill_to_0010() -> None:
        with psycopg.connect(drill_dsn.rsplit("/", 1)[0] + "/postgres", autocommit=True) as admin:
            admin.execute("DROP DATABASE IF EXISTS meterproof WITH (FORCE)")
            admin.execute("CREATE DATABASE meterproof")
            admin.execute("DROP ROLE IF EXISTS meterproof_read")
            admin.execute("DROP ROLE IF EXISTS meterproof_view_owner")
            admin.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(helper_role)))
        res_10 = _alembic(drill_dsn, "upgrade", "0010")
        assert res_10.returncode == 0, res_10.stderr

    try:
        # 1) Role with extra direct grant on Core base table -> REAL 0011 upgrade must REFUSE.
        _reset_drill_to_0010()
        with psycopg.connect(drill_dsn, autocommit=True) as conn:
            conn.execute(
                "CREATE ROLE meterproof_read "
                "NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS"
            )
            conn.execute(
                sql.SQL("COMMENT ON ROLE meterproof_read IS {}").format(
                    sql.Literal(READ_ROLE_ROLE_COMMENT)
                )
            )
            conn.execute("GRANT USAGE ON SCHEMA meterproof TO meterproof_read")
            conn.execute("GRANT SELECT ON meterproof.source_receipts TO meterproof_read")
        res = _alembic(drill_dsn, "upgrade", "0011")
        assert res.returncode != 0, (
            "expected 0011 to refuse pre-existing extra grants on meterproof_read"
        )
        with psycopg.connect(drill_dsn) as conn:
            assert conn.execute("SELECT version_num FROM public.alembic_version").fetchone() == (
                "0010",
            )

        # 2) Role with default privileges -> REAL 0011 upgrade must REFUSE.
        _reset_drill_to_0010()
        with psycopg.connect(drill_dsn, autocommit=True) as conn:
            conn.execute(
                "CREATE ROLE meterproof_read "
                "NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS"
            )
            conn.execute(
                sql.SQL("COMMENT ON ROLE meterproof_read IS {}").format(
                    sql.Literal(READ_ROLE_ROLE_COMMENT)
                )
            )
            conn.execute(
                "ALTER DEFAULT PRIVILEGES IN SCHEMA meterproof GRANT SELECT ON TABLES TO meterproof_read"
            )
        res = _alembic(drill_dsn, "upgrade", "0011")
        assert res.returncode != 0, "expected 0011 to refuse default privileges on meterproof_read"

        # 3) Role with role membership -> REAL 0011 upgrade must REFUSE.
        _reset_drill_to_0010()
        with psycopg.connect(drill_dsn, autocommit=True) as conn:
            conn.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(helper_role)))
            conn.execute(
                "CREATE ROLE meterproof_read "
                "NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS"
            )
            conn.execute(
                sql.SQL("COMMENT ON ROLE meterproof_read IS {}").format(
                    sql.Literal(READ_ROLE_ROLE_COMMENT)
                )
            )
            conn.execute(sql.SQL("GRANT {} TO meterproof_read").format(sql.Identifier(helper_role)))
        res = _alembic(drill_dsn, "upgrade", "0011")
        assert res.returncode != 0, "expected 0011 to refuse role membership on meterproof_read"

        # 4) Role without project provenance marker -> REAL 0011 upgrade must REFUSE.
        _reset_drill_to_0010()
        with psycopg.connect(drill_dsn, autocommit=True) as conn:
            conn.execute(
                "CREATE ROLE meterproof_read "
                "NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS"
            )
        res = _alembic(drill_dsn, "upgrade", "0011")
        assert res.returncode != 0, "expected 0011 to refuse unowned role without provenance marker"

        # 4b) Role with ownership dependency in current DB -> REAL 0011 upgrade must REFUSE.
        _reset_drill_to_0010()
        with psycopg.connect(drill_dsn, autocommit=True) as conn:
            conn.execute(
                "CREATE ROLE meterproof_read "
                "NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS"
            )
            conn.execute(
                sql.SQL("COMMENT ON ROLE meterproof_read IS {}").format(
                    sql.Literal(READ_ROLE_ROLE_COMMENT)
                )
            )
            conn.execute("CREATE TABLE public.probe_owned_by_read (id int)")
            conn.execute("ALTER TABLE public.probe_owned_by_read OWNER TO meterproof_read")
        res = _alembic(drill_dsn, "upgrade", "0011")
        assert res.returncode != 0, "expected 0011 to refuse role owning objects in target DB"

        # 4c) Role with unsafe attributes (SUPERUSER) -> REAL 0011 upgrade must REFUSE.
        _reset_drill_to_0010()
        with psycopg.connect(drill_dsn, autocommit=True) as conn:
            conn.execute("CREATE ROLE meterproof_read SUPERUSER NOLOGIN")
            conn.execute(
                sql.SQL("COMMENT ON ROLE meterproof_read IS {}").format(
                    sql.Literal(READ_ROLE_ROLE_COMMENT)
                )
            )
        res = _alembic(drill_dsn, "upgrade", "0011")
        assert res.returncode != 0, "expected 0011 to refuse SUPERUSER attributes"

        # 5) Clean project roles WITH provenance markers -> REAL 0011 upgrade REUSES cleanly.
        _reset_drill_to_0010()
        with psycopg.connect(drill_dsn, autocommit=True) as conn:
            conn.execute(
                "CREATE ROLE meterproof_view_owner "
                "NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS"
            )
            conn.execute(
                sql.SQL("COMMENT ON ROLE meterproof_view_owner IS {}").format(
                    sql.Literal(VIEW_OWNER_ROLE_COMMENT)
                )
            )
            conn.execute(
                "CREATE ROLE meterproof_read "
                "NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS"
            )
            conn.execute(
                sql.SQL("COMMENT ON ROLE meterproof_read IS {}").format(
                    sql.Literal(READ_ROLE_ROLE_COMMENT)
                )
            )
        res = _alembic(drill_dsn, "upgrade", "0011")
        assert res.returncode == 0, res.stderr
        with psycopg.connect(drill_dsn) as conn:
            assert conn.execute("SELECT version_num FROM public.alembic_version").fetchone() == (
                "0011",
            )
    finally:
        subprocess.run(
            [
                "docker",
                "compose",
                "-p",
                drill_project,
                "-f",
                str(DRILL_COMPOSE),
                "down",
                "-v",
                "--remove-orphans",
            ],
            env=drill_env,
            capture_output=True,
            check=False,
        )
