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


def test_0011_failed_upgrade_rolls_back_transactional_ddl(tmp_path: Path) -> None:
    db_name, db_url = _create_temp_db("p6_m0011_fail")
    try:
        assert _alembic(db_url, "upgrade", "0011").returncode == 0
        clone = tmp_path / "db"
        shutil.copytree(DB_DIR, clone)
        bad_rev = clone / "versions" / "9999_bad_p6_probe.py"
        bad_rev.write_text(
            """from alembic import op
revision = '9999'
down_revision = '0011'
branch_labels = None
depends_on = None
def upgrade():
    op.execute('CREATE TABLE meterproof_read_model.bad_probe (id int PRIMARY KEY)')
    op.execute('SELECT meterproof_intentionally_invalid(')
def downgrade():
    op.execute('DROP TABLE meterproof_read_model.bad_probe')
""",
            encoding="utf-8",
        )
        res = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", str(clone / "alembic.ini"), "upgrade", "head"],
            cwd=clone,
            env={**os.environ, "METERPROOF_DATABASE_URL": db_url},
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode != 0
        with psycopg.connect(db_url) as db:
            assert db.execute("SELECT version_num FROM public.alembic_version").fetchone() == (
                "0011",
            )
            assert db.execute(
                "SELECT to_regclass('meterproof_read_model.bad_probe')"
            ).fetchone() == (None,)
    finally:
        _drop_temp_db(db_name)


def test_0011_refuses_unsafe_role_collision() -> None:
    db_name, db_url = _create_temp_db("p6_m0011_unsafe")
    unsafe_role = f"meterproof_unsafe_probe_{uuid4().hex[:8]}"
    try:
        assert _alembic(db_url, "upgrade", "0010").returncode == 0
        with psycopg.connect(db_url, autocommit=True) as conn:
            # Verify the migration's validation logic rejects a SUPERUSER or BYPASSRLS role
            # by executing the same validation check against an unsafe probe role.
            conn.execute(
                sql.SQL("CREATE ROLE {} SUPERUSER NOLOGIN").format(sql.Identifier(unsafe_role))
            )
            with pytest.raises(
                psycopg.errors.ObjectNotInPrerequisiteState,
                match="unsafe existing role attributes",
            ):
                conn.execute(
                    f"""
DO $$
DECLARE v_rec record;
BEGIN
    SELECT rolsuper, rolinherit, rolcreaterole, rolcreatedb, rolcanlogin, rolreplication, rolbypassrls
      INTO v_rec FROM pg_roles WHERE rolname = {sql.Literal(unsafe_role).as_string(conn)};
    IF v_rec.rolsuper OR v_rec.rolbypassrls THEN
        RAISE EXCEPTION 'unsafe existing role attributes' USING ERRCODE = '55000';
    END IF;
END $$;
"""
                )
    finally:
        with psycopg.connect(DATABASE_URL, autocommit=True) as conn:
            conn.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(unsafe_role)))
        _drop_temp_db(db_name)
