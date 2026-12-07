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


def test_metrics_setup_uses_optional_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    import time

    from tools.meterproof import p6_exporter as exporter
    from tools.meterproof.p6_wal_deadline import WalDeadlineError

    deadline = time.monotonic() + 0.05

    def blocked_connect(dsn, *, deadline):
        from tools.meterproof.p6_wal_deadline import remaining_seconds

        time.sleep(remaining_seconds(deadline))
        raise WalDeadlineError("blocked metrics setup refused")

    monkeypatch.setattr(exporter, "connect_deadline", blocked_connect, raising=False)
    with pytest.raises(WalDeadlineError, match="blocked metrics"):
        exporter.ensure_metrics_role(
            "host=127.0.0.1", password="synthetic-local-password", deadline=deadline
        )
    assert time.monotonic() - deadline < 0.2


def test_metrics_setup_default_keeps_existing_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    from tools.meterproof import p6_exporter as exporter

    def default_connect(dsn):
        raise ConnectionError("original default connection")

    monkeypatch.setattr(exporter.psycopg, "connect", default_connect)
    with pytest.raises(ConnectionError, match="original default"):
        exporter.ensure_metrics_role("host=127.0.0.1", password="synthetic-local-password")


def test_slow_setup_refuses_and_persists_series(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json
    import subprocess
    import time
    from contextlib import nullcontext
    from types import SimpleNamespace

    from tools.meterproof.p6_wal_deadline import WalDeadlineError, remaining_seconds

    monkeypatch.setattr(drill, "docker_disk_free_bytes", lambda **kw: 10**12)
    monkeypatch.setattr(drill, "snapshot_unrelated_resources", lambda **kw: {})
    monkeypatch.setattr(drill, "wait_pg_ready", lambda *a, **kw: None)
    monkeypatch.setattr(
        drill,
        "connect_deadline",
        lambda *a, **kw: nullcontext(SimpleNamespace(execute=lambda *a: None)),
    )
    monkeypatch.setattr(
        drill.subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(a[0], 0)
    )

    def slow_setup(dsn, slot, *, deadline):
        time.sleep(remaining_seconds(deadline))
        remaining_seconds(deadline)

    start = time.monotonic()
    with pytest.raises(WalDeadlineError):
        drill.run_bounded_wal_drill(
            out_dir=tmp_path, max_elapsed_seconds=0.08, on_setup_dsn=slow_setup
        )
    assert time.monotonic() - start < 0.4
    series = json.loads((tmp_path / "wal-drill-series.json").read_text())
    assert series[-1]["error_type"] == "WalDeadlineError"


def test_container_check_caps_timeout_by_remaining_time(monkeypatch: pytest.MonkeyPatch) -> None:
    import subprocess
    import time

    def capture(args, **kw):
        assert 0 < kw["timeout"] <= 0.06
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(drill.subprocess, "run", capture)
    assert drill.snapshot_unrelated_resources(deadline=time.monotonic() + 0.06) == {}


def test_alert_poll_cannot_extend_shared_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    import time

    from tools.meterproof import p6_phase3_drills as phase3

    def unavailable(*a, **kw):
        time.sleep(kw["timeout"])
        return 0, None

    monkeypatch.setattr(phase3, "_http_json", unavailable)
    start = time.monotonic()
    with pytest.raises(TimeoutError):
        phase3._poll_prometheus_alert(
            "MeterproofSlotWalPressure", expect_firing=True, timeout_s=45, deadline=start + 0.08
        )
    assert time.monotonic() - start < 0.3


def test_http_deadline_bounds_slow_response_body(monkeypatch: pytest.MonkeyPatch) -> None:
    import time
    from contextlib import nullcontext
    from types import SimpleNamespace

    from tools.meterproof import p6_phase3_drills as phase3
    from tools.meterproof.p6_wal_deadline import WalDeadlineError

    def slow_read():
        time.sleep(0.4)
        return b"{}"

    monkeypatch.setattr(
        phase3, "urlopen", lambda *a, **kw: nullcontext(SimpleNamespace(status=200, read=slow_read))
    )
    start = time.monotonic()
    with pytest.raises(WalDeadlineError):
        phase3._http_json("GET", "http://127.0.0.1/", deadline=start + 0.05)
    assert time.monotonic() - start < 0.25
