"""E5: vertical-slice manifests identify the exact committed SQL code under test."""

from pathlib import Path


def test_vertical_slice_computes_sha_from_clean_committed_code() -> None:
    root = Path(__file__).resolve().parents[2]
    source = (root / "tests/e2e/test_p2_vertical_slice.py").read_text(encoding="utf-8")
    assert "SQL_CODE_SHA =" not in source
    assert '"rev-parse"' in source and '"HEAD"' in source
    assert '"--porcelain"' in source and '"--untracked-files=no"' in source
    assert '"pipelines/dbt"' in source and '"tools/meterproof"' in source
    assert "sql_git_sha = _current_sql_git_sha()" in source
