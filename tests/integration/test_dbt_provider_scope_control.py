"""D-A3.1/D-A3.7/D-A3.8 SQL control: APP-only case with empty external_provider_scope emits null spend and omits provider arrays."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from conftest import DATABASE_URL
from psycopg.types.json import Jsonb

from core.replay.isolated import replay_bundle
from core.replay.seal_snapshot import seal_frozen
from services.durable_worker.worker import process_event_once
from tools.meterproof.freeze_manifest import (
    CORRECTION_WINDOW_POLICY,
    dbt_vars_for_manifest,
    freeze_manifest,
)

ROOT = Path(__file__).resolve().parents[2]
PERIOD = {
    "billing_period_id": "2026-11-01_UTC",
    "start": "2026-11-01T00:00:00Z",
    "end": "2026-12-01T00:00:00Z",
    "time_zone": "UTC",
}

pytestmark = pytest.mark.skipif(
    os.getenv("METERPROOF_DB_SMOKE") != "1",
    reason="set METERPROOF_DB_SMOKE=1 to run against the local Compose database",
)


def test_dbt_app_success_empty_provider_scope_emits_null_spend(api_harness, tmp_path: Path) -> None:
    receipt = api_harness.receipt(
        origin="SYNTHETIC",
        outcome="APP_OBSERVED_SUCCESS",
        logical_request_id=uuid4().hex,
        provider_attempt_id=uuid4().hex,
        provider_generation_id=None,
    )
    receipt.update(occurred_at="2026-11-15T10:00:00Z", first_observed_at="2026-11-15T10:00:01Z")
    assert api_harness.post("app", receipt).status_code == 201
    assert process_event_once(
        tenant_id=api_harness.tenant_id,
        source_kind="APP",
        source_event_id=receipt["source_event_id"],
    )
    with psycopg.connect(DATABASE_URL) as db:
        db.execute(
            "INSERT INTO meterproof.price_policies "
            "VALUES (%s, 'p5-scope-ctrl', 'USD', 0.05, 'ROUND_HALF_EVEN', '2026-11-01T00:00:00Z')",
            (api_harness.tenant_id,),
        )
        db.commit()
        frozen = freeze_manifest(
            db,
            tenant_id=api_harness.tenant_id,
            run_id=uuid4().hex,
            billing_period=PERIOD,
            origin="SYNTHETIC",
            as_known_at="2026-12-01T00:00:00Z",
            price_policy_version="p5-scope-ctrl",
            candidate_receipt_ids={"APP-ONLY": [receipt["source_receipt_id"]]},
            candidate_source_exclusions={"APP-ONLY": []},
            sql_git_sha=subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
            ).strip(),
            oracle_fixture_sha256=hashlib.sha256(
                json.dumps({"case": "APP-ONLY", "id": receipt["source_receipt_id"]}).encode()
            ).hexdigest(),
            include_snapshot=True,
        )
    assert all(not v for v in frozen.manifest["external_provider_scope"].values())
    bundle_dir = tmp_path / "bundle"
    seal_frozen(frozen, bundle_dir, ROOT)
    candidate = replay_bundle(bundle_dir, ROOT, DATABASE_URL, tmp_path / "artifacts")
    facts = candidate["rows"][0]["facts"]
    assert facts["known_provider_spend_usd"] is None
    assert "unattributed_known_spend_usd" not in facts
    assert "provider_generation_ids_counted" not in facts


def test_dbt_app_unknown_with_empty_declared_provider_scope_emits_null_spend(
    api_harness,
) -> None:
    receipt = api_harness.receipt(
        origin="SYNTHETIC",
        outcome="UNKNOWN_PROVIDER_OUTCOME",
        logical_request_id=uuid4().hex,
        provider_attempt_id=uuid4().hex,
        provider_generation_id=None,
    )
    receipt.update(occurred_at="2026-11-15T10:00:00Z", first_observed_at="2026-11-15T10:00:01Z")
    assert api_harness.post("app", receipt).status_code == 201
    assert process_event_once(
        tenant_id=api_harness.tenant_id,
        source_kind="APP",
        source_event_id=receipt["source_event_id"],
    )
    run_id = uuid4().hex
    empty_provider_scope: dict[str, list[object]] = {
        "expected_generation_ids": [],
        "retrieved_generation_ids": [],
        "missing_generation_ids": [],
        "unknown_attempt_ids": [],
        "unlinked_provider_generation_ids": [],
        "provider_account_bindings": [],
    }
    empty_invoice_scope: dict[str, object] = {
        "import_ids": [],
        "period_import_ids": [],
        "event_ids_by_import_id": {},
        "export_sha256_by_import_id": {},
        "coverage_by_import_id": {},
    }
    with psycopg.connect(DATABASE_URL) as db:
        db.execute(
            "INSERT INTO meterproof.price_policies "
            "VALUES (%s, 'p5-scope-ctrl', 'USD', 0.05, 'ROUND_HALF_EVEN', '2026-11-01T00:00:00Z')",
            (api_harness.tenant_id,),
        )
        row = db.execute(
            "SELECT payload_sha256 FROM meterproof.source_receipts WHERE source_receipt_id=%s",
            (receipt["source_receipt_id"],),
        ).fetchone()
        assert row is not None
        payload_map = {receipt["source_receipt_id"]: row[0]}
        app_cut = {
            "as_known_at": "2026-12-01T00:00:00Z",
            "receipt_ids": [receipt["source_receipt_id"]],
            "payload_sha256_by_receipt_id": payload_map,
        }
        manifest: dict[str, object] = {
            "schema": "meterproof.p2.source-manifest.v1",
            "schema_version": "1",
            "tenant_id": api_harness.tenant_id,
            "run_id": run_id,
            "billing_period_id": PERIOD["billing_period_id"],
            "billing_period": PERIOD,
            "origin": "SYNTHETIC",
            "as_known_at": "2026-12-01T00:00:00Z",
            "price_policy_version": "p5-scope-ctrl",
            "price_policy": {
                "currency": "USD",
                "unit_price_usd": "0.050000000000",
                "rounding_mode": "ROUND_HALF_EVEN",
                "effective_from": "2026-11-01T00:00:00Z",
            },
            "correction_window_policy": CORRECTION_WINDOW_POLICY,
            "money_currency": "USD",
            "money_rounding_mode": "ROUND_HALF_EVEN",
            "time_zone": "UTC",
            "receipt_ids": [receipt["source_receipt_id"]],
            "payload_sha256_by_receipt_id": payload_map,
            "candidate_receipt_ids": {"UNKNOWN-ONLY": [receipt["source_receipt_id"]]},
            "candidate_source_exclusions": {"UNKNOWN-ONLY": []},
            "external_provider_scope": empty_provider_scope,
            "invoice_scope": empty_invoice_scope,
            "source_exclusions": [],
        }
        manifest["manifest_sha256"] = hashlib.sha256(
            json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        db.execute(
            "INSERT INTO meterproof.source_manifests "
            "(tenant_id, run_id, billing_period_id, origin, manifest_sha256, "
            "app_source_snapshot_sha256, app_source_cut, external_provider_scope, "
            "invoice_scope, source_exclusions, price_policy_version, money_currency, "
            "money_rounding_mode, time_zone, sql_git_sha, correction_window_policy) "
            "VALUES (%s, %s, %s, 'SYNTHETIC', %s, %s, %s, %s, %s, %s, 'p5-scope-ctrl', "
            "'USD', 'ROUND_HALF_EVEN', 'UTC', %s, %s)",
            (
                api_harness.tenant_id,
                run_id,
                PERIOD["billing_period_id"],
                manifest["manifest_sha256"],
                hashlib.sha256(b"snapshot").hexdigest(),
                Jsonb(app_cut),
                Jsonb(empty_provider_scope),
                Jsonb(empty_invoice_scope),
                Jsonb([]),
                "0" * 40,
                CORRECTION_WINDOW_POLICY,
            ),
        )
        db.commit()
    variables = json.dumps(dbt_vars_for_manifest(manifest), sort_keys=True, separators=(",", ":"))
    proc = subprocess.run(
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
            str(ROOT / "pipelines" / "dbt"),
            "--profiles-dir",
            str(ROOT / "pipelines" / "dbt"),
            "--log-path",
            os.environ["DBT_LOG_PATH"],
            "--vars",
            variables,
            "--threads",
            "1",
            "--no-partial-parse",
        ],
        cwd=ROOT,
        env=os.environ.copy(),
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    dbt_manifest = json.loads(
        (Path(os.environ["DBT_TARGET_PATH"]) / "manifest.json").read_text(encoding="utf-8")
    )
    node = next(
        n
        for n in dbt_manifest["nodes"].values()
        if n["resource_type"] == "model" and n["name"] == "mart_candidate"
    )
    with psycopg.connect(DATABASE_URL) as db:
        row = db.execute(
            f'SELECT facts FROM "{node["schema"]}"."{node["alias"]}" WHERE case_id = %s',
            ("UNKNOWN-ONLY",),
        ).fetchone()
    assert row is not None
    facts = row[0]
    assert facts["known_provider_spend_usd"] is None
    assert "unattributed_known_spend_usd" not in facts
    assert "provider_generation_ids_counted" not in facts
    assert facts["unresolved_items"] == [
        f"{receipt['provider_attempt_id']}: UNKNOWN_PROVIDER_OUTCOME with no linked provider receipt"
    ]
