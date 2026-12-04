"""Offline unit controls for P5.3 T01-T12 runnable selectors and dry collection."""

from __future__ import annotations

import json
from pathlib import Path

from tools.meterproof.p5_tmatrix import SELECTORS, dry_collect_selector

ROOT = Path(__file__).resolve().parents[2]


def test_all_twelve_tmatrix_selectors_are_registered_with_no_skip_contracts() -> None:
    expected_rows = [f"T{i:02d}" for i in range(1, 13)]
    assert sorted(SELECTORS) == expected_rows
    for row_id in expected_rows:
        sel = SELECTORS[row_id]
        assert sel.tier
        assert sel.command
        assert sel.expected_count >= 1
        assert sel.no_skip_condition
        assert sel.description


def test_dry_collect_all_tmatrix_selectors() -> None:
    for row_id in sorted(SELECTORS):
        res = dry_collect_selector(SELECTORS[row_id])
        assert res["ok"] is True
        assert res["collected_count"] == SELECTORS[row_id].expected_count


def test_mutation_catalog_targets_and_patches_exist() -> None:
    mutants = json.loads((ROOT / "tests/mutation/mutants.json").read_text(encoding="utf-8"))[
        "mutants"
    ]
    assert len([m for m in mutants if m["kind"] == "sql"]) == SELECTORS["T06"].expected_count
    assert len([m for m in mutants if m["kind"] == "java"]) == SELECTORS["T07"].expected_count
    assert (
        len([m for m in mutants if m["kind"] in {"comparator", "oracle"}])
        == SELECTORS["T11"].expected_count
    )
    for m in mutants:
        assert (ROOT / m["target"]).is_file()
        assert (ROOT / "tests/mutation" / (m["name"] + ".patch")).is_file()
