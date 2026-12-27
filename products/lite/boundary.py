"""Typed import-boundary constants and AST verifier for products/lite (L0.4)."""

from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Any, TypedDict, cast

ALLOWED_SHARED_PREFIXES: tuple[str, ...] = ("contracts", "contracts.jsonschema")
FORBIDDEN_IMPORT_PREFIXES: tuple[str, ...] = (
    "independent_oracle",
    "pipelines",
    "services",
    "core.comparator",
    "core.replay",
    "core.publication",
    "products.atlas",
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
CORE_PACKAGES: tuple[str, ...] = ("core", "services", "pipelines", "independent_oracle")

_PRODUCT_IMPORT_PREFIXES: tuple[str, ...] = ("products.lite", "products.atlas")
_SCHEMA_RELPATH = Path("contracts") / "jsonschema" / "lite_audit_report.v1.schema.json"


class BoundaryViolation(TypedDict):
    path: str
    line: int
    module: str
    rule: str
    message: str


def load_lite_report_schema() -> dict[str, Any]:
    """Load the shared Lite audit report schema from the package or repository."""
    packaged = Path(__file__).with_name("lite_audit_report.v1.schema.json")
    schema_path = (
        packaged if packaged.is_file() else Path(__file__).resolve().parents[2] / _SCHEMA_RELPATH
    )
    loaded = json.loads(schema_path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        raise TypeError(f"Lite report schema must be a JSON object: {_SCHEMA_RELPATH.as_posix()}")
    return cast(dict[str, Any], loaded)


def _iter_imports(path: Path) -> list[tuple[int, str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level:
                prefix = "." * node.level
                module = f"{prefix}{module}" if module else prefix
            if module:
                found.append((node.lineno, module))
    return sorted(found, key=lambda item: item[0])


def scan_python_imports(path: Path | str) -> list[str]:
    """Return imported module names from one Python file using AST inspection."""
    return [module for _, module in _iter_imports(Path(path))]


def _iter_relative_escapes(path: Path, lite_dir: Path) -> list[tuple[int, str]]:
    """Return relative imports that resolve above the products/lite package root."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    try:
        depth = len(path.parent.relative_to(lite_dir).parts)
    except ValueError:
        depth = 0
    allowed_level = depth + 1
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level > allowed_level:
            module = "." * node.level + (node.module or "")
            found.append((node.lineno, module))
    return sorted(found, key=lambda item: item[0])


def _matched_prefix(module: str, prefixes: tuple[str, ...]) -> str | None:
    for prefix in prefixes:
        if module == prefix or module.startswith(prefix + "."):
            return prefix
    return None


def _relative_path(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def _append_violation(
    violations: list[BoundaryViolation],
    *,
    path: Path,
    root: Path,
    line: int,
    module: str,
    rule: str,
    matched_prefix: str,
) -> None:
    relative = _relative_path(path, root)
    violations.append(
        BoundaryViolation(
            path=relative,
            line=line,
            module=module,
            rule=rule,
            message=(
                f"{relative}:{line}: import of {module!r} matches forbidden "
                f"prefix {matched_prefix!r} ({rule})"
            ),
        )
    )


def check_lite_import_boundaries(repo_root: Path | str) -> list[BoundaryViolation]:
    """Return structured import-boundary violations for a repository root."""
    root = Path(repo_root)
    violations: list[BoundaryViolation] = []

    lite_dir = root / "products" / "lite"
    if lite_dir.is_dir():
        for path in sorted(lite_dir.rglob("*.py")):
            for line, module in _iter_relative_escapes(path, lite_dir):
                _append_violation(
                    violations,
                    path=path,
                    root=root,
                    line=line,
                    module=module,
                    rule="LITE_RELATIVE_IMPORT_ESCAPE",
                    matched_prefix="products/lite",
                )
            for line, module in _iter_imports(path):
                matched = _matched_prefix(module, FORBIDDEN_IMPORT_PREFIXES)
                if matched is not None:
                    _append_violation(
                        violations,
                        path=path,
                        root=root,
                        line=line,
                        module=module,
                        rule="LITE_FORBIDDEN_IMPORT",
                        matched_prefix=matched,
                    )

    for package in CORE_PACKAGES:
        package_dir = root / package
        if not package_dir.is_dir():
            continue
        for path in sorted(package_dir.rglob("*.py")):
            for line, module in _iter_imports(path):
                matched = _matched_prefix(module, _PRODUCT_IMPORT_PREFIXES)
                if matched is not None:
                    _append_violation(
                        violations,
                        path=path,
                        root=root,
                        line=line,
                        module=module,
                        rule="CORE_FORBIDDEN_PRODUCT_IMPORT",
                        matched_prefix=matched,
                    )

    return violations
