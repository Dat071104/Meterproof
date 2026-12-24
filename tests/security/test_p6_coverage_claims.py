"""Coverage ownership across concurrent imports and an actual PostgreSQL commit failure."""

from __future__ import annotations

import os
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import psycopg
import pytest

import services.ingestion_api.invoice_imports as imports
from core.evidence.adapters.invoice_csv import CSV_COLUMNS
from tests.security.conftest import DATABASE_URL

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.getenv("METERPROOF_DB_SMOKE") != "1", reason="local DB opt-in"),
]


def test_identical_claimant_survives_publishers_real_commit_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "same.csv"
    source.write_text(
        ",".join(CSV_COLUMNS)
        + "\nline1,seg1,2026-11-01_UTC,ref1,0.05,2026-11-30T14:00:00Z,2026-11-30T14:00:01Z\n",
        encoding="utf-8",
    )
    destination = tmp_path / "coverage.json"
    installed = threading.Event()
    claimant_attempted = threading.Event()
    reservation_blocked = threading.Event()
    claimant_finished = threading.Event()
    context = threading.local()
    prefix = uuid4().hex
    expected: list[bytes] = []
    original_publish = imports._publish_coverage_no_clobber
    original_persist = imports.persist_invoice_import
    original_exists = Path.exists
    original_open = os.open
    original_import = imports.import_invoice_csv

    def adapt(*args: Any, **kwargs: Any) -> Any:
        result = original_import(*args, **kwargs)
        context.adapter_done = True
        return result

    def persist(conn: Any, **kwargs: Any) -> Any:
        result = original_persist(conn, **kwargs)
        if context.label == "A":
            # The INSERT succeeds; only COMMIT checks the deferred FK and fails.
            conn.execute("CREATE TEMP TABLE commit_parent (id int PRIMARY KEY) ON COMMIT DROP")
            conn.execute(
                "CREATE TEMP TABLE commit_child (id int REFERENCES commit_parent(id) "
                "DEFERRABLE INITIALLY DEFERRED) ON COMMIT DROP"
            )
            conn.execute("INSERT INTO commit_child VALUES (1)")
        return result

    def publish(staged: Path, target: Path) -> Any:
        result = original_publish(staged, target)
        if context.label == "A":
            expected.append(target.read_bytes())
            installed.set()
            assert claimant_attempted.wait(15), "B never attempted destination claim"
            if reservation_blocked.is_set():
                assert not claimant_finished.is_set(), "B finished while A owned the reservation"
            else:
                # Before FIX3, wait for the actual committed adoption, never a timed guess.
                assert claimant_finished.wait(15), "unreserved B never completed adoption"
        return result

    def exists(path: Path) -> bool:
        value = original_exists(path)
        if (
            path == destination
            and getattr(context, "label", None) == "B"
            and getattr(context, "adapter_done", False)
        ):
            claimant_attempted.set()  # FIX2's unreserved existing-file adoption.
        return value

    def open_file(path: Any, flags: int, *args: Any, **kwargs: Any) -> int:
        claimant_lock = (
            getattr(context, "label", None) == "B"
            and Path(path) == destination.with_name(f".{destination.name}.claim")
            and flags & os.O_EXCL
        )
        try:
            return original_open(path, flags, *args, **kwargs)
        except FileExistsError:
            if claimant_lock:
                reservation_blocked.set()
                claimant_attempted.set()  # B has actually been refused A's owned reservation.
            raise

    monkeypatch.setattr(imports, "persist_invoice_import", persist)
    monkeypatch.setattr(imports, "import_invoice_csv", adapt)
    monkeypatch.setattr(imports, "_publish_coverage_no_clobber", publish)
    monkeypatch.setattr(Path, "exists", exists)
    monkeypatch.setattr(os, "open", open_file)

    def run(label: str) -> str:
        context.label = label
        try:
            with psycopg.connect(DATABASE_URL) as conn:
                imports.guarded_import_local_invoice_csv(
                    conn,
                    csv_path=source,
                    allowed_input_root=tmp_path,
                    coverage_path=destination,
                    allowed_output_root=tmp_path,
                    tenant_id=f"claim-{prefix}-{label}",
                    invoice_import_id=f"import-{label}",
                    billing_period_id="2026-11-01_UTC",
                    first_observed_at=datetime(2026, 12, 1, tzinfo=UTC),
                    expected_segments=("seg1",),
                )
            return "committed"
        except psycopg.errors.ForeignKeyViolation:
            assert label == "A"
            return "commit failed"
        finally:
            if label == "B":
                claimant_finished.set()

    with ThreadPoolExecutor(max_workers=2) as executor:
        publisher = executor.submit(run, "A")
        assert installed.wait(15), "A never installed coverage"
        claimant = executor.submit(run, "B")
        assert publisher.result(timeout=30) == "commit failed"
        assert claimant.result(timeout=30) == "committed"

    with psycopg.connect(DATABASE_URL) as conn:
        for label, count in (("A", 0), ("B", 1)):
            for table in ("invoice_imports", "source_receipts", "outbox_events"):
                assert conn.execute(
                    f"SELECT count(*) FROM meterproof.{table} WHERE tenant_id=%s",
                    (f"claim-{prefix}-{label}",),
                ).fetchone() == (count,)
    assert destination.exists(), "B committed but A rollback removed B's coverage"
    assert destination.read_bytes() == expected[0]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["coverage.json", "same.csv"]
