"""Local durable CDC retirement ledger, outside disposable Docker databases.

The descriptor format and Java artifact stay unchanged. A recovery generation binds
its newly sealed descriptor in this ledger; legacy eligibility is declared at bootstrap.
"""

from __future__ import annotations

import os
import re
import sqlite3
from collections.abc import Iterable, Iterator, Mapping
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any
from uuid import uuid4

DEFAULT_PATH = Path("D:/DATA_ENGINEER/METERPROOF/.meterproof/wave06/cdc-cut-registry.sqlite3")


class RetiredCutError(ValueError):
    """Retired, unbound, pending or unavailable recovery evidence; refuse reuse."""


_BOOTSTRAP_SCHEMA = """
                BEGIN IMMEDIATE;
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
                CREATE TABLE IF NOT EXISTS ledger_identity (
                    singleton INTEGER PRIMARY KEY CHECK (singleton=1),
                    identity TEXT NOT NULL, path TEXT NOT NULL, version INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS legacy_eligibility (
                    connector TEXT NOT NULL, descriptor TEXT NOT NULL,
                    PRIMARY KEY (connector, descriptor)
                );
                CREATE TRIGGER IF NOT EXISTS keep_identity BEFORE DELETE ON ledger_identity
                    BEGIN SELECT RAISE(ABORT, 'ledger identity is permanent'); END;
                CREATE TRIGGER IF NOT EXISTS freeze_identity BEFORE UPDATE ON ledger_identity
                    BEGIN SELECT RAISE(ABORT, 'ledger identity is immutable'); END;
                CREATE TRIGGER IF NOT EXISTS keep_legacy BEFORE DELETE ON legacy_eligibility
                    BEGIN SELECT RAISE(ABORT, 'legacy eligibility is permanent'); END;
                CREATE TRIGGER IF NOT EXISTS freeze_legacy BEFORE UPDATE ON legacy_eligibility
                    BEGIN SELECT RAISE(ABORT, 'legacy eligibility is immutable'); END;
            """


def _path() -> Path:
    return Path(os.environ.get("METERPROOF_P4_CUT_REGISTRY", str(DEFAULT_PATH))).resolve()


def bootstrap(
    *,
    legacy_namespaces: Iterable[str] = (),
    legacy_descriptors: Iterable[Mapping[str, Any]] = (),
) -> str:
    """Explicit operator action; also adopts an intact pre-FIX3 ledger in place.

    Namespace declarations grant initial lab eligibility to that namespace. Prefer
    exact descriptors for saved artifacts. Never bootstrap to repair lost history:
    restore the retained ledger instead. Existing identity/eligibility is immutable.
    """
    path = _path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path, timeout=10)) as db, db:
            db.execute("PRAGMA synchronous=FULL")
            db.executescript(_BOOTSTRAP_SCHEMA)
            if db.execute("SELECT 1 FROM ledger_identity").fetchone():
                raise RetiredCutError(
                    "ledger already bootstrapped; restore it, do not reinitialize"
                )
            identity = uuid4().hex
            db.execute("INSERT INTO ledger_identity VALUES (1,?,?,1)", (identity, str(path)))
            eligible = {(name, "*") for name in legacy_namespaces}
            eligible.update(
                (d["cdc_handoff"]["connector"], d["descriptor_sha256"]) for d in legacy_descriptors
            )
            if any(not name.strip() or not digest for name, digest in eligible):
                raise ValueError("explicit nonempty legacy identities required")
            db.executemany("INSERT INTO legacy_eligibility VALUES (?,?)", sorted(eligible))
            return identity
    except (sqlite3.Error, OSError) as error:
        raise RetiredCutError("CDC retirement ledger bootstrap unavailable") from error


@contextmanager
def ledger() -> Iterator[sqlite3.Connection]:
    # shortcut: local single-writer fence; retain this file with the evidence.
    # Distributed fencing/tamper resistance needs a separate authorized design.
    path = _path()
    try:
        # mode=rw never creates a lost or incorrectly selected ledger.
        with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=10)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            identity = db.execute("SELECT * FROM ledger_identity WHERE singleton=1").fetchone()
            if (
                identity is None
                or identity["version"] != 1
                or not identity["identity"]
                or identity["path"] != str(path)
            ):
                raise RetiredCutError(
                    "CDC retirement ledger uninitialized or path identity differs"
                )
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
            digest = descriptor["descriptor_sha256"] if descriptor is not None else "*"
            eligible = db.execute(
                "SELECT 1 FROM legacy_eligibility WHERE connector=? AND descriptor IN (?, '*')",
                (connector, digest),
            ).fetchone()
            if eligible is None or (
                descriptor is not None and descriptor["cdc_handoff"]["connector"] != connector
            ):
                raise RetiredCutError("no declared legacy eligibility in CDC retirement ledger")
            return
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
