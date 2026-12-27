"""Offline unit and causal boundary controls for products/lite (L0.4)."""

from __future__ import annotations

from pathlib import Path

import pytest
from jsonschema import Draft202012Validator  # type: ignore[import-untyped]

from products.lite import GUARANTEE_TIER, LITE_PACKAGE_VERSION, LITE_REPORT_SCHEMA_ID
from products.lite.boundary import (
    ALLOWED_SHARED_PREFIXES,
    CORE_PACKAGES,
    FORBIDDEN_IMPORT_PREFIXES,
    check_lite_import_boundaries,
    load_lite_report_schema,
    scan_python_imports,
)

NEW_FORBIDDEN_PREFIXES = (
    "psycopg",
    "sqlalchemy",
    "alembic",
    "socket",
    "urllib",
    "http",
    "httpx",
    "requests",
    "aiohttp",
    "ssl",
    "ftplib",
    "smtplib",
    "importlib",
)

ROOT = Path(__file__).resolve().parents[2]


def _write(root: Path, relative: str, text: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_lite_package_constants_and_boundary_constants() -> None:
    assert LITE_PACKAGE_VERSION == "0.1.0"
    assert LITE_REPORT_SCHEMA_ID == "meterproof.lite_audit_report.v1"
    assert GUARANTEE_TIER == "LITE_LOCAL_EXPORT_ONLY"
    assert "contracts" in ALLOWED_SHARED_PREFIXES
    assert set(CORE_PACKAGES) == {"core", "services", "pipelines", "independent_oracle"}
    assert {
        "independent_oracle",
        "pipelines",
        "services",
        "core.comparator",
        "core.replay",
        "core.publication",
        "products.atlas",
    }.issubset(set(FORBIDDEN_IMPORT_PREFIXES))
    assert set(NEW_FORBIDDEN_PREFIXES).issubset(set(FORBIDDEN_IMPORT_PREFIXES))


def test_repository_lite_and_core_package_import_boundaries_are_clean() -> None:
    lite_modules = sorted((ROOT / "products" / "lite").rglob("*.py"))
    core_modules = [
        module for package in CORE_PACKAGES for module in (ROOT / package).rglob("*.py")
    ]
    assert lite_modules
    assert core_modules
    assert check_lite_import_boundaries(ROOT) == []


def test_load_lite_report_schema_is_valid_draft_2020_12() -> None:
    schema = load_lite_report_schema()
    Draft202012Validator.check_schema(schema)
    assert schema["$schema"].endswith("2020-12/schema")
    assert schema["properties"]["schema_version"]["const"] == LITE_REPORT_SCHEMA_ID
    assert schema["properties"]["guarantee_tier"]["const"] == GUARANTEE_TIER


def test_scan_python_imports_detects_import_forms(tmp_path: Path) -> None:
    source = _write(
        tmp_path,
        "synthetic.py",
        (
            "import json\n"
            "from independent_oracle import oracle\n"
            "import services.publication.cas as cas\n"
            "from pipelines import dbt\n"
            "\n"
            "def _local() -> None:\n"
            "    import products.atlas\n"
        ),
    )

    modules = scan_python_imports(source)

    assert "json" in modules
    assert "independent_oracle" in modules
    assert "services.publication.cas" in modules
    assert "pipelines" in modules
    assert "products.atlas" in modules


@pytest.mark.parametrize(
    ("source", "module"),
    [
        ("from independent_oracle import oracle\n", "independent_oracle"),
        ("import services.publication.cas\n", "services.publication.cas"),
        ("import pipelines.dbt\n", "pipelines.dbt"),
        ("from core.comparator import diff\n", "core.comparator"),
        ("from core.replay import replay\n", "core.replay"),
        ("from core.publication import publisher\n", "core.publication"),
        ("import products.atlas\n", "products.atlas"),
        ("import psycopg\n", "psycopg"),
        ("from sqlalchemy import create_engine\n", "sqlalchemy"),
        ("import alembic\n", "alembic"),
        ("import socket\n", "socket"),
        ("import urllib.parse\n", "urllib.parse"),
        ("import http.client\n", "http.client"),
        ("import httpx\n", "httpx"),
        ("import requests\n", "requests"),
        ("import aiohttp\n", "aiohttp"),
        ("import ssl\n", "ssl"),
        ("import ftplib\n", "ftplib"),
        ("import smtplib\n", "smtplib"),
        ("import importlib\n", "importlib"),
        ("from importlib import import_module\n", "importlib"),
    ],
)
def test_negative_control_lite_forbidden_imports_are_rejected(
    tmp_path: Path, source: str, module: str
) -> None:
    root = tmp_path / "repo"
    _write(root, "products/lite/synthetic.py", source)

    violations = check_lite_import_boundaries(root)

    assert violations
    assert any(
        violation["module"] == module
        and violation["rule"] == "LITE_FORBIDDEN_IMPORT"
        and violation["path"] == "products/lite/synthetic.py"
        and isinstance(violation["line"], int)
        for violation in violations
    )


@pytest.mark.parametrize(
    ("package", "source", "module"),
    [
        ("core", "import products.lite\n", "products.lite"),
        ("services", "from products.atlas import tools\n", "products.atlas"),
        ("pipelines", "import products.lite.boundary\n", "products.lite.boundary"),
        ("independent_oracle", "from products.lite import boundary\n", "products.lite"),
    ],
)
def test_negative_control_core_products_imports_are_rejected(
    tmp_path: Path, package: str, source: str, module: str
) -> None:
    root = tmp_path / "repo"
    _write(root, f"{package}/synthetic.py", source)

    violations = check_lite_import_boundaries(root)

    assert violations
    assert any(
        violation["module"] == module
        and violation["rule"] == "CORE_FORBIDDEN_PRODUCT_IMPORT"
        and violation["path"] == f"{package}/synthetic.py"
        for violation in violations
    )


def test_negative_control_lite_relative_import_escape_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    _write(
        root,
        "products/lite/synthetic.py",
        "from .. import core\nfrom ..core import evidence\n",
    )

    violations = check_lite_import_boundaries(root)

    assert violations
    assert any(
        violation["path"] == "products/lite/synthetic.py"
        and violation["rule"] == "LITE_RELATIVE_IMPORT_ESCAPE"
        and violation["module"] in {"..", "..core"}
        for violation in violations
    )


def test_positive_control_stdlib_and_self_imports_pass(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    _write(
        root,
        "products/lite/allowed.py",
        "import json\nfrom products.lite import boundary\nfrom . import boundary as local\nimport contracts.jsonschema\n",
    )
    _write(root, "core/allowed.py", "import json\nfrom core.evidence import coverage\n")

    assert check_lite_import_boundaries(root) == []
