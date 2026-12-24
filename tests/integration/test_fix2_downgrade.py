"""Real two-connection writer exclusion across the 0008 downgrade check/DDL gap."""

import importlib.util
from uuid import uuid4

import psycopg
import pytest
from conftest import DATABASE_URL
from psycopg import sql
from test_p3_migration import ROOT, alembic


@pytest.fixture
def downgrade_db():
    base = DATABASE_URL.rsplit("/", 1)[0]
    name = "fix2down_" + uuid4().hex
    url = base + "/" + name
    with psycopg.connect(base + "/postgres", autocommit=True) as db:
        db.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    try:
        # This fixture probes the frozen 0008 boundary, not later P4 revisions.
        result = alembic(url, "upgrade", "0008")
        assert result.returncode == 0, result.stderr
        yield url
    finally:
        with psycopg.connect(base + "/postgres", autocommit=True) as db:
            db.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


def insert(db, evidence):
    db.execute(
        "INSERT INTO meterproof.invoice_imports VALUES ('race','i','2026-11-01_UTC','SYNTHETIC',%s,now(),%s)",
        ("a" * 64, evidence),
    )


def test_check_drop_gap_excludes_writer(downgrade_db, monkeypatch):
    spec = importlib.util.spec_from_file_location(
        "coverage_migration", ROOT / "infra/db/versions/0008_coverage_ownership.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    blocked = []
    with psycopg.connect(downgrade_db) as downgrade:

        class Operations:
            def execute(self, statement):
                result = downgrade.execute(statement)
                if "DO $$ BEGIN" in statement:
                    # Exact historic race window: check finished; DROP not yet issued.
                    with psycopg.connect(downgrade_db) as writer:
                        writer.execute("SET LOCAL lock_timeout='100ms'")
                        try:
                            insert(writer, "{}")
                            writer.commit()
                            blocked.append(False)
                        except psycopg.errors.LockNotAvailable:
                            writer.rollback()
                            blocked.append(True)
                return result

        monkeypatch.setattr(module, "op", Operations())
        module.downgrade()
        downgrade.execute("UPDATE alembic_version SET version_num='0007'")
    assert blocked == [True], "writer committed coverage between check and DROP: evidence lost"
    with psycopg.connect(downgrade_db) as db:
        assert db.execute("SELECT version_num FROM alembic_version").fetchone() == ("0007",)
        assert db.execute("SELECT count(*) FROM meterproof.invoice_imports").fetchone() == (0,)
    assert alembic(downgrade_db, "upgrade", "head").returncode == 0


@pytest.mark.parametrize("evidence", [None, "{}"])
def test_serial_evidence_refusal_or_null_roundtrip(downgrade_db, evidence):
    with psycopg.connect(downgrade_db) as db:
        insert(db, evidence)
    result = alembic(downgrade_db, "downgrade", "0007")
    if evidence is not None:
        assert result.returncode != 0
        assert "refuse loss of invoice coverage evidence" in result.stderr
        with psycopg.connect(downgrade_db) as db:
            assert db.execute("SELECT version_num FROM alembic_version").fetchone() == ("0008",)
            assert db.execute(
                "SELECT coverage_evidence FROM meterproof.invoice_imports"
            ).fetchone() == ({},)
    else:
        assert result.returncode == 0, result.stderr
        assert alembic(downgrade_db, "upgrade", "head").returncode == 0
        with psycopg.connect(downgrade_db) as db:
            assert db.execute(
                "SELECT coverage_evidence FROM meterproof.invoice_imports"
            ).fetchone() == (None,)
