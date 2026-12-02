"""Self-consistent frozen manifests must be rejected by the policy models."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine, text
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
        ("missing_policy_row", {}, "stg_price_policies"),
        ("sidecar_correction", {"sidecar_correction_policy": "unsupported"}, "stg_source_manifest"),
        ("row_correction", {"row_correction_policy": "unsupported"}, "stg_source_manifest"),
    ],
)
def test_dbt_rejects_unpinned_policy(variant: str, options: dict[str, Any], model: str) -> None:
    engine = create_engine(os.environ["METERPROOF_DATABASE_URL"])
    fixture: dict[str, Any] | None = None
    relaxed_policy_fk = False
    removed_policy = None
    try:
        with engine.begin() as connection:
            fixture = seed_dbt_cut_fixture(connection, **options)
        variables: Any = fixture["variables"]
        if variant == "missing_policy_row":
            manifest = variables["source_manifest"]
            with engine.begin() as connection:
                removed_policy = (
                    connection.execute(
                        text(
                            "SELECT * FROM meterproof.price_policies WHERE tenant_id=:tenant_id "
                            "AND price_policy_version=:version"
                        ),
                        {
                            "tenant_id": manifest["tenant_id"],
                            "version": manifest["price_policy_version"],
                        },
                    )
                    .mappings()
                    .one()
                )
                connection.exec_driver_sql(
                    "ALTER TABLE meterproof.source_manifests "
                    "DROP CONSTRAINT fk_source_manifest_policy"
                )
                connection.exec_driver_sql(
                    "ALTER TABLE meterproof.price_policies "
                    "DISABLE TRIGGER trg_price_policies_append_only"
                )
                connection.execute(
                    text(
                        "DELETE FROM meterproof.price_policies "
                        "WHERE tenant_id = :tenant_id AND price_policy_version = :version"
                    ),
                    {
                        "tenant_id": manifest["tenant_id"],
                        "version": manifest["price_policy_version"],
                    },
                )
                connection.exec_driver_sql(
                    "ALTER TABLE meterproof.price_policies "
                    "ENABLE TRIGGER trg_price_policies_append_only"
                )
            relaxed_policy_fk = True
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
        if relaxed_policy_fk and fixture is not None:
            assert removed_policy is not None
            variables = fixture["variables"]
            manifest = variables["source_manifest"]
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "INSERT INTO meterproof.price_policies "
                        "(tenant_id,price_policy_version,currency,unit_price_usd,rounding_mode,effective_from) "
                        "VALUES (:tenant_id,:price_policy_version,:currency,:unit_price_usd,:rounding_mode,:effective_from)"
                    ),
                    dict(removed_policy),
                )
                connection.exec_driver_sql(
                    "ALTER TABLE meterproof.source_manifests ADD CONSTRAINT fk_source_manifest_policy "
                    "FOREIGN KEY (tenant_id, price_policy_version) "
                    "REFERENCES meterproof.price_policies (tenant_id, price_policy_version)"
                )
        engine.dispose()
