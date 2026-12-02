"""Replay refuses integrity mismatches before database work."""

import json
from pathlib import Path

import pytest

from core.replay.isolated import ReplayError, load_verified_snapshot
from core.replay.sealed_bundle import seal_files


def test_replay_refuses_code_lock_and_vars_mismatch(tmp_path):
    root = Path(__file__).resolve().parents[2]
    for field in ("code", "lock", "vars"):
        bundle = tmp_path / field
        payload = {
            "source_manifest": {"sql_git_sha": "0" * 40},
            "environment": {"lock_sha256": "0" * 64},
            "dbt_vars": {},
        }
        seal_files(bundle, {"snapshot.json": json.dumps(payload).encode()})
        with pytest.raises(ReplayError):
            load_verified_snapshot(bundle, root)


def test_oracle_same_generation_id_in_two_bindings_counts_both():
    from independent_oracle import replay_fixture

    fixture = json.loads(
        (
            Path(__file__).resolve().parents[2]
            / "tests/fixtures/contracts/F1_two_billed_attempts_one_request.json"
        ).read_bytes()
    )
    providers = [r for r in fixture["receipts"] if r["source_kind"] == "PROVIDER"]
    for index, receipt in enumerate(providers):
        receipt["provider_generation_id"] = "same-generation-id"
        receipt["provider_binding"] = {
            "provider_id": "synthetic-provider",
            "provider_account_ref": f"account-{index}",
        }
    assert replay_fixture(fixture)[0]["facts"]["known_provider_spend_usd"] == "0.021000000000"
