"""Freezer controls tested with persisted-row snapshots and no database IO."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
import yaml  # type: ignore[import-untyped]

from services.ingestion_api.contracts import canonical_payload_sha256
from tools.meterproof import freeze_manifest as freezer

CANONICAL = "first-observed-at-as-known-at-cut-v1"


def _freeze(*, policy: str = CANONICAL, account: str = "account-a") -> Any:
    observed = datetime(2026, 11, 1, tzinfo=UTC)
    rows = []
    for index, binding in enumerate(("account-a", account)):
        payload = {
            "tenant_id": "tenant",
            "source_receipt_id": f"receipt-{index}",
            "source_event_id": f"event-{index}",
            "source_kind": "APP",
            "origin": "SYNTHETIC",
            "first_observed_at": "2026-11-01T00:00:00Z",
            "provider_generation_id": "same-gen",
            "provider_attempt_id": "attempt",
            "outcome": "APP_OBSERVED_SUCCESS",
        }
        digest = canonical_payload_sha256(payload)
        rows.append(
            {
                **payload,
                "first_observed_at": observed,
                "payload": payload,
                "receipt_payload_sha256": digest,
                "outbox_payload_sha256": digest,
                "status": "DONE",
                "invoice_import_id": None,
                "provider_id": "provider",
                "provider_account_ref": binding,
            }
        )
    connection = MagicMock()
    connection.cursor.return_value.__enter__.return_value.fetchall.return_value = rows
    stored_digest = ""

    def execute(sql: str, params: Any = None) -> Any:
        nonlocal stored_digest
        result = MagicMock()
        if "txid_current_snapshot" in sql:
            result.fetchone.return_value = ("1:2:", "0/100")
        elif "SELECT currency" in sql:
            result.fetchone.return_value = ("USD", Decimal("0.05"), "ROUND_HALF_EVEN", observed)
        elif "INSERT INTO meterproof.source_manifests" in sql:
            stored_digest = params[4]
        elif "SELECT manifest_sha256" in sql:
            result.fetchone.return_value = (stored_digest,)
        return result

    connection.execute.side_effect = execute
    with (
        patch.object(
            freezer, "capture_cut", return_value={"receipt_ids": ["receipt-0", "receipt-1"]}
        ),
        patch("core.replay.temporal.select_provider_evidence", return_value=[]),
    ):
        return _invoke_freezer(connection, policy)


def _invoke_freezer(connection: Any, policy: str) -> Any:
    return freezer.freeze_manifest(
        connection,
        tenant_id="tenant",
        run_id="run",
        origin="SYNTHETIC",
        billing_period={
            "billing_period_id": "nov",
            "start": "2026-11-01T00:00:00Z",
            "end": "2026-12-01T00:00:00Z",
            "time_zone": "UTC",
        },
        as_known_at="2026-12-01T00:00:00Z",
        price_policy_version="test",
        candidate_receipt_ids={"case": ["receipt-0", "receipt-1"]},
        candidate_source_exclusions={"case": []},
        sql_git_sha="0" * 40,
        oracle_fixture_sha256="0" * 64,
        correction_window_policy=policy,
    )


def test_freezer_rejects_unsupported_correction_policy() -> None:
    with pytest.raises(freezer.ManifestError, match="unsupported correction_window_policy"):
        _freeze(policy="arbitrary-policy")


def test_freezer_rejects_cross_binding_generation_collision() -> None:
    with pytest.raises(freezer.ManifestError, match="generation.*multiple provider bindings"):
        _freeze(account="account-b")


def test_same_binding_and_canonical_policy_are_supported() -> None:
    frozen = _freeze()
    assert frozen.manifest["external_provider_scope"]["expected_generation_ids"] == ["same-gen"]
    freezer.verify_manifest_sha256(frozen.manifest)


def test_python_and_dbt_correction_policy_cannot_drift() -> None:
    project = Path(__file__).resolve().parents[2] / "pipelines/dbt/dbt_project.yml"
    config = yaml.safe_load(project.read_text(encoding="utf-8"))
    assert getattr(freezer, "CORRECTION_WINDOW_POLICY", None) == CANONICAL
    assert config.get("vars", {}).get("correction_window_policy") == CANONICAL
