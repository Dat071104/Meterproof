"""Typed import-boundary constants and AST verifier for products/atlas (A0.1)."""

from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Any, TypedDict, cast

ALLOWED_ATLAS_TOOLS: tuple[str, ...] = (
    "get_published_report",
    "get_metric",
    "get_evidence",
    "get_incident",
)
ALLOWED_SHARED_PREFIXES: tuple[str, ...] = ("contracts", "contracts.jsonschema")
FORBIDDEN_ATLAS_IMPORT_PREFIXES: tuple[str, ...] = (
    "core",
    "pipelines",
    "independent_oracle",
    "services",
    "infra",
    "psycopg",
    "sqlalchemy",
    "alembic",
    "products.lite",
    "builtins",
    "runpy",
    "pkgutil",
    "zipimport",
)
_DYNAMIC_IMPORT_ATTRS = frozenset({"__import__", "import_module"})
CORE_PACKAGES: tuple[str, ...] = ("core", "services", "pipelines", "independent_oracle")
NON_INTERFERENCE_PACKAGES: tuple[str, ...] = (*CORE_PACKAGES, "infra")

_PRODUCT_IMPORT_PREFIXES: tuple[str, ...] = ("products.atlas",)
_SCHEMA_RELPATH = Path("contracts") / "jsonschema" / "atlas_answer.v1.schema.json"


class BoundaryViolation(TypedDict):
    path: str
    line: int
    module: str
    rule: str
    message: str


def load_atlas_answer_schema() -> dict[str, Any]:
    """Load the shared Atlas grounded answer schema from the repository."""
    repo_root = Path(__file__).resolve().parents[2]
    schema_path = repo_root / _SCHEMA_RELPATH
    loaded = json.loads(schema_path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        raise TypeError(f"Atlas answer schema must be a JSON object: {_SCHEMA_RELPATH.as_posix()}")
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
            for alias in node.names:
                if alias.name != "*":
                    if module.strip(".") == "":
                        child = f"{module}{alias.name}"
                    elif module:
                        child = f"{module}.{alias.name}"
                    else:
                        child = alias.name
                    found.append((node.lineno, child))
    return sorted(found, key=lambda item: item[0])


def scan_python_imports(path: Path | str) -> list[str]:
    """Return imported module names from one Python file using AST inspection."""
    return [module for _, module in _iter_imports(Path(path))]


def _iter_relative_escapes(path: Path, atlas_dir: Path) -> list[tuple[int, str]]:
    """Return relative imports that resolve above the products/atlas package root."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    try:
        depth = len(path.parent.relative_to(atlas_dir).parts)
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


def _literal_str_arg(node: ast.Call) -> str | None:
    if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
        return node.args[0].value
    return None


def _dynamic_call_label(name: str, node: ast.Call) -> str:
    literal = _literal_str_arg(node)
    if literal is None:
        return name
    return f"{name}({literal!r})"


def _import_module_aliases(tree: ast.AST) -> set[str]:
    aliases: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module == "importlib":
            for alias in node.names:
                if alias.name == "import_module":
                    aliases.add(alias.asname or alias.name)
    return aliases


def _is_getattr_dynamic_import(node: ast.Call) -> bool:
    func = node.func
    is_getattr = (isinstance(func, ast.Name) and func.id == "getattr") or (
        isinstance(func, ast.Attribute) and func.attr == "getattr"
    )
    if not is_getattr or len(node.args) < 2:
        return False
    attribute = node.args[1]
    return (
        isinstance(attribute, ast.Constant)
        and isinstance(attribute.value, str)
        and attribute.value in _DYNAMIC_IMPORT_ATTRS
    )


def _iter_dynamic_import_primitives(path: Path) -> list[tuple[int, str]]:
    """Return dynamic-import primitives inside products/atlas as (line, label)."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    import_module_aliases = _import_module_aliases(tree)
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "importlib" or alias.name.startswith("importlib."):
                    found.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level == 0 and (module == "importlib" or module.startswith("importlib.")):
                found.append((node.lineno, module))
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and (
                func.id in {"__import__", "exec", "eval", "import_module"}
                or func.id in import_module_aliases
            ):
                found.append((node.lineno, _dynamic_call_label(func.id, node)))
            elif isinstance(func, ast.Attribute) and func.attr in {
                "import_module",
                "__import__",
            }:
                found.append((node.lineno, _dynamic_call_label(func.attr, node)))
            elif _is_getattr_dynamic_import(node):
                attribute = node.args[1]
                literal = attribute.value if isinstance(attribute, ast.Constant) else "?"
                found.append((node.lineno, f"getattr({literal!r})"))
    return sorted(found, key=lambda item: item[0])


def _iter_core_dynamic_product_imports(path: Path) -> list[tuple[int, str]]:
    """Return literal dynamic imports of products.atlas inside Core/infra packages."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    dynamic_names = {"import_module", "__import__", "exec", "eval"}
    dynamic_names |= _import_module_aliases(tree)
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name):
            name = func.id
        elif isinstance(func, ast.Attribute):
            name = func.attr
        else:
            continue
        if name not in dynamic_names:
            continue
        literal = _literal_str_arg(node)
        if literal is None:
            continue
        if "products.atlas" in literal:
            found.append((node.lineno, _dynamic_call_label(name, node)))
    return sorted(found, key=lambda item: item[0])


def _append_dynamic_violation(
    violations: list[BoundaryViolation],
    *,
    path: Path,
    root: Path,
    line: int,
    module: str,
) -> None:
    relative = _relative_path(path, root)
    rule = "ATLAS_DYNAMIC_IMPORT"
    violations.append(
        BoundaryViolation(
            path=relative,
            line=line,
            module=module,
            rule=rule,
            message=(
                f"{relative}:{line}: dynamic import primitive {module!r} is forbidden ({rule})"
            ),
        )
    )


def check_atlas_import_boundaries(repo_root: Path | str) -> list[BoundaryViolation]:
    """Return structured import-boundary violations for a repository root."""
    root = Path(repo_root)
    violations: list[BoundaryViolation] = []

    atlas_dir = root / "products" / "atlas"
    if atlas_dir.is_dir():
        for path in sorted(atlas_dir.rglob("*.py")):
            for line, module in _iter_relative_escapes(path, atlas_dir):
                _append_violation(
                    violations,
                    path=path,
                    root=root,
                    line=line,
                    module=module,
                    rule="ATLAS_RELATIVE_IMPORT_ESCAPE",
                    matched_prefix="products/atlas",
                )
            for line, module in _iter_imports(path):
                matched = _matched_prefix(module, FORBIDDEN_ATLAS_IMPORT_PREFIXES)
                if matched is not None:
                    _append_violation(
                        violations,
                        path=path,
                        root=root,
                        line=line,
                        module=module,
                        rule="ATLAS_FORBIDDEN_IMPORT",
                        matched_prefix=matched,
                    )
            for line, module in _iter_dynamic_import_primitives(path):
                _append_dynamic_violation(
                    violations,
                    path=path,
                    root=root,
                    line=line,
                    module=module,
                )

    for package in NON_INTERFERENCE_PACKAGES:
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
            for line, module in _iter_core_dynamic_product_imports(path):
                _append_dynamic_violation(
                    violations,
                    path=path,
                    root=root,
                    line=line,
                    module=module,
                )

    return violations
