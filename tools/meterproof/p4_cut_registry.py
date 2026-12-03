"""Local durable CDC retirement ledger, outside disposable Docker databases.

The descriptor format and Java artifact stay unchanged. A recovery generation binds
its newly sealed descriptor in this ledger; legacy namespaces have no generation.
"""

from __future__ import annotations

import os
import re
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from uuid import uuid4

DEFAULT_PATH = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof/wave06/cdc-cut-registry.sqlite3")


class RetiredCutError(ValueError):
    """Retired, unbound, pending or unavailable recovery evidence; refuse reuse."""


@contextmanager
def ledger() -> Iterator[sqlite3.Connection]:
    path = Path(os.environ.get("METERPROOF_P4_CUT_REGISTRY", str(DEFAULT_PATH)))
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(path, timeout=10) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA synchronous=FULL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS recoveries (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    generation TEXT NOT NULL UNIQUE,
                    retired_connector TEXT NOT NULL,
                    connector TEXT NOT NULL,
                    old_cut TEXT NOT NULL,
                    old_descriptor TEXT NOT NULL,
                    new_cut TEXT NOT NULL UNIQUE,
                    ready INTEGER NOT NULL DEFAULT 0 CHECK (ready IN (0,1)),
                    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS bindings (
                    connector TEXT NOT NULL,
                    descriptor TEXT NOT NULL,
                    cut TEXT NOT NULL,
                    generation TEXT NOT NULL,
                    PRIMARY KEY (connector, descriptor)
                );
                CREATE TRIGGER IF NOT EXISTS keep_retirements BEFORE DELETE ON recoveries
                    BEGIN SELECT RAISE(ABORT, 'retirements are permanent'); END;
                CREATE TRIGGER IF NOT EXISTS freeze_retirement BEFORE UPDATE ON recoveries
                    WHEN OLD.ready != 0 OR NEW.ready != 1
                      OR NEW.generation != OLD.generation OR NEW.connector != OLD.connector
                      OR NEW.retired_connector != OLD.retired_connector
                      OR NEW.old_cut != OLD.old_cut OR NEW.old_descriptor != OLD.old_descriptor
                      OR NEW.new_cut != OLD.new_cut OR NEW.sequence != OLD.sequence
                      OR NEW.recorded_at != OLD.recorded_at
                    BEGIN SELECT RAISE(ABORT, 'retirement identity is immutable'); END;
                CREATE TRIGGER IF NOT EXISTS keep_bindings BEFORE DELETE ON bindings
                    BEGIN SELECT RAISE(ABORT, 'bindings are permanent'); END;
                CREATE TRIGGER IF NOT EXISTS freeze_bindings BEFORE UPDATE ON bindings
                    BEGIN SELECT RAISE(ABORT, 'bindings are immutable'); END;
            """)
            # Serialize identity checks and writes as one transaction, including readers.
            db.execute("BEGIN IMMEDIATE")
            yield db
    except (sqlite3.Error, OSError) as error:
        raise RetiredCutError("CDC retirement ledger unavailable; refusing reuse") from error


def _retired(db: sqlite3.Connection, connector: str, cut: str, descriptor: str) -> bool:
    return (
        db.execute(
            "SELECT 1 FROM recoveries WHERE (retired_connector=? OR connector=?) "
            "AND (old_cut=? OR old_descriptor=?) LIMIT 1",
            (connector, connector, cut, descriptor),
        ).fetchone()
        is not None
    )


def retire(
    *, retired_connector: str, connector: str, old_cut: str, old_descriptor: str, new_cut: str
) -> str:
    if not all(x.strip() for x in (retired_connector, connector, old_cut, new_cut)):
        raise ValueError("old and new recovery identities are required")
    if not re.fullmatch(r"[0-9a-f]{64}", old_descriptor):
        raise ValueError("old descriptor SHA-256 identity required")
    if new_cut in {old_cut, old_descriptor}:
        raise ValueError("new recovery identity must differ from retired identities")
    generation = uuid4().hex
    with ledger() as db:
        reused = db.execute(
            "SELECT 1 FROM recoveries WHERE new_cut=? OR old_cut=? OR old_descriptor=? LIMIT 1",
            (new_cut, new_cut, new_cut),
        ).fetchone()
        if reused:
            raise RetiredCutError("new recovery identity has already been used or retired")
        db.execute(
            "INSERT INTO recoveries(generation,retired_connector,connector,old_cut,"
            "old_descriptor,new_cut) VALUES (?,?,?,?,?,?)",
            (generation, retired_connector, connector, old_cut, old_descriptor, new_cut),
        )
    return generation


def complete_recovery(generation: str) -> bool:
    with ledger() as db:
        result = db.execute(
            "UPDATE recoveries SET ready=1 WHERE generation=? AND ready=0", (generation,)
        )
        if result.rowcount != 1:
            raise RetiredCutError("recovery generation missing or already completed")
        return (
            db.execute("SELECT ready FROM recoveries WHERE generation=?", (generation,)).fetchone()[
                0
            ]
            == 1
        )


def bind_descriptor(descriptor: Mapping[str, Any], *, generation: str, new_cut_id: str) -> None:
    connector = descriptor["cdc_handoff"]["connector"]
    digest = descriptor["descriptor_sha256"]
    with ledger() as db:
        latest = db.execute(
            "SELECT * FROM recoveries WHERE connector=? ORDER BY sequence DESC LIMIT 1",
            (connector,),
        ).fetchone()
        if (
            latest is None
            or latest["generation"] != generation
            or not latest["ready"]
            or latest["new_cut"] != new_cut_id
        ):
            raise RetiredCutError("descriptor requires the current completed recovery generation")
        if _retired(db, connector, descriptor["source_manifest_sha256"], digest):
            raise RetiredCutError("descriptor or source cut is retired")
        db.execute(
            "INSERT INTO bindings(connector,descriptor,cut,generation) VALUES (?,?,?,?)",
            (connector, digest, descriptor["source_manifest_sha256"], generation),
        )


def assert_current(connector: str, descriptor: Mapping[str, Any] | None = None) -> None:
    with ledger() as db:
        latest = db.execute(
            "SELECT * FROM recoveries WHERE connector=? OR retired_connector=? "
            "ORDER BY sequence DESC LIMIT 1",
            (connector, connector),
        ).fetchone()
        if latest is None:
            return  # Legacy namespace with no retirement; accepted v1 artifacts unchanged.
        if descriptor is None:
            raise RetiredCutError("recovered namespace requires an explicit generation binding")
        cut = descriptor["source_manifest_sha256"]
        digest = descriptor["descriptor_sha256"]
        if descriptor["cdc_handoff"]["connector"] != connector or _retired(
            db, connector, cut, digest
        ):
            raise RetiredCutError("descriptor or source cut is retired for connector namespace")
        binding = db.execute(
            "SELECT generation,cut FROM bindings WHERE connector=? AND descriptor=?",
            (connector, digest),
        ).fetchone()
        if (
            latest["connector"] != connector
            or not latest["ready"]
            or binding is None
            or binding["generation"] != latest["generation"]
            or binding["cut"] != cut
        ):
            raise RetiredCutError("descriptor is not bound to the current recovery generation")
