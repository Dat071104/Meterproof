"""Opt-in P2.1 migration, rollback, restore and schema-evolution smoke tests."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import psycopg
import pytest
from psycopg import sql

ROOT = Path(__file__).resolve().parents[2]
DB_DIR = ROOT / "infra" / "db"
COMPOSE_FILE = ROOT / "infra" / "compose" / "compose.yaml"
DATABASE_URL = os.getenv(
    "METERPROOF_DATABASE_URL",
    "postgresql+psycopg://meterproof_local:meterproof_local_only@127.0.0.1:54329/meterproof",
)
PSYCOPG_DATABASE_URL = DATABASE_URL.replace("postgresql+psycopg://", "postgresql://", 1)
DB_USER = os.getenv("METERPROOF_POSTGRES_USER", "meterproof_local")
DB_NAME = os.getenv("METERPROOF_POSTGRES_DB", "meterproof")
TEMP_ROOT = Path(os.getenv("METERPROOF_TEST_TMP", tempfile.gettempdir()))
EXPECTED_TABLES = {
    "request_intents",
    "provider_attempts",
    "source_receipts",
    "provider_observations",
    "invoice_imports",
    "price_policies",
    "outbox_events",
    "job_leases",
    "source_manifests",
    "replay_runs",
    "batch_candidates",
    "verification_decisions",
    "report_versions",
}
CORE_REVISION = "0003"
EVOLUTION_REVISION = "0004"

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("METERPROOF_DB_SMOKE") != "1",
        reason="set METERPROOF_DB_SMOKE=1 to run against the local Compose database",
    ),
]


def run_alembic(directory: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(directory / "alembic.ini"), *arguments],
        cwd=directory,
        text=True,
        capture_output=True,
        check=False,
        env={**os.environ, "METERPROOF_DATABASE_URL": DATABASE_URL},
    )


def compose(*arguments: str) -> list[str]:
    return ["docker", "compose", "-f", str(COMPOSE_FILE), "--profile", "db", *arguments]


def run_compose(*arguments: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        compose(*arguments),
        capture_output=True,
        check=False,
    )


def scalar(query: str) -> Any:
    with psycopg.connect(PSYCOPG_DATABASE_URL) as connection:
        row = connection.execute(query).fetchone()
        assert row is not None
        return row[0]


def require_success(result: subprocess.CompletedProcess[Any]) -> None:
    stdout = (
        result.stdout.decode(errors="replace")
        if isinstance(result.stdout, bytes)
        else result.stdout
    )
    stderr = (
        result.stderr.decode(errors="replace")
        if isinstance(result.stderr, bytes)
        else result.stderr
    )
    assert result.returncode == 0, f"exit={result.returncode}\n{stdout}\n{stderr}"


def migration_head() -> str:
    return str(scalar("SELECT version_num FROM public.alembic_version"))


def database_snapshot() -> dict[str, tuple[int, str]]:
    with psycopg.connect(PSYCOPG_DATABASE_URL) as connection:
        table_names = [
            row[0]
            for row in connection.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'meterproof' ORDER BY tablename"
            ).fetchall()
        ]
        snapshot: dict[str, tuple[int, str]] = {}
        for table_name in table_names:
            query = sql.SQL(
                "SELECT count(*), COALESCE(MD5(STRING_AGG(TO_JSONB(t)::text, E'\\n' "
                "ORDER BY TO_JSONB(t)::text)), MD5('')) FROM meterproof.{} AS t"
            ).format(sql.Identifier(table_name))
            row = connection.execute(query).fetchone()
            assert row is not None
            snapshot[table_name] = (row[0], row[1])
    return snapshot


def test_core_migration_upgrade_downgrade_upgrade() -> None:
    require_success(run_alembic(DB_DIR, "upgrade", "head"))
    with psycopg.connect(PSYCOPG_DATABASE_URL) as connection:
        table_names = {
            row[0]
            for row in connection.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'meterproof'"
            ).fetchall()
        }
    assert table_names == EXPECTED_TABLES
    assert migration_head() == CORE_REVISION

    require_success(run_alembic(DB_DIR, "downgrade", "0001"))
    assert scalar("SELECT EXISTS (SELECT FROM pg_namespace WHERE nspname='meterproof')") is True
    assert scalar("SELECT count(*) FROM pg_tables WHERE schemaname='meterproof'") == 0
    assert migration_head() == "0001"

    require_success(run_alembic(DB_DIR, "upgrade", "head"))
    assert migration_head() == CORE_REVISION
    assert set(database_snapshot()) == EXPECTED_TABLES


def test_pg_dump_restore_and_nullable_schema_evolution() -> None:
    require_success(run_alembic(DB_DIR, "upgrade", "head"))
    before = database_snapshot()
    assert set(before) == EXPECTED_TABLES

    TEMP_ROOT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="meterproof-p2-1-restore-", dir=TEMP_ROOT) as temporary:
        dump_path = Path(temporary) / "meterproof.dump"
        dump = run_compose("exec", "-T", "postgres", "pg_dump", "-Fc", "-U", DB_USER, "-d", DB_NAME)
        require_success(dump)
        dump_path.write_bytes(dump.stdout)
        assert dump_path.stat().st_size > 0

        with psycopg.connect(PSYCOPG_DATABASE_URL) as connection:
            connection.execute("DROP SCHEMA meterproof CASCADE")
            connection.execute("DROP TABLE public.alembic_version")

        container = run_compose("ps", "-q", "postgres")
        require_success(container)
        container_id = container.stdout.decode(errors="replace").strip()
        assert container_id
        copied_dump = subprocess.run(
            ["docker", "cp", str(dump_path), f"{container_id}:/tmp/meterproof-p2-1.dump"],
            capture_output=True,
            check=False,
        )
        require_success(copied_dump)
        restore = run_compose(
            "exec",
            "-T",
            "postgres",
            "pg_restore",
            "--no-owner",
            "--no-privileges",
            "--exit-on-error",
            "-U",
            DB_USER,
            "-d",
            DB_NAME,
            "/tmp/meterproof-p2-1.dump",
        )
        require_success(restore)
        assert database_snapshot() == before
        assert migration_head() == CORE_REVISION

        clone = Path(temporary) / "db-evolution"
        shutil.copytree(DB_DIR, clone)
        revision = clone / "versions" / f"{EVOLUTION_REVISION}_schema_evolution_probe.py"
        revision.write_text(
            f"""from alembic import op
