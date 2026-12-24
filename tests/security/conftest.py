"""Pytest fixtures for security tests reusing integration APIHarness without duplication."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

_INTEGRATION_DIR = Path(__file__).resolve().parents[1] / "integration"
if str(_INTEGRATION_DIR) not in sys.path:
    sys.path.append(str(_INTEGRATION_DIR))

_INTEGRATION_CONFTEST_PATH = _INTEGRATION_DIR / "conftest.py"
_SPEC = importlib.util.spec_from_file_location(
    "_meterproof_integration_conftest", _INTEGRATION_CONFTEST_PATH
)
assert _SPEC is not None and _SPEC.loader is not None
_INTEGRATION_CONFTEST = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _INTEGRATION_CONFTEST
_SPEC.loader.exec_module(_INTEGRATION_CONFTEST)

APIHarness: Any = _INTEGRATION_CONFTEST.APIHarness
DATABASE_URL: str = _INTEGRATION_CONFTEST.DATABASE_URL
PROVIDER_BINDING: dict[str, str] = _INTEGRATION_CONFTEST.PROVIDER_BINDING
api_harness = _INTEGRATION_CONFTEST.api_harness

__all__ = [
    "DATABASE_URL",
    "PROVIDER_BINDING",
    "_INTEGRATION_CONFTEST",
    "APIHarness",
    "api_harness",
]
