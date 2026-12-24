"""Restore ACL parity ignores catalog array order but detects privilege changes."""

from __future__ import annotations

from typing import Any

import pytest

from tools.meterproof import p6_backup_restore as restore

_READ = "reader:SELECT:false:owner"
_WRITE = "writer:INSERT:true:owner"


class CatalogRows:
    def __init__(self, row: tuple[Any, ...]) -> None:
        self.row = row

    def execute(self, *_args: Any) -> CatalogRows:
        return self

    def fetchall(self) -> list[tuple[Any, ...]]:
        return [self.row]


@pytest.mark.parametrize(
    ("helper", "prefix"),
    [
        (restore._snapshot_schemas, ("meterproof", "owner")),
        (restore._snapshot_relations, ("meterproof", "receipts", "r", "owner", True, False, [])),
        (restore._snapshot_functions, ("meterproof", "fn", "owner", "", "definition")),
        (restore._snapshot_column_acls, ("meterproof", "receipts", "id")),
        (restore._snapshot_types, ("meterproof", "kind", "owner")),
        (restore._snapshot_default_acls, ("GLOBAL", "owner", "r")),
    ],
    ids=["schema", "relation", "function", "column", "type", "default"],
)
@pytest.mark.parametrize("changed", [False, True], ids=["permuted", "changed-privilege"])
def test_acl_catalog_order_and_privilege_controls(
    helper: Any, prefix: tuple[Any, ...], changed: bool
) -> None:
    baseline = helper(CatalogRows((*prefix, [_READ, _WRITE])))
    other = "writer:UPDATE:true:owner" if changed else _WRITE
    permuted = helper(CatalogRows((*prefix, [other, _READ])))
    if changed:
        assert baseline != permuted
    else:
        assert baseline == permuted
