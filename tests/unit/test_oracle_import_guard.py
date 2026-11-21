from __future__ import annotations

import ast
from pathlib import Path

ORACLE_DIR = Path(__file__).resolve().parents[2] / "independent_oracle"
FORBIDDEN_ROOTS = {"services", "pipelines", "core", "tools"}


def _forbidden_imports(paths: list[Path]) -> list[str]:
    violations: list[str] = []
    for path in paths:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules = [node.module]
            else:
                continue
            for module in modules:
                if module.split(".", maxsplit=1)[0] in FORBIDDEN_ROOTS:
                    violations.append(f"{path.name}:{node.lineno}: {module}")
    return violations


def test_oracle_imports_no_project_services_or_pipeline_code(tmp_path: Path) -> None:
    oracle_modules = sorted(ORACLE_DIR.rglob("*.py"))
    assert oracle_modules
    assert _forbidden_imports(oracle_modules) == []

    negative_control = tmp_path / "forbidden_import.py"
    negative_control.write_text("import pipelines.stub\n", encoding="utf-8")
    assert _forbidden_imports([negative_control])
