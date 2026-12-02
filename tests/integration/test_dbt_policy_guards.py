"""Self-consistent frozen manifests must be rejected by the policy models."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine
from test_dbt_seed_fixture import seed_dbt_cut_fixture

from tools.meterproof.freeze_manifest import verify_manifest_sha256

pytestmark = pytest.mark.skipif(
    os.environ.get("METERPROOF_DB_SMOKE") != "1", reason="requires the local db profile"
)


@pytest.mark.parametrize(
    ("variant", "options", "model"),
    [
        ("price", {"frozen_unit_price": "0.06"}, "stg_price_policies"),
        ("effective", {"frozen_effective_from": "2026-11-02T00:00:00Z"}, "stg_price_policies"),
        ("missing_price", {"omit_price_policy": True}, "stg_price_policies"),
        ("sidecar_correction", {"sidecar_correction_policy": "unsupported"}, "stg_source_manifest"),
        ("row_correction", {"row_correction_policy": "unsupported"}, "stg_source_manifest"),
    ],
)
def test_dbt_rejects_unpinned_policy(variant: str, options: dict[str, Any], model: str) -> None:
    engine = create_engine(os.environ["METERPROOF_DATABASE_URL"])
    try:
        with engine.begin() as connection:
            fixture = seed_dbt_cut_fixture(connection, **options)
        variables: Any = fixture["variables"]
        verify_manifest_sha256(variables["source_manifest"])
        root = Path(__file__).resolve().parents[2]
        result = subprocess.run(
            [
                "uv",
                "run",
                "--locked",
                "--offline",
                "--group",
                "dbt",
                "dbt",
                "build",
                "--project-dir",
                str(root / "pipelines/dbt"),
                "--profiles-dir",
                str(root / "pipelines/dbt"),
                "--vars",
                json.dumps(variables),
                "--threads",
                "1",
                "--no-partial-parse",
            ],
            cwd=root,
            env=os.environ.copy(),
            text=True,
            capture_output=True,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        output = result.stdout + "\n" + result.stderr
        log = Path(os.environ["DBT_LOG_PATH"]) / f"guard_{variant}.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(output, encoding="utf-8")
        assert result.returncode != 0, f"{variant}: dbt accepted an unpinned policy; see {log}"
        assert f"Database Error in model {model}" in output, output
        assert "division by zero" in output, output
    finally:
        engine.dispose()
