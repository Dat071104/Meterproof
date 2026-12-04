"""Amendment 1: new P5 Core code cannot depend on runner or oracle code."""

import ast
from pathlib import Path


def _violations(source: str) -> list[str]:
    names = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom):
            names.append(node.module or "")
        elif isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
    return [n for n in names if n.split(".")[0] in {"tools", "independent_oracle"}]


def test_p5_core_import_boundary():
    paths = list(Path("core/comparator").glob("*.py"))
    paths.append(Path("core/publication/verification.py"))
    for path in paths:
        assert not _violations(path.read_text(encoding="utf-8")), path
    assert _violations("import tools.meterproof.p4_handshake")
    assert _violations("from independent_oracle import reference")
