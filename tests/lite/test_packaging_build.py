"""Wheel build-content checks for the separate Lite build backend (L1.1/L1.3)."""

from __future__ import annotations

import importlib.util
import zipfile
from pathlib import Path
from types import ModuleType
from typing import Any, cast

ROOT = Path(__file__).resolve().parents[2]


def _load_backend() -> ModuleType:
    path = ROOT / "packaging" / "lite" / "backend.py"
    spec = importlib.util.spec_from_file_location("lite_packaging_backend", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_wheel_contains_package_schema_metadata_and_console_script(tmp_path: Path) -> None:
    backend = _load_backend()
    first = cast(str, backend.build_wheel(str(tmp_path)))
    assert first == "meterproof_lite-0.1.0-py3-none-any.whl"
    wheel = tmp_path / first
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
        assert "meterproof_lite/__init__.py" in names
        assert "meterproof_lite/cli.py" in names
        assert "meterproof_lite/lite_audit_report.v1.schema.json" in names
        assert "meterproof_lite-0.1.0.dist-info/entry_points.txt" in names
        schema_bytes = archive.read("meterproof_lite/lite_audit_report.v1.schema.json")
        source_schema = ROOT / "contracts" / "jsonschema" / "lite_audit_report.v1.schema.json"
        assert schema_bytes == source_schema.read_bytes()
        metadata = archive.read("meterproof_lite-0.1.0.dist-info/METADATA").decode("utf-8")
        for dependency in (
            "Requires-Dist: duckdb==2.0.1",
            "Requires-Dist: jsonschema==4.23.0",
            "Requires-Dist: rfc3339-validator==0.1.4",
            "Requires-Dist: tzdata==2026.6",
        ):
            assert dependency in metadata
        assert "Metadata-Version: 2.4" in metadata
        assert "License-Expression: Apache-2.0" in metadata
        assert "License-File: LICENSE" in metadata
        assert "\nLicense:" not in "\n" + metadata
        assert "Project-URL: Homepage, https://github.com/Dat071104/Meterproof" in metadata
        assert "Project-URL: Repository, https://github.com/Dat071104/Meterproof" in metadata
        assert (
            "Project-URL: Documentation, "
            "https://github.com/Dat071104/Meterproof/blob/main/docs/lite/QUICKSTART.md"
        ) in metadata
        assert "Project-URL: Issues, https://github.com/Dat071104/Meterproof/issues" in metadata
        assert (
            "Project-URL: Changelog, https://github.com/Dat071104/Meterproof/blob/main/CHANGELOG.md"
        ) in metadata
        assert "Classifier: Development Status :: 4 - Beta" in metadata
        assert "Classifier: Intended Audience :: Developers" in metadata
        assert "Classifier: Operating System :: OS Independent" in metadata
        assert "Classifier: Programming Language :: Python :: 3" in metadata
        assert "Classifier: Programming Language :: Python :: 3.13" in metadata
        assert "Classifier: Topic :: Software Development :: Quality Assurance" in metadata
        assert (
            "Keywords: llm,ai,billing,reconciliation,audit,finops,duckdb,verification" in metadata
        )
        assert "Description-Content-Type: text/markdown" in metadata
        assert "meterproof audit" in metadata
        assert "meterproof convert" in metadata
        assert "meterproof gate" in metadata
        assert "meterproof playground" in metadata
        assert "meterproof doctor" in metadata
        assert "LITE_LOCAL_EXPORT_ONLY" in metadata
        assert "core_streaming_replay_executed: false" in metadata
        assert "zero network" in metadata.lower()
        assert "zero default telemetry" in metadata.lower()
        assert "SQLite" in metadata
        assert "DuckDB" in metadata
        assert "Dat071104/Meterproof" in metadata
        assert "meterproof_lite-0.1.0.dist-info/licenses/LICENSE" in names
        entry_points = archive.read("meterproof_lite-0.1.0.dist-info/entry_points.txt").decode(
            "utf-8"
        )
        assert "meterproof = meterproof_lite.cli:main" in entry_points
        record = archive.read("meterproof_lite-0.1.0.dist-info/RECORD").decode("utf-8")
        assert "meterproof_lite/cli.py,sha256=" in record
        assert "meterproof_lite-0.1.0.dist-info/RECORD,," in record
    expected_modules = {
        f"meterproof_lite/{path.name}" for path in (ROOT / "products" / "lite").glob("*.py")
    }
    with zipfile.ZipFile(wheel) as archive:
        wheel_modules = {
            name
            for name in archive.namelist()
            if name.startswith("meterproof_lite/") and name.endswith(".py")
        }
    assert wheel_modules == expected_modules
    second_dir = tmp_path / "second"
    second_dir.mkdir()
    second_name: Any = backend.build_wheel(str(second_dir))
    assert (second_dir / second_name).read_bytes() == wheel.read_bytes()
