"""Offline unit, boundary, and GET-only API controls for products/atlas (A0.1/A0.4)."""

from __future__ import annotations

import asyncio
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from jsonschema import Draft202012Validator  # type: ignore[import-untyped]

from products.atlas.boundary import (
    ALLOWED_ATLAS_TOOLS,
    ALLOWED_SHARED_PREFIXES,
    CORE_PACKAGES,
    FORBIDDEN_ATLAS_IMPORT_PREFIXES,
    check_atlas_import_boundaries,
    load_atlas_answer_schema,
    scan_python_imports,
)
from services.verification_api.app import create_app

ROOT = Path(__file__).resolve().parents[2]


def _write(root: Path, relative: str, text: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _asgi_request(app: FastAPI, method: str, path: str) -> httpx.Response:
    async def _send() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://verify.test"
        ) as cli:
            return await cli.request(method, path)

    return asyncio.run(_send())


def test_atlas_allowed_tool_allowlist_is_exact_read_only_set() -> None:
    assert ALLOWED_ATLAS_TOOLS == (
        "get_published_report",
        "get_metric",
        "get_evidence",
        "get_incident",
    )
    assert "contracts" in ALLOWED_SHARED_PREFIXES
    assert set(CORE_PACKAGES) == {"core", "services", "pipelines", "independent_oracle"}
    assert {
        "core",
        "pipelines",
        "independent_oracle",
        "services",
        "infra",
        "psycopg",
        "sqlalchemy",
        "alembic",
        "products.lite",
    }.issubset(set(FORBIDDEN_ATLAS_IMPORT_PREFIXES))
    for forbidden_tool in (
        "set_verdict",
        "publish_report",
        "rollback_report",
        "update_policy",
        "set_pointer",
        "write_sql",
        "shell",
        "http_fetch_arbitrary",
        "file_write",
    ):
        assert forbidden_tool not in ALLOWED_ATLAS_TOOLS


def test_repository_atlas_and_core_package_import_boundaries_are_clean() -> None:
    atlas_modules = sorted((ROOT / "products" / "atlas").rglob("*.py"))
    core_modules = [
        module for package in CORE_PACKAGES for module in (ROOT / package).rglob("*.py")
    ]
    assert atlas_modules
    assert core_modules
    assert check_atlas_import_boundaries(ROOT) == []


def test_load_atlas_answer_schema_is_valid_draft_2020_12() -> None:
    schema = load_atlas_answer_schema()
    Draft202012Validator.check_schema(schema)
    assert schema["$schema"].endswith("2020-12/schema")
    assert (
        schema["$id"] == "https://meterproof.local/contracts/jsonschema/atlas_answer.v1.schema.json"
    )
    assert schema["properties"]["schema_version"]["const"] == "atlas_answer.v1"


def test_scan_python_imports_detects_import_forms(tmp_path: Path) -> None:
    source = _write(
        tmp_path,
        "synthetic.py",
        (
            "import json\n"
            "from core.publication import publisher\n"
            "import services.verification_api.storage as storage\n"
            "from sqlalchemy import text\n"
            "\n"
            "def _local() -> None:\n"
            "    import psycopg\n"
        ),
    )

    modules = scan_python_imports(source)

    assert "json" in modules
    assert "core.publication" in modules
    assert "services.verification_api.storage" in modules
    assert "sqlalchemy" in modules
    assert "psycopg" in modules


@pytest.mark.parametrize(
    ("source", "module"),
    [
        ("import core.publication.publisher\n", "core.publication.publisher"),
        ("from pipelines.dbt import model\n", "pipelines.dbt"),
        ("from independent_oracle import oracle\n", "independent_oracle"),
        ("import services.verification_api.app\n", "services.verification_api.app"),
        ("import infra.db.versions\n", "infra.db.versions"),
        ("import psycopg\n", "psycopg"),
        ("from sqlalchemy import create_engine\n", "sqlalchemy"),
        ("from alembic import context\n", "alembic"),
        ("import products.lite\n", "products.lite"),
    ],
)
def test_negative_control_atlas_forbidden_imports_are_rejected(
    tmp_path: Path, source: str, module: str
) -> None:
    root = tmp_path / "repo"
    _write(root, "products/atlas/synthetic.py", source)

    violations = check_atlas_import_boundaries(root)

    assert violations
    assert any(
        violation["module"] == module
        and violation["rule"] == "ATLAS_FORBIDDEN_IMPORT"
        and violation["path"] == "products/atlas/synthetic.py"
        and isinstance(violation["line"], int)
        for violation in violations
    )


