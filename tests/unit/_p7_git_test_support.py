"""Dual-surface guard for P7 tests that inspect live repository git metadata."""

from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def require_git_metadata() -> None:
    """Skip tests that require HEAD/history when run in a materialized Surface A export."""
    if not (ROOT / ".git").exists():
        pytest.skip("Surface A materialized export omits .git metadata and commit history")
