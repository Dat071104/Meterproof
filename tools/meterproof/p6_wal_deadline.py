"""One absolute deadline for the disposable WAL drill's PostgreSQL connections.

Uses the pinned psycopg wait API: a client timeout closes the socket, including
replication commands and snapshot reads. No cancellation grace extends the deadline.
"""

from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable
from typing import Any

import psycopg
from psycopg import waiting
from psycopg.conninfo import make_conninfo


def call_before_deadline[T](call: Callable[[], T], *, deadline: float) -> T:
    """Bound caller wait for local HTTP I/O, including a slowly delivered body.

    The daemon's socket timeout is also capped by the caller. It owns no database
    writes; a late HTTP response is discarded after the shared deadline.
    """
    done = threading.Event()
    result: list[T] = []
    errors: list[BaseException] = []

    def invoke() -> None:
        try:
            result.append(call())
        except BaseException as exc:  # noqa: BLE001 - propagate worker failure to caller
            errors.append(exc)
        finally:
            done.set()

    remaining_seconds(deadline)
    threading.Thread(target=invoke, daemon=True).start()
    if not done.wait(remaining_seconds(deadline)):
        raise WalDeadlineError("WAL drill HTTP operation exceeded remaining deadline")
    remaining_seconds(deadline)
    if errors:
        raise errors[0]
    return result[0]


class WalDeadlineError(RuntimeError):
    """The drill has exhausted its shared database I/O deadline."""


def remaining_seconds(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise WalDeadlineError("WAL drill database deadline exhausted")
    return remaining


class DeadlineConnection(psycopg.Connection[Any]):
    deadline: float = math.inf

    def wait(self, gen: Any, interval: float = 0.1, timeout: float | None = None) -> Any:
        try:
            remaining = remaining_seconds(self.deadline)
            return waiting.wait(
                gen,
                self.pgconn.socket,
                interval=interval,
                timeout=min(remaining, timeout) if timeout is not None else remaining,
            )
        except (psycopg.errors._WaitTimeout, WalDeadlineError) as exc:
            self.pgconn.finish()
            raise WalDeadlineError(
                "WAL drill database operation exceeded remaining deadline"
            ) from exc


def connect_deadline(
    dsn: str, *, deadline: float, replication: str | None = None
) -> DeadlineConnection:
    remaining = remaining_seconds(deadline)
    params: dict[str, Any] = {
        "connect_timeout": max(1, math.ceil(remaining)),
        "options": f"-c statement_timeout={max(1, int(remaining * 1000))}",
    }
    if replication is not None:
        params["replication"] = replication
    # _connect_gen is the pinned driver's nonblocking connect path; wait_conn's
    # timeout enforces sub-second remaining time (libpq connect_timeout rounds up).
    gen = DeadlineConnection._connect_gen(make_conninfo(dsn, **params))
    try:
        conn = waiting.wait_conn(gen, interval=0.05, timeout=remaining_seconds(deadline))
    except psycopg.errors._WaitTimeout as exc:
        gen.close()
        raise WalDeadlineError("WAL drill connection exceeded remaining deadline") from exc
    conn.deadline = deadline
    conn.autocommit = True
    return conn