def test_negative_control_atlas_relative_import_escape_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    _write(
        root,
        "products/atlas/synthetic.py",
        "from .. import core\nfrom ..services import verification_api\n",
    )

    violations = check_atlas_import_boundaries(root)

    assert violations
    assert any(
        violation["path"] == "products/atlas/synthetic.py"
        and violation["rule"] == "ATLAS_RELATIVE_IMPORT_ESCAPE"
        and violation["module"] in {"..", "..services"}
        for violation in violations
    )


@pytest.mark.parametrize(
    ("package", "source", "module"),
    [
        ("core", "import products.atlas\n", "products.atlas"),
        ("services", "from products.atlas import tools\n", "products.atlas"),
        ("pipelines", "import products.atlas.boundary\n", "products.atlas.boundary"),
        ("independent_oracle", "from products.atlas import boundary\n", "products.atlas"),
    ],
)
def test_negative_control_core_importing_products_atlas_is_rejected(
    tmp_path: Path, package: str, source: str, module: str
) -> None:
    root = tmp_path / "repo"
    _write(root, f"{package}/synthetic.py", source)

    violations = check_atlas_import_boundaries(root)

    assert violations
    assert any(
        violation["module"] == module
        and violation["rule"] == "CORE_FORBIDDEN_PRODUCT_IMPORT"
        and violation["path"] == f"{package}/synthetic.py"
        for violation in violations
    )


