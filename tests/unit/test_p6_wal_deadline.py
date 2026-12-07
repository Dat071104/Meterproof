"""FIX3 WAL deadline controls: no Docker needed for refusal and injected slow I/O."""

from pathlib import Path

import pytest

from tools.meterproof import p6_wal_drill as drill


def test_preflight_refusal_persists_series(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(drill, "docker_disk_free_bytes", lambda **kw: 0)
    with pytest.raises(drill.WalBudgetRefusalError):
        drill.run_bounded_wal_drill(out_dir=tmp_path)
    assert (tmp_path / "wal-drill-series.json").is_file()


def test_non_main_connection_deadline_aborts_slow_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    import time
    from types import SimpleNamespace
    from typing import Any, cast

    import psycopg
    from psycopg import waiting

    from tools.meterproof.p6_wal_deadline import DeadlineConnection, WalDeadlineError

    # A snapshot/replication connection has the same client wait deadline as main.
    conn = object.__new__(DeadlineConnection)
    conn.deadline = time.monotonic() + 0.08
    finished = []
    conn.pgconn = cast(
        Any,
        SimpleNamespace(
            socket=0, status=psycopg.pq.ConnStatus.BAD, finish=lambda: finished.append(True)
        ),
    )

    def slow_wait(gen, socket, *, interval, timeout):
        assert 0 < timeout <= 0.08
        time.sleep(timeout)
        raise psycopg.errors._WaitTimeout()

    monkeypatch.setattr(waiting, "wait", slow_wait)
    with pytest.raises(WalDeadlineError):
        conn.wait(iter(()))
    assert finished


def test_connection_refuses_when_deadline_expired() -> None:
    import time

    from tools.meterproof.p6_wal_deadline import WalDeadlineError, connect_deadline

    with pytest.raises(WalDeadlineError):
        connect_deadline("hostaddr=127.0.0.1 port=59998", deadline=time.monotonic() - 1)
