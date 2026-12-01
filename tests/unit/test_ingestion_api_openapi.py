"""The checked-in OpenAPI artifact must match the running FastAPI application."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from services.ingestion_api.app import create_app

ROOT = Path(__file__).resolve().parents[2]


def test_exported_openapi_matches_running_app() -> None:
    exported_path = ROOT / "docs" / "contracts" / "openapi" / "ingestion_api.v1.json"
    exported: dict[str, Any] = json.loads(exported_path.read_text(encoding="utf-8"))

    assert exported == create_app().openapi()