def test_positive_control_allowed_stdlib_contracts_and_self_imports_pass(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    _write(
        root,
        "products/atlas/allowed.py",
        (
            "import json\n"
            "import contracts.jsonschema\n"
            "from contracts import jsonschema as shared\n"
            "from products.atlas import boundary\n"
            "from . import boundary as local\n"
        ),
    )
    _write(root, "core/allowed.py", "import json\nfrom core.evidence import coverage\n")

    assert check_atlas_import_boundaries(root) == []


def test_verification_api_v1_routes_are_get_only_and_reject_non_get() -> None:
    app = create_app()
    openapi = app.openapi()
    v1_paths = sorted(path for path in openapi["paths"] if path.startswith("/v1/"))
    assert v1_paths
    for path in v1_paths:
        assert set(openapi["paths"][path]) == {"get"}, path
    assert all(set(methods).issubset({"get"}) for methods in openapi["paths"].values())

    docs_paths = {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}
    write_route_markers = {"post", "put", "patch", "delete"}
    route_paths: set[str] = set()
    for route in app.routes:
        path = getattr(route, "path", None)
        methods = {str(method).upper() for method in (getattr(route, "methods", None) or set())}
        assert not (write_route_markers & {method.lower() for method in methods}), (path, methods)
        if isinstance(path, str):
            route_paths.add(path)
        if isinstance(path, str) and path not in docs_paths:
            assert methods == {"GET"}, (path, methods)
    # Direct app.routes inspection includes include_in_schema=False routes like "/".
    assert "/" in route_paths
    assert "/" not in openapi["paths"]

    probe_paths: list[str] = []
    for path in sorted(route_paths):
        if path in docs_paths:
            continue
        concrete = path
        for param in ("{report_version_id}", "{incident_id}"):
            concrete = concrete.replace(param, "synthetic-id")
        if concrete not in probe_paths:
            probe_paths.append(concrete)
    assert "/" in probe_paths
    for concrete in probe_paths:
        for method in (
            "POST",
            "PUT",
            "PATCH",
            "DELETE",
            "OPTIONS",
            "HEAD",
            "TRACE",
        ):
            resp = _asgi_request(app, method, concrete)
            assert resp.status_code == 405, (method, concrete, resp.status_code)
            assert resp.headers.get("allow") == "GET"
            if method != "HEAD":
                assert resp.json() == {"detail": {"code": "method_not_allowed"}}
    for path_item in openapi["paths"].values():
        assert not (write_route_markers & set(path_item))


def test_negative_control_from_import_aliases_are_rejected(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    cases = [
        (
            "from products import lite\n",
            "products/atlas/synthetic.py",
            "products.lite",
            "ATLAS_FORBIDDEN_IMPORT",
        ),
        (
            "from products import lite as l\n",
            "products/atlas/synthetic.py",
            "products.lite",
            "ATLAS_FORBIDDEN_IMPORT",
        ),
        (
            "from products import atlas\n",
            "core/synthetic.py",
            "products.atlas",
            "CORE_FORBIDDEN_PRODUCT_IMPORT",
        ),
        (
            "import products.atlas\n",
            "infra/synthetic.py",
            "products.atlas",
            "CORE_FORBIDDEN_PRODUCT_IMPORT",
        ),
    ]
    for source, relative, module, rule in cases:
        _write(root, relative, source)
    violations = check_atlas_import_boundaries(root)
    for _, relative, module, rule in cases:
        assert any(
            violation["path"] == relative
            and violation["module"] == module
            and violation["rule"] == rule
            and isinstance(violation["line"], int)
            for violation in violations
        ), (relative, module, rule, violations)


def test_scan_python_imports_emits_from_import_alias_modules(tmp_path: Path) -> None:
    source = _write(
        tmp_path,
        "synthetic.py",
        "from products import lite as l\nfrom products.atlas import boundary\n",
    )
    modules = scan_python_imports(source)
    assert "products" in modules
    assert "products.lite" in modules
    assert "products.atlas" in modules
    assert "products.atlas.boundary" in modules


@pytest.mark.parametrize(
    "source",
    [
        "import importlib\nimportlib.import_module('core.publication')\n",
        "import importlib.util\n",
        "__import__('psycopg')\n",
        "exec('import services.verification_api')\n",
        "eval('import products.lite')\n",
    ],
)
def test_negative_control_atlas_dynamic_import_primitives_are_rejected(
    tmp_path: Path, source: str
) -> None:
    root = tmp_path / "repo"
    _write(root, "products/atlas/synthetic.py", source)
    violations = check_atlas_import_boundaries(root)
    assert any(
        violation["path"] == "products/atlas/synthetic.py"
        and violation["rule"] == "ATLAS_DYNAMIC_IMPORT"
        and isinstance(violation["line"], int)
        and violation["module"]
        for violation in violations
    ), violations


@pytest.mark.parametrize(
    ("package", "source"),
    [
        (
            "core",
            "import importlib\nimportlib.import_module('products.atlas')\n",
        ),
        (
            "infra",
            "from importlib import import_module\nimport_module('products.atlas.tools')\n",
        ),
    ],
)
def test_negative_control_core_infra_dynamic_products_atlas_import_is_rejected(
    tmp_path: Path, package: str, source: str
) -> None:
    root = tmp_path / "repo"
    _write(root, f"{package}/synthetic.py", source)
    violations = check_atlas_import_boundaries(root)
    assert any(
        violation["path"] == f"{package}/synthetic.py"
        and violation["rule"] == "ATLAS_DYNAMIC_IMPORT"
        and "products.atlas" in violation["module"]
        for violation in violations
    ), violations


def test_positive_control_core_importlib_non_atlas_target_passes(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    _write(
        root,
        "core/synthetic.py",
        "import importlib\nimportlib.import_module('json')\n",
    )
    assert check_atlas_import_boundaries(root) == []


def test_non_interference_static_core_services_pipelines_infra_have_no_atlas_reference() -> None:
    extensions = {".py", ".sql", ".yml", ".yaml", ".toml", ".java", ".json"}
    banned_tokens = ("products.atlas", "atlas_answer")
    scanned = 0
    for package in (
        "core",
        "services",
        "pipelines",
        "independent_oracle",
        "infra",
    ):
        package_dir = ROOT / package
        if not package_dir.is_dir():
            continue
        for path in sorted(package_dir.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in extensions:
                continue
            text = path.read_text(encoding="utf-8")
            scanned += 1
            matched = [token for token in banned_tokens if token in text]
            assert not matched, (
                f"{path.relative_to(ROOT).as_posix()} references {matched}; "
                "Atlas and atlas_answer must remain non-interfering"
            )
    assert scanned > 0


def test_boundary_constants_block_builtins_runpy_pkgutil_zipimport() -> None:
    for prefix in ("builtins", "runpy", "pkgutil", "zipimport"):
        assert prefix in FORBIDDEN_ATLAS_IMPORT_PREFIXES


@pytest.mark.parametrize(
    "source",
    [
        "import builtins\n",
        "from builtins import __import__ as imp\n",
        "import runpy\n",
        "from runpy import run_module\n",
        "import pkgutil\n",
        "import zipimport\n",
    ],
)
def test_r3_forbidden_import_modules_are_rejected_in_atlas(tmp_path: Path, source: str) -> None:
    root = tmp_path / "repo"
    _write(root, "products/atlas/synthetic.py", source)
    violations = check_atlas_import_boundaries(root)
    assert any(
        violation["path"] == "products/atlas/synthetic.py"
        and violation["rule"] == "ATLAS_FORBIDDEN_IMPORT"
        and violation["module"].split(".")[0] in {"builtins", "runpy", "pkgutil", "zipimport"}
        for violation in violations
    ), violations


@pytest.mark.parametrize(
    "source",
    [
        "import builtins\nbuiltins.__import__('core')\n",
        "holder = object()\ngetattr(holder, '__import__')('core')\n",
        "holder = object()\ngetattr(holder, 'import_module')('core')\n",
        "import builtins as b\ngetattr(b, '__import__')('psycopg')\n",
    ],
)
def test_r3_getattr_dynamic_import_primitives_rejected_in_atlas(
    tmp_path: Path, source: str
) -> None:
    root = tmp_path / "repo"
    _write(root, "products/atlas/synthetic.py", source)
    violations = check_atlas_import_boundaries(root)
    assert any(
        violation["path"] == "products/atlas/synthetic.py"
        and violation["rule"] == "ATLAS_DYNAMIC_IMPORT"
        for violation in violations
    ), violations


@pytest.mark.parametrize(
    ("package", "source"),
    [
        ("core", "from importlib import import_module as im\nim('products.atlas')\n"),
        (
            "services",
            "from importlib import import_module as load_mod\nload_mod('products.atlas.tools')\n",
        ),
        ("infra", "from importlib import import_module as aliased\n\naliased('products.atlas')\n"),
    ],
)
def test_r3_aliased_import_module_in_non_interference_packages_is_rejected(
    tmp_path: Path, package: str, source: str
) -> None:
    root = tmp_path / "repo"
    _write(root, f"{package}/synthetic.py", source)
    violations = check_atlas_import_boundaries(root)
    assert any(
        violation["path"] == f"{package}/synthetic.py"
        and violation["rule"] == "ATLAS_DYNAMIC_IMPORT"
        and "products.atlas" in violation["module"]
        for violation in violations
    ), violations


@pytest.mark.parametrize("package", ["core", "services", "infra"])
def test_r3_aliased_import_module_non_atlas_target_passes(tmp_path: Path, package: str) -> None:
    root = tmp_path / "repo"
    _write(
        root,
        f"{package}/synthetic.py",
        "from importlib import import_module as im\nim('json')\n",
    )
    assert check_atlas_import_boundaries(root) == []


def test_r4_scan_python_imports_relative_from_import_emits_single_dot(tmp_path: Path) -> None:
    source = _write(
        tmp_path,
        "synthetic.py",
        "from . import boundary\nfrom .sub import thing\nfrom .. import parent\n",
    )
    modules = scan_python_imports(source)
    assert ".boundary" in modules, modules
    assert ".sub" in modules, modules
    assert "..parent" in modules, modules
    assert "..boundary" not in modules, modules