revision = '{EVOLUTION_REVISION}'
down_revision = '{CORE_REVISION}'
branch_labels = None
depends_on = None
def upgrade():
    op.execute('ALTER TABLE meterproof.request_intents ADD COLUMN evolution_probe integer NULL')
def downgrade():
    op.execute('ALTER TABLE meterproof.request_intents DROP COLUMN evolution_probe')
""",
            encoding="utf-8",
        )
        require_success(run_alembic(clone, "upgrade", "head"))
        assert (
            scalar(
                "SELECT is_nullable FROM information_schema.columns "
                "WHERE table_schema='meterproof' AND table_name='request_intents' "
                "AND column_name='evolution_probe'"
            )
            == "YES"
        )
        require_success(run_alembic(clone, "downgrade", CORE_REVISION))
        assert (
            scalar(
                "SELECT EXISTS (SELECT FROM information_schema.columns "
                "WHERE table_schema='meterproof' AND table_name='request_intents' "
                "AND column_name='evolution_probe')"
            )
            is False
        )
        assert migration_head() == CORE_REVISION


def test_invalid_revision_rolls_back_transactional_ddl() -> None:
    require_success(run_alembic(DB_DIR, "upgrade", "head"))
    TEMP_ROOT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="meterproof-p2-1-bad-migration-", dir=TEMP_ROOT
    ) as temporary:
        clone = Path(temporary) / "db"
        shutil.copytree(DB_DIR, clone)
        revision = clone / "versions" / f"{EVOLUTION_REVISION}_invalid_control.py"
        revision.write_text(
            f"""from alembic import op
revision = '{EVOLUTION_REVISION}'
down_revision = '{CORE_REVISION}'
branch_labels = None
depends_on = None
def upgrade():
    op.execute('CREATE TABLE meterproof.transient_should_rollback (id integer PRIMARY KEY)')
    op.execute('SELECT meterproof_intentionally_invalid(')
def downgrade():
    op.execute('DROP TABLE meterproof.transient_should_rollback')
""",
            encoding="utf-8",
        )
        result = run_alembic(clone, "upgrade", "head")
        assert result.returncode != 0, f"invalid revision unexpectedly succeeded: {result.stdout}"

    assert (
        scalar(
            "SELECT EXISTS (SELECT FROM information_schema.tables "
            "WHERE table_schema='meterproof' AND table_name='transient_should_rollback')"
        )
        is False
    )
    assert migration_head() == CORE_REVISION
