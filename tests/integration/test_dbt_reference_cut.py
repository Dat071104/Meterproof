from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from test_dbt_seed_fixture import seed_dbt_cut_fixture


@pytest.mark.skipif(
    os.environ.get("METERPROOF_DB_SMOKE") != "1",
    reason="requires the local db profile",
)
def test_dbt_candidate_applies_as_known_at_to_every_source_kind() -> None:
    database_url = os.environ.get("METERPROOF_DATABASE_URL")
    if not database_url:
        pytest.skip("METERPROOF_DATABASE_URL must point at the local db profile")

    db_url = make_url(database_url)
    assert db_url.host in {"127.0.0.1", "localhost"}, "dbt test must use a loopback database"
    assert db_url.port in {54329, 54339, 55432}, "dbt test must use an approved local database port"
    for variable in (
        "METERPROOF_POSTGRES_PASSWORD",
        "DBT_TARGET_PATH",
        "DBT_LOG_PATH",
        "UV_PROJECT_ENVIRONMENT",
    ):
        assert os.environ.get(variable), f"{variable} must be set for the local dbt run"

    repository_root = Path(__file__).resolve().parents[2]
    for variable in ("DBT_TARGET_PATH", "DBT_LOG_PATH", "UV_PROJECT_ENVIRONMENT"):
        configured_path = Path(os.environ[variable]).resolve()
        assert (
            configured_path != repository_root and repository_root not in configured_path.parents
        ), f"{variable} must stay outside the repository"

    engine = create_engine(database_url)
    try:
        with engine.begin() as connection:
            fixture = seed_dbt_cut_fixture(connection)

        variables = json.dumps(fixture["variables"], sort_keys=True, separators=(",", ":"))
        command = [
            "uv",
            "run",
            "--locked",
            "--offline",
            "--group",
            "dbt",
            "dbt",
            "build",
            "--project-dir",
            str(repository_root / "pipelines" / "dbt"),
            "--profiles-dir",
            str(repository_root / "pipelines" / "dbt"),
            "--log-path",
            os.environ["DBT_LOG_PATH"],
            "--vars",
            variables,
            "--threads",
            "1",
            "--no-partial-parse",
        ]
        result = subprocess.run(
            command,
            check=False,
            cwd=repository_root,
            env=os.environ.copy(),
            text=True,
            capture_output=True,
        )
        if result.returncode != 0:
            output_tail = (result.stdout + "\n" + result.stderr).splitlines()[-80:]
            raise AssertionError(
                f"dbt build failed (exit {result.returncode})\n" + "\n".join(output_tail)
            )

        manifest_path = Path(os.environ["DBT_TARGET_PATH"]) / "manifest.json"
        dbt_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        candidate_node = next(
            node
            for node in dbt_manifest["nodes"].values()
            if node["resource_type"] == "model" and node["name"] == "mart_candidate"
        )
        schema_name = candidate_node["schema"]
        relation_name = candidate_node["alias"]
        assert re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", schema_name)
        assert re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", relation_name)
        with engine.connect() as connection:
            row = connection.execute(
                text(
                    f'SELECT case_id, origin, facts::text FROM "{schema_name}"."{relation_name}" '
                    "WHERE case_id = :case_id"
                ),
                {"case_id": fixture["case_id"]},
            ).one()

        actual_facts = json.loads(row.facts)
        assert row.origin == "SYNTHETIC"
        assert actual_facts["billable_units"] == 1
        assert actual_facts["customer_charge_usd"] == "0.05"
        assert actual_facts["known_provider_spend_usd"] == "0.010000000000"
        assert actual_facts["provider_generation_ids_counted"] == [fixture["generation_id"]]
        assert actual_facts["invoice_amount_usd"] == "0.050000000000"
        assert actual_facts["invoice_delta"] == "0.000000000000"
        assert actual_facts["counted_invoice_source_event_ids"] == [fixture["invoice_event_id"]]
        assert set(actual_facts["source_exclusions"]) == {
            fixture["late_exclusion"],
            fixture["app_late_exclusion"],
            fixture["provider_late_exclusion"],
            fixture["scope_exclusion"],
        }
        assert actual_facts["unresolved_items"] == []
    finally:
        engine.dispose()
